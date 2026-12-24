"""Run: python3 -B scripts/tests/test_log.py. Works in a temp git repo with a fake gh: no real file, page or GitHub is touched."""
import json, os, shutil, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOG = os.path.join(REPO, "scripts", "log.py")
STATE = """# Orchestrator state

Last update: old.

## Questions held for Pratham

Options are split by ` // `.

| # | Short name | Session | Question | Recommended | Yes in | Blocks | Options |
|---|---|---|---|---|---|---|---|
| 6 | Seat | Eshopbox | Buy \\| free? | Free | Eshopbox | nothing |  |
| 7 | Merge | Base | Merge it? | Yes | Base | nothing | *Yes // No |

### Draft 1, to a person (NOT sent)

> hello

## Decisions log

| When | Topic | His words | Use |
|---|---|---|---|
| 24/12 | Old (question 9) | "x" | y |

Answers I gave (my reading, not his words):

| When | Session | Answer |
|---|---|---|

## Routing log

| Time (24/12) | Session | Item | Status |
|---|---|---|---|
| 3:47 AM | Base | Intro | Done |

## Heavy jobs
"""
BASE = """# Base

Updated 24/12/2026, 4:00 AM IST, old.

- **Current work:** old work.
  1. old line
  2. old line
- **Last result (24/12, night):** 2 closed: #1, #2. Nothing released.
- **Risk:** keep me.
"""
PROGRESS = {"title": "Base", "issueUrl": "https://github.com/x/y/issues/", "updated": "old", "release": "old", "stages": ["Plan", "Build", "Review", "Sign-off", "Merged"], "loops": [
    {"id": "10", "name": "Ten", "branch": "", "level": "", "active": True, "stage": "Build", "stageNote": "n", "issues": [{"n": 10, "t": "a", "s": "building"}, {"n": 11, "t": "b", "s": "building"}], "confidence": [], "reviews": []}]}
GH = """#!/bin/sh
test -n "$GH_HOOK" && sh -c "$GH_HOOK"
case "$*" in *"view 12 "*) echo "OPEN ";; *"view 11 "*) echo "CLOSED NOT_PLANNED";; *view*) echo "CLOSED COMPLETED";; *compare/bad0000*) echo diverged;; *) echo ahead;; esac
"""


