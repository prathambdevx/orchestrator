#!/usr/bin/env python3
# Tests of mac-run.py: readings come from fake files and the queue lives in a temp folder, so nothing heavy runs.
import contextlib, fcntl, importlib.util, json, os, signal, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.join(HERE, "mac-run.py")
HARNESS = """import importlib.util, sys
spec = importlib.util.spec_from_file_location("mac_run", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.STATE_DIR, m.POLL = sys.argv[2], 0.05
sys.exit(m.main(sys.argv[3:]))
"""
GIB = 1024**3


def load_run():
    spec = importlib.util.spec_from_file_location("mac_run", RUN)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.state = os.path.join(self.dir, "state")
        self.out = os.path.join(self.dir, "out")
        self.harness = self.write("harness.py", HARNESS)
        self.jobs(0)
        self.memory(8 * GIB)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("MAC_GUARD")}
        os.makedirs(os.path.join(self.dir, "bin"))
        os.chmod(self.write("bin/bun", "#!/bin/sh\necho FAKE-BUN\n"), 0o755)
        self.env.update(HOME=self.dir, PATH=os.path.join(self.dir, "bin") + os.pathsep + os.environ["PATH"])
        self.env.update(MAC_GUARD_LOAD="1", MAC_GUARD_DISK_FREE=str(50 * 10**9), MAC_GUARD_OFF=os.path.join(self.dir, "off"),
                        MAC_GUARD_VMSTAT_FILE=os.path.join(self.dir, "vm"), MAC_GUARD_PS_FILE=os.path.join(self.dir, "ps"))
        self.procs = []
        self.addCleanup(self.stop)

    def stop(self):
        for p in self.procs:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(p.pid, signal.SIGKILL)  # the whole group, or an orphaned job keeps the pipes open
            p.communicate()

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path + ".new", "w") as f:
            f.write(text)
        os.replace(path + ".new", path)
        return path

    def jobs(self, count):
        self.write("ps", "".join(f"{900000 + i} 1 01:00 bun test f{i}.test.ts\n" for i in range(count)))

    def memory(self, free):
        self.write("vm", f"(page size of 16384 bytes)\nPages free: {free // 16384}.\nPages inactive: 0.\n")

    def start(self, *command, wait="0.5", env=None, stdin=subprocess.DEVNULL):
        p = subprocess.Popen([sys.executable, self.harness, RUN, self.state, "--max-wait", wait, "--", *command],
                             env={**self.env, **(env or {})}, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             start_new_session=True)
        self.procs.append(p)
        return p

    def finish(self, p, **kwargs):
        out, err = p.communicate(timeout=30, **kwargs)
        return p.returncode, out, err

    def waiting(self, p):
        line = p.stderr.readline()
        self.assertIn("mac-run: waiting", line)
        return line

    def mark(self, name, hold=0.0):
        return ("sh", "-c", f"echo {name}-start >> '{self.out}'; sleep {hold}; echo {name}-end >> '{self.out}'")

    def marks(self):
        if not os.path.exists(self.out):
            return []
        with open(self.out) as f:
            return f.read().split()


