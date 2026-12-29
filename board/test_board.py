"""Run: python3 board/test_board.py. Uses a temp folder and a fake sender: nothing reaches a real session."""
import base64, http.client, json, os, sys, tempfile, threading, unittest

TMP = tempfile.mkdtemp()
os.environ.update(BOARD_ROOT=TMP, BOARD_LOG=os.path.join(TMP, "answers.jsonl"), BOARD_PORT="4399", BOARD_KEY=os.path.join(TMP, "key"), BOARD_JOB=os.path.join(TMP, "job.json"), BOARD_IMAGES=os.path.join(TMP, "images"), BOARD_PAGES=TMP, BOARD_MESSAGES=os.path.join(TMP, "messages.jsonl"), MON_SESSIONS_CONFIG=os.path.join(TMP, "sessions.json"), MON_PROJECTS_DIR=os.path.join(TMP, "projects"))
with open(os.environ["MON_SESSIONS_CONFIG"], "w") as f:
    json.dump({"sessions": [{"name": n, "sessionId": "id-" + n, "repos": [], "worktreePrefixes": []} for n in ("Eshopbox", "Eshopbox Inventory", "Darzi", "Base")]}, f)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board, send

HELLO = "> hello there"

STATE = """## Questions held for Pratham

| # | Short name | Session | Question | Recommended | Yes in | Blocks |
|---|---|---|---|---|---|---|
| 1 | One | Darzi | Do it? | Yes, do it | Darzi | nothing |
| 2 | Two | Inventory | Send draft 1 (below)? | Yes | Inventory | nothing |

### Draft 1, to a person (NOT sent)

> hello there

## Decisions log
"""

class QuestionTimes(unittest.TestCase):
    def test_first_asked_and_last_changed(self):
        log = "@100\n+| 1 | One |\n+| 2 | Two |\n@200\n-| 1 | One |\n+| 1 | One, new |\n@300\n+| 2 | Two |\n"
        self.assertEqual(board.row_times(log), {"1": (100, 200), "2": (100, 100)})


TTY_OF = send.tty_of


def write(sid, record, agent=None):
    """Adds one record to a fake transcript, in the real folder layout: <project>/<sid>.jsonl and <project>/<sid>/subagents/agent-<id>.jsonl."""
    folder = os.path.join(TMP, "projects", "-repo", *([sid, "subagents"] if agent else []))
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"agent-{agent}.jsonl" if agent else sid + ".jsonl"), "a") as f:
        f.write(json.dumps({"timestamp": "2026-12-26T07:30:28.531Z", "sessionId": sid, "isSidechain": bool(agent), **record}) + "\n")


def typed(text):
    """What an idle main session writes for a text typed into its prompt."""
    return {"type": "user", "message": {"role": "user", "content": text}, "origin": {"kind": "human"}, "promptSource": "typed"}


