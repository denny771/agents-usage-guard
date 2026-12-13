# Open tasks

Pick something, claim it, build it. This list mirrors the roadmap in [PLAN.md](PLAN.md). Each task becomes a GitHub issue with the label `task`; the issue is the source of truth for who has it.

- **Board:** the public [task board](https://github.com/users/denny771/projects/1) shows every task by status. New issues labelled `task` appear on it automatically.
- **List:** [Issues labelled `task`](https://github.com/denny771/agents-usage-guard/issues?q=is%3Aissue+is%3Aopen+label%3Atask) (open) and [`help wanted`](https://github.com/denny771/agents-usage-guard/labels/help%20wanted).
- **Not sure where to start:** take a task marked **Easy**. They need no deep knowledge of the code.

## How to take a task

1. Find the issue for the task. If it does not exist yet, open one with the **Task** form.
2. Comment `I'll take this`. The maintainer assigns it to you. One person per task.
3. Work on a fork or branch, then open a pull request that says `Closes #<issue>`.
4. If you cannot finish, comment so, and the task goes back to the pool. An assigned task with no activity for 14 days may be given to someone else.

Rules that apply to every task: [CONTRIBUTING.md](CONTRIBUTING.md), [`.agents/shared/SECURITY.md`](.agents/shared/SECURITY.md) (no tokens, no data leaves the machine) and [`.agents/shared/LEGAL.md`](.agents/shared/LEGAL.md). Only the maintainer merges.

## Now (v0.1.x)

| Task | Size | Needs |
|---|---|---|
| Check hooks fire and a deny stops a multi-step task on **macOS** | Easy | A Mac with Claude Code |
| Same check on **Linux** | Easy | A Linux machine with Claude Code |
| Check hooks fire in the Claude **desktop app** Code tab and report which usage sources exist there | Easy | Claude desktop app |
| Bring the hook under 150 ms (currently about 190 ms) | Medium | Python profiling |

## Next (v0.2)

| Task | Size | Needs |
|---|---|---|
| Codex provider: read rate limits from local Codex files | Large | A Codex subscription |
| Codex adapter: write `~/.codex/hooks.json` (hook trust prompt, Windows command) | Large | A Codex subscription |
| `aug setup`: one command, plain questions, `--yes`, self-test | Medium | Python |
| Separate warn levels for the 5-hour and weekly windows (`warn_5h`, `warn_7d`) | Easy | Python |

## Later

| Task | Release | Size |
|---|---|---|
| Local dashboard (loopback only, token, security tests) | v0.3 | Large |
| `doctor` improvements, log file, timed override | v0.4 | Medium |
| Research a third agent with a readable quota source (Gemini is blocked today) | v0.5 | Research |
| Local and global scopes | v0.6 | Large |
| Warn and cap the Claude "Projects credit" (**blocked**: no local source for it yet, see [#24](https://github.com/denny771/agents-usage-guard/issues/24)) | not scheduled | Research |

Have an idea that is not here? Open a [feature request](https://github.com/denny771/agents-usage-guard/issues/new/choose).

## Unfinished work (as of 2026-12-13)

Nothing in this section is done. "Open pull request" means it is written but not in `main` yet.

### Untested
- Codex usage reader ([#42](https://github.com/denny771/agents-usage-guard/pull/42), open): the session file format was never compared with a real Codex install.
- Dashboard ([#43](https://github.com/denny771/agents-usage-guard/pull/43), open): not tried by hand on macOS or Linux; opening a real browser on Windows and the token file permissions in the real state folder are unchecked.
- Timed override and log ([#44](https://github.com/denny771/agents-usage-guard/pull/44), open): tested by CI only on macOS, Linux and Python 3.9.
- Claude Code in a terminal: the status line source has not been checked by a person.
- Cloud budget: warnings-off has not been tried in a real cloud session.

### Unimplemented
- `aug setup` ([#10](https://github.com/denny771/agents-usage-guard/issues/10)).
- Codex hooks and wiring the Codex reader into the guard ([#9](https://github.com/denny771/agents-usage-guard/issues/9)).
- Local and global scopes ([#15](https://github.com/denny771/agents-usage-guard/issues/15)).
- Lightweight desktop app instead of the local server ([#46](https://github.com/denny771/agents-usage-guard/issues/46)): ticket only, not to be built until the owner says so.
- Research into a third agent ([#14](https://github.com/denny771/agents-usage-guard/issues/14)).
- Dashboard "pause for N minutes" (can build on the timed override).
- Hook under 150 ms in all conditions ([#6](https://github.com/denny771/agents-usage-guard/issues/6)): medians of 130 to 170 ms depending on machine load.
- Dashboard memory under 30 MB: it peaked at 39 MB with a 5 MB Claude data file.

### Blocked
- macOS and Linux checks with a real Claude Code ([#3](https://github.com/denny771/agents-usage-guard/issues/3), [#4](https://github.com/denny771/agents-usage-guard/issues/4)): need those machines.
- Desktop app checks ([#5](https://github.com/denny771/agents-usage-guard/issues/5), [#31](https://github.com/denny771/agents-usage-guard/issues/31)): need the owner to test.
- Merging the Codex reader: needs the owner's decision on reading session files that contain prompts.
- Cloud percentage stop ([#32](https://github.com/denny771/agents-usage-guard/issues/32)) and web chat stop ([#33](https://github.com/denny771/agents-usage-guard/issues/33)): no supported way found.
- "Projects credit" ([#24](https://github.com/denny771/agents-usage-guard/issues/24)): no local source for the value.
