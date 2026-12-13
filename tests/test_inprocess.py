"""In-process tests: the same behaviour as the subprocess tests, called directly so coverage sees it,
plus the error and edge branches. Uses the throw-away HOME from Base."""
import contextlib
import io
import json
import os
import sys
import time
import unittest
from unittest import mock

from test_usage_guard import SRC, TOOL, Base, fake

sys.path.insert(0, SRC)

from agents_usage_guard import cli, core, hooks, installer  # noqa: E402
from agents_usage_guard.adapters import claude as adapter  # noqa: E402
from agents_usage_guard.providers import claude as provider  # noqa: E402


class InProcess(Base):
    def call(self, fn, *args, stdin="", env=None):
        """Run fn with captured streams; return (result, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}), mock.patch.object(sys, "stdin", io.StringIO(stdin)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            result = fn(*args)
        return result, out.getvalue(), err.getvalue()

    def aug(self, *args, env=None):
        return self.call(cli.main, list(args), env=env)

    def config(self, obj):
        self.write(os.path.join(self.state, "config.json"), obj)

    def usage_env(self, five, seven):
        return {core.ENV_FAKE: fake(five, seven)}


class CoreTests(InProcess):
    def test_to_epoch(self):
        self.assertEqual(core.to_epoch(10), 10.0)
        self.assertEqual(core.to_epoch("1970-01-01T00:00:10Z"), 10.0)
        for bad in (None, True, "soon", []):
            self.assertIsNone(core.to_epoch(bad), bad)
        self.assertIsNone(core.iso(None))

    def test_config_values_are_bounded(self):
        self.config({"cache_seconds": True, "fresh_seconds": "x", "agents": "nope"})
        c = core.load_config()
        self.assertEqual((c["cache_seconds"], c["fresh_seconds"]), (60, 600))
        self.config({"cache_seconds": 0, "fresh_seconds": 5})
        c = core.load_config()
        self.assertEqual((c["cache_seconds"], c["fresh_seconds"]), (0, 600))

    def test_config_warnings(self):
        self.assertIn("not found", core.config_warnings()[0])
        self.config([1])
        self.assertIn("not valid JSON", core.config_warnings()[0])
        self.config({"agents": {"claude": "x", "other": {"warn": 0}}})
        self.assertEqual(len(core.config_warnings()), 2)     # claude is not an object; other.warn is out of range

    def test_unwritable_target_reports_false(self):
        blocker = os.path.join(self.home, "file")
        open(blocker, "w").close()
        self.assertFalse(core.write_json_atomic(os.path.join(blocker, "x.json"), {}))

    def test_evaluate_and_reset_text(self):
        limits = dict(core.DEFAULT_AGENT)
        self.assertEqual(core.evaluate({"five_hour_pct": None, "seven_day_pct": 61}, limits),
                         ("warn", ["5-hour ?%, weekly 61%"]))
        self.assertEqual(core.evaluate({"five_hour_pct": None, "seven_day_pct": None}, limits), ("ok", []))
        level, details = core.evaluate({"five_hour_pct": 80, "seven_day_pct": 85}, limits)
        self.assertEqual((level, len(details)), ("stop", 2))
        self.assertEqual(core.fmt_reset(None), "unknown")
        self.assertIn("in 0h 00m", core.fmt_reset("2000-01-01T00:00:00+00:00"))


class WarnWindowTests(InProcess):
    def levels(self, agent=None):
        if agent is not None:
            self.config({"agents": {"claude": agent}})
        a = core.load_config()["agents"]["claude"]
        return a["warn_5h"], a["warn_7d"]

    def test_old_warn_key_is_the_fallback_for_both(self):
        self.assertEqual(self.levels(), (60, 60))
        self.assertEqual(self.levels({"warn": 50}), (50, 50))
        self.assertEqual(self.levels({"warn": 50, "warn_7d": 70}), (50, 70))
        self.assertEqual(self.levels({"warn": 50, "warn_5h": 40}), (40, 50))
        self.assertEqual(self.levels({"warn_5h": 40}), (40, 60))

    def test_bad_values_fall_back_and_are_reported(self):
        self.assertEqual(self.levels({"warn": 50, "warn_5h": 0, "warn_7d": "x"}), (50, 50))
        problems = core.config_warnings()
        self.assertEqual(len(problems), 2)
        self.assertIn("agents.claude.warn_5h", problems[0])
        self.assertIn("agents.claude.warn_7d", problems[1])
        self.assertEqual(self.levels({"warn": "x", "warn_7d": 70}), (60, 70))

    def test_each_window_uses_its_own_level(self):
        self.config({"agents": {"claude": {"warn_5h": 70, "warn_7d": 40}}})
        a = core.load_config()["agents"]["claude"]
        for five, seven, level in ((69, 39, "ok"), (70, 1, "warn"), (1, 40, "warn"), (65, None, "ok"),
                                   (None, 65, "warn"), (80, 1, "stop"), (1, 85, "stop")):
            self.assertEqual(core.evaluate({"five_hour_pct": five, "seven_day_pct": seven}, a)[0],
                             level, (five, seven))

    def test_warn_levels_never_move_the_stop(self):
        for warnings in (True, False):
            self.config({"warnings": warnings, "agents": {"claude": {"warn_5h": 100, "warn_7d": 100}}})
            a = core.load_config()["agents"]["claude"]
            self.assertEqual(core.evaluate({"five_hour_pct": 80}, a)[0], "stop")
            self.assertEqual(core.evaluate({"seven_day_pct": 85}, a)[0], "stop")
        self.config({"warnings": False, "agents": {"claude": {"warn_5h": 10, "warn_7d": 10}}})
        a = core.load_config()["agents"]["claude"]
        self.assertEqual(core.evaluate({"five_hour_pct": 70, "seven_day_pct": 70}, a), ("ok", []))

    def test_set_one_window_or_both(self):
        self.config({"agents": {"claude": {"warn": 50}}})
        self.assertEqual(self.aug("set", "claude", "warn-5h", "70")[0], 0)
        self.assertEqual(self.levels(), (70, 50))
        self.assertEqual(self.aug("set", "claude", "warn-7d", "75")[0], 0)
        self.assertEqual(self.levels(), (70, 75))
        out = self.aug("set", "claude", "warn", "55")[1]
        self.assertIn("claude.warn_5h = 55", out)
        self.assertIn("claude.warn_7d = 55", out)
        self.assertEqual(self.levels(), (55, 55))
        self.assertEqual(self.read(core.path("config.json"))["agents"]["claude"]["warn"], 55)
        self.assertEqual(self.aug("set", "claude", "warn-5h", "101")[0], 2)
        self.assertEqual(self.levels(), (55, 55))

    def test_status_shows_both_levels(self):
        self.config({"agents": {"claude": {"warn_5h": 40, "warn_7d": 70}}})
        self.assertIn("warn at 5h >= 40%, 7d >= 70%", self.aug("status")[1])

    def test_legacy_warn_migrates_to_both_windows(self):
        self.write(os.path.join(self.legacy, "config.json"), {"warn_pct": 50})
        installer.ensure_config()
        self.assertEqual(self.levels(), (50, 50))


class WeeklyWarnTests(InProcess):
    def test_first_set_and_weekly_only_warning(self):
        self.assertEqual(self.aug("set", "claude", "warn-7d", "40")[0], 0)      # no config file yet
        out = self.call(hooks.run_hook, "claude", "prompt", stdin="{}", env=self.usage_env(1, 45))[1]
        self.assertIn("Conserve quota", out)

    def test_reinstall_keeps_an_old_warn_setting(self):
        self.config({"agents": {"claude": {"warn": 45}}})
        installer.ensure_config()
        a = core.load_config()["agents"]["claude"]
        self.assertEqual((a["warn_5h"], a["warn_7d"]), (45, 45))


class HookAdapterTests(InProcess):
    def run_hook(self, mode, five, seven, payload=TOOL, agent="claude", env=None):
        e = dict(self.usage_env(five, seven), **(env or {}))
        _, out, _ = self.call(hooks.run_hook, agent, mode, stdin=json.dumps(payload), env=e)
        return json.loads(out) if out.strip() else None

    def test_stop_warn_and_allow(self):
        self.assertEqual(self.run_hook("prompt", 90, 1)["decision"], "block")
        self.assertFalse(self.run_hook("pretool", 90, 1)["continue"])
        self.assertIn("systemMessage", self.run_hook("prompt", 70, 1))
        self.assertIsNone(self.run_hook("prompt", 1, 1))
        self.assertIsNone(self.run_hook("pretool", 70, 1))
        self.assertIn("hookSpecificOutput", self.run_hook("pretool", 70, 1, {"tool_name": "Task"}))
        self.assertIsNone(self.run_hook("pretool", 70, 1, ["not a dict"]))

    def test_does_nothing_for_unknown_agent_mode_switch_or_usage(self):
        self.assertIsNone(self.run_hook("prompt", 99, 99, agent="other"))
        self.assertIsNone(self.run_hook("other", 99, 99))
        self.assertIsNone(self.run_hook("prompt", 99, 99, env={core.ENV_OFF: "1"}))
        _, out, _ = self.call(hooks.run_hook, "claude", "prompt", stdin="{bad", env={core.ENV_FAKE: "unknown"})
        self.assertEqual(out, "")
        self.config({"enabled": False})
        self.assertIsNone(self.run_hook("prompt", 99, 99))

    def test_statusline(self):
        now = time.time()
        data = {"model": {"display_name": "Opus"},
                "rate_limits": {"five_hour": {"used_percentage": 12, "resets_at": now + 60}}}
        _, out, _ = self.call(hooks.run_statusline, stdin=json.dumps(data))
        self.assertEqual(out.strip(), "Opus | session 12% | week ?")
        self.assertTrue(os.path.exists(provider.snapshot_path()))
        _, out, _ = self.call(hooks.run_statusline, stdin="garbage", env={core.ENV_FAKE: "unknown"})
        self.assertEqual(out.strip(), "session ? | week ?")

    def test_strip_ours_keeps_everything_foreign(self):
        settings = {"hooks": {"Odd": "not a list", "PreToolUse": ["text", {"matcher": "x"}]},
                    "statusLine": {"command": "mine"}}
        self.assertFalse(adapter.strip_ours(settings))
        self.assertEqual(settings["hooks"]["PreToolUse"], ["text", {"matcher": "x"}])
        self.assertEqual(settings["statusLine"], {"command": "mine"})
        legacy = {"statusLine": {"command": "py " + adapter.LEGACY_STATUS_MARK}}
        self.assertTrue(adapter.strip_ours(legacy))
        self.assertEqual(legacy, {})
        self.assertEqual(adapter.installed_commands({"hooks": {"E": "x"}}), [])
        self.assertEqual(adapter.installed_commands("x"), [])


class ProviderEdgeTests(InProcess):
    def test_bad_values_become_unknown(self):
        for bad in (True, "x", -1, None):
            self.assertIsNone(provider._num(bad), bad)
        self.assertIsNone(provider.merge([]))
        self.assertIsNone(provider.merge([provider.reading(None, None, None, None, "s", 0)]))

    def test_malformed_source_files(self):
        now = time.time()
        for snap in ([], {"rate_limits": {"five_hour": "x"}}):
            self.write(provider.snapshot_path(), snap)
            self.assertIsNone(provider.from_statusline(now), snap)
        cj = os.path.join(self.home, ".claude.json")
        for body in ([], {"cachedUsageUtilization": {"utilization": {}}},
                     {"cachedUsageUtilization": {"fetchedAtMs": 1, "utilization": {"five_hour": "x"}}}):
            self.write(cj, body)
            self.assertIsNone(provider.from_claude_json(now), body)
        self.write(os.path.join(self.home, "ap", "Claude", provider.HISTORY_NAME), {"samples": "x"})
        self.assertIsNone(provider.from_desktop(now))
        self.write(os.path.join(self.home, "ap", "Claude", provider.HISTORY_NAME),
                   {"samples": [1, {"u": 1}, {"u": {}, "t": "x"}]})
        self.assertIsNone(provider.from_desktop(now))

    def test_organization_from_claude_json(self):
        self.assertIsNone(provider.organization_id())
        self.write(os.path.join(self.home, ".claude.json"), {"oauthAccount": {"organizationUuid": "o9"}})
        self.assertEqual(provider.organization_id(), "o9")

    def test_fake_and_cache_edges(self):
        for raw in ("unknown", "{bad", "[1]"):
            with mock.patch.dict(os.environ, {core.ENV_FAKE: raw}):
                self.assertIsNone(provider.get_usage(), raw)
        now = time.time()
        self.write(provider.snapshot_path(), {"saved_at": now, "rate_limits": {
            "five_hour": {"used_percentage": 99, "resets_at": now + 3600}}})
        self.write(core.path("cache.json"), {"claude": {"fetched_at": now, "data": None}})
        self.assertIsNone(provider.get_usage())

    def test_any_internal_error_means_unknown(self):
        with mock.patch.object(provider, "candidates", side_effect=RuntimeError):
            self.assertIsNone(provider.get_usage())


class CliInProcessTests(InProcess):
    def test_usage(self):
        self.assertEqual(self.aug("usage")[1].strip(), "unknown")
        out = self.aug("usage", env=self.usage_env(42, 30))[1]
        self.assertEqual(json.loads(out)["five_hour_pct"], 42)

    def test_status_states(self):
        out = self.aug("status")[1]
        self.assertIn("guard: ON", out)
        self.assertIn("usage: unknown", out)
        now = time.time()
        self.write(provider.snapshot_path(), {"saved_at": now - 7200, "rate_limits": {
            "five_hour": {"used_percentage": 90, "resets_at": now + 3600}}})
        os.remove(core.path("cache.json"))
        out = self.aug("status")[1]
        self.assertIn("5h 90%, 7d ?", out)
        self.assertIn("2h 00m old", out)
        self.assertIn("STOP", out)
        self.config({"enabled": False, "agents": {"claude": {"enabled": False}}})
        out = self.aug("status")[1]
        self.assertIn("disabled in config", out)
        self.assertIn("claude: disabled", out)

    def test_off_and_on(self):
        self.aug("off")
        self.assertIn("guard: OFF", self.aug("status")[1])
        self.assertIn("Removed", self.aug("on")[1])
        out = self.aug("on", env={core.ENV_OFF: "1"})[1]
        self.assertIn("no override file", out)
        self.assertIn("still disables", out)

    def test_set(self):
        self.assertEqual(self.aug("set", "claude", "warn", "55.5")[0], 0)
        self.assertEqual(core.load_config()["agents"]["claude"]["warn_5h"], 55.5)
        self.assertEqual(core.load_config()["agents"]["claude"]["warn_7d"], 55.5)
        self.assertEqual(self.aug("set", "claude", "enabled", "off")[0], 0)
        self.assertFalse(core.load_config()["agents"]["claude"]["enabled"])
        self.assertEqual(self.aug("set", "claude", "enabled", "maybe")[0], 2)
        self.assertEqual(self.aug("set", "claude", "7d", "200")[0], 2)
        with mock.patch.object(core, "write_json_atomic", return_value=False):
            self.assertEqual(self.aug("set", "claude", "7d", "90")[0], 1)

    def test_install_doctor_uninstall(self):
        code, out, _ = self.aug("install", "--statusline")
        self.assertEqual(code, 0, out)
        self.assertIn("self-test passed", out)
        out = self.aug("doctor")[1]
        self.assertIn("[ok] PreToolUse", out)
        self.assertIn("[ok] UserPromptSubmit: present", out)
        self.assertEqual(self.aug("uninstall")[0], 0)
        self.assertIn("no hooks installed", self.aug("doctor")[1])

    def test_install_and_uninstall_report_errors(self):
        os.makedirs(os.path.dirname(self.settings_path), exist_ok=True)
        with open(self.settings_path, "w") as f:
            f.write("{ not json")
        for command in ("install", "uninstall"):
            code, _, err = self.aug(command)
            self.assertEqual(code, 1, command)
            self.assertIn("was not changed", err)
        out = self.aug("doctor")[1]
        self.assertIn("not valid JSON", out)
        self.assertIn("hooks NOT installed", self.aug("status")[1])

    def test_doctor_reports_problems(self):
        now = time.time()
        self.write(provider.snapshot_path(), {"saved_at": now, "rate_limits": {
            "five_hour": {"used_percentage": 10, "resets_at": now - 1}}})
        self.write(self.settings_path, {"hooks": {"PreToolUse": [{"hooks": [
            {"command": "py " + adapter.LEGACY_HOOK_MARK}]}], "UserPromptSubmit": [{"hooks": [
                {"command": 'x aug.py" hook claude prompt'}]}]}})
        os.makedirs(self.legacy, exist_ok=True)
        guard = os.path.join(self.legacy, "guard.py")
        with open(guard, "w") as f:
            f.write("old code")
        out = self.aug("doctor", env={core.ENV_OFF: "1"})[1]
        for expected in ("switch: OFF", "legacy entry", "script is missing", "found but not usable",
                         "legacy prototype files", "no live usage source"):
            self.assertIn(expected, out)
        with open(guard, "w") as f:
            f.write("# legacy stub")
        self.assertIn("forwarding stubs", self.aug("doctor")[1])
        self.write(provider.snapshot_path(), {"saved_at": now, "rate_limits": {
            "five_hour": {"used_percentage": 10, "resets_at": now + 60}}})
        self.assertIn("source statusline: usable", self.aug("doctor")[1])

    def test_doctor_unwritable_state_dir(self):
        with mock.patch.object(cli.os, "makedirs", side_effect=OSError):
            self.assertIn("state dir not writable", self.aug("doctor")[1])


class InstallerEdgeTests(InProcess):
    def test_settings_must_be_an_object(self):
        self.write(self.settings_path, [1])
        with self.assertRaises(ValueError):
            installer.load_settings(self.settings_path)
        self.assertEqual(installer.load_settings(self.settings_path + ".missing"), {})

    def test_copy_onto_itself_is_a_no_op(self):
        with mock.patch.object(installer, "app_dir", return_value=installer.source_root()), \
                mock.patch.object(installer.shutil, "copytree") as copy:
            installer.copy_app()
        copy.assert_not_called()

    def test_self_test_failures(self):
        def result(code, out=""):
            return mock.Mock(returncode=code, stdout=out)

        with mock.patch.object(installer, "run_command", return_value=result(2)):
            self.assertEqual(installer.self_test("c"), (False, "allow test failed (exit 2)"))
        with mock.patch.object(installer, "run_command", side_effect=[result(0), result(0)]):
            self.assertEqual(installer.self_test("c"), (False, "deny test failed (exit 0)"))
        self.config({"enabled": False})
        with mock.patch.object(installer, "run_command", return_value=result(0)):
            ok, message = installer.self_test("c")
        self.assertTrue(ok)
        self.assertIn("deny test skipped", message)

    def test_existing_status_line_is_reported_and_kept(self):
        self.write(self.settings_path, {"statusLine": {"command": "mine"}})
        ok, lines = installer.install_claude(with_statusline=True)
        self.assertTrue(ok, lines)
        self.assertIn("status line already set by something else: left unchanged", lines)
        self.assertEqual(self.read(self.settings_path)["statusLine"], {"command": "mine"})

    def test_legacy_prototype_is_migrated_and_stubbed(self):
        os.makedirs(self.legacy)
        for name in ("guard.py", "statusline.py", "get_usage.py", "cache.json"):
            open(os.path.join(self.legacy, name), "w").close()
        self.write(os.path.join(self.legacy, "config.json"), {"stop_five_hour_pct": 70, "warn_pct": "bad"})
        ok, lines = installer.install_claude()
        self.assertTrue(ok, lines)
        self.assertIn("migrated thresholds from the legacy install", lines)
        self.assertEqual(core.load_config()["agents"]["claude"]["stop_5h"], 70)
        self.assertEqual(core.load_config()["agents"]["claude"]["warn_5h"], 60)
        self.assertEqual(core.load_config()["agents"]["claude"]["warn_7d"], 60)
        self.assertFalse(os.path.exists(os.path.join(self.legacy, "cache.json")))
        self.assertTrue(os.path.exists(os.path.join(self.legacy, "config.json.migrated")))
        with open(os.path.join(self.legacy, "guard.py")) as f:
            self.assertIn("legacy stub", f.read())
        self.assertIn("kept existing config", installer.install_claude()[1])

    def test_uninstall_with_nothing_installed_and_purge(self):
        os.makedirs(self.state, exist_ok=True)
        lines = installer.uninstall_claude(purge=True)
        self.assertEqual(lines, ["state files purged"])
        self.assertFalse(os.path.exists(self.state))


class WarningsOffTests(InProcess):
    def hook(self, mode, five, seven, payload=None):
        return self.call(hooks.run_hook, "claude", mode, stdin=json.dumps(payload or {}),
                         env=self.usage_env(five, seven))[1]

    def test_every_agent_gets_the_shared_setting(self):
        with mock.patch.object(core, "AGENTS", ("claude", "future")):
            self.config({"warnings": False})
            for name, a in core.load_config()["agents"].items():
                self.assertEqual(core.evaluate({"five_hour_pct": 70}, a), ("ok", []), name)
                self.assertEqual(core.evaluate({"five_hour_pct": 80}, a)[0], "stop", name)
                self.assertEqual(core.evaluate({"seven_day_pct": 85}, a)[0], "stop", name)

    def test_only_false_turns_warnings_off(self):
        for value in ("off", 0, None):
            self.config({"warnings": value})
            self.assertTrue(core.load_config()["warnings"], value)
            self.assertIn("warnings must be true or false", core.config_warnings()[0])

    @mock.patch.object(core, "fmt_reset", lambda _: "later")      # the countdown can tick between two calls
    def test_hooks_say_nothing_below_the_stop_and_still_stop(self):
        agent = dict(TOOL, tool_name="Agent")
        calls = [("prompt", 90, 1, None), ("pretool", 1, 90, TOOL)]
        before = [self.hook(*c) for c in calls]
        self.assertEqual(self.aug("warnings", "off")[0], 0)
        for mode, payload in (("prompt", None), ("pretool", agent)):
            self.assertEqual(self.hook(mode, 70, 70, payload), "")
        self.assertEqual([self.hook(*c) for c in calls], before)
        self.assertIn("block", before[0])
        self.assertIn("deny", before[1])
        self.assertEqual(self.aug("warnings", "on")[0], 0)
        self.assertIn("Conserve quota", self.hook("prompt", 70, 1))

    def test_commands_report_the_setting(self):
        self.aug("set", "claude", "5h", "75")
        self.aug("warnings", "off")
        self.assertEqual(core.load_config()["agents"]["claude"]["stop_5h"], 75)     # other settings are kept
        self.assertIn("warnings: off", self.aug("status")[1])
        self.assertIn("warnings: off", self.aug("doctor")[1])
        self.assertFalse(json.loads(self.aug("usage", env=self.usage_env(1, 1))[1])["warnings"])

    def test_unknown_usage_still_reports_the_setting(self):
        for value, expected in (("on", "unknown"), ("off", "unknown (warnings off)")):
            self.aug("warnings", value)
            with mock.patch.object(provider, "get_usage", return_value=None):
                self.assertEqual(self.aug("usage")[1].strip(), expected)

    def test_unwritable_config_is_reported(self):
        with mock.patch.object(core, "write_json_atomic", return_value=False):
            self.assertEqual(self.aug("warnings", "off")[0], 1)


if __name__ == "__main__":
    unittest.main()
