"""Hook entry points. These must never raise or exit nonzero: exit code 2 would block the agent."""
import json
import sys

from . import core


def run_hook(agent, mode):
    if agent != "claude":
        return
    from .adapters import claude as adapter
    if mode not in adapter.MODES:
        return
    try:
        payload = json.load(sys.stdin)
    except Exception:
        payload = {}
    if core.override_reason():
        return
    cfg = core.load_config()
    if not cfg["enabled"] or not cfg["agents"][agent]["enabled"]:
        return
    from .providers import claude as provider
    usage = provider.get_usage(cfg)
    if not usage:
        return  # unknown usage: allow everything
    level, details = core.evaluate(usage, cfg["agents"][agent])
    out = adapter.hook_output(mode, level, details, payload)
    if out:
        print(json.dumps(out))


def run_statusline():
    """Status line: save official rate_limits for the hooks and print a short line."""
    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}
    import time
    from .providers import claude as provider
    rl = data.get("rate_limits") if isinstance(data, dict) else None
    if isinstance(rl, dict) and rl:
        core.write_json_atomic(provider.snapshot_path(), {"saved_at": time.time(), "rate_limits": rl})
    u = provider.get_usage() or {}

    def p(v):
        return "?" if v is None else f"{v:g}%"

    model = ((data.get("model") or {}).get("display_name", "") if isinstance(data, dict) else "")
    print(f"{model} | session {p(u.get('five_hour_pct'))} | week {p(u.get('seven_day_pct'))}".strip(" |"))
