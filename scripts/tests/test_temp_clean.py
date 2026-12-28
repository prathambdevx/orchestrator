import os, subprocess, sys, tempfile, time, unittest

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "temp-clean.py")

class TempClean(unittest.TestCase):
    def test_deletes_only_old_unopened_leftovers(self):
        with tempfile.TemporaryDirectory() as root:
            past = time.time() - 7 * 3600
            names = ["td-test-old", "td-test-new", "td-test-open", "other-old", "no-brain-empty", "no-brain-full", "ticketdesk-4323/brain-stage/learn_1"]
            for n in names:
                os.makedirs(os.path.join(root, n))
            for n in ["no-brain-full/keep", "td-test-open/held"]:
                open(os.path.join(root, n), "w").close()
            for n in names:
                if n != "td-test-new":
                    os.utime(os.path.join(root, n), (past, past))
            with open(os.path.join(root, "td-test-open", "held")):
                env = {**os.environ, "TEMP_CLEAN_ROOT": root}
                subprocess.run([sys.executable, SCRIPT], env=env, check=True, capture_output=True)
                self.assertTrue(os.path.exists(os.path.join(root, "td-test-old")))
                subprocess.run([sys.executable, SCRIPT, "--apply"], env=env, check=True, capture_output=True)
            left = {n for n in names if os.path.exists(os.path.join(root, n))}
            self.assertEqual(left, {"td-test-new", "td-test-open", "other-old", "no-brain-full"})

if __name__ == "__main__":
    unittest.main()
