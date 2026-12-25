#!/usr/bin/env python3
"""PreToolUse hook (Bash): send Base full-suite runs to remote-test. Never blocks: on any doubt it leaves the command as is,
and remote-test --fallback-local runs it on the Mac when the server or the AWS login is unavailable.

Matches only: a git repo whose folder name starts with companyOS-base, and a command with ALLOW_FULL_SUITE=1 and `bun test`.
Opt out per command with REMOTE_TEST=0 in the command.
"""
import json
import os
import re
import shlex
import sys

RT = os.path.expanduser("~/.local/bin/remote-test")
CONFIG = os.path.expanduser("~/.config/remote-test/config.json")
REPO_RE = re.compile(r"/companyOS-base[^/]*(/|$)")
LEAD_CD = re.compile(r"^\s*cd\s+(\"[^\"]+\"|'[^']+'|\S+)\s*&&\s*(.+)$", re.S)
INSTALL = "if [ -n \"${REMOTE_TEST_JOB:-}\" ]; then (bun install --frozen-lockfile >/dev/null 2>&1 || bun install >/dev/null 2>&1); fi; "  # server only


def decide(cmd, cwd):
    """Return the new command, or None to leave it."""
    if "remote-test" in cmd or "REMOTE_TEST=0" in cmd or "ALLOW_FULL_SUITE=1" not in cmd or not re.search(r"\bbun test\b", cmd):
        return None
    m = LEAD_CD.match(cmd)
    where, rest = (os.path.expanduser(m.group(1).strip("'\"")), m.group(2)) if m else (cwd, cmd)
    where = os.path.normpath(os.path.join(cwd, where))
    if not REPO_RE.search(where + "/") or not os.path.isdir(where):
        return None
    # Redirects and pipes stay on the Mac (remote-test streams the output back). Only a strict tail is accepted.
    cut = re.search(r"\s(\d?>>?|\|)", rest)
    core, tail = (rest[:cut.start()], rest[cut.start():]) if cut else (rest, "")
    if re.search(r"[;&|<>\n'\"]|\$\(|`", core):
        return None
    safe_tail = r"(\s+(2>&1|>>?\s*[\w./~-]+|\|\s*(tail|head|grep)(\s+-?[\w.-]+)*))*\s*"
    if not re.fullmatch(safe_tail, tail):
        return None  # anything else (chains, &, $(), quotes): too risky to rewrite
    return f"cd {shlex.quote(where)} && {RT} --fallback-local --timeout 5400 -- {shlex.quote(INSTALL + core.strip())}{tail}"


def main():
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") != "Bash" or not (os.path.exists(RT) and os.path.exists(CONFIG)):
            return
        inp = data.get("tool_input") or {}
        new = decide(inp.get("command", ""), data.get("cwd") or os.getcwd())
        if not new:
            return
        out = dict(inp)
        out["command"] = new
        # No permissionDecision: the rewritten command still goes through the normal permission rules.
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": out}}))
    except Exception:
        return  # never block a command because of this hook


if __name__ == "__main__":
    main()
