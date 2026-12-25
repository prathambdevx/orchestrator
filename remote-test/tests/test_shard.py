import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SHARD = os.path.join(os.path.dirname(__file__), "..", "shard_test.py")


@unittest.skipUnless(shutil.which("bun"), "bun not installed")
class Shard(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        for i in range(5):
            open(os.path.join(self.d, f"t{i}.test.ts"), "w").write(
                f'import {{ test, expect }} from "bun:test"; test("t{i}", () => expect(process.env.MARK).toBe("x"));')

    def run_shard(self, cmd, j=3):
        return subprocess.run([sys.executable, SHARD, "-j", str(j), "--", cmd], cwd=self.d, capture_output=True, text=True, timeout=120)

    def test_all_pass_and_env_reaches_every_group(self):
        p = self.run_shard("MARK=x bun test")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn(" 5 pass", p.stdout)
        self.assertIn(" 0 fail", p.stdout)

    def test_one_failure_fails_the_run(self):
        open(os.path.join(self.d, "bad.test.ts"), "w").write('import { test, expect } from "bun:test"; test("bad", () => expect(1).toBe(2));')
        p = self.run_shard("MARK=x bun test")
        self.assertEqual(p.returncode, 1)
        self.assertIn(" 1 fail", p.stdout)
        self.assertIn("(fail) bad", p.stdout)


class Split(unittest.TestCase):
    def test_timing_files_alone_and_port_pair_together(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("shard", SHARD); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        d = tempfile.mkdtemp(); old = os.getcwd(); os.chdir(d)
        try:
            os.makedirs("src/core"); os.makedirs("src/plugins/github")
            for f, body in {"src/core/required-secrets.test.ts": "a", "src/plugins/github/sandbox-probes.test.ts": "b",
                            "src/core/fast.test.ts": "expect(Date.now() - t0).toBeLessThan(500);", "src/core/x.test.ts": "x" * 5000,
                            "src/core/y.test.ts": "y" * 4000}.items():
                open(f, "w").write(body)
            groups, tail = m.split(m.find_tests(["."]), 4)
            self.assertEqual(tail, ["./src/core/fast.test.ts"])
            pair = [g for g in groups if "./src/core/required-secrets.test.ts" in g][0]
            self.assertIn("./src/plugins/github/sandbox-probes.test.ts", pair)
        finally:
            os.chdir(old)


if __name__ == "__main__":
    unittest.main()
