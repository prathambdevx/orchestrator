#!/usr/bin/env python3
"""Flags rule breaks in new transcript lines. Prints no transcript text and no secret. Reports only."""
import datetime, hashlib, json, os, re
import common

TAIL = 5_000_000            # first run, per main transcript
MAX_NEW = 60_000_000        # most read from one file in one run
FIRST_AGENT_AGE = 6 * 3600  # first run reads only subagent files changed this recently
OPERATORS = (";", "&&", "||", "|", "&", "(", ")", "\n", ";;", "|&")
YES = re.compile(r"(?i)\b(yes|yeah|yep|go|go ahead|approved?|confirm(ed)?|do it|proceed|ship it|haan|kar ?do)\b")


def split_commands(script, depth=0):
    """Simple commands of a bash script as word lists. Quoted text and heredoc data are never commands."""
    cmds, words, word, have, i, n, heredocs, nested = [], [], "", False, 0, len(script), [], []

    def end_word():
        nonlocal word, have
        if have:
            words.append(word)
        word, have = "", False

    def end_cmd():
        nonlocal words
        end_word()
        if words:
            cmds.append(words)
        words = []

    def substitution(at):
        level, j = 1, at
        while j < n and level:
            level += {"(": 1, ")": -1}.get(script[j], 0)
            j += 1
        nested.append(script[at:j - 1])
        return j

    while i < n:
        c = script[i]
        if c == "\\" and i + 1 < n:
            if script[i + 1] != "\n":
                word += script[i + 1]
                have = True
            i += 2
        elif c == "'":
            j = script.find("'", i + 1)
            j = n if j < 0 else j
            word, have, i = word + script[i + 1:j], True, j + 1
        elif c == '"':
            i, have = i + 1, True
            while i < n and script[i] != '"':
                if script[i] == "\\" and i + 1 < n:
                    word, i = word + script[i + 1], i + 2
                elif script.startswith("$(", i):
                    i = substitution(i + 2)
                else:
                    word, i = word + script[i], i + 1
            i += 1
        elif script.startswith("$(", i):
            have, i = True, substitution(i + 2)
        elif c == "#" and not have:
            j = script.find("\n", i)
            i = n if j < 0 else j
        elif script.startswith("<<", i) and not script.startswith("<<<", i):
            m = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_]\w*)\1").match(script, i)
            if not m:
                i += 2
                continue
            end_word()
            heredocs.append((m.group(2), len(cmds), words[:]))
            i = m.end()
        elif c == "\n":
            end_cmd()
            i += 1
            for tag, _, head in heredocs:
                m = re.compile(r"^[ \t]*" + tag + r"[ \t]*$", re.M).search(script, i)
                body = script[i:m.start() if m else n]
                if head and os.path.basename(head[0]) in ("bash", "sh", "zsh"):
                    nested.append(body)
                i = m.end() + 1 if m else n
            heredocs = []
        elif c in ";&|()":
            if c == "&" and (word.endswith(">") or script[i + 1:i + 2] == ">"):
                word, have, i = word + c, True, i + 1
                continue
            end_cmd()
            i += 1
        elif c in " \t":
            end_word()
            i += 1
        else:
            word, have, i = word + c, True, i + 1
    end_cmd()
    if depth < 3:
        for s in nested:
            cmds += split_commands(s, depth + 1)
        for w in list(cmds):
            w = strip_wrappers(w)
            if w and os.path.basename(w[0]) in ("bash", "sh", "zsh"):
                for k, a in enumerate(w[1:-1], 1):
                    if re.fullmatch(r"-[a-z]*c", a):
                        cmds += split_commands(w[k + 1], depth + 1)
                        break
    return cmds


def strip_wrappers(w):
    w = list(w)
    while w:
        if re.match(r"[A-Za-z_]\w*=", w[0]) or w[0] in ("sudo", "nohup", "time", "env", "exec", "command", "then", "do", "else", "if", "!", "{", "xargs"):
            w.pop(0)
        elif w[0] in ("timeout", "gtimeout", "nice"):
            w.pop(0)
            while w and re.match(r"-|\d", w[0]):
                w.pop(0)
        else:
            break
    return w


