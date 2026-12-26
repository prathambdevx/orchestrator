import unittest
from unittest import mock

import common, relief


def P(pid, ppid, cmd, age=1000, cpu=0.0):
    return common.Proc(pid, ppid, cpu, 1000, age, cmd)


def table(*ps):
    return {p.pid: p for p in ps}


CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


class Match(unittest.TestCase):
    def test_only_real_test_runs_match(self):
        self.assertTrue(relief.is_bun_test("bun test a.test.ts"))
        self.assertFalse(relief.is_bun_test("/bin/zsh -c bun test a.test.ts"))
        self.assertFalse(relief.is_bun_test("bun server.ts"))
        self.assertTrue(relief.is_maven_test("mvn -q verify"))
        self.assertFalse(relief.is_maven_test("mvn verify deploy:deploy"))
        self.assertFalse(relief.is_maven_test("java -jar app.jar test"))

    def test_newest_test_run_first_and_only_owned(self):
        procs = table(P(10, 1, "/x/claude"), P(11, 10, "bun test old", age=900), P(12, 10, "bun test new", age=5), P(20, 1, "bun test orphan"))
        self.assertEqual([p.pid for p in relief.test_runs(procs)], [12, 11])


class Safety(unittest.TestCase):
    def left(self, procs, cwds, live=None):
        with mock.patch.object(common, "lsof_cwds", return_value=cwds), \
                mock.patch.object(common, "live_sessions", return_value=(live or {}, {}, [])):
            return [p.pid for p in relief.leftovers(procs)]

    def test_only_a_process_of_a_session_proven_dead_is_a_leftover(self):
        dead, alive = "/private/tmp/claude-501/p/11111111-1111-1111-1111-111111111111/scratchpad", "/private/tmp/claude-501/p/22222222-2222-2222-2222-222222222222/scratchpad"
        procs = table(P(20, 1, "bun test dead"), P(21, 1, "bun test young", age=30), P(22, 1, "python3 -m http.server"),
                      P(23, 1, CHROME + " --headless=new --user-data-dir=" + dead + "/chr"), P(24, 1, CHROME + " --headless=new --user-data-dir=/tmp/chr"),
                      P(25, 1, "bun test his --watch"), P(26, 1, "bun test worktree"), P(27, 1, "bun test short"), P(28, 1, "node /srv/session-manager.js"))
        cwds = {20: dead, 21: dead, 22: alive, 25: "/Users/x/Desktop/Repos/r", 26: "/Users/x/Desktop/Repos/r-wt-a", 27: "/private/tmp/claude-501/s/123/scratchpad"}
        self.assertEqual(self.left(procs, cwds, {"22222222-2222-2222-2222-222222222222": {}}), [20, 23])

    def test_test_inside_a_deploy_is_never_stopped(self):
        procs = table(P(10, 1, "/x/claude"), P(11, 10, "bash scripts/deploy.sh prod"), P(12, 11, "bun test a"))
        self.assertEqual(relief.test_runs(procs), [])
        self.assertFalse(relief.is_maven_test("mvn flyway:migrate verify"))
        self.assertFalse(relief.is_maven_test("mvn verify exec:java"))

    def test_window_needs_ten_idle_minutes_and_not_in_front(self):
        def may(age, focused="/dev/ttys9", status="idle"):
            d = {"pid": 1, "sessionId": "s", "status": status, "statusUpdatedAt": (common.now() - age) * 1000}
            with mock.patch.object(relief.windows, "refusal", return_value=""), mock.patch.object(common, "sh", return_value="ttys1\n"):
                return relief.may_close(d, {}, focused)
        self.assertTrue(may(900))
        self.assertFalse(may(30))
        self.assertFalse(may(900, "/dev/ttys1"))
        self.assertFalse(may(900, ""))
        self.assertFalse(may(900, status="shell"))

    def test_no_call_check_means_on_a_call(self):
        with mock.patch.object(common, "sh", return_value=""):
            self.assertTrue(relief.on_a_call())

    def test_chrome_and_slack_stay_during_a_call(self):
        procs = table(P(31, 1, "/Applications/Slack.app/Contents/MacOS/Slack"), P(32, 1, CHROME))
        with mock.patch.object(relief, "idle_sessions", return_value=[]):
            with mock.patch.object(relief, "CALL_CHECK_TESTED", True):
                self.assertEqual(relief.candidates(procs, 4, 0.5, "x", True), [])
            self.assertEqual(relief.candidates(procs, 4, 0.5, "x", False), [])  # untested check: they stay

    def test_a_broken_step_or_log_does_not_stop_the_rest(self):
        procs = table(P(32, 1, CHROME))
        with mock.patch.object(relief, "idle_sessions", side_effect=ValueError), mock.patch("builtins.print"), \
                mock.patch.object(relief, "CALL_CHECK_TESTED", True):
            self.assertEqual([c[1] for c in relief.candidates(procs, 4, 0.5, "x", False)], [6])
        with mock.patch("builtins.open", side_effect=OSError), mock.patch("builtins.print"), \
                mock.patch.object(relief.subprocess, "run", side_effect=relief.subprocess.TimeoutExpired("o", 5)):
            relief.tell("x")


