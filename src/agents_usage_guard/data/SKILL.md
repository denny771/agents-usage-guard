---
name: usage-guard
description: Check Claude subscription usage (5-hour session and weekly caps) before starting large, long, multi-step or multi-agent work. Use before planning big refactors, broad codebase sweeps, workflows, parallel subagents, fan-out research, or any task likely to take many tool calls, so quota is saved for the user's claude.ai chats.
---

# Usage guard

The user wants to save part of their subscription quota for claude.ai chats. Hooks pause Claude Code automatically when usage gets high. This skill makes you check *before* spending a lot.

## Check usage

Run:

```bash
python ~/.agents-usage-guard/app/aug.py usage
```

It prints JSON like `{"five_hour_pct": 42.0, "seven_day_pct": 30.5, "five_hour_resets_at": "...", "seven_day_resets_at": "..."}`, or `unknown`. It caches for 60 s, so checking is cheap. Compare each window with its own levels; whichever window is at the more severe level decides. Thresholds live in `~/.agents-usage-guard/config.json`: stop levels `stop_5h` / `stop_7d` and warn levels `warn_5h` / `warn_7d` (an older single `warn` covers a window that has no key of its own). Change them with `aug set claude 5h 70` or `aug set claude warn-7d 70` (defaults below).

In the Claude desktop app, call the tool `mcp__ccd_session_mgmt__get_usage` first (load it with ToolSearch if needed). It is the live reading there, and a hook saves it for the guard. Do the same whenever the guard asks you to.

## Levels

If `aug usage` says `"warnings": false` or `unknown (warnings off)`, the user turned usage warnings off: skip the warn row, work normally, and do not suggest cheaper models or mention elevated usage. The stop still applies. In the desktop app, still run `aug usage` once to read this setting.

| Usage | What to do |
|---|---|
| Both windows under their warn level (default 60%) | Work normally. |
| Either window at or over its warn level (default 60% for 5-hour and for weekly) but under its stop level, unless warnings are off | No parallel subagents or workflows. Use a cheaper model (`haiku` or `sonnet`) for any subagent. Keep the plan lean and tell the user usage is elevated. |
| At or over 80% (5-hour) or 85% (weekly) | The hooks block prompts and tool calls. Stop, don't try to work around it, and tell the user the percentage and the reset time. |
| `unknown` | Usage can't be read, and the hooks allow everything. Work normally but stay economical on very large jobs. |

If a tool call is denied with a "Usage guard" message, stop at once and report it to the user. Don't retry.

The user can override the guard for urgent work by creating `~/.agents-usage-guard/override` or setting `AGENTS_USAGE_GUARD_OFF=1`, or for a limited time with `aug off --for 2h`. Never create the override yourself unless the user asks you to.
