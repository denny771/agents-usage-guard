# Plan: agents-usage-guard (cross-agent hard-stop usage guard; short CLI alias `aug`)

Status: plan only. Facts about other tools' hooks and usage sources come from docs read through summaries and READMEs; each release has a "verify first" gate for exactly that reason.

## 1. Goal and non-goals

**Goal.** One open-source tool that stops coding agents (Claude Code, Codex, later others) when subscription usage crosses a user-set percentage, so the remaining quota stays free for chat use. One config, one control surface, Windows/macOS/Linux.

**Non-goals.**
- Not a usage monitor or pretty dashboard of spend (many exist).
- Not API-key spend control (agentcap, proxies exist).
- Not a security boundary: hooks are guardrails, and the README says so.
- No quota bypass, account rotation, cookie scraping.

## 2. Principles

1. **Unknown means allow.** No data, stale-expired window, or any internal error: allow, exit 0, no noise.
2. **Honest about blindness.** `status` and `doctor` always say which source is live and how old it is. A guard that sees nothing must say so loudly.
3. **No credentials, no network.** Token-based sources were removed (2026-12-06); do not add them back without the owner's written approval.
4. **Zero runtime dependencies** (Python 3.9+ standard library). One file layout works on all three OSes.
5. **Fully removable.** Uninstall removes only our entries and leaves a backup; `--purge` removes files.
6. **Instant override.** File switch + env var + CLI + dashboard, all equivalent, effective on the next hook call.
7. **Local only.** No telemetry, no network except opt-in provider calls.

## 3. Architecture

```
agent hook ──> adapter (per agent) ──> core.decide(usage, config) ──> decision
                    ^                         ^
                    |                         └── providers (per agent) -> Usage
              agent-specific JSON         config + state in ~/.agents-usage-guard/
```

