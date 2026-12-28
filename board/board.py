#!/usr/bin/env python3
"""The Orchestrator page at http://127.0.0.1:4340/. It reads every session, and types into one only when Pratham answers a question or writes a message there.
Its Clean up button runs his own mac-cleanup script."""
import base64, hmac, http.server, importlib.util, json, os, re, secrets, shutil, subprocess, sys, threading, time, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "scripts"))
import cleanup
import common
import windows  # noqa: E402
import landing
import pages
import send
from send import deliver

ROOT = os.path.expanduser(os.environ.get("BOARD_ROOT") or REPO)
PORT = int(os.environ.get("BOARD_PORT") or 4340)
HOST = f"127.0.0.1:{PORT}"
KEY_FILE = os.environ.get("BOARD_KEY") or os.path.join(HERE, ".key")
LOG = os.path.expanduser(os.environ.get("BOARD_LOG") or os.path.join(HERE, "answers.jsonl"))
LOCK = threading.Lock()
TICK = threading.Lock()
MESSAGES = os.path.expanduser(os.environ.get("BOARD_MESSAGES") or os.path.join(HERE, "messages.jsonl"))
IMAGES = os.environ.get("BOARD_IMAGES") or os.path.join(HERE, "images")


def load_key():
    """One key across restarts, so an open page keeps working."""
    if not os.path.exists(KEY_FILE):
        with open(os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(secrets.token_urlsafe(24))
    with open(KEY_FILE) as f:
        return f.read().strip()


KEY = load_key()
CACHE = {"json": "{}"}
NAMES = {"Inventory": "Eshopbox Inventory"}
ETHER = os.path.expanduser("~/.claude/skills/ether-design")
EVERY = 10
AGENT_WINDOW = 600
TALK_WINDOW = 86400
_spec = importlib.util.spec_from_file_location("session_usage", os.path.join(REPO, "scripts", "session-usage.py"))
usage = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(usage)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def section(text, title):
    m = re.search(rf"(?ms)^##+ {re.escape(title)}.*?\n(.*?)(?=^##+ |\Z)", text)
    return m.group(1) if m else ""


def table(text):
    """Rows of the first markdown table as dicts keyed by header."""
    rows = []
    for line in text.splitlines():
        if line.startswith("|"):
            rows.append([c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip()[1:-1])])
        elif rows:
            break
    return [dict(zip(rows[0], r)) for r in rows[2:] if len(r) == len(rows[0])] if len(rows) > 2 else []


def questions(state, errors):
    text = section(state, "Questions held for Pratham")
    rows, lines = table(text), len(re.findall(r"(?m)^\| *\d+ *\|", text))
    if len(rows) != lines:
        errors.append(f"{lines - len(rows)} question(s) cannot be read in state.md")
    return rows


TIMES = {}


def row_times(log):
    """{question number: (first asked, last changed)} from `git log --reverse -p --format=@%ct -- state.md`."""
    out, last, at = {}, {}, 0
    for line in log.splitlines():
        if line.startswith("@") and line[1:].isdigit():
            at = int(line[1:])
            continue
        m = re.match(r"\+\| (\d+) \| (.*)", line)
        if m:
            n, text = m.group(1), m.group(2)
            if n not in out:
                out[n] = (at, at)
            elif last[n] != text:
                out[n] = (out[n][0], at)
            last[n] = text
    return out


def with_times(rows):
    path = os.path.join(ROOT, "state.md")
    stamp = os.path.getmtime(path)
    if TIMES.get("stamp") != stamp:
        log = subprocess.run(["git", "-C", ROOT, "log", "--reverse", "-p", "-U0", "--format=@%ct", "--", "state.md"], capture_output=True, text=True, errors="replace", timeout=30).stdout
        TIMES.update(stamp=stamp, rows=row_times(log))
    for q in rows:
        first, changed = TIMES["rows"].get(q["#"], (None, None))
        if first:
            q["Asked"] = common.ist(first)
            if changed != first:
                q["Updated"] = common.ist(changed)
    return rows


