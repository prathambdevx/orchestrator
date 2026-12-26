"""Finds which transcript received a text typed into a session's window: the main session's or an agent's. Read-only.
A main session writes the text at once, busy or not. A busy agent writes it only when its running tool ends."""
import glob, json, os, time
import common

WAIT = 4  # seconds; the slowest of 235 real landings in a main session took 1.4


def files(sid):
    """[(path, True for the main transcript)], the main one first."""
    agents = glob.glob(os.path.join(common.projects_dir(), "*", sid, "subagents", "**", "agent-*.jsonl"), recursive=True)
    return [(f, True) for f in common.transcripts(sid)] + [(f, False) for f in agents]


def mark(sid):
    """{path: size} before typing, so only newer lines are read."""
    out = {}
    for f, _ in files(sid):
        try:
            out[f] = os.path.getsize(f)
        except OSError:
            continue
    return out


def received(raw, main):
    """True when the line is a text from the keyboard, not a quote of it."""
    d = json.loads(raw)
    kind, a = d.get("type"), d.get("attachment") or {}
    if kind == "queue-operation":  # this record has no origin, so messages from agents and sessions go by their tag
        return main and d.get("operation") == "enqueue" and not str(d.get("content") or "").lstrip().startswith(("<task-notification", "<cross-session-message"))
    origin = d.get("origin") if kind == "user" else a.get("origin") if kind == "attachment" and a.get("type") == "queued_command" else None
    return (origin or {}).get("kind") == "human"


def agent_name(path):
    try:
        with open(path[:-6] + ".meta.json") as f:
            return common.redact(json.load(f).get("description") or "unnamed")
    except (OSError, ValueError, AttributeError):
        return "unnamed"


def look(sid, ref, marks):
    """("main", ""), ("agent", its name) or None when the text is nowhere yet. Moves the marks past what it read."""
    for path, main in files(sid):
        try:
            if os.path.getsize(path) <= marks.get(path, 0):
                continue
            with open(path, "rb") as f:
                f.seek(marks.get(path, 0))
                for raw in f:
                    if not raw.endswith(b"\n"):
                        break  # still being written
                    marks[path] = marks.get(path, 0) + len(raw)
                    try:
                        if ref.encode() in raw and received(raw, main):
                            return ("main", "") if main else ("agent", agent_name(path))
                    except (ValueError, AttributeError, TypeError):
                        continue
        except OSError:
            continue
    return None


def wait(sid, ref, marks):
    end = time.monotonic() + WAIT
    while True:
        hit = look(sid, ref, marks)
        if hit or time.monotonic() > end:
            return hit
        time.sleep(0.2)
