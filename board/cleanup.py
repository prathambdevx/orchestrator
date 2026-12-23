"""Runs Pratham's own mac-cleanup script and reports its progress from the script's log."""
import json, os, re, shutil, subprocess, threading, time

SCRIPT = os.path.expanduser(os.environ.get("BOARD_CLEANUP") or "~/.local/bin/mac-cleanup")
LOG = os.path.expanduser(os.environ.get("BOARD_CLEANUP_LOG") or "~/Library/Logs/mac-cleanup.log")
STEPS = ["Test leftovers", "Package caches", "App caches", "Old Chrome copies", "Temporary files", "Old Claude folders", "Unused project files"]
HEADS = ["package caches", "app caches", "Chrome code-sign", "temp folder", "Claude Code scratch", "repos under"]
LOCK = threading.Lock()
FILE = os.path.expanduser(os.environ.get("BOARD_JOB") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cleanup.json"))
RUN = '"$0" --tmp $1; exec "$0" $1'


def free():
    return shutil.disk_usage("/System/Volumes/Data").free


def chromes():
    return len(subprocess.run(["pgrep", "-x", "Google Chrome"], capture_output=True, text=True, timeout=5).stdout.split())


def log_since(offset):
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            f.seek(offset)
            return f.read()
    except OSError:
        return ""


def parse(text):
    """Step, GB, items and old Chrome copies. The copies share disk space, so their listed size is not real and is left out."""
    step, freed, items, copies = 0, 0.0, [], 0
    for line in text.splitlines():
        for i, h in enumerate(HEADS):
            if "-- " + h in line:
                step = i + 1
        m = re.search(r"(?:deleted|\[dry-run\]) ([\d.]+) GB\s+(.*)$", line)
        if m and "code_sign_clone" in m.group(2):
            copies += 1
        elif m:
            freed += float(m.group(1))
            items.append({"gb": float(m.group(1)), "what": m.group(2).replace(os.path.expanduser("~"), "~")[:160]})
    return step, round(freed, 2), items, copies


def job():
    try:
        with open(FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(j):
    with open(FILE + ".tmp", "w") as f:
        json.dump(j, f)
    os.replace(FILE + ".tmp", FILE)


def running():
    """Pids of cleanup runs, whoever started them. The memory guard and the daily temp pass are not counted."""
    out = subprocess.run(["ps", "-axo", "pid=,stat=,command="], capture_output=True, text=True, errors="replace", timeout=5).stdout
    pids = []
    for line in out.splitlines():
        p = line.split(None, 2)
        if len(p) == 3 and SCRIPT in p[2] and "Z" not in p[1] and "--memory" not in p[2] and re.match(r"(nice |/bin/bash |bash |" + re.escape(SCRIPT) + ")", p[2]):
            if RUN in p[2] or "--tmp" not in p[2]:
                pids.append(int(p[0]))
    return pids


def settle(j):
    """Closes the job when its process is gone. Success only when the script wrote its own last line."""
    if j.get("running") and not running():
        text = log_since(j["offset"])
        done = re.search(r"=== done:", text)
        j.update(running=False, ended=time.time(), after=free(), size=os.path.getsize(LOG) - j["offset"],
                 error="" if done else "The script stopped before the end. You can start it again.")
        save(j)
    return j


def status():
    with LOCK:
        j = settle(job())
        if not j:
            return {"running": bool(running()), "started": 0, "other": True}
    text = log_since(j["offset"])
    if not j["running"]:
        text = text.encode()[:j["size"]].decode(errors="replace")
    step, freed, items, copies = parse(text)
    warn = next((l.split("WARNING: ", 1)[1] for l in text.splitlines() if "WARNING: " in l), "")
    return {"running": j["running"], "dry": j["dry"], "started": j["started"], "ended": j["ended"], "error": j["error"], "warning": warn,
            "steps": STEPS, "step": step, "gb": freed, "copies": copies,
            "real": round(max(0, (free() if j["running"] else j["after"]) - j["before"]) / 1e9, 1),
            "items": sorted(items, key=lambda x: -x["gb"])[:40]}


def start(dry):
    with LOCK:
        settle(job())
        if running():
            return 409, "A cleanup is already running"
        if not os.path.isfile(SCRIPT):
            return 500, "The mac-cleanup script was not found"
        # The script keeps the copy of only one running Chrome, so a second one could cost Pratham's Chrome its copy.
        if not dry and chromes() > 1:
            return 409, "A test Chrome is running. Try again in a minute."
        j = {"running": True, "dry": dry, "before": free(), "after": 0, "started": time.time(), "ended": 0, "error": "",
             "offset": os.path.getsize(LOG) if os.path.exists(LOG) else 0}
        p = subprocess.Popen(["nice", "-n", "10", "/bin/bash", "-c", RUN, SCRIPT, "--dry-run" if dry else ""], start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        threading.Thread(target=p.wait, daemon=True).start()
        save(j)
    return 200, "Preview started" if dry else "Cleanup started"
