"""Claude usage provider.

Candidate sources (all optional, every failure just means "no candidate"):
  statusline  official `rate_limits` saved by the status line command (CLI; not seen on the desktop app)
  claude_json copy of the last usage response in ~/.claude.json (cachedUsageUtilization)
  desktop     plan-usage-history.json written by the Claude desktop app (has no reset times)
  desktop_tool  what the desktop app's usage tool returned to the agent, saved by the PostToolUse hook

Every reading is a lower bound on current usage while its window is open (usage only rises inside a
window), so the candidates are merged by taking the highest value per window. A reading whose window
already reset is dropped; a reading with no reset time is kept only while fresh.
The guard makes no network calls and reads no credentials: only local files and hook input.
"""
import glob
import json
import os
import time

from .. import core

HISTORY_NAME = "plan-usage-history.json"


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        v = float(value)
    except Exception:
        return None
    return v if v >= 0 else None


def reading(five, five_reset, seven, seven_reset, source, observed_at):
    return {"five": _num(five), "five_reset": core.to_epoch(five_reset),
            "seven": _num(seven), "seven_reset": core.to_epoch(seven_reset),
            "source": source, "observed_at": observed_at}


def _window(pct, reset, observed_at, now, fresh_seconds):
    if pct is None:
        return None
    if reset is not None:
        return pct if reset > now else None
    return pct if 0 <= now - observed_at <= fresh_seconds else None


def usable(r, now, fresh_seconds):
    """Drop windows that are over or stale. Returns a reading or None."""
    f = _window(r["five"], r["five_reset"], r["observed_at"], now, fresh_seconds)
    s = _window(r["seven"], r["seven_reset"], r["observed_at"], now, fresh_seconds)
    if f is None and s is None:
        return None
    out = dict(r)
    out["five"], out["seven"] = f, s
    if f is None:
        out["five_reset"] = None
    if s is None:
        out["seven_reset"] = None
    return out


def merge(readings):
    """Highest percentage per window across usable readings."""
    if not readings:
        return None
    best = {}
    for key, rkey in (("five", "five_reset"), ("seven", "seven_reset")):
        for r in readings:
            if r[key] is None:
                continue
            cur = best.get(key)
            if cur is None or r[key] > cur[0] or (r[key] == cur[0] and cur[1] is None and r[rkey]):
                best[key] = (r[key], r[rkey], r["source"])
    if not best:
        return None
    five, seven = best.get("five"), best.get("seven")
    sources = []
    for b in (five, seven):
        if b and b[2] not in sources:
            sources.append(b[2])
    return {
        "five_hour_pct": round(five[0], 1) if five else None,
        "seven_day_pct": round(seven[0], 1) if seven else None,
        "five_hour_resets_at": core.iso(five[1]) if five and five[1] else None,
        "seven_day_resets_at": core.iso(seven[1]) if seven and seven[1] else None,
        "source": "+".join(sources),
        "observed_at": max(r["observed_at"] for r in readings),
    }


# ---------- sources ----------

def snapshot_path():
    return core.path("snapshots", "claude_statusline.json")


def from_statusline(now):
    snap = core.read_json(snapshot_path())
    if not isinstance(snap, dict) or not isinstance(snap.get("rate_limits"), dict):
        return None
    rl = snap["rate_limits"]
    fh, sd = rl.get("five_hour") or {}, rl.get("seven_day") or {}
    if not isinstance(fh, dict) or not isinstance(sd, dict):
        return None
    return reading(fh.get("used_percentage"), fh.get("resets_at"),
                   sd.get("used_percentage"), sd.get("resets_at"),
                   "statusline", _num(snap.get("saved_at")) or 0)


def from_claude_json(now):
    d = core.read_json(os.path.join(core.home(), ".claude.json"))
    c = d.get("cachedUsageUtilization") if isinstance(d, dict) else None
    if not isinstance(c, dict) or not isinstance(c.get("utilization"), dict):
        return None
    fetched = _num(c.get("fetchedAtMs"))
    if not fetched:
        return None
    u = c["utilization"]
    fh, sd = u.get("five_hour") or {}, u.get("seven_day") or {}
    if not isinstance(fh, dict) or not isinstance(sd, dict):
        return None

    def pct(w):
        v = w.get("utilization_precise")
        return v if v is not None else w.get("utilization")

    return reading(pct(fh), fh.get("resets_at"), pct(sd), sd.get("resets_at"),
                   "claude_json", fetched / 1000.0)


