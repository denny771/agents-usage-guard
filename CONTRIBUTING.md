# Contributing

Thanks for helping. This is a small, careful project: it must never collect data, handle your provider tokens, or break an agent, so changes are reviewed with that in mind.

## How to raise an issue

Use the [issue forms](https://github.com/denny771/agents-usage-guard/issues/new/choose): bug report, feature request, or "support another coding agent". For a bug, run `aug doctor` and include its output (check it first). **Never paste tokens, keys, prompts or personal data into an issue.** Security problems go through [SECURITY.md](SECURITY.md), privately.

## How to contribute

Looking for something to do? See [TASKS.md](TASKS.md) or the public [task board](https://github.com/users/denny771/projects/1), and claim a task by commenting on its issue.

Short version:

1. Open an issue first for anything larger than a small fix.
2. Fork the repo, make a focused change, add or update tests, and run `python -I -m unittest discover -s tests` and `python .agents/scripts/check_secrets.py`.
3. Enable the secret-protection hooks once: `git config core.hooksPath .githooks`.
4. Open a pull request from your fork. **Only the maintainer merges pull requests.** Nobody else has merge rights, and automation and AI agents never merge.
5. Read `.agents/README.md` (and `.agents/shared/LEGAL.md`): it lists what this project must never do, such as scraping, token reuse, bypassing limits or admin rules, and telemetry.

By contributing you confirm you wrote your work or have the right to submit it under the MIT license. The project name is covered by `TRADEMARKS.md`. Add yourself to `CONTRIBUTORS.md` in your pull request if you like.

Before a pull request is merged it goes through the merge gate in [.agents/shared/MERGE_GATE.md](.agents/shared/MERGE_GATE.md): legal alignment with the providers, security, business logic, efficiency, tests and coverage, an independent review, then the owner's go-ahead.
