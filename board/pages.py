"""Reads each transcript: the HTML files a session named or wrote, its last replies, and the sessions that wrote to it. Read-only."""
import datetime, json, os, re, subprocess, time, urllib.parse
import common

FIRST = 20_000_000  # a transcript can be over 1 GB, so the first scan reads only the end
KEEP = 20
REPLIES = 4
STATE = {}
HOME = os.path.realpath(os.path.expanduser("~"))
TICKS = re.compile(r"`([^`\n]+?\.html)`")
ABSOLUTE = re.compile(r"(?:file://)?((?:~|/Users|/private/tmp|/tmp)/[^\n`\"'<>|*]*?\.html)\b")
RELATIVE = re.compile(r"(?<![\w/~.%-])((?:[\w.-]+/)*[\w.-]+\.html)\b")


SENDER = re.compile(r'<cross-session-message [^>]*?from-name="([^"]+)"')


def names(text):
    found = TICKS.findall(text) + ABSOLUTE.findall(text)
    return found + RELATIVE.findall(ABSOLUTE.sub(" ", TICKS.sub(" ", text)))


def resolve(name, cwd):
    """The real path when the file exists in the home or temp folder, else None."""
    name = name.strip().removeprefix("file://")
    folder = os.path.realpath(cwd or HOME)
    bases = [folder]
    while "/" in name and folder.startswith(HOME + os.sep):  # a path from the repo's main folder, said in a subfolder
        folder = os.path.dirname(folder)
        bases.append(folder)
    for n in dict.fromkeys((name, urllib.parse.unquote(name))):
        for base in bases:
            p = os.path.realpath(os.path.join(base, os.path.expanduser(n)))
            if p.endswith(".html") and p.startswith((HOME + os.sep, "/private/tmp/")) and os.path.isfile(p):
                return p
    return None


def from_line(raw):
    """Paths in one transcript line: what Claude said, and the HTML files it wrote."""
    d = json.loads(raw)
    if d.get("type") != "assistant" or d.get("isSidechain"):
        return []
    out = []
    for b in (d.get("message") or {}).get("content") or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            out += names(b.get("text") or "")
        elif b.get("type") == "tool_use" and b.get("name") in ("Write", "Edit"):
            out.append(str((b.get("input") or {}).get("file_path") or ""))
    return [p for p in (resolve(n, d.get("cwd")) for n in out if n.endswith(".html")) if p]


def sender(raw):
    """(live name, time) of the session that sent the message in this line, or None."""
    d = json.loads(raw)
    m = SENDER.match(str(d.get("content") or "")) if d.get("type") == "queue-operation" else None
    return (m.group(1), when(d)) if m else None


def when(d):
    return datetime.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()


def reply(raw):
    """{at, text} when the line is the closing reply of a turn, else None. A line with something secret-like is masked."""
    d = json.loads(raw)
    m = d.get("message") or {}
    if d.get("type") != "assistant" or d.get("isSidechain") or m.get("stop_reason") != "end_turn":
        return None
    text = "\n".join(b.get("text") or "" for b in m.get("content") or [] if isinstance(b, dict) and b.get("type") == "text").strip()
    if not text:
        return None
    lines = []
    for l in text[:8000].split("\n"):
        safe = common.redact(l, 8000)
        lines.append(l if safe == " ".join(l.split()) else safe)
    return {"at": when(d), "text": "\n".join(lines)}


def scan(sid):
    """{path: order}, a higher order is newer. Reads only what was added since the last call."""
    files = [f for f in common.transcripts(sid) if os.path.isfile(f)]
    if not files:
        return {}
    path = max(files, key=os.path.getmtime)
    s = STATE.get(sid)
    size = os.path.getsize(path)
    if not s or s["file"] != path or size < s["at"]:
        s = STATE[sid] = {"file": path, "at": max(0, size - FIRST), "found": {}, "heard": {}, "said": [], "n": 0, "skip": size > FIRST}
    with open(path, "rb") as f:
        f.seek(s["at"])
        for raw in f:
            if not raw.endswith(b"\n"):
                break  # still being written
            s["at"] += len(raw)
            if s["skip"]:
                s["skip"] = False  # the first line after a jump is cut
                continue
            if b'"queue-operation"' in raw and b"<cross-session-message " in raw:
                try:
                    hit = sender(raw)
                except (ValueError, AttributeError, TypeError, KeyError):
                    hit = None
                if hit:
                    s["heard"][hit[0]] = hit[1]
                continue
            if b'"end_turn"' in raw:
                try:
                    r = reply(raw)
                except (ValueError, AttributeError, TypeError, KeyError):
                    r = None
                if r:
                    s["said"] = (s["said"] + [r])[-REPLIES:]
            if b".html" not in raw:
                continue
            try:
                hits = from_line(raw)
            except (ValueError, AttributeError, TypeError):
                continue
            for p in hits:
                s["n"] += 1
                s["found"][p] = s["n"]
    return s["found"]


def heard(sid):
    """{live name of the sender: time of its last message}"""
    scan(sid)
    return dict(STATE[sid]["heard"]) if sid in STATE else {}


def said(sid):
    """The last closing replies of the session, newest first."""
    scan(sid)
    return STATE[sid]["said"][::-1] if sid in STATE else []


def title(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            m = re.search(r"(?is)<title[^>]*>(.*?)</title>", f.read(20000))
    except OSError:
        return ""
    return re.sub(r"\s+", " ", m.group(1)).strip()[:80] if m else ""


def latest(sid, hide=()):
    found = scan(sid)
    out = []
    for p in sorted(found, key=found.get, reverse=True):
        if p not in hide and os.path.isfile(p):
            out.append({"path": p, "title": title(p) or os.path.basename(p), "at": os.path.getmtime(p)})
        if len(out) == KEEP:
            break
    return out


def show(path):
    """Opens the file in his work Chrome profile, as a normal local page."""
    url = "file://" + urllib.parse.quote(path)
    r = subprocess.run(["open", "-na", "Google Chrome", "--args", "--profile-directory=Profile 1", url], capture_output=True, timeout=15)
    return r.returncode == 0
