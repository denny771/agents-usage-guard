# Release history (keep this current)

**Rule for agents:** every time a tag or GitHub Release is created, add a section here in the same change: tag, date, commit, what it delivered, what it did not, known limits, and who published it. Keep `CHANGELOG.md` (user-facing) and this file (context for agents) in step. Never move or reuse a tag; ship a new one.

Only the owner merges pull requests and approves releases (`GOVERNANCE.md`). Releases are created with a token the owner places in `.agents/.secrets/.env` (`SECURITY.md`).

## v0.1.0: first working cut, Claude Code only (2026-12-06)

- **Tag / commit:** `v0.1.0` at `503da20` on `main`. GitHub Release published as a pre-release. https://github.com/denny771/agents-usage-guard/releases/tag/v0.1.0
- **Delivered:**
  - Claude Code hooks (`UserPromptSubmit`, `PreToolUse` with matcher `*`): warn at 60%, stop at 80% of the 5-hour limit and 85% of the weekly limit, set separately (`stop_5h`, `stop_7d`). Live stop verified on Windows.
  - Usage read only from local files: status line snapshot, `~/.claude.json` copy, Claude desktop cache. Highest value per window wins; passed windows dropped; 60 s cache.
  - `aug` CLI: `status`, `usage`, `on`, `off`, `set`, `install`, `uninstall [--purge]`, `doctor`. Overrides: command, `AGENTS_USAGE_GUARD_OFF=1`, override file.
  - Installer with backup, self-test, merge-only settings edits, migration from the earlier prototype (fail-open forwarding stubs).
  - Skill file, optional status line, 41 tests, CI workflow (3 OS x Python 3.9/3.13), secrets protection (`check_secrets.py`, git hooks), MIT license plus `TRADEMARKS.md` name policy, CODEOWNERS, SECURITY.md, `.agents/` context.
- **Decisions made for this release:**
  - The OAuth usage-endpoint source was removed (legal/terms risk): no token handling and no network calls in the guard.
  - README states that user data and provider tokens never leave the machine.
  - Only the owner merges; `main` was fast-forwarded to the branch on the owner's explicit "merge it".
- **Not in this release:** Codex, Gemini, dashboard, `aug setup` one-command setup, separate warn levels per window, scopes beyond user.
- **Known limits:**
  - On the desktop app the status line gives nothing and caches can be hours old, so the guard often sees nothing and allows everything. `aug doctor` shows what is live.
  - macOS and Linux untested on real machines; CI has not been checked.
  - Hook takes about 190 ms (target 150 ms).
  - GitHub branch rules are not yet switched on; provider terms not yet re-read (`LEGAL.md` checklist).

## Next (see PLAN.md)

- v0.2: Codex provider, `aug setup`, separate `warn_5h` / `warn_7d`.
- v0.3: dashboard. v0.4: hardening and performance. v0.5: third agent (gated). v0.6: scopes.
