#!/usr/bin/env python3
"""Read-only: exit 0 when heavy test runs reach the test server; else print one line and exit 1 (2: the check broke).

Two checks: the hook is set up and rewrites a sample run, and no session's latest heavy run of the last hour ran on the Mac.
Usage: route_check.py [--minutes 60]
"""
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

sys.dont_write_bytecode = True
HOME = os.path.expanduser("~")
RAN = re.compile(r"Ran \d+ tests? across \d+ files?")


def setup_problem():
    """The hook path when all is set up, as (path, None); else (None, reason)."""
    try:
        with open(f"{HOME}/.claude/settings.json") as f:
            settings = json.load(f)
    except (OSError, ValueError):
        return None, "~/.claude/settings.json cannot be read"
    if settings.get("disableAllHooks"):
        return None, "disableAllHooks is on in ~/.claude/settings.json"
    cmds = [h.get("command", "") for m in settings.get("hooks", {}).get("PreToolUse", []) if "Bash" in m.get("matcher", "")
            for h in m.get("hooks", [])]
    words = [w for c in cmds for w in c.split() if w.endswith("route-heavy.py")]
    if not words:
        return None, "the route-heavy hook is not in ~/.claude/settings.json"
    hook = os.path.expanduser(words[0].strip("\"'"))
    for path, what in ((hook, "the hook file"), (f"{HOME}/.local/bin/remote-test", "~/.local/bin/remote-test"),
                       (f"{HOME}/.config/remote-test/config.json", "the remote-test config")):
        if not os.path.exists(path):
            return None, f"{what} is missing"
    return hook, None


def load(hook):
    spec = importlib.util.spec_from_file_location("route_heavy", hook)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def probe_problem(hook):
    repo = f"{HOME}/Desktop/Repos/companyOS-base"
    if not os.path.isdir(repo):
        return None
    ask = {"tool_name": "Bash", "cwd": repo, "tool_input": {"command": "bun " + "test a.test.ts b.test.ts c.test.ts"}}
    out = subprocess.run([sys.executable, hook], input=json.dumps(ask), capture_output=True, text=True, timeout=20).stdout
    return None if "remote-test" in out else "the hook does not rewrite a 3-file test run"


def runs(path, since, route):
    """(time, on_mac) for each heavy run in one transcript that shows test output."""
    asked = {}
    with open(path, errors="replace") as f:
        for line in f:
            # Parse only a line that can matter: a test command, or the result of one (most of the run time was parsing).
            if not ('"tool_use"' in line and "bun " in line) and not any(i in line for i in asked):
                continue
            try:
                d = json.loads(line)
                at = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
                content = d["message"]["content"]
            except (ValueError, KeyError, TypeError):
                continue
            if at < since or not isinstance(content, list):
                continue
            for x in content:
                if x.get("type") == "tool_use" and x.get("name") == "Bash":
                    cmd = x.get("input", {}).get("command", "")
                    # A grep or head filter, or a redirect to a file, can hide the server's lines: not evidence either way.
                    if "bun " not in cmd or re.search(r"\|\s*(grep|head)|(^|\s)>>?\s*[\w./~-]", cmd) or not route.decide(cmd, d.get("cwd") or "/"):
                        continue
                    asked[x["id"]] = at
                elif x.get("type") == "tool_result" and x.get("tool_use_id") in asked:
                    at = asked.pop(x["tool_use_id"])
                    c = x.get("content")
                    text = "".join(i.get("text", "") for i in c if isinstance(i, dict)) if isinstance(c, list) else str(c)
                    if "[remote-test]" in text:
                        yield at, False
                    elif RAN.search(text):
                        yield at, True


def evidence_problem(route, minutes):
    since = time.time() - minutes * 60
    latest = {}  # session -> its latest heavy run; a later run on the server clears the alarm
    for path in glob.glob(f"{HOME}/.claude/projects/*/*.jsonl") + glob.glob(f"{HOME}/.claude/projects/*/*/subagents/**/*.jsonl", recursive=True):
        parts = os.path.relpath(path, f"{HOME}/.claude/projects").split(os.sep)
        session = parts[1].removesuffix(".jsonl")
        try:
            if os.path.getmtime(path) < since:
                continue
            for run in runs(path, since, route):
                if run[0] >= latest.get(session, run)[0]:  # equal times: the later line wins
                    latest[session] = run
        except FileNotFoundError:
            continue  # removed while the check ran
    bad = sorted((at, s) for s, (at, on_mac) in latest.items() if on_mac)
    if not bad:
        return None
    at, session = bad[-1]
    return (f"session {session[:8]} ran a heavy test on the Mac at {datetime.fromtimestamp(at):%-I:%M %p}: "
            "restart that session so it loads the hook" + (f" ({len(bad)} sessions)" if len(bad) > 1 else ""))


def main(argv):
    minutes = int(argv[argv.index("--minutes") + 1]) if "--minutes" in argv else 60
    hook, problem = setup_problem()
    if not problem:
        route = load(hook)
        if route.mode() == "mac":
            return 0  # switched to the Mac on purpose
        problem = probe_problem(hook) or evidence_problem(route, minutes)
    if problem:
        print(f"test routing: {problem}")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        print(f"test routing: the check itself failed: {type(e).__name__}: {e}")
        sys.exit(2)