class Order(unittest.TestCase):
    def setUp(self):
        t = mock.patch.object(relief, "CALL_CHECK_TESTED", True)
        t.start()
        self.addCleanup(t.stop)
        self.procs = table(P(10, 1, "/x/claude"), P(12, 10, "bun test new", age=5), P(20, 1, "bun test orphan"),
                           P(30, 1, "/Applications/Raycast.app/Contents/MacOS/Raycast"),
                           P(31, 1, "/Applications/Slack.app/Contents/MacOS/Slack"), P(32, 1, CHROME))
        p = mock.patch.object(relief, "idle_sessions", return_value=["A"])
        p.start()
        self.addCleanup(p.stop)
        for name, value in (("lsof_cwds", {20: "/private/tmp/claude-501/p/11111111-1111-1111-1111-111111111111/x"}), ("live_sessions", ({}, {}, []))):
            q = mock.patch.object(common, name, return_value=value)
            q.start()
            self.addCleanup(q.stop)

    def steps(self, level=4, mem=0.5, front="Finder", call=False):
        return [c[1] for c in relief.candidates(self.procs, level, mem, front, call)]

    def test_order(self):
        self.assertEqual(self.steps(), [1, 2, 3, 4, 5, 6])

    def test_chrome_only_when_memory_is_short(self):
        self.assertNotIn(6, self.steps(level=2, mem=3))

    def test_extra_app_in_use_is_kept(self):
        self.assertNotIn(4, self.steps(front='"LSDisplayName"="Raycast"'))

    def run_watch(self, times, level=4):
        done = []
        w = relief.Relief(act=lambda how: done.append(how) or "ok", say=lambda line: None)
        for t in times:
            w.step(t, level, 0.5 if level >= 4 else 4, 50, 1.0, self.procs, "Finder")
        return done

    def test_waits_two_minutes_then_one_step_at_a_time(self):
        self.assertEqual(self.run_watch([0, 30, 60, 90]), [])
        self.assertEqual(self.run_watch([0, 30, 60, 90, 120]), [("kill", 20, "bun test orphan")])
        self.assertEqual(self.run_watch([0, 120, 150, 180]), [("kill", 20, "bun test orphan"), ("window", "A")])

    def test_calm_mac_closes_nothing(self):
        self.assertEqual(self.run_watch([0, 120, 240], level=1), [])

    def test_disk_rule_needs_growing_swap(self):
        self.assertEqual(relief.emergency(1, 4, 5, [1.0, 1.0]), "")
        self.assertTrue(relief.emergency(1, 4, 5, [1.0, 2.0]))


if __name__ == "__main__":
    unittest.main()
