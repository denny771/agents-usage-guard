#!/usr/bin/env python3
"""Fail if anything secret is about to be committed or pushed. Standard library only.

  python .agents/scripts/check_secrets.py            check the repo (tracked files + index)
  python .agents/scripts/check_secrets.py --staged   check only what is staged (used by the git hooks)

Checks:
  1. the secrets file pattern is git-ignored
  2. nothing under .agents/.secrets/ is tracked except README.md and .env.example
  3. tracked/staged text files contain no obvious provider keys or private keys

Findings print the file and the kind of secret only, never the matched value.
"""
import os
import re
import subprocess
import sys

SECRETS_DIR = ".agents/.secrets/"
ALLOWED = {".agents/.secrets/README.md", ".agents/.secrets/.env.example"}
PROBE = ".agents/.secrets/.env"

PATTERNS = [
    ("Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("OpenAI-style key", re.compile(r"sk-(?:proj-)?[A-Za-z0-9_\-]{40,}")),
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}")),
    ("GitHub fine-grained token", re.compile(r"github_pat_[A-Za-z0-9_]{50,}")),
    ("AWS access key id", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("private key block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
]
# KEY=value lines with a long value are suspicious only inside .env-style files
ENV_LINE = re.compile(r"^\s*(?:export\s+)?[A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)\s*=\s*['\"]?[^\s'\"#]{12,}", re.M)


def git(*args, cwd=None):
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)


def main(argv):
    staged_only = "--staged" in argv
    top = git("rev-parse", "--show-toplevel")
    if top.returncode != 0:
        print("check_secrets: not a git repository, nothing to check.")
        return 0
    root = top.stdout.strip()
    problems = []

    ign = git("check-ignore", "-q", PROBE, cwd=root)
    if ign.returncode != 0:
        problems.append(f"{PROBE} is NOT git-ignored. Add '.agents/.secrets/*' to .gitignore.")

    if staged_only:
        names = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR", cwd=root).stdout.split("\0")
    else:       # -z: without it git quotes non-ASCII names and those files would be skipped
        names = git("ls-files", "-z", cwd=root).stdout.split("\0")
        names += git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR", cwd=root).stdout.split("\0")
    names = sorted({n for n in names if n})

    for n in names:
        if n.startswith(SECRETS_DIR) and n not in ALLOWED:
            problems.append(f"{n} is tracked or staged but must never be committed.")

    for n in names:
        if n in ALLOWED or n.endswith((".png", ".ico", ".zip", ".gz", ".pyc")):
            continue
        if staged_only:
            blob = git("show", f":{n}", cwd=root)
            text = blob.stdout if blob.returncode == 0 else ""
        else:
            try:
                with open(os.path.join(root, n), encoding="utf-8", errors="ignore") as f:
                    text = f.read()
            except OSError:
                continue
        for label, rx in PATTERNS:
            if rx.search(text):
                problems.append(f"{n}: looks like a {label}.")
        base = os.path.basename(n)
        if (base == ".env" or base.startswith(".env.") and base != ".env.example") and ENV_LINE.search(text):
            problems.append(f"{n}: environment file with secret-looking values.")

    if problems:
        print("check_secrets: FAILED. Do not commit or push until this is fixed.", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        print("If a real secret was committed, revoke it and create a new one.", file=sys.stderr)
        return 1
    print(f"check_secrets: ok ({len(names)} files checked).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
