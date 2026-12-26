"""Run: python3 board/test_landing.py. A page text that goes to a subagent's view is never shown or logged as delivered.
Fake transcripts only (shapes from real ones of 24-26/12): nothing is typed anywhere."""
import json, os, re, shutil, unittest
import test_board as base
import board, close_question, landing

DARZI, AGENT = "id-Darzi", "a323c18574aec03a1"
HUMAN = {"kind": "human"}


def queued(text):
    """A busy main session: the text is queued at once."""
    return {"type": "queue-operation", "operation": "enqueue", "content": text}


def agent_now(text):
    return {"type": "user", "agentId": AGENT, "isMeta": True, "origin": HUMAN, "message": {"role": "user", "content": "The user sent a new message while you were working:\n" + text}}


def agent_later(text):
    """A busy agent writes nothing until its running tool ends."""
    return {"type": "attachment", "agentId": AGENT, "attachment": {"type": "queued_command", "prompt": text, "origin": HUMAN, "humanTurn": True}}


class Landing(base.Board):
    def setUp(self):
        super().setUp()
        shutil.rmtree(os.path.join(base.TMP, "projects"), ignore_errors=True)
        if os.path.exists(board.MESSAGES):
            os.remove(board.MESSAGES)
        board.PENDING.clear()
        landing.WAIT = 0.3
        base.write(DARZI, {"type": "user", "origin": HUMAN, "message": {"role": "user", "content": "older"}})
        base.write(DARZI, {"type": "assistant", "message": {"content": []}}, AGENT)
        with open(os.path.join(base.TMP, "projects", "-repo", DARZI, "subagents", f"agent-{AGENT}.meta.json"), "w") as f:
            json.dump({"agentType": "executor", "description": "Fix the thing", "finished": False}, f)

    def lands(self, *records):
        """The fake window: writes these (record maker, agent) pairs when a text is typed."""
        def deliver(tty, text):
            self.sent.append((tty, text))
            for make, agent in records:
                base.write(DARZI, make(text), agent)
        board.deliver = deliver

    def rows(self, path):
        with open(path) as f:
            return [json.loads(l) for l in f]

    def say(self, text="yes to all"):
        return board.message({"to": "Darzi", "text": text})

    def test_idle_and_busy_main_session_count_as_sent(self):
        for make in (base.typed, queued, lambda t: {**base.typed(t), "message": {"content": [{"type": "text", "text": t}, {"type": "image"}]}},
                     lambda t: base.typed(f'\n\n<pasted_content id="4d92">\n{t}\n</pasted_content>')):
            self.lands((make, None))
            self.assertEqual(self.say(), (200, "Sent to Darzi"))
        self.assertEqual({r["landed"] for r in self.rows(board.MESSAGES)}, {"main"})
        self.assertEqual(board.lost(), [])

    def test_text_in_an_agent_view_is_reported_and_marked(self):
        self.lands((agent_now, AGENT))
        code, text = self.say()
        self.assertEqual(code, 409)
        self.assertIn('It went to the agent "Fix the thing", not to Darzi', text)
        self.assertIn('"main"', text)
        self.assertEqual([(r["landed"], r["agent"]) for r in self.rows(board.MESSAGES)], [("agent", "Fix the thing")])
        self.assertEqual([(l["kind"], l["key"]) for l in board.lost()], [("s", "Darzi")])
        self.lands((base.typed, None))
        self.say("again")
        self.assertEqual(board.lost(), [])

    def test_answer_that_went_to_an_agent_is_not_an_answer(self):
        self.lands((agent_now, AGENT))
        self.assertEqual(self.ask()[0], 409)
        self.assertEqual((board.answers(), close_question.answers()), ({}, []))
        with self.assertRaises(ValueError):
            close_question.close(base.STATE, 1, close_question.answers())
        self.assertEqual([(l["kind"], l["key"]) for l in board.lost()], [("q", "Do it?")])
        self.lands((base.typed, None))
        self.assertEqual(self.ask()[0], 200)
        self.assertEqual((board.answers()["Do it?"]["answer"], len(close_question.answers()), board.lost()), ("yes", 1, []))

    def test_busy_agent_is_not_confirmed_first_and_named_later(self):
        self.lands()
        code, text = self.ask()
        self.assertEqual(code, 409)
        self.assertIn("No sign that it reached Darzi", text)
        self.assertEqual((board.answers(), board.lost()[0]["key"]), ({}, "Do it?"))
        base.write(DARZI, agent_later(self.sent[0][1]), AGENT)
        self.assertIn("Fix the thing", board.lost()[0]["note"])
        self.assertEqual([r["landed"] for r in self.rows(board.LOG)], ["unknown", "agent"])
        self.assertEqual((board.answers(), close_question.answers(), board.PENDING), ({}, [], {}))

    def test_slow_main_session_counts_later(self):
        self.lands()
        self.ask()
        base.write(DARZI, queued(self.sent[0][1]))
        self.assertEqual(board.lost(), [])
        self.assertEqual((board.answers()["Do it?"]["answer"], len(close_question.answers())), ("yes", 1))

    def test_a_quote_of_the_text_is_not_a_landing(self):
        quotes = [lambda t: {"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}},
                  lambda t: {"type": "user", "message": {"content": [{"type": "tool_result", "content": t}]}},
                  lambda t: queued("<task-notification>\n<result>" + t), lambda t: queued('<cross-session-message from="x">\n' + t),
                  lambda t: {**base.typed(t), "origin": {"kind": "peer"}}, lambda t: {"type": "last-prompt", "lastPrompt": t},
                  lambda t: {"type": "queue-operation", "operation": "remove", "content": t}]
        self.lands(*[(q, None) for q in quotes], *[(q, AGENT) for q in quotes[:2]])
        self.assertIn("No sign", self.say()[1])

    def test_same_words_again_are_not_mixed_up(self):
        self.lands()
        self.say()
        first = self.sent[0][1]
        base.write(DARZI, agent_later(first), AGENT)
        self.lands((base.typed, None))
        self.assertEqual(self.say()[0], 200)
        board.lost()
        self.assertEqual([r["landed"] for r in self.rows(board.MESSAGES)], ["unknown", "main", "agent"])
        self.assertEqual(board.lost(), [])

    def test_text_tells_a_subagent_not_to_act(self):
        self.say()
        self.ask()
        for _, text in self.sent:
            self.assertRegex(text.split("\n")[1], r"^For the main Darzi session only \(page ref [0-9a-f]{8}\)\. If you are a subagent, do not act on it")
        self.assertEqual(len({re.search(r"page ref (\w+)", t)[1] for _, t in self.sent}), 2)

    def test_half_written_and_broken_lines_are_safe(self):
        path = os.path.join(base.TMP, "projects", "-repo", DARZI + ".jsonl")

        def deliver(tty, text):
            self.sent.append((tty, text))
            with open(path, "a") as f:
                f.write("{broken page ref\n" + json.dumps(base.typed(text))[:-5])
        board.deliver = deliver
        self.assertEqual(self.say()[0], 409)
        with open(path, "a") as f:
            f.write(json.dumps(base.typed(self.sent[0][1]))[-5:] + "\n")
        self.assertEqual(board.lost(), [])

    def test_old_log_lines_still_count(self):
        with open(board.LOG, "w") as f:
            f.write(json.dumps({"at": 1, "id": "1", "question": "Do it?", "answer": "ok", "to": "Darzi"}) + "\nbroken\n")
        self.assertEqual((board.answers()["Do it?"]["answer"], len(close_question.answers()), board.lost()), ("ok", 1, []))

    def test_page_shows_what_was_lost(self):
        page = board.build_page()
        self.assertIn("D.lost", page)
        self.assertIn("Not delivered", page)


for name in [n for n in dir(base.Board) if n.startswith("test_")]:
    setattr(Landing, name, None)  # only the setup is shared

if __name__ == "__main__":
    unittest.main()
