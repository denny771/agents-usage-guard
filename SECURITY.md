# Security

## Reporting a problem

Please report security issues privately through GitHub's "Report a vulnerability" (Security tab) on this repository, not in a public issue. Include what you did and what happened. You will get a reply from the maintainer as soon as they can; this is a volunteer project.

## What this tool touches

- Edits only its own entries in your agent's `settings.json`, with a backup. It runs locally and makes no network calls.
- Reads local usage files written by the agent, and in the Claude desktop app the usage tool's response that its hook receives. It never reads prompts, code, tokens or login files, and sends nothing anywhere. In the desktop app it asks the agent to call that tool, which makes the app fetch your usage.
- `aug cloud install|uninstall` writes into a project you name. It refuses links in that project's `.claude` folder, so a repository cannot redirect the reads or writes to your private files.
- Hooks are guardrails, not a security boundary. They fail open: if usage is unknown or the guard breaks, everything is allowed.

Supported version: the latest release.
