"""Add or remove the cloud-session budget in a project. Cloud sessions read only what is committed to the
repository, so this writes into the project's .claude folder (merge-only, refuses invalid JSON)."""
import hashlib
import os
import shutil
import tempfile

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


def _check_project(project):
    if not os.path.isdir(project):
        raise ValueError("%s is not a folder" % project)
    if os.path.realpath(project) == os.path.realpath(core.home()):
        raise ValueError("this is your home folder, not a project (its .claude folder is your local setup)")


def _refuse_links(project, settings_path, folder):
    """A repository can contain links that point outside it. Following one would copy a private file into the
    project (to be committed) or write over a file elsewhere, so every path we touch must be a plain one."""
    root = os.path.realpath(project)
    ours = [os.path.dirname(settings_path), folder, settings_path]
    ours += [os.path.join(folder, name) for name in ("budget.json", "cloud_budget.py")]
    for path in ours:
        expected = os.path.join(root, os.path.relpath(path, os.path.abspath(project)))
        if os.path.islink(path) or os.path.normcase(os.path.realpath(path)) != os.path.normcase(expected):
            raise ValueError("%s is a link; nothing was changed. Replace it with a real file or folder." % path)


def _backup(settings_path):
    """Kept in our state folder, not in the project, so it cannot be committed by accident."""
    if os.path.exists(settings_path):
        name = hashlib.sha256(os.path.realpath(settings_path).encode("utf-8")).hexdigest()[:12]
        target = core.path("backups", name + "-settings.json")
        if not os.path.exists(target):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(settings_path, target)


def _write(path, obj):
    if not core.write_json_atomic(path, obj):
        raise OSError("could not write %s" % path)


def _copy(source, target):
    """Replace the file instead of writing into it: an existing hard link would change its other name too."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(target), suffix=".tmp")
    os.close(fd)
    try:
        shutil.copyfile(source, tmp)
        os.chmod(tmp, 0o644)        # mkstemp makes it owner-only; this file is meant to be committed and read
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def install(project, tool_calls=None, minutes=None):
    _check_project(project)
    settings_path, folder = _paths(project)
    _refuse_links(project, settings_path, folder)
    settings = installer.load_settings(settings_path)     # invalid JSON raises before anything is written
    budget_path = os.path.join(folder, "budget.json")
    old = core.read_json(budget_path)
    budget = {"max_tool_calls": 100, "max_minutes": 60, "warn_percent": 80}
    if isinstance(old, dict):
        budget.update({key: old[key] for key in budget if key in old})     # only our keys are written back
    if tool_calls:
        budget["max_tool_calls"] = tool_calls
    if minutes:
        budget["max_minutes"] = minutes
    for key in ("max_tool_calls", "max_minutes", "warn_percent"):
        value = budget[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ValueError("%s in %s must be a number above 0" % (key, budget_path))
    if not core.load_config()["warnings"]:     # cloud sessions cannot read your home folder
        budget["warnings"] = False
    _strip(settings)
    hooks = settings.setdefault("hooks", {})
    for event, matcher, mode in EVENTS:
        group = {"hooks": [{"type": "command", "command": command(mode), "timeout": 10}]}
        if matcher:
            group = {"matcher": matcher, **group}
        hooks.setdefault(event, []).append(group)
    os.makedirs(folder, exist_ok=True)
    _copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "cloud_budget.py"),
          os.path.join(folder, "cloud_budget.py"))
    _write(budget_path, budget)
    _backup(settings_path)
    _write(settings_path, settings)      # last: hooks never point at files that are not there
    return ["cloud budget added to %s" % settings_path,
            "limits per session: %g tool calls, %g active minutes (not your plan usage)"
            % (budget["max_tool_calls"], budget["max_minutes"]),
            "Commit and push the .claude folder: cloud sessions only see what is in the repository."]


def uninstall(project):
    _check_project(project)
    settings_path, folder = _paths(project)
    _refuse_links(project, settings_path, folder)
    lines = []
    if os.path.exists(settings_path):
        settings = installer.load_settings(settings_path)
        before = repr(settings)
        _strip(settings)
        if repr(settings) != before:
            _backup(settings_path)
            _write(settings_path, settings)
            lines.append("budget hooks removed from %s" % settings_path)
    for name in ("cloud_budget.py", "budget.json"):      # only our files; anything else stays
        target = os.path.join(folder, name)
        if os.path.exists(target):
            os.remove(target)
            lines.append("removed %s" % target)
    if os.path.isdir(folder) and not os.listdir(folder):
        os.rmdir(folder)
    return lines or ["nothing to remove"]
