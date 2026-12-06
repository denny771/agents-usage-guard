# Instructions for AI coding agents

Read `.agents/README.md` first. It lists the project context, owner requirements, legal rules, conventions and one folder per provider. Follow those files over any assumption.

Short version: never print or commit secrets (`.agents/.secrets/`), when you need a credential ask the human to put it in `.agents/.secrets/.env` and never to paste it in chat (`.agents/shared/CREDENTIALS.md`), never bypass limits or admin rules, never add scraping or telemetry, keep the guard fail-open, run `python -I -m unittest discover -s tests` before finishing, and add no AI attribution lines to commits or PRs, and never merge a pull request or enable auto-merge (only the owner merges).
