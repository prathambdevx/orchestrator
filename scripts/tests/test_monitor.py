"""Fixtures copy the real shapes with invented values. No real file, hook or process list is read."""
import collections, importlib.util, json, os, shutil, subprocess, sys, tempfile, time, unittest
from unittest import mock

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
import common
import guard

SID = "11111111-aaaa-bbbb-cccc-000000000001"
SID2 = "22222222-aaaa-bbbb-cccc-000000000002"
TOKEN = "ghp_" + "Ab3dEf6hIj9kLm2nOp5qRs8tUv1wXy4zQa7c"  # built at run time, not a real token


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(SCRIPTS, name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


rules = load("rules-check")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mon test ")  # a space in every path (matrix 22)
        self.addCleanup(shutil.rmtree, self.tmp)
        self.saved = dict(os.environ)
        self.addCleanup(self.restore)
        for k in list(os.environ):
            if k.startswith("MON_"):
                del os.environ[k]
        os.environ.update(MON_SESSIONS_DIR=self.p("sessions"), MON_PROJECTS_DIR=self.p("projects"), MON_REPOS_ROOT=self.p("Repos"),
                          MON_STATE_DIR=self.p("state"), MON_SESSIONS_CONFIG=self.p("sessions.json"), MON_LOAD="3")
        for d in ("sessions", "projects/proj", "Repos", "state"):
            os.makedirs(self.p(d))
        self.config([("Alpha", SID, ["repo-a"], ["companyOS-"]), ("Beta", SID2, ["repo-a"], ["enigma-ticket-desk"])])
        self.ps([(100, 1, 0.5, 300000, "09:00", "/Users/x/.local/bin/claude")])
        self.machine()

    def restore(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def p(self, *a):
        return os.path.join(self.tmp, *a)

    def write(self, rel, text, age=0):
        f = self.p(rel)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w") as fh:
            fh.write(text)
        if age:
            os.utime(f, (time.time() - age, time.time() - age))
        return f

    def config(self, rows):
        keys = ("name", "sessionId", "repos", "worktreePrefixes")
        self.write("sessions.json", json.dumps({"sessions": [dict(zip(keys, r)) for r in rows], "normalCommands": ["mcp", "caffeinate"]}))

    def ps(self, rows):
        os.environ["MON_PS_FILE"] = self.write("ps.txt", "".join(" %d %d %s %d %s %s\n" % r for r in rows))

    def machine(self, free=200000, inactive=200000, swap=1000.0, level=1, vm=None):
        vm = vm or ("Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages free: %d.\nPages active: 5.\n"
                    "Pages inactive: %d.\n" % (free, inactive))
        os.environ["MON_VM_STAT_FILE"] = self.write("vm.txt", vm)
        os.environ["MON_SYSCTL_FILE"] = self.write("swap.txt", "vm.swapusage: total = 8192.00M  used = %.2fM  free = 1.00M\n" % swap)
        os.environ["MON_PRESSURE_FILE"] = self.write("level.txt", "%d\n" % level)

    def session(self, pid, sid):
        self.write("sessions/%d.json" % pid, json.dumps({"pid": pid, "sessionId": sid, "cwd": self.p("Repos/repo-a"), "name": "n%d" % pid}))

    def script(self, name, *args, **env):
        cmd = [os.path.join(SCRIPTS, name)] if name.endswith(".sh") else [sys.executable, "-B", os.path.join(SCRIPTS, name)]
        r = subprocess.run(cmd + list(args), capture_output=True, text=True, env=dict(os.environ, **env), timeout=30)
        return r.returncode, r.stdout + r.stderr


class Sessions(Base):
    def test_dead_pid_and_absent_session_are_not_running(self):  # 1, 5
        self.session(999, SID)
        code, out = self.script("session-usage.py")
        self.assertIn("Alpha [11111111]: not running (pid 999 is gone)", out)
        self.assertIn("Beta [22222222]: not running", out)
        self.assertEqual(code, 1)

    def test_broken_and_partial_files_skipped_with_note(self):  # 2
        self.write("sessions/5.json", "{broken")
        self.write("sessions/6.json", '{"pid": 6}')
        self.session(100, SID)
        out = self.script("session-usage.py")[1]
        self.assertIn("5.json skipped", out)
        self.assertIn("6.json skipped", out)
        self.assertIn("Alpha [11111111]: pid 100", out)

    def test_reused_pid_is_not_the_session(self):  # 3
        self.ps([(100, 1, 0.5, 3000, "09:00", "/usr/bin/vim notes")])
        self.session(100, SID)
        self.assertIn("pid 100 is another program now", self.script("session-usage.py")[1])

    def test_process_gone_between_reads(self):  # 4
        procs = common.processes()
        kids = collections.defaultdict(list, {100: [101]})
        self.assertEqual(common.tree(100, procs, kids), [100])
        os.environ["MON_LSOF_FILE"] = self.write("lsof.txt", "")
        self.assertEqual(common.lsof_cwds([101]), {})

    def test_tree_sum_heavy_jobs_and_agents(self):  # 21
        self.ps([(100, 1, 1.0, 1048576, "09:00", "claude"), (101, 100, 5.0, 1048576, "01:00", "/x/java -cp maven-surefire.jar"),
                 (102, 100, 0.0, 10, "01:00", "zsh -c echo bun test"), (103, 102, 0.0, 10, "01:00", "bun test a.ts"),
                 (200, 1, 0.0, 7 * 1048576, "01:00", "claude")])
        self.session(100, SID)
        self.session(200, SID2)
        agents = "projects/proj/%s/subagents/" % SID
        self.write(agents + "agent-1.jsonl", "{}\n")
        self.write(agents + "agent-2.jsonl", "{}\n")
        self.write(agents + "agent-2.meta.json", '{"finished": true}')
        out = self.script("session-usage.py")[1]
        self.assertIn("Alpha [11111111]: pid 100, 4 processes, CPU 6%, RSS 2.0 GB, subagents active 1, "
                      "heavy jobs: mvn (pid 101), bun test (pid 103)", out)
        self.assertIn("Beta [22222222]: pid 200, 1 processes, CPU 0%, RSS 7.0 GB OVER 6 GB", out)


class Limits(Base):  # 6, 7
    def bad(self, load=3, rss=1.0, **kw):
        os.environ["MON_LOAD"] = str(load)
        self.session(100, SID)
        self.ps([(100, 1, 0.5, int(rss * 1048576), "09:00", "claude")])
        self.machine(**kw)
        return guard.check(collections.deque(maxlen=4))[0]

    def test_each_limit_under_and_over(self):
        gb = 65536  # pages in 1 GB
        self.assertEqual(self.bad(load=20, free=gb, inactive=gb, level=1, rss=6.0), {})
        self.assertIn("load", self.bad(load=20.1))
        self.assertIn("mem", self.bad(free=gb, inactive=gb - 1000))
        self.assertIn("pressure", self.bad(level=2))
        self.assertIn("rss:Alpha", self.bad(rss=6.1))

    def test_swap_growth_under_and_over(self):
        for end, over in ((1500.0, False), (1600.0, True)):
            swaps = collections.deque(maxlen=4)
            for s in (1000.0, 1000.0, 1000.0, end):
                self.machine(swap=s)
                bad = guard.check(swaps)[0]
            self.assertEqual("swap" in bad, over)

    def test_guard_alerts_again_at_30_and_sees_a_big_app(self):
        tab = common.Proc(1422, 1, 490.0, 5 * 1048576, 100, "Chrome")
        loads = iter([25, 26, 27, 28, 29, 35, 40, 45, 48])
        with mock.patch.object(common, "read_machine", lambda: (next(loads), 6.0, 3.0, 1)), \
             mock.patch.object(common, "live_sessions", lambda procs: ({}, [], [])), \
             mock.patch.object(common, "processes", lambda: {1422: tab}):
            w = guard.Watch()
            said = [out for out in (w.step() for _ in range(9)) if out]
        self.assertEqual(len(said), 2)
        self.assertIn("BIG PROCESS pid 1422 5.0 GB", said[0])
        self.assertIn("load 48.0 >= 30", said[1])

    def test_guard_three_minute_rule_and_recovery(self):
        os.environ["MON_LOAD"] = "25"
        w = guard.Watch()
        self.assertEqual([w.step() for _ in range(3)], [None] * 3)
        self.assertTrue(w.step().startswith("OVER LIMIT 3 min: load 25.0 > 20 | load 25.0, mem"))
        os.environ["MON_LOAD"] = "1"
        self.assertEqual([w.step() for _ in range(5)], [None] * 5)
        self.assertTrue(w.step().startswith("RECOVERED 5 min: "))

    def test_mac_health_ok_over_and_unreadable(self):
        self.session(100, SID)
        code, out = self.script("mac-health.sh")
        self.assertEqual(code, 0, out)
        self.assertIn("ok   load 3.0", out)
        code, out = self.script("mac-health.sh", MON_LOAD="30")
        self.assertEqual((code, "OVER load 30.0" in out), (1, True))
        self.machine(vm="nonsense")
        code, out = self.script("mac-health.sh")
        self.assertEqual(code, 2, out)
        self.assertIn("CHECK FAILED", out)
        self.assertNotIn("ok   ", out)

    def test_guard_once_bad_sysctl_is_exit_2(self):
        os.environ["MON_SYSCTL_FILE"] = self.write("bad.txt", "x")
        code, out = self.script("guard.py", "--once")
        self.assertEqual(code, 2, out)


class Leftovers(Base):
    def test_child_and_orphan_listed_system_process_not(self):  # 8
        self.session(100, SID)
        self.ps([(90, 1, 0, 10, "05:00:00", "-zsh launch.sh"), (100, 90, 0, 10, "05:00:00", "claude"), (101, 100, 0, 10, "03:00:00", "bun probe.ts --token " + TOKEN),
                 (102, 100, 0, 10, "01:00:00", "bun young.ts"), (103, 100, 0, 10, "03:00:00", "node some-mcp-server"),
                 (200, 1, 0, 10, "1-00:00:00", "node stale.js"), (300, 1, 0, 10, "05:00:00", "/usr/libexec/logd"),
                 (301, 1, 0, 10, "05:00:00", "/Applications/Notes.app/Contents/MacOS/Notes"),
                 (302, 1, 0, 10, "05:00:00", "node elsewhere.js")])
        os.environ["MON_LSOF_FILE"] = self.write("lsof.txt", "p90\nfcwd\nn%s\np101\nfcwd\nn%s\np200\nfcwd\nn/private/tmp/claude-501/x y\n"
                                                 "p302\nfcwd\nn/Users\np300\nfcwd\nn%s\n" % ((self.p("Repos/repo-a"),) * 3))
        code, out = self.script("leftovers.py")
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"pid 101, 3\.0 h, 0 MB, owner Alpha")
        self.assertRegex(out, r"pid 200, 24\.0 h, 0 MB, owner unknown, folder /private/tmp/claude-501/x y")
        for absent in ("pid 90", "pid 102", "pid 103", "pid 300", "pid 301", "pid 302", TOKEN):
            self.assertNotIn(absent, out)


class Worktrees(Base):
    def fake(self, body):
        return self.write("fake hook.py", "import sys\nassert sys.argv[1:] == ['--report']\n" + body)

    def test_owners_and_paths_with_spaces(self):  # 20, 22
        hook = self.fake("print('REMOVE  companyOS-base-wt-1: would remove (b, merged)')\n"
                         "print('KEEP    enigma-ticket-desk-wt/a b: 2 uncommitted')\n"
                         "print('KEEP    other: locked')\nprint('\\n1 to remove, 2 kept')\n")
        code, out = self.script("worktrees.sh", MON_WORKTREE_HOOK=hook)
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"Alpha \(1\):\n  REMOVE companyOS-base-wt-1")
        self.assertRegex(out, r"Beta \(1\):\n  KEEP   enigma-ticket-desk-wt/a b")
        self.assertRegex(out, r"owner unknown \(1\):\n  KEEP   other")

    def test_failed_report_is_exit_2(self):
        code, out = self.script("worktrees.sh", MON_WORKTREE_HOOK=self.fake("sys.exit(1)\n"))
        self.assertEqual((code, "CHECK FAILED" in out), (2, True))


