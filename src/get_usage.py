#!/usr/bin/env python3
"""Print current Claude subscription usage as JSON, or the word "unknown".

Sources, first usable one wins:
  0. USAGE_GUARD_FAKE env var (testing only): JSON object or "unknown".
  1. Statusline snapshot: the official `rate_limits` field Claude Code passes to
     the statusLine command, saved by statusline.py (CLI only).
  2. Own 60 s cache (failures are cached too, so a dead endpoint never slows hooks).
  3. GET https://api.anthropic.com/api/oauth/usage with the OAuth token from
     ~/.claude/.credentials.json, CLAUDE_CODE_OAUTH_TOKEN, or the macOS keychain.
  4. The copy of that same response Claude Code caches in ~/.claude.json
     (cachedUsageUtilization).
A window whose resets_at is already in the past is reported as null (unknown).
Old readings are kept while their window is still open (usage only rises within a
window); the *_max_age_seconds settings apply only to windows with no resets_at.
Never prints or logs the token. Standard library only. Any error -> "unknown", exit 0.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone

HOME = os.path.expanduser("~")
DIR = os.path.join(HOME, ".claude", "usage-guard")
CONFIG = os.path.join(DIR, "config.json")
CACHE = os.path.join(DIR, "cache.json")
SNAPSHOT = os.path.join(DIR, "statusline_snapshot.json")
URL = "https://api.anthropic.com/api/oauth/usage"

DEFAULTS = {
    "stop_five_hour_pct": 80,
    "stop_seven_day_pct": 85,
    "warn_pct": 60,
    "cache_seconds": 60,
    "statusline_snapshot_max_age_seconds": 300,
    "claude_json_cache_max_age_seconds": 600,
    "http_timeout_seconds": 3,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def write_json_atomic(path, obj):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        os.replace(tmp, path)
    except Exception:
        pass


def to_epoch(value):
    """resets_at may be epoch seconds (statusline) or ISO 8601 (usage API)."""
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            return float(value)
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat() if epoch else None


def window(pct, resets_at, now, fresh=True):
    """Return (pct, resets_at_iso); pct is None if unknown or the window already reset.
    Within one window usage only rises, so an old reading is a safe lower bound as long
    as its resets_at is still in the future. Without resets_at, only trust fresh data."""
    try:
        pct = None if pct is None else float(pct)
    except Exception:
        pct = None
    reset = to_epoch(resets_at)
    if pct is None or (reset is not None and reset <= now) or (reset is None and not fresh):
        return None, iso(reset) if pct is not None else None
    return round(pct, 1), iso(reset)


def build(five_pct, five_reset, seven_pct, seven_reset, source, now, fresh=True):
    f, fr = window(five_pct, five_reset, now, fresh)
    s, sr = window(seven_pct, seven_reset, now, fresh)
    if f is None and s is None:
        return None
    return {"five_hour_pct": f, "seven_day_pct": s,
            "five_hour_resets_at": fr, "seven_day_resets_at": sr, "source": source}


def from_api_shape(data, source, now, fresh=True):
    """Parse the /api/oauth/usage shape (verified against a real response):
    {"five_hour": {"utilization": 52, "utilization_precise": 51.9, "resets_at": "ISO"}, "seven_day": {...}}"""
    if not isinstance(data, dict):
        return None
    fh = data.get("five_hour") or {}
    sd = data.get("seven_day") or {}

    def pct(w):
        v = w.get("utilization_precise")
        return v if v is not None else w.get("utilization")

    return build(pct(fh), fh.get("resets_at"), pct(sd), sd.get("resets_at"), source, now, fresh)


def from_statusline_snapshot(cfg, now):
    snap = read_json(SNAPSHOT)
    if not isinstance(snap, dict):
        return None
    fresh = now - float(snap.get("saved_at", 0)) <= cfg["statusline_snapshot_max_age_seconds"]
    rl = snap.get("rate_limits") or {}
    fh = rl.get("five_hour") or {}
    sd = rl.get("seven_day") or {}
    return build(fh.get("used_percentage"), fh.get("resets_at"),
                 sd.get("used_percentage"), sd.get("resets_at"), "statusline", now, fresh)


def get_token():
    tok = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    if tok:
        return tok
    creds = read_json(os.path.join(HOME, ".claude", ".credentials.json"))
    if isinstance(creds, dict):
        tok = (creds.get("claudeAiOauth") or {}).get("accessToken")
        if tok:
            return tok
    if sys.platform == "darwin":
        try:
            out = subprocess.run(
                ["security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
                capture_output=True, text=True, timeout=3)
            if out.returncode == 0:
                return (json.loads(out.stdout).get("claudeAiOauth") or {}).get("accessToken")
        except Exception:
            pass
    return None


def from_api(cfg, now):
    tok = get_token()
    if not tok:
        return None
    req = urllib.request.Request(URL, headers={
        "Authorization": "Bearer " + tok,
        "anthropic-beta": "oauth-2025-04-20",
        "Accept": "application/json",
        "User-Agent": "usage-guard",
    })
    try:
        with urllib.request.urlopen(req, timeout=cfg["http_timeout_seconds"]) as r:
            return from_api_shape(json.loads(r.read().decode("utf-8")), "oauth_api", now)
    except Exception:  # message deliberately not logged: it could echo request details
        return None


def from_claude_json(cfg, now):
    d = read_json(os.path.join(HOME, ".claude.json"))
    c = (d or {}).get("cachedUsageUtilization") or {}
    fetched = c.get("fetchedAtMs")
    if not fetched:
        return None
    fresh = now - fetched / 1000.0 <= cfg["claude_json_cache_max_age_seconds"]
    return from_api_shape(c.get("utilization"), "claude_json_cache", now, fresh)


def get_usage():
    """Return a usage dict, or None for unknown. Never raises."""
    try:
        now = time.time()
        fake = os.environ.get("USAGE_GUARD_FAKE")
        if fake:
            if fake.strip().lower() == "unknown":
                return None
            return json.loads(fake)

        cfg = load_config()
        snap = from_statusline_snapshot(cfg, now)
        if snap:
            return snap

        cache = read_json(CACHE)
        if isinstance(cache, dict) and now - float(cache.get("fetched_at", 0)) < cfg["cache_seconds"]:
            data = cache.get("data")
            # Re-check resets so a cached value never outlives its window.
            if data:
                data = build(data.get("five_hour_pct"), data.get("five_hour_resets_at"),
                             data.get("seven_day_pct"), data.get("seven_day_resets_at"),
                             data.get("source", "cache"), now)
            return data

        data = from_api(cfg, now) or from_claude_json(cfg, now)
        write_json_atomic(CACHE, {"fetched_at": now, "data": data})
        return data
    except Exception:
        return None


def main():
    try:
        u = get_usage()
        print(json.dumps(u) if u else "unknown")
    except Exception:
        print("unknown")
    return 0


if __name__ == "__main__":
    sys.exit(main())
