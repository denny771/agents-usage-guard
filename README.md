# agents-usage-guard

A hard stop for coding agents (Claude Code now; Codex and others planned) when your subscription usage crosses a percentage you choose, so some quota is kept for your chats.

> **Status: v0.1 in progress.** Only Claude Code is implemented. It is tested on Windows with fake usage data; macOS and Linux are covered by a CI workflow that has not run yet. Codex, a control dashboard and more are planned: see [PLAN.md](PLAN.md). Nothing here has been published or released.

## Who this is for

This is **not a professional developer kit.** It is for ordinary subscribers who use coding agents alongside chat and cowork.

- Chat, cowork and the coding agents draw from the same usage limit. One long agent task can use all of it and leave nothing for chat.
- The guard stops the agents at a percentage you choose (defaults: 80% of the 5-hour limit, 85% of the weekly limit), so some quota stays for your chats and everyday tasks.
- Professional developers can use it too, but it is not built for teams, API-key spend or CI.
- Chats are never touched: the guard only runs as hooks inside the coding agents.

Python 3.9+, standard library only. No dependencies.

## What it does

| Usage | Behaviour |
|---|---|
| under 60% | nothing |
| 60% and up | prompts get a note telling Claude to avoid parallel agents and use a cheaper model for subagents |
| 5-hour at 80% or weekly at 85% | prompts are blocked; every tool call is denied and the turn is stopped, so a long task halts mid-way |
| usage unknown | everything is allowed. A broken or unreachable data source never locks you out |

Blocked messages show the current %, the reset time, and that the agent is paused to save quota for chats.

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
| `off` / `on` | turn the guard off (creates an override file) / on again |
| `set claude 5h 70` | change a threshold (`5h`, `7d`, `warn`); also `oauth on\|off`, `enabled on\|off` |
| `install` / `uninstall [--purge]` | add or remove the hooks |
| `doctor` | check the installation and every usage source, and say what is blind |

Settings live in `~/.agents-usage-guard/config.json`.

## Switching it off (urgent work)

`aug off`, or create the file `~/.agents-usage-guard/override`, or set `AGENTS_USAGE_GUARD_OFF=1`. The old prototype's override file and `CLAUDE_GUARD_OFF=1` still work. Takes effect on the next prompt or tool call. In the desktop app the file is the practical switch.

## Where the usage numbers come from (read this)

Anthropic does not document a usage API, and hooks do not receive usage data. Candidate sources, all optional:

1. **Status line snapshot.** Claude Code passes official `rate_limits` data to the status line command only; `--statusline` saves it for the hooks. Works in the terminal CLI. **On the desktop app (tested on Windows) the status line did not provide it.**
2. **Claude desktop cache** (`plan-usage-history.json`). Has 5-hour and weekly percentages but no reset times, so it is used only while fresh (10 minutes). Windows layout verified; the macOS and Linux locations are unverified guesses.
3. **The last usage response Claude Code keeps in `~/.claude.json`.** Used while its window is still open, because usage only rises inside a window (an old reading can only under-count). A window whose reset time has passed is treated as unknown.
4. **Usage endpoint with your OAuth token (`aug set claude oauth on`).** **Off by default, and risky:** the endpoint is undocumented, and Anthropic's terms are reported to limit subscription tokens to its own products, so using it may breach them. Read `.agents/shared/LEGAL.md` first. This path has not been tested against a live account. The token is read per call and never printed, logged or stored.

When several sources are usable, the highest value per window wins. Results are cached for 60 seconds.

**If none of these is live on your setup, the guard sees nothing and allows everything.** That is deliberate, but check `aug doctor` to confirm you are actually protected. On the author's Windows desktop-app setup, the desktop cache and `~/.claude.json` copy were hours old, so coverage was weak.

## Hook formats used

- `UserPromptSubmit` (no matcher): block with `{"decision":"block","reason":"..."}`; warn with `systemMessage` (to you) plus `hookSpecificOutput.additionalContext` (to Claude).
- `PreToolUse` with `"matcher": "*"`: `{"continue": false, "stopReason": "...", "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "..."}}`. Per the hooks docs, `continue: false` alone does not block a tool call, so `deny` is what blocks. How the two interact when sent together is not documented, and a live stop has not yet been observed.
- Hook timeout 10 s. Hooks always exit 0 and print nothing on any internal error. The installed command ends in `|| true` because a missing script would otherwise exit 2, and exit 2 blocks everything.
- The installed command is quoted for Git Bash, the default hook shell on Windows.

## Claude skill

Installed to `~/.claude/skills/usage-guard/`. It tells Claude to check usage before big or multi-agent work and explains the levels.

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
