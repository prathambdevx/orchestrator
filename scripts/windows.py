#!/usr/bin/env python3
"""Closes or reopens the Ghostty window of a team session. The session stays in the team and keeps its history.
Usage: windows.py close|open "<manager name>" ...    close refuses a session that is not idle."""
import json, os, subprocess, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
META = os.path.expanduser("~/Desktop/Repos/claude-session-manager/data/meta.json")
# Sessions outside the team that were closed from here, so the page can reopen them.
CLOSED = os.path.join(ROOT, "board", "closed-windows.json")
MANAGER = os.environ.get("TEAM_MANAGER", "http://127.0.0.1:4321")
AGENT_WINDOW = 600


def refusal(do, live):
    """Why this cannot be done now, or "". `live` is the session file data, or None."""
    if do == "open":
        return "Its window is already open" if live else ""
    if not live:
        return "Its window is already closed"
    if live.get("status") not in ("idle", "shell"):  # "shell": Claude waits, a background task runs
        return "It is working, so it stays open"
    if common.running_agents(live["sessionId"], AGENT_WINDOW):
        return "It has agents running, so it stays open"
    return ""


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def outside(live):
    """Sessions that are not in the team: running ones with a name of their own, and ones closed from here."""
    mine = {s["sessionId"] for s in common.config()["sessions"]}
    named = {v["name"]: sid for sid, v in read(META).items() if v.get("name") and sid in live}
    found = {**read(CLOSED), **named}
    return [{"name": n, "sessionId": i} for n, i in sorted(found.items()) if i not in mine and n != "Orchestrator"]


def boss():
    """The Orchestrator's session id by its name in the session manager, or None if there is not exactly one."""
    ids = [sid for sid, v in read(META).items() if isinstance(v, dict) and (v.get("name") or "").strip() == "Orchestrator"]
    return ids[0] if len(ids) == 1 else None


def boss_live(live):
    """(running Orchestrator or None, why it is unclear or ""). Another session in its folder is never taken for it."""
    sid = boss()
    if sid in live:
        return live[sid], ""
    here = [d for d in live.values() if os.path.realpath(d.get("cwd") or "/") == os.path.realpath(ROOT)]
    if not here:
        return None, ""
    if sid or len(here) > 1:
        return None, "Another session runs in the orchestrator folder. Close it first."
    return here[0], ""


def remember(do, name, sid):
    kept = read(CLOSED)
    if do == "close":
        kept[name] = sid
    else:
        kept.pop(name, None)
    with open(CLOSED, "w", encoding="utf-8") as f:
        json.dump(kept, f)


FOCUS = """on run argv
  tell application "Ghostty"
    repeat with t in terminals
      if tty of t is (item 1 of argv) then
        focus t
        activate
        return "ok"
      end if
    end repeat
  end tell
  return "none"
end run"""


def focus(name, pid):
    """Brings the window of a running session to the front, found by its terminal."""
    tty = subprocess.run(["ps", "-o", "tty=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.strip()
    r = subprocess.run(["osascript", "-e", FOCUS, "/dev/" + tty], capture_output=True, text=True, timeout=20)
    return (True, f"{name}: window in front") if r.stdout.strip() == "ok" else (False, f"{name}: its window was not found")


def act(do, name):
    """(ok, one line for the user). show: bring the window to the front, or open it if closed."""
    if do == "show":
        running = common.live_sessions(common.processes())[0]
        if name == "Orchestrator":
            me, unclear = boss_live(running)
            if unclear:
                return False, unclear
        else:
            s = next((s for s in common.config()["sessions"] + outside(running) if s["name"] == name), None)
            if not s:
                return False, f"{name} is not a session that can be shown here"
            me = running.get(s["sessionId"])
        if me:
            return focus(name, me["pid"])
        do = "open"
    if do not in ("open", "close"):
        return False, "Choose open or close"
    running = common.live_sessions(common.processes())[0]
    team = common.config()["sessions"]
    s = next((s for s in team + outside(running) if s["name"] == name), None)
    if name == "Orchestrator" and do == "open":
        sid = boss()
        if not sid:
            return False, "The session manager has no single session named Orchestrator"
        s = {"name": name, "sessionId": sid}
    if not s or (name == "Orchestrator" and do == "close"):
        return False, f"{name} is not a session that can be {'opened' if do == 'open' else 'closed'} here"
    live = running.get(s["sessionId"])
    why = refusal(do, live)
    if why:
        return False, f"{name}: {why}"
    path = "resume" if do == "open" else "close-terminal"
    req = urllib.request.Request(f"{MANAGER}/api/sessions/{s['sessionId']}/{path}", data=b"{}", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            reply = json.load(r)
    except (OSError, ValueError) as e:
        return False, f"{name}: the session manager did not do it ({type(e).__name__})"
    if not reply.get("ok"):
        return False, f"{name}: the session manager did not do it"
    if s not in team and name != "Orchestrator":
        remember(do, name, s["sessionId"])
    return True, f"{name}: window {'opened' if do == 'open' else 'closed'}"


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    results = [act(sys.argv[1], n) for n in sys.argv[2:]]
    print("\n".join(t for _, t in results))
    sys.exit(0 if all(ok for ok, _ in results) else 1)
