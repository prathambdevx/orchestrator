"""Run: python3 board/test_board.py. Uses a temp folder and a fake sender: nothing reaches a real session."""
import http.client, json, os, sys, tempfile, threading, unittest

TMP = tempfile.mkdtemp()
os.environ.update(BOARD_ROOT=TMP, BOARD_LOG=os.path.join(TMP, "answers.jsonl"), BOARD_PORT="4399", BOARD_KEY=os.path.join(TMP, "key"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board, send

STATE = """## Questions held for Pratham

| # | Short name | Session | Question | Recommended | Yes in | Blocks |
|---|---|---|---|---|---|---|
| 1 | One | Darzi | Do it? | Yes, do it | Darzi | nothing |
| 2 | Two | Inventory | Send draft 1 (below)? | Yes | Inventory | nothing |

### Draft 1, to a person (NOT sent)

> hello there

## Decisions log
"""


class Board(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(TMP, "state.md"), "w") as f:
            f.write(STATE)
        if os.path.exists(board.LOG):
            os.remove(board.LOG)
        self.sent, self.status = [], "idle"
        ids = {s["name"]: s["sessionId"] for s in board.common.config()["sessions"]}
        board.deliver = lambda tty, text: self.sent.append((tty, text))
        board.send.tty_of = lambda pid: f"/dev/ttys{pid}"
        board.common.processes = lambda: {}
        board.common.live_sessions = lambda p: ({ids["Darzi"]: {"pid": 4, "status": self.status, "sessionId": ids["Darzi"]},
                                                 ids["Eshopbox Inventory"]: {"pid": 5, "status": "busy", "sessionId": ids["Eshopbox Inventory"]}}, {}, [])
        board.collect = lambda: {}

    def ask(self, **k):
        return board.answer({"id": "1", "question": "Do it?", "recommended": "Yes, do it", "answer": "yes", **k})

    def test_yes_reaches_the_right_terminal_and_is_logged(self):
        self.assertEqual(self.ask(yes=True)[0], 200)
        tty, text = self.sent[0]
        self.assertEqual(tty, "/dev/ttys4")
        self.assertIn("Recommendation: Yes, do it", text)
        self.assertTrue(text.endswith("My answer: yes"))
        self.assertEqual(board.answers()["Do it?"]["answer"], "yes")

    def test_yes_to_a_draft_carries_the_exact_text(self):
        self.assertEqual(self.ask(id="2", question="Send draft 1 (below)?", recommended="Yes", yes=True)[0], 200)
        self.assertEqual(self.sent[0][0], "/dev/ttys5")
        self.assertIn("> hello there", self.sent[0][1])

    def test_changed_question_or_recommendation_is_refused(self):
        self.assertEqual(self.ask(question="Do something else?")[0], 409)
        self.assertEqual(self.ask(recommended="No", yes=True)[0], 409)
        self.assertEqual(self.sent, [])

    def test_open_dialog_empty_answer_and_stopped_session_are_refused(self):
        self.status = "waiting"
        self.assertEqual(self.ask()[0], 409)
        self.assertEqual(self.ask(answer=" \n ")[0], 400)
        board.common.live_sessions = lambda p: ({}, {}, [])
        self.assertEqual(self.ask()[0], 409)
        self.assertEqual(self.sent, [])

    def test_failed_send_is_not_logged(self):
        def boom(*a):
            raise RuntimeError("no terminal")
        board.deliver = boom
        with self.assertRaises(RuntimeError):
            self.ask()
        self.assertEqual(board.answers(), {})

    def test_control_characters_are_removed(self):
        self.assertEqual(send.clean("a\x1b[201~b\r\nc\x03"), "a [201~b\nc")

    def test_cleanup_progress_preview_and_no_double_start(self):
        c = board.cleanup
        c.SCRIPT, c.LOG = os.path.join(TMP, "clean.sh"), os.path.join(TMP, "clean.log")
        with open(c.LOG, "w") as f:
            f.write("old: deleted 99.00 GB  /old\n")
        with open(c.SCRIPT, "w") as f:
            f.write(f'echo "args:$*" >> "{c.LOG}"; [ "$1" = "--tmp" ] && exit 0; echo "x -- package caches" >> "{c.LOG}"\n'
                    f'echo "x   [dry-run] 1.50 GB  /a  (npm)" >> "{c.LOG}"; echo "x   [dry-run] 1.47 GB  /X/code_sign_clone.a  (old Chrome clone)" >> "{c.LOG}"; echo "x -- repos under /d" >> "{c.LOG}"; sleep 0.5\n')
        self.assertEqual(c.start(True)[0], 200)
        self.assertEqual(c.start(False)[0], 409)
        for _ in range(100):
            s = c.status()
            if not s["running"]:
                break
            board.time.sleep(0.05)
        self.assertEqual((s["gb"], s["step"], s["error"], s["dry"]), (1.5, 6, "", True))
        self.assertEqual(s["copies"], 1)
        c.chromes = lambda: 2
        self.assertEqual(c.start(False)[0], 409)
        with open(c.LOG) as f:
            self.assertEqual([l.strip() for l in f if l.startswith("args")], ["args:--tmp --dry-run", "args:--dry-run"])

    def test_http_needs_key_origin_and_host(self):
        srv = board.http.server.ThreadingHTTPServer(("127.0.0.1", 4399), board.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        body = json.dumps({"id": "1", "question": "Do it?", "answer": "ok"})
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
            self.assertEqual(call("POST", "/answer", good), 200)
            self.assertEqual(len(self.sent), 1)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
