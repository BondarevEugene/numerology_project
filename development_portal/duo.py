"""Private, voluntary two-adult collaboration; no birth data or compatibility score."""
from __future__ import annotations

import hmac
import json
import re
import secrets
import time
from contextlib import contextmanager

from account_security import key, reserve
from duo_copy import COPY, CTA, FIELDS, NOTES, localized
from email_delivery import (
    _address,
    _finish,
    _reserve,
    _transport,
    enabled,
    normalize_address,
)
from flask import (
    abort,
    current_app,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

ORIGIN = "https://numerologyportal-production.up.railway.app"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)
HASH = re.compile(r"[a-f0-9]{64}", re.ASCII)
TTL = 86400
SCHEMA = """
CREATE TABLE IF NOT EXISTS duo_board (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    version INTEGER NOT NULL DEFAULT 1,
    created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS duo_member (
    user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
    board_id INTEGER NOT NULL REFERENCES duo_board(id) ON DELETE CASCADE,
    seat INTEGER NOT NULL CHECK(seat IN (1,2)),
    accepted INTEGER NOT NULL,
    UNIQUE(board_id,seat)
);
CREATE TRIGGER IF NOT EXISTS duo_member_removed AFTER DELETE ON duo_member BEGIN
    DELETE FROM duo_board WHERE id=OLD.board_id;
END;
CREATE TABLE IF NOT EXISTS duo_invite (
    board_id INTEGER PRIMARY KEY REFERENCES duo_board(id) ON DELETE CASCADE,
    digest TEXT NOT NULL UNIQUE,
    target TEXT NOT NULL,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS duo_invite_attempt (
    owner_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    target TEXT NOT NULL, created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS duo_invite_time ON duo_invite_attempt(created);
CREATE TABLE IF NOT EXISTS duo_value (
    board_id INTEGER NOT NULL REFERENCES duo_board(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    field TEXT NOT NULL, choice INTEGER NOT NULL CHECK(choice IN (1,2,3)),
    shared INTEGER NOT NULL CHECK(shared IN (0,1)),
    PRIMARY KEY(board_id,user_id,field)
);
CREATE TABLE IF NOT EXISTS duo_complement (
    board_id INTEGER NOT NULL REFERENCES duo_board(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    field TEXT NOT NULL,
    PRIMARY KEY(board_id,user_id,field)
);
CREATE TABLE IF NOT EXISTS duo_note (
    id INTEGER PRIMARY KEY,
    board_id INTEGER NOT NULL REFERENCES duo_board(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, body TEXT NOT NULL,
    shared INTEGER NOT NULL CHECK(shared IN (0,1))
);
CREATE TABLE IF NOT EXISTS duo_proposal (
    id INTEGER PRIMARY KEY,
    board_id INTEGER NOT NULL REFERENCES duo_board(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('goal','agreement')),
    title TEXT NOT NULL, created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS duo_approval (
    proposal_id INTEGER NOT NULL REFERENCES duo_proposal(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    PRIMARY KEY(proposal_id,user_id)
);
CREATE TABLE IF NOT EXISTS duo_step (
    id INTEGER PRIMARY KEY,
    proposal_id INTEGER NOT NULL REFERENCES duo_proposal(id) ON DELETE CASCADE,
    body TEXT NOT NULL, completed INTEGER CHECK(completed IN (0,1)) NOT NULL DEFAULT 0,
    completed_by INTEGER REFERENCES account(id) ON DELETE SET NULL
);
"""


def lang():
    from notification_preferences import locale

    value = locale(request.args.get("lang") or session.get("notification_locale"))
    return value


def digest(token):
    return key("duo-invite-v1", token)


def target(address):
    return key("duo-target-v1", address.casefold())


def pending_digest():
    value = session.get("duo_pending", "")
    return value if isinstance(value, str) and HASH.fullmatch(value) else ""


@contextmanager
def writing(conn):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        yield


