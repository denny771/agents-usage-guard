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

## What only the owner can switch on in GitHub (once the repo is created)

1. **Branch ruleset on `main`:** require a pull request; require 1 approving review; **require review from Code Owners**; dismiss stale approvals on new commits; require the `tests` checks and the secrets check to pass; block force pushes and branch deletion; do not allow bypassing (including admins) if you want the rules to bind you too.
2. **Collaborators:** give nobody write access. Contributors use forks. Triage or read access at most. Anyone with write access can push branches, so keep that list empty.
3. **Auto-merge:** leave "Allow auto-merge" off.
4. **Actions:** set the default workflow token to read-only; do not let Actions create or approve pull requests.
5. **Two-factor authentication** on the owner account.

With code-owner review required and only the owner owning every path, no one else can obtain the approval a merge needs. Verify the settings after creating the repo; the repo files alone do not enforce anything.
