import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import remote_test as rt  # noqa: E402


def sh(cwd, *args):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class PickFiles(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        sh(self.d, "git", "init", "-q")
        os.makedirs(os.path.join(self.d, "src", "fixtures"))
        files = {
            "src/a.ts": "ok", "src/fixtures/.env.example": "FAKE=1", ".gitignore": "ignored.txt\n", "ignored.txt": "x",
            "tracked_secret.pem": "-----BEGIN PRIVATE KEY-----\nfake\n",
        }
        for k, v in files.items():
            open(os.path.join(self.d, k), "w").write(v)
        sh(self.d, "git", "add", "src/a.ts", "src/fixtures/.env.example", ".gitignore", "tracked_secret.pem")
        # untracked, not ignored
        open(os.path.join(self.d, ".env"), "w").write("REAL=secret")
        open(os.path.join(self.d, "notes.txt"), "w").write("token ghp_" + "a" * 36)
        open(os.path.join(self.d, "new.ts"), "w").write("export const x = 1")
        os.makedirs(os.path.join(self.d, ".claude"))
        open(os.path.join(self.d, ".claude", "settings.local.json"), "w").write("{}")

    def test_selection(self):
        keep, skipped = rt.pick_files(self.d)
        self.assertIn("src/a.ts", keep)
        self.assertIn("new.ts", keep)
        self.assertIn("src/fixtures/.env.example", keep)  # tracked: already on the git host
        self.assertIn("tracked_secret.pem", keep)
        self.assertNotIn("ignored.txt", keep)
        for bad in (".env", "notes.txt"):
            self.assertNotIn(bad, keep)
            self.assertIn(bad, skipped)
        self.assertNotIn(".claude/settings.local.json", keep)  # left out by the deny list or the global gitignore

    def test_symlink_outside_repo_left_out(self):
        os.symlink("/etc/hosts", os.path.join(self.d, "link_out"))
        keep, skipped = rt.pick_files(self.d)
        self.assertNotIn("link_out", keep)


class Misc(unittest.TestCase):
    def test_bsc_detection(self):
        d = tempfile.mkdtemp()
        sh(d, "git", "init", "-q")
        self.assertFalse(rt.is_bsc(d))
        sh(d, "git", "remote", "add", "origin", "git@bitbucket.org:bsctech/production-module.git")
        self.assertTrue(rt.is_bsc(d))

    def test_quote(self):
        self.assertEqual(rt._q("bun"), "bun")
        self.assertEqual(rt._q("a b"), "'a b'")
        self.assertEqual(rt._q("it's"), "'it'\"'\"'s'")

    def test_no_config_is_unavailable(self):
        os.environ["REMOTE_TEST_CONFIG"] = "/nonexistent/config.json"
        rt.CONFIG = "/nonexistent/config.json"
        d = tempfile.mkdtemp()
        sh(d, "git", "init", "-q")
        self.assertEqual(rt.run(["--repo", d, "--", "true"]), rt.EX_UNAVAILABLE)
        self.assertEqual(rt.run(["--repo", d, "--fallback-local", "--", "exit 3"]), 3)


if __name__ == "__main__":
    unittest.main()
