# Contributing

Thanks for helping. Short version:

1. Open an issue first for anything larger than a small fix.
2. Fork the repo, make a focused change, add or update tests, and run `python -I -m unittest discover -s tests` and `python .agents/scripts/check_secrets.py`.
3. Enable the secret-protection hooks once: `git config core.hooksPath .githooks`.
4. Open a pull request from your fork. **Only the maintainer merges pull requests.** Nobody else has merge rights, and automation and AI agents never merge.
5. Read `.agents/README.md` (and `.agents/shared/LEGAL.md`): it lists what this project must never do, such as scraping, token reuse, bypassing limits or admin rules, and telemetry.

By contributing you confirm you wrote your work or have the right to submit it under the MIT license. The project name is covered by `TRADEMARKS.md`. Add yourself to `CONTRIBUTORS.md` in your pull request if you like.
