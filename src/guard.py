#!/usr/bin/env python3
"""Claude Code hook: pause Claude Code when subscription usage is high.

Usage in settings.json hooks:  guard.py prompt   (UserPromptSubmit)
                               guard.py pretool  (PreToolUse, matcher "*")
Allows everything when usage is unknown, or when overridden by
CLAUDE_GUARD_OFF=1 or the file ~/.claude/usage-guard/override.
Any internal error -> exit 0 with no output (= allow).
"""
import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import get_usage  # noqa: E402

OVERRIDE_FILE = os.path.join(get_usage.DIR, "override")


def fmt_reset(iso_str):
    ts = get_usage.to_epoch(iso_str)
    if not ts:
        return "unknown"
    mins = max(0, int((ts - time.time()) // 60))
    local = datetime.fromtimestamp(ts).strftime("%a %H:%M")
    return f"{local} local time (in {mins // 60}h {mins % 60:02d}m)"


def evaluate(u, cfg):
    """Return (level, details) where level is 'ok', 'warn' or 'stop'."""
    five, seven = u.get("five_hour_pct"), u.get("seven_day_pct")
    over = []
    if five is not None and five >= cfg["stop_five_hour_pct"]:
        over.append(f"5-hour session usage is {five:g}% (limit {cfg['stop_five_hour_pct']}%), "
                    f"resets {fmt_reset(u.get('five_hour_resets_at'))}")
    if seven is not None and seven >= cfg["stop_seven_day_pct"]:
        over.append(f"weekly usage is {seven:g}% (limit {cfg['stop_seven_day_pct']}%), "
                    f"resets {fmt_reset(u.get('seven_day_resets_at'))}")
    if over:
        return "stop", over
    if any(p is not None and p >= cfg["warn_pct"] for p in (five, seven)):
        return "warn", [f"5-hour {five if five is not None else '?'}%, weekly {seven if seven is not None else '?'}%"]
    return "ok", []


def stop_message(details):
    return ("Usage guard: Claude Code is paused to save your remaining quota for claude.ai chats. "
            + "; ".join(details)
            + ". To continue anyway, create the file ~/.claude/usage-guard/override "
              "(or set CLAUDE_GUARD_OFF=1) and delete it when done.")


WARN_NOTE = ("Usage guard: subscription usage is elevated ({}). Conserve quota: do not launch "
             "parallel or multiple subagents, use a cheaper model (haiku or sonnet) for any "
             "subagent, and keep the work focused.")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "pretool"
    try:
        payload = json.load(sys.stdin)
    except Exception:
        payload = {}

    if os.environ.get("CLAUDE_GUARD_OFF") == "1" or os.path.exists(OVERRIDE_FILE):
        return
    u = get_usage.get_usage()
    if not u:
        return  # unknown -> allow
    level, details = evaluate(u, get_usage.load_config())

    out = None
    if mode == "prompt":
        if level == "stop":
            out = {"decision": "block", "reason": stop_message(details)}
        elif level == "warn":
            note = WARN_NOTE.format(details[0])
            out = {"systemMessage": note,
                   "hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                          "additionalContext": note}}
    else:
        if level == "stop":
            msg = stop_message(details)
            out = {"continue": False, "stopReason": msg,
                   "hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "permissionDecision": "deny",
                                          "permissionDecisionReason": msg + " Stop working now and tell the user."}}
        elif level == "warn" and payload.get("tool_name") in ("Agent", "Task"):
            out = {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "additionalContext": WARN_NOTE.format(details[0])}}
    if out:
        print(json.dumps(out))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