def organization_id():
    org = os.environ.get("CLAUDE_CODE_ORGANIZATION_UUID")
    if org:
        return org
    d = core.read_json(os.path.join(core.home(), ".claude.json"))
    acct = d.get("oauthAccount") if isinstance(d, dict) else None
    return acct.get("organizationUuid") if isinstance(acct, dict) else None


def desktop_files():
    """Candidate desktop caches, newest first. Windows layout verified; macOS/Linux unverified."""
    pats = []
    local, roaming, xdg = (os.environ.get(k) for k in ("LOCALAPPDATA", "APPDATA", "XDG_CONFIG_HOME"))
    if local:
        pats.append(os.path.join(local, "Claude-Data", "*", HISTORY_NAME))
    if roaming:
        pats.append(os.path.join(roaming, "Claude", HISTORY_NAME))
    pats.append(os.path.join(core.home(), "Library", "Application Support", "Claude", HISTORY_NAME))
    pats.append(os.path.join(xdg or os.path.join(core.home(), ".config"), "Claude", HISTORY_NAME))
    files = []
    for p in pats:
        files.extend(glob.glob(p))
    files = [f for f in dict.fromkeys(files) if os.path.isfile(f)]
    return sorted(files, key=lambda f: os.path.getmtime(f), reverse=True)


def from_desktop(now):
    org = organization_id()
    best = None  # (t_seconds, u)
    for f in desktop_files():
        d = core.read_json(f)
        samples = d.get("samples") if isinstance(d, dict) else None
        if not isinstance(samples, list):
            continue
        for s in samples:
            if not isinstance(s, dict) or not isinstance(s.get("u"), dict):
                continue
            if org and s.get("org") != org:
                continue
            t = _num(s.get("t"))
            if t is None:
                continue
            t = t / 1000.0 if t > 1e11 else t
            if best is None or t > best[0]:
                best = (t, s["u"])
    if not best:
        return None
    return reading(best[1].get("fh"), None, best[1].get("sd"), None, "desktop", best[0])


# ---------- desktop app usage tool ----------
# The tool is internal to the desktop app and UNDOCUMENTED: an app update may change or remove it.

TOOL_WINDOWS = ("five_hour", "seven_day")


def tool_snapshot_path():
    return core.path("snapshots", "claude_desktop_tool.json")


def _tool_data(response):
    """The tool's JSON, from any of the shapes a hook may receive (text blocks, dict or string)."""
    if isinstance(response, dict):
        if "plan" in response:
            return response
        response = response.get("content")
    if isinstance(response, str):
        response = [{"text": response}]
    for block in response if isinstance(response, list) else []:
        try:
            d = json.loads(block["text"])
        except Exception:
            continue
        if isinstance(d, dict) and "plan" in d:
            return d
    return None


def save_tool_reading(response, now=None):
    """Save the plan windows from a usage tool response. Returns True if a reading was saved."""
    d = _tool_data(response)
    plan = d.get("plan") if d else None
    if not isinstance(plan, dict) or plan.get("status") != "ok" or not isinstance(plan.get("windows"), list):
        return False  # "unavailable" and the like must not replace a good reading
    snap = {}
    for w in plan["windows"]:
        if not isinstance(w, dict) or _num(w.get("percentUsed")) is None:
            continue
        label = str(w.get("label") or "").lower()
        if label.startswith("5-hour"):
            key = "five_hour"
        elif label.startswith("weekly") and "all models" in label:
            key = "seven_day"
        else:
            continue
        snap[key] = {"used_percentage": w["percentUsed"], "resets_at": w.get("resetsAt")}
    if not snap:
        return False
    org = organization_id()
    old = core.read_json(tool_snapshot_path())
    if isinstance(old, dict) and old.get("org") == org:
        # A reply without one window must not drop that limit. Only a value with a reset time is kept,
        # so it still expires on its own.
        for key in TOOL_WINDOWS:
            if key not in snap and isinstance(old.get(key), dict) and old[key].get("resets_at"):
                snap[key] = old[key]
    snap.update(saved_at=now or time.time(), org=org)
    if not core.write_json_atomic(tool_snapshot_path(), snap):
        return False
    try:
        os.remove(core.path("cache.json"))  # or the old answer would be served for another minute
    except OSError:
        pass
    return True


