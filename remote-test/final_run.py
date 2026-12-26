#!/usr/bin/env python3
"""On the server, inside a job: run Base's `bun run test:full`, then every file that failed or did not run again, alone.

A file counts as failed only when it also fails alone (Base, 26/12). Logs end up in .final-logs/ of the job copy.
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ALONE = ("scripts/shadow-waiting.test.ts", "scripts/shadow-follow.test.ts")
BUILDS = ("scripts/build.test.ts", "src/plugins/code/hosts/local-sim.test.ts", "src/core/sim.test.ts")
HEADER = re.compile(r"^(\S+\.(?:test|spec)\.\w+):$")
OUT = ".final-logs"


def failed_in(log_text):
    """Files with a (fail) line or an unhandled error under their header."""
    bad, cur = set(), None
    for line in log_text.splitlines():
        m = HEADER.match(line.strip())
        if m:
            cur = m.group(1)
        elif cur and (line.startswith("(fail)") or line.startswith("# Unhandled error")):
            bad.add(cur)
    return bad


def to_rerun(logdir, all_files):
    ran, bad = set(), set()
    for path in glob.glob(os.path.join(logdir, "*.xml")):
        ran |= set(re.findall(r'<testsuite [^>]*file="([^"]+)"', open(path, errors="replace").read()))
    for path in glob.glob(os.path.join(logdir, "*.log")):
        bad |= failed_in(open(path, errors="replace").read())
    return sorted(bad | (set(all_files) - ran))  # a group that was stopped leaves its files without a report


def alone(name):
    home = tempfile.mkdtemp()
    env = dict(os.environ, HOME=os.path.join(home, "home"), TMPDIR=os.path.join(home, "tmp"), BUNDLE_DIR="bundles/test")
    os.makedirs(env["HOME"])
    os.makedirs(env["TMPDIR"])
    disk = tempfile.mkdtemp(dir="/srv/cache") if name in BUILDS else None
    if disk:
        env["TD_TMP_BASE"] = disk
    with open(os.path.join(OUT, "alone-" + name.replace("/", "_") + ".log"), "wb") as log:
        code = subprocess.run(["timeout", "900", "bun", "test", "./" + name], env=env, stdout=log, stderr=subprocess.STDOUT).returncode
    for d in (home, disk):
        if d:
            shutil.rmtree(d, ignore_errors=True)
    print(f"alone: exit {code} {name}", flush=True)
    return name, code


def main():
    only = sys.argv[1:]  # folders, for a short trial; none = the whole suite
    os.makedirs(OUT, exist_ok=True)
    listing = subprocess.run(["bun", "run", "test:full", "--groups", "8", "--list", *only], capture_output=True, text=True).stdout
    all_files = sorted({x.strip().removeprefix("./") for x in listing.splitlines() if re.match(r"^\S+\.(test|spec)\.\w+$", x.strip())})
    disk = tempfile.mkdtemp(dir="/srv/cache")
    p = subprocess.run(["bun", "run", "test:full", "--groups", "8", "--own-home", *only], env=dict(os.environ, TEST_DISK_TMP=disk),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    print(p.stdout, flush=True)
    shutil.rmtree(disk, ignore_errors=True)
    m = re.search(r"^logs: (\S+)", p.stdout, re.M)
    if not m or not all_files:
        print("FINAL: test:full gave no logs or no file list; nothing can be judged")
        return 2
    shutil.copytree(m.group(1), OUT, dirs_exist_ok=True)
    again = to_rerun(OUT, all_files)
    print(f"\n===== {len(all_files)} files listed; {len(again)} run again alone =====", flush=True)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(alone, [f for f in again if f not in ALONE]))
    results += [alone(f) for f in again if f in ALONE]
    bad = sorted(n for n, code in results if code != 0)
    print(f"\nFINAL: {len(again) - len(bad)} passed alone, {len(bad)} failed alone")
    for n in bad:
        print(f"FINAL-FAILED {n}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
