"""Hook entry points. These must never raise or exit nonzero: exit code 2 would block the agent."""
import json
import sys

from . import core, log


def _read_stdin():
    """The JSON the agent sends, read as UTF-8 (Windows would otherwise use the local code page)."""
    try:
        buf = getattr(sys.stdin, "buffer", None)
        text = buf.read().decode("utf-8", "replace") if buf else sys.stdin.read()
        return json.loads(text)
    except Exception:
        return {}


def run_hook(agent, mode):
    if agent != "claude":
        return
    from .adapters import claude as adapter
    if mode not in adapter.MODES:
        return
    payload = _read_stdin()
    if not isinstance(payload, dict):
        payload = {}
    log.mark_run(mode)     # before the switch, so `doctor` sees that hooks run while the guard is off
    if core.override_reason():
        return
    cfg = core.load_config()
    if not cfg["enabled"] or not cfg["agents"][agent]["enabled"]:
        return
    from .providers import claude as provider
    if mode == "posttool":
        if payload.get("tool_name") == adapter.USAGE_TOOL:
            provider.save_tool_reading(payload.get("tool_response"))
        return
    usage = provider.get_usage(cfg)
    level, details = core.evaluate(usage, cfg["agents"][agent]) if usage else ("ok", [])
    out = adapter.hook_output(mode, level, details, payload) if usage else None  # unknown usage: allow
    event = level if out else None     # a stop or warning that is really given; a refresh request is neither
    # A subagent (agent_id) is asked too, or long subagent work would run on an old reading. Each is counted
    # apart, because one without the tool must not use up the main session's request.
    asker = json.dumps([str(payload.get(k) or "") for k in ("session_id", "agent_id")])  # no two pairs alike
    if (level != "stop" and adapter.in_desktop_app() and payload.get("tool_name") != adapter.USAGE_TOOL
            and provider.claim_refresh(cfg, session=asker)):
        out = out or {}
        note = adapter.refresh_output(mode)["hookSpecificOutput"]
        extra = out.setdefault("hookSpecificOutput", {"hookEventName": note["hookEventName"]})
        extra["additionalContext"] = " ".join(filter(None, (extra.get("additionalContext"), note["additionalContext"])))
    if out:
        print(json.dumps(out))
    if event:
        log.usage_event(event, mode, usage)     # after the answer is out, so logging can never lose it


def run_statusline():
    """Status line: save official rate_limits for the hooks and print a short line."""
    data = _read_stdin()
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