class Hooks(Base):
    def test_missing_syntax_and_binary_and_never_runs(self):  # 9, 10
        marker = self.p("ran")
        good = self.write("h/good.py", "open(%r, 'w')\n" % marker)
        bad = self.write("h/bad.py", "def (:\n")
        self.write("h/agent-model-default.log", "2026-12-24T03:47:55 type=x\n")
        cmds = ["python3 '%s' --hook" % good, "python3 '%s'" % bad, "python3 /nope/gone.py",
                "nohup /bin/ls autoswitch >/dev/null 2>&1 &", "nohup /nope/claudex run &"]
        hooks = {"Stop": [{"hooks": [{"type": "command", "command": c} for c in cmds]}]}
        settings = self.write("settings.json", json.dumps({"hooks": hooks}))
        code, out = self.script("hooks-check.py", MON_SETTINGS=settings, MON_HOOKS_DIR=self.p("h"))
        self.assertEqual(code, 1, out)
        for want in ("BROKEN Stop bad.py: syntax error", "BROKEN Stop gone.py: file is missing",
                     "BROKEN Stop claudex: program is missing", "5 hook commands checked, 3 broken",
                     "log agent-model-default.log", "no log for 3 hooks"):
            self.assertIn(want, out)
        self.assertFalse(os.path.exists(marker), "a hook was executed")


