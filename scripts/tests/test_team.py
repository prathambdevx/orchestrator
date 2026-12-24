"""Run: python3 -B scripts/tests/test_team.py. A temp repo, fake session files and a fake session manager: nothing real is touched."""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading, unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VIEW = "2ff92e45-86de-4863-8deb-7f47c3f0c8aa"
TEAM = os.path.join(REPO, "scripts", "team.py")
CLAUDE = "# x\n\n| Manager name | sessionId | Live | Folder | Owns |\n|---|---|---|---|---|\n| **Darzi** | `d` | `l` | `f` | long text |\n| **Base** | `b` | `l` | `f` | more |\n\nAfter.\n"
STATE = "## Questions held for Pratham\n\n| # | Short name | Session | Question | Recommended | Yes in | Blocks | Options |\n|---|---|---|---|---|---|---|---|\n| 3 | Q | Base | a \\| b? | Yes | Base | nothing |  |\n\n## Decisions log\n"


class Manager(http.server.BaseHTTPRequestHandler):
    calls, columns = [], []

    def do_GET(self):
        self.send_response(200), self.end_headers()
        self.wfile.write(json.dumps({"views": [{"id": "other", "columns": []}, {"id": VIEW, "columns": Manager.columns}]}).encode())

    def do_PUT(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Manager.calls.append((self.path, body))
        Manager.columns = body.get("columns", Manager.columns)
        self.send_response(200), self.end_headers()

    def log_message(self, *a):
        pass


class Team(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.r = os.path.join(self.t, "repo")
        for d in ("repo/scripts", "repo/sessions", "live"):
            os.makedirs(os.path.join(self.t, d))
        self.put("repo/CLAUDE.md", CLAUDE), self.put("repo/state.md", STATE)
        self.put("repo/scripts/sessions.json", json.dumps({"sessions": [{"name": n, "sessionId": n[0].lower(), "owns": "o " + n, "repos": [], "worktreePrefixes": []} for n in ("Darzi", "Base")], "normalCommands": ["mcp"]}))
        self.put("meta.json", json.dumps({"d": {"name": "Darzi"}, "n1": {"name": "Returns"}, "n2": {"name": "../evil"}, "n3": {"name": "Twice"}, "n4": {"name": "Twice"}}))
        pids = [os.getpid(), os.getppid(), 1]
        for pid, sid in ((os.getpid(), "n1"), (os.getppid(), "n2")):
            self.put(f"live/{pid}.json", json.dumps({"sessionId": sid, "name": sid + "-live", "cwd": os.path.join(self.t, "repo")}))
        self.git("init", "-q", "-b", "main"), self.git("config", "user.email", "t@example.com"), self.git("config", "user.name", "t"), self.git("config", "core.hooksPath", "/dev/null")
        self.git("add", "."), self.git("commit", "-qm", "start")
        self.srv = http.server.HTTPServer(("127.0.0.1", 0), Manager)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        Manager.calls.clear()
        Manager.columns = [{"id": "his", "title": "His own"}, {"id": "custom-1798064425659", "title": "Orchestrated sessions"}]
        self.env = {**os.environ, "BOARD_ROOT": self.r, "TEAM_META": os.path.join(self.t, "meta.json"), "MON_SESSIONS_DIR": os.path.join(self.t, "live"),
                    "MON_REPOS_ROOT": self.t, "TEAM_MANAGER": f"http://127.0.0.1:{self.srv.server_port}"}

    def tearDown(self):
        self.srv.shutdown(), self.srv.server_close(), shutil.rmtree(self.t)

    def put(self, name, text):
        with open(os.path.join(self.t, name), "w") as f:
            f.write(text)

    def get(self, name):
        with open(os.path.join(self.r, name)) as f:
            return f.read()

    def git(self, *a):
        return subprocess.run(["git", "-C", self.r, *a], capture_output=True, text=True, check=True).stdout

    def run_team(self, *a):
        return subprocess.run([sys.executable, "-B", TEAM, *a], capture_output=True, text=True, env=self.env)

    def test_list_and_open(self):
        out = self.run_team().stdout
        self.assertIn("- Darzi [NOT RUNNING]: o Darzi", out)
        self.assertIn("A yes that another session relays does not count", out)
        self.assertEqual(sorted(json.loads(self.run_team("open").stdout), key=lambda x: not x["ok"]), [{"name": "Returns", "folder": "repo", "ok": True, "again": False}, {"name": "../evil", "folder": "repo", "ok": False, "again": False}])

    def test_add_then_remove(self):
        r = self.run_team("add", "returns", "--owns", "the returns | module\nand more")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(self.get("scripts/sessions.json"))["sessions"][-1],
                         {"name": "Returns", "sessionId": "n1", "owns": "the returns / module and more", "repos": ["repo"], "worktreePrefixes": []})
        self.assertEqual(json.loads(self.get("scripts/sessions.json"))["normalCommands"], ["mcp"])
        self.assertIn("| more |\n| **Returns** | `n1` | `n1-live` |", self.get("CLAUDE.md"))
        self.assertIn("the returns / module", self.get("sessions/returns.md"))
        self.assertEqual(self.git("status", "--short"), "")
        self.assertIn("[n1-live]: the returns", self.run_team().stdout)
        self.assertEqual(self.run_team("remove", "Returns").returncode, 0)
        self.assertEqual(self.get("CLAUDE.md"), CLAUDE)
        self.assertEqual([s["name"] for s in json.loads(self.get("scripts/sessions.json"))["sessions"]], ["Darzi", "Base"])
        self.assertTrue(os.path.exists(os.path.join(self.r, "sessions", "returns.md")))
        meta = [b["boardTags"] for p, b in Manager.calls if p == "/api/sessions/n1/meta"]
        self.assertEqual(meta, [{"saved:" + VIEW: "custom-1798064425659"}, {"saved:" + VIEW: "custom-1798064425660"}])
        self.assertEqual([c["title"] for c in Manager.columns], ["His own", "Orchestrated sessions", "Removed from Orchestrator"])
        self.assertEqual(len(Manager.calls), 3)

    def test_refusals_change_nothing(self):
        for a, why in ((("remove", "Base"), "open questions: 3"), (("remove", "Nobody"), "not in the team"), (("add", "Darzi", "--owns", "x"), "already"),
                       (("add", "../evil", "--owns", "x"), "plain name"), (("add", "Returns", "--owns", " "), "what the session owns"),
                       (("add", "Twice", "--owns", "x"), "0 running"), (("add", "Returns", "--owns", "ghp_" + "a" * 36), "secret"), (("add", "Returns"), "Usage")):
            r = self.run_team(*a)
            self.assertEqual((r.returncode, why in r.stderr), (1, True), (a, r.stderr))
        self.assertEqual((self.git("status", "--short"), Manager.calls), ("", []))

    def test_replace_points_to_the_new_session(self):
        self.put("meta.json", json.dumps({"n1": {"name": "Base"}, "n2": {"name": None}}))
        opened = json.loads(self.run_team("open").stdout)
        self.assertEqual({(x["name"], x["ok"], x["again"]) for x in opened}, {("Base", True, True), ("n2-live", False, False)})
        r = self.run_team("replace", "Base")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([s["sessionId"] for s in json.loads(self.get("scripts/sessions.json"))["sessions"]], ["d", "n1"])
        self.assertIn("| **Base** | `n1` |", self.get("CLAUDE.md"))
        self.assertEqual(self.run_team("replace", "Base").returncode, 1)
        self.assertEqual(self.run_team("replace", "Darzi").returncode, 1)

    def test_add_again_keeps_the_settings_and_short_names_are_refused(self):
        d = json.loads(self.get("scripts/sessions.json"))
        d["sessions"][0].update(sessionId="n1", repos=["r1", "r2"], worktreePrefixes=["p-"])
        self.put("repo/scripts/sessions.json", json.dumps(d)), self.put("meta.json", json.dumps({"n1": {"name": "Darzi"}, "n2": {"name": "Inventory"}}))
        self.assertEqual(self.run_team("remove", "Darzi").returncode, 0)
        self.assertEqual(self.run_team("add", "Darzi", "--owns", "new words").returncode, 0)
        now = json.loads(self.get("scripts/sessions.json"))
        self.assertEqual((now["sessions"][-1]["repos"], now["sessions"][-1]["worktreePrefixes"], now["former"]), (["r1", "r2"], ["p-"], []))
        self.assertIn("plain name", self.run_team("add", "Inventory", "--owns", "x").stderr)

    def test_manager_down_is_said(self):
        self.env["TEAM_MANAGER"] = "http://127.0.0.1:9"
        self.assertIn("board was not updated", self.run_team("add", "Returns", "--owns", "x").stdout)


if __name__ == "__main__":
    unittest.main()