class Log(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.r = os.path.join(self.t, "repo")
        for d in ("sessions", "progress"):
            os.makedirs(os.path.join(self.r, d))
        for d in ("bin", "html"):
            os.makedirs(os.path.join(self.t, d))
        self.put("state.md", STATE), self.put("sessions/base.md", BASE), self.put("progress/base.json", json.dumps(PROGRESS))
        self.put("sessions/eshopbox.md", BASE.replace("# Base", "# Eshopbox"))
        with open(os.path.join(self.t, "bin", "gh"), "w") as f:
            f.write(GH)
        os.chmod(os.path.join(self.t, "bin", "gh"), 0o755)
        with open(os.path.join(self.t, "answers.jsonl"), "w") as f:
            f.write(json.dumps({"at": 1798067397, "id": "7", "question": "Merge it?", "answer": "Yes, go ahead as recommended.", "to": "Base"}) + "\n")
        self.sh("git", "init", "-q", "--bare", os.path.join(self.t, "remote.git"))
        for c in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"], ["config", "core.hooksPath", "/dev/null"],
                  ["add", "."], ["commit", "-qm", "start"], ["remote", "add", "origin", os.path.join(self.t, "remote.git")], ["push", "-qu", "origin", "main"]):
            self.sh("git", "-C", self.r, *c)
        self.env = {**os.environ, "BOARD_ROOT": self.r, "BOARD_LOG": os.path.join(self.t, "answers.jsonl"), "BOARD_KEY": os.path.join(self.t, "key"),
                    "BOARD_PAGES": os.path.join(self.t, "html"), "MON_NOW": "1798094000", "PATH": os.path.join(self.t, "bin") + ":" + os.environ["PATH"]}

    def tearDown(self):
        shutil.rmtree(self.t)

    def sh(self, *a):
        return subprocess.run(a, capture_output=True, text=True, check=True).stdout

    def put(self, name, text):
        with open(os.path.join(self.r, name), "w") as f:
            f.write(text)

    def get(self, name):
        with open(os.path.join(self.r, name)) as f:
            return f.read()

    def log(self, session, update, *flags):
        text = update if isinstance(update, str) else json.dumps(update)
        return subprocess.run([sys.executable, "-B", LOG, session, *flags], input=text, capture_output=True, text=True, env=self.env)

    def refused(self, session, update, why):
        r = self.log(session, update)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(why, r.stdout)
        self.assertEqual(self.sh("git", "-C", self.r, "status", "--short"), "")

    def test_full_update(self):
        self.put("notes.txt", "someone else's file")
        r = self.log("base", {"item": "Night | list", "status": "Line\nbreak", "closed": {"#10": "abc1234", "11": ""}, "release": "None",
                              "summary": {"Current work": ["new work", "first", "second"], "Waits for Pratham": "nothing"},
                              "loops": [{"id": "20", "name": "Twenty", "issues": {"20": "t"}, "state": "review", "stage": "Review", "note": "going"}]})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s, b, d = self.get("state.md"), self.get("sessions/base.md"), json.loads(self.get("progress/base.json"))
        self.assertIn("| 3:47 AM | Base | Intro | Done |\n| 24/12, 12:03 PM | Base | Night \\| list | Line break |\n\n## Heavy jobs", s)
        self.assertIn("Last update: 24/12/2026, 12:03 PM IST.", s)
        self.assertIn("- **Current work:** new work\n  1. first\n  2. second\n- **Last result (24/12, night):** 4 closed: #1, #2, #10, #11. Nothing released.\n- **Risk:** keep me.\n- **Waits for Pratham:** nothing\n", b)
        self.assertNotIn("old line", b)
        ten, twenty = d["loops"]
        self.assertEqual((ten["stage"], ten["active"], {i["s"] for i in ten["issues"]}), ("Merged", False, {"merged", "invalid"}))
        self.assertEqual((twenty["stageNote"], twenty["issues"][0]["s"]), ("going", "review"))
        self.assertTrue(os.path.exists(os.path.join(self.t, "html", "base-loops-progress.html")))
        self.assertEqual(self.sh("git", "-C", self.r, "status", "--short"), "?? notes.txt\n")
        self.assertEqual(self.sh("git", "-C", self.r, "rev-parse", "HEAD"), self.sh("git", "-C", self.r, "rev-parse", "origin/main"))

    def test_questions(self):
        r = self.log("Eshopbox", {"ask": [{"name": "New", "question": "A or B?", "recommended": "A", "options": "*A // B"}], "edit": {"6": {"recommended": "Buy"}}})
        self.assertIn("new question 10", r.stdout)
        s = self.get("state.md")
        self.assertIn("| 6 | Seat | Eshopbox | Buy \\| free? | Buy | Eshopbox | nothing |  |\n| 7 |", s)
        self.assertIn("| 10 | New | Eshopbox | A or B? | A | Eshopbox | nothing | *A // B |\n\n### Draft 1", s)

    def test_answer_and_decision(self):
        r = self.log("base", {"answered": [7], "decision": ["Topic", "his words", "use"]})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s = self.get("state.md")
        self.assertNotIn("| 7 | Merge", s)
        self.assertIn("(question 7) | \"Yes, go ahead as recommended.\" to: \"Yes\"", s)
        self.assertIn("| 24/12, 12:03 PM | Topic | \"his words\" | use |\n\nAnswers I gave", s)

    def test_a_yes_must_send_the_new_draft(self):
        self.refused("base", {"ask": [{"name": "N", "question": "Replace draft 1 with {draft}?", "recommended": "Yes", "draft": "new"}]}, "before any other draft number")
        self.refused("base", {"edit": {"6": {"question": "Send draft 1?"}}}, "must stay the same")

    def test_a_withdrawn_number_is_not_used_again(self):
        ask = {"ask": [{"name": "N", "question": "A?", "recommended": "Yes"}]}
        self.assertIn("new question 10", self.log("base", ask).stdout)
        self.assertIn("new question 11", self.log("base", {**ask, "item": "a", "status": "b", "withdraw": [10]}).stdout)
        self.log("base", {"item": "a", "status": "b", "withdraw": [11]})
        self.assertIn("new question 12", self.log("base", ask).stdout)

    def test_withdraw_refuses_an_answered_question(self):
        self.refused("base", {"item": "a", "status": "b", "withdraw": [7]}, "has an answer")

    def test_refusals_write_nothing(self):
        ok = {"item": "a", "status": "b"}
        self.refused("base", {**ok, "closed": {"12": ""}}, "#12 is not closed")
        self.refused("base", {**ok, "closed": {"10": "bad0000"}}, "not on main")
        self.refused("base", {**ok, "colsed": {}}, "unknown key")
        self.refused("base", {"item": "a"}, "go together")
        self.refused("base", {**ok, "loops": [{"id": "99", "note": "x"}]}, "is new")
        self.refused("base", {**ok, "loops": [{"id": "10", "state": "done"}]}, "state must be")
        self.refused("base", {**ok, "ask": [{"name": "Q", "question": "q", "recommended": "r", "options": "A // B"}]}, "one with *")
        self.refused("base", {**ok, "answered": [6]}, "no open row")
        self.refused("base", {**ok, "edit": {"55": {"question": "x"}}}, "not open")
        self.refused("base", {**ok, "remove": ["Nothing"]}, "found 0 times")
        self.refused("base", {"item": "a", "status": "ghp_" + "a" * 36}, "secret")
        self.refused("eshopbox", {**ok, "release": "x"}, "no progress file")
        self.refused("nobody", ok, "Unknown session")
        self.refused("base", "{not json", "not valid JSON")
        self.refused("base", {}, "empty")

    def test_note_sent_with_the_close_stays(self):
        self.log("base", {"closed": {"10": "abc1234", "11": ""}, "loops": [{"id": "10", "note": "Not run on Linux yet"}]})
        self.assertEqual(json.loads(self.get("progress/base.json"))["loops"][0]["stageNote"], "Not run on Linux yet")

    def test_state_leaves_finished_issues(self):
        self.log("base", {"closed": {"11": ""}})
        self.log("base", {"loops": [{"id": "10", "state": "review"}]})
        self.assertEqual([i["s"] for i in json.loads(self.get("progress/base.json"))["loops"][0]["issues"]], ["review", "invalid"])

    def test_summary_keys_and_lines(self):
        r = self.log("base", {"summary": {"current work:": "one\ntwo", "Brand new": "x"}})
        b = self.get("sessions/base.md")
        self.assertIn("- **Current work:** one two\n- **Last", b)
        self.assertEqual(b.lower().count("current work"), 1)
        self.assertIn("new bullet 'Brand new'", r.stdout)

    def test_a_change_during_the_check_is_not_lost(self):
        self.env["GH_HOOK"] = f"echo later >> {self.r}/state.md"
        r = self.log("base", {"item": "a", "status": "b", "closed": {"10": "abc1234"}})
        self.assertIn("later", self.get("state.md"))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("| a | b |", self.get("state.md"))

    def test_old_answer_is_not_used_for_a_new_question(self):
        self.put("state.md", STATE.replace("| 7 | Merge", "| 8 | Merge"))
        r = self.log("base", {"answered": [8]})
        self.assertEqual((r.returncode, "no open row" in r.stdout), (2, True))

    def test_an_answered_question_cannot_be_edited(self):
        self.refused("base", {"edit": {"7": {"recommended": "No"}}}, "already has an answer")

    def test_withdraw(self):
        self.refused("base", {"withdraw": [6]}, "say why")
        self.refused("base", {"withdraw": [70], "item": "a", "status": "b"}, "not open")
        self.log("base", {"withdraw": [6], "item": "a", "status": "b"})
        s = self.get("state.md")
        self.assertNotIn("| 6 | Seat", s)
        self.assertIn("| 7 | Merge", s)

    def test_draft(self):
        self.refused("base", {"ask": [{"name": "Mail", "question": "Send it?", "recommended": "Yes", "draft": "Hi"}]}, "{draft}")
        self.log("base", {"ask": [{"name": "Mail", "question": "Send {draft}?", "recommended": "Yes", "draft": "Hi,\n\n## a | b\nBye"}]})
        s = self.get("state.md")
        self.assertIn("| Send draft 2? |", s)
        self.assertIn("### Draft 2, Mail (NOT sent)\n\n> Hi,\n>\n> ## a | b\n> Bye\n\n## Decisions log", s)

    def test_small_guards(self):
        self.refused("base", {"answered": 7}, "must be a list")
        self.refused("base", {"loops": [{"id": "10", "state": "merged"}]}, "use closed")
        self.refused("base", {"ask": [{"name": "Q", "question": "q", "recommended": "r", "yes_in": "nobody"}]}, "yes_in")
        self.assertIn("#999 is in no loop", self.log("base", {"closed": {"999": ""}}).stdout)

    def test_dry_run(self):
        self.assertEqual(self.log("base", {"item": "a", "status": "b"}, "--dry-run").returncode, 0)
        self.assertEqual(self.sh("git", "-C", self.r, "status", "--short"), "")

    def test_push_failure_is_reported(self):
        shutil.rmtree(os.path.join(self.t, "remote.git"))
        r = self.log("base", {"item": "a", "status": "b"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("NOT PUSHED", r.stdout)


if __name__ == "__main__":
    unittest.main()
