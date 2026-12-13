"""Codex session file provider, on synthetic files in a throw-away HOME and CODEX_HOME only."""
import contextlib
import io
import json
import os
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from test_usage_guard import SRC, Base, fake

from agents_usage_guard import core
from agents_usage_guard.providers import codex

KEYS = {"five_hour_pct", "seven_day_pct", "five_hour_resets_at", "seven_day_resets_at", "source", "observed_at"}
SECRET = "PRIVATE-PROMPT-TEXT"


def window(pct, minutes, resets_in=3600):
    w = {"used_percent": pct, "window_minutes": minutes}
    if resets_in is not None:
        w["resets_at"] = int(time.time() + resets_in)
    return w


def event(primary=None, secondary=None, age=10, **limits):
    """A token_count line. Synthetic: the shape is taken from Codex sources, not from a real file."""
    stamp = datetime.fromtimestamp(time.time() - age, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"timestamp": stamp, "type": "event_msg",
            "payload": {"type": "token_count", "info": {"note": SECRET},
                        "rate_limits": dict({"primary": primary, "secondary": secondary}, **limits)}}


class CodexTests(Base):
    def setUp(self):
        super().setUp()
        # Without this, a machine that sets CODEX_HOME would have its real sessions read.
        self.codex_home = os.path.join(self.home, "codex-home")
        patcher = mock.patch.dict(os.environ, {"CODEX_HOME": self.codex_home})
        patcher.start()
        self.addCleanup(patcher.stop)

    def rollout(self, lines, name="rollout-a.jsonl", day="2026/12/13", mtime=None):
        p = os.path.join(self.codex_home, "sessions", *day.split("/"), name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            for line in lines:
                if not isinstance(line, bytes):
                    line = json.dumps(line).encode()
                f.write(line + b"\n")
        if mtime is not None:
            os.utime(p, (mtime, mtime))
        return p

    def pcts(self):
        u = codex.get_usage()
        return None if u is None else (u["five_hour_pct"], u["seven_day_pct"])

    def test_both_windows_and_output_shape(self):
        self.rollout([event(window(41.26, 300), window(12, 10080, 86400))])
        u = codex.get_usage()
        self.assertEqual(set(u), KEYS)
        self.assertEqual((u["five_hour_pct"], u["seven_day_pct"], u["source"]), (41.3, 12.0, "codex_sessions"))
        self.assertGreater(core.to_epoch(u["five_hour_resets_at"]), time.time())
        self.assertAlmostEqual(u["observed_at"], time.time() - 10, delta=5)

    def test_window_is_told_by_length_not_slot(self):
        self.rollout([event(window(7, 10080), None)])
        self.assertEqual(self.pcts(), (None, 7.0))
        self.rollout([event(window(7, 60), window(8, 43200))])
        self.assertIsNone(codex.get_usage())

    def test_limit_of_one_model_is_ignored(self):
        self.rollout([event(window(25, 300), limit_id="codex", age=50),
                      event(window(99, 300), limit_id="codex_other", age=5)])
        self.assertEqual(self.pcts(), (25.0, None))

    def test_the_newest_line_across_files_is_the_whole_answer(self):
        now = time.time()
        self.rollout([event(window(90, 300), window(50, 10080), age=300)], "rollout-old.jsonl", mtime=now)
        self.rollout([event(window(5, 300), None, age=30)], "rollout-new.jsonl", day="2026/12/12",
                     mtime=now - 20)
        self.assertEqual(self.pcts(), (5.0, None))

    def test_a_newer_line_without_known_windows_means_unknown(self):
        old = event(window(90, 300), window(95, 10080), age=300)
        spend = event(None, None, age=30, individual_limit={"used": "1", "limit": "2"})
        for newer in (spend, event(age=30), event("x", [1], age=30), event(window("9", 300), age=30),
                      event(window(5, 299), age=30)):
            self.rollout([old, newer])
            self.assertIsNone(codex.get_usage(), newer)

    def test_reset_later_than_the_window_allows_drops_only_that_window(self):
        for reset in (9e10, 1e300, int(time.time()) + 5 * 3600 + 900):
            bad = dict(window(99, 300), resets_at=reset)
            self.rollout([event(bad, window(12, 10080))])
            self.assertEqual(self.pcts(), (None, 12.0), reset)
        self.rollout([event(window(99, 300), window(12, 10080, 7 * 86400 + 900))])
        self.assertEqual(self.pcts(), (99.0, None))
        self.rollout([event(window(99, 300, 5 * 3600), window(12, 10080, 7 * 86400))])
        self.assertEqual(self.pcts(), (99.0, 12.0))

    def test_impossible_line_time_falls_back_to_the_file_time(self):
        now = time.time()
        for stamp in ("2999-01-01T00:00:00Z", float("inf"), float("nan"), -5, 10 ** 400, "soon"):
            line = event(window(60, 300))
            line["timestamp"] = stamp
            self.rollout([line], mtime=now - 100)
            u = codex.get_usage()
            self.assertAlmostEqual(u["observed_at"], now - 100, delta=2, msg=repr(stamp))
        # A file time in the future is capped, and so is a line time just ahead of this clock.
        self.rollout([line], mtime=now + 10 ** 6)
        self.assertLessEqual(codex.get_usage()["observed_at"], time.time())
        self.rollout([event(window(60, 300, None), age=-60)])
        self.assertEqual(self.pcts(), (60.0, None))

    def test_file_time_comes_from_the_file_not_the_listing(self):
        path = self.rollout([event(window(5, 300))])
        with mock.patch.object(codex.os, "stat", wraps=os.stat) as spy:
            codex.newest_files()
        self.assertIn(mock.call(path), spy.call_args_list)

    def test_a_vanishing_entry_does_not_hide_the_others(self):
        gone = self.rollout([b"{}"], "rollout-gone.jsonl")
        self.rollout([event(window(5, 300))], "rollout-kept.jsonl")
        os.makedirs(os.path.join(self.codex_home, "sessions", "2025"))
        real_stat, real_lstat = os.stat, os.lstat

        def stat(path, *args, **kwargs):
            if path == gone:
                raise FileNotFoundError(path)
            return real_stat(path, *args, **kwargs)

        def lstat(path, *args, **kwargs):
            if str(path).endswith("2025"):
                raise FileNotFoundError(path)
            return real_lstat(path, *args, **kwargs)

        with mock.patch.object(codex.os, "stat", stat), mock.patch.object(codex.os, "lstat", lstat):
            self.assertEqual(self.pcts(), (5.0, None))

    def test_linked_folders_are_not_followed(self):
        outside = os.path.join(self.home, "elsewhere")
        os.makedirs(outside)
        with open(os.path.join(outside, "rollout-x.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps(event(window(80, 300))) + "\n")
        month = os.path.join(self.codex_home, "sessions", "2026", "12")
        os.makedirs(month)
        link = os.path.join(month, "13")
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(outside, link)
        else:
            os.symlink(outside, link)
        self.assertTrue(os.path.isfile(os.path.join(link, "rollout-x.jsonl")))
        self.assertIsNone(codex.get_usage())

    def test_a_newer_reading_that_expired_hides_an_older_one(self):
        self.rollout([event(window(90, 300), age=300), event(window(95, 300, -5), age=30)])
        self.assertIsNone(codex.get_usage())

    def test_without_reset_time_only_while_fresh(self):
        self.rollout([event(window(70, 300, None), age=30)])
        self.assertEqual(self.pcts(), (70.0, None))
        self.rollout([event(window(70, 300, None), age=3600)])
        self.assertIsNone(codex.get_usage())
        line = event(window(70, 300, None))
        del line["timestamp"]  # the file time is used instead
        self.rollout([line], mtime=time.time() - 3600)
        self.assertIsNone(codex.get_usage())

    def test_prompts_are_not_parsed_or_returned(self):
        talk = {"type": "response_item", "payload": {"type": "message", "content": SECRET + ' "rate_limits"'}}
        quoted = {"type": "event_msg",
                  "payload": {"type": "user_message", "message": json.dumps(event(window(99, 300)))}}
        lookalike = {"type": "response_item",
                     "payload": {"type": "token_count", "rate_limits": {"primary": window(99, 300)}}}
        self.rollout([talk, event(window(10, 300)), quoted, lookalike])
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(codex.json, "loads", wraps=json.loads) as loads, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            u = codex.get_usage({"fresh_seconds": 600})
        self.assertEqual(u["five_hour_pct"], 10.0)
        self.assertEqual(set(u), KEYS)
        self.assertNotIn(SECRET, repr(u))
        self.assertEqual(out.getvalue() + err.getvalue(), "")
        for call in loads.call_args_list:
            self.assertIn('"token_count"', call.args[0])
            self.assertIn('"rate_limits"', call.args[0])
        self.assertFalse(os.path.exists(self.state), "nothing may be stored")

    def test_unknown_shapes_never_raise(self):
        not_account_lines = [
            b'{"rate_limits" "token_count"', b'\xff "rate_limits" "token_count"',
            b'["rate_limits","token_count"]', b"[" * 30000 + b'"rate_limits""token_count"',
            dict(event(), payload="token_count rate_limits", rate_limits=1, token_count=1),
            {"type": "event_msg", "payload": {"type": "token_count", "rate_limits": None}},
            {"type": "event_msg", "payload": {"type": "token_count", "rate_limits": [1]}}]
        unusable = [
            event(window(True, 300)), event(window(-1, 300)), event(window(float("nan"), 300)),
            event(window(10 ** 400, 300)), event(window(5, "300")), event(window(5, [300])),
            event(dict(window(5, 300), resets_at="soon"))]
        for line in not_account_lines + unusable:
            self.rollout([line])
            self.assertIsNone(codex.get_usage(), line)
        self.rollout([event(window(1, 300))] + not_account_lines)
        self.assertEqual(self.pcts(), (1.0, None))  # skipped, so the line before them still counts

    def test_only_the_tail_is_read(self):
        filler = {"type": "response_item", "payload": "x" * 1000}
        self.rollout([event(window(33, 300))] + [filler] * 600)
        self.assertIsNone(codex.get_usage())
        self.rollout([filler] * 600 + [event(window(33, 300))])
        self.assertEqual(self.pcts(), (33.0, None))

    def test_a_line_starting_at_the_tail_boundary_is_kept(self):
        line = json.dumps(event(window(44, 300))).encode()
        with mock.patch.object(codex, "TAIL_BYTES", len(line) + 1):
            self.rollout([b"earlier", line])
            self.assertEqual(self.pcts(), (44.0, None))

    def test_long_lines_are_not_parsed(self):
        self.rollout([event(window(5, 300), extra="x" * codex.MAX_LINE_BYTES)])
        self.assertIsNone(codex.get_usage())

    def test_only_newest_rollout_files_are_opened(self):
        now = time.time()
        line = event(window(80, 300))
        self.rollout([line], "rollout-old.jsonl", mtime=now - 1000)
        for i in range(codex.MAX_FILES):
            self.rollout([b"{}"], f"rollout-{i}.jsonl", mtime=now - i)
        self.assertIsNone(codex.get_usage())
        for name in ("rollout-z.jsonl.zst", "notes.jsonl"):
            self.rollout([line], name)
        self.assertIsNone(codex.get_usage())

    def test_only_the_newest_day_folders_are_searched(self):
        self.rollout([event(window(80, 300))], day="2025/1/01")
        for d in range(1, codex.MAX_DAY_FOLDERS + 1):
            os.makedirs(os.path.join(self.codex_home, "sessions", "2026", "12", f"{d:02d}"))
        self.assertIsNone(codex.get_usage())

    def test_default_folder_and_missing_folder(self):
        self.assertIsNone(codex.get_usage())
        del os.environ["CODEX_HOME"]
        self.assertEqual(codex.sessions_dir(), os.path.join(self.home, ".codex", "sessions"))
        self.assertIsNone(codex.get_usage())

    def test_read_errors_mean_unknown(self):
        self.rollout([event(window(5, 300))])
        with mock.patch.object(codex, "open", side_effect=OSError, create=True):
            self.assertIsNone(codex.get_usage())
        with mock.patch.object(codex, "newest_files", side_effect=RuntimeError):
            self.assertIsNone(codex.get_usage())
        with mock.patch.object(codex.os, "scandir", side_effect=OSError):
            self.assertIsNone(codex.get_usage())

    def test_fake_usage_as_for_claude(self):
        with mock.patch.dict(os.environ, {core.ENV_FAKE: fake(91, 4)}):
            self.assertEqual(codex.get_usage()["five_hour_pct"], 91)

    def test_no_network_process_or_login_code(self):
        with open(os.path.join(SRC, "agents_usage_guard", "providers", "codex.py"), encoding="utf-8") as f:
            text = f.read()
        for word in ("subprocess", "app-server", "urllib", "socket", "http", "auth.json", "accessToken"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
