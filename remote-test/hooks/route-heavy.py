#!/usr/bin/env python3
"""PreToolUse hook (Bash): send Base's heavy runs to remote-test, so they do not take Mac slots. Never blocks: on any doubt it
leaves the command as is, and remote-test --fallback-local runs it on the Mac when the server or the AWS login is unavailable.

Matches only in a folder whose name starts with companyOS-base: the full suite (ALLOW_FULL_SUITE=1 bun test), `bun test` with a
folder or 3+ paths. Not routed: 1-2 test files (faster on the Mac), lint, typecheck and the repo-wide checks (they need git
history or the git-ignored deny list), and runs whose output files are needed on the Mac (shadow --out, bun build). Opt out per command with REMOTE_TEST=0 (Pratham, 26/12/2026: "route more").
"""
import json
import os
import re
import shlex
import sys

RT = os.path.expanduser("~/.local/bin/remote-test")
SHARD = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "shard_test.py")
MODE_FILE = os.path.expanduser("~/.config/remote-test/mode")  # "server" (default) or "mac": set with `test-where`
SERVER_GROUPS, MAC_GROUPS = 8, 2  # Mac: 2, not 4 (Base 26/12: one full run already takes most free memory)


def mode():
    try:
        return "mac" if open(MODE_FILE).read().strip() == "mac" else "server"
    except OSError:
        return "server"
CONFIG = os.path.expanduser("~/.config/remote-test/config.json")
REPO_RE = re.compile(r"/companyOS-base[^/]*(/|$)")
LEAD_CD = re.compile(r"^\s*cd\s+(\"[^\"]+\"|'[^']+'|\S+)\s*&&\s*(.+)$", re.S)
INSTALL = "(bun install --frozen-lockfile >/dev/null 2>&1 || bun install >/dev/null 2>&1)"  # server only (--setup)


def decide(cmd, cwd):
    """Return the new command, or None to leave it."""
    if "remote-test" in cmd or "REMOTE_TEST=0" in cmd:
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
    kind = heavy(core, where)
    if not kind:
        return None
    q, core = shlex.quote(where), core.strip()
    if mode() == "mac":
        if kind != "full":
            return None  # Mac mode: only the full suite changes (4 groups); everything else runs as typed
        return f"cd {q} && python3 {shlex.quote(os.path.normpath(SHARD))} -j {MAC_GROUPS} -- {shlex.quote(core)}{tail}"
    shard = f"--shard {SERVER_GROUPS} " if kind == "full" else ""
    return f"cd {q} && {RT} --timeout 5400 {shard}--setup {shlex.quote(INSTALL)} -- {shlex.quote(core)}{tail}"


def goes_to_server(cmd, cwd):
    """For mac-guard: True only when this command will run on the test server (not in Mac mode)."""
    return mode() == "server" and bool(decide(cmd, cwd))


ENV = re.compile(r"^[A-Z_][A-Z0-9_]*=\S*$")
# Need git history or the git-ignored private deny list, which the copy does not have: always on the Mac (Base, 26/12).
MAC_ONLY = re.compile(r"scripts/gates|no-company-data|mentions\.test|boot\.test|event-names\.test|sync\.test"
                      r"|root-files|setup-sh-|updater-tools|route-check")  # last line: root-only release checks (Base 26/12)


def heavy(core, where):
    """"full" (full suite), "group" (bun test over a folder or 3+ paths, not the repo-wide checks), or False."""
    words, full = core.split(), False
    while words and ENV.match(words[0]):
        full = full or words[0] == "ALLOW_FULL_SUITE=1"
        words = words[1:]
    if full and words[:2] == ["bun", "test"]:
        return "full"
    if words[:2] == ["bun", "test"] and not full and MAC_ONLY.search(core):
        return False
    if words[:2] == ["bun", "test"]:
        paths, skip = [], False
        for w in words[2:]:
            if skip:
                skip = False
                continue
            if w in ("-t", "--test-name-pattern", "--timeout", "--preload", "--bail", "--rerun-each", "--reporter", "--coverage-dir"):
                skip = w not in ("--bail",)
                continue
            if w.startswith("-"):
                continue
            paths.append(w)
        if not paths:
            return False  # plain `bun test` without ALLOW_FULL_SUITE: Base's own guard decides
        return "group" if (len(paths) >= 3 or any(os.path.isdir(os.path.join(where, x)) for x in paths)) else False
    return False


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
