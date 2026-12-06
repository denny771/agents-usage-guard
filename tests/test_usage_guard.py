"""Stdlib-only tests. Run: python -m unittest discover -s tests -v
Every test uses a throw-away HOME, so your real ~/.claude is never read or changed."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
sys.path.insert(0, SRC)
import get_usage  # noqa: E402


def iso_in(**kw):
    return (datetime.now(timezone.utc) + timedelta(**kw)).isoformat()


def usage(five, seven):
    return json.dumps({"five_hour_pct": five, "seven_day_pct": seven,
                       "five_hour_resets_at": iso_in(hours=2), "seven_day_resets_at": iso_in(days=3)})


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = self._tmp.name
        self.gdir = os.path.join(self.home, ".claude", "usage-guard")
        os.makedirs(self.gdir)

    def tearDown(self):
        self._tmp.cleanup()

    def env(self, fake=None, **extra):
        e = {k: v for k, v in os.environ.items()
             if k not in ("USAGE_GUARD_FAKE", "CLAUDE_GUARD_OFF", "CLAUDE_CODE_OAUTH_TOKEN")}
        e.update(HOME=self.home, USERPROFILE=self.home, **extra)
        if fake is not None:
            e["USAGE_GUARD_FAKE"] = fake
        return e

    def guard(self, mode, payload, fake=None, stdin=None, **extra):
        p = subprocess.run([sys.executable, os.path.join(SRC, "guard.py"), mode],
                           input=stdin if stdin is not None else json.dumps(payload),
                           capture_output=True, text=True, env=self.env(fake, **extra), timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else None


class GuardTests(Base):
    TOOL = {"tool_name": "Bash", "tool_input": {"command": "ls"}}

    def test_high_blocks_prompt_with_percent_reset_and_reason(self):
        out = self.guard("prompt", {"prompt": "x"}, usage(91, 40))
        self.assertEqual(out["decision"], "block")
        r = out["reason"]
        self.assertIn("91%", r)
        self.assertIn("resets", r)
        self.assertIn("save your remaining quota for claude.ai chats", r)

    def test_weekly_cap_blocks(self):
        self.assertEqual(self.guard("prompt", {}, usage(10, 86))["decision"], "block")

    def test_just_under_limits_allows(self):
        self.assertIsNone(self.guard("pretool", self.TOOL, usage(59, 59)))
        out = self.guard("pretool", self.TOOL, usage(79, 84))
        self.assertIsNone(out)  # warn level: silent on non-agent tools

    def test_high_denies_tool_midtask_and_stops(self):
        out = self.guard("pretool", self.TOOL, usage(95, 10))
        self.assertFalse(out["continue"])
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("95%", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_warn_level_notes(self):
        out = self.guard("prompt", {}, usage(65, 10))
        self.assertIn("subagent", out["hookSpecificOutput"]["additionalContext"])
        self.assertIn("systemMessage", out)
        out = self.guard("pretool", {"tool_name": "Agent"}, usage(65, 10))
        self.assertIn("additionalContext", out["hookSpecificOutput"])

    def test_unknown_allows_everything(self):
        self.assertIsNone(self.guard("prompt", {}, "unknown"))
        self.assertIsNone(self.guard("pretool", self.TOOL, "unknown"))
        self.assertIsNone(self.guard("pretool", self.TOOL))  # no data at all in a clean HOME

    def test_env_override(self):
        self.assertIsNone(self.guard("pretool", self.TOOL, usage(99, 99), CLAUDE_GUARD_OFF="1"))

    def test_file_override(self):
        open(os.path.join(self.gdir, "override"), "w").close()
        self.assertIsNone(self.guard("prompt", {}, usage(99, 99)))
        self.assertIsNone(self.guard("pretool", self.TOOL, usage(99, 99)))

    def test_garbage_never_crashes(self):
        self.assertIsNone(self.guard("pretool", None, "{broken", stdin="not json"))

    def test_custom_thresholds_from_config(self):
        with open(os.path.join(self.gdir, "config.json"), "w") as f:
            json.dump({"stop_five_hour_pct": 50}, f)
        # real (non-fake) path reads config; use statusline snapshot as the data source
        now = time.time()
        with open(os.path.join(self.gdir, "statusline_snapshot.json"), "w") as f:
            json.dump({"saved_at": now, "rate_limits": {
                "five_hour": {"used_percentage": 55, "resets_at": now + 3600}}}, f)
        self.assertEqual(self.guard("prompt", {})["decision"], "block")


class UsageParsingTests(unittest.TestCase):
    NOW = 1_800_000_000.0

    def api(self, five_reset, seven_reset):
        return {"five_hour": {"utilization": 90, "utilization_precise": 90.4, "resets_at": five_reset},
                "seven_day": {"utilization": 52, "resets_at": seven_reset}}

    def test_parses_real_api_shape(self):
        fut = datetime.fromtimestamp(self.NOW + 3600, timezone.utc).isoformat()
        u = get_usage.from_api_shape(self.api(fut, fut), "t", self.NOW)
        self.assertEqual((u["five_hour_pct"], u["seven_day_pct"]), (90.4, 52.0))

    def test_expired_window_is_unknown_not_zero(self):
        past = datetime.fromtimestamp(self.NOW - 60, timezone.utc).isoformat()
        fut = datetime.fromtimestamp(self.NOW + 60, timezone.utc).isoformat()
        u = get_usage.from_api_shape(self.api(past, fut), "t", self.NOW)
        self.assertIsNone(u["five_hour_pct"])
        self.assertEqual(u["seven_day_pct"], 52.0)

    def test_stale_reading_without_reset_is_unknown(self):
        self.assertIsNone(get_usage.build(90, None, 90, None, "t", self.NOW, fresh=False))

    def test_old_reading_with_open_window_is_kept(self):
        fut = datetime.fromtimestamp(self.NOW + 60, timezone.utc).isoformat()
        u = get_usage.build(90, fut, None, None, "t", self.NOW, fresh=False)
        self.assertEqual(u["five_hour_pct"], 90.0)

    def test_epoch_and_iso_resets(self):
        self.assertEqual(get_usage.to_epoch(1234), 1234.0)
        self.assertEqual(get_usage.to_epoch("1970-01-01T00:20:34+00:00"), 1234.0)
        self.assertIsNone(get_usage.to_epoch("nonsense"))


class InstallerTests(Base):
    def run_install(self, *args):
        return subprocess.run([sys.executable, os.path.join(ROOT, "install.py"), *args],
                              capture_output=True, text=True, env=self.env(), timeout=60)

    def settings(self):
        with open(os.path.join(self.home, ".claude", "settings.json"), encoding="utf-8") as f:
            return json.load(f)

    def write_settings(self, d):
        with open(os.path.join(self.home, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            json.dump(d, f)

    def test_install_keeps_other_settings_and_is_idempotent(self):
        other = {"command": "echo mine"}
        self.write_settings({"model": "opus", "hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}]}})
        for _ in range(2):
            self.assertEqual(self.run_install().returncode, 0)
        s = self.settings()
        self.assertEqual(s["model"], "opus")
        pre = s["hooks"]["PreToolUse"]
        self.assertEqual(len(pre), 2)  # user's hook + exactly one of ours
        self.assertTrue(any(h["command"] == "echo mine" for g in pre for h in g["hooks"]))
        ours = [g for g in pre if g.get("matcher") == "*"]
        self.assertEqual(len(ours), 1)
        self.assertEqual(len(s["hooks"]["UserPromptSubmit"]), 1)
        self.assertNotIn("statusLine", s)
        self.assertTrue(os.path.exists(os.path.join(self.home, ".claude", "settings.json.bak-usage-guard")))

    def test_installed_hook_command_actually_runs(self):
        self.run_install()
        cmd = self.settings()["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        p = subprocess.run(cmd, shell=True, input=json.dumps({"tool_name": "Bash"}),
                           capture_output=True, text=True,
                           env=self.env(usage(95, 10)), timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_statusline_not_overwritten(self):
        self.write_settings({"statusLine": {"type": "command", "command": "mine"}})
        self.run_install("--statusline")
        self.assertEqual(self.settings()["statusLine"]["command"], "mine")

    def test_statusline_added_when_free(self):
        self.run_install("--statusline")
        self.assertIn("statusline.py", self.settings()["statusLine"]["command"])

    def test_uninstall_removes_only_ours(self):
        self.write_settings({"model": "opus", "hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}]}})
        self.run_install("--statusline")
        self.run_install("--uninstall", "--purge")
        s = self.settings()
        self.assertEqual(s["model"], "opus")
        self.assertEqual(list(s["hooks"]), ["PreToolUse"])
        self.assertEqual(len(s["hooks"]["PreToolUse"]), 1)
        self.assertNotIn("statusLine", s)
        self.assertFalse(os.path.exists(self.gdir))

    def test_invalid_settings_json_is_left_alone(self):
        p = os.path.join(self.home, ".claude", "settings.json")
        with open(p, "w") as f:
            f.write("{ not json")
        self.assertEqual(self.run_install().returncode, 1)
        with open(p) as f:
            self.assertEqual(f.read(), "{ not json")

    def test_keeps_user_config_on_upgrade(self):
        with open(os.path.join(self.gdir, "config.json"), "w") as f:
            f.write('{"stop_five_hour_pct": 50}')
        self.run_install()
        with open(os.path.join(self.gdir, "config.json")) as f:
            self.assertEqual(json.load(f)["stop_five_hour_pct"], 50)


if __name__ == "__main__":
    unittest.main()
