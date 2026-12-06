# Cross-agent usage guard: gap check and design (draft, 2026-12-06)

Status: research only, no code. Hook formats below come from official docs read through summaries; verify against each tool's current docs before coding.

## 1. Gap check

Enforcing guards that already exist (READMEs read, source not read):

| Project | Agents | Enforces? | Notes |
|---|---|---|---|
| Melonisjy/claude-ration | Claude | Yes | 5h + weekly, prompt + tool deny, timed override, Windows CI |
| Vrakoss/claude-usage-guard | Claude | Yes | OAuth endpoint, exempts read-only tools |
| vickingur/usage-guard | Claude + Codex | Yes (PreToolUse hold) | not yet read in detail |
| agent-layer-mcp/usage-guard | Claude + Codex | Asks agent to wrap up | not yet read in detail |
| Hiosdra/codex-usage-guard | Codex | Prompt block only | macOS/Linux, uses `codex app-server` `account/rateLimits/read` |
| bmajor94/quota-guard | Claude, Codex, Gemini | No: routing advice | YAML thresholds |
| Blitz00X/agentcap | Codex, Gemini | API-key spend only | not subscription quota |
| Multi-agent monitors (caut, clanker-usage, cclimits, OpenUsage ...) | many | No: display only | usable as data sources |

Conclusion: Claude + Codex enforcement is already covered by at least two projects. The only open slot is Gemini, and that is blocked by data (section 2).

## 2. Can each agent be guarded?

| | Claude Code | Codex CLI | Gemini CLI |
|---|---|---|---|
| Prompt hook | UserPromptSubmit | UserPromptSubmit | BeforeAgent |
| Tool hook | PreToolUse, matcher `*` | PreToolUse, matcher `*`/empty | BeforeTool, matcher `*`/empty (regex) |
| Block prompt | `{"decision":"block","reason"}` | same (or exit 2) | `{"decision":"deny","reason"}` (or exit 2) |
| Block tool | `hookSpecificOutput.permissionDecision:"deny"` | same | `{"decision":"deny","reason"}` (or exit 2) |
| Stop whole turn | `continue:false` + `stopReason` | NOT supported for PreToolUse | `continue:false` + `stopReason` |
| Warn / context | `systemMessage`, `additionalContext` | `systemMessage`, `additionalContext` | `systemMessage`, `additionalContext` |
| Timeout unit | seconds | seconds | milliseconds |
| Usage data in hook input | none | none | none |
| Usage data elsewhere | status line `rate_limits`; undocumented `/api/oauth/usage` | `codex app-server` `account/rateLimits/read`; session files | none documented (interactive `/stats` only) |

Gemini caveat: the Gemini docs site says Gemini CLI was replaced by Antigravity CLI on 2026-06-18; hook pages are from April 2026. Firing of hooks in headless mode is unverified for Gemini.

## 3. Design (if built)

- **core**: config (thresholds, per-agent), 60 s cache incl. failures, override file/env, unknown = allow, message text, atomic writes. No agent knowledge.
- **providers** (plugins returning `{five_hour_pct, seven_day_pct, resets}` or unknown): claude (status line snapshot, OAuth, `~/.claude.json` copy), codex (app-server call, session files), gemini (none yet). Prefer shelling out to existing readers (cclimits, clanker-usage) over re-implementing.
- **adapters** (one per agent): translate core decision into the table in section 2. Install/uninstall merges only its own hook entries.
- **tests**: each adapter fed fake usage via env var, as in this repo.

## 4. Risks

- Hooks are guardrails, not hard boundaries (OpenAI says so for Codex).
- Readers use local credentials/undocumented endpoints; they can break.
- Claude desktop app often has no live usage source (see README).
- Three agents = about 3x test and docs-drift maintenance.

## 5. Recommendation

Do not build a new central repo yet. Read vickingur/usage-guard and agent-layer-mcp/usage-guard first. If one already covers Claude + Codex well, contribute there (our extras: warn note for fewer agents/cheaper model, file+env override, stale-but-open-window logic). Revisit Gemini only if it exposes a quota source.

## 6. Update after reading the two Claude + Codex projects (2026-12-06)

- **vickingur/usage-guard**: never denies. It stalls each tool call (sleeps inside the hook) until a window resets or usage falls back to a pace line. Thresholds 5h 95 / 7d 90. Fail-open. macOS/Linux only. 0 stars, last commit Oct 20, no CONTRIBUTING, one open PR by the author.
- **agent-layer-mcp/usage-guard**: reserve-based (5h reserve 8%, weekly reserve 5%), blocks only in its "queue" state (prompt block + tool deny + continue:false), otherwise advice and model-stepping. Reads a Claude Desktop cache file, the OAuth endpoint (conflicts with its own privacy README), and `codex app-server`. Hooks run `/bin/sh`, so likely broken on native Windows. Larger footprint (dashboard, tray, global env changes). CONTRIBUTING welcomes focused PRs but bans credential scraping.
- Neither does "hard stop at a chosen percentage + warn note + file/env override" simply. Ours is smaller and different, not a duplicate of either.
- Local check: `plan-usage-history.json` exists in this app's data folder (version 2, 9 samples) but was about 10.7 h old, like the `~/.claude.json` copy, so it does not fix the stale-data problem.
