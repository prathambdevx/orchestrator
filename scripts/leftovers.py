#!/usr/bin/env python3
"""Processes older than 2 hours: long-running children of sessions, and orphans in a repo or scratchpad. Never kills."""
import os, re
import common

MIN_AGE = 7200
SHELLS = ("zsh", "bash", "sh", "-zsh", "-bash", "login")


def in_scope(cwd):
    real = cwd or ""
    roots = [common.repos_root(), os.path.realpath(common.repos_root())]
    if any(real == r or real.startswith(r + os.sep) for r in roots):
        return True
    return bool(re.match(r"(/private)?/tmp/claude-", real))


def main():
    procs = common.processes()
    kids = common.children(procs)
    live, _, notes = common.live_sessions(procs)
    cfg = common.config()
    names = {s["sessionId"]: s["name"] for s in cfg["sessions"]}
    normal = [w.lower() for w in cfg.get("normalCommands", [])]

    def skip(p):
        first = p.cmd.split(" ", 1)[0]
        return (p.age < MIN_AGE or common.is_claude(p.cmd) or os.path.basename(first) in ("claudex",)
                or first.startswith(("/System/", "/usr/libexec/", "/usr/sbin/", "/Applications/", "/Library/"))
                or any(w in p.cmd.lower() for w in normal))

    owned, mine = {}, set()
    for sid, d in live.items():
        for i in common.tree(d["pid"], procs, kids):
            owned[i] = names.get(sid, d.get("name"))
    # this check itself, and the shells that launched each live session
    for i in [os.getpid()] + [d["pid"] for d in live.values()]:
        if i != os.getpid():
            i = procs[i].ppid
        while i in procs and i > 1 and i not in mine:
            mine.add(i)
            i = procs[i].ppid

    children_of_sessions = [p for i, p in procs.items() if i in owned and i not in mine and not skip(p)]
    orphan_roots = [p.pid for p in procs.values() if p.ppid == 1 and p.pid not in owned]
    candidates = [i for r in orphan_roots for i in common.tree(r, procs, kids) if i not in owned and i not in mine and not skip(procs[i])]
    cwds = common.lsof_cwds(sorted(set(candidates + [p.pid for p in children_of_sessions])))
    if candidates and not cwds:
        raise ValueError("lsof gave no folders, so orphans cannot be checked")
    homes = cfg.get("normalFolders", [])
    orphans = [procs[i] for i in sorted(set(candidates)) if in_scope(cwds.get(i))
               and not any(os.sep + h in cwds[i] for h in homes)]

    print(common.ist(common.now()))

    def show(found, owner):
        """One line per process tree: the top one, with the pids under it."""
        ids = {p.pid for p in found}
        for p in sorted(found, key=lambda p: p.pid):
            if p.ppid in ids:
                continue
            under = [i for i in common.tree(p.pid, procs, kids) if i in ids and i != p.pid]
            also = f" (with pids {', '.join(map(str, sorted(under)))})" if under else ""
            print(f"  pid {p.pid}{also}, {p.age / 3600:.1f} h, {p.rss / 1024:.0f} MB, {owner(p)}, "
                  f"folder {cwds.get(p.pid, 'unknown')}: {common.redact(p.cmd)}")

    if children_of_sessions:
        print("Running 2+ hours under a live session (the owner decides):")
        show(children_of_sessions, lambda p: f"owner {owned[p.pid]}")
    if orphans:
        print("Belongs to no live session, 2+ hours, in a repo or claude scratchpad:")
        show(orphans, lambda p: "owner unknown")
    if not children_of_sessions and not orphans:
        print("No leftover process older than 2 hours.")
    for n in notes:
        print("note: " + n)
    return 1 if children_of_sessions or orphans else 0


if __name__ == "__main__":
    common.run(main)