def member(conn, uid):
    return conn.execute(
        "SELECT b.*,m.seat FROM duo_board b JOIN duo_member m ON m.board_id=b.id WHERE m.user_id=?", (uid,)
    ).fetchone()


def participants(conn, bid):
    return [row[0] for row in conn.execute("SELECT user_id FROM duo_member WHERE board_id=? ORDER BY seat", (bid,))]


def clean(value, limit):
    value = value.strip()
    if not value or len(value) > limit or any(ord(c) < 32 and c != "\n" for c in value):
        abort(400)
    return value


def version(form, board):
    if request.form.get("board") != str(board["id"]) or request.form.get(form) != str(board["version"]):
        abort(409, description=localized(lang(), COPY["stale"]))


def row_id(name):
    value = request.form.get(name, "")
    if not re.fullmatch(r"[1-9][0-9]{0,12}", value):
        abort(400)
    return int(value)


def shared_values(conn, bid, uid, other):
    values = {(r["user_id"], r["field"]): r for r in conn.execute(
        "SELECT * FROM duo_value WHERE board_id=? AND (user_id=? OR shared=1)", (bid, uid)
    )}
    acknowledged = {(r["user_id"], r["field"]) for r in conn.execute(
        "SELECT * FROM duo_complement WHERE board_id=?", (bid,)
    )}
    rows = []
    for field in FIELDS:
        own, partner = values.get((uid, field)), values.get((other, field))
        state = "neutral"
        if own and own["shared"] and partner:
            if own["choice"] == partner["choice"]:
                state = "common"
            elif (uid, field) in acknowledged and (other, field) in acknowledged:
                state = "complement"
            else:
                state = "different"
        rows.append({"field": field, "own": own, "partner": partner, "state": state,
                         "acknowledged": (uid, field) in acknowledged})
    return rows