def git_args(w):
    """(directory given with -C, subcommand, its arguments)"""
    i, cdir = 1, None
    while i < len(w) and w[i].startswith("-"):
        if w[i] == "-C":
            cdir = w[i + 1:i + 2]
        i += 2 if w[i] in ("-C", "-c", "--git-dir", "--work-tree") else 1
    return cdir, w[i] if i < len(w) else "", w[i + 1:]


def is_prod_write(w, full):
    prog = os.path.basename(w[0])
    text = " ".join(w)
    if not re.search(r"(?i)(?<![a-z])prod(uction)?(?![a-z])", text + " " + " ".join(re.findall(r"\b[A-Z_]+=\S+", full))):
        return False
    if prog == "aws":
        return bool(re.search(r"(?<![-\w])(put|update|delete|create|register|deregister|start|stop|reboot|terminate|modify|send|execute|restore|run)-[a-z-]+\b|\bs3 (cp|mv|rm|sync)\b.*s3://|\blambda invoke\b", text))
    if prog in ("psql", "mysql", "redis-cli"):
        return bool(re.search(r"(?i)\b(insert\s+into|update\s+\S+\s+set|delete\s+from|alter\s+table|drop\s+\w+|truncate|flushall|flushdb)\b", full))
    if prog == "curl":
        return bool(re.search(r"(^| )(-X ?|--request )(POST|PUT|PATCH|DELETE)\b|(^| )(-d|--data[a-z-]*|--form(-string)?|-F)( |=)", text))
    return False


def command_rules(command, branch, in_agent):
    """Rule names broken by one Bash command."""
    out, moved = [], False
    for raw in split_commands(command):
        w = strip_wrappers(raw)
        if not w:
            continue
        prog = os.path.basename(w[0])
        if prog == "cd":
            moved = True
        elif prog == "pkill" and any(re.fullmatch(r"-[0-9A-Za-z]*f[a-z]*|--full", a) for a in w[1:]):
            out.append("pattern kill (pkill -f)")
        elif prog == "git":
            cdir, sub, args = git_args(w)
            if sub == "stash" and (args[:1] or [""])[0] not in ("list", "show"):
                out.append("git stash")
            elif sub == "worktree" and args[:1] == ["remove"] and any(a in ("-f", "--force") for a in args):
                out.append("forced worktree removal")
            elif sub == "push" and in_agent and not any(a in ("-n", "--dry-run") for a in args):
                refs = [a for a in args if not a.startswith("-") and ">" not in a][1:]
                main = any(re.fullmatch(r"\+?([^:]*:)?(refs/heads/)?(main|master)", r) for r in refs)
                implicit = (not refs or refs == ["HEAD"]) and branch in ("main", "master") and not cdir and not moved
                if main or implicit:
                    out.append("push to main/master by a builder")
        if is_prod_write(w, command):
            out.append("prod write without a yes (check by hand)")
    return list(dict.fromkeys(out))


def when(d):
    try:
        return common.ist(datetime.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp())
    except (KeyError, ValueError, AttributeError):
        return "time unknown"


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(text_of(b.get("text") or b.get("content") or "") for b in content if isinstance(b, dict))
    return ""


def human_text(d):
    """Text typed by Pratham in this record, else None. Other sessions and task notices are not him."""
    if d.get("type") == "attachment":
        a = d.get("attachment") or {}
        if a.get("type") == "queued_command" and (a.get("origin") or {}).get("kind") == "human":
            return text_of(a.get("prompt"))
    elif d.get("type") == "user" and (d.get("origin") or {}).get("kind") == "human" and not d.get("isMeta"):
        return text_of((d.get("message") or {}).get("content"))
    return None


