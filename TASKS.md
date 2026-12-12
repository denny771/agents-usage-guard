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
| **Urgent:** try the cloud session budget on a real session and report what it does ([#27](https://github.com/denny771/agents-usage-guard/issues/27)) | Large | A plan with cloud sessions |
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
