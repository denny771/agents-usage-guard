# Changelog

## 0.1.0 (first working cut, Claude Code only)

- Hooks for Claude Code (`UserPromptSubmit`, `PreToolUse`): warn at 60%, stop at 80% of the 5-hour limit or 85% of the weekly limit (set separately), live stop verified on Windows.
- Usage read only from local files: status line snapshot, `~/.claude.json` copy, desktop cache. No account tokens, no network calls.
- `aug` command: `status`, `usage`, `on`/`off`, `set`, `install`, `uninstall`, `doctor`. Override by command, env var or file.
- Installer with backup, self-test and migration from the earlier prototype; one skill file; optional status line.
- Fails open and always exits 0. Python 3.9+, standard library only.
- Not in this release: Codex, Gemini, dashboard, `aug setup`, separate warn levels (see PLAN.md).
