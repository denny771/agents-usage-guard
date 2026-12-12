# Legal and compliance guardrails

**Not legal advice.** Nobody can guarantee the owner will never be sued. This file is how we keep the risk low, honest and documented. For real assurance before a public release, have a lawyer review the project against the terms linked below.

## What the project is (keep it this way)

A local tool that reads usage numbers for the user's own account and stops the user's own coding agent through the agent's official hook mechanism, so the user keeps quota for chat. It reduces usage. It does not raise, bypass, share, resell or hide limits, and it sends nothing to anyone.

## Hard rules for every agent and contributor

1. **No bypassing.** Never add account rotation, limit evasion, quota sharing, usage hiding, CAPTCHA/bot-check handling, or anything that defeats a provider's or an organization's controls.
2. **No scraping.** Never read the claude.ai/ChatGPT web UI, browser cookies, session keys or saved logins. (One similar tool asks users for a claude.ai session key; we never do.)
3. **No credential handling.** Do not read tokens or login files. No network calls to provider servers. (Any future exception needs the owner's written approval.) Never ask a user to paste a secret into chat.
4. **No traffic interception.** No proxying, MITM or rewriting of requests to a provider.
5. **No reverse engineering of protocols or binaries.** Reading the user's own local files (caches, session logs) and calling an agent's own supported CLI/RPC is acceptable; decompiling or extracting hidden endpoints is not. If a source is undocumented, say so in code, docs and README.
6. **No telemetry.** No data leaves the machine. Never read prompts or code.
7. **Respect admin rules.** See `SCOPES.md`.
8. **Branding.** Use vendor names only to say what we are compatible with, always with the line "unofficial, not affiliated with or endorsed by Anthropic, OpenAI, Google or any provider". No vendor logos, no vendor names in the project, package or CLI name, no wording that implies endorsement.
9. **Third-party code.** Do not copy code from other projects. If ever done, keep the license and attribution. Existing similar projects are mentioned only neutrally.
10. **Honest claims.** Hooks are guardrails, not a security boundary; sources can be stale or missing; say so. Never claim "legal", "approved" or "guaranteed".

## License and name

- Code: MIT. Anyone may use, copy, modify, distribute and sell it. MIT says nothing about names, so the name is protected separately by `TRADEMARKS.md`: modified, forked, rebranded or commercial versions must use a different name; unmodified copies may keep it.
- OSI-style open source allows requiring derivative works to be renamed, so this fits the "open source" definition. A custom license with a name clause would be non-standard and tools would not recognize it, so we keep a standard license plus a separate policy.
- Apache-2.0 is an alternative worth considering: it adds an explicit patent grant and states that no trademark rights are granted. The owner decides; changing is easy while the owner is the only copyright holder, and hard once outside contributions are merged.
- Name rights are strongest when registered; unregistered rights vary by country. Registering the name is an owner decision and is not legal advice here.
- LICENSE names "Denny Agussy and agents-usage-guard contributors" as holder (the owner's real name, given by the owner). `CONTRIBUTORS.md` lists people; contributors confirm they have the right to submit their work under MIT.

## Risk register

| Area | Risk | Mitigation / status |
|---|---|---|
| OAuth usage endpoint with the user's subscription token | Was the highest risk: undocumented, and reporting (secondary sources, Feb 2026) says Anthropic's terms do not allow subscription tokens outside its own products. | **Removed 2026-12-06 (owner decision).** No token handling or network code exists; a test checks this. Re-adding needs the owner's written approval and a terms check. |
| Reading Claude's local caches (`~/.claude.json`, desktop `plan-usage-history.json`) | Low: the user's own files on their own machine; formats are unstable. | Read-only, never copied or sent. Verify no terms clause restricts it. |
| Claude desktop app usage tool, read by the agent and saved by a hook (added 2026-12-12) | Low to medium: a tool the app itself offers the agent, on the user's own login, but undocumented and internal. The guard asks the agent to call it, so the app fetches usage from the provider's servers. | The guard makes no network call, reads no token or credential and keeps only percentages, reset times and the organization id on the user's machine. **Owner approved on 2026-12-13.** Stop using it if Anthropic documents a restriction. |
| Codex `account/rateLimits/read` via the user's own `codex app-server` | Low to medium: official CLI feature on the user's own login; app-server docs reportedly restrict its authentication for commercial or hosted services (see the 2026-12-12 record). | Spawn only the user's installed `codex`; never read its auth files; stay local and open-source; verify that wording before v0.2 ships. |
| Status line `rate_limits` | Low: documented, official data passed to the user's own status line command. | Preferred source. |
| Hooks | Low: documented, official extension mechanism. | Use only documented formats. |
| Trademarks | Low to medium if branding implies affiliation. | Rule 8. Name has no vendor marks. |
| Privacy law | Low: no personal data collected or transmitted. | Rule 6; keep it that way. |
| Warranty / liability | Users blame the tool for missed stops or false stops. | MIT license (no warranty); README states limits; fail-open by design. |
| Security | Dashboard or installer abused. | `DASHBOARD.md` security rules; merge-only settings edits with backup. |
| Contributions | Contributors submit code they do not own. | Add CONTRIBUTING with an ownership statement before accepting outside code. |

## Before any public release (checklist)

- [x] OAuth decision: source removed (2026-12-06).
- [x] Read the current provider terms for each shipped provider and record the date and result here. Done by agents (2026-12-06 and 2026-12-12) at the owner's direction, mostly through page summaries; the owner did not read them personally. Result for the shipped provider (Claude): no prohibition found. Not legal advice. Repeat before each release and before adding a provider.
- [x] README has the "unofficial" disclaimer, the honest limits, and the "who this is for" section (checked 2026-12-06).
- [x] No vendor logos or names in package, CLI or repo name (checked 2026-12-06).
- [x] `python .agents/scripts/check_secrets.py` passes (57 files, 2026-12-06). History holds only the owner's own commit author names and emails, which the owner chose.
- [x] LICENSE present; CONTRIBUTING and SECURITY.md added.
- [ ] Lawyer review if the owner wants real assurance.

## Terms reading record (2026-12-06, by an agent; not legal advice)

Our Claude provider reads only local files, uses no OAuth token and makes no network calls (a test enforces it).

- **Claude Code legal and compliance page** (no date shown): OAuth is for the subscriber's own use; products must not route requests through subscription credentials or collect or intermediate session tokens. Not applicable, we do neither. Hooks and usage info are not mentioned.
- **Anthropic Consumer Terms** (effective 2025-10-08): section 3 bars accessing the Services by bots or scripts except with an API key. We do not access the Services. Credential sharing is barred; we never see credentials.
- **OpenAI Terms of Use** (effective 2026-01-01): bars programmatically extracting data or Output and circumventing rate limits. Reading local session files is not addressed. Our rule is to read only rate-limit fields, never prompts or output, and never circumvent a limit (we only stop earlier). Codex FAQ has no date. The row-terms page and Codex developer docs were not read.
- **Anthropic Usage Policy** (effective 2026-11-12): bans reselling or proxying Claude through consumer subscriptions, model scraping and bypassing guardrails. None fits a local read-only tool. Users remain responsible for the agents they run.
- **OpenAI regional terms** (row-terms-of-use): same clauses as the Terms of Use above; nothing about local usage data.
- **Claude Code hooks reference** (no date): blocking a tool call with a PreToolUse hook is a documented, supported feature.
- **Codex docs** (moved to learn.chatgpt.com; Authentication page mostly secondhand, Pricing and CLI pages read; no dates shown): no restriction on third-party tools reading local session or rate-limit data, and none on automation (API keys are recommended for it). Silence is not permission. They say `~/.codex/auth.json` holds access tokens and must be treated like a password. Rule for us: the Codex provider never reads `auth.json` and never uses or copies a token.
- **OpenAI Usage Policies** (effective 2026-11-20) and **Service Terms** (updated 2026-11-13): none found in what was read on local usage data or automation by end users. Service Terms section 4 (Codex) is only an output-licence note. Section 10 covers OpenAI software on customer systems ("may not modify, redistribute, or sublicense"); it is not stated whether the Codex CLI counts, so we never modify or redistribute Codex. Two nearby clauses stay in mind: "extract data or Output" programmatically, and circumventing rate limits. Our tool reads rate-limit numbers only and stops earlier, never later.
- **Codex docs, further pages** (auth, sign-in-with-chatgpt, CLI, hooks, IDE and app pages read in full; config reference and app-server only partly, rest summary): still no restriction on third-party tools reading local data. The auth page recommends API keys for automation and says `auth.json` is like a password. The sign-in page covers partner apps that use the user's plan with the user's permission; we are not one and never request it. Silence is not permission.
- **Not read on 2026-12-06** (partly covered on 2026-12-12 below): Business and EU/UK terms, Codex CI/CD and token pages, rest of the config reference and app-server pages, policy version histories.

### Reading of 2026-12-12 (by an agent, mostly through page summaries; not legal advice)

- **Claude (shipped):** no prohibition found. Silence is not permission. Anthropic's Usage Policy is now dated 2026-12-08 (was 2026-11-12); nothing read in it fits this tool. Commercial Terms and Service Specific Terms: no relevant bar found. Claude Code legal page (read in full): the credential limits do not apply, we use none.
- **OpenAI:** Terms of Use (row, EU) bar programmatic extraction of data or Output and circumventing rate limits; Business Terms 3.3(i) bars avoiding usage limits (we only stop earlier). Usage Policies and Service Terms: no relevant bar found.
- **Codex app-server docs** (https://learn.chatgpt.com/docs/app-server.md, summary only, **wording unverified**): document `account/rateLimits/read`, and say app-server authentication "has never been permitted for commercial or hosted services"; local and open-source apps already built may continue, and Sign in with ChatGPT is recommended. **Open before v0.2:** confirm the wording and whether it covers a new, local, open-source, rate-limit-only reader. Until then, no commercial or hosted use, and no login or credit methods.
- **Read this time:** EU and row terms, Business Terms, Codex auth, CI/CD auth and access-token pages, config reference and app-server docs (all partly or by summary).
- **Unread:** version histories of the policies, and any part of those long pages the summaries dropped. Privacy policies were out of scope.

- **Claude desktop usage tool (same day, no new reading):** the pages above were checked for the shipped provider, not for this tool in particular. Consumer Terms section 3 (bots and scripts) is the closest clause: here the official app's own agent calls the app's own tool, and no script of ours accesses the service. That is our interpretation. Sources: https://www.anthropic.com/legal/consumer-terms and https://code.claude.com/docs/en/legal-and-compliance. **Hard rule 3: the owner approved this source in writing on 2026-12-13** (in the agent session, before merging pull request 35).
- **Gemini:** not read (blocked, not shipped).

## Sources (verify yourself; several are secondary reporting)

- Anthropic third-party token restriction, reported by [The Register](https://assets.theregister.com/2026/02/20/anthropic_clarifies_ban_third_party_claude_access/) and [GIGAZINE](https://gigazine.net/gsc_news/en/20260220-anthropic-third-party-block/). Read the official Claude Code legal-and-compliance page and Consumer Terms directly.
- Claude Code managed settings (admin policy): <https://code.claude.com/docs/en/managed-settings>.
- OpenAI: Codex sign-in is covered by the ChatGPT Terms of Use ([help center](https://help.openai.com/en/articles/11369540-codex-in-chatgpt-faq)); no statement was found about third-party tools reading rate limits.
- Date checked: 2026-12-06.
