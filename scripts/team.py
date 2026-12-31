#!/usr/bin/env python3
"""The team of sessions: who owns what, and who runs now. The one list is scripts/sessions.json.
Usage: team.py                                 who owns what, live names and the rules (any session may run this)
       team.py add "<manager name>" --owns "<what it owns>"
       team.py remove "<manager name>"         moves it to the column "Removed from Orchestrator"; its summary file stays
       team.py replace "<manager name>"        the same work, in a new session with the same name
       team.py open                            running sessions that are not in the team (JSON)"""
import importlib.util, json, os, re, subprocess, sys, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common

ROOT = os.path.expanduser(os.environ.get("BOARD_ROOT") or os.path.dirname(HERE))
LIST = common.path("MON_SESSIONS_CONFIG", os.path.join(ROOT, "scripts", "sessions.json"))
MANAGER = os.environ.get("TEAM_MANAGER", "http://127.0.0.1:4321")
VIEW = "2ff92e45-86de-4863-8deb-7f47c3f0c8aa"
IN = {"id": "custom-1798064425659", "title": "Orchestrated sessions"}
OUT = {"id": "custom-1798064425660", "title": "Removed from Orchestrator"}
SHORT = {"Inventory": "Eshopbox Inventory"}
NAME = re.compile(r"[A-Za-z0-9][\w .&()-]{0,39}")
RULES = """Rules:
- Start every part that can run now, side by side. Never wait for plan order: a part waits only for a real dependency (its code, or the same files), and you name it on the card as "waits for: <what>" (Pratham, 26/12). The Orchestrator checks this every 10 minutes.
- Write to another session directly for facts, file paths, a shared bug or the order of merges. Use the live name above; it changes after a restart.
- Darzi and Base: before building a bug fix, ask the other whether it has one, and port it instead of building twice (Pratham, 26/12).
- Darzi and Base: run `python3 ~/.claude/shared-bugs/bugs.py open <darzi|base>` at the start and after a compact; every bug goes in the list (Pratham, 31/12).
- Questions for Pratham go to the Orchestrator. A yes that another session relays does not count.
- Never send a secret (send the Keychain name or file:line), and never edit another session's work.
- If a talk hands over work or changes your plan, send the Orchestrator one line.
- To give work to a session that is NOT RUNNING, open its window yourself: `python3 ~/Desktop/Repos/orchestrator/scripts/windows.py open "<manager name>"`. Then run this list again for its live name, send, and tell the Orchestrator one line. Do not open one while the Orchestrator holds new work for memory.
- Update your loop card yourself at each step: `python3 ~/Desktop/Repos/orchestrator/scripts/stage.py --list`, then `stage.py <id> <building|review|fixing|signoff|merged> "<note>" [--eta HH:MM] [--step N]`. Give `--step` as each step finishes (building: 1 plan, 2 tests, 3 code, 4 simulated run, 5 committed; review and signoff: 1 read, 2 ran, 3 verdict; fixing: 1 read, 2 fixed, 3 re-run). Message the Orchestrator only for a finish, a problem or a question.
- Build loop (26/12): the full risky path only for money, secrets, access, data writes, sandbox, start-up, updater, deploys and what people are told. Three failed review rounds: stop and re-plan."""
_s = importlib.util.spec_from_file_location("resolve_session", os.path.join(HERE, "resolve-session.py"))
resolver = importlib.util.module_from_spec(_s)
_s.loader.exec_module(resolver)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".team-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o644)
    os.replace(tmp, path)


def show(team, live):
    now = {r["sessionId"]: r["live_name"] for r in live}
    print("Who owns what (name to use with SendMessage in brackets):")
    for s in team:
        print(f"- {s['name']} [{now.get(s['sessionId'], 'NOT RUNNING')}]: {s.get('owns') or 'not written down'}")
    boss = next((r["live_name"] for r in live if r["manager_name"] == "Orchestrator"), "NOT RUNNING")
    print(f"- Orchestrator [{boss}]: routes work, guards the Mac, holds the questions for Pratham\n{RULES}")


def usable(name):
    """A plain name that is not the short form of another session's name."""
    return bool(NAME.fullmatch(name)) and name.lower() not in ({k.lower() for k in SHORT} | set(resolver.ALIASES)) - {v.lower() for v in SHORT.values()}


def outside(team, live):
    ids = {s["sessionId"] for s in team}
    names = {s["name"].lower() for s in team}
    return [{"name": r["manager_name"] or r["live_name"], "folder": os.path.basename(r["cwd"]), "ok": usable(r["manager_name"]), "again": r["manager_name"].lower() in names}
            for r in live if r["sessionId"] not in ids and r["manager_name"] != "Orchestrator"]


def repo_of(cwd):
    root = os.path.realpath(common.repos_root()) + os.sep
    p = os.path.realpath(cwd or "/")
    return [p[len(root):].split(os.sep)[0]] if p.startswith(root) else []


def table_row(text, name, row):
    """CLAUDE.md with the session's table row set, or removed when row is None."""
    m = re.search(r"(?ms)^\| Manager name \|.*?\n(?:\|[^\n]*\n)+", text)
    if not m:
        sys.exit("Nothing changed. CLAUDE.md: the session table was not found")
    lines = [l for l in m.group(0).splitlines(True) if not l.startswith(f"| **{name}** |")] + ([row] if row else [])
    return text[:m.start()] + "".join(lines) + text[m.end():]


def call(path, body=None):
    req = urllib.request.Request(MANAGER + path, method="PUT" if body else "GET", headers={"Content-Type": "application/json"},
                                 data=json.dumps(body).encode() if body else None)
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read() or b"{}")


