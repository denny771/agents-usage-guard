"""The desktop app's usage tool as a source: the PostToolUse hook saves it, the other hooks use it and
ask for a new reading when it is old."""
import io
import json
import os
import sys
import time
import unittest
from unittest import mock

from test_inprocess import InProcess
from test_usage_guard import iso_in

from agents_usage_guard import core, hooks
from agents_usage_guard.adapters import claude as adapter
from agents_usage_guard.providers import claude as provider

DESKTOP = {"CLAUDE_CODE_ENTRYPOINT": "claude-desktop"}


def plan(five=10, seven=20, status="ok", reset=None):
    later = reset or iso_in(hours=2)[:19] + ".957Z"
    return {"plan": {"status": status, "windows": [
        {"label": "5-hour limit", "percentUsed": five, "resetsAt": later},
        {"label": "Weekly · Opus", "percentUsed": 99, "resetsAt": later},
        {"label": "Weekly · all models", "percentUsed": seven, "resetsAt": later},
    ]}}


def blocks(data):
    return [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]


class DesktopToolTests(InProcess):
    def run_hook(self, mode, payload, env=None):
        _, out, _ = self.call(hooks.run_hook, "claude", mode, stdin=json.dumps(payload), env=env)
        return json.loads(out) if out.strip() else None

    def post(self, data, env=None):
        payload = {"tool_name": adapter.USAGE_TOOL, "tool_response": blocks(data)}
        self.assertIsNone(self.run_hook("posttool", payload, env=env))

    def test_reading_is_saved_and_enforced_at_once(self):
        self.assertIsNone(self.run_hook("pretool", {"tool_name": "Bash"}))  # caches "unknown"
        self.post(plan(81, 20))
        out = self.run_hook("pretool", {"tool_name": "Bash"})
        self.assertFalse(out["continue"])
        u = provider.get_usage()
        self.assertEqual((u["five_hour_pct"], u["seven_day_pct"], u["source"]), (81, 20, "desktop_tool"))

    def test_usage_tool_is_never_denied(self):
        self.post(plan(99, 99))
        self.assertIsNone(self.run_hook("pretool", {"tool_name": adapter.USAGE_TOOL}, env=DESKTOP))

    def test_other_tools_and_bad_responses_save_nothing(self):
        self.assertIsNone(self.run_hook("posttool", {"tool_name": "Bash", "tool_response": blocks(plan())}))
        for bad in (None, 5, "text", [], [{"text": "{"}], [{"no": 1}], {"content": None}, blocks([1]),
                    blocks(plan(status="unavailable")), blocks({"plan": {"status": "ok", "windows": None}}),
                    blocks({"plan": {"status": "ok", "windows": [1, {"label": "5-hour limit"},
                                                                 {"label": "Other", "percentUsed": 1}]}})):
            self.assertFalse(provider.save_tool_reading(bad), bad)
        self.assertFalse(os.path.exists(provider.tool_snapshot_path()))

    def test_response_shapes(self):
        for shape in (plan(), json.dumps(plan()), {"content": blocks(plan())}, blocks(plan())):
            self.assertTrue(provider.save_tool_reading(shape), shape)

    def test_unwritable_snapshot_is_not_reported_as_saved(self):
        with mock.patch.object(core, "write_json_atomic", return_value=False):
            self.assertFalse(provider.save_tool_reading(plan()))
            self.assertFalse(provider.claim_refresh(core.load_config()))

    def test_reset_window_and_other_account_are_ignored(self):
        provider.save_tool_reading(plan(90, 90, reset="2000-01-01T00:00:00.000Z"))
        self.assertIsNone(provider.get_usage())
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ORGANIZATION_UUID": "a"}):
            provider.save_tool_reading(plan())
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ORGANIZATION_UUID": "b"}):
            self.assertIsNone(provider.from_desktop_tool(time.time()))

    def test_broken_snapshot(self):
        self.write(provider.tool_snapshot_path(), {"five_hour": "x"})
        self.assertIsNone(provider.from_desktop_tool(time.time()))

    def test_stdin_is_read_as_utf8(self):
        payload = {"tool_name": adapter.USAGE_TOOL, "tool_response": blocks(plan(33, 44))}
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="cp1252")
        with mock.patch.object(sys, "stdin", stdin):
            hooks.run_hook("claude", "posttool")
        self.assertEqual(self.read(provider.tool_snapshot_path())["seven_day"]["used_percentage"], 44)

    def test_asks_for_a_reading_only_in_the_desktop_app(self):
        self.assertIsNone(self.run_hook("pretool", {"tool_name": "Bash"}))
        self.assertIsNone(self.run_hook("pretool", {"tool_name": "Bash"},
                                        env={"CLAUDE_CODE_ENTRYPOINT": "cli"}))

    def test_subagents_are_asked_once_and_do_not_use_up_the_main_request(self):
        sub = {"tool_name": "Read", "session_id": "s", "agent_id": "a1"}
        self.assertIsNotNone(self.run_hook("pretool", sub, env=DESKTOP))
        self.assertIsNone(self.run_hook("pretool", sub, env=DESKTOP))
        self.assertIsNotNone(self.run_hook("pretool", {"tool_name": "Read", "session_id": "s"}, env=DESKTOP))

    def test_another_accounts_fresh_reading_does_not_stop_the_request(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ORGANIZATION_UUID": "a"}):
            provider.save_tool_reading(plan())
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ORGANIZATION_UUID": "b"}):
            self.assertTrue(provider.claim_refresh(core.load_config()))

    def test_partial_reply_keeps_the_other_window(self):
        provider.save_tool_reading(plan(10, 86))
        only_five = plan(20, 0)
        only_five["plan"]["windows"] = only_five["plan"]["windows"][:1]
        self.assertTrue(provider.save_tool_reading(only_five))
        u = provider.get_usage()
        self.assertEqual((u["five_hour_pct"], u["seven_day_pct"]), (20, 86))

    def test_doctor_reports_a_missing_window(self):
        only_five = plan()
        only_five["plan"]["windows"] = only_five["plan"]["windows"][:1]
        provider.save_tool_reading(only_five)
        _, out, _ = self.aug("doctor")
        self.assertIn("window is missing", out)

    def test_each_session_gets_its_own_request(self):
        def call(session):
            return self.run_hook("pretool", {"tool_name": "Bash", "session_id": session}, env=DESKTOP)

        self.assertIsNotNone(call("a"))
        self.assertIsNotNone(call("b"))
        self.assertIsNone(call("a"))

    def test_cache_of_another_account_is_not_used(self):
        desktop = {"CLAUDE_CODE_ORGANIZATION_UUID": "a"}
        with mock.patch.dict(os.environ, desktop):
            provider.save_tool_reading(plan(85, 1))
        self.write(os.path.join(self.home, ".claude.json"), {"oauthAccount": {"organizationUuid": "b"}})
        self.assertIsNone(provider.get_usage())  # a terminal on another account fills the cache
        with mock.patch.dict(os.environ, desktop):
            self.assertEqual(provider.get_usage()["five_hour_pct"], 85)

    def test_asks_once_per_period_until_a_fresh_reading_arrives(self):
        out = self.run_hook("pretool", {"tool_name": "Bash"}, env=DESKTOP)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertIn(adapter.USAGE_TOOL, out["additionalContext"])
        self.assertNotIn("permissionDecision", out)
        self.assertIsNone(self.run_hook("pretool", {"tool_name": "Bash"}, env=DESKTOP))  # throttled
        cfg = core.load_config()
        later = time.time() + cfg["fresh_seconds"] + 1
        self.assertTrue(provider.claim_refresh(cfg, later))
        provider.save_tool_reading(plan(), now=later)
        self.assertFalse(provider.claim_refresh(cfg, later + cfg["fresh_seconds"] - 1))
        self.assertTrue(provider.claim_refresh(cfg, later + cfg["fresh_seconds"] + 1))

    def test_request_is_added_to_the_warning_and_dropped_at_stop(self):
        def with_reading(five):
            old = time.time() - 3600
            provider.save_tool_reading(plan(five, 1), now=old)
            asked = core.path("snapshots", "claude_desktop_asked.json")
            if os.path.exists(asked):
                os.remove(asked)
            return self.run_hook("prompt", {}, env=DESKTOP)

        warn = with_reading(70)
        self.assertIn("systemMessage", warn)
        note = warn["hookSpecificOutput"]["additionalContext"]
        self.assertTrue("Conserve quota" in note and adapter.USAGE_TOOL in note)
        stop = with_reading(90)
        self.assertEqual(stop["decision"], "block")
        self.assertNotIn("hookSpecificOutput", stop)

    def test_warnings_off_still_asks_for_a_fresh_reading(self):
        self.write(os.path.join(self.state, "config.json"), {"warnings": False})
        provider.save_tool_reading(plan(70, 1), now=time.time() - 3600)
        out = self.run_hook("prompt", {}, env=DESKTOP)
        self.assertNotIn("systemMessage", out)
        note = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn(adapter.USAGE_TOOL, note)
        self.assertNotIn("Conserve quota", note)

    def test_warnings_off_still_asks_a_subagent(self):
        self.write(os.path.join(self.state, "config.json"), {"warnings": False})
        provider.save_tool_reading(plan(70, 1), now=time.time() - 3600)
        out = self.run_hook("pretool", {"tool_name": "Agent", "agent_id": "a1"}, env=DESKTOP)
        note = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn(adapter.USAGE_TOOL, note)
        self.assertNotIn("Conserve quota", note)

    def test_install_adds_the_posttool_hook(self):
        settings = {}
        adapter.add_hooks(settings, "python", "/x/aug.py")
        group = settings["hooks"]["PostToolUse"][0]
        self.assertEqual(group["matcher"], adapter.USAGE_TOOL)
        self.assertIn("hook claude posttool", group["hooks"][0]["command"])
        adapter.strip_ours(settings)
        self.assertEqual(settings, {})


if __name__ == "__main__":
    unittest.main()
