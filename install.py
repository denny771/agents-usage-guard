#!/usr/bin/env python3
"""Convenience wrapper: `python install.py [--statusline | --uninstall [--purge]]`.
Equivalent to `python src/aug.py install|uninstall ...`."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "src"))

from agents_usage_guard import cli  # noqa: E402

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--uninstall" in args:
        args = ["uninstall"] + [a for a in args if a != "--uninstall"]
    else:
        args = ["install"] + args
    sys.exit(cli.main(args))
