"""Timed override, the event log and the newer `doctor` checks, in-process."""
import io
import json
import os
import sys
import time
import unittest
from unittest import mock

from test_usage_guard import AUG, SRC
from test_inprocess import InProcess

sys.path.insert(0, SRC)

import aug  # noqa: E402
from agents_usage_guard import core, hooks, installer, log  # noqa: E402
from agents_usage_guard.adapters import claude as adapter  # noqa: E402

SECRETS = ("sk-ant-SECRETTOKEN", "PRIVATE PROMPT", "rm -rf /secret", "C:/Users/someone/project",
           "session-1234", "mcp__private__tool")


class SwitchBase(InProcess):
    def override(self, content, legacy=False):
        p = core.override_files()[1 if legacy else 0]
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(content if isinstance(content, bytes) else content.encode())
        return p

    def until(self, value):
        return self.override(json.dumps({"until": value}))

    def hook(self, mode="pretool", five=95, payload=None):
        return self.call(hooks.run_hook, "claude", mode, stdin=json.dumps(payload or {"tool_name": "Bash"}),
                         env=self.usage_env(five, 1))[1]

    def log_text(self):
        if not os.path.exists(log.log_path()):
            return ""
        with open(log.log_path(), encoding="utf-8") as f:
            return f.read()


class TimedOverrideTests(SwitchBase):
    def test_off_for_expires_on_its_own(self):
        code, out, _ = self.aug("off", "--for", "2h")
        self.assertEqual(code, 0, out)
        self.assertIn("turns itself back on", out)
        self.assertIn(", until ", core.override_reason())
        self.assertEqual(self.hook(), "")
        with mock.patch.object(core.time, "time", return_value=time.time() + 7201):
            self.assertIsNone(core.override_reason())
            self.assertIn("deny", self.hook())
            self.assertIn("has expired", self.aug("status")[1])
            self.assertIn("[info] timed override", self.aug("doctor")[1])
        self.assertIn("Removed", self.aug("on")[1])

    def test_durations(self):
        for text, seconds in (("90m", 5400), ("2h", 7200), ("1h30m", 5400), (" 1H ", 3600), ("168h", 604800)):
            self.assertEqual(cli_duration(text), seconds, text)
        for bad in ("", "0m", "2", "2d", "-1h", "169h", "1.5h", "m", "30m1h"):
            with self.assertRaises(SystemExit, msg=bad) as caught:
                self.aug("off", "--for=" + bad)
            self.assertEqual(caught.exception.code, 2)
        self.assertFalse(os.path.exists(core.path("override")))

    def test_plain_off_replaces_a_timed_one(self):
        self.until(time.time() + 60)
        self.aug("off")
        self.assertEqual(core.read_override(core.path("override")), ("plain", None))

    def test_hand_made_files_stay_off(self):
        for content in (b"", b"off", b"until tomorrow", b"{ working }", b"2000-01-01", b'\xff\xfe"\x00"\x00',
                        "\ufeff".encode("utf-8"), b"\x00\x9f"):
            self.override(content)
            self.assertIsNotNone(core.override_reason(), content)
            self.assertEqual(core.override_notes(), [], content)

    def test_bad_expiry_turns_the_guard_on_and_says_so(self):
        far = time.time() + core.MAX_OFF_SECONDS + 3600
        bad = ['{"until": "soon"}', '{"until": true}', '{"until": null}', '{"until": NaN}', '{"until": Infinity}',
               '{"until": -5}', '{"until": %d}' % far, '{"until": 2h}', '{"until": ', '{"x": {"until": 1}}',
               '{"until": 1' + "0" * 400 + "}", '{"until"']
        for content in bad:
            p = self.override(content)
            self.assertEqual(core.read_override(p)[0], "invalid", content)
            self.assertIsNone(core.override_reason(), content)
        self.assertIn("deny", self.hook())
        self.assertIn("cannot be read or is too far ahead, so the guard stays ON", self.aug("status")[1])
        self.assertIn("[warn] override file", self.aug("doctor")[1])
        # touching the file again would change nothing, so the message asks for something that does
        self.assertIn("empty the file", self.hook())
        self.assertIsNotNone(self.override(b""))
        self.assertEqual(self.hook(), "")

    def test_unreadable_file_stays_off_and_says_so(self):
        os.makedirs(core.path("override"))
        self.assertIsNotNone(core.override_reason())
        self.assertIn("cannot be read, so the guard stays OFF", self.aug("status")[1])
        os.rmdir(core.path("override"))
        self.override(b"")
        with mock.patch("builtins.open", side_effect=PermissionError):
            self.assertEqual(core.read_override(core.path("override")), ("unreadable", None))

    def test_longest_of_several_files_wins(self):
        self.until(time.time() + 600)
        legacy = self.override(json.dumps({"until": time.time() + 6000}), legacy=True)
        self.assertIn(legacy, core.override_reason())
        self.override(b"", legacy=True)
        self.assertNotIn(", until ", core.override_reason())

    def test_off_for_mentions_other_switches(self):
        self.override(b"", legacy=True)
        out = self.aug("off", "--for", "5m", env={core.ENV_OFF: "1"})[1]
        self.assertIn("also switches the guard off", out)
        self.assertIn("does not expire", out)

    def test_older_installed_copy_refuses_a_timed_off(self):
        installed = os.path.join(installer.app_dir(), "agents_usage_guard", "core.py")
        os.makedirs(os.path.dirname(installed))
        with open(installed, "w") as f:
            f.write("def override_reason():\n    pass\n")
        code, _, err = self.aug("off", "--for", "2h")
        self.assertEqual(code, 1)
        self.assertIn("python install.py", err)
        self.assertFalse(os.path.exists(core.path("override")))
        self.assertEqual(self.aug("off")[0], 0)                  # a plain switch works with any copy
        with mock.patch("builtins.open", side_effect=PermissionError):
            self.assertEqual(self.aug("off", "--for", "2h")[0], 1)
        installer.copy_app()
        self.assertEqual(self.aug("off", "--for", "2h")[0], 0)

    def test_unwritable_override_is_reported(self):
        with mock.patch.object(core, "write_json_atomic", return_value=False):
            self.assertEqual(self.aug("off", "--for", "1h")[0], 1)
        os.makedirs(core.path("override"))
        code, _, err = self.aug("off")
        self.assertEqual(code, 1)
        self.assertIn("not switched off", err)


