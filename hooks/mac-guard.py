#!/usr/bin/env python3
# PreToolUse on Bash: deny a new heavy job (bun test, mvn, headless Chrome) when the Mac is short of CPU, memory, disk or job slots.
import fcntl, json, os, re, sys, time

MAX_LOAD, MIN_FREE_MEM, MIN_FREE_DISK, MAX_JOBS = 20, 2 * 1024**3, 5 * 10**9, 3
MAX_AGE = 30 * 60  # an older job is stuck or idle and holds no slot
STALE_TICKET = 60  # a mac-run waiter updates its ticket every 15 s; an older ticket holds nobody back
FAST = re.compile(r"bun|mvn|chrom|headless", re.I)  # no match means not heavy, so nothing else runs
PLAIN = re.compile(r"[^\s'\"\\$`;&|()<>#]+")
CHROMES = {"google chrome", "google chrome canary", "google chrome for testing", "chromium", "chrome",
           "chromium-browser", "google-chrome", "chrome-headless-shell", "headless_shell"}
SHELL_ONLY = {"chrome-headless-shell", "headless_shell"}
KEYWORDS = {"if", "then", "else", "elif", "while", "until", "do", "!", "{", "}", "nohup", "exec", "builtin", "noglob"}
# Wrapper name -> its options that take a separate value.
WRAPPERS = {"env": {"-u", "-C", "-S"}, "timeout": {"-s", "-k", "--signal", "--kill-after"},
            "gtimeout": {"-s", "-k", "--signal", "--kill-after"}, "nice": {"-n"}, "sudo": {"-u", "-g"},
            "xargs": {"-n", "-P", "-I", "-L", "-s", "-E"}, "caffeinate": {"-t", "-w"}, "stdbuf": {"-i", "-o", "-e"},
            "command": set(), "arch": set(), "time": {"-o"}}
ASSIGN = re.compile(r"^([A-Za-z_]\w*)\+?=(.*)$", re.S)


