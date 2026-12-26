import datetime, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common, stage


class Apply(unittest.TestCase):
    def test_state_note_eta_and_merge(self):
        d = {"loops": [{"id": "a", "issues": [{"s": "building"}]}]}
        now = datetime.datetime(2026, 12, 26, 12, 0, tzinfo=common.IST)
        stage.apply(d, "a", "review", "round 1", "Review round 1", "14:30", now)
        l = d["loops"][0]
        self.assertEqual((l["stage"], l["state"], l["etaAt"], d["updated"]), ("Review", "review", "2026-12-26T14:30:00+05:30", "26/12, 12:00 PM IST"))
        stage.apply(d, "a", "merged", "done", now=now)
        self.assertEqual((l["active"], "etaAt" in l, l["issues"][0]["s"]), (False, False, "merged"))

    def test_unknown_loop_or_state_is_refused(self):
        with self.assertRaises(ValueError):
            stage.apply({"loops": []}, "x", "review", "n")




class Step(unittest.TestCase):
    def test_step_is_tied_to_its_stage(self):
        d = {"loops": [{"id": "a"}]}
        stage.apply(d, "a", "building", "n", step="3")
        self.assertEqual((d["loops"][0]["step"], d["loops"][0]["stepState"]), (3, "building"))


if __name__ == "__main__":
    unittest.main()
