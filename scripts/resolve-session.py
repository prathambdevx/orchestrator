#!/usr/bin/env python3
# Maps a session-manager name (or alias) to its live SendMessage name; exits 1 if none or ambiguous.
# Usage: resolve-session.py <name|alias|sessionId> [--json] | --all
import glob, json, os, sys

META = os.path.expanduser(os.environ.get("TEAM_META") or "~/Desktop/Repos/claude-session-manager/data/meta.json")
SESSIONS = os.path.join(os.path.expanduser(os.environ.get("MON_SESSIONS_DIR") or "~/.claude/sessions"), "*.json")
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sessions.json")) as _f:
    MANAGED = [s["name"] for s in json.load(_f)["sessions"]] + ["Orchestrator"]
ALIASES = {"base session": "Base", "ticket desk prod": "Base", "ticket desk production": "Base",
           "inventory": "Eshopbox Inventory", "eshopbox inventory": "Eshopbox Inventory"}


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


def live_sessions():
    meta = json.load(open(META))
    out = []
    for f in glob.glob(SESSIONS):
        pid = os.path.basename(f)[:-5]
        try:
            d = json.load(open(f))
        except (OSError, ValueError):
            continue
        if not alive(pid):
            continue
        sid = d.get("sessionId", "")
        m = meta.get(sid, {}) if isinstance(meta.get(sid), dict) else {}
        out.append({"manager_name": m.get("name") or "", "live_name": d.get("name", ""), "sessionId": sid,
                    "pid": int(pid), "cwd": d.get("cwd", "")})
    return out


def resolve(q):
    rows = live_sessions()
    ql = q.strip().lower()
    target = ALIASES.get(ql, q.strip())
    hit = [r for r in rows if r["sessionId"] == q.strip() or r["manager_name"].lower() == target.lower()]
    return hit


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--all" in sys.argv:
        for name in MANAGED:
            hit = resolve(name)
            print(f"{name:20} " + (", ".join(f"{h['live_name']} (pid {h['pid']}, {h['cwd']})" for h in hit) or "NOT RUNNING"))
        return 0
    if not args:
        print(__doc__ or "usage: resolve-session.py <name> [--json] | --all")
        return 2
    hit = resolve(" ".join(args))
    if len(hit) != 1:
        print(("NOT RUNNING: " if not hit else "AMBIGUOUS, ask Pratham: ") + " ".join(args) +
              "".join(f"\n  {h['live_name']} pid {h['pid']} {h['cwd']}" for h in hit), file=sys.stderr)
        return 1
    h = hit[0]
    print(json.dumps(h) if "--json" in sys.argv else h["live_name"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