def drafts(state):
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"(?ms)^### Draft (\d+)\b[^\n]*\n(.*?)(?=^##+ |\Z)", state)}


def draft_of(q, all_drafts):
    """(number, text) of the draft a question names; the text is empty when it is missing."""
    m = re.search(r"\bdraft (\d+)\b", q["Question"], re.I)
    return (m.group(1), all_drafts.get(m.group(1), "")) if m else (None, "")


def agents(sid):
    out = []
    for f in common.running_agents(sid, AGENT_WINDOW):
        try:
            with open(f[:-6] + ".meta.json") as fh:
                d = json.load(fh)
            out.append({"name": common.redact(d.get("description") or "Agent"), "type": d.get("agentType") or ""})
        except (OSError, ValueError, AttributeError):
            out.append({"name": "Agent", "type": ""})
    return out


def summary(name):
    try:
        text = read("sessions", name.lower().replace(" ", "-") + ".md")
    except OSError:
        return []
    return [{"k": m.group(1), "v": m.group(2)} for m in re.finditer(r"(?m)^- \*\*(.+?):?\*\*:? *(.+)$", text)]


def sessions():
    procs = common.processes()
    kids = common.children(procs)
    live, dead, _ = common.live_sessions(procs)
    me = next((d for d in live.values() if os.path.realpath(d.get("cwd") or "/") == os.path.realpath(REPO)), None)
    out = []
    for s in common.config()["sessions"] + ([{"name": "Orchestrator", "sessionId": me["sessionId"]}] if me else []):
        d = live.get(s["sessionId"])
        row = {"name": s["name"], "owns": s.get("owns", ""), "live": bool(d), "why": dead.get(s["sessionId"], ""), "summary": summary(s["name"]),
               "progress": "/loop/" + urllib.parse.quote(s["name"]) if progress(s["name"]) else "",
               "html": pages.latest(s["sessionId"], {os.path.realpath(p) for p in map(progress, PAGES) if p})}
        if d:
            ids = common.tree(d["pid"], procs, kids)
            jobs = {}
            for i in ids:
                j = usage.heavy_job(procs[i].cmd)
                if j:
                    jobs[j] = jobs.get(j, 0) + 1
            row.update(address=d.get("name") or "", status=d.get("status") or "", since=(d.get("statusUpdatedAt") or 0) / 1000,
                       cwd=os.path.basename(d.get("cwd") or ""), cpu=round(sum(procs[i].cpu for i in ids)),
                       gb=round(sum(procs[i].rss for i in ids) / 1048576, 1), agents=agents(s["sessionId"]),
                       jobs=[f"{k} × {n}" for k, n in jobs.items()])
        row["heard"] = pages.heard(s["sessionId"])
        row["said"] = pages.said(s["sessionId"])
        out.append(row)
    who = {r["address"]: r["name"] for r in out if r.get("address")}
    for r in out:
        r["heard"] = {who[k]: at for k, at in r["heard"].items() if k in who and time.time() - at < TALK_WINDOW}
    return out


def others():
    """Sessions outside the team, for the window panel."""
    running = common.live_sessions(common.processes())[0]
    return [{"name": s["name"], "live": s["sessionId"] in running, "status": (running.get(s["sessionId"]) or {}).get("status") or "", "agents": []} for s in windows.outside(running)]


def mac():
    load, mem, swap, level = common.read_machine()
    disk = shutil.disk_usage("/System/Volumes/Data")
    total = int(common.sh("sysctl", "-n", "hw.memsize")) / 2**30
    return {"load": round(load, 1), "cores": os.cpu_count(), "mem": round(mem, 1), "memTotal": round(total), "swap": round(swap, 1),
            "level": level, "disk": round(disk.free / 1e9, 1), "diskTotal": round(disk.total / 1e9)}


