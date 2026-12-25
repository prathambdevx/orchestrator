"""Shared read-only helpers. Every input path has an environment override so tests never touch real files."""
import collections, datetime, glob, json, os, re, subprocess, time

HERE = os.path.dirname(os.path.abspath(__file__))
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def path(var, default):
    return os.path.expanduser(os.environ.get(var) or default)


def sessions_dir():
    return path("MON_SESSIONS_DIR", "~/.claude/sessions")


def projects_dir():
    return path("MON_PROJECTS_DIR", "~/.claude/projects")


def repos_root():
    return path("MON_REPOS_ROOT", "~/Desktop/Repos")


def state_dir():
    return path("MON_STATE_DIR", os.path.join(HERE, "state"))


def now():
    return float(os.environ.get("MON_NOW") or time.time())


def ist(ts):
    d = datetime.datetime.fromtimestamp(ts, IST)
    return f"{d.day:02d}/{d.month:02d} {d.hour % 12 or 12}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'} IST"


def config():
    with open(path("MON_SESSIONS_CONFIG", os.path.join(HERE, "sessions.json"))) as f:
        return json.load(f)


def sh(*a, timeout=20):
    """Output of a command, or the file named by the override variable MON_<NAME>_FILE."""
    fake = os.environ.get("MON_" + os.path.basename(a[0]).upper().replace("-", "_") + "_FILE")
    if fake:
        with open(fake) as f:
            return f.read()
    return subprocess.run(a, capture_output=True, text=True, errors="replace", timeout=timeout).stdout


