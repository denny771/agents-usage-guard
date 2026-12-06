# Asking for credentials (read this when a task needs a token, key or login)

`.agents/.secrets/` itself is never pushed (git-ignored, checked by `check_secrets.py`). This file **is** pushed, so every contributor's agent knows how to ask.

## Rule

If a task needs a credential (GitHub token to publish or push, a provider key for a test, anything secret), **ask the human to put it in `.agents/.secrets/.env` themselves. Never ask them to paste it into chat**, and never accept it if they do.

## When to ask

At the **start** of the task, as soon as you know a credential will be needed, not after you are blocked. List everything needed in one message.

## What to say (adapt, keep it short)

> This task needs a `<NAME>` (for `<exact purpose>`). Please don't paste it here.
> 1. Create it: `<where, with the narrowest scope and a short expiry>`.
> 2. Copy `.agents/.secrets/.env.example` to `.agents/.secrets/.env` if you haven't, and put `<NAME>=<value>` on its own line. That file is git-ignored.
> 3. Tell me "done" and I'll use it without printing it. Revoke it when we finish.

## How to check and use it

- Check which names are set (values never shown): `python .agents/scripts/with_secrets.py --list`
- Run a command with the secrets in its environment: `python .agents/scripts/with_secrets.py -- <command>`
- Put helper scripts outside the repo (scratchpad). Never print, log or echo the value, and never write it into a tracked file, test fixture, commit message or URL.

## If a secret shows up in chat anyway

Do not repeat it or store it. Tell the human it is exposed and should be revoked and replaced, then ask them to put the new one in `.env`.

## Never

Type a human's password; use Git's stored login, a browser session or a keychain the human did not offer for this task; read provider login files; send a credential anywhere except the service it was issued for. Details: `SECURITY.md`.
