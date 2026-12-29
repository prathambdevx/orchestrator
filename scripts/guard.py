"""Read-only limit watch. Prints only on a breach lasting 3 checks, on recovery (5 checks), or on error."""
import collections, os, subprocess, sys, time
import common, parallel_check


BIG_GB = 4  # one process outside the sessions: a stuck Chrome tab reached 7 GB on 30/12


def sessions(names, procs):
    kids = common.children(procs)
    live, _, _ = common.live_sessions(procs)
    out, own = [], set()
    for sid, d in live.items():
        ids = common.tree(d["pid"], procs, kids)
        own.update(ids)
        out.append((names.get(sid, d.get("name")), sum(procs[i].cpu for i in ids), sum(procs[i].rss for i in ids) / 1048576))
    return out, own


def check(swaps):
    load, mem, swap, level = common.read_machine()
    procs = common.processes()
    ss, own = sessions({s["sessionId"]: s["name"] for s in common.config()["sessions"]}, procs)
    swaps.append(swap)
    bad = {}
    if load > 20:
        bad["load"] = f"load {load:.1f} > 20"
    if load >= 30:  # its own key, so a load that keeps growing alerts again
        bad["load30"] = f"load {load:.1f} >= 30"
    if mem < 2:
        bad["mem"] = f"free+inactive {mem:.1f} GB < 2"
    if len(swaps) == 4 and swaps[-1] - swaps[0] > 0.5:
        bad["swap"] = f"swap grew {swaps[-1] - swaps[0]:.1f} GB in 3 min"
    if level > 1:
        bad["pressure"] = "memory pressure " + ("critical" if level >= 4 else "warn")
    for n, c, r in ss:
        if r > 6:
            bad["rss:" + str(n)] = f"{n} RSS {r:.1f} GB > 6"
    for pid, p in procs.items():
        if pid not in own and p.rss / 1048576 > BIG_GB:
            bad[f"big:{pid}"] = f"BIG PROCESS pid {pid} {p.rss / 1048576:.1f} GB"
    top = ", ".join(f"{n} {c:.0f}% CPU {r:.1f} GB" for n, c, r in sorted(ss, key=lambda s: -s[1] - s[2] * 50)[:3])
    return bad, f"load {load:.1f}, mem {mem:.1f} GB, swap {swap:.1f} GB | top: {top}"


def routing():
    """Test Server's read-only check; "" when fine."""
    check = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "remote-test", "route_check.py")
    try:
        r = subprocess.run([sys.executable, "-I", check], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return f"test routing: the check did not run ({type(e).__name__})"
    return "" if r.returncode == 0 else common.redact(r.stdout.strip() or "test routing: the check broke", 200)


class Watch:
    def __init__(self):
        self.swaps, self.count, self.alerted = collections.deque(maxlen=4), collections.Counter(), set()
        self.clean, self.errs = 0, 0

    def step(self):
        """One check; returns the line to print, or None."""
        try:
            bad, line = check(self.swaps)
        except Exception as e:
            self.errs += 1
            return f"GUARD ERROR, limits not being checked: {e!r}" if self.errs % 30 == 3 else None
        self.errs = 0
        for k in list(self.count):
            if k not in bad:
                del self.count[k]
        for k in bad:
            self.count[k] += 1
        out = []
        # swap already spans 3 minutes, so it needs one check only
        new = [k for k in bad if k not in self.alerted and (self.count[k] >= 4 or k == "swap")]
        if new:
            self.alerted.update(new)
            out.append("OVER LIMIT 3 min: " + "; ".join(bad[k] for k in new) + " | " + line)
        self.clean = 0 if bad else self.clean + 1
        if self.alerted and self.clean >= 6:
            out.append("RECOVERED 5 min: " + line)
            self.alerted.clear()
        return "\n".join(out) or None


def once():
    bad, line = check(collections.deque(maxlen=4))
    print(("over now: " + "; ".join(bad.values()) if bad else "ok now") + " | " + line)
    return 1 if bad else 0


if __name__ == "__main__":
    if "--once" in sys.argv:
        common.run(once)
    watch, minute, said, waits = Watch(), 0, "", ""
    while True:
        out = watch.step()
        if out:
            print(out, flush=True)
        if minute % 10 == 0:  # are tests still going to the server?
            line = routing()
            if line and line != said:
                print(line, flush=True)
            said = line
            try:
                found = parallel_check.line()
            except (OSError, ValueError) as e:
                found = f"parallel check did not run ({type(e).__name__})"
            if found and found != waits:
                print(found, flush=True)
            waits = found
        minute += 1
        time.sleep(60)
