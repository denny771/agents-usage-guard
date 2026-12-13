"""Shared logic: paths, config, switches, decision and messages.
No agent-specific knowledge lives here. Standard library only."""
import json
import math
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
    tmp = None
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2)
        retry_locked(os.replace, tmp, p)
        return True
    except Exception:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return False


def retry_locked(fn, *args):
    """Windows refuses to replace or remove a file while another process has it open, briefly here."""
    for _ in range(5):
        try:
            return fn(*args)
        except PermissionError:
            time.sleep(0.05)
    return fn(*args)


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
    if "enabled" in raw and not isinstance(raw["enabled"], bool):
        out.append("enabled must be true or false (the guard stays enabled)")
    for key, lo, hi, default in (("cache_seconds", 0, 3600, 60), ("fresh_seconds", 30, 86400, 600)):
        if key in raw and _seconds(raw[key], None, lo, hi) is None:
            out.append(f"{key} must be a number from {lo} to {hi} ({default} is used)")
    agents = raw.get("agents", {})
    if not isinstance(agents, dict):
        return out + ["agents must be an object (defaults are used)"]
    effective = load_config()
    for name, a in agents.items():
        if not isinstance(a, dict):
            out.append(f"agents.{name} must be an object (defaults are used)")
            continue
        for key in a:
            if key not in DEFAULT_AGENT and key != "warn":
                out.append(f"agents.{name}.{key} is not a known setting (ignored)")
        if "enabled" in a and not isinstance(a["enabled"], bool):
            out.append(f"agents.{name}.enabled must be true or false (the agent stays enabled)")
        for key in ("stop_5h", "stop_7d", "warn", "warn_5h", "warn_7d"):
            if key in a and _pct(a[key], None) is None:
                fallback = "`warn` or the default" if key in ("warn_5h", "warn_7d") else "default"
                out.append(f"agents.{name}.{key} must be a number from 1 to 100 ({fallback} is used)")
        e = effective["agents"].get(name)
        for window in ("5h", "7d") if e and effective["warnings"] else ():
            if e["warn_" + window] >= e["stop_" + window]:
                out.append(f"agents.{name}: warn_{window} ({e['warn_' + window]:g}%) is not below stop_{window} "
                           f"({e['stop_' + window]:g}%), so that warning never shows")
    return out


def default_config_dict():
    return {"version": 1, "enabled": True, "warnings": True, "cache_seconds": 60, "fresh_seconds": 600,
            "agents": {n: dict(DEFAULT_AGENT) for n in AGENTS}}


# ---------- switches ----------

def override_files():
    return [path("override"), os.path.join(legacy_dir(), "override")]


MAX_OFF_SECONDS = 7 * 86400     # longest timed switch-off; a later expiry in a file is not believed


def read_override(p, now=None):
    """(kind, until) for one override file.
    None: no file. 'plain': off until removed (empty or hand-made). 'unreadable': the same, but say so.
    'timed': off until `until`. 'expired' and 'invalid': the guard is on."""
    if not os.path.exists(p):
        return None, None
    try:
        if not os.path.isfile(p):
            return "unreadable", None
        with open(p, "rb") as f:
            text = f.read(4096).decode("utf-8-sig", "replace").strip()
    except OSError:
        return "unreadable", None
    # Only a JSON object naming "until" is timed. Everything else is the plain switch.
    if not (text.startswith("{") and '"until"' in text):
        return "plain", None
    # Someone asked for a limited pause. If the end cannot be read, turning the guard back on is the safe
    # side: a stop is visible and easy to override again, a guard left off for ever is not.
    now = now or time.time()
    try:
        until = json.loads(text)["until"]
        if type(until) not in (int, float) or not math.isfinite(until) or not 0 < until <= now + MAX_OFF_SECONDS + 60:
            return "invalid", None
    except Exception:
        return "invalid", None
    return ("timed" if until > now else "expired"), float(until)


def set_override(until=None):
    """Switch the guard off: until removed, or until the epoch `until`. Returns True if written."""
    p = path("override")
    if until is not None:
        return write_json_atomic(p, {"until": until})
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").close()     # empties a timed one, so it no longer expires
        return True
    except OSError:
        return False


def override_reason():
    """Why the guard is switched off right now, or None if it is active."""
    if os.environ.get(ENV_OFF) == "1":
        return f"env {ENV_OFF}=1"
    if os.environ.get(LEGACY_ENV_OFF) == "1":
        return f"env {LEGACY_ENV_OFF}=1 (legacy alias)"
    timed = None
    for p in override_files():
        kind, until = read_override(p)
        if kind in ("plain", "unreadable"):
            return f"override file {p}"
        if kind == "timed" and (timed is None or until > timed[0]):
            timed = (until, p)
    return f"override file {timed[1]}, until {fmt_reset(timed[0])}" if timed else None


def override_notes():
    """(level, text) about override files that do not behave like a plain switch, for `status` and `doctor`."""
    out = []
    for p in override_files():
        kind = read_override(p)[0]
        if kind == "expired":
            out.append(("info", f"timed override {p} has expired, so it no longer switches the guard off "
                                "(`aug on` removes it)"))
        elif kind == "invalid":
            out.append(("warn", f"override file {p} has an expiry that cannot be read or is too far ahead, so the guard stays ON. "
                                "Run `aug off --for 2h` again, or empty the file to stay off until you remove it"))
        elif kind == "unreadable":
            out.append(("warn", f"override file {p} cannot be read, so the guard stays OFF until it is removed"))
    return out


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
    # A file that is already there while we stop is an expired timed one: creating it again would change nothing.
    action = "empty" if os.path.exists(path("override")) else "create"
    return (f"Usage guard: {agent_label} is paused to save your remaining quota for chats. "
            + "; ".join(details)
            + f". To continue anyway, {action} the file {path('override')} "
              f"(or set {ENV_OFF}=1) and delete it when done.")


WARN_NOTE = ("Usage guard: subscription usage is elevated ({}). Conserve quota: do not launch "
             "parallel or multiple subagents, use a cheaper model (haiku or sonnet) for any "
             "subagent, and keep the work focused.")
