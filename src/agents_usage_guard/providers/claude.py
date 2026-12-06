"""Claude usage provider.

Candidate sources (all optional, every failure just means "no candidate"):
  statusline  official `rate_limits` saved by the status line command (CLI; not seen on the desktop app)
  oauth       undocumented GET /api/oauth/usage with the local OAuth token. OPT-IN, never run by default.
  claude_json copy of the last usage response in ~/.claude.json (cachedUsageUtilization)
  desktop     plan-usage-history.json written by the Claude desktop app (has no reset times)

Every reading is a lower bound on current usage while its window is open (usage only rises inside a
window), so the candidates are merged by taking the highest value per window. A reading whose window
already reset is dropped; a reading with no reset time is kept only while fresh.
Tokens are read per call, never printed, logged or stored.
"""
import glob
import os
import time

from .. import core

OAUTH_URL = "https://api.anthropic.com/api/oauth/usage"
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


def get_token():
    tok = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    if tok:
        return tok
    creds = core.read_json(os.path.join(core.home(), ".claude", ".credentials.json"))
    if isinstance(creds, dict):
        oauth = creds.get("claudeAiOauth")
        if isinstance(oauth, dict) and oauth.get("accessToken"):
            return oauth["accessToken"]
    import sys
    if sys.platform == "darwin":
        try:
            import json
            import subprocess
            out = subprocess.run(["security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
                                 capture_output=True, text=True, timeout=3)
            if out.returncode == 0:
                return (json.loads(out.stdout).get("claudeAiOauth") or {}).get("accessToken")
        except Exception:
            pass
    return None


def from_oauth(now):
    """Opt-in. Endpoint is undocumented; this path has not been verified against a live account."""
    tok = get_token()
    if not tok:
        return None
    try:
        import json
        import urllib.request
        req = urllib.request.Request(OAUTH_URL, headers={
            "Authorization": "Bearer " + tok, "anthropic-beta": "oauth-2025-04-20",
            "Accept": "application/json", "User-Agent": "agents-usage-guard"})
        with urllib.request.urlopen(req, timeout=3) as r:
            u = json.loads(r.read().decode("utf-8"))
        fh, sd = u.get("five_hour") or {}, u.get("seven_day") or {}

        def pct(w):
            v = w.get("utilization_precise")
            return v if v is not None else w.get("utilization")

        return reading(pct(fh), fh.get("resets_at"), pct(sd), sd.get("resets_at"), "oauth", now)
    except Exception:  # never include the error text: it could echo request details
        return None


# ---------- public entry ----------

def candidates(cfg, now):
    """(name, reading-or-None) for every source, for `doctor` and `status`."""
    out = [("statusline", from_statusline(now)), ("claude_json", from_claude_json(now)),
           ("desktop", from_desktop(now))]
    if cfg["agents"]["claude"]["oauth"]:
        out.insert(1, ("oauth", from_oauth(now)))
    return out


def _fake():
    import json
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


def get_usage(cfg=None, now=None):
    """Merged usage dict, or None for unknown. Never raises."""
    try:
        is_fake, fake = _fake()
        if is_fake:
            return fake
        cfg = cfg or core.load_config()
        now = now or time.time()
        fresh = cfg["fresh_seconds"]

        cache = core.read_json(core.path("cache.json"))
        entry = cache.get("claude") if isinstance(cache, dict) else None
        if isinstance(entry, dict):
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
        core.write_json_atomic(core.path("cache.json"), {"claude": {"fetched_at": now, "data": data}})
        return data
    except Exception:
        return None
