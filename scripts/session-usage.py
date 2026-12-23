#!/usr/bin/env python3
"""CPU, RSS, running subagents and heavy jobs of each managed session."""
import os
import common

AGENT_WINDOW = 600  # seconds


def heavy_job(cmd):
    words = cmd.split()
    if not words:
        return None
    base = os.path.basename(words[0])
    if base == "java":
        return "mvn" if "maven" in cmd or "surefire" in cmd else "java"
    if base == "mvn":
        return "mvn"
    if base == "bun" and words[1:2] == ["test"]:
        return "bun test"
    if "--headless" in cmd and "--type=" not in cmd and ("Google Chrome" in cmd or "chrome-headless" in cmd or "Chromium" in cmd):
        return "headless Chrome"
    return None


def main():
    procs = common.processes()
    kids = common.children(procs)
    live, dead, notes = common.live_sessions(procs)
    print(common.ist(common.now()))
    bad = False
    for s in common.config()["sessions"]:
        sid, name = s["sessionId"], s["name"]
        if sid not in live:
            print(f"{name} [{sid[:8]}]: not running" + (f" ({dead[sid]})" if sid in dead else ""))
            bad = True
            continue
        ids = common.tree(live[sid]["pid"], procs, kids)
        cpu, rss = sum(procs[i].cpu for i in ids), sum(procs[i].rss for i in ids) / 1048576
        jobs = [(i, heavy_job(procs[i].cmd)) for i in ids]
        jobs = [f"{j} (pid {i})" for i, j in sorted(jobs) if j]
        over = " OVER 6 GB" if rss > 6 else ""
        bad = bad or bool(over)
        print(f"{name} [{sid[:8]}]: pid {live[sid]['pid']}, {len(ids)} processes, CPU {cpu:.0f}%, RSS {rss:.1f} GB{over}, "
              f"subagents active {len(common.running_agents(sid, AGENT_WINDOW))}, heavy jobs: {', '.join(jobs) or 'none'}")
    for n in notes:
        print("note: " + n)
    return 1 if bad else 0


if __name__ == "__main__":
    common.run(main)
