# Conventions every change must follow

## Safety (lessons already learned)

- **Hooks never exit nonzero.** Claude Code treats exit code 2 from UserPromptSubmit/PreToolUse as a block. A missing script or an argparse usage error exits 2, which would deny every prompt and tool call, including the one that would fix it. Verified: running a nonexistent Python script exits 2.
  - The hook path must not use argparse and must catch all exceptions: unknown mode or import failure means exit 0 and no output.
  - Installed hook commands end with `|| true` as a backstop.
- **Install order:** copy new files, rewrite settings, and only then remove anything old. Uninstall strips settings entries before deleting files.
- **Unknown means allow.** No data, expired window, bad config, internal error: allow silently.
- **Stale data:** a reading is usable while its window's `resets_at` is in the future (usage only rises inside a window). A reading with no reset time is usable only while fresh.
- **Atomic writes** (temp file then `os.replace`) for anything hooks can read concurrently.
- **Merge-only edits** of agent settings files. Back up first, refuse invalid JSON, keep unrelated keys, be idempotent.
- **No secrets in logs, output or tests.** Tokens are read per call and never stored.

## Secrets and admin rules

- `.agents/.secrets/` is never committed. `python .agents/scripts/check_secrets.py` must pass; enable hooks with `git config core.hooksPath .githooks`. If a secret reaches chat, a log or a commit, tell the owner to revoke it.
- Never cross admin rules: no elevation, no writes to managed or system locations unless the user explicitly runs `--scope global` in a shell they elevated, never edit or work around managed settings. Details: `SCOPES.md`.
- Legal rules in `LEGAL.md` apply to every change.

## Switches (keep working through 0.x)

Override file `~/.agents-usage-guard/override` or env `AGENTS_USAGE_GUARD_OFF=1`. Legacy aliases accepted: `~/.claude/usage-guard/override` and `CLAUDE_GUARD_OFF=1`. `aug on` clears all of them. `status` and `doctor` show which switch is active.

An override file is off until removed, unless it is a JSON object with `until` (epoch seconds, written by `aug off --for`), which `core.read_override` expires; a damaged or too distant `until` leaves the guard on and is reported. Read the switch only through `core.override_reason` and set it with `core.set_override`.

`log.py` writes only fixed words and numbers. Never pass it text from a payload, a path, a message or an exception message. Call it after the hook has printed its answer.

## Tests

- Run: `python -I -m unittest discover -s tests -v`
- Fake usage only through an env var scoped to the test subprocess (`AGENTS_USAGE_GUARD_FAKE`: JSON usage or `unknown`; legacy alias `USAGE_GUARD_FAKE`). Never a global fake file.
- **Isolate the environment completely.** Point `HOME`, `USERPROFILE`, `LOCALAPPDATA`, `APPDATA` and `XDG_CONFIG_HOME` at a temp dir, or tests will read this machine's real desktop usage cache and flip as it refreshes.
- Installer tests also run the exact installed command from a clean shell, and one test deletes the app folder and asserts the installed command still exits 0.

## Style

LF line endings (`.gitattributes`). Small functions, no frameworks, no new dependencies without discussion. Messages shown to users state the current %, the reset time, and that the agent is paused to save quota for chats.

## Gotcha: redirecting LOCALAPPDATA on Windows

With `LOCALAPPDATA` redirected, the `python` launcher stub (WindowsApps) can no longer find runtimes and fails. Tests therefore always call `sys.executable` (an absolute path), never the bare name `python`. Do the same in scripts.

## Warnings

Adapters take the level from `core.evaluate` and never compare usage with `warn_5h` or `warn_7d` themselves, so the shared `warnings` setting covers every provider. A provider that warns somewhere `core` cannot reach (the cloud budget script) must read the same setting. The stop must never depend on it.
