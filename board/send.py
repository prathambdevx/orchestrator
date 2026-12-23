"""Types one answer into the Ghostty terminal of a session, as if Pratham pasted it and pressed Enter."""
import re, subprocess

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
    t = subprocess.run(["ps", "-o", "tty=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.strip()
    return "/dev/" + t if re.fullmatch(r"ttys\d+", t) else None


def deliver(tty, text):
    r = subprocess.run(["osascript", "-e", SCRIPT, tty, clean(text)], capture_output=True, text=True, timeout=20)
    if r.returncode:
        raise RuntimeError("Ghostty refused: " + r.stderr.strip()[:160])
    if r.stdout.strip() != "sent":
        raise RuntimeError("No Ghostty terminal found for that session")
