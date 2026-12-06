# Scopes and admin rules

**Today only the user scope exists.** This file fixes the rules so future scopes are built safely.

## Scopes

| Scope | Meaning | Claude Code location (verify per agent) | Our state dir | Needs admin? | Status |
|---|---|---|---|---|---|
| local | one project, personal, not shared | `<project>/.claude/settings.local.json` | `<project>/.agents-usage-guard/` (git-ignored) | no | planned |
| user | this OS user, all projects | `~/.claude/settings.json` | `~/.agents-usage-guard/` | no | **done** |
| global | every user on the machine, set by an administrator | managed settings: macOS `/Library/Application Support/ClaudeCode/managed-settings.json`, Linux `/etc/claude-code/managed-settings.json`, Windows `C:\Program Files\ClaudeCode\managed-settings.json` | system folder (ProgramData or `/etc`) | **yes** | planned, admin-run only |

Paths are from the Claude Code managed-settings docs (read 2026-12-06; the old `C:\ProgramData\ClaudeCode` location is no longer read). Re-check before use. Codex and Gemini have their own equivalents; record them in each provider's `CONTEXT.md`.

## Resolving settings across scopes

- Each scope has its own config file with the same schema.
- **Stricter wins.** For each window the effective stop limit is the lowest value set in any scope. A user can lower a limit below the global one but can never raise it above it.
- A switch-off (override file, env var, `aug off`) at user scope only turns off user-scope enforcement. It never disables a global-scope guard.
- `status` and `doctor` show every scope, the value in each, and which one is in effect.

## Admin rules: never cross them

"Admin rules" means both: (a) never bypass or weaken what an administrator or organization has set, and (b) never require admin rights for normal use.

1. **Normal install runs unprivileged.** No sudo, no UAC prompt, no registry or system-folder writes. If something would need elevation, stop and tell the user; never try to escalate.
2. **Never write to a managed or system location unless** the user explicitly runs `--scope global` in a shell they elevated themselves.
3. **Never edit, delete, shadow or work around managed settings.** Read them only, to report on them.
4. **Detect and report, don't fight.** If managed settings restrict hooks (Claude Code's `allowManagedHooksOnly` makes user and project hooks load nothing), `doctor` must say "your administrator disables user hooks, so this guard will not run" and stop. Do not try another route to run code.
5. **Never remove or alter other hooks or settings.** Edits are merge-only and touch only our entries.
6. **A global limit set by an admin is a floor we respect**, not something the user-scope config can undo.
7. **Never disable audit logs, security tooling or other tools' protections** to make ours work.
8. Do not read other OS users' files.

## Implementation notes for later

- Add a `--scope user|local|global` option to `install`, `uninstall`, `set`, `status`. Default `user`.
- Local scope writes only inside the project and must add itself to that project's ignore rules; never commit local state.
- Global scope: admin-run only; write config where all users can read it but only admins can write; hooks installed there are the only ones allowed to enforce admin limits.
