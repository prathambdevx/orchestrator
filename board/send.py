"""Types one answer into the Ghostty terminal of a session, as if Pratham pasted it and pressed Enter."""
import re, subprocess

class NotSent(Exception):
    """Nothing was typed."""


class MaybeSent(Exception):
    """Typing started, and the end is not known."""


SCRIPT = """on run argv
  tell application "Ghostty"
    repeat with t in terminals
      if tty of t is (item 1 of argv) then
        input text (item 2 of argv) to t
        delay 0.4
        send key "enter" to t
        return "sent"
      end if
    end repeat
  end tell
  return "no terminal"
end run"""


def clean(text):
    """No control characters: an escape could end the paste early and press keys."""
    return re.sub(r"[^\S\n ]", " ", re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", " ", text.replace("\r\n", "\n").replace("\r", "\n"))).strip()


def tty_of(pid):
    """The terminal of a process that is in front there. A suspended Claude would leave a shell reading the text."""
    p = subprocess.run(["ps", "-o", "tty=,stat=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.split()
    return "/dev/" + p[0] if len(p) == 2 and re.fullmatch(r"ttys\d+", p[0]) and "+" in p[1] and "T" not in p[1] else None


def deliver(tty, text):
    try:
        r = subprocess.run(["osascript", "-e", SCRIPT, tty, clean(text)], capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        raise MaybeSent
    if r.returncode:
        raise MaybeSent
    if r.stdout.strip() != "sent":
        raise NotSent("No Ghostty terminal found for that session")
