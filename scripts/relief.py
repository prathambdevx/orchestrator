#!/usr/bin/env python3
"""Frees memory in a real emergency, one step at a time. Order and limits approved by Pratham on 26/12.
Usage: relief.py           watch every 30 s and act
       relief.py --dry-run show what it would close now; changes nothing"""
import collections, fcntl, os, re, shutil, signal, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common, windows

EVERY, HOLD, PAUSE, COOLDOWN = 30, 120, 60, 600
LEFTOVER_AGE, IDLE_FOR = 600, 600
TERMINALS = ("ghostty", "login", "tmux", "terminal.app", "iterm")
RISKY = ("deploy", "release", "publish", "merge", "push", "migrate")
SAFE_GOALS = {"clean", "compile", "test-compile", "test", "verify", "package", "surefire:test"}
NEVER_IN_A_CALL = ("Fathom", "Slack", "Google Chrome")
# False until the call check has been seen to work during a real call; until then those apps stay.
CALL_CHECK_TESTED = False
SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
EXTRAS = ("Fathom", "Claude Duet", "Raycast")
EDITORS = ("Slack", "Visual Studio Code")
CHROME = "Google Chrome"


def words(cmd):
    return cmd.split()


def is_bun_test(cmd):
    w = words(cmd)
    return len(w) > 1 and os.path.basename(w[0]) == "bun" and w[1] == "test"


def is_maven_test(cmd):
    """A Maven test run; never one that also deploys or releases."""
    w = words(cmd)
    if not w or os.path.basename(w[0]) not in ("java", "mvn"):
        return False
    if "org.codehaus.plexus.classworlds.launcher.Launcher" not in w and os.path.basename(w[0]) != "mvn":
        return False
    goals = [x for x in w[1:] if not x.startswith("-")]
    if "org.codehaus.plexus.classworlds.launcher.Launcher" in w:
        goals = [x for x in w[w.index("org.codehaus.plexus.classworlds.launcher.Launcher") + 1:] if not x.startswith("-")]
    return any(g in ("test", "verify") for g in goals) and set(goals) <= SAFE_GOALS


def is_headless_browser(cmd):
    return ("--headless" in cmd and ("Google Chrome.app/Contents/MacOS/" in cmd or "chrome-headless-shell" in cmd)
            and "--type=" not in cmd)


def is_test_server(cmd):
    w = words(cmd)
    return len(w) > 2 and "python" in os.path.basename(w[0]).lower() and w[1:3] == ["-m", "http.server"]


def owned_pids(procs):
    """Every pid that runs under a claude process."""
    kids = common.children(procs)
    out = set()
    for p in procs.values():
        if common.is_claude(p.cmd):
            out.update(common.tree(p.pid, procs, kids))
    return out


def ancestors(p, procs):
    seen = []
    while p.ppid in procs and p.ppid > 1 and p.ppid not in seen:
        seen.append(p.ppid)
        p = procs[p.ppid]
        yield p


def leftovers(procs):
    """Test browsers, runs and servers that no session and no terminal of his holds any more."""
    owned = owned_pids(procs)
    found = [p for i, p in sorted(procs.items()) if i not in owned and p.age >= LEFTOVER_AGE
             and (is_headless_browser(p.cmd) or is_bun_test(p.cmd) or is_test_server(p.cmd))
             and not any(t in a.cmd.lower() for a in ancestors(p, procs) for t in TERMINALS)]
    if not found:
        return []
    cwds = common.lsof_cwds([p.pid for p in found])
    live = set(common.live_sessions(procs)[0])

    def left(p):
        # Proof only: its folder or command names a session, and no named session is alive.
        named = set(SESSION_ID.findall(f"{cwds.get(p.pid, '')} {p.cmd}"))
        return bool(named) and not named & live

    return [p for p in found if left(p)]


def inside_risky_work(p, procs):
    for a in ancestors(p, procs):
        if common.is_claude(a.cmd):
            return False
        if any(w in a.cmd.lower() for w in RISKY):
            return True
    return False


