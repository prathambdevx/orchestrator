import importlib.util
import os
import unittest

spec = importlib.util.spec_from_file_location("rh", os.path.join(os.path.dirname(__file__), "..", "hooks", "route-heavy.py"))
rh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rh)
rh.MODE_FILE = "/nonexistent"  # not this Mac's test-where setting
BASE = os.path.expanduser("~/Desktop/Repos/companyOS-base")


@unittest.skipUnless(os.path.isdir(BASE), "Base checkout not on this machine")
class Decide(unittest.TestCase):
    def test_full_suite_in_base(self):
        new = rh.decide("ALLOW_FULL_SUITE=1 BUNDLE_DIR=bundles/test bun test 2>&1 | tail -40", BASE)
        self.assertTrue(new.startswith(f"cd {BASE} && {rh.RT} --timeout"))
        self.assertNotIn("--fallback-local", new)  # no surprise Mac run when the server is down (Base 26/12)
        self.assertTrue(new.endswith(" 2>&1 | tail -40"))
        self.assertIn("ALLOW_FULL_SUITE=1 BUNDLE_DIR=bundles/test bun test'", new)

    def test_leading_cd_and_local_redirect(self):
        new = rh.decide(f"cd {BASE} && ALLOW_FULL_SUITE=1 bun test > /tmp/full.log 2>&1", "/")
        self.assertTrue(new.startswith(f"cd {BASE} && "))
        self.assertTrue(new.endswith(" > /tmp/full.log 2>&1"))

    def test_full_suite_is_sharded_on_server(self):
        new = rh.decide("ALLOW_FULL_SUITE=1 BUNDLE_DIR=bundles/test bun test", BASE)
        self.assertIn("--shard 8 ", new)
        self.assertIn("--setup ", new)

    def test_mac_mode(self):
        import tempfile
        f = tempfile.NamedTemporaryFile("w", delete=False)
        f.write("mac\n"); f.close()
        old, rh.MODE_FILE = rh.MODE_FILE, f.name
        try:
            new = rh.decide("ALLOW_FULL_SUITE=1 BUNDLE_DIR=bundles/test bun test 2>&1 | tail -5", BASE)
            self.assertIn("shard_test.py' -j 2 -- ", new.replace('shard_test.py -j', "shard_test.py' -j"))
            self.assertNotIn(".local/bin/remote-test", new)
            self.assertTrue(new.endswith(" 2>&1 | tail -5"))
            self.assertIsNone(rh.decide("bun test src/core", BASE))  # groups run as typed in Mac mode
            self.assertFalse(rh.goes_to_server("ALLOW_FULL_SUITE=1 bun test", BASE))
        finally:
            rh.MODE_FILE = old
            os.unlink(f.name)

    def test_more_heavy_runs(self):
        for cmd in ("BUNDLE_DIR=bundles/test bun test src/core/a.test.ts src/core/b.test.ts src/slack/c.test.ts",
                    "bun test src/core 2>&1 | tail -20"):
            self.assertIsNotNone(rh.decide(cmd, BASE), cmd)

    def test_left_alone(self):
        for cmd, cwd in [
            ("bun test src/a.test.ts", BASE),                               # one file: faster on the Mac
            ("bun test src/a.test.ts src/b.test.ts", BASE),                 # two files
            ("bun test", BASE),                                             # plain: Base's own guard
            ("bun scripts/shadow-waiting.ts all --root . --out x.json", BASE),  # output needed on the Mac
            ("bun build server.ts --outdir dist", BASE),                    # output needed on the Mac
            ("npm run lint", BASE), ("npm run typecheck", BASE),             # need git history
            ("BUNDLE_DIR=bundles/test bun test src/x.test.ts src/core/no-company-data.test.ts src/slack/mentions.test.ts src/plugins/boot.test.ts", BASE),
            ("bun test scripts/gates", BASE),                               # repo-wide checks stay on the Mac
            ("ALLOW_FULL_SUITE=1 bun test", "/tmp"),                        # not Base
            ("ALLOW_FULL_SUITE=1 bun test; rm -rf x", BASE),                # chained
            ("ALLOW_FULL_SUITE=1 bun test && git push", BASE),              # chained
            ("REMOTE_TEST=0 ALLOW_FULL_SUITE=1 bun test", BASE),            # opt out
            ("ALLOW_FULL_SUITE=1 $(echo bun) test", BASE),                  # no plain bun test
            ("ALLOW_FULL_SUITE=1 bun test 2>&1 | tail -5 & rm -rf ~/x", BASE),  # background + second command
            ("ALLOW_FULL_SUITE=1 bun test | sh", BASE),                     # pipe into a shell
            ('ALLOW_FULL_SUITE=1 bun test -t "a | b"', BASE),               # quotes: not rewritten
        ]:
            self.assertIsNone(rh.decide(cmd, cwd), cmd)


if __name__ == "__main__":
    unittest.main()
