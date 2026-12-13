# agents-usage-guard

A hard stop for coding agents (Claude Code now; Codex and others planned) when your subscription usage crosses a percentage you choose, so some quota is kept for your chats.

> **Status: v0.1.1, first working cut (Claude Code only).** Tested on Windows, including a live stop in a real Claude Code session. macOS and Linux are covered by a CI workflow but have not been tried on real machines. Codex, a control dashboard and more are planned: see [PLAN.md](PLAN.md). Early software: check `aug doctor` to see whether your setup gives the guard any usage data.

## Who this is for

This is **not a professional developer kit.** It is for ordinary subscribers who use coding agents alongside chat and cowork.

- Chat, cowork and the coding agents draw from the same usage limit. One long agent task can use all of it and leave nothing for chat.
- The guard stops the agents at a percentage you choose (defaults: 80% of the 5-hour limit, 85% of the weekly limit), so some quota stays for your chats and everyday tasks.
- Professional developers can use it too, but it is not built for teams, API-key spend or CI.
- Chats are never touched: the guard only runs as hooks inside the coding agents.

Python 3.9+, standard library only. No dependencies.

## Supported providers and how each is stopped

| Agent | Status | How it is stopped | Where usage comes from |
|---|---|---|---|
| Claude Code (CLI and desktop app) | **Working (v0.1.1)** | Official hooks: prompts are blocked and every tool call is denied | Local files, and in the desktop app its usage tool (see below); if none is live, nothing is stopped |
| OpenAI Codex | Planned (v0.2) | Its hooks, once verified | Its own local interface, to be verified |
| Google Gemini / Antigravity | Blocked | Hooks exist, but no usable usage source yet | None documented |

Only the Claude row is implemented and tested. See [PLAN.md](PLAN.md) for the roadmap.

## What it does

| Usage | Behaviour |
|---|---|
| both windows under their warn level (60% by default) | nothing |
| 5-hour or weekly at its warn level | prompts get a note telling Claude to avoid parallel agents and use a cheaper model for subagents (nothing with warnings off) |
| 5-hour at 80% or weekly at 85% | prompts are blocked; every tool call is denied and the turn is stopped, so a long task halts mid-way |
| usage unknown | everything is allowed. A broken or unreachable data source never locks you out |

Blocked messages show the current %, the reset time, and that the agent is paused to save quota for chats.

## Your data never leaves your computer

This tool works with your own provider accounts, so privacy is a hard rule, not a feature:

- **No network calls.** The guard, the installer and the commands never connect to the internet. Nothing is sent to the author, to a server of ours, or to any third party. There is no telemetry, analytics, crash reporting or update check. (The only thing the installer runs is our own hook command, locally, as a self-test.)
- **Your provider tokens stay yours.** We do not read, copy, store or send your access tokens, API keys, login files or keychain entries. The guard never asks for them.
- **Your personal information is not touched.** We do not read your prompts, conversations, code or account details. The only numbers we read are your usage percentages and reset times, from files the agent already keeps on your computer.
- **What we store**, all in `~/.agents-usage-guard/` on your machine: your settings, a short-lived cache of the usage numbers, the on/off override, when each hook last ran, and a small [log](#the-log) of stops and warnings. Delete it any time with `aug uninstall --purge`.
- **Your agent talks to its own provider as it always did.** That traffic belongs to the agent, not to this tool, and we do not intercept or change it.

A test fails the build if network or token code is added to the Claude provider. You can check the code yourself: it is small, standard library only.

## Install

```
python install.py                # hooks + skill (also migrates the earlier prototype, if present)
python install.py --statusline   # also set a "session % | week %" status line, if you have none
python install.py --uninstall    # remove our entries from settings.json (--purge also deletes all files)
```

The installer edits only its own entries in `~/.claude/settings.json`, keeps a backup (`settings.json.bak-usage-guard`), refuses to touch a file that is not valid JSON, runs the installed hook command once as a self-test, and copies the program to `~/.agents-usage-guard/app/`. Start a new Claude Code session afterwards so the hooks load.

## Commands

Run `python ~/.agents-usage-guard/app/aug.py <command>` (alias it to `aug` if you like), or `python src/aug.py <command>` from a checkout.

| Command | What it does |
|---|---|
| `status` | switch state, thresholds, current usage, source and age |
| `usage` | usage as JSON, or `unknown` |
| `off [--for 2h]` / `on` | turn the guard off (creates an override file), for good or for a while / on again |
| `set claude 5h 70` | change a threshold: stop `5h`, `7d`; warn `warn-5h`, `warn-7d`, or `warn` for both; also `enabled on\|off` |
| `warnings off` / `warnings on` | stop or resume the usage warnings, for every provider; the hard stop is not affected |
| `install` / `uninstall [--purge]` | add or remove the hooks |
| `doctor` | check the installation, the settings and every usage source, show when each hook last ran, test the installed command, and say what is blind |

Settings live in `~/.agents-usage-guard/config.json`. Each agent has `stop_5h`, `stop_7d`, `warn_5h` and `warn_7d`. The older single `warn` key still works, but only for a window that has no `warn_5h` or `warn_7d` of its own (a newly created config has both).

## Turning the warnings off

Past a warn level (60% by default, set separately for the 5-hour and weekly windows) the guard tells the agent to conserve quota: no parallel subagents, a cheaper model. If you do not want that, run `aug warnings off` (or set `"warnings": false` in `config.json`). It applies to every provider, and the stop at your limits works exactly as before. The desktop app may still ask the agent to refresh an old reading, because the stop depends on it. A project with the cloud budget keeps its own copy of the setting: run `cloud install` there again and commit. The setting of whoever runs `cloud install` wins, so a value edited into `budget.json` by hand is replaced.

## Switching it off (urgent work)

`aug off`, or create the file `~/.agents-usage-guard/override`, or set `AGENTS_USAGE_GUARD_OFF=1`. The old prototype's override file and `CLAUDE_GUARD_OFF=1` still work. Takes effect on the next prompt or tool call. In the desktop app the file is the practical switch.

**For a while only:** `aug off --for 2h` (also `90m` or `1h30m`, up to 168h) turns the guard off and lets it come back on by itself. Re-run `python install.py` first: an older installed copy would stay off, so the command refuses there. A plain `aug off`, or a file you make yourself (empty, or any text that is not a timed entry naming `until`), stays off until you remove it. `aug off` after a timed one removes the time limit.

The timed file holds `{"until": <epoch seconds>}`. If that expiry is damaged or more than 7 days ahead, the guard stays **on**, and `status` and `doctor` say so: you asked for a limited pause, and a stop you can see and override again is safer than a guard that stays off without anyone noticing. A file that cannot be read at all counts as a plain switch (off), and `status` and `doctor` say that too. If a file from an earlier pause is still there when you are stopped, empty it (or run `aug off`) rather than creating it again.

## The log

`~/.agents-usage-guard/guard.log` records each stop and warning the agent was given, `aug off` / `aug on`, and hook errors. A line holds a UTC time, fixed words, percentages or minutes, and for an error its type name. It never holds tokens, prompts, tool names or inputs, project paths, session ids or anything from a conversation. It is kept to about 64 KB, with one older file (`guard.log.1`), and it stays on your computer. A log that cannot be written is ignored; it never changes what a hook answers. `aug off` by hand-made file or environment variable is not logged.

## Cloud sessions (claude.ai/code)

Your local install does nothing there, and a cloud session cannot see your usage percentage (checked on a real session). What you can do is cap **each cloud session** by tool calls and active minutes:

```bash
python src/aug.py cloud install path/to/your/project                 # defaults: 100 tool calls, 60 minutes
python src/aug.py cloud install . --tool-calls 200 --minutes 90      # your own limits
```

Both commands refuse a project whose `.claude` files or folders are links, and change nothing. Then commit and push the project's `.claude/` folder. The guard warns at 80% of the budget (unless warnings are off), then refuses further tools. You can still type, and plain git commands still run so you can save work: `status`, `diff`, `log`, `add`, `commit -m "one line"` and `push` to `origin`, one at a time, with no shell characters, and no wildcards or braces outside quotes. "Active minutes" is the time between tool calls and prompts; a longer pause counts as 5 minutes. Remove it with `python src/aug.py cloud uninstall path/to/your/project`.

Know the limits: this is **not your plan usage**; several sessions can still use up your week; it covers only repositories where you added it, in sessions with that one repository; a paused or resumed session keeps its count only while its machine keeps the temporary files; it is a guardrail, not a security boundary. `aug off` and the local override file do not reach the cloud: set `AGENTS_USAGE_GUARD_OFF=1` in the cloud environment instead. The hook uses a POSIX shell, so a collaborator on Windows without Git Bash may see a harmless hook error. Ordinary claude.ai chat cannot be stopped.

## Where the usage numbers come from (read this)

Anthropic does not document a usage API, and hooks do not receive usage data. Candidate sources (all optional):

1. **Status line snapshot.** Claude Code passes official `rate_limits` data to the status line command only; `--statusline` saves it for the hooks. Works in the terminal CLI. **On the desktop app (tested on Windows) the status line did not provide it.**
2. **Claude desktop cache** (`plan-usage-history.json`). Has 5-hour and weekly percentages but no reset times, so it is used only while fresh (10 minutes). Windows layout verified; the macOS and Linux locations are unverified guesses.
3. **The last usage response Claude Code keeps in `~/.claude.json`.** Used while its window is still open, because usage only rises inside a window (an old reading can only under-count). A window whose reset time has passed is treated as unknown.
4. **Claude desktop app usage tool** (verified on Windows). The app gives the agent a tool, `mcp__ccd_session_mgmt__get_usage`, with live percentages and reset times. A `PostToolUse` hook saves what it returns. When the saved reading is missing or more than 10 minutes old, the guard asks Claude to call the tool, at most once per 10 minutes in each session and each subagent. The tool is never blocked. Re-run `python install.py` to add this hook to an existing install.

   Limits of source 4: it works only if Claude follows the request; usage can pass the stop level between two readings; each refresh costs a little quota; the tool is internal to the app and undocumented, so an app update can change or remove it. Subagents are not asked. While you are stopped nothing refreshes the reading, so if Anthropic resets your limit early or you upgrade your plan, the stop stays until the old reset time: use the override.
There is deliberately **no** source that logs in with your account token or calls a provider's servers: Anthropic's terms are reported to limit subscription tokens to its own products, so we left it out. The guard makes no network calls itself; in source 4 the desktop app fetches your usage, as it does for its own usage card.

When several sources are usable, the highest value per window wins. Results are cached for 60 seconds.

**If none of these is live on your setup, the guard sees nothing and allows everything.** That is deliberate, but check `aug doctor` to confirm you are actually protected. On the author's Windows desktop-app setup the two cached files were hours or days old, so source 4 is what protects it.

## Hook formats used

- `UserPromptSubmit` (no matcher): block with `{"decision":"block","reason":"..."}`; warn with `systemMessage` (to you) plus `hookSpecificOutput.additionalContext` (to Claude).
- `PreToolUse` with `"matcher": "*"`: `{"continue": false, "stopReason": "...", "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "..."}}`. Per the hooks docs, `continue: false` alone does not block a tool call, so `deny` is what blocks. Sent together with `continue: false`, a live stop was observed on Windows: the tool call was denied and the turn ended.
- Hook timeout 10 s. Hooks always exit 0 and print nothing on any internal error. The installed command ends in `|| true` because a missing script would otherwise exit 2, and exit 2 blocks everything.
- The installed command is quoted for Git Bash, the default hook shell on Windows.

## Claude skill

Installed to `~/.claude/skills/usage-guard/`. It tells Claude to check usage before big or multi-agent work and explains the levels.

## Contributing and issues

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to contribute and how to raise an issue (forms for bugs, features and new providers).

## Open tasks

Want to help? [TASKS.md](TASKS.md) lists what is open, split into now, next and later, with an easy starting point for newcomers. Tasks live as [issues labelled `task`](https://github.com/denny771/agents-usage-guard/issues?q=is%3Aissue+is%3Aopen+label%3Atask): comment "I'll take this" to claim one. The [task board](https://github.com/users/denny771/projects/1) shows them by status.

## For contributors and their agents

See [`.agents/`](.agents/README.md): shared project context, conventions, and one folder per provider. Local secrets go in `.agents/.secrets/` (git-ignored).

## Tests

```
python -I -m unittest discover -s tests -v
```

They run in a temporary home folder with the desktop app's cache locations redirected, and fake usage comes from `AGENTS_USAGE_GUARD_FAKE` (JSON, or `unknown`), never your real settings.

## Similar projects

Others solve parts of this differently: [claude-ration](https://github.com/Melonisjy/claude-ration) (Claude, token-based, timed override), [vickingur/usage-guard](https://github.com/vickingur/usage-guard) (Claude and Codex, stalls calls until usage paces down), [agent-layer-mcp/usage-guard](https://github.com/agent-layer-mcp/usage-guard) (Claude and Codex, reserve-based with advice and a dashboard), [codex-usage-guard](https://github.com/Hiosdra/codex-usage-guard) (Codex prompts), and display-only monitors such as caut and clanker-usage. Compare before choosing.

## License, name and contributors

The code is MIT-licensed: use it, change it, build on it, even sell it. The **name is not licensed**: a modified, forked or commercial version must use a different name. See [TRADEMARKS.md](TRADEMARKS.md). People who helped are listed in [CONTRIBUTORS.md](CONTRIBUTORS.md).

## Not affiliated with any provider

Unofficial community tool. Not affiliated with or endorsed by Anthropic, OpenAI, Google or any other provider; product names are used only to say what it works with. Provided as is, with no warranty. Hooks are guardrails, not a security boundary.