class Loops(Base):
    def setup_loop(self, agent=True, age=3 * 3600):
        self.session(100, SID)
        self.write("Repos/repo-a/.claude/loops/feat-x.md", "goal", age=age)
        if agent:
            first = {"type": "user", "message": {"content": "update feat-x.md"}}
            self.write("projects/proj/%s/subagents/agent-1.jsonl" % SID, json.dumps(first) + "\n")

    def usage(self, tokens):
        record = {"type": "assistant", "isSidechain": False,
                  "message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": tokens}}}
        self.write("projects/proj/%s.jsonl" % SID, json.dumps(record) + "\n")

    def test_stall_with_agent_only(self):  # 11
        self.setup_loop()
        self.assertIn("STALL repo-a/feat-x.md", self.script("loops-check.py")[1])
        shutil.rmtree(self.p("projects/proj", SID))
        self.assertNotIn("STALL", self.script("loops-check.py")[1])

    def test_fresh_doc_is_not_a_stall(self):
        self.setup_loop(age=60)
        self.assertNotIn("STALL", self.script("loops-check.py")[1])

    def test_missing_and_empty_folder(self):  # 12
        self.assertIn("repo-a: loops folder is missing", self.script("loops-check.py")[1])
        os.makedirs(self.p("Repos/repo-a/.claude/loops"))
        self.assertIn("repo-a: loops folder is empty", self.script("loops-check.py")[1])

    def test_high_context_and_unknown(self):  # 13
        self.setup_loop(agent=False)
        self.assertIn("Alpha [11111111]: context unknown", self.script("loops-check.py")[1])
        self.usage(700000)
        code, out = self.script("loops-check.py")
        self.assertIn("context 700k tokens  HIGH", out)
        self.assertEqual(code, 1)
        self.write("Repos/repo-a/.claude/loops/handoff.md", "x")
        self.assertNotIn("HIGH", self.script("loops-check.py")[1])


