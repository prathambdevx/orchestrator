import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import remote_test as rt  # noqa: E402

os.environ["REMOTE_TEST_MODE_FILE"] = "/nonexistent"  # not this Mac's test-where setting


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
        open(os.path.join(self.d, "notes.csv"), "w").write("a,b")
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
        for bad in (".env", "notes.csv"):
            self.assertNotIn(bad, keep)
            self.assertIn(bad, skipped)
        self.assertNotIn(".claude/settings.local.json", keep)  # left out by the deny list or the global gitignore

    def test_key_like_value_in_a_new_file_stops_the_run(self):
        open(os.path.join(self.d, "new.test.ts"), "w").write("token ghp_" + "a" * 36)
        with self.assertRaises(rt.KeyLike) as e:
            rt.pick_files(self.d)
        self.assertIn("new.test.ts", str(e.exception))
        self.assertNotIn("ghp_", str(e.exception))

    def test_history_snapshot_reaches_the_server_copy(self):
        import io, tarfile
        sh(self.d, "git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one")
        sh(self.d, "git", "tag", "v1")
        first = rt.git(self.d, "rev-parse", "HEAD").decode().strip()
        refs = os.path.join(os.path.dirname(rt.SHARD), "git-refs", os.path.basename(self.d) + ".txt")
        open(refs, "w").write(f"{first[:8]}\nv1\n")
        try:
            keep, _ = rt.pick_files(self.d)
            out = tempfile.mkdtemp()
            tarfile.open(fileobj=io.BytesIO(rt.make_tar(self.d, keep)), mode="r:gz").extractall(out, filter="data")
        finally:
            os.remove(refs)
        job = open(os.path.join(os.path.dirname(rt.SHARD), "server", "job.sh")).read()
        setup = job[job.index('if [ -d "$DIR/checkout/.remote-test/git" ]'):job.index('WD="$DIR/checkout/$CWD"')]
        os.rename(out, out + "-checkout")
        os.makedirs(out)
        os.rename(out + "-checkout", os.path.join(out, "checkout"))
        subprocess.run(["bash", "-c", setup], env=dict(os.environ, DIR=out), check=True, capture_output=True)
        co = os.path.join(out, "checkout")
        self.assertEqual(rt.git(co, "cat-file", "-t", first).strip(), b"commit")
        self.assertEqual(rt.git(co, "rev-parse", "v1").decode().strip(), first)
        self.assertEqual(rt.git(co, "rev-parse", "HEAD").decode().strip(), first)
        self.assertEqual(rt.git(co, "diff", "--cached", "--name-only"), b"")
        self.assertIn(b"src/a.ts", rt.git(co, "ls-files"))
        self.assertNotIn(b"new.ts", rt.git(co, "ls-files"))

    def test_worktree_behind_main_gets_history_and_merge_base(self):
        import io, shutil, tarfile
        who = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
        sh(self.d, *who, "commit", "-qm", "base")
        base = rt.git(self.d, "rev-parse", "HEAD").decode().strip()
        wt = tempfile.mkdtemp() + "/name-wt-x"
        sh(self.d, "git", "worktree", "add", "-q", "-b", "side", wt)
        sh(wt, *who, "commit", "-qm", "branch", "--allow-empty")
        for i in range(6):  # main moves well past the branch point
            sh(self.d, *who, "commit", "-qm", f"main{i}", "--allow-empty")
        sh(self.d, "git", "update-ref", "refs/remotes/origin/main", "HEAD")
        refs = os.path.join(os.path.dirname(rt.SHARD), "git-refs", os.path.basename(self.d) + ".txt")
        open(refs, "w").write("")
        try:
            keep, _ = rt.pick_files(wt)
            out = tempfile.mkdtemp()
            tarfile.open(fileobj=io.BytesIO(rt.make_tar(wt, keep)), mode="r:gz").extractall(os.path.join(out, "checkout"), filter="data")
        finally:
            os.remove(refs)
            shutil.rmtree(os.path.dirname(wt))
        job = open(os.path.join(os.path.dirname(rt.SHARD), "server", "job.sh")).read()
        setup = job[job.index('if [ -d "$DIR/checkout/.remote-test/git" ]'):job.index('WD="$DIR/checkout/$CWD"')]
        subprocess.run(["bash", "-c", setup], env=dict(os.environ, DIR=out), check=True, capture_output=True)
        self.assertEqual(rt.git(os.path.join(out, "checkout"), "merge-base", "origin/main", "HEAD").decode().strip(), base)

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
        ps = os.path.join(d, "ps")
        open(ps, "w").write("")
        os.environ.update(MAC_GUARD_LOAD="0.5", MAC_GUARD_PS_FILE=ps)  # a free Mac, whatever the real load
        try:
            self.assertEqual(rt.run(["--repo", d, "--fallback-local", "--", "exit 3"]), 3)
        finally:
            os.environ.pop("MAC_GUARD_LOAD", None)
            os.environ.pop("MAC_GUARD_PS_FILE", None)


