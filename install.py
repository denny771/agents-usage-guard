#!/usr/bin/env python3
"""Install / uninstall agents-usage-guard (current scaffold: Claude only). Standard library only.

  python install.py                 install files + skill, add the two hooks
  python install.py --statusline    also set the status line (only if you have none)
  python install.py --uninstall     remove our hooks/statusLine entries from settings.json
  python install.py --uninstall --purge   ...and delete the installed files

Your other settings.json keys are never changed. A backup is written to
settings.json.bak-usage-guard before the first edit.
"""
import argparse
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK_MARK = "usage-guard/guard.py"
STATUS_MARK = "usage-guard/statusline.py"
SCRIPTS = ("get_usage.py", "guard.py", "statusline.py")


def claude_dir():
    return os.path.join(os.path.expanduser("~"), ".claude")


def fwd(path):
    return path.replace("\\", "/")


def load_settings(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)  # invalid JSON raises: we refuse to touch the file
    if not isinstance(data, dict):
        raise ValueError("settings.json is not a JSON object")
    return data


def save_settings(path, data):
    backup = path + ".bak-usage-guard"
    if os.path.exists(path) and not os.path.exists(backup):
        shutil.copy2(path, backup)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def strip_ours(settings):
    """Remove only our hook entries (idempotent re-install / uninstall)."""
    hooks = settings.get("hooks")
    if isinstance(hooks, dict):
        for event in list(hooks):
            kept = []
            for group in hooks[event]:
                group["hooks"] = [h for h in group.get("hooks", [])
                                  if HOOK_MARK not in h.get("command", "")]
                if group["hooks"]:
                    kept.append(group)
            if kept:
                hooks[event] = kept
            else:
                del hooks[event]
        if not hooks:
            del settings["hooks"]
    sl = settings.get("statusLine")
    if isinstance(sl, dict) and STATUS_MARK in sl.get("command", ""):
        del settings["statusLine"]


def install(with_statusline):
    base = claude_dir()
    dest = os.path.join(base, "usage-guard")
    os.makedirs(dest, exist_ok=True)
    for name in SCRIPTS:
        shutil.copy2(os.path.join(HERE, "src", name), os.path.join(dest, name))
    cfg = os.path.join(dest, "config.json")
    if not os.path.exists(cfg):  # keep the user's thresholds on upgrade
        shutil.copy2(os.path.join(HERE, "src", "config.json"), cfg)
    skill_dir = os.path.join(base, "skills", "usage-guard")
    os.makedirs(skill_dir, exist_ok=True)
    shutil.copy2(os.path.join(HERE, "skill", "SKILL.md"), os.path.join(skill_dir, "SKILL.md"))

    settings_path = os.path.join(base, "settings.json")
    settings = load_settings(settings_path)
    strip_ours(settings)
    py = fwd(sys.executable)
    script = fwd(os.path.join(dest, "guard.py"))

    def hook(arg):
        return {"type": "command", "command": f'"{py}" "{script}" {arg}', "timeout": 10}

    hooks = settings.setdefault("hooks", {})
    hooks.setdefault("UserPromptSubmit", []).append({"hooks": [hook("prompt")]})
    hooks.setdefault("PreToolUse", []).append({"matcher": "*", "hooks": [hook("pretool")]})

    note = ""
    if with_statusline:
        if "statusLine" in settings:
            note = "statusLine already set: left unchanged."
        else:
            settings["statusLine"] = {
                "type": "command",
                "command": f'"{py}" "{fwd(os.path.join(dest, "statusline.py"))}"'}
    save_settings(settings_path, settings)
    print(f"Installed to {dest}. Hooks added to {settings_path}. {note}")
    print("Start a new Claude Code session so the hooks load.")


def uninstall(purge):
    base = claude_dir()
    settings_path = os.path.join(base, "settings.json")
    if os.path.exists(settings_path):
        settings = load_settings(settings_path)
        strip_ours(settings)
        save_settings(settings_path, settings)
    if purge:
        shutil.rmtree(os.path.join(base, "usage-guard"), ignore_errors=True)
        shutil.rmtree(os.path.join(base, "skills", "usage-guard"), ignore_errors=True)
    print("Uninstalled" + (" and purged files." if purge else " (files kept; use --purge to delete)."))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--purge", action="store_true")
    ap.add_argument("--statusline", action="store_true")
    a = ap.parse_args()
    try:
        uninstall(a.purge) if a.uninstall else install(a.statusline)
    except Exception as e:
        print(f"Error: {e}. Nothing was changed in settings.json.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
