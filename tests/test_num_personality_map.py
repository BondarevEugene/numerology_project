"""Cabinet synthesis: no manufactured scores, no cross-user journal disclosure."""

import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta

from app import create_app
from personality_lab import today
from personality_map import build_map


def register(client, login):
    token = csrf(client, "/register")
    assert (
        client.post(
            "/register",
            data={
                "csrf": token,
                "login": login,
                "password": "long-test-password-2026",
                "invite": "test-invite-map-only",
            },
        ).status_code
        == 303
    )


def csrf(client, path="/cabinet"):
    return (
        re.search(rb'name="csrf" value="([^"]+)"', client.get(path).data)
        .group(1)
        .decode()
    )


def test_map_authentication_provenance_and_portrait(tmp_path):
    dbpath = tmp_path / "map.sqlite"
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "map-key-" + "x" * 32,
            "PILOT_CODE": "test-invite-map-only",
            "DATABASE": str(dbpath),
            "SUITE_ENABLED": True,
            "SESSION_COOKIE_SECURE": False,
        }
    )
    client, other = app.test_client(), app.test_client()
    assert client.get("/cabinet").status_code == 302
    register(client, "map-owner")
    register(other, "map-other")
    assert "Нет оценок" in client.get("/cabinet").text
    now = today()
    before = (now - timedelta(days=2)).isoformat()
    day = now.isoformat()
    stamp = datetime.now(UTC).isoformat()
    with sqlite3.connect(dbpath) as conn:
        conn.row_factory = sqlite3.Row
        uid = conn.execute("SELECT id FROM account WHERE login='map-owner'").fetchone()[
            0
        ]
        oid = conn.execute("SELECT id FROM account WHERE login='map-other'").fetchone()[
            0
        ]
        conn.executemany(
            "INSERT INTO personality_checkin VALUES(?,?,?,?,?)",
            [
                (uid, before, "clarity", 5, stamp),
                (uid, before, "rest", 8, stamp),
                (uid, day, "clarity", 0, stamp),
                (uid, day, "work", 7, stamp),
                (oid, day, "rest", 10, stamp),
            ],
        )
        for locale, scores in (
            ("ru", [20] * 5),
            ("en", [50] * 5),
            ("ru", [25, 30, 35, 40, 45]),
        ):
            conn.execute(
                "INSERT INTO profile_ipip(user_id,completed,locale,version,scores) VALUES(?,?,?,?,?)",
                (uid, stamp, locale, "ipip-bffm50-v1", json.dumps(scores)),
            )
        conn.execute(
            "INSERT INTO profile_preferences VALUES(?,?,?,?,?)",
            (uid, '["research"]', '["growth"]', "sensitive-note", stamp),
        )
        conn.execute(
            "INSERT INTO reflection_entry(user_id,title,situation,question,status,created,updated) "
            "VALUES(?,?,?,?,?,?,?)",
            (uid, "private-title", "private-situation", "", "draft", stamp, stamp),
        )
        conn.execute(
            "INSERT INTO personality_experiment(user_id,domain,planned_day,step,status,created,updated) "
            "VALUES(?,?,?,?,?,?,?)",
            (uid, "rest", day, "private-experiment", "tried", stamp, stamp),
        )
        rid = conn.execute(
            "INSERT INTO numerology_reading(user_id,birth,saved) VALUES(?,?,?)",
            (uid, "1990-03-02", stamp),
        ).lastrowid
        foreign = conn.execute(
            "INSERT INTO numerology_reading(user_id,birth,saved) VALUES(?,?,?)",
            (oid, "1991-04-03", stamp),
        ).lastrowid
    with sqlite3.connect(dbpath) as conn:
        conn.row_factory = sqlite3.Row
        m = build_map(conn, uid, now)
        assert m["measurement_count"] == 4 and m["observation_days"] == 2
        assert m["dates"] == [day, before] and not m["full"] and not m["prior_full"]
        assert m["domains"][0]["value"] == 0 and m["domains"][0]["delta"] == -5
        assert m["domains"][1]["value"] is None and m["domains"][1]["delta"] is None
        assert m["traits"][0]["delta"] == 5  # Skip incompatible EN result.
        assert (
            m["symbol"] is None
            and m["reflection"]["draft"] == 1
            and m["experiments"]["tried"] == 1
        )
    response = client.get("/cabinet")
    assert (
        response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    )
    assert (
        "Карта личности" in response.text and "Исследование и анализ" in response.text
    )
    assert all(
        private not in response.text
        for private in (
            "private-title",
            "private-situation",
            "private-experiment",
            "sensitive-note",
            "1991-04-03",
        )
    )
    assert "0<small>/10" in response.text and "Пять черт личности" in response.text
    assert "10<small>/10" in other.get("/cabinet").text
    assert "0<small>/10" not in other.get("/cabinet").text.replace("10<small>/10", "")
    endpoint = "/cabinet/personality-map/portrait"
    token = csrf(client)
    assert (
        client.post(
            endpoint, data={"action": "select", "reading": rid, "confirm": "1"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            endpoint, data={"csrf": token, "action": "select", "reading": rid}
        ).status_code
        == 400
    )
    assert (
        client.post(
            endpoint,
            data={
                "csrf": token,
                "action": "select",
                "reading": foreign,
                "confirm": "1",
            },
        ).status_code
        == 404
    )
    assert (
        client.post(
            endpoint,
            data={"csrf": token, "action": "select", "reading": rid, "confirm": "1"},
        ).status_code
        == 303
    )
    assert client.get("/cabinet").text.count("Убрать портрет с карты") == 1
    assert "Убрать портрет с карты" not in other.get("/cabinet").text
    with sqlite3.connect(dbpath) as conn:
        conn.row_factory = sqlite3.Row
        m = build_map(conn, uid, now)
        assert m["symbol"]["day"] == 2 and "full" not in m["symbol"]
        assert m["traits"][0]["score"] == 25 and m["domains"][0]["value"] == 0
    assert (
        client.post(endpoint, data={"csrf": token, "action": "clear"}).status_code
        == 303
    )
    assert "Убрать портрет с карты" not in client.get("/cabinet").text
    assert (
        client.post(
            endpoint,
            data={"csrf": token, "action": "select", "reading": rid, "confirm": "1"},
        ).status_code
        == 303
    )
    assert (
        client.post(
            "/cabinet/reading",
            data={"csrf": token, "action": "delete", "id": rid, "confirm": "1"},
        ).status_code
        == 303
    )
    assert "Убрать портрет с карты" not in client.get("/cabinet").text


def test_full_snapshot_and_thirty_day_window(tmp_path):
    dbpath = tmp_path / "wheel.sqlite"
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "map-full-" + "x" * 32,
            "PILOT_CODE": "test-invite-map-only",
            "DATABASE": str(dbpath),
            "SUITE_ENABLED": True,
            "SESSION_COOKIE_SECURE": False,
        }
    )
    c = app.test_client()
    register(c, "map-full")
    now = today()
    stamp = datetime.now(UTC).isoformat()
    from personality_lab import DOMAINS

    with sqlite3.connect(dbpath) as conn:
        conn.row_factory = sqlite3.Row
        uid = conn.execute("SELECT id FROM account").fetchone()[0]
        for days, value in ((0, 0), (29, 10), (30, 3)):
            conn.executemany(
                "INSERT INTO personality_checkin VALUES(?,?,?,?,?)",
                [
                    (
                        uid,
                        (now - timedelta(days=days)).isoformat(),
                        domain.key,
                        value,
                        stamp,
                    )
                    for domain in DOMAINS
                ],
            )
        m = build_map(conn, uid, now)
        assert m["full"] and m["prior_full"]
        assert m["measurement_count"] == 16 and m["observation_days"] == 2
        assert all(
            d["value"] == 0 and d["delta"] == -10 and d["count"] == 2
            for d in m["domains"]
        )
    html = c.get("/cabinet").text
    assert 'class="pm-shape"' in html and 'class="pm-prior"' in html
