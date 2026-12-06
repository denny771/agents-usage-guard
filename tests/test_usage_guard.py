"""Stdlib-only tests. Run: python -I -m unittest discover -s tests -v

Every test runs in a throw-away HOME and also redirects LOCALAPPDATA, APPDATA and XDG_CONFIG_HOME, so the
real ~/.claude, ~/.claude.json and the desktop app's usage cache on the machine running the tests are
never read or changed."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
AUG = os.path.join(SRC, "aug.py")
sys.path.insert(0, SRC)

from agents_usage_guard import core  # noqa: E402
from agents_usage_guard.providers import claude as provider  # noqa: E402

BASH = shutil.which("bash")


def iso_in(**kw):
    return (datetime.now(timezone.utc) + timedelta(**kw)).isoformat()


def fake(five, seven):
    return json.dumps({"five_hour_pct": five, "seven_day_pct": seven,
                       "five_hour_resets_at": iso_in(hours=2), "seven_day_resets_at": iso_in(days=3)})


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        h = self.home = self._tmp.name
        self.state = os.path.join(h, ".agents-usage-guard")
        self.legacy = os.path.join(h, ".claude", "usage-guard")
        self.settings_path = os.path.join(h, ".claude", "settings.json")
        os.makedirs(os.path.join(h, ".claude"))
        patcher = mock.patch.dict(os.environ, {
            "HOME": h, "USERPROFILE": h, "LOCALAPPDATA": os.path.join(h, "la"),
            "APPDATA": os.path.join(h, "ap"), "XDG_CONFIG_HOME": os.path.join(h, "xdg")})
        patcher.start()
        self.addCleanup(patcher.stop)
        for k in ("AGENTS_USAGE_GUARD_HOME", "AGENTS_USAGE_GUARD_OFF", "AGENTS_USAGE_GUARD_FAKE",
                  "CLAUDE_GUARD_OFF", "USAGE_GUARD_FAKE", "CLAUDE_CODE_ORGANIZATION_UUID",
                  "CLAUDE_CODE_OAUTH_TOKEN"):
            os.environ.pop(k, None)
        self.addCleanup(self._tmp.cleanup)

    # helpers
    def run_aug(self, *args, stdin="", fake_usage=None, **extra):
        env = dict(os.environ)
        env.update(extra)
        if fake_usage is not None:
            env["AGENTS_USAGE_GUARD_FAKE"] = fake_usage
        return subprocess.run([sys.executable, AUG, *args], input=stdin, capture_output=True,
                              text=True, env=env, timeout=60)

    def hook(self, mode, payload, fake_usage=None, stdin=None, **extra):
        p = self.run_aug("hook", "claude", mode,
                         stdin=stdin if stdin is not None else json.dumps(payload),
                         fake_usage=fake_usage, **extra)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else None

    def write(self, path, obj):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)


TOOL = {"tool_name": "Bash", "tool_input": {"command": "ls"}}


class HookTests(Base):
    def test_high_blocks_prompt_with_percent_reset_and_reason(self):
        out = self.hook("prompt", {"prompt": "x"}, fake(91, 40))
        self.assertEqual(out["decision"], "block")
        r = out["reason"]
        self.assertIn("91%", r)
        self.assertIn("resets", r)
        self.assertIn("save your remaining quota for chats", r)

    def test_weekly_cap_blocks(self):
        self.assertEqual(self.hook("prompt", {}, fake(10, 86))["decision"], "block")

    def test_limits_are_inclusive_and_just_under_allows(self):
        self.assertEqual(self.hook("prompt", {}, fake(80, 10))["decision"], "block")
        self.assertIsNone(self.hook("pretool", TOOL, fake(59, 59)))
        self.assertIsNone(self.hook("pretool", TOOL, fake(79, 84)))  # warn level is silent on normal tools

    def test_high_denies_tool_midtask_and_stops(self):
        out = self.hook("pretool", TOOL, fake(95, 10))
        self.assertIs(out["continue"], False)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("95%", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_warn_level(self):
        out = self.hook("prompt", {}, fake(65, 10))
        self.assertIn("subagent", out["hookSpecificOutput"]["additionalContext"])
        self.assertIn("systemMessage", out)
        out = self.hook("pretool", {"tool_name": "Agent"}, fake(65, 10))
        self.assertIn("additionalContext", out["hookSpecificOutput"])
        self.assertIsNone(self.hook("pretool", TOOL, fake(65, 10)))

    def test_unknown_allows_everything(self):
        self.assertIsNone(self.hook("prompt", {}, "unknown"))
        self.assertIsNone(self.hook("pretool", TOOL, "unknown"))
        self.assertIsNone(self.hook("pretool", TOOL))  # clean HOME, no source at all

    def test_overrides_new_and_legacy(self):
        high = fake(99, 99)
        self.assertIsNone(self.hook("pretool", TOOL, high, AGENTS_USAGE_GUARD_OFF="1"))
        self.assertIsNone(self.hook("pretool", TOOL, high, CLAUDE_GUARD_OFF="1"))
        for path in (os.path.join(self.state, "override"), os.path.join(self.legacy, "override")):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
            self.assertIsNone(self.hook("prompt", {}, high), path)
            self.assertIsNone(self.hook("pretool", TOOL, high), path)
            os.remove(path)
        self.assertIsNotNone(self.hook("pretool", TOOL, high))  # back on after removal

    def test_disabled_in_config_allows(self):
        self.write(os.path.join(self.state, "config.json"), {"enabled": False})
        self.assertIsNone(self.hook("pretool", TOOL, fake(99, 99)))
        self.write(os.path.join(self.state, "config.json"), {"agents": {"claude": {"enabled": False}}})
        self.assertIsNone(self.hook("pretool", TOOL, fake(99, 99)))

    def test_garbage_and_bad_arguments_never_fail(self):
        self.assertIsNone(self.hook("pretool", None, "{broken", stdin="not json"))
        for args in (("hook",), ("hook", "nobody", "prompt"), ("hook", "claude", "bogus"), ("hook", "claude")):
            p = self.run_aug(*args, stdin="{}", fake_usage=fake(99, 99))
            self.assertEqual((p.returncode, p.stdout.strip()), (0, ""), args)

    def test_custom_threshold_from_config_with_statusline_source(self):
        self.write(os.path.join(self.state, "config.json"), {"agents": {"claude": {"stop_5h": 50}}})
        now = time.time()
        self.write(os.path.join(self.state, "snapshots", "claude_statusline.json"),
                   {"saved_at": now, "rate_limits": {"five_hour": {"used_percentage": 55, "resets_at": now + 3600}}})
        self.assertEqual(self.hook("prompt", {})["decision"], "block")

    def test_statusline_saves_snapshot_and_feeds_hooks(self):
        now = int(time.time())
        payload = {"model": {"display_name": "Opus"}, "rate_limits": {
            "five_hour": {"used_percentage": 23.5, "resets_at": now + 3600},
            "seven_day": {"used_percentage": 41, "resets_at": now + 86400}}}
        p = self.run_aug("statusline", stdin=json.dumps(payload))
        self.assertEqual(p.returncode, 0)
        self.assertIn("session 23.5%", p.stdout)
        u = json.loads(self.run_aug("usage").stdout)
        self.assertEqual((u["five_hour_pct"], u["seven_day_pct"], u["source"]), (23.5, 41.0, "statusline"))
        bad = self.run_aug("statusline", stdin="garbage")
        self.assertEqual(bad.returncode, 0)
        self.assertTrue(bad.stdout.strip())


class ProviderTests(Base):
    def claude_json(self, five_reset, seven_reset, age_hours=15.0, five=90.4, seven=52):
        fetched = int((time.time() - age_hours * 3600) * 1000)
        self.write(os.path.join(self.home, ".claude.json"), {"cachedUsageUtilization": {
            "fetchedAtMs": fetched, "utilization": {
                "five_hour": {"utilization": 90, "utilization_precise": five, "resets_at": five_reset},
                "seven_day": {"utilization": seven, "resets_at": seven_reset}}}})

    def desktop(self, samples, name="install-1"):
        self.write(os.path.join(self.home, "la", "Claude-Data", name, "plan-usage-history.json"),
                   {"version": 2, "samples": samples})

    def test_claude_json_old_reading_kept_while_window_open(self):
        self.claude_json(iso_in(hours=1), iso_in(days=2))
        u = provider.get_usage()
        self.assertEqual((u["five_hour_pct"], u["seven_day_pct"], u["source"]), (90.4, 52.0, "claude_json"))

    def test_expired_window_is_unknown_not_zero(self):
        self.claude_json(iso_in(hours=-1), iso_in(days=2))
        u = provider.get_usage()
        self.assertIsNone(u["five_hour_pct"])
        self.assertEqual(u["seven_day_pct"], 52.0)

    def test_everything_expired_is_unknown(self):
        self.claude_json(iso_in(hours=-2), iso_in(hours=-1))
        self.assertIsNone(provider.get_usage())

    def test_desktop_cache_fresh_stale_org_and_highest_t(self):
        now_ms = int(time.time() * 1000)
        self.desktop([{"t": now_ms - 60_000, "org": "o1", "u": {"fh": 30, "sd": 70}},
                      {"t": now_ms - 10_000, "org": "o1", "u": {"fh": 85, "sd": 71}},   # highest t, not last
                      {"t": now_ms - 600_000 + 1, "org": "o1", "u": {"fh": 5, "sd": 5}}])
        u = provider.get_usage()
        self.assertEqual((u["five_hour_pct"], u["seven_day_pct"], u["source"]), (85.0, 71.0, "desktop"))
        # stale (no reset time) -> unknown
        self.desktop([{"t": now_ms - 3 * 3600 * 1000, "org": "o1", "u": {"fh": 85, "sd": 71}}])
        os.remove(os.path.join(self.state, "cache.json"))
        self.assertIsNone(provider.get_usage())

    def test_desktop_cache_org_filter(self):
        now_ms = int(time.time() * 1000)
        self.desktop([{"t": now_ms, "org": "other", "u": {"fh": 99, "sd": 99}},
                      {"t": now_ms - 5000, "org": "mine", "u": {"fh": 10, "sd": 20}}])
        os.environ["CLAUDE_CODE_ORGANIZATION_UUID"] = "mine"
        u = provider.get_usage()
        self.assertEqual((u["five_hour_pct"], u["seven_day_pct"]), (10.0, 20.0))
        os.environ["CLAUDE_CODE_ORGANIZATION_UUID"] = "nobody"
        os.remove(os.path.join(self.state, "cache.json"))
        self.assertIsNone(provider.get_usage())

    def test_merge_takes_highest_per_window_from_all_sources(self):
        now_ms = int(time.time() * 1000)
        self.claude_json(iso_in(hours=1), iso_in(days=2), five=40, seven=60)
        self.desktop([{"t": now_ms, "org": "o", "u": {"fh": 75, "sd": 55}}])
        u = provider.get_usage()
        self.assertEqual((u["five_hour_pct"], u["seven_day_pct"]), (75.0, 60.0))
        self.assertEqual(set(u["source"].split("+")), {"desktop", "claude_json"})

    def test_result_is_cached_including_failure(self):
        self.claude_json(iso_in(hours=1), iso_in(days=2))
        first = provider.get_usage()
        os.remove(os.path.join(self.home, ".claude.json"))
        self.assertEqual(provider.get_usage()["five_hour_pct"], first["five_hour_pct"])  # served from cache
        os.remove(os.path.join(self.state, "cache.json"))
        self.assertIsNone(provider.get_usage())
        self.assertTrue(os.path.exists(os.path.join(self.state, "cache.json")))  # failure cached too

    def test_cached_value_never_outlives_its_window(self):
        self.write(os.path.join(self.state, "cache.json"), {"claude": {"fetched_at": time.time(), "data": {
            "five_hour_pct": 90, "five_hour_resets_at": iso_in(minutes=-1),
            "seven_day_pct": None, "seven_day_resets_at": None, "source": "x", "observed_at": time.time()}}})
        self.assertIsNone(provider.get_usage())

    def test_oauth_is_opt_in(self):
        os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = "not-a-real-token"
        with mock.patch.object(provider, "from_oauth", side_effect=AssertionError("oauth must not run")):
            self.assertIsNone(provider.get_usage())  # default config: oauth off
        self.write(os.path.join(self.state, "config.json"), {"agents": {"claude": {"oauth": True}}})
        os.remove(os.path.join(self.state, "cache.json"))
        with mock.patch.object(provider, "from_oauth", return_value=None) as m:
            provider.get_usage()
            m.assert_called_once()

    def test_config_validation_falls_back_to_defaults(self):
        self.write(os.path.join(self.state, "config.json"),
                   {"agents": {"claude": {"stop_5h": 500, "stop_7d": "abc", "warn": True, "oauth": "yes"}}})
        a = core.load_config()["agents"]["claude"]
        self.assertEqual((a["stop_5h"], a["stop_7d"], a["warn"], a["oauth"]), (80, 85, 60, False))
        self.assertEqual(len(core.config_warnings()), 3)
        with open(os.path.join(self.state, "config.json"), "w") as f:
            f.write("{ not json")
        self.assertEqual(core.load_config()["agents"]["claude"]["stop_5h"], 80)


class CliTests(Base):
    def test_usage_output(self):
        self.assertEqual(self.run_aug("usage").stdout.strip(), "unknown")
        u = json.loads(self.run_aug("usage", fake_usage=fake(42, 30)).stdout)
        self.assertEqual((u["five_hour_pct"], u["seven_day_pct"]), (42, 30))

    def test_on_off_switch(self):
        self.assertEqual(self.run_aug("off").returncode, 0)
        self.assertTrue(os.path.exists(os.path.join(self.state, "override")))
        self.assertIn("OFF", self.run_aug("status").stdout)
        os.makedirs(self.legacy)
        open(os.path.join(self.legacy, "override"), "w").close()
        self.assertEqual(self.run_aug("on").returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.state, "override")))
        self.assertFalse(os.path.exists(os.path.join(self.legacy, "override")))
        self.assertIn("guard: ON", self.run_aug("status").stdout)

    def test_set_validates_and_persists(self):
        self.assertEqual(self.run_aug("set", "claude", "5h", "70").returncode, 0)
        self.assertEqual(self.read(os.path.join(self.state, "config.json"))["agents"]["claude"]["stop_5h"], 70)
        for bad in (("5h", "0"), ("5h", "101"), ("5h", "abc"), ("oauth", "maybe")):
            self.assertEqual(self.run_aug("set", "claude", *bad).returncode, 2, bad)
        self.assertEqual(self.run_aug("set", "claude", "oauth", "on").returncode, 0)
        self.assertTrue(self.read(os.path.join(self.state, "config.json"))["agents"]["claude"]["oauth"])

    def test_status_and_doctor_run_clean_with_no_data(self):
        s = self.run_aug("status")
        self.assertEqual(s.returncode, 0)
        self.assertIn("unknown", s.stdout)
        d = self.run_aug("doctor")
        self.assertEqual(d.returncode, 0)
        self.assertIn("no live usage source", d.stdout)


class InstallerTests(Base):
    def install(self, *args):
        return self.run_aug("install", *args)

    def settings(self):
        return self.read(self.settings_path)

    def command(self, event="PreToolUse"):
        for g in self.settings()["hooks"][event]:
            for h in g["hooks"]:
                if "aug.py" in h["command"]:
                    return h["command"]

    def run_installed(self, command, fake_usage):
        env = dict(os.environ)
        env["AGENTS_USAGE_GUARD_FAKE"] = fake_usage
        return subprocess.run([BASH, "-c", command], input='{"tool_name": "Bash"}', capture_output=True,
                              text=True, env=env, timeout=60)

    def test_install_keeps_other_settings_and_is_idempotent(self):
        self.write(self.settings_path, {"model": "opus", "hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}]}})
        for _ in range(2):
            p = self.install()
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        s = self.settings()
        self.assertEqual(s["model"], "opus")
        pre = s["hooks"]["PreToolUse"]
        self.assertEqual(len(pre), 2)
        self.assertTrue(any(h["command"] == "echo mine" for g in pre for h in g["hooks"]))
        self.assertEqual(len([g for g in pre if g.get("matcher") == "*"]), 1)
        self.assertEqual(len(s["hooks"]["UserPromptSubmit"]), 1)
        self.assertNotIn("statusLine", s)
        self.assertTrue(os.path.exists(self.settings_path + ".bak-usage-guard"))
        self.assertTrue(self.command().endswith("|| true"))

    def test_installed_command_runs_and_denies(self):
        if not BASH:
            self.skipTest("bash not available")
        self.install()
        cmd = self.command()
        p = self.run_installed(cmd, fake(95, 10))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        p = self.run_installed(cmd, "unknown")
        self.assertEqual((p.returncode, p.stdout.strip()), (0, ""))

    def test_missing_app_never_locks_the_user_out(self):
        if not BASH:
            self.skipTest("bash not available")
        self.install()
        shutil.rmtree(os.path.join(self.state, "app"))
        for event in ("PreToolUse", "UserPromptSubmit"):
            p = self.run_installed(self.command(event), fake(99, 99))
            self.assertEqual(p.returncode, 0, "a missing script must not exit 2 (that would block everything)")
            self.assertEqual(p.stdout.strip(), "")

    def test_statusline_not_overwritten_and_added_when_free(self):
        self.write(self.settings_path, {"statusLine": {"type": "command", "command": "mine"}})
        self.install("--statusline")
        self.assertEqual(self.settings()["statusLine"]["command"], "mine")
        os.remove(self.settings_path)
        self.install("--statusline")
        self.assertIn("aug.py", self.settings()["statusLine"]["command"])

    def test_uninstall_removes_only_ours(self):
        self.write(self.settings_path, {"model": "opus", "hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}]}})
        self.install("--statusline")
        p = self.run_aug("uninstall")
        self.assertEqual(p.returncode, 0, p.stderr)
        s = self.settings()
        self.assertEqual(s["model"], "opus")
        self.assertEqual(list(s["hooks"]), ["PreToolUse"])
        self.assertEqual(len(s["hooks"]["PreToolUse"]), 1)
        self.assertNotIn("statusLine", s)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude", "skills", "usage-guard")))
        self.assertTrue(os.path.exists(self.state))
        self.run_aug("uninstall", "--purge")
        self.assertFalse(os.path.exists(self.state))

    def test_invalid_settings_json_is_left_alone(self):
        with open(self.settings_path, "w") as f:
            f.write("{ not json")
        self.assertEqual(self.install().returncode, 1)
        with open(self.settings_path) as f:
            self.assertEqual(f.read(), "{ not json")

    def test_keeps_user_config_on_upgrade(self):
        self.write(os.path.join(self.state, "config.json"), {"agents": {"claude": {"stop_5h": 50}}})
        self.install()
        self.assertEqual(self.read(os.path.join(self.state, "config.json"))["agents"]["claude"]["stop_5h"], 50)

    def test_migrates_legacy_prototype_install(self):
        old_cmd = f'"python" "{self.legacy}/guard.py" prompt'
        for name in ("guard.py", "get_usage.py", "statusline.py", "cache.json"):
            os.makedirs(self.legacy, exist_ok=True)
            open(os.path.join(self.legacy, name), "w").close()
        open(os.path.join(self.legacy, "override"), "w").close()
        self.write(os.path.join(self.legacy, "config.json"),
                   {"stop_five_hour_pct": 70, "stop_seven_day_pct": 90, "warn_pct": 50})
        skill = os.path.join(self.home, ".claude", "skills", "usage-guard", "SKILL.md")
        os.makedirs(os.path.dirname(skill))
        with open(skill, "w") as f:
            f.write("old skill calling get_usage.py")
        self.write(self.settings_path, {"model": "opus", "hooks": {
            "UserPromptSubmit": [{"hooks": [{"type": "command", "command": old_cmd}]}],
            "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": old_cmd}]},
                           {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}]},
            "statusLine": {"type": "command", "command": f'"python" "{self.legacy}/statusline.py"'}})

        p = self.install()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        s = self.settings()
        cmds = [h["command"] for ev in s["hooks"].values() for g in ev for h in g["hooks"]]
        self.assertFalse([c for c in cmds if "usage-guard/guard.py" in c])
        self.assertEqual(len([c for c in cmds if "aug.py" in c]), 2)
        self.assertIn("echo mine", cmds)
        self.assertEqual(s["model"], "opus")
        self.assertIn("aug.py", s["statusLine"]["command"])  # legacy status line replaced, not lost
        self.assertFalse(os.path.exists(os.path.join(self.legacy, "cache.json")))
        for name in ("guard.py", "get_usage.py", "statusline.py"):  # stubs, never deleted
            with open(os.path.join(self.legacy, name)) as f:
                self.assertIn("legacy stub", f.read(), name)
        # an already-open session still calling the old command must fail open and forward to the new code
        self.assertTrue(os.path.exists(os.path.join(self.legacy, "override")))  # alias switch preserved
        os.remove(os.path.join(self.legacy, "override"))  # then guard is active again for the forward test
        old = subprocess.run([sys.executable, os.path.join(self.legacy, "guard.py"), "prompt"], input="{}",
                             capture_output=True, text=True, env=dict(os.environ, AGENTS_USAGE_GUARD_FAKE=fake(99, 99)))
        self.assertEqual(old.returncode, 0)
        self.assertEqual(json.loads(old.stdout)["decision"], "block")
        self.assertTrue(os.path.exists(os.path.join(self.legacy, "config.json.migrated")))
        a = self.read(os.path.join(self.state, "config.json"))["agents"]["claude"]
        self.assertEqual((a["stop_5h"], a["stop_7d"], a["warn"]), (70, 90, 50))
        with open(skill) as f:
            self.assertIn("aug.py usage", f.read())  # replaced in place


if __name__ == "__main__":
    unittest.main()
