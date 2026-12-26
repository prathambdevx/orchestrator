#!/usr/bin/env python3
"""Closes or reopens the Ghostty window of a team session. The session stays in the team and keeps its history.
Usage: windows.py close|open "<manager name>" ...    close refuses a session that is not idle."""
import json, os, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

MANAGER = os.environ.get("TEAM_MANAGER", "http://127.0.0.1:4321")
AGENT_WINDOW = 600


def refusal(do, live):
    """Why this cannot be done now, or "". `live` is the session file data, or None."""
    if do == "open":
        return "Its window is already open" if live else ""
    if not live:
        return "Its window is already closed"
    if live.get("status") != "idle":
        return "It is working or has a background task, so it stays open"
    if common.running_agents(live["sessionId"], AGENT_WINDOW):
        return "It has agents running, so it stays open"
    return ""


def act(do, name):
    """(ok, one line for the user)."""
    if do not in ("open", "close"):
        return False, "Choose open or close"
    s = next((s for s in common.config()["sessions"] if s["name"] == name), None)
    if not s:
        return False, f"{name} is not in the team"
    live = common.live_sessions(common.processes())[0].get(s["sessionId"])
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
    return True, f"{name}: window {'opened' if do == 'open' else 'closed'}"


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    results = [act(sys.argv[1], n) for n in sys.argv[2:]]
    print("\n".join(t for _, t in results))
    sys.exit(0 if all(ok for ok, _ in results) else 1)
