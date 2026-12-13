#!/usr/bin/env python3
"""agents-usage-guard: session budget for Claude Code cloud sessions.

A cloud session cannot see your account's usage percentage, so this caps each session by tool calls and
active minutes instead. It is NOT your plan usage. Standard library only, no network, no credentials.
It does nothing outside cloud sessions, and always exits 0 so a mistake here never locks you out."""
import json
import os
import re
import shlex
import sys
import tempfile
import time

DEFAULTS = {"max_tool_calls": 100, "max_minutes": 60, "warn_percent": 80, "warnings": True}
IDLE_CAP = 300          # "active minutes": the time between hook calls, but a longer gap counts as this much
HERE = os.path.dirname(os.path.abspath(__file__))
# After the limit a few plain git commands still run, so finished work can be saved. This is an allow list:
# anything with shell characters, or a flag that is not named here, is refused.
SHELL_CHARS = re.compile(r"[;&|<>`$()\\\n\r]")
# Bash expands these outside quotes, so `{-f,x}`, or `*` next to a file named -f, would become a flag.
EXPANDS = re.compile(r"[{}*?\[]")
NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/-]*$")


def saves_work(command):
    if SHELL_CHARS.search(command):
        return False
    try:
        words = shlex.split(command)
        raw = shlex.split(command, posix=False)      # keeps the quotes, to see what is outside them
    except ValueError:
        return False
    if any(EXPANDS.search(w) for w in raw if w[:1] not in ("'", '"')):
        return False
    if len(words) < 2 or words[0] != "git":
        return False
    verb, args = words[1], words[2:]
    if verb == "status":
        return all(a in ("-s", "--short", "-b", "--branch") for a in args)
    if verb == "diff":
        return all(a in ("--stat", "--staged", "--cached", "--name-only") for a in args)
    if verb == "log":
        return all(a == "--oneline" or re.match(r"^-\d+$", a) for a in args)
    if verb == "add":
        return bool(args) and all(a in ("-A", "--all", "-u", "--") or not a.startswith("-") for a in args)
    if verb == "commit":
        if args[:1] == ["-a"]:
            args = args[1:]
        return len(args) == 2 and args[0] in ("-m", "-am")
    if verb == "push":      # only to origin: another "remote" can be a path or a helper that runs programs
        if args[:1] in (["-u"], ["--set-upstream"]):
            args = args[1:]
        return not args or (args[0] == "origin" and len(args) <= 2 and all(NAME.match(a) for a in args))
    return False



def config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(HERE, "budget.json"), encoding="utf-8") as f:
            raw = json.load(f)
        for key in cfg:
            value = raw.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
                cfg[key] = value
        if raw.get("warnings") is False:      # copied from `aug warnings off` by cloud install
            cfg["warnings"] = False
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
                   "plan usage. To continue, start a new session (the limit is in .claude/usage-guard/budget.json)."
                   % used)
        how = (" Other tools are refused. To save work, run one plain git command at a time: add, then "
               "commit -m \"one line\", then push origin <branch>; no $ ( ) < > ; & | characters and no unquoted * ? [ { }. "
               "Then stop and tell the user.")
        if mode == "prompt":    # never block the prompt: the user must still be able to ask for a commit
            return {"systemMessage": message,
                    "hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                           "additionalContext": message + how}}
        command = (payload.get("tool_input") or {}).get("command", "")
        if payload.get("tool_name") == "Bash" and saves_work(str(command)):
            return None
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": message + how}}
    share = max(calls / cfg["max_tool_calls"], minutes / cfg["max_minutes"]) * 100
    if cfg.get("warnings", True) and share >= cfg["warn_percent"] and (mode == "prompt" or payload.get("tool_name") in ("Agent", "Task")):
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
    session = str(payload.get("session_id") or "")
    if not session:
        return      # without an id the count would be shared between sessions: allow instead
    calls, minutes = track(session, mode == "pretool", time.time())
    answer = decide(mode, payload, config(), calls, minutes)
    if answer:
        print(json.dumps(answer))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except BaseException:  # noqa: BLE001 - a hook must fail open on anything
        pass
    sys.exit(0)