def test_runs(procs):
    """Test runs started under a session, newest first; none that is part of a deploy, merge or push."""
    owned = owned_pids(procs)
    return sorted((p for i, p in procs.items() if i in owned and (is_bun_test(p.cmd) or is_maven_test(p.cmd))
                   and not inside_risky_work(p, procs)), key=lambda p: (p.age, -p.pid))


def focused_tty():
    return common.sh("osascript", "-e", 'tell application "Ghostty" to get tty of focused terminal of selected tab of front window').strip()


def may_close(d, procs, focused):
    """Idle for 10 minutes, no background task or agent, and not the window he has in front."""
    since = d.get("statusUpdatedAt")
    if d.get("status") != "idle" or not since or common.now() - since / 1000 < IDLE_FOR or windows.refusal("close", d):
        return False
    tty = common.sh("ps", "-o", "tty=", "-p", str(d["pid"])).strip()
    return bool(tty) and bool(focused) and focused != "/dev/" + tty


def idle_sessions(procs):
    live = common.live_sessions(procs)[0]
    focused = focused_tty()
    return [s["name"] for s in common.config()["sessions"] if s["sessionId"] in live and may_close(live[s["sessionId"]], procs, focused)]


def app_processes(procs, app):
    mark = f"/{app}.app/Contents/"
    return [p for p in procs.values() if mark in p.cmd and "--headless" not in p.cmd]


def in_front():
    front = common.sh("lsappinfo", "front").strip()
    return common.sh("lsappinfo", "info", "-only", "name", front) if front else ""


def on_a_call():
    """True also when this cannot be read: better to keep an app than to cut a call."""
    try:
        out = common.sh("pmset", "-g", "assertions")
    except Exception:
        return True
    return not out.strip() or "audio-in" in out


def quittable(procs, app, front, call):
    found = app_processes(procs, app)
    if not found or (app in NEVER_IN_A_CALL and (call or not CALL_CHECK_TESTED)):
        return False
    if app in EXTRAS:  # only when not in use; unknown front app counts as in use
        if not front or f'"{app}"' in front or sum(p.cpu for p in found) > 5:
            return False
    if app == "Visual Studio Code":  # its terminal may hold a session or a deploy
        kids = common.children(procs)
        under = [procs[i] for p in found for i in common.tree(p.pid, procs, kids)]
        if any(common.is_claude(p.cmd) or os.path.basename(p.cmd.split(" ", 1)[0]) in ("zsh", "bash") and kids.get(p.pid) for p in under):
            return False
    return True


def candidates(procs, level, mem, front, call):
    """(key, step, what, how) for everything that could be closed now, in the approved order."""
    out = []

    def add(find):
        try:
            out.extend(find())
        except Exception as e:  # one broken check must not stop the other steps
            print(f"RELIEF ERROR in one step: {type(e).__name__}", flush=True)

    add(lambda: [(f"pid:{p.pid}", 1, f"leftover process {p.pid}: {common.redact(p.cmd, 60)}", ("kill", p.pid, p.cmd)) for p in leftovers(procs)])
    add(lambda: [(f"window:{n}", 2, f"idle window of {n}", ("window", n)) for n in idle_sessions(procs)])
    add(lambda: [(f"pid:{p.pid}", 3, f"test run {p.pid}: {common.redact(p.cmd, 60)}", ("kill", p.pid, p.cmd)) for p in test_runs(procs)])
    for step, apps in ((4, EXTRAS), (5, EDITORS)):
        add(lambda: [(f"app:{a}", step, a, ("quit", a)) for a in apps if quittable(procs, a, front, call)])
    # Chrome: last, and only when memory itself is short (not for a full disk).
    if (level >= 4 or mem < 1) and CALL_CHECK_TESTED and not call and app_processes(procs, CHROME):
        out.append((f"app:{CHROME}", 6, CHROME, ("quit", CHROME)))
    return out


def emergency(level, mem, disk, swaps):
    why = []
    if level >= 4:
        why.append("memory pressure critical")
    if mem < 1:
        why.append(f"only {mem:.1f} GB free")
    if disk < 8 and len(swaps) > 1 and swaps[-1] - swaps[0] > 0.3:
        why.append(f"disk {disk:.1f} GB free while swap grows")
    return ", ".join(why)


