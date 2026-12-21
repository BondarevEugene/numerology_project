import unittest

from hr_v82 import app


class NexusRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_entry_and_graph_inspector(self):
        self.assertIn(b'href="/nexus"', self.client.get("/").data)
        hub = self.client.get("/nexus")
        self.assertEqual(hub.status_code, 200)
        self.assertIn(b'Nexus Orchestrator', hub.data)
        self.assertIn(b'<svg', hub.data)
        self.assertIn(b'href="/nexus/pdf#inspector"', hub.data)
        self.assertIn(b'aria-current="page"', hub.data)
        pdf = self.client.get("/nexus/pdf").get_data(as_text=True)
        self.assertIn('Психоматрица', pdf)
        self.assertIn('Объединяет результаты', pdf)
        self.assertNotIn('Проверка пройдена', pdf)

    def test_real_fixed_protocols(self):
        for key, output in {
            "matrix": "11 / 22 / — / 44 / — / 66 / — / — / —",
            "archetype": "Архетип: 6",
            "pair": "Аркан пары: 9",
            "pdf": "PDF:",
        }.items():
            with self.subTest(key=key):
                result = self.client.post(f"/nexus/{key}")
                self.assertEqual(result.status_code, 200)
                html = result.get_data(as_text=True)
                self.assertIn("Проверка пройдена", html)
                self.assertIn(output, html)
                self.assertEqual(result.headers["Cache-Control"], "no-store")
                self.assertNotIn("Set-Cookie", result.headers)

    def test_unavailable_protocols_are_never_run(self):
        for key in ("profile", "admin", "core"):
            with self.subTest(key=key):
                self.assertEqual(self.client.post(f"/nexus/{key}").status_code, 405)
        self.assertEqual(self.client.get("/nexus/no-such-node").status_code, 404)
        self.assertEqual(self.client.get("/admin/nexus/nodes").status_code, 404)
        self.assertEqual(self.client.post("/admin/nexus/forge").status_code, 404)


if __name__ == "__main__":
    unittest.main()
