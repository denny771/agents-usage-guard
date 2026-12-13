"""Shared logic: paths, config, switches, decision and messages.
No agent-specific knowledge lives here. Standard library only."""
import json
import os
import tempfile
import time
from datetime import datetime, timezone

ENV_HOME = "AGENTS_USAGE_GUARD_HOME"
ENV_OFF = "AGENTS_USAGE_GUARD_OFF"
ENV_FAKE = "AGENTS_USAGE_GUARD_FAKE"
LEGACY_ENV_OFF = "CLAUDE_GUARD_OFF"     # 0.x alias, from the first prototype
LEGACY_ENV_FAKE = "USAGE_GUARD_FAKE"    # 0.x alias, tests only

DEFAULT_AGENT = {"enabled": True, "stop_5h": 80, "stop_7d": 85, "warn_5h": 60, "warn_7d": 60}
AGENTS = ("claude",)


# ---------- paths ----------

def home():
    return os.path.expanduser("~")


def state_dir():
    return os.environ.get(ENV_HOME) or os.path.join(home(), ".agents-usage-guard")


def path(*parts):
    return os.path.join(state_dir(), *parts)


def legacy_dir():
    """State dir of the first prototype (~/.claude/usage-guard)."""
    return os.path.join(home(), ".claude", "usage-guard")


# ---------- small io helpers ----------

def read_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def write_json_atomic(p, obj):
    """Write via temp file + replace so concurrent hook runs never see a partial file."""
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2)
        os.replace(tmp, p)
        return True
    except Exception:
        return False


def to_epoch(value):
    """resets_at may be epoch seconds (status line) or ISO 8601 (usage API)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)):
            return float(value)
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat() if epoch else None


# ---------- config ----------

def _pct(value, default):
    if isinstance(value, bool):
        return default
    try:
        v = float(value)
    except Exception:
        return default
    return v if 1 <= v <= 100 else default


def _seconds(value, default, lo, hi):
    if isinstance(value, bool):
        return default
    try:
        v = int(value)
    except Exception:
        return default
    return v if lo <= v <= hi else default


def load_config():
    """Always returns a complete, valid config. Bad values fall back to defaults."""
    raw = read_json(path("config.json"))
    raw = raw if isinstance(raw, dict) else {}
    cfg = {
        "version": 1,
        "enabled": raw.get("enabled") is not False,
        "warnings": raw.get("warnings") is not False,      # one setting for every agent; the stop ignores it
        "cache_seconds": _seconds(raw.get("cache_seconds"), 60, 0, 3600),
        "fresh_seconds": _seconds(raw.get("fresh_seconds"), 600, 30, 86400),
        "agents": {},
    }
    raw_agents = raw.get("agents") if isinstance(raw.get("agents"), dict) else {}
    for name in AGENTS:
        a = raw_agents.get(name) if isinstance(raw_agents.get(name), dict) else {}
        both = _pct(a.get("warn"), None)      # old single key: fallback for both windows
        cfg["agents"][name] = {
            "enabled": a.get("enabled") is not False,
            "stop_5h": _pct(a.get("stop_5h"), DEFAULT_AGENT["stop_5h"]),
            "stop_7d": _pct(a.get("stop_7d"), DEFAULT_AGENT["stop_7d"]),
            "warn_5h": _pct(a.get("warn_5h"), both or DEFAULT_AGENT["warn_5h"]),
            "warn_7d": _pct(a.get("warn_7d"), both or DEFAULT_AGENT["warn_7d"]),
            "warnings": cfg["warnings"],      # copied here so evaluate() covers every agent
        }
    return cfg


def config_warnings():
    """Human-readable problems with the config file (for `doctor`)."""
    p = path("config.json")
    if not os.path.exists(p):
        return ["config.json not found (defaults are in use)"]
    raw = read_json(p)
    if not isinstance(raw, dict):
        return ["config.json is not valid JSON (defaults are in use)"]
    out = []
    if "warnings" in raw and not isinstance(raw["warnings"], bool):
        out.append("warnings must be true or false (warnings stay on)")
    for name, a in (raw.get("agents") or {}).items():
        if not isinstance(a, dict):
            continue
        for key in ("stop_5h", "stop_7d", "warn", "warn_5h", "warn_7d"):
            if key in a and _pct(a[key], None) is None:
                fallback = "`warn` or the default" if key in ("warn_5h", "warn_7d") else "default"
                out.append(f"agents.{name}.{key} must be a number from 1 to 100 ({fallback} is used)")
    return out


def default_config_dict():
    return {"version": 1, "enabled": True, "warnings": True, "cache_seconds": 60, "fresh_seconds": 600,
            "agents": {n: dict(DEFAULT_AGENT) for n in AGENTS}}


# ---------- switches ----------

def override_files():
    return [path("override"), os.path.join(legacy_dir(), "override")]


def override_reason():
    """Why the guard is switched off right now, or None if it is active."""
    if os.environ.get(ENV_OFF) == "1":
        return f"env {ENV_OFF}=1"
    if os.environ.get(LEGACY_ENV_OFF) == "1":
        return f"env {LEGACY_ENV_OFF}=1 (legacy alias)"
    for p in override_files():
        if os.path.exists(p):
            return f"override file {p}"
    return None


# ---------- decision and messages ----------

def fmt_reset(iso_str):
    ts = to_epoch(iso_str)
    if not ts:
        return "unknown"
    mins = max(0, int((ts - time.time()) // 60))
    local = datetime.fromtimestamp(ts).strftime("%a %H:%M")
    return f"{local} local time (in {mins // 60}h {mins % 60:02d}m)"


def evaluate(usage, agent_cfg):
    """Return (level, details); level is 'ok', 'warn' or 'stop'."""
    five, seven = usage.get("five_hour_pct"), usage.get("seven_day_pct")
    over = []
    if five is not None and five >= agent_cfg["stop_5h"]:
        over.append(f"5-hour session usage is {five:g}% (limit {agent_cfg['stop_5h']:g}%), "
                    f"resets {fmt_reset(usage.get('five_hour_resets_at'))}")
    if seven is not None and seven >= agent_cfg["stop_7d"]:
        over.append(f"weekly usage is {seven:g}% (limit {agent_cfg['stop_7d']:g}%), "
                    f"resets {fmt_reset(usage.get('seven_day_resets_at'))}")
    if over:
        return "stop", over
    if agent_cfg.get("warnings", True) and any(
            p is not None and p >= agent_cfg[key] for p, key in ((five, "warn_5h"), (seven, "warn_7d"))):
        f = "?" if five is None else f"{five:g}"
        s = "?" if seven is None else f"{seven:g}"
        return "warn", [f"5-hour {f}%, weekly {s}%"]
    return "ok", []


def stop_message(details, agent_label="Claude Code"):
    return (f"Usage guard: {agent_label} is paused to save your remaining quota for chats. "
            + "; ".join(details)
            + f". To continue anyway, create the file {path('override')} "
              f"(or set {ENV_OFF}=1) and delete it when done.")


WARN_NOTE = ("Usage guard: subscription usage is elevated ({}). Conserve quota: do not launch "
             "parallel or multiple subagents, use a cheaper model (haiku or sonnet) for any "
             "subagent, and keep the work focused.")