class Lexer:
    """Splits shell text into simple commands (lists of unquoted words); heredoc bodies, comments and arrays are data."""

    def __init__(self, text):
        self.s, self.i, self.commands = text, 0, []

    def parse(self, end=None, depth=0):
        if depth > 20:
            raise ValueError("too deep")
        s, n = self.s, len(self.s)
        words, word, heredocs = [], None, []
        cases = []  # one flag per open `case`: True while reading a pattern
        redirect = False

        def push():
            nonlocal word, words, redirect
            if word is None:
                return
            if redirect:
                redirect = False
            elif word == "[[" and all(w in KEYWORDS for w in words):
                self.i = s.index("]]", self.i) + 2  # a test expression runs no command
            elif word == "esac" and cases and not words:
                cases.pop()
            else:
                words.append(word)
                if word == "in" and words[0] == "case" and len(words) == 3:
                    cases.append(True)
                    words = []
            word = None

        def finish():
            nonlocal words, redirect
            push()
            if words and not (cases and cases[-1]):
                self.commands.append(words)
            words, redirect = [], False

        while self.i < n:
            c = s[self.i]
            m = PLAIN.match(s, self.i)
            if m:
                word = (word or "") + m.group()
                self.i = m.end()
                continue
            self.i += 1
            if c == end and not (c == ")" and cases and cases[-1]):
                finish()
                return
            if c in " \t\r":
                push()
            elif c == "\\":
                if self.i < n and s[self.i] != "\n":
                    word = (word or "") + s[self.i]
                self.i += 1
            elif c == "'":
                j = s.index("'", self.i)
                word = (word or "") + s[self.i:j]
                self.i = j + 1
            elif c == '"':
                word = (word or "") + self.double_quoted(depth)
            elif c in "$`":
                word = (word or "") + self.expansion(c, depth)
            elif c == "#":
                if word is None:
                    j = s.find("\n", self.i)
                    self.i = n if j < 0 else j
                else:
                    word += c
            elif c == "\n":
                finish()
                for delim, strip in heredocs:
                    self.skip_heredoc(delim, strip)
                heredocs = []
            elif c in "<>":
                if word is not None and word.isdigit():
                    word = None
                push()
                if s.startswith("<<", self.i - 1) and not s.startswith("<<<", self.i - 1):
                    strip = s.startswith("-", self.i + 1)
                    self.i += 2 if strip else 1
                    heredocs.append((self.delimiter(), strip))
                    continue
                if s.startswith("(", self.i):  # process substitution runs a command
                    self.i += 1
                    self.parse(")", depth + 1)
                    continue
                while self.i < n and s[self.i] in "<>&|":
                    self.i += 1
                redirect = True
            elif c == "&" and s.startswith(">", self.i):
                push()
            elif c == "(":
                if word is not None and s.startswith(")", self.i):  # `f()`: drop the name, keep the body
                    word, words, self.i = None, [], self.i + 1
                elif word is not None:  # array or glob group: not a subshell
                    self.skip_array(depth)
                elif word is None and s.startswith("(", self.i):
                    self.skip_arithmetic()
                elif not (cases and cases[-1]):
                    finish()
                    self.parse(")", depth + 1)
            elif c == ")":
                if cases and cases[-1]:
                    push()
                    words, cases[-1] = [], False
                else:
                    finish()
            else:  # ; & |
                finish()
                if c == ";" and cases and s[self.i:self.i + 1] in (";", "&"):
                    self.i += 1
                    cases[-1] = True
        if end:
            raise ValueError("unclosed")
        finish()

    def double_quoted(self, depth):
        out, s = [], self.s
        while True:
            c = s[self.i]
            self.i += 1
            if c == '"':
                return "".join(out)
            if c == "\\":
                out.append(s[self.i])
                self.i += 1
            elif c in "$`":
                out.append(self.expansion(c, depth))
            else:
                out.append(c)

    def expansion(self, c, depth):
        s = self.s
        if c == "`":
            self.parse("`", depth + 1)
            return "$_"
        if s.startswith("((", self.i):
            self.i += 1
            self.skip_arithmetic()
            return "$_"
        if s.startswith("(", self.i):
            self.i += 1
            self.parse(")", depth + 1)
            return "$_"
        if s.startswith("{", self.i):
            j = s.index("}", self.i)
            name, self.i = s[self.i + 1:j], j + 1
            return "${" + name + "}"
        if s.startswith("'", self.i):
            j = self.i + 1
            while s[j] != "'":
                j += 2 if s[j] == "\\" else 1
            text, self.i = s[self.i + 1:j], j + 1
            return text
        return "$"

    def skip_arithmetic(self):
        level = 1
        while level:
            c = self.s[self.i]
            level += (c == "(") - (c == ")")
            self.i += 1

    def skip_array(self, depth):
        inner = Lexer(self.s)
        inner.i = self.i
        inner.parse(")", depth + 1)
        self.i = inner.i

    def delimiter(self):
        m = re.compile(r"[ \t]*((?:'[^'\n]*'|\"[^\"\n]*\"|\\.|[^\s;&|()<>'\"\\])+)").match(self.s, self.i)
        if not m:
            raise ValueError("bad heredoc")
        self.i = m.end()
        return re.sub(r"['\"\\]", "", m.group(1))

    def skip_heredoc(self, delim, strip):
        s, n = self.s, len(self.s)
        while self.i < n:
            j = s.find("\n", self.i)
            j = n if j < 0 else j
            line, self.i = s[self.i:j], j + 1
            if (line.lstrip("\t") if strip else line) == delim:
                return


def heavy(text, depth=0, variables=None):
    """Name of the first heavy job that `text` would start, else None."""
    lexer = Lexer(text)
    lexer.parse()
    variables = dict(variables or {})
    for words in lexer.commands:
        kind = heavy_command(words, depth, variables)
        if kind:
            return kind
    return None


def heavy_command(words, depth, variables):
    k, n = 0, len(words)
    while k < n:
        w = words[k]
        a = ASSIGN.match(w)
        if a:
            variables[a.group(1)] = a.group(2)
        elif w not in KEYWORDS and w not in ("export", "local"):
            name = w.rsplit("/", 1)[-1]
            if name not in WRAPPERS:
                break
            takes_value, k = WRAPPERS[name], k + 1
            while k < n and words[k].startswith("-"):
                if name == "command" and words[k] in ("-v", "-V"):
                    return None
                k += 2 if words[k] in takes_value else 1
            if name in ("timeout", "gtimeout"):
                k += 1  # the duration
            continue
        k += 1
    if k >= n:
        return None
    cmd, args = words[k], words[k + 1:]
    var = re.fullmatch(r"\$\{?(\w+)\}?", cmd)
    if var:
        cmd = variables.get(var.group(1), cmd)
    name = cmd.rsplit("/", 1)[-1]
    if name == "perl":  # `perl -e 'alarm N; exec @ARGV' cmd...` runs the remaining words
        for j, a in enumerate(args[:-1]):
            if a == "-e" and re.search(r"\bexec\b\s*\(?\s*@ARGV", args[j + 1]):
                rest = args[j + 2:]
                while rest and (rest[0] == "--" or rest[0].isdigit()):
                    rest = rest[1:]
                return heavy_command(rest, depth + 1, variables) if depth < 5 else None
        return None
    if name in ("bash", "sh", "zsh", "eval"):
        if depth >= 5:
            return None
        if name == "eval":
            return heavy(" ".join(args), depth + 1, variables)
        for j, a in enumerate(args):
            if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", a):
                script = next((x for x in args[j + 1:] if not x.startswith("-")), "")
                return heavy(script, depth + 1, variables)
            if not a.startswith("-"):
                return in_script_args(args[j + 1:], variables)
        return None
    if name.endswith(".sh"):
        return in_script_args(args, variables)
    if name == "bun":
        j = 0
        while j < len(args) and args[j].startswith("-"):
            j += 2 if args[j] in ("--cwd", "--env-file", "--config", "-c", "-r", "--preload") else 1
        if args[j:j + 1] == ["test"] and "--help" not in args:
            return "bun test"
    elif name in ("mvn", "mvnw", "mvnd"):
        if not any(a in ("-v", "-version", "--version", "-h", "-help", "--help") for a in args) and not light_maven(args):
            return "mvn"
    elif name.lower() in CHROMES:
        if "--version" not in args and (name in SHELL_ONLY or any(a.startswith("--headless") for a in args)):
            return "headless Chrome"
    return None