class Board(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(TMP, "state.md"), "w") as f:
            f.write(STATE)
        if os.path.exists(board.LOG):
            os.remove(board.LOG)
        self.sent, self.status = [], "idle"
        ids = {s["name"]: s["sessionId"] for s in board.common.config()["sessions"]}
        by_tty = {"/dev/ttys4": ids["Darzi"], "/dev/ttys5": ids["Eshopbox Inventory"]}
        board.deliver = lambda tty, text: (self.sent.append((tty, text)), write(by_tty[tty], typed(text)))
        board.send.tty_of = lambda pid: f"/dev/ttys{pid}"
        board.common.processes = lambda: {}
        board.common.live_sessions = lambda p: ({ids["Darzi"]: {"pid": 4, "status": self.status, "sessionId": ids["Darzi"]},
                                                 ids["Eshopbox Inventory"]: {"pid": 5, "status": "busy", "sessionId": ids["Eshopbox Inventory"]}}, {}, [])
        board.collect = lambda: {}

    def ask(self, **k):
        return board.answer({"id": "1", "question": "Do it?", "recommended": "Yes, do it", "to": "Darzi", "answer": "yes", **k})

    def test_yes_reaches_the_right_terminal_and_is_logged(self):
        self.assertEqual(self.ask(yes=True)[0], 200)
        tty, text = self.sent[0]
        self.assertEqual(tty, "/dev/ttys4")
        self.assertIn("Recommendation: Yes, do it", text)
        self.assertTrue(text.endswith("My answer: yes"))
        self.assertEqual(board.answers()["Do it?"]["answer"], "yes")

    def test_yes_to_a_draft_carries_the_exact_text(self):
        self.assertEqual(self.ask(id="2", question="Send draft 1 (below)?", recommended="Yes", to="Inventory", draft=HELLO, yes=True)[0], 200)
        self.assertEqual(self.sent[0][0], "/dev/ttys5")
        self.assertIn("> hello there", self.sent[0][1])
        self.ask(id="2", question="Send draft 1 (below)?", recommended="Yes", to="Inventory", draft=HELLO)
        self.assertIn("Draft text I was shown:\n> hello there", self.sent[1][1])

    def test_changed_question_or_recommendation_is_refused(self):
        self.assertEqual(self.ask(question="Do something else?")[0], 409)
        self.assertEqual(self.ask(recommended="No")[0], 409)
        self.assertEqual(self.ask(to="Base")[0], 409)
        self.assertEqual(self.ask(options="(a) x")[0], 409)
        self.assertEqual(self.ask(id="2", question="Send draft 1 (below)?", recommended="Yes", to="Inventory", draft="> old")[0], 409)
        self.assertEqual(self.sent, [])

    def test_open_dialog_empty_answer_and_stopped_session_are_refused(self):
        self.status = "waiting"
        self.assertEqual(self.ask()[0], 409)
        self.assertEqual(self.ask(answer=" \n ")[0], 400)
        board.common.live_sessions = lambda p: ({}, {}, [])
        self.assertEqual(self.ask()[0], 409)
        self.assertEqual(self.sent, [])

    def test_image_is_saved_privately_and_its_path_is_sent(self):
        png = b"\x89PNG\r\n\x1a\nxx"
        self.assertEqual(self.ask(answer="", images=[base64.b64encode(png).decode()])[0], 200)
        text = self.sent[0][1]
        path = text.splitlines()[-1]
        self.assertIn("My answer: See the attached image.", text)
        self.assertTrue(path.startswith(board.IMAGES + os.sep) and path.endswith(".png"))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), png)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_bad_images_are_refused_and_unsent_ones_removed(self):
        ok = base64.b64encode(b"\xff\xd8\xffx").decode()
        for bad in (["not base64!"], [base64.b64encode(b"<svg onload=x>").decode()], [ok] * 5, "x", [None],
                    [base64.b64encode(b"GIF8" + b"0" * board.MAX_IMAGE).decode()]):
            self.assertEqual(self.ask(images=bad)[0], 400)
        self.assertEqual(self.sent, [])
        before = os.listdir(board.IMAGES) if os.path.isdir(board.IMAGES) else []

        def no(*a):
            raise send.NotSent("closed")
        board.deliver = no
        self.assertEqual(self.ask(images=[ok])[0], 502)
        self.assertEqual(os.listdir(board.IMAGES), before)

    def test_message_goes_to_the_named_session_only(self):
        self.assertEqual(board.message({"to": "Darzi", "text": "!rm x"})[0], 200)
        self.assertEqual(self.sent[0][0], "/dev/ttys4")
        self.assertTrue(self.sent[0][1].startswith("My message, sent from the Orchestrator page:\n") and self.sent[0][1].endswith("\n!rm x"))
        self.assertEqual(board.message({"to": "Nobody", "text": "hi"})[0], 404)
        self.assertEqual(board.message({"to": "Darzi", "text": "  "})[0], 400)
        self.assertEqual(board.message({"to": "Base", "text": "hi"})[0], 409)
        self.status = "waiting"
        self.assertEqual(board.message({"to": "Darzi", "text": "hi"})[0], 409)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(board.answers(), {})

    def test_team_change_runs_the_script_and_leaves_an_event(self):
        calls, code = [], [0]
        real, board.subprocess = board.subprocess, type("S", (), {"run": staticmethod(lambda a, **k: calls.append(a) or type("R", (), {"returncode": code[0], "stdout": "Done.\n", "stderr": "x\nNothing changed. Why\n"}))})
        try:
            self.assertEqual(board.team({"do": "add", "name": "New", "owns": "a\x1b b"}), (200, "Done."))
            self.assertEqual(calls[0][2:4] + [calls[0][4]], ["add", "New", "--owns"])
            self.assertNotIn("\x1b", calls[0][5])
            code[0] = 1
            self.assertEqual(board.team({"do": "remove", "name": "New"}), (409, "Nothing changed. Why"))
            for bad in ({}, {"do": "open", "name": "x"}, {"do": "remove", "name": "--owns"}):
                self.assertEqual(board.team(bad)[0], 400)
            self.assertEqual(len(calls), 2)
        finally:
            board.subprocess = real
        with open(board.MESSAGES) as f:
            events = [json.loads(l) for l in f if "event" in l]
        self.assertEqual([(e["event"], e["name"]) for e in events], [("team add", "New")])

    def test_exact_name_comes_before_the_short_name(self):
        real, board.common.config = board.common.config, lambda: {"sessions": [{"name": "Eshopbox Inventory", "sessionId": "a"}, {"name": "Inventory", "sessionId": "b"}]}
        try:
            self.assertEqual((board.session_id("Inventory"), board.session_id("Eshopbox Inventory"), board.session_id("No")), ("b", "a", None))
        finally:
            board.common.config = real

    def test_last_replies(self):
        p, f = board.pages, os.path.join(TMP, "said.jsonl")
        def line(text, stop="end_turn", **k):
            return json.dumps({"type": "assistant", "timestamp": "2026-12-24T06:30:00.000Z", "message": {"stop_reason": stop, "content": [{"type": "text", "text": text}]}, **k}) + "\n"
        with open(f, "w") as h:
            h.write("".join(line(f"r{i}") for i in range(6)) + line("not yet", "tool_use") + line("agent", isSidechain=True) + line("") + line("a  b\nkey ghp_" + "a" * 36 + "\n  - c"))
        real, p.common.transcripts = p.common.transcripts, lambda sid: [f]
        try:
            got = p.said("said")
            self.assertEqual([r["text"] for r in got[1:]], ["r5", "r4", "r3"])
            self.assertEqual(got[0]["at"], 1798093800.0)
            lines = got[0]["text"].split("\n")
            self.assertEqual((lines[0], lines[2]), ("a  b", "  - c"))
            self.assertNotIn("ghp_a", lines[1])
            for l in ("> - MSG91_AUTH_KEY: `%s`", "- **auth key:** %s", "authkey=%s"):
                self.assertNotIn("7890Gh", p.common.redact(l % "123456AbCdEf7890GhIjKlP1", 200))
        finally:
            p.common.transcripts = real

    def test_talks_between_sessions(self):
        p, f = board.pages, os.path.join(TMP, "talk.jsonl")
        def line(name, at, kind="queue-operation"):
            return json.dumps({"type": kind, "timestamp": at, "content": f'<cross-session-message from="uds:/x.sock" hop-chain="1" from-name="{name}" from-mode="bypass">\nhi'}) + "\n"
        with open(f, "w") as h:
            h.write(line("base-1", "2026-12-24T06:00:00.000Z") + line("base-1", "2026-12-24T06:30:00.000Z") + line("other", "2026-12-24T06:00:00Z", "user")
                    + json.dumps({"type": "queue-operation", "timestamp": "2026-12-24T07:00:00Z", "content": 'I quote <cross-session-message from="x" from-name="fake">'}) + "\n")
        real, p.common.transcripts = p.common.transcripts, lambda sid: [f]
        try:
            self.assertEqual(p.heard("talk"), {"base-1": 1798093800.0})
        finally:
            p.common.transcripts = real

    def test_html_files_come_from_what_claude_said_or_wrote(self):
        p = board.pages
        home, p.HOME = p.HOME, os.path.realpath(TMP)
        docs = os.path.join(p.HOME, "HTML View")
        os.makedirs(docs, exist_ok=True)
        for n in ("a.html", "b.html", "c.html", "d.html"):
            with open(os.path.join(docs, n), "w") as f:
                f.write(f"<title>Page {n}</title>")
        log = os.path.join(TMP, "t.jsonl")

        def line(kind, *blocks, **k):
            return json.dumps({"type": kind, "cwd": docs, "message": {"content": list(blocks)}, **k}) + "\n"
        text = lambda t: {"type": "text", "text": t}
        with open(log, "w") as f:
            f.write(line("assistant", text(f"Open `{docs}/a.html` and gone.html")) + "broken .html\n" + line("user", text(f"`{docs}/d.html`"))
                    + line("assistant", text(f"`{docs}/d.html`"), isSidechain=True)
                    + line("assistant", {"type": "tool_use", "name": "Write", "input": {"file_path": docs + "/b.html"}}))
        old, p.common.transcripts = p.common.transcripts, lambda sid: [log]
        try:
            self.assertEqual([h["title"] for h in p.latest("x")], ["Page b.html", "Page a.html"])
            with open(log, "a") as f:
                f.write(line("assistant", text("see c.html, and `/etc/passwd.html`")) + line("assistant", text("a.html"))[:-1])
            self.assertEqual([h["title"] for h in p.latest("x")], ["Page c.html", "Page b.html", "Page a.html"])
            self.assertEqual(p.resolve("HTML View/d.html", os.path.join(docs, "sub")), os.path.join(docs, "d.html"))
            self.assertIsNone(p.resolve("d.html", TMP))
            listed = p.latest("x")
            shown, board.CACHE["json"] = [], json.dumps({"sessions": [{"name": "Darzi", "html": listed}]})
            p.show = lambda path: shown.append(path) or True
            self.assertEqual(board.open_page({"session": "Darzi", "path": listed[0]["path"]})[0], 200)
            for bad in ({"session": "Darzi", "path": "/etc/passwd"}, {"session": "Base", "path": listed[0]["path"]}, {}):
                self.assertEqual(board.open_page(bad)[0], 404)
            self.assertEqual(shown, [listed[0]["path"]])
        finally:
            p.common.transcripts, p.HOME = old, home

    def test_failed_send_is_not_logged(self):
        def boom(*a):
            raise RuntimeError("no terminal")
        board.deliver = boom
        with self.assertRaises(RuntimeError):
            self.ask()
        self.assertEqual(board.answers(), {})

    def test_send_that_may_have_landed_is_not_called_unsent(self):
        def late(*a):
            raise send.MaybeSent
        board.deliver = late
        self.assertIn("may have been sent", self.ask()[1])
        self.assertEqual(board.answers(), {})

    def test_broken_row_is_reported_and_draft_12_is_not_draft_1(self):
        errors = []
        board.questions(STATE.replace("Do it?", "Do a | b?"), errors)
        self.assertEqual(len(errors), 1)
        self.assertEqual(board.draft_of({"Question": "Send draft 12?"}, {"1": "x"}), ("12", ""))
        self.assertEqual(board.drafts(STATE), {"1": HELLO})

    def test_suspended_or_background_claude_has_no_terminal(self):
        real, run = TTY_OF, send.subprocess.run
        try:
            for stat, want in (("S+", "/dev/ttys004"), ("T", None), ("S", None)):
                send.subprocess.run = lambda *a, stat=stat, **k: type("R", (), {"stdout": f"ttys004 {stat}\n"})
                self.assertEqual(real(1), want)
        finally:
            send.subprocess.run = run

    def test_control_characters_are_removed(self):
        self.assertEqual(send.clean("a\x1b[201~b\r\nc\x03"), "a [201~b\nc")

    def test_cleanup_progress_preview_and_no_double_start(self):
        c = board.cleanup
        c.SCRIPT, c.LOG = os.path.join(TMP, "clean.sh"), os.path.join(TMP, "clean.log")
        with open(c.LOG, "w") as f:
            f.write("old: deleted 99.00 GB  /old\n")
        with open(c.SCRIPT, "w") as f:
            f.write(f'#!/bin/bash\necho "args:$*" >> "{c.LOG}"; [ "$1" = "--tmp" ] && exit 0; echo "x -- package caches" >> "{c.LOG}"\n'
                    f'echo "x   [dry-run] 1.50 GB  /a  (npm)" >> "{c.LOG}"; echo "x   [dry-run] 1.47 GB  /X/code_sign_clone.a  (old Chrome clone)" >> "{c.LOG}"; echo "x -- repos under /d" >> "{c.LOG}"; sleep 0.5; [ -e "{TMP}/die" ] || echo "x === done: ok ===" >> "{c.LOG}"\n')
        os.chmod(c.SCRIPT, 0o755)
        self.assertEqual(c.start(True)[0], 200)
        self.assertEqual(c.start(False)[0], 409)
        for _ in range(100):
            s = c.status()
            if not s["running"]:
                break
            board.time.sleep(0.05)
        self.assertEqual((s["gb"], s["step"], s["error"], s["dry"]), (1.5, 6, "", True))
        self.assertEqual(s["copies"], 1)
        open(os.path.join(TMP, "die"), "w").close()
        self.assertEqual(c.start(True)[0], 200)
        while c.status()["running"]:
            board.time.sleep(0.05)
        self.assertIn("stopped before the end", c.status()["error"])
        c.chromes = lambda: 2
        self.assertEqual(c.start(False)[0], 409)
        with open(c.LOG) as f:
            self.assertEqual([l.strip() for l in f if l.startswith("args")], ["args:--tmp --dry-run", "args:--dry-run"] * 2)

    def test_refresh_button_sends_only_the_fixed_request(self):
        with open(os.path.join(TMP, board.PAGES["Darzi"]), "w") as f:
            f.write("<p>loop</p>")
        board.ASKED.clear()
        self.assertEqual(board.refresh_page({"session": "Darzi", "text": "rm -rf", "ask": "x"})[0], 200)
        tty, text = self.sent[0]
        self.assertEqual(tty, "/dev/ttys4")
        self.assertIn("Update your loop progress page now", text)
        self.assertNotIn("rm -rf", text)
        self.assertEqual(board.refresh_page({"session": "Darzi"})[0], 429)
        self.assertEqual(board.refresh_page({"session": "../x"})[0], 404)
        self.assertEqual(len(self.sent), 1)
        self.assertIn('sandbox="allow-scripts', board.loop_page("Darzi"))

    def test_http_needs_key_origin_and_host(self):
        srv = board.http.server.ThreadingHTTPServer(("127.0.0.1", 4399), board.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        body = json.dumps({"id": "1", "question": "Do it?", "recommended": "Yes, do it", "to": "Darzi", "answer": "ok"})
        good = {"Origin": "http://127.0.0.1:4399", "X-Key": board.KEY}

        def call(method, path, headers):
            c = http.client.HTTPConnection("127.0.0.1", 4399)
            c.request(method, path, body if method == "POST" else None, headers)
            return c.getresponse().status
        try:
            self.assertEqual(call("POST", "/answer", {**good, "X-Key": "x"}), 403)
            self.assertEqual(call("POST", "/clean", {**good, "X-Key": "x"}), 403)
            self.assertEqual(call("POST", "/answer", {**good, "Origin": "https://evil.example"}), 403)
            self.assertEqual(call("GET", "/", {"Host": "evil.example"}), 403)
            self.assertEqual(self.sent, [])
            with open(os.path.join(TMP, "darzi-loops-progress.html"), "w") as f:
                f.write("<p>loops</p>")
            c = http.client.HTTPConnection("127.0.0.1", 4399)
            c.request("GET", "/progress/Darzi")
            r = c.getresponse()
            self.assertEqual((r.status, r.read()), (200, b"<p>loops</p>"))
            self.assertNotIn("allow-same-origin", r.getheader("Content-Security-Policy"))
            for other in ("/progress/Base", "/progress/..%2Fkey", "/progress/"):
                self.assertEqual(call("GET", other, {}), 404)
            self.assertEqual(call("POST", "/answer", good), 200)
            self.assertEqual(len(self.sent), 1)
        finally:
            srv.shutdown()
            srv.server_close()


class ClosedWindow(unittest.TestCase):
    """A message for a session whose window is closed opens the window, then sends."""
    def setUp(self):
        Board.setUp(self)
        self.base, self.opened = {}, []
        running = board.common.live_sessions
        board.common.live_sessions = lambda p: ({**running(p)[0], **self.base}, {}, [])
        def act(do, name):
            self.opened.append((do, name))
            self.base = {"id-Base": {"pid": 6, "status": "idle", "sessionId": "id-Base"}}
            return True, "opened"
        self.act, board.windows.act, board.READY_AFTER = board.windows.act, act, 0
        board.deliver = lambda tty, text: (self.sent.append((tty, text)), write("id-Base", typed(text)))

    def tearDown(self):
        board.windows.act = self.act

    def test_opens_then_sends(self):
        code, text = board.message({"to": "Base", "text": "do this"})
        self.assertEqual((code, self.opened, self.sent[0][0]), (200, [("open", "Base")], "/dev/ttys6"), text)

    def orchestrator_closed(self, ids=("id-Orch",)):
        meta = os.path.join(TMP, "meta.json")
        with open(meta, "w") as f:
            json.dump({i: {"name": "Orchestrator"} for i in ids}, f)
        old, board.windows.META = board.windows.META, meta
        self.addCleanup(setattr, board.windows, "META", old)

        def act(do, name):
            self.opened.append((do, name))
            self.base = {"id-Orch": {"pid": 7, "status": "idle", "sessionId": "id-Orch", "cwd": board.REPO}}
            return True, "opened"
        board.windows.act = act
        board.deliver = lambda tty, text: (self.sent.append((tty, text)), write("id-Orch", typed(text)))

    def test_orchestrator_opens_then_sends(self):
        self.orchestrator_closed()
        code, text = board.message({"to": "Orchestrator", "text": "do this"})
        self.assertEqual((code, self.opened, [t for t, _ in self.sent]), (200, [("open", "Orchestrator")], ["/dev/ttys7"]), text)

    def test_open_orchestrator_is_not_opened_again(self):
        self.orchestrator_closed()
        board.windows.act("open", "Orchestrator")
        self.opened.clear()
        code, text = board.message({"to": "Orchestrator", "text": "do this"})
        self.assertEqual((code, self.opened, len(self.sent)), (200, [], 1), text)

    def test_two_orchestrators_open_nothing(self):
        self.orchestrator_closed()
        self.base = {i: {"pid": 7, "status": "idle", "sessionId": i, "cwd": board.REPO} for i in ("a", "b")}
        code, text = board.message({"to": "Orchestrator", "text": "do this"})
        self.assertEqual((code, self.opened, self.sent), (409, [], []), text)

    def test_another_session_in_the_folder_gets_nothing(self):
        self.orchestrator_closed()
        self.base = {"other": {"pid": 8, "status": "idle", "sessionId": "other", "cwd": board.REPO}}
        code, text = board.message({"to": "Orchestrator", "text": "yes, do it"})
        self.assertEqual((code, self.opened, self.sent), (409, [], []), text)

    def test_open_orchestrator_gets_it_beside_another_session(self):
        self.orchestrator_closed()
        self.base = {i: {"pid": n, "status": "idle", "sessionId": i, "cwd": board.REPO} for i, n in (("other", 8), ("id-Orch", 7))}
        code, text = board.message({"to": "Orchestrator", "text": "do this"})
        self.assertEqual((code, [t for t, _ in self.sent]), (200, ["/dev/ttys7"]), text)

    def test_two_sessions_with_the_name_say_why(self):
        self.orchestrator_closed(("a", "b"))
        board.windows.act = self.act
        code, text = board.message({"to": "Orchestrator", "text": "do this"})
        self.assertEqual((code, self.sent), (409, []))
        self.assertIn("no single session named Orchestrator", text)
        self.assertFalse(next(r for r in board.sessions() if r["name"] == "Orchestrator")["live"])

    def test_dialog_after_opening_gets_no_text(self):
        self.orchestrator_closed()
        opening = board.windows.act

        def act(do, name):
            done = opening(do, name)
            self.base["id-Orch"]["status"] = "waiting"
            return done
        board.windows.act, wait, board.OPEN_WAIT = act, board.OPEN_WAIT, 0.2
        self.addCleanup(setattr, board, "OPEN_WAIT", wait)
        code, text = board.message({"to": "Orchestrator", "text": "do this"})
        self.assertEqual((code, self.sent), (409, []))
        self.assertIn("dialog open", text)

    def test_closed_orchestrator_stays_on_the_page(self):
        self.orchestrator_closed()
        row = next(r for r in board.sessions() if r["name"] == "Orchestrator")
        self.assertFalse(row["live"])

    def test_short_name_opens_the_team_session(self):
        board.windows.act = lambda do, name: (self.opened.append((do, name)), (False, "no"))[1]
        running = board.common.live_sessions
        board.common.live_sessions = lambda p: ({k: v for k, v in running(p)[0].items() if k != "id-Eshopbox Inventory"}, {}, [])
        board.reach("Inventory")
        self.assertEqual(self.opened, [("open", "Eshopbox Inventory")])

    def test_answer_is_dropped_if_the_question_changes_while_the_window_opens(self):
        opening = board.windows.act

        def act(do, name):
            with open(os.path.join(TMP, "state.md"), "w") as f:
                f.write(STATE.replace("Do it?", "Do it now?"))
            return opening(do, name)
        board.windows.act = act
        with open(os.path.join(TMP, "state.md"), "w") as f:
            f.write(STATE.replace("| Yes, do it | Darzi |", "| Yes, do it | Base |"))
        code, text = board.answer({"id": "1", "question": "Do it?", "recommended": "Yes, do it", "to": "Base", "answer": "yes"})
        self.assertEqual((code, self.sent), (409, []), text)

    def test_says_why_when_it_cannot_open(self):
        board.windows.act = lambda do, name: (False, "Base: the session manager did not do it")
        code, text = board.message({"to": "Base", "text": "do this"})
        self.assertEqual((code, self.sent), (409, []))
        self.assertIn("session manager", text)


if __name__ == "__main__":
    unittest.main()