def cli_duration(text):
    from agents_usage_guard import cli
    return cli._duration(text)


class LogTests(SwitchBase):
    def test_stop_and_warn_are_logged_with_percentages_only(self):
        payload = {"tool_name": "Task", "session_id": SECRETS[4], "cwd": SECRETS[3],
                   "transcript_path": SECRETS[3], "prompt": SECRETS[1],
                   "tool_input": {"command": SECRETS[2], "token": SECRETS[0]}}
        self.hook("prompt", 91, payload)
        self.hook("pretool", 65, payload)
        self.hook("pretool", 95, dict(payload, tool_name=SECRETS[5]))
        text = self.log_text()
        self.assertIn(" stop hook=prompt 5h=91% 7d=1%\n", text)
        self.assertIn(" warn hook=pretool 5h=65% 7d=1%\n", text)
        self.assertEqual(len(text.splitlines()), 3)
        for secret in SECRETS + (self.home, "Bash", "Task"):
            self.assertNotIn(secret, text)

    def test_allowed_calls_write_nothing(self):
        self.hook("pretool", 1)
        self.hook("pretool", 65)                                   # warn level is silent on normal tools
        self.hook("pretool", 95, {"tool_name": adapter.USAGE_TOOL})
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": adapter.DESKTOP_ENTRYPOINT}):
            self.hook("pretool", 1)                                # a refresh request is not an event
        self.assertEqual(self.log_text(), "")

    def test_non_numbers_never_reach_the_log(self):
        log.usage_event("stop", "prompt", {"five_hour_pct": SECRETS[0], "seven_day_pct": True})
        self.assertIn("5h=? 7d=?", self.log_text())
        self.assertNotIn(SECRETS[0], self.log_text())
        log.usage_event("stop", "prompt", None)                    # must not raise

    def test_switch_events(self):
        self.aug("off", "--for", "90m")
        self.aug("on")
        self.aug("off")
        self.aug("on")
        self.aug("on")
        self.assertEqual([line.split(" ", 1)[1] for line in self.log_text().splitlines()],
                         ["switch off minutes=90", "switch on", "switch off", "switch on"])

    def test_rotation_keeps_two_small_files(self):
        with mock.patch.object(log, "MAX_BYTES", 200):
            for _ in range(40):
                log.switch_event("on")
        self.assertLess(os.path.getsize(log.log_path()), 300)
        self.assertLess(os.path.getsize(log.log_path() + ".1"), 300)
        self.assertEqual(sorted(n for n in os.listdir(self.state) if n.startswith("guard.log")),
                         ["guard.log", "guard.log.1"])

    def test_a_locked_log_cannot_grow_without_end(self):
        with mock.patch.object(log, "MAX_BYTES", 100), mock.patch.object(log.os, "replace", side_effect=OSError):
            for _ in range(60):
                log.switch_event("on")
        self.assertLess(os.path.getsize(log.log_path()), 500)

    def test_a_broken_log_never_changes_the_answer(self):
        os.makedirs(log.log_path())                                # a folder where the file should be
        os.makedirs(log.run_path("pretool"))
        self.assertIn("deny", self.hook())
        with mock.patch.object(log.time, "gmtime", side_effect=RuntimeError):
            self.assertIn("deny", self.hook())
        with mock.patch.object(log, "run_path", side_effect=RuntimeError):
            self.assertIn("deny", self.hook())

    def test_hook_errors_log_the_class_name_only(self):
        with mock.patch.object(hooks, "run_hook", side_effect=ValueError(SECRETS[3])):
            with self.assertRaises(SystemExit) as caught:
                self.call(aug.main, ["hook", "claude", "pretool"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn(" error hook ValueError\n", self.log_text())
        self.assertNotIn(SECRETS[3], self.log_text())
        with mock.patch.object(hooks, "run_hook", side_effect=ValueError), \
                mock.patch.object(log, "hook_error", side_effect=RuntimeError):
            with self.assertRaises(SystemExit) as caught:
                self.call(aug.main, ["hook", "claude", "pretool"])
        self.assertEqual(caught.exception.code, 0)
        self.assertTrue(os.path.exists(AUG))


class LastRunAndDoctorTests(SwitchBase):
    def test_last_run_is_recorded_even_while_off(self):
        self.assertIn("no hook run recorded", self.aug("doctor")[1])
        self.override(b"")
        self.hook("pretool")
        first = log.last_run("pretool")
        self.assertIsNotNone(first)
        out = self.aug("doctor")[1]
        self.assertIn("last hook run: prompt never, pretool 0m ago, posttool never", out)
        self.hook("pretool")
        self.assertEqual(log.last_run("pretool"), first)           # not rewritten within a minute
        os.utime(log.run_path("pretool"), (first - 7200, first - 7200))
        self.assertIn("pretool 2h 00m ago", self.aug("doctor")[1])
        self.hook("pretool")
        self.assertGreater(log.last_run("pretool"), first - 60)

    def test_self_test_leaves_no_trace(self):
        code, out, _ = self.aug("install")
        self.assertEqual(code, 0, out)
        self.assertIn("self-test passed", out)
        out = self.aug("doctor")[1]
        self.assertIn("[ok] PreToolUse: installed command allows on unknown usage and denies at 99%", out)
        self.assertEqual(self.log_text(), "")
        self.assertIsNone(log.last_run("pretool"))
        self.assertIn("log: no events yet", out)
        self.assertIn("[ok] config.json is valid", out)
        log.switch_event("on")
        self.assertIn(" bytes)", self.aug("doctor")[1])

    def test_doctor_reports_a_missing_hook_and_disabled_config(self):
        self.write(self.settings_path, {"hooks": {"PreToolUse": [{"hooks": [
            {"command": 'x aug.py" hook claude pretool'}]}]}})
        self.config({"enabled": False})
        out = self.aug("doctor")[1]
        self.assertIn("UserPromptSubmit: hook is missing", out)
        self.assertIn("PostToolUse: hook is missing", out)
        self.assertIn("switch: OFF (disabled in config)", out)

    def test_config_problems(self):
        self.config({"enabled": "yes", "cache_seconds": -1, "fresh_seconds": "x", "agents": "nope"})
        text = "\n".join(core.config_warnings())
        for expected in ("enabled must be", "cache_seconds must be", "fresh_seconds must be",
                         "agents must be an object"):
            self.assertIn(expected, text)
        self.config({"agents": {"claude": {"enabled": 1, "stop5h": 50, "stop_5h": 50}}})
        text = "\n".join(core.config_warnings())
        for expected in ("claude.enabled must be", "claude.stop5h is not a known setting",
                         "warn_5h (60%) is not below stop_5h (50%)"):
            self.assertIn(expected, text)
        self.config({"warnings": False, "agents": {"claude": {"stop_5h": 50}}})
        self.assertEqual(core.config_warnings(), [])
        self.config(core.default_config_dict())
        self.assertEqual(core.config_warnings(), [])


class LockedFileTests(SwitchBase):
    """Windows refuses to replace or remove a file another process has open."""

    def test_on_reports_a_file_it_cannot_remove(self):
        self.assertEqual(self.aug("off")[0], 0)
        with mock.patch.object(os, "remove", side_effect=PermissionError), mock.patch.object(time, "sleep"):
            code, _, err = self.aug("on")
        self.assertEqual(code, 1)
        self.assertIn("may still be OFF", err)

    def test_a_failed_write_leaves_no_temp_file(self):
        with mock.patch.object(os, "replace", side_effect=PermissionError), mock.patch.object(time, "sleep"):
            self.assertFalse(core.set_override(time.time() + 60))
        self.assertEqual([f for f in os.listdir(self.state) if f.endswith(".tmp")], [])


if __name__ == "__main__":
    unittest.main()
