"""Pure game, SQLite and real Flask endpoint integration tests."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PORTAL = Path(__file__).resolve().parents[1] / "development_portal"
sys.path.insert(0, str(PORTAL))

import lila_portal as lila


def db_setup(path=":memory:"):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("CREATE TABLE account(id INTEGER PRIMARY KEY)")
    connection.executemany("INSERT INTO account VALUES(?)", [(1,), (2,)])
    lila.init_schema(connection)
    return connection


class GameLogicTests(unittest.TestCase):
    def test_source_preserved_and_board(self):
        self.assertEqual(set(lila.DESCRIPTIONS), set(range(1, 73)))
        self.assertEqual(lila.SNAKES, {3:55,7:2,12:8,16:4,24:7,29:6,44:9,52:35,55:3,61:13,63:2})
        self.assertEqual(lila.ARROWS, {10:23,17:69,20:32,22:60,27:41,28:50,37:66,45:67,46:62,54:68})
        rows=lila.board_rows()
        self.assertEqual(rows[0], tuple(range(65,73)))
        self.assertEqual(rows[-2], tuple(range(16,8,-1)))
        self.assertEqual(rows[-1], tuple(range(1,9)))
        self.assertEqual({n for row in rows for n in row}, set(range(1,73)))
        self.assertEqual(len(lila.board_links()), 21)

    def test_transitions_exact_legacy_table_and_no_chain(self):
        self.assertEqual(lila.transition(0, 3),(0,0,"wait"))
        self.assertEqual(lila.transition(0, 6),(1,1,"entry"))
        self.assertEqual(lila.transition(1, 2),(3,55,"snake"))
        self.assertEqual(lila.transition(54, 1),(55,3,"snake"))
        self.assertEqual(lila.transition(8, 2),(10,23,"arrow"))
        self.assertEqual(lila.transition(71, 6),(72,72,"step"))
        # A link's destination is not processed a second time (3 <=> 55).
        for position in range(1,72):
            for dice in range(1,7):
                landing,end,kind=lila.transition(position,dice)
                self.assertGreaterEqual(landing,position)
                self.assertTrue(1<=end<=72)
                self.assertEqual(end,lila.SNAKES.get(landing,lila.ARROWS.get(landing,landing)))
                self.assertIn(kind,{"step","snake","arrow"})
        for position,dice in [(72,1),(-1,1),(0,0),(0,7),(True,2),(0,False)]:
            with self.assertRaises(ValueError):
                lila.transition(position,dice)

    def test_private_state_stale_replay_note_and_delete(self):
        connection=db_setup()
        game=lila.start_game(connection,1,"Что важно?")
        with self.assertRaises(ValueError):
            lila.start_game(connection,1,"duplicate")
        self.assertIsNone(lila.own_game(connection,2,game))
        with self.assertRaises(LookupError):
            lila.mutate_game(connection,2,game,0,"roll",rng=lambda:6)
        self.assertEqual(lila.mutate_game(connection,1,game,0,"roll",rng=lambda:3),1)
        self.assertEqual(lila.own_game(connection,1,game)["position"],0)
        with self.assertRaises(ValueError):
            lila.mutate_game(connection,1,game,0,"roll",rng=lambda:6)
        self.assertEqual(lila.mutate_game(connection,1,game,1,"roll","My note",rng=lambda:6),2)
        self.assertEqual(lila.own_game(connection,1,game)["position"],1)
        self.assertEqual(lila.game_moves(connection,game)[1]["note"],"My note")
        lila.mutate_game(connection,1,game,2,"note","<not a script>")
        self.assertEqual(lila.game_moves(connection,game)[0]["note"],"<not a script>")
        lila.mutate_game(connection,1,game,3,"finish")
        self.assertEqual(lila.own_game(connection,1,game)["status"],"finished")
        with self.assertRaises(ValueError):
            lila.mutate_game(connection,1,game,4,"roll",rng=lambda:1)
        other=lila.start_game(connection,2,"Other account")
        lila.mutate_game(connection,1,game,4,"delete")
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM lila_move").fetchone()[0],0)
        self.assertIsNotNone(lila.own_game(connection,2,other))
        connection.close()


try:
    from app import create_app
except ImportError:
    create_app = None


@unittest.skipIf(create_app is None, "Flask runtime not available")
class ActualPortalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings={"TESTING":True,"DATABASE":str(Path(self.temp.name)/"portal.sqlite"),
                       "SECRET_KEY":"tests-only-"+"s"*32,"PILOT_CODE":"tests-invite-long",
                       "SESSION_COOKIE_SECURE":False,"SUITE_ENABLED":True}
        self.app=create_app(self.settings)

    @staticmethod
    def csrf(client):
        with client.session_transaction() as session:
            return session["csrf"]

    def account(self,login):
        client=self.app.test_client()
        client.get("/register")
        response=client.post("/register",data={"csrf":self.csrf(client),"login":login,
             "password":"test-secret-password-123","invite":self.settings["PILOT_CODE"]})
        self.assertEqual(response.status_code,303)
        return client

    def test_real_routes_preserve_session_and_isolate_accounts(self):
        anonymous=self.app.test_client()
        self.assertEqual(anonymous.get("/lila").status_code,302)
        first=self.account("alpha")
        second=self.account("beta")
        panel=first.get("/lila")
        self.assertEqual(panel.status_code,200,panel.data.decode())
        self.assertEqual(panel.text.count("data-cell="),72)
        self.assertIn("lila-portal.js",panel.text)
        self.assertNotIn("googleapis",panel.text)
        self.assertEqual(first.post("/lila/start",data={"confirm":"1"}).status_code,400)
        token=self.csrf(first)
        started=first.post("/lila/start",data={"csrf":token,"intention":"私密 <script>x</script>","confirm":"1"})
        self.assertEqual(started.status_code,303)
        path=started.location
        self.assertEqual(second.get(path).status_code,404)
        second.get("/lila")
        self.assertEqual(second.post(path+"/action",data={"csrf":self.csrf(second),"revision":0,"action":"roll"}).status_code,404)
        with patch.object(lila.secrets,"randbelow",return_value=5):
            rolled=first.post(path+"/action",data={"csrf":token,"revision":0,"action":"roll"})
        self.assertEqual(rolled.status_code,303)
        self.assertIn("animate=1",rolled.location)
        page=first.get(rolled.location)
        self.assertIn('data-current="1"',page.text)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;",page.text)
        self.assertEqual(first.post(path+"/action",data={"csrf":token,"revision":0,"action":"roll"}).status_code,409)
        note=first.post(path+"/action",data={"csrf":token,"revision":1,"action":"note","note":"<b>private</b>"})
        self.assertEqual(note.status_code,303)
        self.assertIn("&lt;b&gt;private&lt;/b&gt;",first.get(path).text)
        self.assertNotIn("private",second.get("/lila").text)
        self.assertEqual(first.post(path+"/action",data={"csrf":token,"revision":2,"action":"delete"}).status_code,400)
        self.assertEqual(first.post(path+"/action",data={"csrf":token,"revision":2,"action":"delete","confirm":"1"}).status_code,303)
        self.assertEqual(first.get(path).status_code,404)

    def test_disabled_suite(self):
        app=create_app({**self.settings,"DATABASE":str(Path(self.temp.name)/"legacy.sqlite"),"SUITE_ENABLED":False})
        self.assertEqual(app.test_client().get("/lila").status_code,404)


if __name__=="__main__":
    unittest.main()