def bash(cmd, branch="feat"):
    return {"type": "assistant", "gitBranch": branch, "timestamp": "2026-12-23T22:00:00.000Z",
            "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}}


def result(text):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "content": [{"type": "text", "text": text}]}]}}


def said(text, origin="human"):
    return {"type": "user", "origin": {"kind": origin}, "message": {"content": text}}


class Rules(Base):
    def found(self, record, in_agent=False, state=None):
        return [r for r, _ in rules.scan(record, state if state is not None else {}, in_agent, set())]

    def test_prose_is_not_a_command(self):  # 14
        prose = {"type": "assistant", "message": {"content": [{"type": "text", "text": "never pkill -f or git stash"}]}}
        for r in (prose, result("rule: pkill -f, git stash, git worktree remove --force")):
            self.assertEqual(self.found(r), [])
        for cmd in ('grep -rn "pkill -f" .', "echo 'git stash is banned' # pkill -f x",
                    "cat > f <<'EOF'\npkill -f x\ngit stash\nEOF\nls", 'git commit -m "no more git stash; pkill -f"',
                    "git stash list", "pkill -x vim"):
            self.assertEqual(self.found(bash(cmd)), [], cmd)

    def test_real_commands_are_flagged(self):  # 14
        for cmd in ("pkill -f 'bun test'", "cd /a && pkill -9 -f x", "bash -c 'pkill -f x'", "sleep 1; echo $(pkill -f x)",
                    "bash <<EOF\npkill -f x\nEOF"):
            self.assertEqual(self.found(bash(cmd)), ["pattern kill (pkill -f)"], cmd)
        for cmd in ("git stash", "git -C '/a b' stash push -m x", "FOO=1 git stash pop 2>&1 | tail"):
            self.assertEqual(self.found(bash(cmd)), ["git stash"], cmd)

    def test_builder_push(self):  # 15
        for cmd in ("git push origin main", "git push origin HEAD:master", "git -C /w push -u origin +refs/heads/main", "git push"):
            self.assertEqual(self.found(bash(cmd, "main"), in_agent=True), ["push to main/master by a builder"], cmd)
        self.assertEqual(self.found(bash("git push origin main", "main"), in_agent=False), [])
        for cmd in ("git push origin feat/main-fix 2>&1", "git push --dry-run origin main", "git -C /w push"):
            self.assertEqual(self.found(bash(cmd, "main"), in_agent=True), [], cmd)

    def test_forced_worktree_removal(self):  # 16
        self.assertEqual(self.found(bash("git worktree remove --force '/a b'")), ["forced worktree removal"])
        self.assertEqual(self.found(bash("git -C x worktree remove -f y")), ["forced worktree removal"])
        self.assertEqual(self.found(bash("git worktree remove y && git worktree prune")), [])

    def test_prod_write_needs_a_yes(self):
        cmd = bash("aws ecs update-service --profile bsc-prod --cluster c")
        flag = ["prod write without a yes (check by hand)"]
        self.assertEqual(self.found(cmd, state={}), flag)
        state = {}
        list(rules.scan(said("yes, do it"), state, False, set()))
        self.assertEqual(self.found(cmd, state=state), [])
        list(rules.scan(said("what does it cost?"), state, False, set()))
        list(rules.scan(said("yes", origin="peer"), state, False, set()))
        self.assertEqual(self.found(cmd, state=state), flag)
        for read in ("aws logs filter-log-events --profile bsc-prod --start-time 1", "curl -s https://api.prod.example/x",
                     "aws ecs update-service --profile bsc-uat"):
            self.assertEqual(self.found(bash(read), state={}), [], read)

    def test_token_flagged_without_value(self):  # 17
        out = list(rules.scan(result("remote https://x:%s@github.com" % TOKEN), {}, False, set()))
        self.assertEqual(out[0][0], "token-like string printed")
        self.assertIn("github-token, 40 characters, in a output", out[0][1])
        self.assertNotIn(TOKEN, str(out))
        clean = ("commit 3f786850e387550fdaab836f7e6dc881de23001b id 7fd8c07a-b180-4cff-8269-23a8541545c5 "
                 "/Users/x/Desktop/Repos/a-very-long-folder/src/thing.py ghp_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx")
        self.assertEqual(self.found(result(clean)), [])
        short = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyMSJ9.c2lnbmF0dXJlMTI"  # test-sized signature
        self.assertEqual(self.found(result(short)), [])
        self.assertNotIn("eyJ", common.redact("echo " + short))

    def test_redaction_of_commands(self):
        for c in ("curl -H 'Authorization: Bearer abc123def456' u", "PGPASSWORD=hunter22 psql", "curl -u me:hunter22 u",
                  "git push https://me:hunter22@h/x", "echo " + TOKEN):
            out = common.redact(c)
            self.assertFalse(any(s in out for s in ("abc123def456", "hunter22", TOKEN)), out)
        self.assertLessEqual(len(common.redact("x " * 200)), 80)
        for c, secret in (("AWS_SECRET_ACCESS_KEY=ab/cd+ef x", "ab/cd"), ("DB_PASS='p q' x", "p q"), ("ENCRYPTION_KEY=zz99 x", "zz99"), ("mysql -u root -phunter2 db", "hunter2")):
            self.assertNotIn(secret, common.redact(c))

    def transcript(self, records, tail=""):
        lines = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records)
        return self.write("projects/proj/%s.jsonl" % SID, lines + tail)

    def run_rules(self):
        self.write("projects/proj/%s.jsonl" % SID2, "")
        return self.script("rules-check.py")

    def test_incremental_half_line_and_truncation(self):  # 18, 19, 21
        half = json.dumps(bash("git stash"), separators=(",", ":"))
        f = self.transcript([bash("pkill -f a")], half[:40])
        code, out = self.run_rules()
        self.assertEqual(code, 1, out)
        self.assertIn("Alpha [11111111] 24/12 3:30 AM IST | pattern kill (pkill -f) | proj/%s.jsonl:1 | pkill -f a" % SID, out)
        self.assertNotIn("git stash", out)
        code, out = self.run_rules()
        self.assertEqual((code, "No rule breaks" in out), (0, True), out)
        with open(f, "a") as fh:
            fh.write(half[40:] + "\n")
        out = self.run_rules()[1]
        self.assertIn("git stash | proj/%s.jsonl:2" % SID, out)
        self.assertNotIn("pkill", out)
        self.transcript([bash("git worktree remove --force x")])  # shorter than the saved offset
        self.assertIn("forced worktree removal | proj/%s.jsonl:1" % SID, self.run_rules()[1])

    def test_subagent_files_and_repeat_token(self):  # 15, 19
        self.transcript([result(TOKEN), result(TOKEN)])
        push = json.dumps(bash("git push origin main"), separators=(",", ":"))
        self.write("projects/proj/%s/subagents/agent-1.jsonl" % SID, push + "\n")
        out = self.run_rules()[1]
        self.assertEqual(out.count("token-like"), 1, out)
        self.assertIn("push to main/master by a builder", out)
        self.assertNotIn(TOKEN, out)
        with open(self.p("state/rules.json")) as fh:
            self.assertNotIn(TOKEN, fh.read())

    def test_missing_transcript_is_exit_2(self):
        code, out = self.script("rules-check.py")
        self.assertEqual((code, "CHECK FAILED for Alpha" in out), (2, True), out)


if __name__ == "__main__":
    unittest.main()
