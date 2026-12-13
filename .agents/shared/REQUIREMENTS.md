# Owner requirements (binding for every agent and contributor)

These come directly from the project owner. Status is as of 2026-12-06. "Done" means implemented and tested; "Planned" names the release in `PLAN.md`.

| # | Requirement | Status |
|---|---|---|
| R1 | Stay legal: do nothing that breaches provider terms or invites legal action. See `LEGAL.md`. | Ongoing; OAuth source removed 2026-12-06, no open decision |
| R2 | `.agents/.secrets` must never be pushed to a repository. | Done: git-ignore rule, `check_secrets.py`, git hooks, CI step, tests |
| R3 | Limits are set separately for the 5-hour and weekly windows. | Done: stop limits (`stop_5h`, `stop_7d`) and warn levels (`warn_5h`, `warn_7d`; the old `warn` is a fallback for both) |
| R4 | Set up with one command; friendly for ordinary users. | Planned (v0.2 `aug setup`); today `python install.py` |
| R5 | Very efficient: usable on low-spec machines. | Budgets below; hook about 190 ms measured (target under 150 ms, v0.4) |
| R6 | A dashboard server: beautiful, efficient, small, per-provider config and usage; port conflict means try port+1 until free. | Planned (v0.3). Spec: `DASHBOARD.md` |
| R7 | Never cross admin rules. | Design rules in `SCOPES.md`; `doctor` reporting planned |
| R8 | Expandable to local / user / global scopes; today user only. | Spec: `SCOPES.md`. User scope done |
| R9 | All of this context lives in `.agents/` so any contributor's agent has it. | Done; root `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` point here |
| R10 | One central guard for all major coding-agent providers, hard stop, Windows, macOS and Linux. | Claude done; Codex v0.2; Gemini blocked (see `gemini/CONTEXT.md`) |
| R11 | Open-source license: anyone may use, build on and sell the code, but not under the same name. | Done: MIT (`LICENSE`) + `TRADEMARKS.md`. Optional later: Apache-2.0 (explicit patent grant) with the same name policy |
| R12 | Only the owner may merge pull requests. | Rule + `CODEOWNERS` + `GOVERNANCE.md` written; the GitHub settings must be switched on by the owner once the repo exists |
| R13 | **Urgent:** also stop usage in Claude Code cloud sessions and protect quota from web sessions. | Partly done: opt-in per-session budget for cloud sessions (`aug cloud install`), see [#27](https://github.com/denny771/agents-usage-guard/issues/27). Verified on a real cloud session: repo hooks run and can block, no usage percentage is visible there. The budget was tried on a real cloud session on 2026-12-12 (limit 3: calls 1 to 3 ran, call 4 refused, `git status` still ran). Web chat cannot be stopped Web chat: no hook mechanism documented |
| R14 | Warnings can be turned off with one setting shared by every provider; the stop is never affected. | Done (`warnings`, `aug warnings on\|off`) |

## R4 acceptance: one command, friendly

- One command per OS, no admin/root, no manual JSON editing: `aug setup` (v0.2). It detects installed agents, installs hooks, asks at most two plain-language questions with safe defaults (stop at 80% of 5-hour, 85% of weekly), runs the self-test, prints a one-screen summary, and offers to open the dashboard.
- `--yes` for no questions. One command to undo (`aug uninstall --purge`).
- Errors are plain sentences saying what happened and what to do next, never a traceback.
- Prerequisite is Python 3.9+ only. Consider a single-file download or double-click launcher per OS for people without a terminal habit (decide in v0.2).

## R5 efficiency budgets (measure before release; regressions fail review)

- Hook call: under 150 ms warm, no network, no subprocess, lazy imports, no argparse on the hook path.
- No always-on daemon. The guard is hooks plus files. The dashboard runs only when the user starts it and stops itself after 15 idle minutes.
- Dashboard server: under 30 MB resident, near-zero CPU when idle. One static page under 50 KB total (no frameworks, no web fonts, no external requests), polling every 5 s only while the tab is visible.
- Files read per hook call: a handful of small JSON files. Never scan a large log; tail a bounded number of bytes if a log must be read.
- Standard library only. Installed size under 1 MB.

## R3 detail: separate limits

`stop_5h` and `stop_7d` are independent; either one crossing stops the agent. Keep them independent in every UI (CLI, dashboard) and in every provider. Warn levels are per window too (`warn_5h`, `warn_7d`); keep reading the old single `warn` key as a fallback for both.
