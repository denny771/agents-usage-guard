#!/usr/bin/env python3
"""Run a command with the variables from .agents/.secrets/.env loaded into its
environment, without ever printing their values.

  python .agents/scripts/with_secrets.py -- <command> [args...]
  python .agents/scripts/with_secrets.py --list      # names only, never values

File format is like .env: KEY=value, one per line, '#' comments, optional quotes.
Set AGENTS_SECRETS_FILE to use a different file. Standard library only.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT = os.path.join(HERE, "..", ".secrets", ".env")


def load(path):
    out = {}
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip().removeprefix("export ").strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
                val = val[1:-1]
            if key:
                out[key] = val
    return out


def main(argv):
    path = os.environ.get("AGENTS_SECRETS_FILE") or DEFAULT
    if not os.path.exists(path):
        print("No secrets file found. Copy .agents/.secrets/.env.example to "
              ".agents/.secrets/.env and fill it in.", file=sys.stderr)
        return 1
    try:
        secrets = load(path)
    except Exception as e:
        print(f"Could not read the secrets file ({type(e).__name__}).", file=sys.stderr)
        return 1
    if argv[:1] == ["--list"]:
        for name in sorted(secrets):
            print(f"{name} ({'set' if secrets[name] else 'empty'})")
        return 0
    if argv[:1] == ["--"]:
        argv = argv[1:]
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    env = dict(os.environ)
    env.update({k: v for k, v in secrets.items() if v})
    try:
        return subprocess.call(argv, env=env)
    except FileNotFoundError:
        print(f"Command not found: {argv[0]}", file=sys.stderr)
        return 127


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
