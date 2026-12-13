"""Codex usage provider: rate limits from local Codex session files only. Not wired into the guard yet.

The session file format is UNDOCUMENTED and unverified on a real install (see .agents/codex/CONTEXT.md):
a Codex update may change it, and then the answer is "unknown" (allow).

Session files hold prompts and replies, so only a bounded tail of the newest files is read, only lines
that carry rate limits are parsed, and only percentages, reset times and the line's own time are kept.
Nothing is written, printed or sent, and no other file in the Codex folder is opened.
"""
import json
import math
import os
import time

from .. import core
from .claude import _fake, merge, reading, usable

SOURCE = "codex_sessions"
TAIL_BYTES = 512 * 1024     # read from the end of each file
MAX_FILES = 5               # newest files by modification time
MAX_DAY_FOLDERS = 31        # newest YYYY/MM/DD folders searched; a resumed session stays in its old one
MAX_LINE_BYTES = 64 * 1024  # a rate limit line is small; longer lines are not parsed
WINDOW_MINUTES = {300: "five", 10080: "seven"}


def sessions_dir():
    root = os.environ.get("CODEX_HOME") or os.path.join(core.home(), ".codex")
    return os.path.join(root, "sessions")


def _number_dirs(parent):
    """Subfolders with numeric names, highest first. Links are not followed."""
    try:
        with os.scandir(parent) as entries:
            found = [(int(e.name), e.path) for e in entries
                     if e.name.isdecimal() and e.is_dir(follow_symlinks=False)]
    except (OSError, ValueError):
        return []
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
                    if e.name.startswith("rollout-") and e.name.endswith(".jsonl") \
                            and e.is_file(follow_symlinks=False):
                        files.append((e.stat().st_mtime, e.path))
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


def _parse_line(line, fallback_time):
    """{"five"/"seven": reading} from one token_count line, or {} for anything else."""
    if len(line) > MAX_LINE_BYTES or b'"rate_limits"' not in line or b'"token_count"' not in line:
        return {}
    try:
        d = json.loads(line.decode("utf-8"))
        payload = d["payload"]
        if d["type"] != "event_msg" or payload["type"] != "token_count":
            return {}
        limits = payload["rate_limits"]
        if limits.get("limit_id") not in (None, "codex"):
            return {}  # a limit for one model, not the account's
        observed = core.to_epoch(d.get("timestamp"))
        if observed is None:
            observed = fallback_time
        out = {}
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
                reset = _value(reset, 1e11)
                if reset is None:
                    continue  # unknown shape of reset time: do not guess how long this holds
            args = (pct, reset, None, None) if key == "five" else (None, None, pct, reset)
            out[key] = reading(*args, SOURCE, observed)
        return out
    except Exception:
        return {}


def latest_readings():
    """The newest reading of each window across the newest files.

    Newest wins (not highest): each line is the server's own account-wide figure at that moment, and a
    reading taken before an early reset or an account change must not outlive it."""
    best = {}
    for mtime, path in newest_files():
        try:
            lines = _tail_lines(path)
        except OSError:
            continue
        found = set()
        for line in reversed(lines):
            for key, r in _parse_line(line, mtime).items():
                if key in found:
                    continue
                found.add(key)
                if key not in best or r["observed_at"] > best[key]["observed_at"]:
                    best[key] = r
            if len(found) == len(WINDOW_MINUTES):
                break
    return best


def get_usage(cfg=None, now=None):
    """Usage dict in the same shape as the Claude provider, or None for unknown. Never raises."""
    try:
        is_fake, fake = _fake()
        if is_fake:
            return fake
        cfg = cfg or core.load_config()
        now = now or time.time()
        rs = [usable(r, now, cfg["fresh_seconds"]) for r in latest_readings().values()]
        return merge([r for r in rs if r])
    except Exception:
        return None
