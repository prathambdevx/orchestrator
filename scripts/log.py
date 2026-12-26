#!/usr/bin/env python3
"""One status update for all files: state.md, sessions/<name>.md, progress/<name>.json and its page; then commit and push.
Usage: log.py <session> [--dry-run] [--no-push] < update.json      Keys and an example: scripts/README.md
Nothing is written when any part of the update is wrong."""
import json, os, re, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "board")]
import board, close_question, common

ROOT = board.ROOT
BUILD = os.path.expanduser("~/.claude/skills/loops-progress/scripts/build.py")
PROGRESS = {"Darzi": "data", "Base": "base", "Eshopbox Inventory": "inventory"}
SHORT = {"Eshopbox Inventory": "Inventory"}
KEYS = {"item", "status", "summary", "remove", "closed", "loops", "release", "ask", "edit", "answered", "withdraw", "decision", "message"}
ASK = {"name": "Short name", "question": "Question", "recommended": "Recommended", "blocks": "Blocks", "options": "Options", "yes_in": "Yes in"}
STAGES = {"Plan", "Build", "Review", "Sign-off", "Merged"}
STATES = {"planning", "building", "built", "review", "fixing", "signoff", "signed", "merged", "invalid"}
TYPES = {"summary": dict, "remove": list, "closed": dict, "loops": list, "ask": list, "edit": dict, "answered": list, "withdraw": list, "decision": list}
LOOP = {"id", "name", "stage", "note", "active", "state", "issues", "reviews", "branch", "level"}


class Bad(Exception):
    pass


def need(ok, text):
    if not ok:
        raise Bad(text)