SECRETS = [
    ("github-token", r"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("slack-token", r"xox[abposr]-[A-Za-z0-9-]{20,}"),
    ("anthropic-key", r"sk-ant-[A-Za-z0-9_-]{30,}"),
    ("api-key", r"sk-(?:proj-)?[A-Za-z0-9]{32,}"),
    ("aws-key-id", r"(?:AKIA|ASIA)[A-Z0-9]{16}"),
    ("google-token", r"(?:AIza[A-Za-z0-9_-]{35}|ya29\.[A-Za-z0-9_-]{30,}|GOCSPX-[A-Za-z0-9_-]{20,})"),
    ("jwt", r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{40,}"),
    ("atlassian-token", r"AT(?:ATT|BB|CTT)[A-Za-z0-9_=-]{24,}"),
    ("shopify-token", r"shp(?:at|ss|ca)_[a-fA-F0-9]{32}"),
    ("service-token", r"(?:glpat-[A-Za-z0-9_-]{20,}|pk_\d+_[A-Z0-9]{24,}|rzp_live_[A-Za-z0-9]{14,}|vc[pk]_[A-Za-z0-9]{30,})"),
    ("bearer-token", r"(?<=Bearer )[A-Za-z0-9._~+/-]{24,}=*"),
    ("url-password", r"(?<=://)[^/\s:@'\"$<{]+:[^/\s@'\"$<{*]{8,}(?=@)"),
    ("private-key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?=\s*(?:\\n)?\s*[A-Za-z0-9+/]{40})"),
]
SECRET_RE = [(k, re.compile(r)) for k, r in SECRETS]


def is_real_token(value, kind):
    """Skip placeholders such as ghp_xxxx or EXAMPLE keys."""
    if kind == "private-key":
        return True
    low = value.lower()
    if "example" in low or "xxxx" in low or "fake" in low or "dummy" in low or "1234567890" in low or "abcdefgh" in low:
        return False
    if kind in ("bearer-token", "url-password") and not (re.search(r"\d", value) and re.search(r"[A-Za-z]", value)):
        return False
    return len(set(value)) >= 8


def find_secrets(text):
    for kind, rx in SECRET_RE:
        for m in rx.finditer(text):
            if is_real_token(m.group(0), kind):
                yield kind, m.group(0)


def redact(text, limit=80):
    """Remove anything secret-like, then cut. Redaction runs before the cut so no token half survives."""
    text = " ".join(str(text).split())
    for kind, rx in SECRET_RE:
        text = rx.sub(f"[{kind}]", text)
    text = re.sub(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_.-]{8,}", "[jwt]", text)
    text = re.sub(r"(?i)(token|secret|passw(?:or)?d|pwd|api[_-]?key|authorization|cookie)([\"']?\s*[=:]\s*[\"']?)(?:(?:bearer|basic|token)\s+)?[^\s\"']+", r"\1\2[hidden]", text)
    text = re.sub(r"(?i)(auth[ _-]?key\b[^A-Za-z0-9]{0,8}(?:is\s+)?)(?=[A-Za-z0-9._-]*\d)[A-Za-z0-9._-]{16,}", r"\1[hidden]", text)
    text = re.sub(r"(?i)(\bbearer\s+|\s-u\s+[^\s:]+:|--(?:token|password|secret)\s+)[^\s\"']+", r"\1[hidden]", text)
    text = re.sub(r"(?i)\b(\w*(?:key|pass|secret|token|pwd|credential)\w*=)(?:\"[^\"]*\"|'[^']*'|\S+)", r"\1[hidden]", text)
    text = re.sub(r"(?i)(\b(?:mysql\w*|mariadb|sshpass)\b.*?\s-p)(?=\S)\S+", r"\1[hidden]", text)
    text = re.sub(r"(://)[^/\s:@]+(?::[^/\s@]*)?@", r"\1[hidden]@", text)
    text = re.sub(r"[A-Za-z0-9_+=-]{40,}", "[long]", text)
    return text if len(text) <= limit else text[: limit - 3] + "..."


Proc = collections.namedtuple("Proc", "pid ppid cpu rss age cmd")


def etime_seconds(s):
    days, _, rest = s.rpartition("-")
    n = 0
    for p in rest.split(":"):
        n = n * 60 + int(p)
    return n + int(days or 0) * 86400


def processes():
    out = {}
    for line in sh("ps", "-axo", "pid=,ppid=,pcpu=,rss=,etime=,command=").splitlines():
        p = line.split(None, 5)
        if len(p) < 5:
            continue
        try:
            out[int(p[0])] = Proc(int(p[0]), int(p[1]), float(p[2]), int(p[3]), etime_seconds(p[4]), p[5] if len(p) > 5 else "")
        except ValueError:
            continue
    if not out:
        raise ValueError("ps output could not be read")
    return out


def children(procs):
    kids = collections.defaultdict(list)
    for p in procs.values():
        kids[p.ppid].append(p.pid)
    return kids


def tree(pid, procs, kids):
    seen, stack = [], [pid]
    while stack:
        x = stack.pop()
        if x in procs and x not in seen:
            seen.append(x)
            stack += kids.get(x, [])
    return seen


def is_claude(cmd):
    first = cmd.split(" ", 1)[0]
    return os.path.basename(first) == "claude" or "/claude/versions/" in first


def session_files():
    """Parsed session files, and a note for each one that cannot be used."""
    good, notes = [], []
    for f in sorted(glob.glob(os.path.join(sessions_dir(), "*.json"))):
        try:
            with open(f) as fh:
                d = json.load(fh)
            d["pid"] = int(d.get("pid") or os.path.basename(f)[:-5])
            if not d.get("sessionId"):
                raise ValueError("no sessionId")
            good.append(d)
        except (OSError, ValueError, TypeError, AttributeError) as e:
            notes.append(f"session file {os.path.basename(f)} skipped ({type(e).__name__})")
    return good, notes


def live_sessions(procs):
    """sessionId -> session file data, for pids that are alive and still a claude process."""
    files, notes = session_files()
    live, dead = {}, {}
    for d in files:
        p = procs.get(d["pid"])
        if p and is_claude(p.cmd):
            live[d["sessionId"]] = d
        else:
            dead[d["sessionId"]] = f"pid {d['pid']} is " + ("another program now" if p else "gone")
    return live, {k: v for k, v in dead.items() if k not in live}, notes


def lsof_cwds(pids):
    cwds, pid = {}, None
    if pids:
        for line in sh("lsof", "-a", "-d", "cwd", "-Fpn", "-p", ",".join(map(str, pids))).splitlines():
            if line.startswith("p"):
                pid = int(line[1:])
            elif line.startswith("n") and pid:
                cwds[pid] = line[1:]
    return cwds


def transcripts(session_id):
    return glob.glob(os.path.join(projects_dir(), "*", session_id + ".jsonl"))


def subagent_files(session_id):
    return glob.glob(os.path.join(projects_dir(), "*", session_id, "subagents", "*.jsonl"))


def running_agents(session_id, window):
    """Subagent transcripts written within `window` seconds whose meta file does not say finished."""
    out = []
    for f in subagent_files(session_id):
        try:
            if now() - os.path.getmtime(f) > window:
                continue
        except OSError:
            continue
        try:
            with open(f[:-6] + ".meta.json") as fh:
                if json.load(fh).get("finished"):
                    continue
        except (OSError, ValueError, AttributeError):
            pass
        if stopped(f):
            continue
        out.append(f)
    return out


def stopped(path):
    """True when the transcript's last entry is a stop by hand, which never sets `finished`."""
    try:
        with open(path, "rb") as fh:
            fh.seek(max(0, os.path.getsize(path) - 4096))
            lines = fh.read().splitlines()
    except OSError:
        return False
    return bool(lines) and b"[Request interrupted by user" in lines[-1]


def vm_free_gb(text):
    page = int(re.search(r"page size of (\d+)", text).group(1))
    pages = sum(int(re.search(rf"Pages {k}:\s+(\d+)", text).group(1)) for k in ("free", "inactive"))
    return pages * page / 2**30


def read_machine():
    """(load, free+inactive GB, swap GB, pressure level). Raises when any value cannot be read."""
    load = float(os.environ["MON_LOAD"]) if os.environ.get("MON_LOAD") else os.getloadavg()[0]
    try:
        mem = vm_free_gb(sh("vm_stat"))
        swap = float(re.search(r"used = ([\d.]+)M", sh("sysctl", "vm.swapusage")).group(1)) / 1024
        fake = os.environ.get("MON_PRESSURE_FILE")
        if fake:
            with open(fake) as f:
                level = int(f.read())
        else:
            level = int(sh("sysctl", "-n", "kern.memorystatus_vm_pressure_level"))
    except AttributeError:
        raise ValueError("vm_stat or sysctl output could not be read")
    return load, mem, swap, level


def write_state(name, data):
    os.makedirs(state_dir(), exist_ok=True)
    tmp = os.path.join(state_dir(), f".{name}.{os.getpid()}")
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, os.path.join(state_dir(), name))


def read_state(name):
    try:
        with open(os.path.join(state_dir(), name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def run(main):
    """Exit 0 clean, 1 something to look at, 2 the check itself failed (and says so)."""
    try:
        code = main()
    except Exception as e:
        print(f"CHECK FAILED, nothing was verified: {type(e).__name__}: {redact(e, 120)}")
        code = 2
    raise SystemExit(code)
