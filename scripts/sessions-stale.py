#!/usr/bin/env python3
"""Lists the live team sessions whose summary file (sessions/<name>.md) has not been updated for N hours (default 6). Read only."""
import json, os, re, sys, time
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
hours = float(sys.argv[1]) if len(sys.argv) > 1 else 6
team = json.load(open(os.path.join(root, "scripts", "sessions.json")))
names = [s.get("name", "") for s in (team.get("sessions") if isinstance(team, dict) else team)]
stale = []
for n in names:
    slug = re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-")
    p = os.path.join(root, "sessions", slug + ".md")
    if not os.path.exists(p): p = os.path.join(root, "sessions", re.sub(r"[^a-z0-9-]", "-", n.lower().replace(" ", "-")) + ".md")
    if not os.path.exists(p): stale.append((n, "no file")); continue
    age = (time.time() - os.path.getmtime(p)) / 3600
    if age > hours: stale.append((n, "%.0f h old" % age))
print("stale session summaries:" if stale else "all session summaries are fresh")
for n, a in stale: print(" -", n, a)
