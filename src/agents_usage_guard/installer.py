"""Install / uninstall for Claude Code. Merge-only edits, backup first, refuses invalid JSON.

Order matters: copy the new app, rewrite settings.json, and only then remove anything from the
legacy prototype install. A settings.json that points at a missing script must never be left behind
(a missing script exits 2, which blocks every prompt and tool call)."""
import json
import os
import shutil
import subprocess
import sys

from . import core, log
from .adapters import claude as adapter


def source_root():
    """The `src` folder that holds aug.py and the package."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def app_dir():
    return core.path("app")


def aug_script():
    return os.path.join(app_dir(), "aug.py")


def copy_app():
    src, dst = source_root(), app_dir()
    if os.path.realpath(src) == os.path.realpath(dst):
        return
    os.makedirs(dst, exist_ok=True)
    shutil.copy2(os.path.join(src, "aug.py"), os.path.join(dst, "aug.py"))
    shutil.copytree(os.path.join(src, "agents_usage_guard"), os.path.join(dst, "agents_usage_guard"),
                    dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def ensure_config():
    """Create config.json if missing, carrying over thresholds from the legacy prototype."""
    target = core.path("config.json")
    if os.path.exists(target):
        return "kept existing config"
    cfg = core.default_config_dict()
    legacy = core.read_json(os.path.join(core.legacy_dir(), "config.json"))
    note = "created default config"
    if isinstance(legacy, dict):
        a = cfg["agents"]["claude"]
        for old, new in (("stop_five_hour_pct", "stop_5h"), ("stop_seven_day_pct", "stop_7d"),
                         ("warn_pct", "warn_5h"), ("warn_pct", "warn_7d")):
            if core._pct(legacy.get(old), None) is not None:
                a[new] = legacy[old]
        note = "migrated thresholds from the legacy install"
    core.write_json_atomic(target, cfg)
    return note


def write_skill():
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "SKILL.md")
    dst = os.path.join(adapter.skill_dir(), "SKILL.md")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)


def load_settings(p):
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        data = json.load(f)  # invalid JSON raises: we never touch such a file
    if not isinstance(data, dict):
        raise ValueError("settings.json is not a JSON object")
    return data


def save_settings(p, data):
    backup = p + ".bak-usage-guard"
    if os.path.exists(p) and not os.path.exists(backup):
        shutil.copy2(p, backup)
    core.write_json_atomic(p, data)


LEGACY_STUBS = {
    "guard.py": "hooks.run_hook('claude', sys.argv[1] if len(sys.argv) > 1 else '')",
    "statusline.py": "hooks.run_statusline()",
    "get_usage.py": "print('unknown')",
}
STUB_TEMPLATE = """# legacy stub: sessions started before the upgrade still call this file. It forwards to the new
# program and always exits 0 (a missing script would exit 2 and block every prompt and tool call).
# Safe to delete once all Claude Code sessions have been restarted.
import os, sys
try:
    sys.path.insert(0, os.path.join(os.path.expanduser("~"), ".agents-usage-guard", "app"))
    from agents_usage_guard import hooks
    {call}
except BaseException:
    pass
sys.exit(0)
"""


def cleanup_legacy():
    """Replace old scripts with fail-open forwarding stubs (never delete them: sessions that loaded the
    old hook commands before the upgrade would otherwise hit a missing script and be blocked)."""
    done = []
    ld = core.legacy_dir()
    for name, call in LEGACY_STUBS.items():
        f = os.path.join(ld, name)
        if os.path.exists(f):
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(STUB_TEMPLATE.format(call=call))
            done.append(f"{name} (now a forwarding stub)")
    for name in ("cache.json", "statusline_snapshot.json"):
        f = os.path.join(ld, name)
        if os.path.exists(f):
            os.remove(f)
            done.append(name)
    cfg = os.path.join(ld, "config.json")
    if os.path.exists(cfg):
        os.replace(cfg, cfg + ".migrated")
        done.append("config.json (renamed to .migrated)")
    return done  # the legacy `override` file is kept: it is still honored as an alias


def run_command(command, fake):
    env = dict(os.environ)
    env[core.ENV_FAKE] = fake
    env[log.ENV_SELFTEST] = "1"              # a made-up 99% must not reach the log or "last hook run"
    env.pop(core.LEGACY_ENV_FAKE, None)
    env.pop(core.ENV_OFF, None)
    env.pop(core.LEGACY_ENV_OFF, None)
    env.pop("CLAUDE_CODE_ENTRYPOINT", None)  # the self-test must not ask for a usage refresh
    # The command ends in `|| true`. On Windows, cmd would look for `true` in the current folder first, so
    # run from home and tell cmd not to search the current folder at all.
    env["NoDefaultCurrentDirectoryInExePath"] = "1"
    return subprocess.run(command, shell=True, input='{"tool_name": "Bash"}', capture_output=True,
                          text=True, env=env, timeout=30, cwd=core.home())


def self_test(command):
    """Run the exact installed command: unknown usage must allow, high usage must deny."""
    ok = run_command(command, "unknown")
    if ok.returncode != 0 or ok.stdout.strip():
        return False, f"allow test failed (exit {ok.returncode})"
    if core.override_reason() or not core.load_config()["enabled"]:
        return True, "installed command allows on unknown usage (deny test skipped: guard is switched off)"
    high = run_command(command, json.dumps({"five_hour_pct": 99, "seven_day_pct": 10}))
    if high.returncode != 0 or '"deny"' not in high.stdout:
        return False, f"deny test failed (exit {high.returncode})"
    return True, "installed command allows on unknown usage and denies at 99%"


def install_claude(with_statusline=False):
    py = sys.executable
    sp = adapter.settings_path()
    settings = load_settings(sp)
    lines = []

    copy_app()
    lines.append(f"app copied to {app_dir()}")
    lines.append(ensure_config())
    write_skill()
    lines.append(f"skill installed to {adapter.skill_dir()}")

    had_status = adapter.strip_ours(settings)
    adapter.add_hooks(settings, py, aug_script())
    if (with_statusline or had_status) and "statusLine" not in settings:
        settings["statusLine"] = {"type": "command", "command": adapter.statusline_command(py, aug_script())}
        lines.append("status line set")
    elif with_statusline:
        lines.append("status line already set by something else: left unchanged")
    save_settings(sp, settings)
    lines.append(f"hooks written to {sp} (backup: settings.json.bak-usage-guard)")

    removed = cleanup_legacy()
    if removed:
        lines.append("legacy files: " + ", ".join(removed))

    cmd = [c for e, c in adapter.installed_commands(settings) if e == "PreToolUse"][0]
    ok, msg = self_test(cmd)
    lines.append(("self-test passed: " if ok else "SELF-TEST FAILED: ") + msg)
    lines.append("Start a new Claude Code session so the hooks load.")
    return ok, lines


def uninstall_claude(purge=False):
    lines = []
    sp = adapter.settings_path()
    if os.path.exists(sp):
        settings = load_settings(sp)
        adapter.strip_ours(settings)
        save_settings(sp, settings)
        lines.append("hook and status line entries removed from settings.json")
    sk = os.path.join(adapter.skill_dir(), "SKILL.md")
    if os.path.exists(sk):
        shutil.rmtree(adapter.skill_dir(), ignore_errors=True)
        lines.append("skill removed")
    if purge:
        shutil.rmtree(core.state_dir(), ignore_errors=True)
        shutil.rmtree(core.legacy_dir(), ignore_errors=True)
        lines.append("state files purged")
    else:
        lines.append(f"files kept in {core.state_dir()} (use --purge to delete)")
    return lines
