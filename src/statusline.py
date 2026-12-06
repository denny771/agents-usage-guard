#!/usr/bin/env python3
"""Status line: model | session % | weekly %.
Also saves Claude Code's official `rate_limits` statusline data to
statusline_snapshot.json so the hooks (which don't get it) can use it."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import get_usage  # noqa: E402


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}
    rl = data.get("rate_limits")
    if isinstance(rl, dict) and rl:
        get_usage.write_json_atomic(get_usage.SNAPSHOT, {"saved_at": time.time(), "rate_limits": rl})
    u = get_usage.get_usage() or {}

    def p(v):
        return "?" if v is None else f"{v:g}%"

    model = (data.get("model") or {}).get("display_name", "")
    print(f"{model} | session {p(u.get('five_hour_pct'))} | week {p(u.get('seven_day_pct'))}".strip(" |"))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("usage ?")