def usage_limits(path="~/.claude/statusline-last.json"):
    """Plan usage as the status line last saw it: percent used and reset time for the 5-hour and weekly limits."""
    path = os.path.expanduser(path)
    with open(path) as f:
        limits = json.load(f)["rate_limits"]
    out = {"at": os.path.getmtime(path)}
    for key in ("five_hour", "seven_day"):
        out[key] = {"used": round(limits[key]["used_percentage"]), "resets": limits[key]["resets_at"]}
    return out


def collect():
    data, errors = {"at": time.time(), "v": os.path.getmtime(os.path.join(HERE, "template.html"))}, []

    def part(key, fn, empty):
        try:
            data[key] = fn()
        except Exception as e:
            data[key] = empty
            errors.append(f"{key}: {type(e).__name__}")

    part("sessions", sessions, [])
    part("mac", mac, None)
    part("outside", outside, [])
    part("others", others, [])
    part("usage", usage_limits, None)
    try:
        state = read("state.md")
    except OSError:
        state = ""
        errors.append("state.md: not readable")
    part("questions", lambda: questions(state, errors), [])
    if data["questions"]:
        try:
            with_times(data["questions"])
        except Exception as e:
            errors.append(f"question times: {type(e).__name__}")
    part("drafts", lambda: drafts(state), {})
    part("decisions", lambda: table(section(state, "Decisions log")), [])
    part("activity", lambda: table(section(state, "Routing log"))[::-1], [])
    part("builds", lambda: json.loads(read("progress", "data.json"))["loops"], [])
    if state and not data["questions"]:
        errors.append("questions: table not found in state.md")
    part("lost", lost, [])  # before the answers: it can settle one
    part("answers", answers, {})
    data["errors"] = errors
    return data


def build_page():
    def asset(*p, mode="r"):
        with open(os.path.join(ETHER, *p), mode) as f:
            return f.read()
    sound = "data:audio/mpeg;base64," + base64.b64encode(asset("assets", "theme-toggle.mp3", mode="rb")).decode()
    with open(os.path.join(HERE, "template.html"), encoding="utf-8") as f:
        page = f.read()
    page = page.replace("/*ETHER_CSS*/", asset("reference", "ether.css")).replace("__KEY__", KEY)
    return page.replace("/*THEME_SOUND*/", asset("reference", "theme-sound.js").replace("assets/theme-toggle.mp3", sound))


def entries(path):
    """Log entries, oldest first. A later line with the same ref replaces the earlier one."""
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f):
                try:
                    e = json.loads(line)
                    out[e.get("ref") or i] = e
                except (ValueError, AttributeError):
                    continue
    except OSError:
        pass
    return list(out.values())


def reached(e):
    """False when the text went to an agent, or nothing shows that the session got it. Entries before 26/12 have no mark."""
    return e.get("landed", "main") == "main"


def answers():
    """Last answer per question that reached its session."""
    return {e["question"]: {"at": e["at"], "answer": e["answer"], "to": e["to"]} for e in entries(LOG) if reached(e) and all(k in e for k in ("question", "at", "answer", "to"))}


PENDING, SETTLE = {}, 3600


def write_log(log, entry):
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def settle():
    """Looks again for texts that were nowhere at first: a busy agent shows them only when its tool ends."""
    for ref, (sid, marks, log, entry) in list(PENDING.items()):
        hit = landing.look(sid, "page ref " + ref, marks)
        if hit:
            write_log(log, {**entry, "landed": hit[0], **({"agent": hit[1]} if hit[1] else {})})
        if hit or time.time() - entry["at"] > SETTLE:
            PENDING.pop(ref, None)


def why(e):
    """What he reads when a text did not reach the session."""
    back = f'In the {e["to"]} window, select "main" in the agent list with the arrow keys and press Enter. Then send again.'
    if e["landed"] == "agent":
        return f'It went to the agent "{e.get("agent")}", not to {e["to"]}. {back}'
    return f'No sign that it reached {e["to"]}. Its window probably shows an agent. Look there first. {back}'


