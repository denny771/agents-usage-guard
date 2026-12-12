# Governance: who may merge

**Only the owner (Denny Agussy, GitHub handle `denny771`, assumed to match the git author name; confirm) may merge pull requests.** Nobody else, no automation, and no AI agent.

## Rules for agents and contributors

- Never run `gh pr merge`, never click or enable auto-merge, never merge locally into the main branch and push it.
- Never approve a pull request you wrote or helped write; never dismiss reviews.
- Never change branch rules, repository settings, collaborator permissions, secrets or Actions permissions.
- Open pull requests only when the owner asks. Contributors work from forks and propose changes; the owner decides.
- A merge needs the owner's explicit say-so in the current conversation. Earlier approval for one change does not cover another.

## What is already in the repo

- `.github/CODEOWNERS`: the owner owns every path.
- `.github/workflows/test.yml` has `permissions: contents: read`, so CI can never push, approve or merge.
- `CONTRIBUTING.md` tells contributors the rule.

## What is switched on in GitHub (2026-12-06)

**Ruleset "Protect main" is active** on the default branch (repo Settings > Rules > Rulesets):

- Pull request required before merging; stale approvals dismissed on new commits; conversations must be resolved.
- Required approving reviews: 0 (the owner is the only maintainer).
- **Required status checks:** the six `test` jobs (macOS, `ubuntu-22.04`, Windows, each on Python 3.9 and 3.13). The secrets check runs inside each job. If the matrix in `.github/workflows/test.yml` changes, update the required checks in the ruleset to match, or merges will wait for a job that no longer exists.
- Restrict deletions and block force pushes.
- **Bypass list: Repository admin only (the owner).** Nobody else can push to `main`, including contributors with write access. They propose changes by pull request, and only the owner merges.

Agents never use the owner's bypass to push to `main`; they push to branches and open pull requests, unless the owner says otherwise in the current conversation.

## Merge gate

No pull request is merged before the checks in [MERGE_GATE.md](MERGE_GATE.md) are done: provider legal alignment first, then security, business logic, efficiency, tests and coverage, compatibility and docs, an independent agent review, and the owner's go-ahead. The `coverage` CI job fails under 90%; it is not yet in the ruleset's required checks.

## Checked and set on 2026-12-06

- Collaborators: only the owner (checked through the API).
- Auto-merge: off.
- Actions: default workflow token read-only; Actions cannot create or approve pull requests; workflows from every outside contributor need owner approval.

## Still to do (owner)

1. **Two-factor authentication** on the owner account (cannot be checked or set by an agent).
2. **Tokens:** revoke personal access tokens given to an agent once the task is done.
3. Re-check the settings above from time to time; the repo files alone do not enforce anything.
