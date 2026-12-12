"""Add or remove the cloud-session budget in a project. Cloud sessions read only what is committed to the
repository, so this writes into the project's .claude folder (merge-only, refuses invalid JSON)."""
import os
import shutil

from . import core, installer

MARK = ".claude/usage-guard/cloud_budget.py"
EVENTS = (("UserPromptSubmit", None, "prompt"), ("PreToolUse", "*", "pretool"))


def command(mode):
    # The test keeps local sessions from even starting Python; `|| true` means a problem never blocks.
    return ('test "$CLAUDE_CODE_REMOTE" = true && python3 "$CLAUDE_PROJECT_DIR/%s" %s || true' % (MARK, mode))


def _paths(project):
    claude = os.path.join(os.path.abspath(project), ".claude")
    return os.path.join(claude, "settings.json"), os.path.join(claude, "usage-guard")


def _strip(settings):
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return
    for event in list(hooks):
        if not isinstance(hooks[event], list):
            continue
        kept = []
        for group in hooks[event]:
            if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                mine = [h for h in group["hooks"] if isinstance(h, dict) and MARK in str(h.get("command"))]
                group["hooks"] = [h for h in group["hooks"] if h not in mine]
                if mine and not group["hooks"]:
                    continue
            kept.append(group)
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if not hooks:
        del settings["hooks"]


def install(project, tool_calls=None, minutes=None):
    if not os.path.isdir(project):
        raise ValueError("%s is not a folder" % project)
    settings_path, folder = _paths(project)
    settings = installer.load_settings(settings_path)     # invalid JSON raises before anything is written
    os.makedirs(folder, exist_ok=True)
    shutil.copyfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "cloud_budget.py"),
                    os.path.join(folder, "cloud_budget.py"))
    budget_path = os.path.join(folder, "budget.json")
    old = core.read_json(budget_path)
    budget = {"max_tool_calls": 100, "max_minutes": 60, "warn_percent": 80}
    budget.update(old if isinstance(old, dict) else {})
    if tool_calls:
        budget["max_tool_calls"] = tool_calls
    if minutes:
        budget["max_minutes"] = minutes
    core.write_json_atomic(budget_path, budget)
    _strip(settings)
    hooks = settings.setdefault("hooks", {})
    for event, matcher, mode in EVENTS:
        group = {"hooks": [{"type": "command", "command": command(mode), "timeout": 10}]}
        if matcher:
            group = {"matcher": matcher, **group}
        hooks.setdefault(event, []).append(group)
    core.write_json_atomic(settings_path, settings)
    return ["cloud budget added to %s" % settings_path,
            "limits per session: %g tool calls, %g active minutes (not your plan usage)"
            % (budget["max_tool_calls"], budget["max_minutes"]),
            "Commit and push the .claude folder: cloud sessions only see what is in the repository."]


def uninstall(project):
    settings_path, folder = _paths(project)
    lines = []
    if os.path.exists(settings_path):
        settings = installer.load_settings(settings_path)
        _strip(settings)
        core.write_json_atomic(settings_path, settings)
        lines.append("budget hooks removed from %s" % settings_path)
    if os.path.isdir(folder):
        shutil.rmtree(folder)
        lines.append("removed %s" % folder)
    return lines or ["nothing to remove"]
