"""Command line: usage, status, on, off, set, install, uninstall, doctor."""
import argparse
import json
import os
import sys
import time

from . import __version__, cloud, core, installer
from .adapters import claude as adapter
from .providers import claude as provider


def _read_settings():
    try:
        return installer.load_settings(adapter.settings_path())
    except Exception:
        return None


def cmd_usage(args):
    u = provider.get_usage()
    if not u:
        # the desktop app reads its percentages elsewhere, so the setting is reported here too
        print("unknown" if core.load_config()["warnings"] else "unknown (warnings off)")
        return 0
    out = {k: v for k, v in u.items() if k != "observed_at"}
    out["warnings"] = core.load_config()["warnings"]      # the bundled skill reads this
    print(json.dumps(out))
    return 0


def _age(observed_at, now):
    s = max(0, int(now - observed_at))
    return f"{s // 3600}h {s % 3600 // 60:02d}m old" if s >= 3600 else f"{s // 60}m old"


def cmd_status(args):
    cfg = core.load_config()
    reason = core.override_reason()
    now = time.time()
    print(f"agents-usage-guard {__version__}   state: {core.state_dir()}")
    if reason:
        print(f"guard: OFF ({reason})")
    elif not cfg["enabled"]:
        print("guard: OFF (disabled in config)")
    else:
        print("guard: ON")
    print("warnings: " + ("on" if cfg["warnings"] else "off (the stop limits still apply)"))
    settings = _read_settings()
    for name, a in cfg["agents"].items():
        installed = bool(settings and [c for _, c in adapter.installed_commands(settings) if adapter.HOOK_MARK in c])
        print(f"\n{name}: {'enabled' if a['enabled'] else 'disabled'}, hooks {'installed' if installed else 'NOT installed'}")
        print(f"  stop at 5h >= {a['stop_5h']:g}%, 7d >= {a['stop_7d']:g}%; warn at {a['warn']:g}%"
              + ("" if cfg["warnings"] else " (warnings off)"))
        u = provider.get_usage(cfg)
        if not u:
            print("  usage: unknown (every call is allowed). Run `doctor` to see why.")
            continue
        level, _ = core.evaluate(u, a)
        f, s = u["five_hour_pct"], u["seven_day_pct"]
        print(f"  usage: 5h {'?' if f is None else f'{f:g}%'}, 7d {'?' if s is None else f'{s:g}%'}"
              f"  (source {u['source']}, {_age(u['observed_at'], now)})  -> {level.upper()}")
    return 0


def cmd_on(args):
    removed = []
    for p in core.override_files():
        if os.path.exists(p):
            os.remove(p)
            removed.append(p)
    print("Guard ON. Removed: " + ", ".join(removed) if removed else "Guard ON (no override file was set).")
    for var in (core.ENV_OFF, core.LEGACY_ENV_OFF):
        if os.environ.get(var) == "1":
            print(f"Note: {var}=1 is set in this environment and still disables the guard.")
    return 0


def cmd_off(args):
    p = core.path("override")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "a").close()
    print(f"Guard OFF: created {p}. Run `aug on` to turn it back on.")
    return 0


KEYS = {"5h": "stop_5h", "7d": "stop_7d", "warn": "warn", "enabled": "enabled"}


def cmd_set(args):
    key = KEYS[args.key]
    if key == "enabled":
        if args.value not in ("on", "off"):
            print(f"{args.key} takes on or off.", file=sys.stderr)
            return 2
        value = args.value == "on"
    else:
        try:
            value = float(args.value)
        except ValueError:
            value = None
        if value is None or not 1 <= value <= 100:
            print("Value must be a number from 1 to 100.", file=sys.stderr)
            return 2
        value = int(value) if value == int(value) else value
    raw = _raw_config()
    raw.setdefault("agents", {}).setdefault(args.agent, dict(core.DEFAULT_AGENT))[key] = value
    if not _save_config(raw):
        return 1
    print(f"{args.agent}.{key} = {value}")
    return 0


def _raw_config():
    raw = core.read_json(core.path("config.json"))
    return raw if isinstance(raw, dict) else core.default_config_dict()


def _save_config(raw):
    if core.write_json_atomic(core.path("config.json"), raw):
        return True
    print("Could not write config.json.", file=sys.stderr)
    return False


def cmd_warnings(args):
    raw = _raw_config()
    raw["warnings"] = args.value == "on"
    if not _save_config(raw):
        return 1
    print(f"warnings = {args.value}" + ("" if raw["warnings"] else " (the stop limits still apply)"))
    print("Projects with the cloud budget keep their own copy: run `cloud install` there again and commit.")
    return 0