- **core**: config load/validate, thresholds, decision (`allow | warn | stop`), message text, cache (60 s, failures cached, atomic writes), override check.
- **providers**: return `Usage{ windows: [{name: "5h"|"7d", pct, resets_at, observed_at}], source }` or `None`. A window whose `resets_at` passed is dropped. An old reading with an open window is kept (usage only rises inside a window).
- **adapters**: translate a decision to each agent's hook output and install/uninstall that agent's hook entries.
- **control**: CLI (`agents-usage-guard`) and, from v0.3, a localhost dashboard. Both only edit config/state files; hooks read those files.
- **State dir**: `~/.agents-usage-guard/` (`config.json`, `override`, `cache.json`, `snapshots/`). Windows uses `%USERPROFILE%\.agents-usage-guard\`.

### Config (v1 schema, stable from 1.0)
```json
{
  "enabled": true,
  "agents": {
    "claude": {"enabled": true, "stop_5h": 80, "stop_7d": 85, "warn_5h": 60, "warn_7d": 60},
    "codex":  {"enabled": true, "stop_5h": 80, "stop_7d": 85, "warn_5h": 60, "warn_7d": 60}
  },
  "cache_seconds": 60
}
```
Validation: numbers 1-100, unknown keys ignored, invalid file means defaults + `doctor` warning (never a crash).

### Hook command portability
Hook commands call the absolute interpreter path (`sys.executable` at install time) with forward-slash paths. Per agent: Claude uses Git Bash by default on Windows (quoted command); Codex supports `command_windows`. The installer tests the exact installed command once and prints the result.

## 4. Releases

### v0.1 Claude hard stop, three OSes (starting point: existing code)
Scope
- Refactor current scripts into core + claude provider + claude adapter under the new state dir; keep the old `~/.claude/usage-guard` path working via migration.
- Claude providers: statusline snapshot, `~/.claude.json` cache, Claude Desktop `plan-usage-history.json` (check the real file format first; ours had a `samples[].u` object and was ~11 h old).
- Hooks: UserPromptSubmit (`decision: block`), PreToolUse matcher `*` (`permissionDecision: deny` + `continue: false`), warn note via `systemMessage` + `additionalContext`.
- CLI: `status`, `on`, `off`, `set <agent> <5h|7d|warn|warn-5h|warn-7d> <n>`, `warnings on|off`, `install`, `uninstall [--purge]`, `doctor`.
- Skill file (`SKILL.md`) installed for Claude.
- Installer: merge-only, backup, idempotent, refuses invalid JSON.
Verify first
- Run on a real Windows, macOS and Linux Claude Code CLI; confirm hooks fire and a deny stops a multi-step task.
- Confirm in the desktop app Code tab that hooks fire (docs say yes; ours not yet seen live).
- Confirm `continue:false` + `deny` precedence by observation.
Done when
- Test suite green on Windows, macOS, Linux in CI (Python 3.9 and latest).
- README states each source's status honestly.

### v0.2 Codex
Scope
- Codex provider: `codex app-server` JSON-RPC `account/rateLimits/read` (5 s timeout, short cache), fallback to the newest `token_count` rate-limit entry in `~/.codex/sessions/*.jsonl`. Map `primary/secondary` + `windowDurationMins` (300 / 10080) to 5h/7d; ignore unknown plan shapes (Business/Enterprise limits become "unknown" until supported).
- Codex adapter: write `~/.codex/hooks.json` (UserPromptSubmit, PreToolUse matcher `*`), `command_windows` for Windows. Block formats: prompt `decision: block`; tool `permissionDecision: deny`. Note: `continue:false` is not supported for Codex PreToolUse, so a stop is per-call denial; document it.
- Handle Codex hook trust: do not write trust hashes silently. Print the `/hooks` approval step (desktop: Settings > Hooks).
Verify first
- Read current Codex hook docs and payloads; test on codex-cli current version on all OSes.
- Confirm whether the Codex desktop app and IDE extension run command hooks.
Done when
- Fake-usage tests for both agents; real smoke test on Windows and one other OS; uninstall leaves `hooks.json` valid.

### v0.3 Control panel (localhost dashboard)
Scope
- `agents-usage-guard dashboard` serves a small static page + JSON API on `127.0.0.1` only, random port, opens browser.
- Controls: master on/off, per-agent on/off, edit thresholds, "pause for N minutes", live status (source, age, %, resets), uninstall per agent / everything.
- No frameworks: `http.server` + one HTML file.
Security requirements (release blockers)
- Bind 127.0.0.1 only; reject non-loopback `Host` headers (DNS rebinding).
- Per-launch random token required on every API call (header, not query string); token file created with owner-only permissions.
- Reject requests with a foreign `Origin`; no CORS; state changes only via POST/PUT with JSON content type.
- Validate and clamp all inputs; write config atomically; never execute strings from requests.
- Dashboard stops after idle timeout (default 15 min).
- Uninstall action shows exactly what will be removed and requires a confirm token.
- Security tests: rebinding, CSRF from another origin, missing/incorrect token, path traversal.
- Known tension: an agent running on the same machine can read the token file and call the API. The dashboard is a convenience for the human, not protection against the agent; document it. The `off` file/CLI has the same property.
Done when
- All security tests pass on three OSes; manual review checklist signed off.

### v0.4 Hardening and polish
- Warn-level guidance tuning (fewer agents, cheaper model) and per-agent wording.
- Timed override (`off --for 2h`) that expires on its own.
- `doctor`: sources found, ages, last hook run, installed-command test, config validity.
- Log file with rotation, never containing tokens, prompts, or tool inputs.
- Stop messaging: show % and local reset time; optional desktop notification.
- Migration/upgrade path; `agents-usage-guard update-check` is out of scope (no telemetry).
- Performance budget: hook p95 under 150 ms warm (measured; ours was ~0.4 s cold on Windows).

### v0.5 Third agent (research gate, may be skipped)
- Candidates: Gemini CLI / Antigravity CLI, others with hooks.
- Gate: only proceed if the agent exposes a readable, documented quota source. Today Gemini exposes only interactive `/stats` and per-run stats; no remaining-quota source was found, so a hard stop is not possible. Alternative (clearly labeled estimate): count requests/tokens per run against the published daily limit. Ship only if labeled "estimated" in `status` and thresholds.
- Provider/adapter interface frozen and documented so others can contribute agents.

### v1.0 Stable
- Frozen config schema + semver policy; deprecation notes.
- Security review of dashboard and installer (third-party if possible).
- Packaging: `pipx install`, single zipapp, optional Homebrew/winget formulae.
- Docs site or README sections: install per OS, per-agent notes, troubleshooting, "what it cannot do".
- CONTRIBUTING, SECURITY.md (private disclosure address), issue templates, code of conduct.

## 4a. Owner requirements folded into the releases

Source of truth: `.agents/shared/REQUIREMENTS.md` (R1-R11). Where each lands:

- **v0.2:** `aug setup` (one command, plain-language questions, `--yes`, self-test, one-screen summary); separate warn levels per window (`warn_5h`, `warn_7d`, old `warn` kept as fallback; done); Codex.
- **v0.3:** dashboard per `.agents/shared/DASHBOARD.md` (per-provider cards, separate 5h/7d inputs, preferred port 47615 then +1 until one binds, loopback only, security tests).
- **v0.4:** efficiency budgets measured and enforced (hook under 150 ms, dashboard under 30 MB, page under 50 KB); `doctor` reports admin-policy restrictions read-only.
- **v0.6 (new):** scopes per `.agents/shared/SCOPES.md`: local and global (admin-run only), stricter-wins resolution, never crossing admin rules.
- **Gate before v1.0:** the legal checklist in `.agents/shared/LEGAL.md` (terms check, disclaimers, lawyer review if wanted); name policy in `TRADEMARKS.md`; secrets check in CI and git hooks (done).

## 5. Test strategy

- **Unit**: threshold boundaries (79/80, 84/85), window expiry, stale rules, parsers against saved real samples (anonymized fixtures only).
- **Adapter contract tests**: for each agent, fake usage via env var `AGENTS_USAGE_GUARD_FAKE` (never a global file) and assert exact hook JSON and exit code 0.
- **Installer tests**: temp HOME; idempotent, preserves unrelated settings, uninstall removes only ours, invalid JSON untouched, the installed command runs from a clean shell.
- **Dashboard security tests** (v0.3).
- **CI matrix**: {ubuntu, macos, windows} x {py3.9, py3.13}.
- **Manual smoke checklist** per release: real agent session, long task halts mid-way, override works, uninstall leaves the agent working.

## 6. Risks and mitigations

| Risk | Mitigation |
|---|---|
| No live usage source (e.g., Claude desktop) | `doctor` says so; use desktop cache file; no token or network source (removed); fail open |
| Vendors change undocumented formats | Fixture-based parser tests; "source health" check; fail open with a visible warning |
| Hooks are bypassable / incomplete | Document as guardrail; do not claim hard security |
| Dashboard becomes an attack surface | Section 4 v0.3 requirements; keep it optional |
| Maintenance across agents | Freeze provider/adapter interface; one maintainer-owned agent at a time |
| Token handling concerns | Opt-in only, read per call, never persisted or logged |
| Low adoption | Honest README, clear comparison with alternatives, good defaults |

## 7. Open questions

1. Final name and GitHub owner (user vs org).
2. Language: stay Python stdlib (recommended) vs a compiled single binary later.
3. Whether to ship a Claude plugin-marketplace entry in addition to `pipx`.
4. Whether to support per-project thresholds (not in v1).

## 8. Comparison to keep in README (neutral)

claude-ration (Claude, token-based, timed override), vickingur/usage-guard (stalls calls, mac/Linux), agent-layer-mcp/usage-guard (reserve-based, advice, dashboard, heavier), Hiosdra/codex-usage-guard (Codex prompts, mac/Linux), monitors (caut, clanker-usage, cclimits, OpenUsage). Say what each does; do not disparage.
