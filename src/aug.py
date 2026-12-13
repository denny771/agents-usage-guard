#!/usr/bin/env python3
"""agents-usage-guard launcher (short alias: aug).

The hook and status line paths below never use argparse and never exit nonzero:
exit code 2 from a hook would block every prompt and tool call in the agent.
"""
import sys


def _safe(fn, *args):
    try:
        fn(*args)
    except BaseException as e:  # noqa: BLE001 - a hook must fail open on anything
        try:
            from agents_usage_guard import log
            log.hook_error(e)
        except BaseException:  # noqa: BLE001
            pass
    sys.exit(0)


def main(argv):
    if argv[:1] == ["hook"]:
        def go():
            from agents_usage_guard import hooks
            hooks.run_hook(argv[1] if len(argv) > 1 else "", argv[2] if len(argv) > 2 else "")
        _safe(go)
    if argv[:1] == ["statusline"]:
        def go_status():
            from agents_usage_guard import hooks
            hooks.run_statusline()
        try:
            go_status()
        except BaseException:  # noqa: BLE001
            print("usage ?")
        sys.exit(0)
    from agents_usage_guard import cli
    return cli.main(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
