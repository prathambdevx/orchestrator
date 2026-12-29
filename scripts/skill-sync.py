#!/usr/bin/env python3
"""Do the global build-loop-v2 and companyOS-base's copy (origin/main) hold the same rules? Exit 1 when not.
Compared: the level table rows and the bold rule titles. Repo commands and wording elsewhere may differ."""
import os, re, subprocess, sys

GLOBAL = os.path.expanduser("~/.claude/skills/build-loop-v2/SKILL.md")
BASE = os.path.expanduser("~/Desktop/Repos/companyOS-base")
BASE_ONLY = {"Client skills.", "What the base has.", "The lists of what the base has:"}  # about base only


def rules(text):
    text = re.sub(r" \(\d\d/\d\d\)", "", text)  # date stamps differ, the rule does not
    rows = re.findall(r"(?m)^\| \*\*L\d[^\n]*$", text)
    titles = re.findall(r"(?m)^(?:\d+\. |\s*- )\*\*([^*]+)\*\*", text)
    return set(rows) | {t.strip() for t in titles}


def differences(a, b):
    return sorted(rules(a) - rules(b)), sorted(rules(b) - rules(a))


def main():
    subprocess.run(["git", "-C", BASE, "fetch", "-q", "origin", "main"], timeout=30, capture_output=True)
    r = subprocess.run(["git", "-C", BASE, "show", "origin/main:.claude/skills/build-loop-v2/SKILL.md"], capture_output=True, text=True, timeout=30)
    with open(GLOBAL) as f:
        mine = f.read()
    if r.returncode or not rules(r.stdout) or not rules(mine):
        sys.exit("skill-sync: CHECK FAILED, a copy could not be read")
    only_global, only_base = differences(mine, r.stdout)
    only_base = [x for x in only_base if x not in BASE_ONLY]
    for where, found in (("only in the global skill", only_global), ("only in base's copy", only_base)):
        for x in found:
            print(f"{where}: {x[:120]}")
    if not only_global and not only_base:
        print("skill-sync: in sync")
    return 1 if only_global or only_base else 0


if __name__ == "__main__":
    sys.exit(main())
