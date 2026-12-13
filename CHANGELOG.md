# Changelog

## Unreleased

- New: `aug off --for 2h` (or `90m`, `1h30m`, up to 168h) turns the guard off and lets it come back on by itself. A plain `aug off` or a hand-made override file still stays off until removed. A timed file whose expiry cannot be read leaves the guard on, and `status` and `doctor` say so. Re-run `python install.py` to get it.
- New: a small rotating log (`~/.agents-usage-guard/guard.log`) of stops, warnings, switch changes and hook errors, with percentages only: no tokens, prompts, tool data, paths or session content.
- `doctor` also shows when each hook last ran, the override state and the log, names a missing hook, and checks more of `config.json` (types, ranges, unknown agent settings, a warn level that can never show).
- Fix: `doctor` no longer crashes when `agents` in `config.json` is not an object, and no longer says the guard is on when the config disables it.
- New: separate warn levels for the 5-hour and weekly windows (`warn_5h`, `warn_7d`; `aug set claude warn-5h|warn-7d N`). An existing `warn` value still applies to both, and `aug set claude warn N` still sets both. The stop is unchanged. Re-run `python install.py` to get it.
- New: `aug warnings off` turns the usage warnings off for every provider while the hard stop keeps working. Re-run `python install.py` to get it. In a project with the cloud budget, run `aug cloud install` again and commit.
- New, Claude desktop app: the guard reads live usage from the app's own usage tool, saved by a new `PostToolUse` hook, and asks Claude to refresh it when it is more than 10 minutes old. Re-run `python install.py` to get it.
- Fix: the secret scan reads file names that are not valid UTF-8, `cloud install` replaces its script instead of writing into an existing file, and two subagent ids can no longer be mistaken for each other.
- Claude desktop app: subagents are also asked to refresh an old reading, so long subagent work does not run on stale numbers.
- If you added the cloud budget to a project before these fixes, run `aug cloud install` on it again and commit the result: the project keeps its own copy of the script.
- Security fix: `aug cloud install|uninstall` refuses links in the project's `.claude` folder, which could copy a private file into the project or write outside it. Only the three budget keys are kept in `budget.json`.
- Fix: after the cloud budget is used up, wildcards and braces outside quotes are refused (bash expansion could slip a flag past the save-work list).
- Fix: the install self-test runs from the home folder, so Windows cannot pick up a `true` program from the current folder. The repository's secret scan no longer skips files with non-ASCII names.
- Fix: hook input is read as UTF-8 on every platform.
- New: `aug cloud install|uninstall` adds an opt-in per-session budget (tool calls and active minutes) for Claude Code cloud sessions to a project. It is not your plan usage.
- Tests run in-process; line coverage is checked in CI with a 90% floor.

## 0.1.1 (documentation, governance and CI; no change to how the guard works)

- README: "Your data never leaves your computer" statement, supported-providers table, open tasks, contributing and issue links.
- New: `TASKS.md` and a public [task board](https://github.com/users/denny771/projects/1); task issue form; bug, feature and provider issue forms; pull request template.
- New: `SECURITY.md` credential rules for agents and contributors (`.agents/shared/SECURITY.md`, `CREDENTIALS.md`), release history (`RELEASES.md`), governance (`GOVERNANCE.md`).
- `main` is protected: pull request required, no force pushes or deletion, six CI jobs required; only the owner can bypass.
- CI fix: Ubuntu runs on 22.04 so the Python 3.9 job starts. CI now passes on Windows, macOS and Linux.
- Version string is now 0.1.1; nothing else in the code changed.

## 0.1.0 (first working cut, Claude Code only)

- Hooks for Claude Code (`UserPromptSubmit`, `PreToolUse`): warn at 60%, stop at 80% of the 5-hour limit or 85% of the weekly limit (set separately), live stop verified on Windows.
- Usage read only from local files: status line snapshot, `~/.claude.json` copy, desktop cache. No account tokens, no network calls.
- `aug` command: `status`, `usage`, `on`/`off`, `set`, `install`, `uninstall`, `doctor`. Override by command, env var or file.
- Installer with backup, self-test and migration from the earlier prototype; one skill file; optional status line.
- Fails open and always exits 0. Python 3.9+, standard library only.
- Not in this release: Codex, Gemini, dashboard, `aug setup`, separate warn levels (see PLAN.md).
