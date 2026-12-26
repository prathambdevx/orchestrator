#!/usr/bin/env python3
# Tests pipe hook JSON into the script; every measured value and path is faked, so nothing heavy runs.
import fcntl, json, os, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.environ.get("HOOK_UNDER_TEST") or os.path.join(HERE, "mac-guard.py")
GIB = 1024**3
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def vmstat(free_bytes):
    pages = free_bytes // 16384
    return ("Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
            f"Pages free:          {pages // 2}.\nPages active:        900000.\n"
            f"Pages inactive:      {pages - pages // 2}.\n")


def job_lines(count, age="01:00"):
    return "".join(f"{100 + i} 1 {age} bun test f{i}.test.ts\n" for i in range(count))


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.log = os.path.join(self.dir, "log")
        self.off = os.path.join(self.dir, "off")

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def run_hook(self, command="mvn test", load=1.0, mem=8 * GIB, disk=50 * 10**9, jobs=0, ps=None,
                 stdin=None, tool="Bash", env=None):
        e = {k: v for k, v in os.environ.items() if not k.startswith("MAC_GUARD")}
        e.update(HOME=self.dir, MAC_GUARD_LOAD=str(load), MAC_GUARD_DISK_FREE=str(disk), MAC_GUARD_LOG=self.log,
                 MAC_GUARD_OFF=self.off, MAC_GUARD_VMSTAT_FILE=self.write("vm", vmstat(mem)),
                 MAC_GUARD_PS_FILE=self.write("ps", job_lines(jobs) if ps is None else ps),
                 MAC_GUARD_QUEUE=os.path.join(self.dir, "queue"))
        e.update(env or {})
        if stdin is None:
            stdin = json.dumps({"session_id": "abc-123", "tool_name": tool, "tool_input": {"command": command}})
        p = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True, env=e, timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")
        if not p.stdout:
            return None
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual((out["hookEventName"], out["permissionDecision"]), ("PreToolUse", "deny"))
        return out["permissionDecisionReason"]

    def logged(self):
        if not os.path.exists(self.log):
            return ""
        with open(self.log) as f:
            return f.read()