class Run(Case):
    def test_runs_at_once_and_passes_streams_and_exit_code(self):
        p = self.start("sh", "-c", "cat; echo oops >&2; exit 7", stdin=subprocess.PIPE)
        code, out, err = self.finish(p, input="hello\n")
        self.assertEqual((code, out), (7, "hello\n"))
        self.assertIn("mac-run: starting", err)
        self.assertNotIn("waiting", err)
        self.assertIn("oops", err)

    def test_no_shell(self):
        self.assertEqual(self.finish(self.start("echo", "a && b", "$HOME"))[1], "a && b $HOME\n")

    def test_waits_then_runs(self):
        self.memory(0)
        p = self.start("echo", "ran")
        self.assertIn("free plus inactive memory is 0.00 GB (minimum 2 GB)", self.waiting(p))
        time.sleep(0.3)
        self.assertIsNone(p.poll())
        self.memory(8 * GIB)
        code, out, err = self.finish(p)
        self.assertEqual((code, out, err.count("mac-run:")), (0, "ran\n", 1))

    def test_timeout(self):
        self.jobs(3)
        code, out, err = self.finish(self.start("echo", "ran", wait="0.01"))
        self.assertEqual((code, out), (75, ""))
        last = err.strip().splitlines()[-1]
        self.assertTrue(last.startswith("error: fail: tests NOT run"), last)
        self.assertIn("3 heavy jobs", last)

    def test_disk_does_not_wait(self):
        code, out, err = self.finish(self.start("echo", "ran", env={"MAC_GUARD_DISK_FREE": "0"}, wait="5"))
        self.assertEqual((code, out), (75, ""))
        self.assertIn("disk", err)
        self.assertTrue(err.startswith("error: fail: tests NOT run"), err)

    def test_off_switch(self):
        self.jobs(9)
        self.write("off", "")
        self.assertEqual(self.finish(self.start("echo", "ran"))[:2], (0, "ran\n"))

    def test_a_failed_reading_means_wait(self):
        gone = os.path.join(self.dir, "missing")
        for name in ("MAC_GUARD_PS_FILE", "MAC_GUARD_VMSTAT_FILE"):
            code, out, err = self.finish(self.start("echo", "ran", env={name: gone}, wait="0.005"))
            self.assertEqual((code, out), (75, ""), err)
            self.assertIn("could not be read", err)
        os.rename(os.path.join(self.dir, "vm"), gone)
        p = self.start("echo", "ran")
        self.waiting(p)
        os.rename(gone, os.path.join(self.dir, "vm"))
        self.assertEqual(self.finish(p)[:2], (0, "ran\n"))

    def test_default_wait_is_4_minutes(self):
        m, seen = load_run(), []
        m.wait_for_slot = lambda command, max_wait: seen.append(max_wait)
        m.main(["--", "true"], {})
        self.assertEqual(seen, [240])

    def server(self, *command, **env):
        base = os.path.join(self.dir, "companyOS-base")
        for folder in (".config/remote-test", ".local/bin", "companyOS-base/src"):
            os.makedirs(os.path.join(self.dir, folder), exist_ok=True)
        self.write(".config/remote-test/config.json", "{}")
        self.write(".local/bin/remote-test", "")
        p = subprocess.run([sys.executable, self.harness, RUN, self.state, "--max-wait", "0", "--", *command], cwd=base,
                           env={**self.env, "HOME": self.dir, **env}, capture_output=True, text=True, timeout=30)
        self.assertNotIn("FAKE-BUN", p.stdout)
        return p.returncode, p.stderr

    def test_refuses_a_run_that_goes_to_the_test_server(self):
        for command, env in ((("bun", "test", "src"), {}), (("bun", "test"), {"ALLOW_FULL_SUITE": "1"})):
            code, err = self.server(*command, **env)
            self.assertEqual(code, 2, err)
            self.assertTrue(err.startswith("error: fail: tests NOT run"), err)
            self.assertIn("goes to the test server", err)
            printed = err.strip().split("(add your pipe after it): ", 1)[-1]
            typed = " ".join([*(f"{k}={v}" for k, v in env.items()), *command])
            payload = {"tool_name": "Bash", "cwd": os.path.realpath(os.path.join(self.dir, "companyOS-base")),
                       "tool_input": {"command": typed}}
            hook = subprocess.run([sys.executable, os.path.join(HERE, "mac-guard.py")], capture_output=True, text=True, timeout=30,
                                  env={**self.env, "MAC_GUARD_LOAD": "99", "MAC_GUARD_LOG": os.path.join(self.dir, "log")},
                                  input=json.dumps(payload))
            reason = json.loads(hook.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
            self.assertEqual(reason.split("needs no Mac slot: ", 1)[-1], printed)
        self.jobs(3)  # these stay on the Mac, so they queue as usual
        for command, env in ((("bun", "test", "a.test.ts"), {}), (("bun", "test", "src"), {"REMOTE_TEST": "0"})):
            self.assertEqual(self.server(*command, **env)[0], 75)

    def test_sigalrm_reaches_the_job(self):
        p = self.start("sh", "-c", "trap 'exit 8' ALRM; echo up; while :; do sleep 0.05; done")
        self.assertEqual(p.stdout.readline(), "up\n")
        p.send_signal(signal.SIGALRM)
        self.assertEqual(self.finish(p)[0], 8)

    def test_command_not_found_and_usage(self):
        code, _, err = self.finish(self.start("/no/such/program"))
        self.assertEqual(code, 127)
        self.assertNotIn("Traceback", err)
        self.assertIn("\nerror: fail: tests NOT run: cannot start /no/such/program", "\n" + err)
        self.assertEqual(subprocess.run([sys.executable, RUN, "echo"], capture_output=True).returncode, 2)

    def test_signal_reaches_the_job(self):
        p = self.start("sh", "-c", "trap 'exit 9' TERM; echo up; while :; do sleep 0.05; done")
        self.assertEqual(p.stdout.readline(), "up\n")
        p.send_signal(signal.SIGTERM)
        self.assertEqual(self.finish(p)[0], 9)

    def test_test_readings_cannot_be_set_from_the_command_line(self):
        env = {**self.env, "HOME": self.dir, "MAC_GUARD_DISK_FREE": "0"}
        p = subprocess.run([sys.executable, RUN, "--max-wait", "0", "--", "sh", "-c", "echo $MAC_GUARD_DISK_FREE"],
                           env=env, capture_output=True, text=True, timeout=30)
        self.assertNotIn("0.00 GB", p.stderr)  # the faked disk reading was ignored by the checks
        if p.returncode == 0:
            self.assertEqual(p.stdout, "0\n")  # the job still gets the caller's environment


class Queue(Case):
    def test_order(self):
        self.jobs(3)
        procs = []
        for name in "ABC":
            procs.append(self.start(*self.mark(name, 0.2), wait="1"))
            self.waiting(procs[-1])
        self.jobs(2)
        for p in procs:
            self.assertEqual(self.finish(p)[0], 0)
        self.assertEqual(self.marks(), ["A-start", "A-end", "B-start", "B-end", "C-start", "C-end"])

    def test_two_waiters_never_share_the_last_slot(self):
        self.jobs(2)
        procs = [self.start(*self.mark(n, 0.4)) for n in "AB"]
        for p in procs:
            self.assertEqual(self.finish(p)[0], 0)
        kinds = [m.split("-")[1] for m in self.marks()]
        self.assertEqual(kinds, ["start", "end", "start", "end"])

    def test_dead_waiter_does_not_block(self):
        self.jobs(3)
        a = self.start(*self.mark("A"))
        self.waiting(a)
        b = self.start(*self.mark("B"))
        self.waiting(b)
        a.kill()
        a.wait()
        self.jobs(0)
        self.assertEqual(self.finish(b)[0], 0)
        self.assertEqual(self.marks(), ["B-start", "B-end"])

    def give_up_then_return(self, age):
        self.jobs(3)
        self.assertEqual(self.finish(self.start(*self.mark("A", 0.2), wait="0.005"))[0], 75)
        b = self.start(*self.mark("B", 0.2), wait="1")
        self.waiting(b)
        if age:
            old = time.time() - age
            for name in os.listdir(os.path.join(self.state, "q")):
                path = os.path.join(self.state, "q", name)
                with open(path) as f:
                    if f.read().split()[0] == "1":
                        os.utime(path, (old, old))
        a = self.start(*self.mark("A", 0.2), wait="1")
        self.waiting(a)
        self.jobs(2)
        self.assertEqual((self.finish(a)[0], self.finish(b)[0]), (0, 0))
        return [m for m in self.marks() if m.endswith("start")]

    def test_place_kept_for_5_minutes(self):
        self.assertEqual(self.give_up_then_return(0), ["A-start", "B-start"])

    def test_place_lost_after_5_minutes(self):
        self.assertEqual(self.give_up_then_return(301), ["B-start", "A-start"])


    def test_signal_while_waiting_says_not_run(self):
        self.jobs(3)
        for number in (signal.SIGTERM, signal.SIGALRM):
            p = self.start("echo", "ran", wait="1")
            self.waiting(p)
            p.send_signal(number)
            code, out, err = self.finish(p)
            self.assertEqual((code, out), (128 + number, ""))
            self.assertTrue(err.startswith("error: fail: tests NOT run"), err)

    def other_waiter(self, age):
        os.makedirs(os.path.join(self.state, "q"), exist_ok=True)
        path = os.path.join(self.state, "q", "other")
        f = open(path, "w")
        self.addCleanup(f.close)
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write("0 waiting 0 123")
        f.flush()
        os.utime(path, (time.time() - age,) * 2)
        code = self.finish(self.start("echo", "ran", wait="0.005"))[0]
        f.close()
        return code

    def test_waiter_not_updated_for_60_seconds_is_ignored(self):
        self.assertEqual(self.other_waiter(0), 75)
        self.assertEqual(self.other_waiter(61), 0)


class Counting(Case):
    def test_running_job_counted_once(self):
        m = load_run()
        ps = "50 1 40:00 python3 mac-run.py -- bun test\n51 50 00:05 bun test a.test.ts\n"
        now = time.time()
        self.assertEqual(m.guard.count_jobs(m.with_running(ps, {50: now - 5})), 1)
        self.assertEqual(m.guard.count_jobs(m.with_running("", {50: now - 5})), 1)  # not yet visible in ps
        self.assertEqual(m.guard.count_jobs(m.with_running("", {50: now - 31 * 60})), 0)  # same 30 minute rule


if __name__ == "__main__":
    unittest.main()
