#!/usr/bin/env python3
"""Run one `bun test` command as N parallel groups of test files, then merge the output and the exit code.

Usage: shard_test.py -j 8 -- 'ALLOW_FULL_SUITE=1 BUNDLE_DIR=bundles/test bun test [options] [folders]'
Each group gets its own TMPDIR. Output of a group is printed when the group ends; a summary and every (fail) line follow.
Exit code: 0 only when every group passed. Built 26/12/2026 (Pratham: "split the files into 8 groups ... for mac also").
"""
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time

# Base, 26/12: files that share port 4387 run in one group; timing-sensitive and fixed-path files run alone at the end.
TOGETHER = [("src/core/required-secrets.test.ts", "src/plugins/github/sandbox-probes.test.ts")]
SERIAL_NAMES = ("scripts/shadow-waiting.test.ts", "scripts/shadow-follow.test.ts", "src/brain/brain-home.test.ts")
# Tests that build a program: Bun 1.3.6 writes a zero-filled one on tmpfs, so on the server their temp base is on disk (26/12).
BUILD_NAMES = ("scripts/build.test.ts",)  # checked 26/12: the only one that differs (sim, local-sim, assets, tla, env-inline pass either way)
DISK_TMP = "/srv/cache"
LOCK = "/srv/cache/full-suite.lock"
TIMED = re.compile(rb"(Date\.now\(\)|performance\.now\(\)|took|ms)[^;]{0,60}toBeLessThan\([0-9_]{2,5}\)")
TEST = re.compile(r"(\.test|_test|\.spec|_spec)\.(ts|tsx|js|jsx|mjs|cjs|mts|cts)$")
SKIP_DIRS = {"node_modules", ".git", "dist"}
ENV = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")
VALUE_OPTS = {"-t", "--test-name-pattern", "--timeout", "--preload", "--rerun-each", "--reporter", "--coverage-dir", "--bail"}


def parse(cmd):
    words = shlex.split(cmd)
    env = {}
    while words and ENV.match(words[0]):
        k, v = ENV.match(words[0]).groups()
        env[k] = v
        words = words[1:]
    if words[:2] != ["bun", "test"]:
        raise SystemExit("shard_test: the command must be `[VAR=value ...] bun test [options] [folders]`")
    opts, roots, i = [], [], 2
    while i < len(words):
        w = words[i]
        if w in VALUE_OPTS and i + 1 < len(words) and not words[i + 1].startswith("-"):
            opts += [w, words[i + 1]]
            i += 2
            continue
        (opts if w.startswith("-") else roots).append(w)
        i += 1
    return env, opts, roots


def find_tests(roots):
    out = []
    for r in roots or ["."]:
        if os.path.isfile(r):
            out.append(r)
            continue
        for root, dirs, files in os.walk(r):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            out += [os.path.join(root, f) for f in sorted(files) if TEST.search(f)]
    return sorted({"./" + os.path.relpath(p) for p in out})


def serial(path):
    if path.lstrip("./") in SERIAL_NAMES:
        return True
    try:
        with open(path, "rb") as f:
            return bool(TIMED.search(f.read()))
    except OSError:
        return False


def load_timings():
    """Per-file run time in ms from an earlier full run (.remote-test/timings.json in a server job, or REMOTE_TEST_TIMINGS)."""
    import json
    for path in (os.environ.get("REMOTE_TEST_TIMINGS"), ".remote-test/timings.json"):
        try:
            if path:
                return json.load(open(path))
        except (OSError, ValueError):
            pass
    return {}


