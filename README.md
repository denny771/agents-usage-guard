# agents-usage-guard

A hard stop for coding agents (Claude Code, Codex and similar) when your subscription usage crosses a percentage you choose, so some quota is kept for your chats.

> **Status: early scaffold.** Today only Claude Code is implemented. Codex, a control dashboard and Windows/macOS/Linux packaging are planned: see [PLAN.md](PLAN.md). Nothing here has been published or released.

## Who this is for

This is **not a professional developer kit.** It is for ordinary subscribers who use coding agents alongside chat and cowork.

- Chat, cowork and the coding agents draw from the same usage limit. One long agent task can use all of it and leave nothing for chat.
- The guard stops the agents at a percentage you choose (defaults: 80% of the 5-hour limit, 85% of the weekly limit), so some quota stays for your chats and everyday tasks.
- Professional developers can use it too, but it is not built for teams, API-key spend or CI.
- Chats are never touched: the guard only runs as hooks inside the coding agents.

Standard library only (Python 3.8+). No dependencies.

## What it does

| Usage | Behaviour |
|---|---|
| under 60% | nothing |
| 60% and up | prompts get a note telling Claude to avoid parallel agents and use a cheaper model for subagents |
| 5-hour at 80% or weekly at 85% | prompts are blocked, and every tool call is denied and the turn is stopped, so a long task halts mid-way |
| usage unknown | everything is allowed. A broken or unreachable data source never locks you out |

Blocked messages show the current %, the reset time, and that Claude Code is paused to save quota for chats.

Thresholds live in one file: `~/.claude/usage-guard/config.json`.

## Install

```
python install.py                # files + skill + hooks
python install.py --statusline   # also a "session % | week %" status line (only if you have none)
python install.py --uninstall    # remove our entries from settings.json (add --purge to delete files)
```

The installer edits only its own entries in `~/.claude/settings.json`, writes a backup to `settings.json.bak-usage-guard`, and refuses to touch a settings file that isn't valid JSON. Start a new Claude Code session afterwards so the hooks load.

## Override (urgent work)

Either set `CLAUDE_GUARD_OFF=1`, or create the file `~/.claude/usage-guard/override` (delete it to turn the guard back on). In the desktop app the file is the practical switch.

## Where the usage numbers come from (read this)

Anthropic does not document a usage API, and hooks do not receive usage data. The script tries, in order:

1. **Status line snapshot.** Claude Code passes official `rate_limits` data (`five_hour` / `seven_day`, `used_percentage`, `resets_at`) to the status line command only. `statusline.py` saves it to a file the hooks read. Needs `--statusline` and a client that runs the status line (the terminal CLI does; **not confirmed in the desktop app**).
2. **Own 60-second cache** (failures are cached too, so a dead endpoint never slows hooks).
3. **`GET https://api.anthropic.com/api/oauth/usage`** with the OAuth token from `~/.claude/.credentials.json`, `CLAUDE_CODE_OAUTH_TOKEN`, or the macOS keychain. The endpoint is **undocumented and may change**. The request header and the token lookup are best guesses and **have not been tested against a live account** by the author. The token is never printed or logged.
4. **The copy of that response Claude Code keeps in `~/.claude.json`** (`cachedUsageUtilization`). Field names were checked against a real file. It can be hours old; it is still used while its window is open, because usage only rises within a window (an old reading can only under-count, never cause a false block). A window whose reset time has passed is treated as unknown.

**Expect the guard to see nothing, and therefore allow everything, if none of these sources is live on your setup.** That is deliberate, but it means you should check `python ~/.claude/usage-guard/get_usage.py` and confirm it prints real numbers.

## Hook formats used

- `UserPromptSubmit` (no matcher): block with `{"decision":"block","reason":"..."}`; warn with `systemMessage` (to you) plus `hookSpecificOutput.additionalContext` (to Claude).
- `PreToolUse` with `"matcher": "*"`: `{"continue": false, "stopReason": "...", "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "..."}}`. Per the hooks docs, `continue: false` alone does not block a tool call, so `deny` is what blocks; `continue: false` makes Claude stop instead of carrying on. How the two interact when sent together is not spelled out in the docs.
- Hook timeout 10 s; the hooks always exit 0 and print nothing on any internal error.
- The installed command is quoted for Git Bash, the default hook shell on Windows.

## Claude skill

`skill/SKILL.md` is installed to `~/.claude/skills/usage-guard/`. It tells Claude to check usage before big or multi-agent work and explains the levels.

## Tests

```
python -m unittest discover -s tests -v
```

They use a temporary HOME and fake usage via the `USAGE_GUARD_FAKE` environment variable (JSON, or `unknown`), never your real settings.

## Not affiliated with Anthropic

Unofficial community tool, provided as is under the MIT license.
