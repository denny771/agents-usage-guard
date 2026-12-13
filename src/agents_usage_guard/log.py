"""A small rotating log of guard events, and when each hook last ran.

Only fixed words and numbers are written: never a token, prompt, tool name or input, file path, session
id, or anything else an agent sends. Nothing here may raise, so a hook cannot fail because of it."""
import os
import time

from . import core

ENV_SELFTEST = "AGENTS_USAGE_GUARD_SELFTEST"   # set by the installer's self-test, which is not a real run
MAX_BYTES = 64 * 1024                          # two files at most: guard.log and guard.log.1
RUN_RESOLUTION = 60                            # seconds; the last-run time is rewritten no more often


def log_path():
    return core.path("guard.log")


def run_path(mode):
    return core.path("snapshots", "last_run_" + mode)


def _write(line):
    if os.environ.get(ENV_SELFTEST):
        return
    try:
        p = log_path()
        try:
            size = os.path.getsize(p)
        except OSError:
            size = 0
        if size >= MAX_BYTES:
            try:
                if os.path.getsize(p) >= MAX_BYTES:      # unless another hook has just rotated it
                    os.replace(p, p + ".1")
            except OSError:            # held open elsewhere; keep writing for a while, but never without end
                if size >= 4 * MAX_BYTES:
                    return
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) + " " + line + "\n")
    except Exception:
        pass


def _pct(value):
    return f"{value:g}%" if type(value) in (int, float) else "?"


def usage_event(level, mode, usage):
    """A stop or warning the agent was given. `level` and `mode` are our own fixed words."""
    try:
        _write(f"{level} hook={mode} 5h={_pct(usage.get('five_hour_pct'))} 7d={_pct(usage.get('seven_day_pct'))}")
    except Exception:
        pass


def switch_event(state, minutes=None):
    _write(f"switch {state}" + ("" if minutes is None else f" minutes={minutes:d}"))


def hook_error(error):
    """Only the exception's class name: its message could hold a path or file content."""
    _write("error hook " + type(error).__name__)


def mark_run(mode):
    if os.environ.get(ENV_SELFTEST):
        return
    try:
        p = run_path(mode)
        try:
            if 0 <= time.time() - os.path.getmtime(p) < RUN_RESOLUTION:
                return
        except OSError:
            os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a"):
            pass
        os.utime(p)
    except Exception:
        pass


def last_run(mode):
    """Epoch of the last recorded run of this hook, or None."""
    try:
        return os.path.getmtime(run_path(mode))
    except OSError:
        return None