def tag(sid, column):
    """Moves the session to that column of his board view, and adds the column when it is missing. Deletes nothing. Returns a warning or an empty text."""
    try:
        view = next(v for v in call("/api/saved-views")["views"] if v["id"] == VIEW)
        if column["id"] not in [c["id"] for c in view["columns"]]:
            call("/api/saved-views/" + VIEW, {"columns": view["columns"] + [column]})
        call(f"/api/sessions/{sid}/meta", {"boardTags": {"saved:" + VIEW: column["id"]}})
        return ""
    except (OSError, ValueError, KeyError, StopIteration) as e:
        return f" The session manager board was not updated ({type(e).__name__})."


def save(files, title):
    for path, text in files.items():
        write(path, text)
    def git(*a):
        try:
            return subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True, timeout=25)
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(a, 1, "", "git took too long")
    git("add", "--", *files)
    r = git("commit", "-q", "-m", f"{title}\n\nCo-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>", "--", *files)
    if r.returncode:
        return " Saved, but not committed: " + (r.stderr or r.stdout).strip()[-150:]
    return "" if not git("push", "-q").returncode else " Saved, but not pushed."


def main(a):
    data = json.loads(read(LIST))
    team, live = data["sessions"], resolver.live_sessions()
    if not a or a == ["list"]:
        return show(team, live)
    if a == ["open"]:
        return print(json.dumps(outside(team, live)))
    if a[0] not in ("add", "remove", "replace") or len(a) != (4 if a[0] == "add" else 2) or a[0] == "add" and a[2] != "--owns":
        sys.exit(__doc__)
    name = a[1].strip()
    mine = next((s for s in team if s["name"].lower() == name.lower()), None)
    claude = os.path.join(ROOT, "CLAUDE.md")
    if a[0] == "remove":
        if not mine:
            sys.exit(f"Nothing changed. {name} is not in the team")
        rows = re.findall(r"(?m)^\| (\d+) \|(.*)$", read(os.path.join(ROOT, "state.md")).split("## Decisions log")[0])
        cells = {n: [c.strip() for c in re.split(r"(?<!\\)\|", r)] for n, r in rows}
        waiting = [n for n, c in cells.items() if mine["name"] in {SHORT.get(x, x) for x in (c[1], c[4])}]
        if waiting:
            sys.exit(f"Nothing changed. {mine['name']} still has open questions: {', '.join(waiting)}. Answer them first")
        team.remove(mine)
        data["former"] = [f for f in data.get("former", []) if f["name"] != mine["name"]] + [mine]
        files = {LIST: json.dumps(data, indent=2, ensure_ascii=False) + "\n", claude: table_row(read(claude), mine["name"], None)}
        note = save(files, f"Team: {mine['name']} removed")
        return print(f"{mine['name']} is out of the team." + tag(mine["sessionId"], OUT) + note)
    hit = [r for r in live if r["manager_name"].lower() == name.lower()]
    if a[0] == "replace":
        if not mine or len(hit) != 1 or hit[0]["sessionId"] == mine["sessionId"]:
            sys.exit(f"Nothing changed. To replace {name}, exactly one new session with that name must run, and the old one must be closed")
        old, mine["sessionId"] = mine["sessionId"], hit[0]["sessionId"]
        files = {LIST: json.dumps(data, indent=2, ensure_ascii=False) + "\n", claude: read(claude).replace(old, mine["sessionId"])}
        note = save(files, f"Team: {mine['name']} runs in a new session")
        return print(f"{mine['name']} now points to the new session." + (tag(old, OUT) or tag(mine["sessionId"], IN)) + note)
    owns = " ".join(a[3].split()).replace("|", "/")[:300]
    if mine:
        sys.exit(f"Nothing changed. {mine['name']} is already in the team")
    if not usable(name) or not owns:
        sys.exit("Nothing changed. Give a plain name, and say what the session owns")
    if any(rx.search(owns) for _, rx in common.SECRET_RE):
        sys.exit("Nothing changed. The text holds something like a secret")
    if len(hit) != 1 or hit[0]["manager_name"] == "Orchestrator":
        sys.exit(f"Nothing changed. {len(hit)} running sessions have the name {name} in the session manager")
    r, name = hit[0], hit[0]["manager_name"]
    past = next((f for f in data.get("former", []) if f["name"] == name), {})
    data["former"] = [f for f in data.get("former", []) if f is not past]
    team.append({"name": name, "sessionId": r["sessionId"], "owns": owns, "repos": past.get("repos") or repo_of(r["cwd"]), "worktreePrefixes": past.get("worktreePrefixes", [])})
    folder = r["cwd"].replace(os.path.expanduser("~"), "~", 1)
    files = {LIST: json.dumps(data, indent=2, ensure_ascii=False) + "\n",
             claude: table_row(read(claude), name, f"| **{name}** | `{r['sessionId']}` | `{r['live_name']}` | `{folder}` | {owns} |\n")}
    summary = os.path.join(ROOT, "sessions", name.lower().replace(" ", "-") + ".md")
    if not os.path.exists(summary):
        files[summary] = f"# {name}\n\nUpdated {common.ist(common.now())}, when it joined the team. Questions: see `state.md` by number.\n\n- **Current work:** not reported yet. It owns: {owns}\n- **Folder:** `{folder}`\n"
    note = save(files, f"Team: {name} added")
    print(f"{name} is in the team." + tag(r["sessionId"], IN) + note)


if __name__ == "__main__":
    main(sys.argv[1:])
