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


if __name__ == "__main__":
    unittest.main()