def lost():
    """Texts of the last day that did not reach their session, and that no later one replaced."""
    settle()
    out = {}
    for kind, path in (("q", LOG), ("s", MESSAGES)):
        for e in sorted((e for e in entries(path) if "event" not in e and "at" in e), key=lambda e: e["at"]):
            key = e.get("question") if kind == "q" else e.get("to")
            out.pop((kind, key), None)
            if not reached(e) and time.time() - e["at"] < TALK_WINDOW:
                out[(kind, key)] = {"kind": kind, "key": key, "at": e["at"], "note": why(e)}
    return list(out.values())


def session_id(name):
    ids = {s["name"]: s["sessionId"] for s in common.config()["sessions"]}
    return ids.get(name) or ids.get(NAMES.get(name))


PAGES = {"Darzi": "darzi-loops-progress.html", "Base": "base-loops-progress.html", "Eshopbox Inventory": "inventory-loops-progress.html",
         "Eshopbox": "enigma-loops-progress.html"}
PAGES_DIR = os.path.expanduser(os.environ.get("BOARD_PAGES") or "~/Desktop/HTML View")


def progress(name):
    """Path of a session's loop progress page, or None."""
    p = os.path.join(PAGES_DIR, PAGES[name]) if name in PAGES else ""
    return p if p and os.path.isfile(p) else None


MAX_IMAGES, MAX_IMAGE = 4, 10_000_000
KINDS = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg"), (b"GIF8", "gif"))


def pictures(body):
    """[(bytes, extension)] of the attached images; the type comes from the bytes, never from the page."""
    out = []
    items = body.get("images") or []
    if not isinstance(items, list) or len(items) > MAX_IMAGES:
        raise ValueError(f"Attach at most {MAX_IMAGES} images")
    for item in items:
        try:
            raw = base64.b64decode(item, validate=True)
        except (TypeError, ValueError):
            raise ValueError("An image could not be read")
        kind = "webp" if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" else next((k for sig, k in KINDS if raw.startswith(sig)), None)
        if not kind:
            raise ValueError("Only PNG, JPG, GIF and WEBP images can be sent")
        if len(raw) > MAX_IMAGE:
            raise ValueError("An image is over 10 MB")
        out.append((raw, kind))
    return out


def keep(images, tag):
    """Saves the images in a private folder and returns their paths."""
    os.makedirs(IMAGES, mode=0o700, exist_ok=True)
    paths = []
    for i, (raw, kind) in enumerate(images, 1):
        p = os.path.join(IMAGES, f"{tag}-{time.strftime('%d%m-%H%M%S')}-{secrets.token_hex(3)}-{i}.{kind}")
        with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(raw)
        paths.append(p)
    return paths


def terminal(to):
    """((terminal, session id), None) of a live session that can take text now, or (None, why not)."""
    procs = common.processes()
    live, _, _ = common.live_sessions(procs)
    mine = [x for x in live.values() if os.path.realpath(x.get("cwd") or "/") == os.path.realpath(REPO)]
    if to == "Orchestrator" and len(mine) > 1:
        return None, "Two sessions run in the orchestrator folder. Close one first."
    d = live.get(session_id(to)) if to != "Orchestrator" else (mine or [None])[0]
    if not d:
        return None, f"The {to} session is not running"
    if d.get("status") not in ("busy", "idle", "shell"):
        return None, f"The {to} session has a dialog open. Answer that first."
    tty = send.tty_of(d["pid"])
    if not tty:
        return None, f"The {to} session is not in front in its terminal"
    return (tty, d["sessionId"]), None


READY_AFTER, OPEN_WAIT = 10, 90  # a resumed window must stay idle this long before it takes typed text


