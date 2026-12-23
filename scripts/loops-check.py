#!/usr/bin/env python3
"""Loop docs changed in 24 h, stalls, and sessions at high context with no recent loop or handoff update."""
import glob, json, os
import common

DAY, STALL, AGENT_WINDOW = 86400, 7200, 3 * 3600


def context_tokens(session_id):
    """Tokens in the last main-thread request, or None when it cannot be read."""
    for t in common.transcripts(session_id):
        size = os.path.getsize(t)
        with open(t, "rb") as f:
            for back in (2_000_000, 8_000_000):
                f.seek(max(0, size - back))
                for line in reversed(f.read().split(b"\n")):
                    if b'"usage"' not in line or b'"assistant"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                        if d.get("type") != "assistant" or d.get("isSidechain"):
                            continue
                        u = d["message"]["usage"]
                        n = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                    except (ValueError, KeyError, TypeError, AttributeError):
                        continue
                    if n:
                        return n
    return None


def names_in_prompt(agent_file, names):
    with open(agent_file, "rb") as f:
        head = f.read(65536).decode(errors="replace")
    return {n for n in names if n in head}


def main():
    limit = int(os.environ.get("MON_CONTEXT_LIMIT") or 600000)
    cfg = common.config()["sessions"]
    procs = common.processes()
    live, _, notes = common.live_sessions(procs)
    now, bad, failed = common.now(), False, False
    print(common.ist(now))
    repo_docs = {}
    for repo in sorted({r for s in cfg for r in s["repos"]}):
        folder = os.path.join(common.repos_root(), repo, ".claude", "loops")
        if not os.path.isdir(folder):
            print(f"{repo}: loops folder is missing")
            repo_docs[repo] = []
            continue
        docs = []
        for f in glob.glob(os.path.join(glob.escape(folder), "**", "*.md"), recursive=True):
            try:
                docs.append((os.path.getmtime(f), f))
            except OSError:
                continue
        repo_docs[repo] = docs
        recent = sorted((d for d in docs if now - d[0] < DAY), reverse=True)
        if not docs:
            print(f"{repo}: loops folder is empty")
        else:
            print(f"{repo}: {len(recent)} loop docs changed in 24 h")
        for m, f in recent[:8]:
            print(f"  {os.path.relpath(f, folder)}, changed {common.ist(m)}")
        if len(recent) > 8:
            print(f"  and {len(recent) - 8} older")

        agents = [(s["name"], a) for s in cfg if repo in s["repos"] and s["sessionId"] in live
                  for a in common.running_agents(s["sessionId"], AGENT_WINDOW)]
        stale = [d for d in recent if now - d[0] >= STALL]
        unmatched = []
        stalled = {}
        for who, a in agents:
            try:
                found = names_in_prompt(a, [os.path.basename(f) for _, f in docs])
            except OSError:
                continue
            if not found:
                unmatched.append(who)
            for m, f in stale:
                # a doc is stalled only if no doc this agent names has moved
                if os.path.basename(f) in found and not any(os.path.basename(g) in found and now - n < STALL for n, g in recent):
                    stalled[f] = (m, who)
        for f, (m, who) in stalled.items():
            bad = True
            print(f"STALL {repo}/{os.path.basename(f)}: no change for {(now - m) / 3600:.1f} h, an agent of {who} that names it is running")
        if unmatched and recent and now - recent[0][0] >= STALL:
            bad = True
            print(f"STALL? {repo}: agents of {', '.join(sorted(set(unmatched)))} run and no loop doc changed for {(now - recent[0][0]) / 3600:.1f} h (check by hand)")

    for s in cfg:
        sid, name = s["sessionId"], s["name"]
        if sid not in live:
            print(f"{name} [{sid[:8]}]: not running, context not checked")
            continue
        try:
            n = context_tokens(sid)
        except OSError:
            n, failed = None, True
        if n is None:
            print(f"{name} [{sid[:8]}]: context unknown")
            continue
        fresh = any(now - m < STALL for r in s["repos"] for m, _ in repo_docs.get(r, []))
        flag = n >= limit and not fresh
        bad = bad or flag
        print(f"{name} [{sid[:8]}]: context {n // 1000}k tokens"
              + (f"  HIGH, and no loop or handoff file in {', '.join(s['repos'])} changed for 2 h" if flag else ""))
    for n in notes:
        print("note: " + n)
    return 2 if failed else 1 if bad else 0


if __name__ == "__main__":
    common.run(main)
