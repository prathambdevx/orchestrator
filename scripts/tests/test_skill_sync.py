import importlib.util, os, unittest

s = importlib.util.spec_from_file_location("ss", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skill-sync.py"))
ss = importlib.util.module_from_spec(s)
s.loader.exec_module(ss)
A = "| **L3 Risky** | money | review |\n- **Three failed rounds stop the loop (26/12).** text\n"


class Sync(unittest.TestCase):
    def test_same_rules_with_other_wording_are_in_sync(self):
        self.assertEqual(ss.differences(A, A.replace("text", "other repo words")), ([], []))

    def test_a_changed_row_or_missing_rule_shows(self):
        a, b = ss.differences(A, A.replace("money", "anything").split("- **")[0])
        self.assertEqual((len(a), len(b)), (2, 1))


if __name__ == "__main__":
    unittest.main()
