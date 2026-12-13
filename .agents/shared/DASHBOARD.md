# Dashboard spec (planned for v0.3)

A small local control panel started by `aug dashboard`. It is optional: everything it does is also available from the CLI, and the hooks never depend on it.

## What it shows and controls

- **Master switch:** guard on/off, and "pause for N minutes" (timer, then back on).
- **One card per provider** (Claude now; Codex later; each provider may have different data):
  - Usage bars for the 5-hour and weekly windows, with the warn and stop marks drawn on the bar, the percentage, reset time, source name and how old the reading is.
  - One shared warnings on/off switch (`warnings`); it never changes the stop.
  - **Separate** stop (and later warn) inputs for 5-hour and weekly. Per-provider enable/disable.
  - Hook status (installed or not) and a plain-language verdict: "protected", "blind: no live usage source", "off".
- **Health panel:** the same checks as `aug doctor`, in plain words, with the fix for each.
- **Danger zone:** uninstall (per provider or everything), showing exactly what will be removed and requiring a confirm click.

## Look and feel

Calm, beautiful and fast: one HTML file with inline CSS and a little vanilla JS, system font stack, inline SVG icons, automatic light/dark (`prefers-color-scheme`), clear spacing, large touch targets, keyboard accessible, readable contrast, no animations that burn CPU. No frameworks, no web fonts, no CDN, no external requests. Total page under 50 KB.

## Server behavior

- Standard library `http.server` (threaded), bound to **127.0.0.1 only**, never `0.0.0.0`.
- **Port selection:** preferred port `47615` (configurable as `dashboard.port`). Try to bind it; on `OSError` (in use) try the next port, then the next, until one binds, up to 100 attempts, never above 65535. Bind directly rather than checking first, so there is no race. Print the URL, write `{port, pid}` to `dashboard.json` in the state dir so the CLI and a second launch can find a running instance, and open the browser.
- No background work: values are computed per request from the same provider code the hooks use (60 s cache). The page polls `/api/status` every 5 s only while visible.
- Stops itself after 15 idle minutes. Target: under 30 MB resident, near-zero idle CPU.

## Security requirements (release blockers)

- Reject any request whose `Host` is not the loopback name and port we bound (DNS rebinding).
- A random per-launch token is required on every API call, sent in a header, never in a URL; the token file has owner-only permissions.
- Reject requests with a foreign `Origin`. No CORS. State changes only via POST/PUT with a JSON content type.
- Validate and clamp every input (numbers 1 to 100, known provider names only); atomic config writes; never execute request data; no path parameters.
- Uninstall requires a confirm token returned by a preview call.
- Tests: rebinding, cross-origin POST, missing/wrong token, path traversal, oversized body.
- Known limit, state it in the UI help: software on the same machine, including a coding agent, can read the token file and call the API. The dashboard protects against mistakes and web pages, not against local software.

## Per-provider extension

Each provider module returns its own descriptor (name, windows it supports, source health, settings it allows). The page renders cards from that descriptor, so adding a provider needs no page changes.

## Unprotected places (owner requirement, 2026-12-12)

The dashboard shows, next to the usage figures and not hidden in help, where the guard cannot protect:

- Claude desktop app: often no usage data, so calls are allowed ([#31](https://github.com/denny771/agents-usage-guard/issues/31)).
- Cloud sessions: per-session cap only, not a percentage stop ([#32](https://github.com/denny771/agents-usage-guard/issues/32)).
- claude.ai web chat: cannot be stopped ([#33](https://github.com/denny771/agents-usage-guard/issues/33)).

When there is no live usage source, say "unprotected" in words; never show 0% or a green state.