def cell(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def only(d, allowed, where):
    need(isinstance(d, dict), f"{where}: must be an object")
    need(not set(d) - set(allowed), f"{where}: unknown key {sorted(set(d) - set(allowed))}")


def add_row(state, title, row):
    """Puts a row at the end of the table in a section."""
    m = re.search(rf"(?ms)^## {re.escape(title)}.*?\n(?:\|[^\n]*\n)+", state)
    need(m, f"state.md: no table under '{title}'")
    return state[:m.end()] + row + "\n" + state[m.end():]


def check_question(q):
    opts = [o for o in q["Options"].split(" // ") if o.strip()]
    need(not opts or (len(opts) > 1 and sum(o.strip().startswith("*") for o in opts) == 1), f"{q['Short name']}: give 2 or more options, one with *")
    need(q["Question"] and q["Recommended"], f"{q['Short name']}: question and recommended are needed")
    need(board.session_id(q["Yes in"]), f"{q['Short name']}: yes_in '{q['Yes in']}' is not a session")


def questions(state, u, session):
    title = "Questions held for Pratham"
    order = ["#", "Short name", "Session", "Question", "Recommended", "Yes in", "Blocks", "Options"]
    line = lambda q: "| " + " | ".join(cell(q[k]) for k in order) + " |"
    for n, fields in (u.get("edit") or {}).items():
        only(fields, ASK, f"edit {n}")
        q = next((r for r in board.table(board.section(state, title)) if r["#"] == str(n)), None)
        need(q, f"edit: question {n} is not open")
        need(not any(a["id"] == str(n) and a["question"] == q["Question"] for a in close_question.answers()), f"edit: question {n} already has an answer. Ask a new one")
        before = board.draft_of(q, {})[0]
        q.update({ASK[k]: v for k, v in fields.items()})
        need(board.draft_of(q, {})[0] == before, f"edit {n}: the first draft number in the question must stay the same")
        check_question(q)
        state = re.sub(rf"(?m)^\| {re.escape(str(n))} \| .*$", lambda m: line(q), state, count=1)
    old = board.read("history.md") if os.path.exists(os.path.join(board.ROOT, "history.md")) else ""  # numbers are never reused
    used = [int(x) for x in re.findall(r"(?m)^\| (\d+) \| ", board.section(state, title) + "\n" + old) + re.findall(r"(?i)\bquestion (\d+)\b", state + old) + (u.get("withdraw") or [])]
    added = []
    for a in u.get("ask") or []:
        a = dict(a)
        text = a.pop("draft", None)
        only(a, ASK, "ask")
        if text:
            need("{draft}" in a.get("question", ""), "ask: with a draft, the question must hold {draft}")
            d = max(map(int, [*board.drafts(state), *board.drafts(old)]), default=0) + 1
            a["question"] = a["question"].replace("{draft}", f"draft {d}")
            body = "\n".join(("> " + l).rstrip() for l in text.strip().split("\n"))
            need(state.count("\n## Decisions log") == 1, "state.md: no decisions log")
            state = state.replace("\n## Decisions log", f"\n### Draft {d}, {cell(a.get('name', ''))} (NOT sent)\n\n{body}\n\n## Decisions log")
        n = max(used + added, default=0) + 1
        q = {"#": n, "Session": session, "Yes in": session, "Blocks": "nothing", "Options": "", "Short name": "", "Question": "", "Recommended": ""}
        q.update({ASK[k]: v for k, v in a.items()})
        need(q["Short name"], "ask: name is needed")
        need(not text or board.draft_of(q, {})[0] == str(d), "ask: name {draft} before any other draft number, because a yes sends the first one")
        check_question(q)
        state = add_row(state, title, line(q))
        added.append(n)
    errors = []
    board.questions(state, errors)
    need(not errors, "; ".join(errors))
    return state, added


def summary(text, u, stamp):
    new_bullets = []
    for key in u.get("remove") or []:
        text, c = re.subn(rf"(?m)^- \*\*{re.escape(key)}[^*\n]*:?\*\*:?.*\n(?:  .*\n)*", "", text)
        need(c == 1, f"remove: '{key}' found {c} times")
    for key, value in (u.get("summary") or {}).items():
        lines = [" ".join(str(x).split()) for x in (value if isinstance(value, list) else [value])]
        need(lines and all(lines), f"summary: '{key}' has an empty line")
        key = key.strip().rstrip(":")
        old = re.compile(rf"(?mi)^- \*\*({re.escape(re.sub(r' \(.*', '', key))}(?: \([^)]*\))?):\*\*.*(?:\n|\Z)(?:  .*(?:\n|\Z))*")
        found = old.findall(text)
        need(len(found) < 2, f"summary: '{key}' is there twice")
        title = found[0] if found and found[0].lower() == key.lower() else key
        new = f"- **{title}:** {lines[0]}\n" + "".join(f"  {i}. {x}\n" for i, x in enumerate(lines[1:], 1))
        if not found:
            new_bullets.append(f"new bullet '{key}'")
        text = old.sub(lambda m: new, text) if found else text.rstrip("\n") + "\n" + new
    text, c = re.subn(r"(?m)^Updated .*$", f"Updated {stamp}, from the session's report. Questions: see `state.md` by number.", text, count=1)
    need(c == 1, "summary: no 'Updated' line")
    return text, new_bullets


def add_closed(text, numbers):
    """Adds issues to the 'N closed: #1, #2.' list of a summary."""
    m = re.search(r"(\d+) closed: (#\d+(?:, #\d+)*)", text)
    need(m, "closed: the summary has no 'N closed: #...' list")
    have = re.findall(r"\d+", m.group(2))
    have += [n for n in numbers if n not in have]
    return text[:m.start()] + f"{len(have)} closed: " + ", ".join("#" + n for n in have) + text[m.end():]


def progress(d, u, stamp, dropped):
    warn, noted = [], {str(x.get("id")) for x in u.get("loops") or [] if x.get("note")}
    loops = {l["id"]: l for l in d["loops"]}
    for x in u.get("loops") or []:
        only(x, LOOP, "loops")
        need(x.get("id"), "loops: id is needed")
        need(x.get("stage", "Build") in STAGES, f"loop {x['id']}: stage must be one of {sorted(STAGES)}")
        l = loops.get(str(x["id"]))
        if not l:
            need(x.get("name") and x.get("issues"), f"loop {x['id']} is new: name and issues are needed")
            l = loops[str(x["id"])] = {"id": str(x["id"]), "name": "", "branch": "", "level": "", "active": True, "stage": "Build", "stageNote": "", "issues": [], "confidence": [], "reviews": []}
        for k, v in x.items():
            if k in ("name", "stage", "active", "reviews", "branch", "level"):
                l[k] = v
        l["stageNote"] = x.get("note", l["stageNote"])
        for n, title in (x.get("issues") or {}).items():
            i = next((i for i in l["issues"] if str(i["n"]) == str(n)), None)
            if i:
                i["t"] = title
            else:
                l["issues"].append({"n": int(n), "t": title, "s": "building", **({} if d.get("issueUrl") else {"url": "#"})})
        if x.get("state"):
            need(x["state"] in STATES, f"loop {x['id']}: state must be one of {sorted(STATES)}")
            need(x["state"] != "merged" or not d.get("issueUrl"), f"loop {x['id']}: use closed for merged issues")
            for i in l["issues"]:
                if i["s"] not in ("merged", "invalid"):
                    i["s"] = x["state"]
    for n, sha in (u.get("closed") or {}).items():
        hits = [(l, i) for l in loops.values() for i in l["issues"] if str(i["n"]) == n]
        if not hits:
            warn.append(f"#{n} is in no loop of the progress page")
        for l, i in hits:
            i["s"] = "invalid" if n in dropped else "merged"
            if all(j["s"] in ("merged", "invalid") for j in l["issues"]):
                l.update(active=False, stage="Merged")
                if l["id"] not in noted:
                    l["stageNote"] = f"On main ({sha})" if sha else "Closed"
    d["loops"], d["updated"] = list(loops.values()), stamp
    if u.get("release"):
        d["release"] = u["release"]
    return d, warn


def on_github(url, closed):
    """Refuses unless the issues are closed and the commits are on main. Returns the issues closed as not planned."""
    repo = re.search(r"github\.com/([^/]+/[^/]+)/issues", url or "")
    need(repo, "closed: this session has no GitHub issue list")
    jobs = {f"#{n} is not closed": (["gh", "issue", "view", n, "-R", repo[1], "--json", "state,stateReason", "--jq", ".state + \" \" + .stateReason"], ("CLOSED",)) for n in closed}
    for sha in {s for s in closed.values() if s}:
        need(re.fullmatch(r"[0-9a-f]{7,40}", sha), f"closed: '{sha}' is not a commit")
        jobs[f"{sha} is not on main"] = (["gh", "api", f"repos/{repo[1]}/compare/{sha}...main", "--jq", ".status"], ("ahead", "identical"))
    running = {k: (subprocess.Popen(c, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True), ok) for k, (c, ok) in jobs.items()}
    wrong, dropped = [], set()
    for k, (p, ok) in running.items():
        try:
            out, err = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            out, err = "", "timeout"
        word = (out.split() or [""])
        if word[-1] in ("NOT_PLANNED", "DUPLICATE"):
            dropped.add(k.split()[0].lstrip("#"))
        if p.returncode or word[0] not in ok:
            wrong.append(f"{k} ({(out or err).strip()[:80]})")
    need(not wrong, "GitHub: " + "; ".join(wrong))
    return dropped


def write(path, text):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".log-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, os.stat(path).st_mode & 0o777)
    os.replace(tmp, path)


def plan(session, u):
    """{file: (old text, new text)} and the notes to print. Reads only."""
    only(u, KEYS, "update")
    for k, t in TYPES.items():
        need(isinstance(u.get(k, t()), t), f"{k}: must be {'a list' if t is list else 'an object'}")
    need(bool(u.get("item")) == bool(u.get("status")), "item and status go together")
    need(u, "the update is empty")
    raw = json.dumps(u, ensure_ascii=False)
    need(not any(rx.search(raw) for _, rx in common.SECRET_RE), "the update holds something like a secret")
    stamp_time = common.ist(common.now()).split(" ", 1)[1].replace(" IST", "")
    day = common.ist(common.now()).split(" ")[0]
    stamp = f"{day}/{time.strftime('%Y', time.gmtime(common.now() + 19800))}, {stamp_time} IST"
    short = SHORT.get(session, session)
    closed = u["closed"] = {str(k).lstrip("#"): v or "" for k, v in (u.get("closed") or {}).items()}
    need(not (closed or u.get("loops") or u.get("release")) or session in PROGRESS, f"{session} has no progress file")
    page = f"progress/{PROGRESS.get(session)}.json"
    dropped = on_github(json.loads(board.read(page)).get("issueUrl"), closed) if closed else set()
    files, notes = {}, []

    old = state = board.read("state.md")
    for n in u.get("answered") or []:
        try:
            state = close_question.close(state, n, close_question.answers())
        except ValueError as e:
            raise Bad(str(e))
    for n in u.get("withdraw") or []:
        need(u.get("item"), "withdraw: say why in item and status")
        q = next((r for r in board.table(board.section(state, "Questions held for Pratham")) if r["#"] == str(n)), None)
        need(not q or not any(a["id"] == str(n) and a["question"] == q["Question"] for a in close_question.answers()), f"withdraw: question {n} has an answer. Use answered")
        state, c = re.subn(rf"(?m)^\| {int(n)} \| .*\n", "", state, count=1)
        need(c == 1, f"withdraw: question {n} is not open")
        u["status"] += f" (Withdrawn: question {int(n)}.)"  # keeps the number from being used again
    state, added = questions(state, u, short)
    if u.get("decision"):
        need(len(u["decision"]) == 3, "decision: give [topic, his exact words, how it is used]")
        need(state.count(close_question.MARK) == 1, "state.md: the decisions log end was not found")
        topic, words, use = map(cell, u["decision"])
        state = state.replace(close_question.MARK, f"| {day}, {stamp_time} | {topic} | \"{words}\" | {use} |\n" + close_question.MARK)
    if u.get("item"):
        state = add_row(state, "Routing log", f"| {day}, {stamp_time} | {short} | {cell(u['item'])} | {cell(u['status'])} |")
    files["state.md"] = (old, re.sub(r"(?m)^Last update: .*$", f"Last update: {stamp}.", state, count=1))
    notes += [f"new question {n}" for n in added]

    if u.get("summary") or u.get("remove") or closed:
        name = "sessions/" + session.lower().replace(" ", "-") + ".md"
        old = board.read(name)
        text, new = summary(old, u, stamp)
        files[name] = (old, add_closed(text, list(closed)) if closed else text)
        notes += new
    if u.get("loops") or u.get("release") or closed:
        old = board.read(page)
        d, warn = progress(json.loads(old), u, stamp, dropped)
        files[page] = (old, json.dumps(d, indent=2, ensure_ascii=False))
        notes += warn
    return files, notes


def git(*a):
    return subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True, timeout=60)


