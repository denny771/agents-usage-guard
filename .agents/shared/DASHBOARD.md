# Dashboard spec (v0.3)

A small local control panel started by `aug dashboard`. The server, page and tests exist (`dashboard.py`, `data/dashboard.html`, `tests/test_dashboard.py`). `aug dashboard on|off` sets the switch; `aug dashboard` opens it. It is optional: everything it does is also available from the CLI, and the hooks never depend on it.

## On/off switch (owner requirement: it must not load laptops)

- **OFF by default.** Top-level config key `dashboard_enabled`; only a literal `true` turns it on.
- The server refuses to start while off. A running server checks every 2 s and on every request, and stops when switched off.
- No autostart, no background threads (each request is handled in its own short thread), stops after 15 idle minutes. The page's status polls do not count as use, so an open tab does not keep it running.
- API for the CLI: `dashboard.set_enabled(bool) -> bool`, `dashboard.is_enabled() -> bool`, `dashboard.serve(open_browser=True) -> exit code`.

## What it shows and controls

- **Master switch:** guard on/off (the override files, like `aug on` / `aug off`; turning on also undoes `"enabled": false` in config.json).
- **Not built: "pause for N minutes".** The hooks only check that the override file exists, so a timed pause would depend on the dashboard still running to remove it. It needs an expiry that `core.override_reason()` honours.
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
- No background work: values are computed on request from the same provider code the hooks use, and remembered in the dashboard's memory for `cache_seconds` (60 s) or until a hook writes its cache. The page polls `/api/status` every 5 s only while visible.
- Stops itself after 15 idle minutes. Target: under 30 MB resident, near-zero idle CPU.

## Security requirements (release blockers)

- Reject any request whose `Host` is not the loopback name and port we bound (DNS rebinding).
- A random per-launch token is required on every API call, sent in a header, never in a URL; the token file has owner-only permissions.
- Reject requests with a foreign `Origin`. No CORS. State changes only via POST/PUT with a JSON content type.
- Validate every input (numbers 1 to 100, known provider names only; anything else is rejected, not adjusted); atomic config writes; never execute request data; no path parameters. A config.json that is not valid JSON is never overwritten.
- Uninstall requires a confirm token returned by a preview call.
- Tests: rebinding, cross-origin POST, missing/wrong token, path traversal, oversized body.
- Known limit, state it in the UI help: software on the same machine, including a coding agent, can read the token file and call the API. The dashboard protects against mistakes and web pages, not against local software.

## How the page gets the token

The page is opened at `http://127.0.0.1:PORT/#c=CODE`. A browser never sends the part after `#`, so the code reaches only the page's script, which removes it from the address bar and POSTs it to `/api/session` for the token. The code works once and expires after 2 minutes. Host, Origin, JSON and size checks apply to that call; it has no token header. The token is kept in `sessionStorage`. It is not put in the served page, because anyone who can GET `/` (including other users of the machine) would then have it.

That URL is never given to the browser on its command line, which other users can read. `aug dashboard` writes `dashboard_open.html` (owner-only, in the state dir) that redirects to it, opens that file, and the server deletes it once the code is used. The URL is also printed in the terminal. The redirect arrives as a cross-site navigation, so a top-level navigation to `/` (and nothing else) is accepted from anywhere. Unverified: a sandboxed browser (for example a Snap package) may be unable to read a file in a hidden folder; use the printed URL then.

A second `aug dashboard` asks the running server for a new code at `/api/launch`. It never sends the token to whatever listens on the saved port: both sides prove they know it with an HMAC over a fresh nonce and the port.

A request has 10 seconds in total, however slowly it arrives. The page shows and edits only the limits the hooks use (one `warn` level until `core` has one per window), and reads the hooks' usage cache without writing it.

On Windows the token file's owner-only protection is what the user profile folder gives it (`0600` has no effect there). Verified 2026-12-13, Windows 11, in a folder under `%TEMP%` only: access was SYSTEM, Administrators and the owner. Unverified for the real state folder.

**Verified** 2026-12-13 on Windows 11, Python 3.14, by the tests: switch, refusal while off, stop when switched off, idle stop, code use and expiry, request checks. Measured there: about 23 MB working set after 90 requests and no measurable idle CPU over 10 s. With a synthetic 5 MB `~/.claude.json` the working set was 25 MB but peaked at 39 MB, above the 30 MB target, while the shared provider code parsed that file. Headless Edge followed the redirect file through to the status page. **Unverified:** macOS, Linux, Python 3.9.

## Per-provider extension

A provider must accept `get_usage(cfg, store=False)` and then write no shared state; without that its card shows as blind.

Each provider module returns its own descriptor (name, windows it supports, source health, settings it allows). The page renders cards from that descriptor, so adding a provider needs no page changes.

## Unprotected places (owner requirement, 2026-12-12)

The dashboard shows, next to the usage figures and not hidden in help, where the guard cannot protect:

- Claude desktop app: often no usage data, so calls are allowed ([#31](https://github.com/denny771/agents-usage-guard/issues/31)).
- Cloud sessions: per-session cap only, not a percentage stop ([#32](https://github.com/denny771/agents-usage-guard/issues/32)).
- claude.ai web chat: cannot be stopped ([#33](https://github.com/denny771/agents-usage-guard/issues/33)).

When there is no live usage source, say "unprotected" in words; never show 0% or a green state.
