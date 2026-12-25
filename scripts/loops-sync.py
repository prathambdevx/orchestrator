#!/usr/bin/env python3
"""Make a loop card say one thing: issue rows, the now line and the review chip follow the loop's state and round."""
import json, sys

LABEL = {"building": "building", "review": "review", "fixing": "fixing", "signoff": "signoff", "merged": "merged", "planning": "planning"}


def sync(data):
    for loop in data["loops"]:
        state = loop.get("state")
        if state not in LABEL:
            continue
        for issue in loop.get("issues", []):
            if issue.get("s") not in ("signed", "merged", "invalid"):
                issue["s"] = LABEL[state]
        if loop.get("note"):
            loop["stageNote"] = loop["note"]
        if loop.get("round"):
            loop["reviews"] = [loop["round"]]
    return data


if __name__ == "__main__":
    path = sys.argv[1]
    with open(path) as f:
        data = sync(json.load(f))
    with open(path, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
