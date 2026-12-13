"""Codex usage provider: rate limits from local Codex session files only. Not wired into the guard yet.

The session file format is UNDOCUMENTED and unverified on a real install (see .agents/codex/CONTEXT.md):
a Codex update may change it, and then the answer is "unknown" (allow).

Session files hold prompts and replies, so only a bounded tail of the newest files is read, only lines
that carry rate limits are parsed, and only percentages, reset times and the line's own time are kept.
The newest account-wide line is the whole answer; older lines never fill in what it lacks.
Nothing is written, printed or sent, and no other file in the Codex folder is opened.
"""
import json
import math
import os
import stat
import time

from .. import core
from .claude import _fake, merge, reading, usable

SOURCE = "codex_sessions"
TAIL_BYTES = 512 * 1024     # read from the end of each file
MAX_FILES = 5               # newest files by modification time
MAX_DAY_FOLDERS = 31        # newest YYYY/MM/DD folders searched; a resumed session stays in its old one
MAX_LINE_BYTES = 64 * 1024  # a rate limit line is small; longer lines are not parsed
SLACK_SECONDS = 300         # allowed clock and rounding error
WINDOW_MINUTES = {300: "five", 10080: "seven"}


def sessions_dir():
    root = os.environ.get("CODEX_HOME") or os.path.join(core.home(), ".codex")
    return os.path.join(root, "sessions")


def _is_reparse_point(path):
    """True for a Windows junction or other reparse point, which is_dir(follow_symlinks=False) lets
    through. Always False elsewhere."""
    attributes = getattr(os.lstat(path), "st_file_attributes", 0)
    return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _number_dirs(parent):
    """Subfolders with numeric names, highest first. Links and junctions are not followed."""
    found = []
    try:
        with os.scandir(parent) as entries:
            for e in entries:
                try:
                    if e.name.isdecimal() and e.is_dir(follow_symlinks=False) \
                            and not _is_reparse_point(e.path):
                        found.append((int(e.name), e.path))
                except (OSError, ValueError):
                    continue
    except OSError:
        pass
    return [p for _, p in sorted(found, reverse=True)]


def _day_dirs():
    for year in _number_dirs(sessions_dir()):
        for month in _number_dirs(year):
            yield from _number_dirs(month)


def newest_files():
    """(mtime, path) of the most recently written session files. Compressed files are skipped."""
    files = []
    for count, day in enumerate(_day_dirs()):
        if count >= MAX_DAY_FOLDERS:
            break
        try:
            with os.scandir(day) as entries:
                for e in entries:
                    try:
                        if e.name.startswith("rollout-") and e.name.endswith(".jsonl") \
                                and e.is_file(follow_symlinks=False):
                            # Not e.stat(): Windows lists an old time while a file is held open.
                            files.append((os.stat(e.path).st_mtime, e.path))
                    except OSError:
                        continue
        except OSError:
            continue
    return sorted(files, reverse=True)[:MAX_FILES]


def _tail_lines(path):
    with open(path, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        start = max(0, size - TAIL_BYTES)
        # One byte earlier, so that the first piece is always the part of a line to throw away.
        f.seek(max(0, start - 1))
        lines = f.read(TAIL_BYTES + 1).split(b"\n")
    return lines[1:] if start else lines


def _value(value, limit):
    """A finite JSON number from 0 to limit, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return float(value) if 0 <= value <= limit and math.isfinite(value) else None
    except Exception:
        return None


def _parse_line(line, mtime, now):
    """(observed_at, {"five"/"seven": (percent, reset)}) from an account-wide token_count line, or None
    for any other line. An account-wide line with no window we know gives an empty dict."""
    if len(line) > MAX_LINE_BYTES or b'"rate_limits"' not in line or b'"token_count"' not in line:
        return None
    try:
        d = json.loads(line.decode("utf-8"))
        payload = d["payload"]
        if d["type"] != "event_msg" or payload["type"] != "token_count":
            return None
        limits = payload["rate_limits"]
        if limits.get("limit_id") not in (None, "codex"):
            return None  # a limit for one model, not the account's
        observed = core.to_epoch(d.get("timestamp"))
        if observed is None or not math.isfinite(observed) or not 0 <= observed <= now + SLACK_SECONDS:
            observed = mtime
        observed = min(observed, now)
    except Exception:
        return None
    windows = {}
    for slot in ("primary", "secondary"):
        w = limits.get(slot)
        if not isinstance(w, dict):
            continue
        minutes = _value(w.get("window_minutes"), 10080)
        key = WINDOW_MINUTES.get(minutes)  # by length, not by slot
        pct = _value(w.get("used_percent"), 1e6)
        if key is None or pct is None:
            continue
        reset = w.get("resets_at")
        if reset is not None:
            # A window cannot end later than one window length after it was seen.
            reset = _value(reset, observed + minutes * 60 + SLACK_SECONDS)
            if reset is None:
                continue  # unknown reset time: do not guess how long this holds
        windows[key] = (pct, reset)
    return observed, windows


def latest_snapshot(now):
    """The newest account-wide line across the newest files, as one reading, or None.

    That line is the whole answer: a window it lacks is unknown, never filled in from an older line,
    so that an old high value cannot outlive an early reset or an account or plan change."""
    best = None
    for mtime, path in newest_files():
        try:
            lines = _tail_lines(path)
        except OSError:
            continue
        for line in reversed(lines):
            found = _parse_line(line, mtime, now)
            if found is not None:
                if best is None or found[0] > best[0]:
                    best = found
                break
    if best is None:
        return None
    observed, windows = best
    five, seven = windows.get("five", (None, None)), windows.get("seven", (None, None))
    return reading(*five, *seven, SOURCE, observed)


def get_usage(cfg=None, now=None):
    """Usage dict in the same shape as the Claude provider, or None for unknown. Never raises."""
    try:
        is_fake, fake = _fake()
        if is_fake:
            return fake
        cfg = cfg or core.load_config()
        now = now or time.time()
        r = latest_snapshot(now)
        r = usable(r, now, cfg["fresh_seconds"]) if r else None
        return merge([r]) if r else None
    except Exception:
        return None
