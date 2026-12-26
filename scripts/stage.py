#!/usr/bin/env python3
"""A session updates its own loop card, so the Orchestrator does not relay every step.
Usage: stage.py <loop-id> <building|review|fixing|signoff|merged> "<short note>" [--step N] [--round "..."] [--eta HH:MM]
       steps: building 1 plan 2 tests 3 code 4 simulated run 5 committed; review and signoff 1 read 2 ran 3 verdict; fixing 1 read 2 fixed 3 re-run [--page base]
       stage.py --list [--page base]"""
import datetime, fcntl, json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import common, importlib.util

STAGE = {"building": "Build", "review": "Review", "fixing": "Review", "signoff": "Sign-off", "merged": "Merged"}


def apply(data, lid, state, note, rnd=None, eta=None, now=None, step=None):
    loop = next((l for l in data["loops"] if l["id"] == lid), None)
    if not loop or state not in STAGE:
        raise ValueError(f"unknown loop or state: {lid} {state}")
    now = now or datetime.datetime.now(common.IST)
    loop.update(state=state, stage=STAGE[state], note=common.redact(note, 160), active=state != "merged")
    if step is not None:
        loop.update(step=int(step), stepState=state)
    if rnd:
        loop["round"] = common.redact(rnd, 60)
    if eta:
        h, m = map(int, eta.split(":"))
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if now - at > datetime.timedelta(hours=12):  # a time after midnight means tomorrow
            at += datetime.timedelta(days=1)
        loop["etaAt"] = at.isoformat()
    if state == "merged":
        loop.pop("etaAt", None)
        for i in loop.get("issues", []):
            i["s"] = "merged"
    data["updated"] = f"{now:%d/%m}, {now.hour % 12 or 12}:{now:%M} {'AM' if now.hour < 12 else 'PM'} IST"
    return data


def main(argv):
    opts = {}
    for k in ("--round", "--eta", "--page", "--step"):
        if k in argv:
            i = argv.index(k)
            opts[k] = argv[i + 1]
            del argv[i:i + 2]
    page = opts.get("--page", "base")
    if page not in ("base", "darzi", "inventory", "enigma"):
        sys.exit("unknown page")
    path = os.path.join(ROOT, "progress", page + ".json")
    with open(os.path.join(ROOT, "board", "stage.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with open(path) as f:
            data = json.load(f)
        if argv[:1] == ["--list"]:
            print("\n".join(f"{l['id']}: {l.get('state', '')} - {l['name']}" for l in data["loops"]))
            return
        if len(argv) != 3:
            sys.exit(__doc__)
        apply(data, argv[0], argv[1], argv[2], opts.get("--round"), opts.get("--eta"), step=opts.get("--step"))
        s = importlib.util.spec_from_file_location("ls", os.path.join(ROOT, "scripts", "loops-sync.py"))
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
        with open(path, "w") as f:
            json.dump(m.sync(data), f, indent=1, ensure_ascii=False)
        out = os.path.expanduser(f"~/Desktop/HTML View/{page}-loops-progress.html")
        subprocess.run(["python3", os.path.expanduser("~/.claude/skills/loops-progress/scripts/build.py"), path, out], check=True)
        subprocess.run(["git", "-C", ROOT, "commit", "-qm", f"stage: {argv[0]} {argv[1]}", "--", path], capture_output=True)
        subprocess.run(["git", "-C", ROOT, "push", "-q"], capture_output=True)


if __name__ == "__main__":
    main(sys.argv[1:])