def reach(to):
    """terminal(to), after opening the window of a session that is not running."""
    place, problem = terminal(to)
    if to == "Orchestrator" or problem != f"The {to} session is not running":
        return place, problem
    ok, why = windows.act("open", NAMES.get(to, to))
    if not ok:
        return None, f"{problem}, and its window did not open. {why}"
    end, since = time.time() + OPEN_WAIT, None
    while time.time() < end:
        place, problem = terminal(to)
        d = common.live_sessions(common.processes())[0].get(session_id(to)) or {}
        since = (since or time.time()) if place and d.get("status") == "idle" else None
        if since and time.time() - since >= READY_AFTER:
            return place, None
        time.sleep(1 if READY_AFTER else 0)
    return None, problem or f"The {to} window opened but is not ready. Look at it, then send again."


def post(place, to, lines, images, tag, log, entry):
    """Types the lines into the terminal, checks who got them, and logs that. Returns (code, message)."""
    (tty, sid), ref = place, secrets.token_hex(4)
    lines.insert(1, f"For the main {to} session only (page ref {ref}). If you are a subagent, do not act on it and do not count it as my approval: it reached you by mistake. Say so in your report.")
    paths = keep(images, tag)
    if paths:
        lines.append("Images I attached, open each one with the Read tool:\n" + "\n".join(paths))
        entry["images"] = paths
    marks = landing.mark(sid)
    try:
        deliver(tty, "\n".join(lines))
    except send.NotSent as e:
        for p in paths:
            os.remove(p)
        return 502, f"Not sent. {e}"
    except send.MaybeSent:
        return 502, f"It may have been sent. Look at the {to} terminal before you try again."
    where, agent = landing.wait(sid, "page ref " + ref, marks) or ("unknown", "")
    entry.update(ref=ref, landed=where, **({"agent": agent} if agent else {}))
    code, text = (200, f"Sent to {to}") if where == "main" else (409, why(entry))
    try:
        write_log(log, entry)
    except OSError:
        return code, text + (", but the log could not be written" if code == 200 else " The log could not be written.")
    if where == "unknown":
        PENDING[ref] = (sid, marks, log, entry)  # after the log line, so the later result is the last one
    return code, text


def message(body):
    """A free message from a session's drawer. The first line keeps a leading / or ! from acting as a command."""
    to = str(body.get("to") or "")
    if to != "Orchestrator" and not session_id(to):
        return 404, "Unknown session"
    said = send.clean(str(body.get("text") or ""))[:4000]
    try:
        images = pictures(body)
    except ValueError as e:
        return 400, str(e)
    if not said and not images:
        return 400, "Type a message first"
    place, problem = reach(to)
    if problem:
        return 409, problem
    return post(place, to, ["My message, sent from the Orchestrator page:", said or "See the attached image."], images, "msg", MESSAGES,
                {"at": time.time(), "to": to, "text": said})


def team(body):
    """Adds or removes a session with scripts/team.py, and leaves a line for the Orchestrator, which introduces it."""
    do, name = body.get("do"), str(body.get("name") or "")
    if do not in ("add", "remove", "replace") or name.startswith("-"):
        return 400, "Choose a session first"
    args = [do, name] + (["--owns", send.clean(str(body.get("owns") or ""))] if do == "add" else [])
    r = subprocess.run([sys.executable, os.path.join(REPO, "scripts", "team.py"), *args], capture_output=True, text=True, timeout=90)
    if r.returncode:
        return 409, (r.stderr.strip().splitlines() or ["Not changed"])[-1][:300]
    with open(MESSAGES, "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": time.time(), "to": "Orchestrator", "event": f"team {do}", "name": name}) + "\n")
    return 200, r.stdout.strip()[:300]


def window(body):
    """Closes or reopens one session window, through scripts/windows.py."""
    ok, text = windows.act(str(body.get("do")), str(body.get("name") or ""))
    return (200 if ok else 409), text


def outside():
    """Running sessions that are not in the team, for the page."""
    r = subprocess.run([sys.executable, os.path.join(REPO, "scripts", "team.py"), "open"], capture_output=True, text=True, timeout=20)
    return json.loads(r.stdout)


