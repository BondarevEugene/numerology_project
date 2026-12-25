"""A private, server-authoritative Lila game using the archived project's edition.

The old rules, numerical links and cell text remain separate from interpretation.
No prediction, diagnosis, gambling, automatic disclosure or external service.
"""
from __future__ import annotations

import secrets
from collections.abc import Callable
from datetime import UTC, datetime

from lila_portal_data import ARROWS, DESCRIPTIONS, SNAKES

MAX_GAMES = 100
MAX_TURNS = 500
MAX_NOTE = 1000
MAX_INTENTION = 500
# Do not expose these archive action prompts as instructions: risk, expense,
# unsolicited contact, health advice, destructive or unsafe actions.
ARCHIVE_ACTION_WITHHELD = frozenset({3, 4, 6, 9, 10, 12, 17, 19, 21, 23, 24, 25, 26,
                                    28, 31, 36, 39, 42, 47, 48, 50, 51, 52, 53, 55,
                                    58, 61, 63, 66, 71})
SCHEMA = """
CREATE TABLE IF NOT EXISTS lila_game (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
 intention TEXT NOT NULL,
 position INTEGER NOT NULL DEFAULT 0 CHECK(position BETWEEN 0 AND 72),
 status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','finished')),
 revision INTEGER NOT NULL DEFAULT 0,
 created TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS lila_one_active ON lila_game(user_id) WHERE status='active';
CREATE TABLE IF NOT EXISTS lila_move (
 game_id INTEGER NOT NULL REFERENCES lila_game(id) ON DELETE CASCADE,
 seq INTEGER NOT NULL CHECK(seq>0),
 origin INTEGER NOT NULL CHECK(origin BETWEEN 0 AND 72),
 dice INTEGER NOT NULL CHECK(dice BETWEEN 1 AND 6),
 landing INTEGER NOT NULL CHECK(landing BETWEEN 0 AND 72),
 destination INTEGER NOT NULL CHECK(destination BETWEEN 0 AND 72),
 kind TEXT NOT NULL CHECK(kind IN ('wait','entry','step','snake','arrow')),
 note TEXT NOT NULL DEFAULT '',
 created TEXT NOT NULL,
 PRIMARY KEY(game_id, seq)
);
CREATE INDEX IF NOT EXISTS lila_games_owner ON lila_game(user_id,updated DESC,id DESC);
"""


def transition(position: int, dice: int) -> tuple[int, int, str]:
    """Old JS rules: enter on six; clamp at 72; apply exactly one link."""
    if type(position) is not int or not 0 <= position < 72:
        raise ValueError("invalid position")
    if type(dice) is not int or not 1 <= dice <= 6:
        raise ValueError("invalid dice")
    if position == 0:
        return (1, 1, "entry") if dice == 6 else (0, 0, "wait")
    landing = min(position + dice, 72)
    if landing in SNAKES:
        return landing, SNAKES[landing], "snake"
    if landing in ARROWS:
        return landing, ARROWS[landing], "arrow"
    return landing, landing, "step"


def board_rows() -> tuple[tuple[int, ...], ...]:
    """Original 8-column, 9-row serpentine board, highest row first."""
    return tuple(
        tuple(range((r - 1) * 8 + 1, r * 8 + 1))[::(-1 if r % 2 == 0 else 1)]
        for r in range(9, 0, -1)
    )


def board_links() -> list[dict]:
    """Illustrate the exact archive mappings, without silently correcting them."""
    points = {n: (col * 100 + 50, row * 100 + 50)
              for row, values in enumerate(board_rows()) for col, n in enumerate(values)}
    result = []
    for kind, links in (("snake", SNAKES), ("arrow", ARROWS)):
        for start, end in links.items():
            x, y = points[start]
            a, b = points[end]
            shift = 45 if kind == "snake" else -45
            mid = (y + b) / 2
            result.append({"start": start, "end": end, "kind": kind,
                           "path": f"M{x} {y} C{x + shift} {mid}, {a - shift} {mid}, {a} {b}"})
    return result


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def checked_text(value: str, maximum: int) -> str:
    value = value.strip()
    if len(value) > maximum or any(ord(ch) < 32 and ch not in "\r\n\t" for ch in value):
        raise ValueError("invalid text")
    return value


def init_schema(connection) -> None:
    connection.executescript(SCHEMA)


def own_game(connection, owner: int, game_id: int):
    return connection.execute("SELECT * FROM lila_game WHERE id=? AND user_id=?",
                              (game_id, owner)).fetchone()


def game_moves(connection, game_id: int):
    # Called only after own_game validates the owner.
    return connection.execute("SELECT * FROM lila_move WHERE game_id=? ORDER BY seq DESC",
                              (game_id,)).fetchall()


def start_game(connection, owner: int, intention: str) -> int:
    intention = checked_text(intention, MAX_INTENTION)
    connection.execute("BEGIN IMMEDIATE")
    try:
        if connection.execute("SELECT 1 FROM lila_game WHERE user_id=? AND status='active'", (owner,)).fetchone():
            raise ValueError("active")
        if connection.execute("SELECT COUNT(*) FROM lila_game WHERE user_id=?", (owner,)).fetchone()[0] >= MAX_GAMES:
            raise ValueError("limit")
        stamp = now()
        entry = connection.execute(
            "INSERT INTO lila_game(user_id,intention,created,updated) VALUES(?,?,?,?)",
            (owner, intention, stamp, stamp),
        ).lastrowid
        connection.commit()
        return entry
    except BaseException:
        connection.rollback()
        raise