def split(files, n):
    """Parallel groups (greedy by file size, TOGETHER pairs kept in one group) plus one serial group run alone at the end."""
    tail = [f for f in files if serial(f)]
    rest = [f for f in files if f not in tail]
    units, used = [], set()
    for pair in TOGETHER:
        members = [f for f in rest if f.lstrip("./") in pair]
        if members:
            units.append(members)
            used.update(members)
    units += [[f] for f in rest if f not in used]
    times = load_timings()
    # Measured time when known (ms), else a size guess; every file also has a fixed start-up cost.
    size = lambda u: sum(times.get(f, os.path.getsize(f) // 10) + 300 for f in u)
    groups, load = [[] for _ in range(n)], [0] * n
    for u in sorted(units, key=lambda u: -size(u)):
        k = load.index(min(load))
        groups[k] += u
        load[k] += size(u)
    return [sorted(g) for g in groups if g], sorted(tail)


def main(argv):
    if "--" not in argv:
        raise SystemExit(__doc__)
    cut = argv.index("--")
    head, tail = argv[:cut], argv[cut + 1:]
    n = int(head[head.index("-j") + 1]) if "-j" in head else 8
    env_add, opts, roots = parse(" ".join(tail) if len(tail) > 1 else tail[0])
    files = find_tests(roots)
    groups, tail_group = split(files, max(1, n))
    print(f"[shard] {len(files)} test files: {len(groups)} parallel groups, then {len(tail_group)} timing-sensitive files alone",
          file=sys.stderr, flush=True)
    if os.environ.get("REMOTE_TEST_JOB"):  # on the server: one full suite at a time (fixed ports, fixed paths), Base 26/12
        import fcntl
        lock = open(LOCK, "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("[shard] another full suite runs on the server: waiting for it", file=sys.stderr, flush=True)
            fcntl.flock(lock, fcntl.LOCK_EX)
    t0, lock_out, results = time.time(), threading.Lock(), {}
    builds = []
    if os.environ.get("REMOTE_TEST_JOB"):
        builds = sorted(f for f in files if f.lstrip("./") in BUILD_NAMES)
        groups = [g for g in ([f for f in g if f not in builds] for g in groups) if g]
        tail_group = [f for f in tail_group if f not in builds]
    total = len(groups) + bool(tail_group) + bool(builds)

    def run(k, group, disk=False):
        tmp = tempfile.mkdtemp(prefix=f"shard{k}-")
        env = dict(os.environ, **env_add, TMPDIR=tmp)
        if os.environ.get("REMOTE_TEST_JOB"):  # server: each group also gets its own HOME (Base 26/12); the Mac keeps the real one
            os.makedirs(os.path.join(tmp, "home"), exist_ok=True)
            env["HOME"] = os.path.join(tmp, "home")
        if disk:
            env["TD_TMP_BASE"] = tempfile.mkdtemp(prefix="tdbase-", dir=DISK_TMP)
        p = subprocess.run(["bun", "test", *opts, *group], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = p.stdout.decode("utf-8", "replace")
        ran = re.findall(r"Ran \d+ tests? across (\d+) files?", out)
        code = p.returncode
        note = ""
        if not ran or int(ran[-1]) < len(group):  # a group that died early or skipped files counts as failed
            note = f" (ran {ran[-1] if ran else 0} of {len(group)} files: counted as failed)"
            code = code or 1
        with lock_out:
            results[k] = (code, out)
            sys.stdout.write(f"\n===== group {k + 1}/{total}: {len(group)} files, exit {code}{note}, {time.time() - t0:.0f}s =====\n")
            sys.stdout.write(out)
            sys.stdout.flush()
        subprocess.run(["rm", "-rf", tmp, *([env["TD_TMP_BASE"]] if disk else [])])

    threads = [threading.Thread(target=run, args=(k, g)) for k, g in enumerate(groups)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if tail_group:
        run(len(groups), tail_group)  # alone, after the parallel groups
    if builds:
        run(total - 1, builds, disk=True)
    passed = failed = 0
    fails = []
    for code, out in results.values():
        m = re.findall(r"^\s*(\d+) pass\s*$", out, re.M)
        f = re.findall(r"^\s*(\d+) fail\s*$", out, re.M)
        passed += int(m[-1]) if m else 0
        failed += int(f[-1]) if f else 0
        fails += [line for line in out.splitlines() if line.startswith("(fail)")]
    bad = [k + 1 for k, (code, _) in sorted(results.items()) if code != 0]
    print(f"\n===== shard summary: {len(files)} files, {total} groups, {time.time() - t0:.0f}s =====")
    print(f" {passed} pass\n {failed} fail")
    if bad:
        print(f"groups with a non-zero exit: {bad}")
    for line in fails:
        print(line)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
