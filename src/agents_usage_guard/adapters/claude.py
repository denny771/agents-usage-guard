"""Claude Code adapter: hook output formats and settings.json editing.

Output formats (from the Claude Code hooks docs; see .agents/claude/CONTEXT.md for status):
  UserPromptSubmit block  {"decision": "block", "reason": ...}
  PreToolUse block        {"continue": false, "stopReason": ..., "hookSpecificOutput":
                           {"hookEventName": "PreToolUse", "permissionDecision": "deny", ...}}
  warn                    systemMessage (user) + hookSpecificOutput.additionalContext (Claude)
"""
import os

from .. import core

HOOK_MARK = 'aug.py" hook claude'
STATUS_MARK = 'aug.py" statusline'
LEGACY_HOOK_MARK = "usage-guard/guard.py"
LEGACY_STATUS_MARK = "usage-guard/statusline.py"
MODES = ("prompt", "pretool", "posttool")

# Desktop app only: its own (undocumented) usage tool is the one live source there. The hook reads what
# the tool returns.
USAGE_TOOL = "mcp__ccd_session_mgmt__get_usage"
DESKTOP_ENTRYPOINT = "claude-desktop"
REFRESH_NOTE = ("Usage guard: its usage reading is missing or old. Call the tool " + USAGE_TOOL +
                " once now (load it with ToolSearch first if needed), then carry on with your task.")


def in_desktop_app():
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT") == DESKTOP_ENTRYPOINT


def refresh_output(mode):
    """Ask the agent to fetch a fresh reading. Allows the call."""
    event = "UserPromptSubmit" if mode == "prompt" else "PreToolUse"
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": REFRESH_NOTE}}


def settings_path():
    return os.path.join(core.home(), ".claude", "settings.json")


def skill_dir():
    return os.path.join(core.home(), ".claude", "skills", "usage-guard")


def hook_output(mode, level, details, payload):
    """Return the JSON object to print for this hook call, or None to allow silently."""
    if mode == "prompt":
        if level == "stop":
            return {"decision": "block", "reason": core.stop_message(details)}
        if level == "warn":
            note = core.WARN_NOTE.format(details[0])
            return {"systemMessage": note,
                    "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": note}}
        return None
    tool = payload.get("tool_name") if isinstance(payload, dict) else None
    if tool == USAGE_TOOL:
        return None  # never block the tool that reports usage
    if level == "stop":
        msg = core.stop_message(details)
        return {"continue": False, "stopReason": msg,
                "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": msg + " Stop working now and tell the user."}}
    if level == "warn" and tool in ("Agent", "Task"):
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                       "additionalContext": core.WARN_NOTE.format(details[0])}}
    return None


# ---------- settings.json editing (merge-only) ----------

def _fwd(p):
    return p.replace("\\", "/")


def hook_command(python, script, mode):
    # `|| true` is a backstop: a missing script exits 2, and exit 2 would block every prompt and tool call.
    return f'"{_fwd(python)}" "{_fwd(script)}" hook claude {mode} || true'


def statusline_command(python, script):
    return f'"{_fwd(python)}" "{_fwd(script)}" statusline'


def is_ours(command):
    c = command or ""
    return HOOK_MARK in c or LEGACY_HOOK_MARK in c


def strip_ours(settings):
    """Remove only our hook and status line entries (new and legacy). Returns True if a legacy
    status line was removed, so the caller can restore a status line in its place."""
    hooks = settings.get("hooks")
    if isinstance(hooks, dict):
        for event in list(hooks):
            groups = hooks[event]
            if not isinstance(groups, list):
                continue
            kept = []
            for g in groups:
                if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                    g["hooks"] = [h for h in g["hooks"] if not (isinstance(h, dict) and is_ours(h.get("command")))]
                    if g["hooks"]:
                        kept.append(g)
                else:
                    kept.append(g)
            if kept:
                hooks[event] = kept
            else:
                del hooks[event]
        if not hooks:
            del settings["hooks"]
    sl = settings.get("statusLine")
    cmd = sl.get("command", "") if isinstance(sl, dict) else ""
    if STATUS_MARK in cmd or LEGACY_STATUS_MARK in cmd:
        del settings["statusLine"]
        return True
    return False


def add_hooks(settings, python, script):
    hooks = settings.setdefault("hooks", {})
    for event, matcher, mode in (("UserPromptSubmit", None, "prompt"), ("PreToolUse", "*", "pretool"),
                                 ("PostToolUse", USAGE_TOOL, "posttool")):
        group = {"hooks": [{"type": "command", "command": hook_command(python, script, mode), "timeout": 10}]}
        if matcher:
            group = {"matcher": matcher, **group}
        hooks.setdefault(event, []).append(group)


def installed_commands(settings):
    """Our hook commands currently in settings, as (event, command)."""
    out = []
    hooks = settings.get("hooks") if isinstance(settings, dict) else None
    for event, groups in (hooks or {}).items():
        for g in groups if isinstance(groups, list) else []:
            for h in (g.get("hooks") or []) if isinstance(g, dict) else []:
                if isinstance(h, dict) and is_ours(h.get("command")):
                    out.append((event, h["command"]))
    return out
