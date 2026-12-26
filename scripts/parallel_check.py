#!/usr/bin/env python3
"""Lists parts on the loop page that wait without naming what they wait for. Read only."""
import json, os, re, sys

PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "progress", "base.json")
NAMED = re.compile(r"\bwait(s|ing)? (for|on)\b\W+\w", re.I)
IDLE = ("waiting", "notstarted", "planning")


def idle_parts(data):
    out = []
    for loop in data.get("loops", []):
        for name, part in (loop.get("tasks") or {}).items():
            if part.get("s", "waiting") in IDLE and not NAMED.search(part.get("note") or ""):
                out.append(f"{loop['id']}: {name}")
        stopped = loop.get("state") not in (None, "merged") and loop.get("active") is False
        if stopped and not NAMED.search(loop.get("note") or ""):
            out.append(loop["id"])
    return out


def line():
    with open(PAGE) as f:
        parts = idle_parts(json.load(f))
    return "NOT STARTED, no dependency named: " + "; ".join(parts) if parts else ""


if __name__ == "__main__":
    print(line() or "ok: every waiting part names what it waits for")
