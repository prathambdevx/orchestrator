#!/usr/bin/env python3
"""Checks that every hook in settings.json exists and parses, and shows recent errors. NEVER runs a hook."""
import ast, glob, json, os, re, shlex, shutil
import common

DAY = 86400


def check_command(command):
    """(script or binary name, problem or None) for one hook command, without running it."""
    words = shlex.split(command)
    while words and (words[0] in ("nohup", "env", "exec") or re.match(r"[A-Za-z_]\w*=", words[0])):
        words.pop(0)
    if not words:
        return command[:40], "empty command"
    words = [os.path.expanduser(os.path.expandvars(w)) for w in words]
    prog = words[0]
    if not (shutil.which(prog) if os.sep not in prog else os.path.isfile(prog) and os.access(prog, os.X_OK)):
        return os.path.basename(prog), "program is missing or not executable"
    if re.fullmatch(r"python[\d.]*", os.path.basename(prog)):
        script = next((w for w in words[1:] if not w.startswith("-")), None)
        if not script:
            return prog, "no script named"
        name = os.path.basename(script)
        if not os.path.isfile(script):
            return name, "file is missing"
        try:
            with open(script, "rb") as f:
                ast.parse(f.read(), script)
        except (SyntaxError, ValueError) as e:
            return name, f"syntax error at line {getattr(e, 'lineno', '?')}"
        return name, None
    if os.path.basename(prog) in ("bash", "sh", "zsh") and "-c" not in words:
        script = next((w for w in words[1:] if not w.startswith("-")), None)
        if not script or not os.path.isfile(script):
            return os.path.basename(script or prog), "file is missing"
    return os.path.basename(prog), None


def main():
    settings = common.path("MON_SETTINGS", "~/.claude/settings.json")
    hooks_dir = common.path("MON_HOOKS_DIR", "~/.claude/hooks")
    with open(settings) as f:
        raw = f.read()
    data = json.loads(raw)
    print(common.ist(common.now()))
    bad, names = 0, []
    for event, groups in data.get("hooks", {}).items():
        for g in groups:
            for h in g.get("hooks", []):
                if h.get("type") != "command":
                    continue
                try:
                    name, problem = check_command(h.get("command", ""))
                except ValueError:
                    name, problem = event, "command line cannot be parsed"
                names.append(name)
                if problem:
                    bad += 1
                    print(f"BROKEN {event} {name}: {problem}")
    if not names:
        raise ValueError("no hooks found in settings.json")
    print(f"{len(names)} hook commands checked, {bad} broken")

    logs = sorted(glob.glob(os.path.join(hooks_dir, "*.log")))
    logged = set()
    for log in logs:
        logged.add(os.path.basename(log)[:-4])
        with open(log, "rb") as f:
            f.seek(max(0, os.path.getsize(log) - 200000))
            lines = f.read().decode(errors="replace").splitlines()
        hits = [l for l in lines if re.search(r"(?i)\b(block(ed)?|den(y|ied)|error|traceback|fail(ed)?)\b", l)]
        recent = common.now() - os.path.getmtime(log) < DAY
        print(f"log {os.path.basename(log)}: last write {common.ist(os.path.getmtime(log))}, {len(hits)} error or block lines")
        if hits and recent:
            bad += 1
            for l in hits[-3:]:
                print("  " + common.redact(l))
    silent = sorted({n[:-3] for n in names if n.endswith(".py")} - logged)
    print(f"no log for {len(silent)} hooks, so their blocks and errors are not visible here: {', '.join(silent)}")
    last = os.path.join(hooks_dir, "state", "worktree-cleanup.last")
    if os.path.exists(last):
        print(f"worktree cleanup last ran {common.ist(os.path.getmtime(last))}")
    kinds = [k for k, _ in common.find_secrets(raw)]
    if kinds:
        bad += 1
        print(f"SECRET settings.json holds {len(kinds)} token-like strings ({', '.join(sorted(set(kinds)))}); values not shown")
    return 1 if bad else 0


if __name__ == "__main__":
    common.run(main)