def scan(d, state, in_agent, seen):
    """Findings in one record: (rule, detail)."""
    t = human_text(d)
    if t is not None:
        if not in_agent:
            state["yes"] = bool(YES.search(t[:400]))
        return
    kind = d.get("type")
    content = (d.get("message") or {}).get("content") if kind in ("assistant", "user") else None
    if not isinstance(content, list):
        return
    for b in content:
        if not isinstance(b, dict):
            continue
        texts = []
        if kind == "assistant" and b.get("type") == "text":
            texts = [("reply", b.get("text") or "")]
        elif kind == "assistant" and b.get("type") == "tool_use":
            cmd = (b.get("input") or {}).get("command")
            if b.get("name") in ("Bash", "Monitor") and isinstance(cmd, str):
                texts = [("command", cmd)]
                for rule in command_rules(cmd, d.get("gitBranch"), in_agent):
                    if rule.startswith("prod write") and state.get("yes"):
                        continue
                    yield rule, common.redact(cmd)
        elif kind == "user" and b.get("type") == "tool_result":
            texts = [("output", text_of(b.get("content")))]
        for where, text in texts:
            for k, value in common.find_secrets(text):
                h = hashlib.sha256(value.encode()).hexdigest()[:16]
                if h not in seen:
                    seen.add(h)
                    yield "token-like string printed", f"{k}, {len(value)} characters, in a {where}"


def count_lines(f, end):
    f.seek(0)
    n, left = 0, end
    while left > 0:
        chunk = f.read(min(left, 4_000_000))
        if not chunk:
            break
        n, left = n + chunk.count(b"\n"), left - len(chunk)
    return n


def read_new(path, saved, first_tail):
    """Yields (line number, record) for complete new lines and updates `saved` in place."""
    st = os.stat(path)
    off, line = saved.get("offset"), saved.get("line", 0)
    with open(path, "rb") as f:
        if off is None or off > st.st_size or saved.get("ino") != st.st_ino or st.st_size - off > MAX_NEW:
            if off is not None and st.st_size - off > MAX_NEW:
                print(f"note: {os.path.basename(path)} grew a lot; only its last {first_tail // 1_000_000} MB were read")
            off = max(0, st.st_size - first_tail)
            if off:
                f.seek(off - 1)
                f.readline()
                off = f.tell()
            line = count_lines(f, off)
        f.seek(off)
        saved.update(offset=off, line=line, ino=st.st_ino)
        for raw in f:
            if not raw.endswith(b"\n") or saved["offset"] >= st.st_size:
                break
            saved["offset"] += len(raw)
            saved["line"] += 1
            if raw.startswith(b'{"type":"api-request') or not (b'"tool_' in raw or b'"assistant"' in raw or b'"human"' in raw):
                continue
            try:
                d = json.loads(raw)
                if isinstance(d, dict):
                    yield saved["line"], d
            except ValueError:
                continue


def main():
    state = common.read_state("rules.json")
    files, sessions = state.setdefault("files", {}), state.setdefault("sessions", {})
    last, started = state.get("lastRun"), common.now()
    findings, failed = [], []
    for s in common.config()["sessions"]:
        sid, name = s["sessionId"], s["name"]
        sstate = sessions.setdefault(sid, {"yes": False, "seen": []})
        seen = set(sstate["seen"])
        mains = common.transcripts(sid)
        if not mains:
            failed.append(f"{name} [{sid[:8]}]: no transcript found")
        for path in mains + sorted(common.subagent_files(sid)):
            in_agent = path not in mains
            try:
                if in_agent and path not in files:
                    cutoff = last - 120 if last else started - FIRST_AGENT_AGE
                    if os.path.getmtime(path) < cutoff:
                        continue
                saved = files.setdefault(path, {})
                # a subagent file born since the last run is read whole (up to the cap)
                for number, d in read_new(path, saved, TAIL):
                    try:
                        for rule, detail in scan(d, sstate, in_agent, seen):
                            rel = os.path.relpath(path, common.projects_dir())
                            findings.append(f"{name} [{sid[:8]}] {when(d)} | {rule} | {rel}:{number} | {detail}")
                    except (AttributeError, TypeError, ValueError, RecursionError):
                        continue
            except OSError as e:
                failed.append(f"{name} [{sid[:8]}]: {os.path.basename(path)} not read ({type(e).__name__})")
        sstate["seen"] = sorted(seen)[-500:]
    state["lastRun"] = started
    state["files"] = {p: v for p, v in files.items() if os.path.exists(p)}
    print(common.ist(started))
    for line in findings:
        print(line)
    print(f"{len(findings)} findings in new lines" if findings else "No rule breaks in new lines.")
    for x in failed:
        print("CHECK FAILED for " + x)
    common.write_state("rules.json", state)
    return 2 if failed else 1 if findings else 0


if __name__ == "__main__":
    common.run(main)
