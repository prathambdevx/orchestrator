import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import windows


class Windows(unittest.TestCase):
    def test_a_working_session_or_one_with_agents_stays_open(self):
        with mock.patch.object(windows.common, "running_agents", return_value=[]):
            self.assertEqual(windows.refusal("close", {"sessionId": "a", "status": "idle"}), "")
            self.assertEqual(windows.refusal("close", {"sessionId": "a", "status": "shell"}), "")
            for status in ("busy", "waiting", None):
                self.assertTrue(windows.refusal("close", {"sessionId": "a", "status": status}), status)
        with mock.patch.object(windows.common, "running_agents", return_value=["x"]):
            self.assertTrue(windows.refusal("close", {"sessionId": "a", "status": "idle"}))

    def test_nothing_is_done_twice(self):
        self.assertTrue(windows.refusal("close", None))
        self.assertTrue(windows.refusal("open", {"sessionId": "a"}))
        self.assertEqual(windows.refusal("open", None), "")

    def test_a_name_outside_the_team_is_refused(self):
        self.assertFalse(windows.act("close", "Orchestrator")[0])

    def test_orchestrator_is_opened_by_its_id(self):
        asked = []

        class Reply:
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def read(self, *a): return b'{"ok": true}'

        def urlopen(req, timeout):
            asked.append(req.full_url)
            return Reply()
        meta = {"id-Orch": {"name": "Orchestrator"}, "x": {"name": "Darzi"}}
        with mock.patch.object(windows, "read", side_effect=lambda p: meta if p == windows.META else {}), mock.patch.object(windows.common, "processes", return_value={}), \
             mock.patch.object(windows.common, "live_sessions", return_value=({}, {}, [])), mock.patch.object(windows, "remember") as kept, \
             mock.patch.object(windows.urllib.request, "urlopen", urlopen):
            self.assertTrue(windows.act("open", "Orchestrator")[0])
        self.assertEqual(asked, [windows.MANAGER + "/api/sessions/id-Orch/resume"])
        kept.assert_not_called()

    def test_unknown_orchestrator_id_says_why(self):
        with mock.patch.object(windows, "read", return_value={}), mock.patch.object(windows.common, "processes", return_value={}), \
             mock.patch.object(windows.common, "live_sessions", return_value=({}, {}, [])):
            ok, why = windows.act("open", "Orchestrator")
        self.assertFalse(ok)
        self.assertIn("session manager", why)


if __name__ == "__main__":
    unittest.main()