def light_maven(args):
    """True when every goal is a light one (clean, help:*, dependency listings, spring-boot:run)."""
    goals, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in ("-f", "--file", "-pl", "--projects", "-P", "-s", "--settings", "-gs", "-t", "-T", "--threads", "-l", "-rf", "-D"):
            skip = True
        elif not a.startswith("-"):
            goals.append(a)
    return bool(goals) and all(g in ("clean", "dependency:tree", "dependency:build-classpath", "spring-boot:run") or g.startswith("help:") for g in goals)


def in_script_args(args, variables):
    """Heavy command passed as separate words to a script such as slot.sh; a quoted message is one word, so it never matches."""
    for j, a in enumerate(args):
        var = re.fullmatch(r"\$\{?(\w+)\}?", a)
        name = (variables.get(var.group(1), a) if var else a).rsplit("/", 1)[-1]
        rest = args[j + 1:]
        if name == "bun" and rest[:1] == ["test"]:
            return "bun test"
        if name in ("mvn", "mvnw") and any(not x.startswith("-") for x in rest) and not light_maven(rest):
            return "mvn"
        if name.lower() in CHROMES and any(x.startswith("--headless") for x in rest):
            return "headless Chrome"
    return None


CHROME_PROC = re.compile(r"^(?:/(?:(?! -| /).)*/)?(Google Chrome(?: Canary| for Testing)?|Chromium|chromium|chromium-browser|chrome|google-chrome|chrome-headless-shell|headless_shell)(?= -|$)")


def is_job(command):
    words = command.split()
    if not words:
        return False
    name = words[0].rsplit("/", 1)[-1]
    if name == "bun":
        return next((w for w in words[1:] if not w.startswith("-")), "") == "test"
    if name == "java":
        launcher = "org.codehaus.plexus.classworlds.launcher.Launcher"
        return launcher in command and not light_maven(command.split(launcher, 1)[1].split())
    m = CHROME_PROC.match(command)
    return bool(m) and "--type=" not in command and (m.group(1) in SHELL_ONLY or "--headless" in command)


def seconds(etime):
    """ps elapsed time, [[dd-]hh:]mm:ss."""
    days, _, clock = etime.rpartition("-")
    total = 0
    for part in clock.split(":"):
        total = total * 60 + int(part)
    return int(days or 0) * 86400 + total


def count_jobs(ps_text):
    parent, jobs = {}, set()
    for line in ps_text.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        pid, ppid, age, command = int(parts[0]), int(parts[1]), seconds(parts[2]), parts[3]
        parent[pid] = ppid
        if age <= MAX_AGE and is_job(command):
            jobs.add(pid)
    total = 0
    for pid in jobs:  # a job started by another counted job is part of that job
        seen, up = {pid}, parent.get(pid)
        while up and up not in seen and up not in jobs:
            seen.add(up)
            up = parent.get(up)
        total += up not in jobs
    return total


# The MAC_GUARD_* variables are for tests; they come from Claude Code's own environment, not from the command text.
def output_of(override, argv):
    path = os.environ.get(override)
    if path:
        with open(path, errors="replace") as f:
            return f.read()
    import subprocess
    return subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=2, check=True).stdout


def load_problem():
    load = float(os.environ.get("MAC_GUARD_LOAD") or os.getloadavg()[0])
    if load > MAX_LOAD:
        return "load", f"{load:.1f}", f"the 1-minute load is {load:.1f} (limit {MAX_LOAD})"