class Limits(Case):
    def test_load(self):
        self.assertIsNone(self.run_hook(load=20))
        self.assertIn("load is 20.1", self.run_hook(load=20.1))

    def test_memory(self):
        self.assertIsNone(self.run_hook(mem=2 * GIB))
        self.assertIn("memory", self.run_hook(mem=2 * GIB - 32768))

    def test_disk(self):
        self.assertIsNone(self.run_hook(disk=5 * 10**9))
        self.assertIn("disk", self.run_hook(disk=5 * 10**9 - 1))

    def test_a_run_bound_for_the_test_server_is_still_limited(self):
        base = os.path.join(self.dir, "companyOS-base")
        os.makedirs(os.path.join(self.dir, ".config", "remote-test"))
        os.makedirs(base)
        self.write(".config/remote-test/config.json", "{}")
        stdin = json.dumps({"session_id": "abc-123", "tool_name": "Bash", "cwd": base,
                            "tool_input": {"command": "ALLOW_FULL_SUITE=1 bun test"}})
        os.makedirs(os.path.join(self.dir, ".local", "bin"))
        self.write(".local/bin/remote-test", "")
        reason = self.run_hook(stdin=stdin, jobs=9) or ""  # still refused over the limit
        self.assertIn("run this without mac-run, it goes to the test server", reason)
        self.assertNotIn("mac-run.py", reason)
        server = reason.split("needs no Mac slot: ", 1)[-1]
        self.assertIn("/.local/bin/remote-test --timeout", server)
        self.assertIsNone(self.run_hook(server, load=99, mem=0, disk=0, jobs=9))  # the printed command itself passes

    def ticket(self, state, live, age=0):
        os.makedirs(os.path.join(self.dir, "queue", "q"), exist_ok=True)
        path = os.path.join(self.dir, "queue", "q", f"{state}{live}{age}")
        f = open(path, "w")
        self.addCleanup(f.close)
        f.write(f"1 {state} 0 123")
        f.flush()
        os.utime(path, (time.time() - age,) * 2)
        if live:
            fcntl.flock(f, fcntl.LOCK_EX)
        else:
            f.close()

    def test_direct_run_refused_while_a_live_waiter_is_queued(self):
        self.ticket("waiting", False)  # a dead waiter does not hold anyone back
        self.ticket("running", True)
        self.ticket("waiting", True, age=61)  # nor does one that stopped updating its ticket
        self.assertIsNone(self.run_hook())
        self.ticket("waiting", True)
        self.assertIn("1 command(s) are waiting in the mac-run queue", self.run_hook() or "")
        self.assertIsNone(self.run_hook("python3 ~/.claude/hooks/mac-run.py -- mvn test"))
        self.assertIsNone(self.run_hook("ls bun"))

    def test_background_suggested_only_for_bun_test_in_the_main_session(self):
        def reason(command, **extra):
            stdin = json.dumps({"session_id": "a", "tool_name": "Bash", "tool_input": {"command": command}, **extra})
            return self.run_hook(stdin=stdin, load=99)
        self.assertIn("in the background", reason("bun test a.test.ts"))
        self.assertNotIn("background", reason("bun test a.test.ts", agent_id="x1"))
        self.assertNotIn("background", reason("mvn test"))

    def test_jobs(self):
        self.assertIsNone(self.run_hook(jobs=2))
        self.assertIn("3 heavy jobs", self.run_hook(jobs=3))

    def test_reason_text_for_load_memory_and_slots(self):
        for kwargs, named in (({"load": 30}, "load is 30.0 (limit 20)"), ({"mem": 0}, "(minimum 2 GB)"), ({"jobs": 3}, "(limit 3)")):
            r = self.run_hook(**kwargs)
            for part in (named, "python3 ~/.claude/hooks/mac-run.py -- <command>", "Do not retry it directly.",
                         "report the test as NOT run, with this reason. Do not work around this check."):
                self.assertIn(part, r)
            self.assertNotIn(".off", r)
            self.assertNotIn("sleep 110", r)

    def test_reason_text_for_disk(self):
        r = self.run_hook(disk=0, load=99)  # disk wins: waiting cannot fix it
        self.assertIn("(minimum 5 GB). Waiting will not help. Report it now: the disk needs a cleanup.", r)
        self.assertNotIn("sleep", r)
        self.assertNotIn("mac-run", r)

    def test_mac_run_is_never_blocked(self):
        for command in ("python3 ~/.claude/hooks/mac-run.py -- bun test a.test.ts", "cd /x && python3 ~/.claude/hooks/mac-run.py --max-wait 5 -- mvn test | tail",
                        "X=1 timeout 600 python3 ~/.claude/hooks/mac-run.py -- bash -c 'mvn test'",
                        f'python3 ~/.claude/hooks/mac-run.py -- "{CHROME}" --headless x'):
            self.assertIsNone(self.run_hook(command, load=99, mem=0, disk=0, jobs=9), command)
        self.assertIsNotNone(self.run_hook("python3 ~/.claude/hooks/mac-run.py -- true && mvn test", load=99))
        self.assertIsNone(self.run_hook(ps="1 0 01:00 python3 /a/mac-run.py -- bun test\n" * 9))  # a waiter holds no slot