def mutate_game(connection, owner: int, game_id: int, revision: int,
                action: str, note: str = "", rng: Callable[[], int] | None = None) -> int:
    """Serialise accepted requests, reject stale form/repeated POSTs, no client RNG."""
    note = checked_text(note, MAX_NOTE)
    connection.execute("BEGIN IMMEDIATE")
    try:
        game = own_game(connection, owner, game_id)
        if game is None:
            raise LookupError("game")
        if game["revision"] != revision:
            raise ValueError("stale")
        stamp = now()
        if action == "delete":
            connection.execute("DELETE FROM lila_game WHERE id=? AND user_id=?", (game_id, owner))
            connection.commit()
            return 0
        if game["status"] != "active" and action != "note":
            raise ValueError("finished")
        last = connection.execute("SELECT seq,note FROM lila_move WHERE game_id=? ORDER BY seq DESC LIMIT 1",
                                  (game_id,)).fetchone()
        seq = last["seq"] if last else 0
        if action == "note" and not last:
            raise ValueError("no move")
        # The note accompanies the currently observed move; rolling preserves
        # an existing note unless a new nonempty note was typed.
        if last and (action == "note" or (action in {"roll", "finish"} and note)):
            connection.execute("UPDATE lila_move SET note=? WHERE game_id=? AND seq=?",
                               (note, game_id, seq))
        position = game["position"]
        status = game["status"]
        animation = 0
        if action == "roll":
            if seq >= MAX_TURNS:
                raise ValueError("turn limit")
            dice = rng() if rng else secrets.randbelow(6) + 1
            landing, destination, kind = transition(position, dice)
            animation = seq + 1
            connection.execute(
                "INSERT INTO lila_move(game_id,seq,origin,dice,landing,destination,kind,created) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (game_id, animation, position, dice, landing, destination, kind, stamp),
            )
            position = destination
            if position == 72 or animation == MAX_TURNS:
                status = "finished"
        elif action == "finish":
            status = "finished"
        elif action != "note":
            raise ValueError("action")
        connection.execute(
            "UPDATE lila_game SET position=?,status=?,revision=revision+1,updated=? WHERE id=? AND user_id=?",
            (position, status, stamp, game_id, owner),
        )
        connection.commit()
        return animation
    except BaseException:
        connection.rollback()
        raise


def register(app, db) -> None:
    from flask import abort, g, redirect, render_template, request, url_for

    if app.config.get("SUITE_ENABLED"):
        with app.app_context():
            init_schema(db())

    def owner_id():
        if not app.config.get("SUITE_ENABLED"):
            abort(404)
        if not g.user:
            return None
        return g.user["id"]

    def render_game(game_id=None, error=None, status=200):
        owner = owner_id()
        if owner is None:
            return redirect(url_for("login"))
        connection = db()
        active = connection.execute("SELECT id FROM lila_game WHERE user_id=? AND status='active'",
                                    (owner,)).fetchone()
        if game_id is None and active:
            return redirect(url_for("lila_game", game_id=active["id"]))
        game = own_game(connection, owner, game_id) if game_id is not None else None
        if game_id is not None and game is None:
            abort(404)
        games = connection.execute(
            "SELECT g.*, (SELECT COUNT(*) FROM lila_move m WHERE m.game_id=g.id) AS turns "
            "FROM lila_game g WHERE g.user_id=? ORDER BY g.updated DESC,g.id DESC LIMIT ?",
            (owner, MAX_GAMES),
        ).fetchall()
        moves = game_moves(connection, game_id) if game else []
        latest = moves[0] if moves else None
        animate = request.args.get("animate", type=int)
        return render_template(
            "numerology_lila.html", game=game, games=games, moves=moves, latest=latest,
            active_id=active["id"] if active else None,
            board=board_rows(), cells=DESCRIPTIONS, snakes=SNAKES, arrows=ARROWS,
            links=board_links(), withheld=ARCHIVE_ACTION_WITHHELD,
            animate=bool(latest and animate == latest["seq"]),
            error=error, max_note=MAX_NOTE, max_intention=MAX_INTENTION,
        ), status

    @app.get("/lila")
    def lila_home():
        return render_game()

    @app.get("/lila/<int:game_id>")
    def lila_game(game_id):
        return render_game(game_id)

    @app.post("/lila/start")
    def lila_start():
        owner = owner_id()
        if owner is None:
            return redirect(url_for("login"))
        if request.form.get("confirm") != "1":
            return render_game(error="Подтвердите личное сохранение партии.", status=400)
        try:
            entry = start_game(db(), owner, request.form.get("intention", ""))
        except ValueError:
            return render_game(error="Не удалось начать: проверьте длину запроса или завершите активную партию.",
                               status=409)
        return redirect(url_for("lila_game", game_id=entry), code=303)

    @app.post("/lila/<int:game_id>/action")
    def lila_action(game_id):
        owner = owner_id()
        if owner is None:
            return redirect(url_for("login"))
        action = request.form.get("action", "")
        revision = request.form.get("revision", type=int)
        if action not in {"roll", "note", "finish", "delete"} or revision is None:
            abort(400)
        if action in {"delete", "finish"} and request.form.get("confirm") != "1":
            return render_game(game_id, "Подтвердите действие.", 400)
        try:
            animate = mutate_game(db(), owner, game_id, revision, action, request.form.get("note", ""))
        except LookupError:
            abort(404)
        except ValueError:
            return render_game(game_id, "Действие не принято: обновилась партия или превышены ограничения.", 409)
        if action == "delete":
            return redirect(url_for("lila_home"), code=303)
        if animate:
            return redirect(url_for("lila_game", game_id=game_id, animate=animate), code=303)
        return redirect(url_for("lila_game", game_id=game_id), code=303)
