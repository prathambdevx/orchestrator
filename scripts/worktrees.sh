#!/bin/bash
# Leftover git worktrees by owner. Runs worktree-cleanup.py with --report only (it may git fetch). Removes nothing.
export MON_SCRIPTS="$(cd "$(dirname "$0")" && pwd)"
exec python3 -B - <<'PY'
import os, re, subprocess, sys
sys.path.insert(0, os.environ["MON_SCRIPTS"])
import common


def owner(name, sessions):
    for s in sessions:
        if any(name.startswith(p) for p in s.get("worktreePrefixes", [])):
            return s["name"]
    return "owner unknown"


def main():
    hook = common.path("MON_WORKTREE_HOOK", "~/.claude/hooks/worktree-cleanup.py")
    if not os.path.isfile(hook):
        raise FileNotFoundError("worktree-cleanup.py is missing")
    r = subprocess.run([sys.executable, hook, "--report"], capture_output=True, text=True, errors="replace",
                       stdin=subprocess.DEVNULL, timeout=300)
    if r.returncode or not re.search(r"^\d+ to remove, \d+ kept$", r.stdout, re.M):
        raise RuntimeError(f"the report did not finish (exit {r.returncode})")
    sessions = common.config()["sessions"]
    groups, removable = {}, 0
    for line in r.stdout.splitlines():
        m = re.match(r"(REMOVE|KEEP)\s+(.+?): (.*)$", line)
        if m:
            removable += m.group(1) == "REMOVE"
            groups.setdefault(owner(m.group(2), sessions), []).append(f"  {m.group(1):6} {m.group(2)}: {common.redact(m.group(3), 100)}")
    print(common.ist(common.now()))
    for who in sorted(groups):
        print(f"{who} ({len(groups[who])}):")
        print("\n".join(groups[who]))
    print(f"{sum(map(len, groups.values()))} worktrees left, {removable} safe to remove" if groups else "No worktrees left over.")
    return 1 if removable else 0


common.run(main)
PY