def from_desktop_tool(now):
    snap = core.read_json(tool_snapshot_path())
    if not isinstance(snap, dict):
        return None
    org = organization_id()
    if org and snap.get("org") and snap["org"] != org:
        return None  # another account's usage
    fh, sd = snap.get("five_hour") or {}, snap.get("seven_day") or {}
    if not isinstance(fh, dict) or not isinstance(sd, dict):
        return None
    return reading(fh.get("used_percentage"), fh.get("resets_at"),
                   sd.get("used_percentage"), sd.get("resets_at"),
                   "desktop_tool", _num(snap.get("saved_at")) or 0)


def claim_refresh(cfg, now=None, session=None):
    """True when the agent should be asked for a fresh reading: the saved one is older than
    fresh_seconds and this session was not asked within that time."""
    now = now or time.time()
    fresh = cfg["fresh_seconds"]
    asked_path = core.path("snapshots", "claude_desktop_asked.json")
    saved = from_desktop_tool(now)  # None for another account's reading, so a switch asks at once
    if saved and 0 <= now - saved["observed_at"] < fresh:
        return False
    d = core.read_json(asked_path)
    asked = {}  # session id -> when it was asked, recent entries only
    for k, v in (d.items() if isinstance(d, dict) else ()):
        t = _num(v)
        if t is not None and 0 <= now - t < fresh:
            asked[k] = t
    session = str(session or "")
    if session in asked:
        return False
    asked[session] = now
    # If the time cannot be recorded, stay quiet rather than ask on every call.
    return core.write_json_atomic(asked_path, asked)


# ---------- public entry ----------

def candidates(cfg, now):
    """(name, reading-or-None) for every source, for `doctor` and `status`."""
    out = [("statusline", from_statusline(now)), ("claude_json", from_claude_json(now)),
           ("desktop", from_desktop(now)), ("desktop_tool", from_desktop_tool(now))]
    return out


def _fake():
    raw = os.environ.get(core.ENV_FAKE) or os.environ.get(core.LEGACY_ENV_FAKE)
    if not raw:
        return False, None
    if raw.strip().lower() == "unknown":
        return True, None
    try:
        d = json.loads(raw)
        return True, d if isinstance(d, dict) else None
    except Exception:
        return True, None


def get_usage(cfg=None, now=None, store=True):
    """Merged usage dict, or None for unknown. Never raises. store=False leaves the cache unwritten."""
    try:
        is_fake, fake = _fake()
        if is_fake:
            return fake
        cfg = cfg or core.load_config()
        now = now or time.time()
        fresh = cfg["fresh_seconds"]

        cache = core.read_json(core.path("cache.json"))
        entry = cache.get("claude") if isinstance(cache, dict) else None
        # The desktop app names its account here; a terminal may be signed in to another one. Only the
        # variable is compared, so a cache hit reads no further file.
        org = os.environ.get("CLAUDE_CODE_ORGANIZATION_UUID")
        if isinstance(entry, dict) and entry.get("org") == org:
            age = now - (_num(entry.get("fetched_at")) or 0)
            if 0 <= age < cfg["cache_seconds"]:
                d = entry.get("data")
                if not isinstance(d, dict):
                    return None
                r = usable(reading(d.get("five_hour_pct"), d.get("five_hour_resets_at"),
                                   d.get("seven_day_pct"), d.get("seven_day_resets_at"),
                                   d.get("source", "cache"), _num(d.get("observed_at")) or 0), now, fresh)
                return merge([r]) if r else None

        rs = [usable(r, now, fresh) for _, r in candidates(cfg, now) if r]
        data = merge([r for r in rs if r])
        if store:
            core.write_json_atomic(core.path("cache.json"), {"claude": {"fetched_at": now, "org": org, "data": data}})
        return data
    except Exception:
        return None
