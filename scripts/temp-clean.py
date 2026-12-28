#!/usr/bin/env python3
"""Deletes leftover test folders in the macOS temp folder. Dry run unless --apply (Pratham, 28/12)."""
import os, shutil, subprocess, sys, time

OLD = 6 * 3600

def temp_root():
    return os.environ.get("TEMP_CLEAN_ROOT") or subprocess.check_output(["getconf", "DARWIN_USER_TEMP_DIR"], text=True).strip()

def open_paths():
    out = subprocess.run(["lsof", "-u", str(os.getuid()), "-Fn"], capture_output=True, text=True).stdout
    paths = [os.path.realpath(l[1:]) for l in out.splitlines() if l.startswith("n/")]
    if not paths:
        sys.exit("lsof gave no paths, so nothing is deleted")
    return paths

def old_dirs(parent, prefix, now):
    try:
        entries = list(os.scandir(parent))
    except FileNotFoundError:
        return []
    return [e.path for e in entries if e.name.startswith(prefix) and e.is_dir(follow_symlinks=False)
            and now - e.stat(follow_symlinks=False).st_mtime > OLD]

def main():
    root, now = os.path.realpath(temp_root()), time.time()
    used = open_paths()
    groups = [("td-test-*", old_dirs(root, "td-test-", now), shutil.rmtree),
              ("brain-stage copies", old_dirs(os.path.join(root, "ticketdesk-4323", "brain-stage"), "", now), shutil.rmtree),
              ("empty no-brain*", old_dirs(root, "no-brain", now), os.rmdir)]
    apply = "--apply" in sys.argv
    for name, dirs, remove in groups:
        free = [d for d in dirs if not any(p == d or p.startswith(d + os.sep) for p in used)]
        done = failed = 0
        for d in free if apply else []:
            try:
                remove(d); done += 1
            except OSError:
                failed += 1
        print(f"{name}: {len(free)} older than 6 h and not open" + (f", {done} deleted, {failed} kept" if apply else " (dry run)"))

if __name__ == "__main__":
    main()