def main(argv):
    flags = {a for a in argv if a.startswith("--")}
    names = [a for a in argv if not a.startswith("--")]
    need(len(names) == 1 and flags <= {"--dry-run", "--no-push"}, "Usage: log.py <session> [--dry-run] [--no-push] < update.json")
    known = {s["name"].lower(): s["name"] for s in common.config()["sessions"]}
    known["inventory"] = "Eshopbox Inventory"
    session = known.get(names[0].lower())
    need(session, f"Unknown session '{names[0]}'")
    try:
        u = json.load(sys.stdin)
    except ValueError as e:
        raise Bad(f"The update is not valid JSON: {e}")
    files, notes = plan(session, u)
    print("files:", ", ".join(files), *(f"| {n}" for n in notes))
    if "--dry-run" in flags:
        return 0
    changed = [n for n, (old, _) in files.items() if board.read(n) != old]
    need(not changed, f"Changed by someone else just now: {', '.join(changed)}. Run it again")
    for name, (_, text) in files.items():
        write(os.path.join(ROOT, name), text)
    bad = 0
    for name in files:
        if name.startswith("progress/"):
            r = subprocess.run([sys.executable, BUILD, os.path.join(ROOT, name), os.path.join(board.PAGES_DIR, board.PAGES[session])], capture_output=True, text=True, timeout=60)
            print((r.stdout.strip().splitlines() or ["no output"])[-1] if not r.returncode else "PAGE NOT BUILT: " + r.stderr.strip()[-300:])
            bad |= bool(r.returncode)
    title = u.get("message") or f"{session}: {u.get('item') or 'update'}"
    r = git("commit", "-q", "-m", f"{title}\n\nCo-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>", "--", *files)
    if r.returncode:
        print("NOT COMMITTED:", (r.stderr or r.stdout).strip()[-300:])
        return 1
    if "--no-push" not in flags:
        r = git("push", "-q")
        if r.returncode:
            print("NOT PUSHED:", r.stderr.strip()[-300:])
            return 1
    print("committed" + ("" if "--no-push" in flags else " and pushed"), git("rev-parse", "--short", "HEAD").stdout.strip())
    return int(bad)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Bad as e:
        print("Nothing written.", e)
        sys.exit(2)