HEAVY = [
    "bun test", "bun test src/a.test.ts", "cd /x && bun test a.test.ts", "cd /x; bun test", "true || bun test",
    "echo a | xargs bun test", "(cd /x && bun test)", "echo a\nbun test", "env X=1 bun test", "X=1 Y='a b' bun test",
    "timeout 600 bun test", "timeout -k 5 600 bun test", "gtimeout --signal=KILL 9 mvn test", "nice -n 10 mvn verify",
    "nice mvn test", "nohup mvn test > out.log 2>&1 &", "time mvn -q test", "bash -c 'mvn test'",
    "bash -lc \"cd /x && ./mvnw verify\"", "zsh -c 'bun test'", "mvn test", "mvn -q -o test -Dtest=FooTest", "./mvnw test",
    "/opt/homebrew/bin/mvn -V package", "JAVA_HOME=$(/usr/libexec/java_home -v 21) mvn test", "mvnw clean install",
    "bash slot.sh 170 bun test src/setup/discover", "bash -x /a/slot.sh 170 bun test", "sh /a/slot.sh mvn -q test", "zsh s ./mvnw verify",
    "./slot.sh 170 bun test", "cd /x && timeout 900 bash $S/slot.sh 170 bun test a.test.ts", f'bash slot.sh "{CHROME}" --headless x', "mvn clean package",
    "perl -e 'alarm 170; exec @ARGV' bun test a.test.ts", "cd /x && perl -e 'alarm shift; exec @ARGV' 170 bun test a.test.ts 2>&1 | tail",
    "perl -e 'alarm 9; exec(@ARGV) or die' -- mvn test", "/usr/bin/time mvn test", "/usr/bin/time -l bun test", "time -p mvn test",
    "if mvn -q compile; then echo ok; fi", "for i in 1 2; do bun test $i; done", "files=(a.test.ts b.test.ts); bun test $files",
    "~/.bun/bin/bun test", "bun --cwd /x test", "out=$(mvn test 2>&1)", "echo \"$(bun test)\"", "2>&1 mvn test",
    "mvn test 2>&1 | tail -20", "cd /x &&\\\n  mvn test", "cat <<EOF > f\nhello\nEOF\nmvn test", "{ mvn test; }",
    f'"{CHROME}" --headless --screenshot=a.png http://x', f'"{CHROME}" --headless=new --dump-dom f.html',
    CHROME.replace(" ", "\\ ") + " --headless x", "chromium --disable-gpu --headless x",
    f'CHROME="{CHROME}"; "$CHROME" --headless x', f'C="{CHROME}"\ntimeout 30 "${{C}}" --headless x',
    "chrome-headless-shell --screenshot x", "case $x in a) mvn test;; esac",
    "f() { mvn test; }; f", "[[ -f pom.xml ]] && mvn test", "for ((i=0;i<2;i++)); do mvn test; done",
]