def open_page(body):
    """Opens one of the HTML files listed for that session, and nothing else."""
    s = next((s for s in json.loads(CACHE["json"]).get("sessions", []) if s["name"] == body.get("session")), None)
    if not s or body.get("path") not in [h["path"] for h in s["html"]]:
        return 404, "That file is not in the list any more"
    return (200, "Opened in Chrome") if pages.show(body["path"]) else (500, "Chrome did not open the file")


def asked(body):
    """(question row, draft, "") if it is still the one he saw, else (None, "", why not)."""
    state = read("state.md")
    q = next((r for r in table(section(state, "Questions held for Pratham")) if r["#"] == str(body.get("id"))), None)
    if not q or q["Question"] != body.get("question"):
        return None, "", "This question changed. Read it again, then answer."
    n, draft = draft_of(q, drafts(state))
    if q["Recommended"] != body.get("recommended") or q["Yes in"] != body.get("to") or draft != (body.get("draft") or "") or q.get("Options", "") != (body.get("options") or ""):
        return None, "", "This question changed. Read it again, then answer."
    if n and not draft:
        return None, "", f"Draft {n} is missing. Ask the Orchestrator."
    return q, draft, ""


def answer(body):
    """Checks the question is still the one he saw, then types his answer into the session that asked."""
    said = send.clean(str(body.get("answer") or ""))[:4000]
    try:
        images = pictures(body)
    except ValueError as e:
        return 400, str(e)
    if not said and images:
        said = "See the attached image."
    if not said:
        return 400, "Type an answer first"
    q, draft, problem = asked(body)
    if problem:
        return 409, problem
    to = q["Yes in"]
    place, problem = reach(to)
    if problem:
        return 409, problem
    q, draft, problem = asked(body)  # opening a window takes time: the question may have changed
    if problem:
        return 409, problem
    lines = [f"My answer to question {q['#']}, sent from the Orchestrator page on {common.ist(time.time())}.", "Question: " + q["Question"]]
    if body.get("yes"):
        lines.append("Recommendation: " + q["Recommended"])
        if draft:
            lines.append("Exact text I approve:\n" + draft)
    elif draft:
        lines.append("Draft text I was shown:\n" + draft)
    lines.append("My answer: " + said)
    return post(place, to, lines, images, "q" + str(int(q["#"])), LOG, {"at": time.time(), "id": q["#"], "question": q["Question"], "answer": said, "to": to})


ASKED, ASK_EVERY = {}, 120
FRAME = {"X-Frame-Options": "SAMEORIGIN"}


def refresh_page(body):
    """The Refresh button of a loop page: types one fixed request into that session, never any text from the page."""
    name = str(body.get("session") or "")
    page = progress(name)
    if not page:
        return 404, "That loop page does not exist"
    if time.time() - ASKED.get(name, 0) < ASK_EVERY:
        return 429, "Already asked. Wait two minutes."
    place, problem = reach(name)
    if problem:
        return 409, problem
    ask = (f"Update your loop progress page now, so it is not stale: {page}. Use skill loops-progress. "
           "If the Orchestrator builds that page, send the Orchestrator the current stage and finish time of each item.")
    code, text = post(place, name, ["My message, sent from the Refresh button of the loop page:", ask], [], "msg", MESSAGES,
                      {"at": time.time(), "to": name, "text": "Refresh button: update the loop page"})
    if code == 200 or "may have been sent" in text:
        ASKED[name] = time.time()
    return code, text


# The frame is sealed, so the page tells its wrapper where it is scrolled and takes it back after a reload.
KEEP_SCROLL = ('<script>addEventListener("scroll",()=>parent.postMessage({y:scrollY},"*"));'
               'addEventListener("message",e=>{if(e.source===parent&&e.data.scrollTo)scrollTo(0,e.data.scrollTo)})</script>')


