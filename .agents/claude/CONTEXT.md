# Claude Code context

Facts are marked V (verified on a real install, 2026-12-06, Windows 11, Claude desktop app Code tab) or U (unverified: from docs or READMEs).

## Hook configuration

- `settings.json` shape: `hooks.<Event>[] = {matcher?, hooks:[{type:"command", command, timeout}]}`. (U for exact docs wording; V that our entries are accepted and run.)
- UserPromptSubmit takes no matcher. PreToolUse uses `"matcher": "*"` to match all tools. (U)
- `timeout` is in seconds. We use 10. (U)
- Hooks run through Git Bash by default on Windows, so the command is quoted for bash with forward-slash paths. It breaks if Claude Code falls back to PowerShell. (U)
- **V: hooks run in the desktop app.** Our hook wrote its cache file seconds before this was checked.

## Output formats

- Block a prompt: `{"decision":"block","reason":"..."}` (reason shown to the user). (U)
- Block a tool: `{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"..."}}`. (U)
- Stop the whole turn: `{"continue":false,"stopReason":"..."}`. Docs say it does not block a tool call by itself, so send it together with the deny. How the two interact is not documented. V 2026-12-12 in the desktop app: the tool call was refused and the turn stopped.
- Warn: `systemMessage` (to the user) plus `hookSpecificOutput.additionalContext` (to Claude). (U)
- The shared `warnings` setting turns this off (core returns `ok` instead of `warn`); the cloud budget script reads its own copy from `budget.json`. The block and deny outputs are unaffected.
- Exit code 2 blocks. See CONVENTIONS: never let a hook exit 2 by accident. (V for the missing-script case)

## Usage sources (best first)

1. **Status line snapshot.** Claude Code passes `rate_limits.five_hour|seven_day.{used_percentage, resets_at (epoch seconds)}` to the status line command only, not to hooks. `aug.py statusline` saves it. **V: on the desktop app no snapshot appeared**, so assume the status line does not provide it there. Works in the terminal CLI. (U)
2. **Own cache** `cache.json`, 60 s, failures cached too.
3. **OAuth usage endpoint: removed (decision 2026-12-06).** Not shipped: undocumented and likely against provider terms for subscription tokens. Do not re-add token or network sources without the owner's written approval and a terms check (`LEGAL.md`).
4. **`~/.claude.json` key `cachedUsageUtilization`** (V shape): `{fetchedAtMs, accountUuid, utilization:{five_hour:{utilization, utilization_precise, resets_at(ISO)}, seven_day:{...}}}`. Used while the window is open. Observed about 15 h stale on this machine.
5. **Desktop app usage tool** `mcp__ccd_session_mgmt__get_usage` (V, 2026-12-12, Windows): a `PostToolUse` hook with that exact matcher receives `tool_response` as a list of `{type:"text", text:<JSON>}`; the JSON has `plan.status` and `plan.windows[{label, percentUsed, resetsAt}]` (labels `5-hour limit`, `Weekly · all models`). Hooks see `CLAUDE_CODE_ENTRYPOINT=claude-desktop` there (V). The tool is deferred, so Claude loads it with ToolSearch. Internal to the app and undocumented.
6. **Desktop cache `plan-usage-history.json`** (V shape): `{version:2, samples:[{t (ms), org, u:{fh, sd}}]}`; `fh` = 5-hour %, `sd` = weekly %; **no reset times**, so use only while fresh. Pick the sample with the highest `t`, filter by `org` matching the organization UUID when known. Windows location observed: `%LOCALAPPDATA%\Claude-Data\<install-id>\`; use a glob. macOS (`~/Library/Application Support/Claude/`) and Linux (`$XDG_CONFIG_HOME` or `~/.config/Claude/`) paths are U.

## Code map

`src/aug.py` launcher; `agents_usage_guard/`: `core.py` (paths, config, switches, decision), `providers/claude.py` (sources, merge = highest value per window across usable readings), `adapters/claude.py` (hook output, settings edits), `hooks.py`, `log.py` (event log and last hook run), `installer.py`, `cli.py`. Installed copy lives in `~/.agents-usage-guard/app/`. Hook command: `"<python>" "<app>/aug.py" hook claude <prompt|pretool|posttool> || true`.

## Legacy install (the prototype, handled by `install`)

Earlier versions installed to `~/.claude/usage-guard/` with markers `usage-guard/guard.py` and `usage-guard/statusline.py` in `settings.json`, a skill at `~/.claude/skills/usage-guard/`, and a Desktop toggle `Usage Guard Toggle.cmd` writing the old override path. `install` replaces these in place, maps old thresholds into the new config, removes the old scripts last, and keeps the old override file and `CLAUDE_GUARD_OFF` as aliases (done and tested).

## Open questions

Does `continue:false` plus `deny` stop a long task live? Does the status line ever run in the desktop app? Do macOS/Linux desktop cache paths match?
