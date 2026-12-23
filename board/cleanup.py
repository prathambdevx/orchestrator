"""Runs Pratham's own mac-cleanup script and reports its progress from the script's log."""
import os, re, shutil, subprocess, threading, time

SCRIPT = os.path.expanduser(os.environ.get("BOARD_CLEANUP") or "~/.local/bin/mac-cleanup")
LOG = os.path.expanduser(os.environ.get("BOARD_CLEANUP_LOG") or "~/Library/Logs/mac-cleanup.log")
STEPS = ["Test leftovers", "Package caches", "App caches", "Old Chrome copies", "Temporary files", "Old Claude folders", "Unused project files"]
HEADS = ["package caches", "app caches", "Chrome code-sign", "temp folder", "Claude Code scratch", "repos under"]
LOCK = threading.Lock()
JOB = {"running": False, "dry": False, "started": 0, "ended": 0, "error": "", "offset": 0, "text": "", "before": 0, "after": 0}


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


def status():
    with LOCK:
        j = dict(JOB)
    if not j["started"]:
        return {"running": False, "started": 0}
    text = log_since(j["offset"]) if j["running"] else j["text"]
    step, freed, items, copies = parse(text)
    warn = next((l.split("WARNING: ", 1)[1] for l in text.splitlines() if "WARNING: " in l), "")
    return {"running": j["running"], "dry": j["dry"], "started": j["started"], "ended": j["ended"], "error": j["error"], "warning": warn,
            "steps": STEPS, "step": step, "gb": freed, "copies": copies, "real": round(max(0, (free() if j["running"] else j["after"]) - j["before"]) / 1e9, 1), "items": sorted(items, key=lambda x: -x["gb"])[:40]}


def work(dry):
    error = ""
    try:
        for args in (["--tmp"], []):
            r = subprocess.run(["nice", "-n", "10", "/bin/bash", SCRIPT, *args, *(["--dry-run"] if dry else [])],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1800)
            if r.returncode:
                error = f"The script stopped with code {r.returncode}"
                break
    except (OSError, subprocess.TimeoutExpired) as e:
        error = f"The script failed: {type(e).__name__}"
    with LOCK:
        JOB.update(running=False, ended=time.time(), after=free(), error=error, text=log_since(JOB["offset"]))


def start(dry):
    with LOCK:
        if JOB["running"]:
            return 409, "A cleanup is already running"
        if not os.path.isfile(SCRIPT):
            return 500, "The mac-cleanup script was not found"
        # The script keeps the copy of only one running Chrome, so a second one could cost Pratham's Chrome its copy.
        if not dry and chromes() > 1:
            return 409, "A test Chrome is running. Try again in a minute."
        JOB.update(running=True, dry=dry, before=free(), after=0, started=time.time(), ended=0, error="", text="", offset=os.path.getsize(LOG) if os.path.exists(LOG) else 0)
    threading.Thread(target=work, args=(dry,), daemon=True).start()
    return 200, "Preview started" if dry else "Cleanup started"