def disk_problem():
    free = os.environ.get("MAC_GUARD_DISK_FREE")
    if free is None:
        st = os.statvfs("/System/Volumes/Data")
        free = st.f_bavail * st.f_frsize
    free = int(free)
    if free < MIN_FREE_DISK:
        return "disk", f"{free / 1e9:.2f}GB", f"the disk has {free / 1e9:.2f} GB free (minimum 5 GB)"


def memory_problem():
    out = output_of("MAC_GUARD_VMSTAT_FILE", ["/usr/bin/vm_stat"])
    size = int(re.search(r"page size of (\d+) bytes", out).group(1))
    pages = sum(int(re.search(rf"^Pages {k}:\s+(\d+)", out, re.M).group(1)) for k in ("free", "inactive"))
    free = pages * size
    if free < MIN_FREE_MEM:
        gb = free / 1024**3
        return "memory", f"{gb:.2f}GB", f"free plus inactive memory is {gb:.2f} GB (minimum 2 GB)"


def jobs_problem():
    running = count_jobs(output_of("MAC_GUARD_PS_FILE", ["/bin/ps", "-axww", "-o", "pid=,ppid=,etime=,command="]))
    if running >= MAX_JOBS:
        return "jobs", str(running), f"{running} heavy jobs are already running (limit {MAX_JOBS})"


def queue_problem():
    """A live mac-run waiter goes first; a direct heavy command must not jump it."""
    folder = os.path.join(os.environ.get("MAC_GUARD_QUEUE") or os.path.expanduser("~/.claude/hooks/state/mac-run"), "q")
    waiting = 0
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        try:
            with open(os.path.join(folder, name)) as f:
                if f.read().split()[1] != "waiting" or time.time() - os.fstat(f.fileno()).st_mtime > STALE_TICKET:
                    continue
                try:
                    fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except OSError:
                    waiting += 1  # its mac-run still holds the lock
        except (OSError, IndexError):
            continue
    if waiting:
        return "queue", str(waiting), f"{waiting} command(s) are waiting in the mac-run queue"


def server_command(command, cwd):
    """The command remote-test's route-heavy hook would run on the test server instead, else None. Advice only: no limit reads it."""
    try:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "remote-test", "hooks", "route-heavy.py")
        if not os.path.exists(path):  # the installed copy lives in ~/.claude/hooks
            path = os.path.expanduser("~/Desktop/Repos/orchestrator/remote-test/hooks/route-heavy.py")
        spec = importlib.util.spec_from_file_location("route_heavy", path)
        route = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(route)
        if os.path.exists(route.RT) and os.path.exists(route.CONFIG) and route.goes_to_server(command, cwd):
            return route.decide(command, cwd)
    except Exception:
        return None


def log_block(session, limit, number):
    try:
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%d/%m/%Y %I:%M:%S %p IST")
        session = re.sub(r"[^\w-]", "", str(session))[:64] or "unknown"
        path = os.environ.get("MAC_GUARD_LOG") or os.path.expanduser("~/.claude/hooks/mac-guard.log")
        with open(path, "a") as f:
            f.write(f"{now} session={session} limit={limit} value={number}\n")
    except Exception:
        pass


def main():
    data = json.load(sys.stdin)
    if data.get("tool_name") != "Bash":
        return
    command = data["tool_input"]["command"]
    if not FAST.search(command):
        return
    if os.path.exists(os.environ.get("MAC_GUARD_OFF") or os.path.expanduser("~/.claude/hooks/mac-guard.off")):
        return
    kind = heavy(command)
    if not kind:
        return
    for check in (disk_problem, load_problem, memory_problem, jobs_problem, queue_problem):
        try:
            problem = check()
        except Exception:
            continue  # an unreadable number never blocks
        if problem:
            limit, number, text = problem
            background = ", or run it in the background" if kind == "bun test" and not data.get("agent_id") else ""
            advice = ("Waiting will not help. Report it now: the disk needs a cleanup." if limit == "disk" else
                      "Do not retry it directly. Run it as `python3 ~/.claude/hooks/mac-run.py -- <command>`, which waits for a free slot and then runs it "
                      f"(put it right before the heavy command; keep cd, variables and pipes outside; Bash timeout 600000{background}). "
                      "If mac-run gives up, run the same command again to keep your place. "
                      "After 3 give-ups, report the test as NOT run, with this reason. Do not work around this check.")
            server = server_command(command, data.get("cwd") or os.getcwd())
            if server:
                advice = f"Do not retry it directly: run this without mac-run, it goes to the test server and needs no Mac slot: {server}"
            reason = f"mac-guard: not starting {kind} now, because {text}. {advice}"
            log_block(data.get("session_id"), limit, number)
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": reason}}))
            return


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # fail open: a broken guard must never stop work
    sys.exit(0)
