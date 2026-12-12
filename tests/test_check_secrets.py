"""Tests for .agents/scripts/check_secrets.py. Each test builds a throw-away git repo."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, ".agents", "scripts", "check_secrets.py")
IGNORE = ".agents/.secrets/*\n!.agents/.secrets/README.md\n!.agents/.secrets/.env.example\n"


@unittest.skipUnless(shutil.which("git"), "git not available")
class CheckSecretsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = self._tmp.name
        self.addCleanup(self._tmp.cleanup)
        self.git("init", "-q")
        self.put(".gitignore", IGNORE)
        self.put("README.md", "hello\n")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True)

    def put(self, rel, text):
        p = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    def check(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], cwd=self.repo, capture_output=True, text=True)

    def test_clean_repo_passes(self):
        self.git("add", "-A")
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_ignored_env_file_is_never_scanned_or_tracked(self):
        self.put(".agents/.secrets/.env", "SOME_API_KEY=" + "x" * 40 + "\n")
        self.git("add", "-A")
        self.assertEqual(self.check().returncode, 0)
        self.assertNotIn(".agents/.secrets/.env", self.git("ls-files").stdout.split("\n"))

    def test_missing_ignore_rule_fails(self):
        self.put(".gitignore", "*.pyc\n")
        self.git("add", "-A")
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("NOT git-ignored", r.stderr)

    def test_force_added_secrets_file_fails_without_printing_the_value(self):
        secret = "s3cr3t" + "Z" * 30
        self.put(".agents/.secrets/.env", "MY_SERVICE_TOKEN=" + secret + "\n")
        self.git("add", "-f", ".agents/.secrets/.env")
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn(".agents/.secrets/.env", r.stderr)
        self.assertNotIn(secret, r.stdout + r.stderr)
        self.assertEqual(self.check("--staged").returncode, 1)

    def test_provider_key_in_staged_file_fails_without_printing_it(self):
        token = "ghp_" + "a" * 36
        self.put("notes.txt", "my token is " + token + "\n")
        self.git("add", "-A")
        for args in ((), ("--staged",)):
            r = self.check(*args)
            self.assertEqual(r.returncode, 1, args)
            self.assertIn("GitHub token", r.stderr)
            self.assertNotIn(token, r.stdout + r.stderr)

    def test_private_key_and_other_provider_keys_are_caught(self):
        self.put("a.pem", "-----BEGIN " + "PRIVATE KEY-----\nabc\n")
        self.put("b.txt", "k = sk-ant-" + "q" * 30 + "\n")
        self.git("add", "-A")
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("private key block", r.stderr)
        self.assertIn("Anthropic key", r.stderr)

    def test_non_ascii_file_names_are_scanned(self):
        self.put("caf\u00e9.txt", "ghp_" + "a" * 36 + "\n")
        self.git("add", "-A")
        for args in ((), ("--staged",)):
            self.assertEqual(self.check(*args).returncode, 1, args)

    def test_file_names_that_are_not_utf8_are_scanned(self):
        try:
            with open(os.path.join(os.fsencode(self.repo), b"bad\xff.txt"), "wb") as f:
                f.write(b"ghp_" + b"a" * 36 + b"\n")
        except (OSError, ValueError):
            self.skipTest("this file system needs UTF-8 names")
        self.git("add", "-A")
        self.assertEqual(self.check().returncode, 1)

    def test_not_a_git_repo_is_a_noop(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, SCRIPT], cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0)

    def test_this_repo_passes(self):
        r = subprocess.run([sys.executable, SCRIPT], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
