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


def split(files, n):
    """Greedy by file size (a rough stand-in for run time), biggest first; keeps whole folders apart only by size."""
    groups = [[] for _ in range(n)]
    load = [0] * n
    for f in sorted(files, key=lambda p: -os.path.getsize(p)):
        k = load.index(min(load))
        groups[k].append(f)
        load[k] += os.path.getsize(f) + 2000  # each file also has a fixed start-up cost
    return [sorted(g) for g in groups if g]


def main(argv):
    if "--" not in argv:
        raise SystemExit(__doc__)
    cut = argv.index("--")
    head, tail = argv[:cut], argv[cut + 1:]
    n = int(head[head.index("-j") + 1]) if "-j" in head else 8
    env_add, opts, roots = parse(" ".join(tail) if len(tail) > 1 else tail[0])
    files = find_tests(roots)
    groups = split(files, max(1, n))
    print(f"[shard] {len(files)} test files in {len(groups)} groups", file=sys.stderr, flush=True)
    t0, lock, results = time.time(), threading.Lock(), {}

    def run(k, group):
        tmp = tempfile.mkdtemp(prefix=f"shard{k}-")
        env = dict(os.environ, **env_add, TMPDIR=tmp)
        p = subprocess.run(["bun", "test", *opts, *group], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = p.stdout.decode("utf-8", "replace")
        with lock:
            results[k] = (p.returncode, out)
            sys.stdout.write(f"\n===== group {k + 1}/{len(groups)}: {len(group)} files, exit {p.returncode}, {time.time() - t0:.0f}s =====\n")
            sys.stdout.write(out)
            sys.stdout.flush()
        subprocess.run(["rm", "-rf", tmp])

    threads = [threading.Thread(target=run, args=(k, g)) for k, g in enumerate(groups)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    passed = failed = 0
    fails = []
    for code, out in results.values():
        m = re.findall(r"^\s*(\d+) pass\s*$", out, re.M)
        f = re.findall(r"^\s*(\d+) fail\s*$", out, re.M)
        passed += int(m[-1]) if m else 0
        failed += int(f[-1]) if f else 0
        fails += [line for line in out.splitlines() if line.startswith("(fail)")]
    bad = [k + 1 for k, (code, _) in sorted(results.items()) if code != 0]
    print(f"\n===== shard summary: {len(files)} files, {len(groups)} groups, {time.time() - t0:.0f}s =====")
    print(f" {passed} pass\n {failed} fail")
    if bad:
        print(f"groups with a non-zero exit: {bad}")
    for line in fails:
        print(line)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