MENTIONS = [
    "echo mvn test", "echo 'run; bun test'", 'echo "a && mvn test"', "grep -rn 'bun test' .", "rg \"mvn verify|bun test\" src",
    "git commit -m 'fix: run bun test && mvn test'", 'git commit -m "docs\n\nmvn test passes; bun test too"',
    "git commit -m \"$(cat <<'EOF'\nfix (x)\n\nmvn test\nbun test; don't\nEOF\n)\"",
    "cat > run.sh <<'EOF'\n#!/bin/sh\nmvn test\nEOF", "cat <<-END\n\tbun test\n\tEND\nls", "python3 - <<PY\nprint('x')\nmvn test\nPY",
    "ps aux | grep mvn", "ps -axo command | grep -E 'bun test|mvn'", "pgrep -fl 'bun test'", "which mvn", "command -v mvn",
    "mvn -v", "mvn --version", "./mvnw --help", "bun test --help", "bun run build", "bun install", "bun run test.ts",
    "ls # ; mvn test", "ls\n# mvn test", "tools=(mvn gradle); echo $tools", "case $t in mvn) echo;; bun|chrome) echo;; esac",
    "for t in mvn bun; do which $t; done", 'open -na "Google Chrome" --args --profile-directory="Profile 1" http://x',
    f'"{CHROME}" http://x', f'"{CHROME}" --version', "echo --headless chrome", "cat mvn.log", "cd ~/bun && ls test",
    "ssh box 'cd app && mvn test'", "gh issue create --title 'x' --body 'Tests: (bun test) | mvn test'",
    "echo \\`mvn test\\`", "echo $((1<<2)) bun", "printf '%s\\n' mvn", "man mvn", "echo x > mvn", "git log --grep='bun test'",
    "test -f mvnw && echo yes",
    "bash notify.sh 'bun test passed; mvn test too'", "./search.sh \"mvn verify\" docs", "bash slot.sh 170 echo done", "bash run.sh --grep 'bun test'",
    "bash post.sh mvn", "mvn clean", "./mvnw -q clean", "mvn help:evaluate -Dexpression=project.version -q -DforceStdout", "mvn -f x/pom.xml dependency:tree",
    "mvn -pl api clean help:effective-pom", "bash slot.sh 170 mvn clean",
    "mvn spring-boot:run", "./mvnw -q spring-boot:run -Dspring-boot.run.profiles=local", "mvn dependency:build-classpath -Dmdep.outputFile=cp.txt",
    "perl -e 'alarm 170; exec @ARGV' git log --grep 'bun test'", "perl -e 'print 1' bun test", "perl -e 'alarm 5; exec @ARGV' echo mvn test", "/usr/bin/time ls mvn", "ls chrome/ && echo \"it's fine\"", "[[ -x ./mvnw ]] || echo none",
    "[[ $x =~ (mvn|bun) ]] && echo y", "if [[ -n $x && mvn == $y ]]; then ls; fi", "ls *(mvn|chrome)*", "mvn -version",
]


class Commands(Case):
    def test_heavy(self):
        for command in HEAVY:
            with self.subTest(command=command):
                self.assertIsNotNone(self.run_hook(command, load=99))

    def test_mentions_over_all_limits(self):
        for command in MENTIONS:
            with self.subTest(command=command):
                self.assertIsNone(self.run_hook(command, load=99, mem=0, disk=0, jobs=9))

    def test_normal_command_over_all_limits(self):
        for command in ("ls -la", "git status", "rm -rf x"):
            self.assertIsNone(self.run_hook(command, load=99, mem=0, disk=0, jobs=9))


class FailOpen(Case):
    def test_bad_input(self):
        for stdin in ("", "not json mvn test", "[]", "{}", '{"tool_name":"Bash"}', '{"tool_name":"Bash","tool_input":null}',
                      '{"tool_name":"Bash","tool_input":{}}', '{"tool_name":"Bash","tool_input":{"command":5}}'):
            with self.subTest(stdin=stdin):
                self.assertIsNone(self.run_hook(load=99, stdin=stdin))

    def test_non_bash_tool(self):
        self.assertIsNone(self.run_hook(tool="Write", load=99))

    def test_ps_and_vmstat_failing(self):
        gone = os.path.join(self.dir, "missing")
        self.assertIsNone(self.run_hook(env={"MAC_GUARD_PS_FILE": gone, "MAC_GUARD_VMSTAT_FILE": gone}))
        junk = self.write("junk", "garbage\n")
        self.assertIsNone(self.run_hook(env={"MAC_GUARD_PS_FILE": junk, "MAC_GUARD_VMSTAT_FILE": junk}))
        self.assertIn("load", self.run_hook(load=99, env={"MAC_GUARD_VMSTAT_FILE": gone}))
        self.assertIn("heavy jobs", self.run_hook(jobs=3, env={"MAC_GUARD_VMSTAT_FILE": gone}))

    def test_unreadable_load_and_disk(self):
        self.assertIsNone(self.run_hook(load="x", disk="y"))

    def test_off_switch(self):
        self.write("off", "")
        self.assertIsNone(self.run_hook(load=99, mem=0, disk=0, jobs=9))

    def test_unparseable_quotes(self):
        for command in ("mvn test 'oops", 'echo "mvn test', "mvn test $(", "mvn test `"):
            with self.subTest(command=command):
                self.assertIsNone(self.run_hook(command, load=99))

    def test_very_long_command(self):
        self.assertIsNone(self.run_hook("echo " + "mvn " * 20000, load=99))
        self.assertIsNotNone(self.run_hook("echo " + "a; " * 10000 + "mvn test", load=99))
        self.assertIsNone(self.run_hook("echo " + "$(" * 3000 + "mvn" + ")" * 3000, load=99))

    def test_unwritable_log_still_blocks(self):
        self.assertIsNotNone(self.run_hook(load=99, env={"MAC_GUARD_LOG": self.dir}))


