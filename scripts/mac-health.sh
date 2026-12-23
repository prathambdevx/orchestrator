#!/bin/bash
# Load, memory, swap, pressure and top processes. Exit 0 ok, 1 over a limit, 2 check failed.
export MON_SCRIPTS="$(cd "$(dirname "$0")" && pwd)"
exec python3 -B - <<'PY'
import os, sys
sys.path.insert(0, os.environ["MON_SCRIPTS"])
import common


def main():
    load, mem, swap, level = common.read_machine()
    procs = common.processes()
    kids = common.children(procs)
    live, _, notes = common.live_sessions(procs)
    names = {s["sessionId"]: s["name"] for s in common.config()["sessions"]}
    samples = [s for s in common.read_state("swap.json").get("samples", []) if 0 <= common.now() - s[0] <= 600]
    old = [s for s in samples if common.now() - s[0] >= 60]
    common.write_state("swap.json", {"samples": (samples + [[common.now(), swap]])[-20:]})
    over = []

    def line(bad, text):
        over.append(bad)
        print(("OVER " if bad else "ok   ") + text)

    print(common.ist(common.now()))
    line(load > 20, f"load {load:.1f} (limit 20)")
    line(mem < 2, f"free+inactive {mem:.1f} GB (limit 2)")
    if old:
        grew = swap - old[0][1]
        line(grew > 0.5, f"swap {swap:.1f} GB, changed {grew:+.1f} GB in {(common.now() - old[0][0]) / 60:.0f} min (limit +0.5)")
    else:
        line(False, f"swap {swap:.1f} GB (growth not known yet: no sample from 1 to 10 min ago)")
    line(level > 1, "memory pressure " + ("critical" if level >= 4 else "warn" if level > 1 else "normal"))
    big = []
    for sid, d in live.items():
        rss = sum(procs[i].rss for i in common.tree(d["pid"], procs, kids)) / 1048576
        big.append((rss, names.get(sid, d.get("name"))))
    big.sort(key=lambda x: -x[0])
    for rss, name in big:
        if rss > 6:
            line(True, f"session {name} RSS {rss:.1f} GB (limit 6)")
    if not any(r > 6 for r, _ in big):
        line(False, "session RSS, largest " + (f"{big[0][1]} {big[0][0]:.1f} GB" if big else "none live") + " (limit 6)")
    for title, key in (("CPU", lambda p: -p.cpu), ("RSS", lambda p: -p.rss)):
        print(f"top 10 by {title}:")
        for p in sorted(procs.values(), key=key)[:10]:
            print(f"  {p.pid:>6} {p.cpu:5.1f}% {p.rss / 1024:7.0f} MB  {common.redact(p.cmd)}")
    for n in notes:
        print("note: " + n)
    return 1 if any(over) else 0


common.run(main)
PY