class FallbackRespectsMacLimits(unittest.TestCase):
    """Expired AWS login: the run falls back to the Mac only when mac-guard's limits allow it."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        sh(self.d, "git", "init", "-q")
        cfg = os.path.join(self.d, "cfg.json")
        open(cfg, "w").write('{"profile": "x", "region": "ap-south-1", "instance_id": "i-0", "key": "k", "allow_bsc": true}')
        self.old = (rt.CONFIG, rt.Remote)
        rt.CONFIG = cfg

        class ExpiredLogin:
            def __init__(self, cfg):
                pass

            def login_ok(self):
                return False
        rt.Remote = ExpiredLogin
        self.marker = os.path.join(self.d, "ran")

    def tearDown(self):
        rt.CONFIG, rt.Remote = self.old
        for k in ("MAC_GUARD_LOAD", "MAC_GUARD_PS_FILE"):
            os.environ.pop(k, None)

    def test_mac_full_refuses(self):
        os.environ["MAC_GUARD_LOAD"] = "99"  # mac-guard's own test override
        code = rt.run(["--repo", self.d, "--fallback-local", "--", f"touch {self.marker}"])
        self.assertEqual(code, rt.EX_UNAVAILABLE)
        self.assertFalse(os.path.exists(self.marker))

    def test_mac_free_runs_locally(self):
        os.environ["MAC_GUARD_LOAD"] = "0.5"
        ps = os.path.join(self.d, "ps")
        open(ps, "w").write("")
        os.environ["MAC_GUARD_PS_FILE"] = ps
        code = rt.run(["--repo", self.d, "--fallback-local", "--", f"touch {self.marker}"])
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(self.marker))


class MacMode(unittest.TestCase):
    """`test-where mac`: a direct remote-test call runs here and never touches the server."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        sh(self.d, "git", "init", "-q")
        mode = os.path.join(self.d, "mode")
        open(mode, "w").write("mac\n")
        ps = os.path.join(self.d, "ps")
        open(ps, "w").close()
        os.environ.update(REMOTE_TEST_MODE_FILE=mode, MAC_GUARD_LOAD="0.5", MAC_GUARD_PS_FILE=ps)
        self.calls, self.mac_run = [], rt.mac_run
        rt.mac_run = lambda cmd, cwd: self.calls.append(cmd) or subprocess.call(["bash", "-c", cmd], cwd=cwd)
        self.real, rt.Remote = rt.Remote, lambda cfg: self.fail("the server was contacted")

    def tearDown(self):
        rt.Remote, rt.mac_run = self.real, self.mac_run
        os.environ["REMOTE_TEST_MODE_FILE"] = "/nonexistent"
        for k in ("MAC_GUARD_LOAD", "MAC_GUARD_PS_FILE"):
            os.environ.pop(k, None)

    def test_runs_on_the_mac_with_the_command_exit_code(self):
        self.assertEqual(rt.run(["--repo", self.d, "--", "exit 3"]), 3)

    def test_goes_through_the_mac_queue(self):
        rt.run(["--repo", self.d, "--", "exit 0"])
        self.assertEqual(self.calls, ["exit 0"])

    def test_a_shell_line_that_only_names_mac_run_is_not_inside_it(self):
        code = "import sys; sys.path.insert(0, %r); import remote_test as r; print(r.inside_mac_run())" % os.path.dirname(rt.__file__)
        line = 'echo see mac-run.py >/dev/null; "%s" -c "$1"; true' % sys.executable
        out = subprocess.run(["bash", "-c", line, "x", code], capture_output=True, text=True).stdout
        self.assertEqual(out.strip(), "False")

    def test_server_only_commands_do_not_run_in_the_live_checkout(self):
        for cmd in ("git init -q && git add -A && git commit -qm x", "git -C . reset --hard", "flock 9 true", "ls /srv/cache"):
            self.assertEqual(rt.run(["--repo", self.d, "--", cmd]), rt.EX_REFUSED, cmd)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
