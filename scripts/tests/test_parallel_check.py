import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import parallel_check as p


class Idle(unittest.TestCase):
    def test_only_waits_without_a_named_dependency_are_listed(self):
        data = {"loops": [
            {"id": "a", "tasks": {
                "S5": {"s": "notstarted", "note": ""},
                "S1": {"s": "waiting", "note": "Built; review starts later"},
                "S8": {"s": "notstarted", "note": "waits for: S3 (same files)"},
                "S6": {"s": "building", "note": ""}}},
            {"id": "b", "state": "building", "active": False, "note": "Queued"},
            {"id": "c", "state": "building", "active": False, "note": "Waiting for Darzi's code"},
            {"id": "d", "state": "merged", "active": False},
            {"id": "e"},
        ]}
        self.assertEqual(p.idle_parts(data), ["a: S5", "a: S1", "b"])


if __name__ == "__main__":
    unittest.main()
