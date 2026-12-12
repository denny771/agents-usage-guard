#!/usr/bin/env python3
"""agents-usage-guard: session budget for Claude Code cloud sessions.

A cloud session cannot see your account's usage percentage, so this caps each session by tool calls and
active minutes instead. It is NOT your plan usage. Standard library only, no network, no credentials.
It does nothing outside cloud sessions, and always exits 0 so a mistake here never locks you out."""
import json
import os
import re
import sys
import tempfile
import time

DEFAULTS = {"max_tool_calls": 100, "max_minutes": 60, "warn_percent": 80}
IDLE_CAP = 300          # a gap longer than this counts as this much (waiting for you is not work)
HERE = os.path.dirname(os.path.abspath(__file__))
# After the limit these still run, so finished work can be saved. No chaining or redirection.
SAVE_COMMAND = re.compile(r"^\s*git (add|commit|push|status|diff|log)\b[^;&|<>`$\n\r]*$")


def config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(HERE, "budget.json"), encoding="utf-8") as f:
            raw = json.load(f)
        for key in cfg:
            value = raw.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
                cfg[key] = value
    except Exception:
        pass
    return cfg


def state_dir():
    return os.environ.get("AUG_BUDGET_DIR") or os.path.join(tempfile.gettempdir(), "aug-cloud-budget")


def track(session, count_call, now):
    """Update this session's counters and return (tool_calls, active_minutes)."""
    os.makedirs(state_dir(), exist_ok=True)
    base = os.path.join(state_dir(), re.sub(r"[^A-Za-z0-9_-]", "_", session)[:80] or "session")
    if count_call:      # one byte per call: parallel tool calls cannot overwrite each other's count
        with open(base + ".calls", "ab") as f:
            f.write(b".")
    calls = os.path.getsize(base + ".calls") if os.path.exists(base + ".calls") else 0
    seconds, last = 0.0, now
    try:
        with open(base + ".time", encoding="utf-8") as f:
            seconds, last = (float(x) for x in f.read().split())
    except Exception:
        pass
    seconds += min(max(now - last, 0), IDLE_CAP)
    tmp = "%s.%d.tmp" % (base, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("%f %f" % (seconds, now))
    os.replace(tmp, base + ".time")
    return calls, seconds / 60.0


def decide(mode, payload, cfg, calls, minutes):
    """The hook's JSON answer, or None to allow silently."""
    used = "%d of %g tool calls, %d of %g active minutes" % (calls, cfg["max_tool_calls"], minutes,
                                                              cfg["max_minutes"])
    over = calls > cfg["max_tool_calls"] or minutes >= cfg["max_minutes"]
    if over:
        message = ("Usage guard: this cloud session reached its budget (%s). It is a per-session cap, not your "
                   "plan usage. To continue, start a new session or raise the limit in "
                   ".claude/usage-guard/budget.json." % used)
        if mode == "prompt":
            return {"decision": "block", "reason": message}
        command = (payload.get("tool_input") or {}).get("command", "")
        if payload.get("tool_name") == "Bash" and SAVE_COMMAND.match(str(command)):
            return None
        return {"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": message + " Only git add, commit, push, status, diff and log still run. "
                                        "Save the work, then stop and tell the user."}}
    share = max(calls / cfg["max_tool_calls"], minutes / cfg["max_minutes"]) * 100
    if share >= cfg["warn_percent"] and (mode == "prompt" or payload.get("tool_name") in ("Agent", "Task")):
        note = ("Usage guard: this cloud session is near its budget (%s). Keep the work focused, avoid "
                "subagents, and commit what is done." % used)
        return {"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit" if mode == "prompt" else "PreToolUse", "additionalContext": note}}
    return None


def main(argv):
    if os.environ.get("CLAUDE_CODE_REMOTE") != "true" or os.environ.get("AGENTS_USAGE_GUARD_OFF") == "1":
        return
    mode = argv[0] if argv else ""
    if mode not in ("prompt", "pretool"):
        return
    payload = json.load(sys.stdin)
    calls, minutes = track(str(payload.get("session_id") or ""), mode == "pretool", time.time())
    answer = decide(mode, payload, config(), calls, minutes)
    if answer:
        print(json.dumps(answer))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except BaseException:  # noqa: BLE001 - a hook must fail open on anything
        pass
    sys.exit(0)