class Log(Case):
    def test_block_logs_one_line_without_command(self):
        self.run_hook("TOKEN=s3cret mvn test", load=25)
        self.assertRegex(self.logged(), r"^\d\d/\d\d/\d{4} \d\d:\d\d:\d\d [AP]M IST session=abc-123 limit=load value=25.0\n$")
        self.assertNotIn("s3cret", self.logged())

    def test_allow_logs_nothing(self):
        self.run_hook()
        self.run_hook("ls", load=99)
        self.assertEqual(self.logged(), "")


class Jobs(Case):
    def test_counted_processes(self):
        maven = "/usr/bin/java -classpath /m/boot/plexus-classworlds.jar org.codehaus.plexus.classworlds.launcher.Launcher test"
        ps = (f"10 1 01:00 {maven}\n11 10 01:00 /usr/bin/java -jar /x/surefirebooter.jar\n20 1 01:00 {CHROME} --headless --screenshot=a\n"
              f"21 20 01:00 {CHROME} Helper --type=renderer --headless\n30 1 01:00 /Users/a/.bun/bin/bun test a.test.ts\n"
              f"31 30 01:00 bun test child.test.ts\n32 30 01:00 /bin/sh -c x\n33 32 01:00 {CHROME} --headless\n")
        self.assertIn("3 heavy jobs", self.run_hook(ps=ps))

    def test_processes_that_are_not_jobs(self):
        ps = (f"1 0 01:00 {CHROME}\n2 1 01:00 {CHROME} Helper --type=gpu-process\n3 0 01:00 /bin/zsh -c eval 'bun test a'\n"
              "4 0 01:00 grep bun test\n5 0 01:00 /usr/bin/java -jar server.jar\n6 0 01:00 bun run server.ts\n7 0 01:00 vim /a/chrome --headless\n"
              "8 0 01:00 node mcp.js --headless\n9 0 01:00 claude -p run mvn test\n")
        self.assertIsNone(self.run_hook(ps=ps * 3))

    def test_waiting_slot_and_light_maven_not_counted(self):
        java = "/usr/bin/java -classpath /m/plexus-classworlds.jar org.codehaus.plexus.classworlds.launcher.Launcher"
        ps = (f"10 1 01:00 bash /s/slot.sh 170 bun test a\n11 1 01:00 /bin/sh /s/slot.sh mvn test\n12 1 01:00 bash /s/slot.sh {CHROME} --headless\n"
              f"13 10 01:00 sleep 5\n14 1 01:00 {java} clean\n15 1 01:00 {java} -q dependency:tree\n16 1 01:00 {java} help:evaluate\n")
        self.assertIsNone(self.run_hook(ps=ps))

    def test_old_jobs_not_counted(self):
        for age in ("00:05", "29:59", "30:00"):
            self.assertIn("3 heavy jobs", self.run_hook(ps=job_lines(3, age)), age)
        for age in ("30:01", "02:00:00", "3-01:02:03"):
            self.assertIsNone(self.run_hook(ps=job_lines(3, age)), age)

    def test_old_job_does_not_free_the_load_limit(self):
        self.assertIn("load", self.run_hook(load=30, ps=job_lines(3, "02:00:00")))


if __name__ == "__main__":
    unittest.main()