def export_mine(conn, uid):
    """Return only the participant's own entries, not the other person's private data."""
    board = member(conn, uid)
    if not board:
        return {}
    bid = board["id"]
    proposals = []
    for proposal in conn.execute("SELECT * FROM duo_proposal WHERE board_id=? AND user_id=?", (bid, uid)):
        entry = dict(proposal)
        entry["steps"] = [
            {"body": r["body"], "completed_by_me": r["completed_by"] == uid}
            for r in conn.execute("SELECT * FROM duo_step WHERE proposal_id=?", (proposal["id"],))
        ]
        proposals.append(entry)
    return {
        "values": [dict(r) for r in conn.execute("SELECT field,choice,shared FROM duo_value WHERE board_id=? AND user_id=?", (bid, uid))],
        "notes": [dict(r) for r in conn.execute("SELECT kind,body,shared FROM duo_note WHERE board_id=? AND user_id=?", (bid, uid))],
        "proposals": proposals,
        "acknowledged_complements": [r[0] for r in conn.execute("SELECT field FROM duo_complement WHERE board_id=? AND user_id=?", (bid, uid))],
        "approvals": [r[0] for r in conn.execute(
            "SELECT a.proposal_id FROM duo_approval a JOIN duo_proposal p ON p.id=a.proposal_id WHERE p.board_id=? AND a.user_id=?", (bid, uid)
        )],
    }


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)
        g.pop("db").close()

    @app.context_processor
    def duo_context():
        language = lang()
        return {"duo_cta": localized(language, CTA), "duo_lang": language}

    def render(**context):
        language = lang()
        return render_template("duo.html", language=language,
                               c={k: localized(language, v) for k, v in COPY.items()},
                               fields={k: [localized(language, i) for i in items] + [
                                   {"ru": "Зависит от ситуации", "uk": "Залежить від ситуації", "en": "Depends on the situation"}[language]]
                                       for k, items in FIELDS.items()},
                               kinds={k: localized(language, v) for k, v in NOTES.items()}, **context)

    @app.route("/duo/join", methods=["GET", "POST"])
    def duo_join():
        if request.method == "POST":
            action = request.form.get("action")
            if action == "stage":
                token = request.form.get("token", "").strip()
                if not TOKEN.fullmatch(token):
                    return render(join=True, message="deny"), 400
                if not reserve(db, "duo-stage", request.remote_addr or "unknown", limit=20):
                    abort(429)
                session["duo_pending"] = digest(token)
                return redirect(url_for("duo_join", lang=lang()), 303)
            if action == "decline":
                session.pop("duo_pending", None)
                return redirect(url_for("cabinet" if g.user else "home"), 303)
            if action != "accept" or not g.user or not pending_digest() or request.form.get("adult") != "1":
                abort(400)
            uid, now, conn = g.user["id"], int(time.time()), db()
            with writing(conn):
                invite = conn.execute("SELECT * FROM duo_invite WHERE digest=? AND expires>?", (pending_digest(), now)).fetchone()
                address = _address(db, uid)
                if (not invite or not address or not hmac.compare_digest(invite["target"], target(address))
                        or member(conn, uid)):
                    return render(join=True, message="deny"), 409
                bid = invite["board_id"]
                members = participants(conn, bid)
                # Do not join yourself even if the verified address is shared.
                if len(members) != 1 or uid in members:
                    return render(join=True, message="deny"), 409
                from numerology_admin import is_suspended

                if is_suspended(db, members[0]):
                    return render(join=True, message="deny"), 409
                conn.execute("INSERT INTO duo_member VALUES(?,?,2,?)", (uid, bid, now))
                conn.execute("DELETE FROM duo_invite WHERE board_id=?", (bid,))
                conn.execute("UPDATE duo_board SET version=version+1 WHERE id=?", (bid,))
            session.pop("duo_pending", None)
            return redirect(url_for("duo_board", lang=lang()), 303)
        return render(join=True, staged=bool(pending_digest()), verified=bool(g.user and _address(db, g.user["id"])))

    @app.route("/cabinet/duo", methods=["GET", "POST"])
    def duo_board():
        if not g.user:
            # Use the same safe continuation as the ordinary portal login.
            session["duo_continue"] = True
            return redirect(url_for("login"), 303)
        uid, now, conn = g.user["id"], int(time.time()), db()
        if request.method == "POST":
            action = request.form.get("action")
            with writing(conn):
                board = member(conn, uid)
                if action == "invite":
                    if board or request.form.get("adult") != "1":
                        abort(409)
                    address = normalize_address(request.form.get("address"))
                    own = _address(db, uid)
                    if not address or (own and hmac.compare_digest(target(address), target(own))):
                        abort(400)
                    to = target(address)
                    conn.execute("DELETE FROM duo_invite_attempt WHERE created<=?", (now - TTL,))
                    for clause, params, maximum in (
                        ("owner_id=?", (uid,), 4), ("target=?", (to,), 3), ("1=1", (), 60)
                    ):
                        if conn.execute(f"SELECT count(*) FROM duo_invite_attempt WHERE {clause}", params).fetchone()[0] >= maximum:
                            abort(429)
                    token = secrets.token_urlsafe(32)
                    bid = conn.execute("INSERT INTO duo_board(owner_id,created) VALUES(?,?)", (uid, now)).lastrowid
                    conn.execute("INSERT INTO duo_member VALUES(?,?,1,?)", (uid, bid, now))
                    conn.execute("INSERT INTO duo_invite VALUES(?,?,?,?)", (bid, digest(token), to, now + TTL))
                    conn.execute("INSERT INTO duo_invite_attempt VALUES(?,?,?)", (uid, to, now))
                    event = _reserve(conn, uid, address, "duo_invite", now) if own and request.form.get("send") == "1" and enabled(db) else None
                else:
                    if not board:
                        abort(404)
                    version("version", board)
                    bid = board["id"]
                    members = participants(conn, bid)
                    if action == "leave":
                        if request.form.get("confirm") != "1":
                            abort(400)
                        conn.execute("DELETE FROM duo_board WHERE id=?", (bid,))
                    else:
                        if len(members) != 2:
                            abort(409)
                        other = next(x for x in members if x != uid)
                        if action == "value":
                            field, choice = request.form.get("field"), request.form.get("choice")
                            if field not in FIELDS or choice not in {"0", "1", "2", "3"}:
                                abort(400)
                            if choice == "0":
                                conn.execute("DELETE FROM duo_value WHERE board_id=? AND user_id=? AND field=?", (bid, uid, field))
                            else:
                                conn.execute("INSERT INTO duo_value VALUES(?,?,?,?,?) ON CONFLICT(board_id,user_id,field) DO UPDATE SET choice=excluded.choice,shared=excluded.shared",
                                             (bid, uid, field, int(choice), int(request.form.get("shared") == "1")))
                            conn.execute("DELETE FROM duo_complement WHERE board_id=? AND field=?", (bid, field))
                        elif action == "complement":
                            field = request.form.get("field")
                            row = next((r for r in shared_values(conn, bid, uid, other) if r["field"] == field), None)
                            if not row or row["state"] not in {"different", "complement"}:
                                abort(409)
                            if request.form.get("affirm") == "1":
                                conn.execute("INSERT OR IGNORE INTO duo_complement VALUES(?,?,?)", (bid, uid, field))
                            else:
                                conn.execute("DELETE FROM duo_complement WHERE board_id=? AND user_id=? AND field=?", (bid, uid, field))
                        elif action == "note":
                            kind = request.form.get("kind")
                            if kind not in NOTES:
                                abort(400)
                            if conn.execute("SELECT count(*) FROM duo_note WHERE board_id=? AND user_id=?", (bid, uid)).fetchone()[0] >= 20:
                                abort(429)
                            conn.execute("INSERT INTO duo_note(board_id,user_id,kind,body,shared) VALUES(?,?,?,?,?)",
                                         (bid, uid, kind, clean(request.form.get("body", ""), 240), int(request.form.get("shared") == "1")))
                        elif action in {"note-share", "note-delete"}:
                            ident = row_id("id")
                            if action == "note-delete":
                                changed = conn.execute("DELETE FROM duo_note WHERE id=? AND board_id=? AND user_id=?", (ident, bid, uid))
                            else:
                                changed = conn.execute("UPDATE duo_note SET shared=? WHERE id=? AND board_id=? AND user_id=?",
                                                       (int(request.form.get("shared") == "1"), ident, bid, uid))
                            if not changed.rowcount:
                                abort(404)
                        elif action == "proposal":
                            kind = request.form.get("kind")
                            if kind not in {"goal", "agreement"}:
                                abort(400)
                            if conn.execute("SELECT count(*) FROM duo_proposal WHERE board_id=?", (bid,)).fetchone()[0] >= 30:
                                abort(429)
                            steps = [clean(s, 100) for s in request.form.get("steps", "").splitlines() if s.strip()]
                            if len(steps) > 5 or (kind == "goal") != bool(steps):
                                abort(400)
                            ident = conn.execute("INSERT INTO duo_proposal(board_id,user_id,kind,title,created) VALUES(?,?,?,?,?)",
                                                 (bid, uid, kind, clean(request.form.get("title", ""), 200), now)).lastrowid
                            conn.execute("INSERT INTO duo_approval VALUES(?,?)", (ident, uid))
                            conn.executemany("INSERT INTO duo_step(proposal_id,body) VALUES(?,?)", [(ident, s) for s in steps])
                        elif action in {"approval", "proposal-delete", "step"}:
                            ident = row_id("id")
                            proposal = conn.execute("SELECT * FROM duo_proposal WHERE id=? AND board_id=?", (ident, bid)).fetchone()
                            if not proposal:
                                abort(404)
                            if action == "proposal-delete":
                                if proposal["user_id"] != uid:
                                    abort(404)
                                conn.execute("DELETE FROM duo_proposal WHERE id=?", (ident,))
                            elif action == "approval":
                                if request.form.get("affirm") == "1":
                                    conn.execute("INSERT OR IGNORE INTO duo_approval VALUES(?,?)", (ident, uid))
                                else:
                                    conn.execute("DELETE FROM duo_approval WHERE proposal_id=? AND user_id=?", (ident, uid))
                            else:
                                if {r[0] for r in conn.execute("SELECT user_id FROM duo_approval WHERE proposal_id=?", (ident,))} != set(members):
                                    abort(409)
                                completed = int(request.form.get("complete") == "1")
                                if not conn.execute("UPDATE duo_step SET completed=?,completed_by=? WHERE id=? AND proposal_id=?",
                                                    (completed, uid if completed else None, row_id("step"), ident)).rowcount:
                                    abort(404)
                        else:
                            abort(400)
                        conn.execute("UPDATE duo_board SET version=version+1 WHERE id=?", (bid,))
            if action == "invite":
                link = ORIGIN + "/duo/join?lang=" + lang() + "#" + token
                state = "disabled"
                if event:
                    bodies = (
                        "Тебя пригласили в закрытое пространство для двоих Numerology. Если хочешь, открой одноразовую ссылку. Она действует 24 часа. Если не хочешь, ничего не делай.",
                        "Тебе запросили до закритого простору для двох Numerology. За бажанням відкрий одноразове посилання. Воно діє 24 години. Якщо не хочеш, нічого не роби.",
                        "You have been invited to a private Numerology space for two adults. Open the single-use link if you wish. It lasts 24 hours. If not, do nothing."
                    )
                    state = _transport(address, "Numerology · " + localized(lang(), COPY["title"]), localized(lang(), bodies) + "\n\n" + link)
                    _finish(conn, event, state)
                return render(board=member(conn, uid), waiting=True, link=link, delivery=state)
            return redirect(url_for("duo_board", lang=lang()), 303)
        # Obtain a coherent snapshot, including membership and board version.
        with conn:
            conn.execute("BEGIN")
            board = member(conn, uid)
            if not board:
                return render(verified=bool(_address(db, uid)))
            bid = board["id"]
            members = participants(conn, bid)
            if len(members) != 2:
                invite = conn.execute("SELECT expires FROM duo_invite WHERE board_id=?", (bid,)).fetchone()
                return render(board=board, waiting=True, expired=not invite or invite["expires"] <= now)
            other = next(x for x in members if x != uid)
            notes = list(conn.execute("SELECT * FROM duo_note WHERE board_id=? AND (user_id=? OR shared=1) ORDER BY id", (bid, uid)))
            proposals = []
            for item in conn.execute("SELECT * FROM duo_proposal WHERE board_id=? ORDER BY id", (bid,)):
                entry = dict(item)
                approval = {r[0] for r in conn.execute("SELECT user_id FROM duo_approval WHERE proposal_id=?", (item["id"],))}
                steps = list(conn.execute("SELECT * FROM duo_step WHERE proposal_id=? ORDER BY id", (item["id"],)))
                entry.update(mine=item["user_id"] == uid, confirmed=uid in approval, both=approval == set(members), steps=steps, completed=sum(r["completed"] for r in steps))
                proposals.append(entry)
            values = shared_values(conn, bid, uid, other)
        return render(board=board, rows=values, notes=notes, proposals=proposals, uid=uid)

    @app.get("/cabinet/duo/export")
    def duo_export():
        if not g.user:
            abort(403)
        conn = db()
        with conn:
            conn.execute("BEGIN")
            own = export_mine(conn, g.user["id"])
        response = current_app.response_class(json.dumps(own, ensure_ascii=False, indent=2), mimetype="application/json")
        response.headers["Content-Disposition"] = 'attachment; filename="Numerology-duo-my-data.json"'
        return response