def carry_out(how):
    kind, what = how[0], how[1]
    if kind == "window":
        procs = common.processes()
        s = next((s for s in common.config()["sessions"] if s["name"] == what), None)
        d = common.live_sessions(procs)[0].get(s["sessionId"]) if s else None
        if not d or not may_close(d, procs, focused_tty()):
            return f"{what} is in use again, so its window stays"
        return windows.act("close", what)[1]
    if kind == "quit":
        try:
            r = subprocess.run(["osascript", "-e", f'quit app "{what}"'], capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            return f"{what} has not quit yet; it may ask to save"
        return f"asked {what} to quit" if r.returncode == 0 else f"{what} did not quit"
    procs = common.processes()
    if what not in procs or procs[what].cmd != how[2]:
        return f"pid {what} was already gone"
    stopped = []
    for i in common.tree(what, procs, common.children(procs)):
        try:
            os.kill(i, signal.SIGTERM)
            stopped.append(i)
        except OSError:
            pass
    return f"stopped pids {', '.join(map(str, stopped))}" if stopped else f"pid {what} was already gone"


def tell(line):
    """Never raises: a full disk or a slow notification must not stop the action."""
    line = f"{common.ist(common.now())}  {line}"
    try:
        print(line, flush=True)
    except OSError:
        pass
    try:
        with open(common.path("MON_RELIEF_LOG", os.path.join(HERE, "..", "board", "relief.log")), "a") as f:
            f.write(line + "\n")
    except OSError:
        pass
    try:
        text = line.replace("\\", " ").replace('"', "'")[:200]
        subprocess.run(["osascript", "-e", f'display notification "{text}" with title "Mac relief"'], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


class Relief:
    def __init__(self, act=carry_out, say=tell):
        self.act, self.say = act, say
        self.since, self.last, self.tried = None, 0.0, {}
        self.swaps = collections.deque(maxlen=int(HOLD / EVERY) + 1)

    def step(self, now, level, mem, disk, swap, procs, front="", call=False):
        """One check. Acts at most once, and only after HOLD seconds of emergency."""
        self.swaps.append(swap)
        why = emergency(level, mem, disk, self.swaps)
        if not why:
            self.since = None
            return None
        if self.since is None:
            self.since = now
        if now - self.since < HOLD or now - self.last < PAUSE:
            return None
        for key, step, what, how in candidates(procs, level, mem, front, call):
            if now - self.tried.get(key, -COOLDOWN) < COOLDOWN:
                continue
            self.tried[key], self.last = now, now
            self.say(f"step {step} ({why}): closing {what}")
            self.say(self.act(how))
            return key
        self.tried.setdefault("none", -COOLDOWN)
        if now - self.tried["none"] >= COOLDOWN:
            self.tried["none"] = now
            self.say(f"nothing left that may be closed ({why}); a person must act")
        return None


def reading():
    _, mem, swap, level = common.read_machine()
    disk = shutil.disk_usage("/System/Volumes/Data").free / 1e9
    return level, mem, disk, swap


def main():
    if "--dry-run" in sys.argv:
        level, mem, disk, swap = reading()
        print(f"now: pressure level {level}, free {mem:.1f} GB, disk {disk:.1f} GB, swap {swap:.1f} GB")
        print("emergency now: " + (emergency(level, mem, disk, [swap]) or "no"))
        print("if there were one, in this order:")
        for _, step, what, _ in candidates(common.processes(), 4, 0.5, in_front(), on_a_call()):
            print(f"  step {step}: {what}")
        return
    lock = open(os.path.join(HERE, "..", "board", "relief.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("relief.py already runs")
    print("relief.py watches every 30 s", flush=True)
    watch, errors = Relief(), 0
    while True:
        try:
            level, mem, disk, swap = reading()
            try:
                front = in_front()
            except Exception:
                front = ""
            watch.step(time.time(), level, mem, disk, swap, common.processes(), front, on_a_call())
            errors = 0
        except Exception as e:
            errors += 1
            if errors % 20 == 1:
                try:
                    print(f"RELIEF ERROR, not watching: {type(e).__name__}: {common.redact(e, 100)}", flush=True)
                except OSError:
                    pass
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