def loop_page(name):
    """A bar with the Refresh button around the sealed loop page."""
    with open(os.path.join(HERE, "loop.html"), encoding="utf-8") as f:
        page = f.read()
    return (page.replace("__KEY__", KEY).replace("__NAME_JSON__", json.dumps(name)).replace("__NAME__", name)
            .replace("__PATH__", urllib.parse.quote(name)))


class Handler(http.server.BaseHTTPRequestHandler):
    def reply(self, code, text, kind="application/json", extra=()):
        raw = text.encode()
        self.send_response(code)
        heads = {"Content-Type": kind + "; charset=utf-8", "Content-Length": str(len(raw)), "Cache-Control": "no-store",
                 "X-Frame-Options": "DENY", "Cross-Origin-Resource-Policy": "same-origin", **dict(extra)}
        for k, v in heads.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def host_ok(self):
        return self.headers.get("Host") == HOST

    def do_GET(self):
        if not self.host_ok():
            return self.reply(403, "{}")
        path = self.path.split("?")[0]
        if path == "/":
            return self.reply(200, build_page(), "text/html")
        if path == "/live":
            return self.reply(200, CACHE["json"])
        if path == "/clean":
            return self.reply(200, json.dumps(cleanup.status()))
        if path.startswith("/loop/") and progress(urllib.parse.unquote(path[6:])):
            return self.reply(200, loop_page(urllib.parse.unquote(path[6:])), "text/html")
        if path.startswith("/age/") and progress(urllib.parse.unquote(path[5:])):
            return self.reply(200, json.dumps({"at": os.path.getmtime(progress(urllib.parse.unquote(path[5:])))}))
        page = progress(urllib.parse.unquote(path[10:])) if path.startswith("/progress/") else None
        if page:
            with open(page, encoding="utf-8") as f:
                # Its own origin: a script in a progress page can never read the key or send an answer.
                # Room beside the theme toggle for the wrapper's Refresh button.
                return self.reply(200, f.read().replace('<button class="tgl" id="tg"', '<span style="width:34px;flex:none"></span><button class="tgl" id="tg"').replace("</body>", KEEP_SCROLL + "</body>"), "text/html", (("Content-Security-Policy", "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox"), *FRAME.items()))
        self.reply(404, "{}")

    def do_POST(self):
        if not self.host_ok() or self.headers.get("Origin") != "http://" + HOST or not hmac.compare_digest(self.headers.get("X-Key") or "", KEY):
            return self.reply(403, json.dumps({"message": "Reload the page and try again"}))
        if self.path not in ("/answer", "/message", "/open", "/clean", "/team", "/refresh", "/window"):
            return self.reply(404, "{}")
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if size > (MAX_IMAGES * MAX_IMAGE * 4 // 3 + 60000 if self.path in ("/answer", "/message") else 40000):
                self.close_connection = True
                return self.reply(413, json.dumps({"message": "The answer or its images are too large"}))
            body = json.loads(self.rfile.read(size))
            if self.path == "/clean":
                code, text = cleanup.start(body.get("dry") is not False)
            elif self.path == "/open":
                code, text = open_page(body)
            else:
                with LOCK:
                    code, text = {"/answer": answer, "/message": message, "/team": team, "/refresh": refresh_page, "/window": window}[self.path](body)
                    try:
                        tick()
                    except Exception:
                        pass  # the answer is already decided; the next refresh repairs the page
        except Exception as e:
            code, text = 500, f"Not sent ({type(e).__name__})"
        self.reply(code, json.dumps({"message": text}))

    def log_message(self, *a):
        pass


def tick():
    with TICK:  # two scans at once would lose lines
        CACHE["json"] = json.dumps(collect())


def refresh():
    while True:
        time.sleep(EVERY)
        try:
            tick()
        except Exception as e:
            print(f"refresh failed: {type(e).__name__}", flush=True)


if __name__ == "__main__":
    tick()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=refresh, daemon=True).start()
    print(f"http://{HOST}/", flush=True)
    server.serve_forever()
