import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

ROOT = os.path.join(os.path.dirname(__file__), "..")
CHECK = os.path.join(ROOT, "route_check.py")
HOOK = os.path.abspath(os.path.join(ROOT, "hooks", "route-heavy.py"))
RUN = "bun " + "test a.test.ts b.test.ts c.test.ts"


class RouteCheck(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.repo = os.path.join(self.home, "Desktop/Repos/companyOS-base")
        for d in (self.repo, ".local/bin", ".config/remote-test", ".claude/projects/p"):
            os.makedirs(os.path.join(self.home, d), exist_ok=True)
        self.put(".local/bin/remote-test", "")
        self.put(".config/remote-test/config.json", "{}")
        self.settings(True)

    def tearDown(self):
        shutil.rmtree(self.home)

    def put(self, rel, body):
        with open(os.path.join(self.home, rel), "w") as f:
            f.write(body)

    def settings(self, hooked):
        hooks = [{"matcher": "Bash", "hooks": [{"command": f"python3 {HOOK}"}]}] if hooked else []
        self.put(".claude/settings.json", json.dumps({"hooks": {"PreToolUse": hooks}}))

    def transcript(self, *outputs):
        now = datetime.now(timezone.utc).isoformat()
        rows = []
        for i, out in enumerate(outputs):
            use = {"type": "tool_use", "name": "Bash", "id": f"t{i}", "input": {"command": RUN}}
            res = {"type": "tool_result", "tool_use_id": f"t{i}", "content": out}
            rows += [{"timestamp": now, "cwd": self.repo, "message": {"content": [c]}} for c in (use, res)]
        self.put(".claude/projects/p/abcdef12.jsonl", "".join(json.dumps(r) + "\n" for r in rows))

    def check(self):
        p = subprocess.run([sys.executable, "-I", CHECK], env=dict(os.environ, HOME=self.home), capture_output=True, text=True)
        return p.returncode, p.stdout.strip()

    def test_ok(self):
        self.transcript("Ran 3 tests across 3 files.\n[remote-test] done: exit 0 in 9s")
        self.assertEqual(self.check(), (0, ""))

    def test_hook_removed(self):
        self.settings(False)
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("not in ~/.claude/settings.json", out)

    def test_session_that_ran_on_the_mac(self):
        self.transcript("Ran 3 tests across 3 files. [1.00s]")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("abcdef12 ran a heavy test on the Mac", out)

    def test_a_later_server_run_clears_it(self):
        self.transcript("Ran 3 tests across 3 files.", "[remote-test] done: exit 0 in 9s")
        self.assertEqual(self.check()[0], 0)

    def test_a_transcript_that_is_gone_is_skipped(self):
        # A dangling link is listed like a file but cannot be read, as a transcript removed mid-check.
        self.transcript("Ran 3 tests across 3 files.")
        os.symlink(os.path.join(self.home, "gone"), os.path.join(self.home, ".claude/projects/p/00000000.jsonl"))
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("abcdef12 ran a heavy test on the Mac", out)

    def test_mac_mode_is_not_an_alarm(self):
        self.put(".config/remote-test/mode", "mac\n")
        self.transcript("Ran 3 tests across 3 files.")
        self.assertEqual(self.check()[0], 0)


if __name__ == "__main__":
    unittest.main()