def cmd_install(args):
    try:
        ok, lines = installer.install_claude(args.statusline)
    except Exception as e:
        print(f"Error: {type(e).__name__}: {e}. settings.json was not changed.", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0 if ok else 1


def cmd_uninstall(args):
    try:
        print("\n".join(installer.uninstall_claude(args.purge)))
    except Exception as e:
        print(f"Error: {type(e).__name__}: {e}. settings.json was not changed.", file=sys.stderr)
        return 1
    return 0


def _positive(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def cmd_cloud(args):
    try:
        if args.action == "install":
            lines = cloud.install(args.project, args.tool_calls, args.minutes)
        else:
            lines = cloud.uninstall(args.project)
    except Exception as e:
        print(f"Error: {type(e).__name__}: {e}. Check the project's .claude folder.", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


def cmd_doctor(args):
    def line(level, text):
        print(f"[{level}] {text}")

    now = time.time()
    cfg = core.load_config()
    line("ok" if sys.version_info >= (3, 9) else "warn", f"python {sys.version.split()[0]} ({sys.executable})")
    try:
        os.makedirs(core.state_dir(), exist_ok=True)
        probe = core.path(".write-test")
        open(probe, "w").close()
        os.remove(probe)
        line("ok", f"state dir writable: {core.state_dir()}")
    except Exception:
        line("fail", f"state dir not writable: {core.state_dir()}")
    for w in core.config_warnings():
        line("warn", w)
    if not cfg["warnings"]:
        line("ok", "warnings: off (the stop limits still apply)")
    reason = core.override_reason()
    line("warn" if reason else "ok", f"switch: OFF via {reason}" if reason else "switch: guard is ON")
    line("ok" if os.path.exists(installer.aug_script()) else "warn", f"app installed at {installer.app_dir()}")

    settings = _read_settings()
    if settings is None:
        line("fail", f"{adapter.settings_path()} is not valid JSON (installer will not touch it)")
    else:
        cmds = adapter.installed_commands(settings)
        if not cmds:
            line("warn", "no hooks installed in Claude settings.json (run install)")
        for event, c in cmds:
            if adapter.LEGACY_HOOK_MARK in c:
                line("warn", f"{event}: legacy entry from the prototype; run install to migrate")
            elif not os.path.exists(installer.aug_script()):
                line("fail", f"{event}: script is missing; the command fails open but guards nothing")
            else:
                ok, msg = installer.self_test(c) if event == "PreToolUse" else (True, "present")
                line("ok" if ok else "fail", f"{event}: {msg}")
    legacy_guard = os.path.join(core.legacy_dir(), "guard.py")
    if os.path.exists(legacy_guard):
        try:
            with open(legacy_guard, encoding="utf-8") as f:
                is_stub = "legacy stub" in f.read()
        except Exception:
            is_stub = False
        if is_stub:
            line("info", "legacy forwarding stubs in ~/.claude/usage-guard keep old open sessions working; "
                         "delete that folder after restarting all Claude Code sessions")
        else:
            line("warn", "legacy prototype files still in ~/.claude/usage-guard (run install to migrate)")

    live = 0
    for name, r in provider.candidates(cfg, now):
        if not r:
            line("info", f"source {name}: nothing found")
            continue
        u = provider.usable(r, now, cfg["fresh_seconds"])
        if u:
            live += 1
            line("ok", f"source {name}: usable ({_age(r['observed_at'], now)})")
        else:
            line("warn", f"source {name}: found but not usable ({_age(r['observed_at'], now)}; window over or no reset time)")
    tool = provider.from_desktop_tool(now)
    if tool and (tool["five"] is None or tool["seven"] is None):
        line("warn", "desktop usage tool: the 5-hour or weekly window is missing, so that limit is not "
                     "checked from this source")
    if not live:
        line("warn", "no live usage source: the guard sees nothing and allows everything. "
                     "Desktop app: ask Claude to call its usage tool. Terminal CLI: `python install.py --statusline`.")
    return 0


def cmd_dashboard(args):
    from . import dashboard      # only here: the hooks must never pay for the web server
    if args.action == "open":
        return dashboard.serve()
    if not dashboard.set_enabled(args.action == "on"):
        print("Could not change config.json (is it valid JSON?).", file=sys.stderr)
        return 1
    print("dashboard = on. Run `aug dashboard` to open it." if args.action == "on"
          else "dashboard = off. A running one stops within a few seconds.")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="aug", description="agents-usage-guard: hard stop for coding agents at a usage %")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("usage", help="print current usage as JSON (or 'unknown')").set_defaults(fn=cmd_usage)
    sub.add_parser("status", help="show switch, thresholds and usage").set_defaults(fn=cmd_status)
    sub.add_parser("on", help="turn the guard on (remove override files)").set_defaults(fn=cmd_on)
    sub.add_parser("off", help="turn the guard off (create override file)").set_defaults(fn=cmd_off)
    s = sub.add_parser("set", help="change a setting, e.g. aug set claude 5h 70")
    s.add_argument("agent", choices=core.AGENTS)
    s.add_argument("key", choices=sorted(KEYS))
    s.add_argument("value")
    s.set_defaults(fn=cmd_set)
    w = sub.add_parser("warnings", help="usage warnings on or off, for every agent (the stop always stays)")
    w.add_argument("value", choices=("on", "off"))
    w.set_defaults(fn=cmd_warnings)
    d = sub.add_parser("dashboard", help="local web page for the settings; off until you turn it on")
    d.add_argument("action", nargs="?", default="open", choices=("open", "on", "off"))
    d.set_defaults(fn=cmd_dashboard)
    i = sub.add_parser("install", help="install hooks for an agent")
    i.add_argument("agent", nargs="?", default="claude", choices=core.AGENTS)
    i.add_argument("--statusline", action="store_true", help="also set the status line (if you have none)")
    i.set_defaults(fn=cmd_install)
    u = sub.add_parser("uninstall", help="remove our entries from settings")
    u.add_argument("agent", nargs="?", default="claude", choices=core.AGENTS)
    u.add_argument("--purge", action="store_true", help="also delete all state files")
    u.set_defaults(fn=cmd_uninstall)
    c = sub.add_parser("cloud", help="per-session budget for Claude Code cloud sessions, added to a project")
    c.add_argument("action", choices=("install", "uninstall"))
    c.add_argument("project", nargs="?", default=".", help="project folder (default: current)")
    c.add_argument("--tool-calls", type=_positive, help="tool calls per session (default 100)")
    c.add_argument("--minutes", type=_positive, help="active minutes per session (default 60)")
    c.set_defaults(fn=cmd_cloud)
    sub.add_parser("doctor", help="check installation and usage sources").set_defaults(fn=cmd_doctor)
    return p


def main(argv):
    args = build_parser().parse_args(argv)
    return args.fn(args)
