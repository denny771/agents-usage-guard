# .secrets

Local-only place for keys and tokens, stored like a `.env` file, so you and your agents can use them **without typing them into chat**.

## Set up

1. Copy `.env.example` to `.env` in this folder.
2. Fill in only the values you need (`KEY=value`, one per line).
3. Check what is set, names only: `python .agents/scripts/with_secrets.py --list`
4. Run a command that needs them:
   `python .agents/scripts/with_secrets.py -- <command> [args]`

Everything in this folder except this README and `.env.example` is git-ignored (see the root `.gitignore`).

## Never pushed

- `.gitignore` ignores everything here except this README and `.env.example`.
- `python .agents/scripts/check_secrets.py` fails if anything else here is tracked or if a key-looking value is in a tracked file (it prints file names, never values). CI runs it.
- Enable the git hooks once per clone so commits and pushes are checked automatically: `git config core.hooksPath .githooks`

## Rules for agents

- Never `cat`, read, print, log, echo or paste `.env` or any value from it. Do not ask the user to paste a secret into chat.
- Use `with_secrets.py` so values go straight into the command's environment.
- Do not write secrets into other files, commit messages, test fixtures, or output.

## Honest limits

- This is a convention plus a guardrail. A process with file access can still read `.env`, and a command you run can print its own environment (for example `env`). Treat it as keeping secrets out of chat, not as a vault.
- For real enforcement in Claude Code, add a deny rule such as `Read(./.agents/.secrets/.env)` to your project or user `settings.json` permissions. This repo does not change your settings for you.
- Keep the file private: on macOS and Linux run `chmod 600 .agents/.secrets/.env`. On Windows keep the repo inside your user profile or check the folder permissions.
- If a secret ever lands in chat, a log or a commit, revoke it and create a new one.
