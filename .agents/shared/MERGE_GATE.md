# Merge gate (before any pull request is merged)

Every pull request, from the owner, a contributor or an agent, passes these checks in this order. The author ticks them in the PR template and writes one line of evidence for each. A reviewer (another agent or person, never the author) re-checks them. Then the owner gives the go-ahead. Only the owner merges.

## 1. Provider legal alignment (first, a failure here stops everything)

- Read `LEGAL.md` and `SECURITY.md`. The change keeps to them.
- No OAuth, no reuse or copying of a provider token, no reading of credential files (for example Codex `auth.json`), no scraping, no calls to provider services, no telemetry.
- A new provider or a new data source: the provider's current terms are read and recorded in `LEGAL.md` with the date and the link before the code merges.
- Wording stays "unofficial, not affiliated"; no vendor logos or names in package, CLI or repo name.
- When a rule is unclear, the change waits for the owner. Silence in the terms is not permission.

## 2. Security and privacy

- `python .agents/scripts/check_secrets.py` passes; no secret, token or personal data in the diff or the PR text.
- Data stays on the user's machine. The Claude provider has no network code (a test enforces it).
- The guard stays fail-open: a missing, old or unreadable usage file allows the call and says so.
- Dashboard or installer changes follow `DASHBOARD.md` and merge-only settings edits with backup.

## 3. Business logic

- Thresholds behave as in `REQUIREMENTS.md`: warn 60%, stop 80% of the 5-hour window, stop 85% of the weekly window, and a stop is never later than the limit.
- Unknown data means allow, never block by mistake and never silently pretend to know.
- Every rule the change touches has a test that fails without the change.
- Messages tell the user what happened, which window, and when it resets.

## 4. Efficiency

- The hook path stays under the budget in `REQUIREMENTS.md` (150 ms warm; today about 190 ms, so it must not get worse). State the measured number when the hook path changes.
- No new imports, subprocesses, network calls or argument parsing on the hook path. Reads stay small (tail of a file, not the whole file).
- Nothing runs in the background without being asked.

## 5. Tests and coverage

- All six CI test jobs pass (macOS, Ubuntu 22.04, Windows; Python 3.9 and 3.13). They are required checks.
- New or changed logic has tests in the same PR. Bug fixes add a test that reproduced the bug.
- The CI `coverage` job fails under 90% line coverage (`src/agents_usage_guard`); do not lower the floor. Measured 2026-12-12: about 99%. It was 31% before `tests/test_inprocess.py`, because tests that run the program as a subprocess are not measured: keep an in-process test for new logic. The job is not yet a required check in the ruleset.

## 6. Compatibility, docs and release hygiene

- Works on Windows, macOS and Linux, Python 3.9 to 3.13, standard library only.
- README, CHANGELOG, `.agents/` notes and `TASKS.md` match the change. Version and `RELEASES.md` change only in a release PR.
- If the CI matrix changes, the ruleset's required checks change with it (`GOVERNANCE.md`).
- The change is easy to undo: one revert of the merge commit.

## 7. Agent review

- A different agent from the author reviews the diff against sections 1 to 6 and writes the findings in the PR: what was checked, what was found, what is left. Findings are fixed or answered before the owner is asked.
- The review agent has no write access to `main` and does not merge.

## 8. Owner go-ahead

- The owner reads the summary, the review findings and the CI result, then says "merge it". That approval covers that one PR only.
- After merge, the author deletes the branch and, for a release, tags it as in `RELEASES.md`.

## Roles

| Step | Author | Reviewer | Owner |
| --- | --- | --- | --- |
| 1 to 6 | does and ticks with evidence | re-checks | spot-checks |
| 7 | answers findings | writes findings | reads them |
| 8 | waits | waits | decides and merges |
