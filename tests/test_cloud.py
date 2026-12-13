"""Cloud-session budget: the installer and the hook script. Everything happens in the throw-away HOME."""
import importlib.util
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from test_inprocess import InProcess
from test_usage_guard import SRC

sys.path.insert(0, SRC)

from agents_usage_guard import cloud  # noqa: E402

SCRIPT = os.path.join(SRC, "agents_usage_guard", "data", "cloud_budget.py")
spec = importlib.util.spec_from_file_location("cloud_budget", SCRIPT)
budget = importlib.util.module_from_spec(spec)
spec.loader.exec_module(budget)

BASH_CALL = {"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": "ls"}}


class BudgetTests(InProcess):
    def setUp(self):
        super().setUp()
        self.env = {"CLAUDE_CODE_REMOTE": "true", "AUG_BUDGET_DIR": os.path.join(self.home, "b")}

    def hook(self, mode, payload=BASH_CALL, env=None, limits=None):
        cfg = dict(budget.DEFAULTS, **(limits or {}))
        with mock.patch.object(budget, "config", return_value=cfg):
            _, out, _ = self.call(budget.main, [mode], stdin=json.dumps(payload),
                                  env=self.env if env is None else env)
        return json.loads(out) if out.strip() else None

    def denied(self, answer):
        return bool(answer) and answer["hookSpecificOutput"].get("permissionDecision") == "deny"

    def test_allows_up_to_the_limit_then_denies(self):
        for _ in range(3):
            self.assertIsNone(self.hook("pretool", limits={"max_tool_calls": 3}))
        self.assertTrue(self.denied(self.hook("pretool", limits={"max_tool_calls": 3})))
        over = self.hook("prompt", limits={"max_tool_calls": 3})
        self.assertNotIn("decision", over)          # the user can still type "commit and push"
        self.assertIn("reached its budget", over["systemMessage"])

    def test_each_session_has_its_own_budget(self):
        self.hook("pretool", limits={"max_tool_calls": 1})
        other = dict(BASH_CALL, session_id="../s2")
        self.assertIsNone(self.hook("pretool", other, limits={"max_tool_calls": 1}))
        self.assertTrue(all(os.sep not in n for n in os.listdir(self.env["AUG_BUDGET_DIR"])))

    def test_saving_work_stays_possible_after_the_limit(self):
        self.hook("pretool", limits={"max_tool_calls": 1})

        def run(command, tool="Bash"):
            return self.denied(self.hook("pretool", {"session_id": "s1", "tool_name": tool,
                                                     "tool_input": {"command": command}},
                                         limits={"max_tool_calls": 1}))

        for ok in ("git status --short", 'git commit -m "save work"', 'git commit -a -m "x"', "git add -A",
                   "git add src/a.py", "git push", "git push -u origin feat/x", "git log --oneline -5",
                   "git diff --stat", 'git commit -m "fix {id} and *?[x]"', "git commit -m 'a {b}'"):
            self.assertFalse(run(ok), ok)
        for bad in ("git status && rm -rf .", "git log | sh", "git diff > f", "git commit -m $(curl x)",
                    "git status\nls", "gitx push", "git reset --hard", 'git push --receive-pack="touch p" ../b HEAD',
                    "git push --receive=sh origin main", "git push ext::sh main", "git push /tmp/repo main",
                    "git diff --output=budget.json", "git log --output=x", "git commit --amend",
                    "git add {-f,ignored}", "git commit -m {x,--no-verify}",
                    "git add *", "git add src/?.py", "git add [-]f", 'git add ""{-f,x}', 'git add {"-f",x}',
                    'git commit -m "x"*',
                    'git commit -m "unclosed', "git add --pathspec-from-file=x", "git", "git add"):
            self.assertTrue(run(bad), bad)
        self.assertTrue(run("git status", tool="Write"))

    def test_warns_near_the_limit_on_prompts_and_subagents(self):
        limits = {"max_tool_calls": 10}
        for _ in range(8):
            self.assertIsNone(self.hook("pretool", limits=limits))
        self.assertIn("near its budget", self.hook("prompt", limits=limits)["hookSpecificOutput"]["additionalContext"])
        agent = dict(BASH_CALL, tool_name="Agent")
        self.assertIn("additionalContext", self.hook("pretool", agent, limits=limits)["hookSpecificOutput"])

    def test_warnings_off_keeps_the_cap(self):
        limits = {"max_tool_calls": 10, "warnings": False}
        agent = dict(BASH_CALL, tool_name="Agent")
        for _ in range(9):
            self.assertIsNone(self.hook("pretool", agent, limits=limits))
        self.assertIsNone(self.hook("prompt", limits=limits))
        self.hook("pretool", agent, limits=limits)
        self.assertTrue(self.denied(self.hook("pretool", agent, limits=limits)))

    def test_idle_time_is_capped(self):
        with mock.patch.dict(os.environ, self.env):
            budget.track("t", False, 1000.0)
            self.assertEqual(budget.track("t", False, 1060.0)[1], 1.0)
            self.assertEqual(budget.track("t", False, 100000.0)[1], 1.0 + budget.IDLE_CAP / 60)

    def test_minutes_limit(self):
        with mock.patch.object(budget.time, "time", return_value=0.0):
            self.hook("pretool", limits={"max_minutes": 1})
        with mock.patch.object(budget.time, "time", return_value=120.0):
            self.assertTrue(self.denied(self.hook("pretool", limits={"max_minutes": 1})))

    def test_does_nothing_locally_when_off_or_in_other_modes(self):
        limits = {"max_tool_calls": 1}
        for env in ({"CLAUDE_CODE_REMOTE": ""}, dict(self.env, AGENTS_USAGE_GUARD_OFF="1")):
            for _ in range(3):
                self.assertIsNone(self.hook("pretool", env=env, limits=limits))
        self.assertIsNone(self.hook("statusline"))
        self.assertFalse(os.path.exists(self.env["AUG_BUDGET_DIR"]))

    def test_no_session_id_allows(self):
        for _ in range(3):
            self.assertIsNone(self.hook("pretool", {"tool_name": "Bash"}, limits={"max_tool_calls": 1}))

    def test_bad_input_fails_open(self):
        p = subprocess.run([sys.executable, SCRIPT, "pretool"], input="not json", capture_output=True,
                           text=True, env=dict(os.environ, **self.env), timeout=60)
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_config_file(self):
        folder = os.path.join(self.home, "cfg")
        self.write(os.path.join(folder, "budget.json"), {"max_tool_calls": 5, "max_minutes": -1,
                                                          "warn_percent": True})
        with mock.patch.object(budget, "HERE", folder):
            self.assertEqual(budget.config(), dict(budget.DEFAULTS, max_tool_calls=5))
        with mock.patch.object(budget, "HERE", self.home):
            self.assertEqual(budget.config(), budget.DEFAULTS)


class CloudInstallTests(InProcess):
    def setUp(self):
        super().setUp()
        self.project = os.path.join(self.home, "proj")
        os.makedirs(self.project)
        self.settings_file = os.path.join(self.project, ".claude", "settings.json")
        self.folder = os.path.join(self.project, ".claude", "usage-guard")

    def test_install_copies_the_shared_warnings_setting(self):
        budget_file = os.path.join(self.folder, "budget.json")
        for value, expected in (("off", False), ("on", None)):
            self.assertEqual(self.aug("warnings", value)[0], 0)
            self.assertEqual(self.aug("cloud", "install", self.project)[0], 0)
            self.assertEqual(self.read(budget_file).get("warnings"), expected)

    def test_install_merges_is_idempotent_and_uninstalls_cleanly(self):
        mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}
        self.write(self.settings_file, {"model": "opus", "hooks": {"PreToolUse": [mine], "Stop": "keep"}})
        for args in (("--tool-calls", "7"), ()):
            code, out, err = self.aug("cloud", "install", self.project, *args)
            self.assertEqual(code, 0, err)
        s = self.read(self.settings_file)
        self.assertEqual(s["model"], "opus")
        self.assertEqual(len(s["hooks"]["PreToolUse"]), 2)
        self.assertEqual(len(s["hooks"]["UserPromptSubmit"]), 1)
        self.assertTrue(s["hooks"]["PreToolUse"][1]["hooks"][0]["command"].endswith("|| true"))
        self.assertEqual(self.read(os.path.join(self.folder, "budget.json"))["max_tool_calls"], 7)
        self.assertTrue(os.path.exists(os.path.join(self.folder, "cloud_budget.py")))
        self.assertIn("not your plan usage", out)
        self.assertEqual(self.aug("cloud", "uninstall", self.project)[0], 0)
        self.assertEqual(self.read(self.settings_file), {"model": "opus", "hooks": {"PreToolUse": [mine],
                                                                                    "Stop": "keep"}})
        self.assertFalse(os.path.exists(self.folder))
        self.assertIn("nothing to remove", self.aug("cloud", "uninstall", self.project)[1])

    def test_errors_change_nothing(self):
        os.makedirs(os.path.dirname(self.settings_file))
        with open(self.settings_file, "w") as f:
            f.write("{ not json")
        self.assertEqual(self.aug("cloud", "install", self.project)[0], 1)
        self.assertFalse(os.path.exists(self.folder))
        self.assertEqual(self.aug("cloud", "install", self.project + "-missing")[0], 1)
        with self.assertRaises(SystemExit):
            self.call(self.aug, "cloud", "install", self.project, "--minutes", "0")

    def test_uninstall_keeps_files_it_does_not_own(self):
        os.makedirs(self.folder)
        own = os.path.join(self.folder, "guard.py")
        open(own, "w").close()
        self.assertEqual(cloud.uninstall(self.project), ["nothing to remove"])
        cloud.install(self.project)
        cloud.uninstall(self.project)
        self.assertTrue(os.path.exists(own))

    def link(self, target, path, folder=False):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            os.symlink(target, path, target_is_directory=folder)
        except (OSError, NotImplementedError):
            self.skipTest("this machine cannot create links")

    def test_linked_files_are_refused_and_leak_nothing(self):
        outside = os.path.join(self.home, "private.json")
        for name, at in (("budget.json", self.folder), ("cloud_budget.py", self.folder),
                         ("settings.json", os.path.dirname(self.settings_file))):
            self.write(outside, {"token": "keep-me-private"})
            path = os.path.join(at, name)
            self.link(outside, path)
            for action in ("install", "uninstall"):
                code, _, err = self.aug("cloud", action, self.project)
                self.assertEqual(code, 1, (name, action))
                self.assertIn("is a link", err)
            self.assertTrue(os.path.islink(path), name)
            self.assertEqual(self.read(outside), {"token": "keep-me-private"})
            os.remove(path)

    def test_linked_folders_are_refused(self):
        outside = os.path.join(self.home, "elsewhere")
        os.makedirs(outside)
        for path in (os.path.dirname(self.settings_file), self.folder):
            self.link(outside, path, folder=True)
            for action in ("install", "uninstall"):
                self.assertEqual(self.aug("cloud", action, self.project)[0], 1, (path, action))
            self.assertEqual(os.listdir(outside), [])
            os.remove(path) if os.path.islink(path) else os.rmdir(path)

    def test_dangling_link_is_refused(self):
        target = os.path.join(self.home, "not-there")
        self.link(target, os.path.join(self.folder, "budget.json"))
        self.assertEqual(self.aug("cloud", "install", self.project)[0], 1)
        self.assertFalse(os.path.exists(target))

    def test_a_hard_linked_script_is_replaced_not_written_into(self):
        outside = os.path.join(self.home, "keep.txt")
        with open(outside, "w") as f:
            f.write("keep me")
        os.makedirs(self.folder)
        try:
            os.link(outside, os.path.join(self.folder, "cloud_budget.py"))
        except OSError:
            self.skipTest("this machine cannot create hard links")
        cloud.install(self.project)
        with open(outside) as f:
            self.assertEqual(f.read(), "keep me")

    def test_a_failed_copy_leaves_no_temporary_file(self):
        with mock.patch.object(cloud.shutil, "copyfile", side_effect=OSError("disk full")):
            self.assertEqual(self.aug("cloud", "install", self.project)[0], 1)
        self.assertEqual(os.listdir(self.folder), [])

    def test_only_budget_keys_are_written_back(self):
        path = os.path.join(self.folder, "budget.json")
        self.write(path, {"max_tool_calls": 5, "token": "x"})
        cloud.install(self.project)
        self.assertEqual(self.read(path), {"max_tool_calls": 5, "max_minutes": 60, "warn_percent": 80})

    def test_home_folder_is_refused(self):
        os.makedirs(self.legacy, exist_ok=True)
        for action in ("install", "uninstall"):
            self.assertEqual(self.aug("cloud", action, self.home)[0], 1, action)
        self.assertTrue(os.path.isdir(self.legacy))

    def test_bad_budget_or_failed_write_is_an_error(self):
        self.write(os.path.join(self.folder, "budget.json"), {"max_tool_calls": "200"})
        self.assertEqual(self.aug("cloud", "install", self.project)[0], 1)
        self.assertFalse(os.path.exists(self.settings_file))
        os.remove(os.path.join(self.folder, "budget.json"))
        with mock.patch.object(cloud.core, "write_json_atomic", return_value=False):
            self.assertEqual(self.aug("cloud", "install", self.project)[0], 1)

    def test_existing_settings_are_backed_up_outside_the_project(self):
        self.write(self.settings_file, {"model": "opus"})
        cloud.install(self.project)
        backups = os.path.join(self.state, "backups")
        self.assertEqual(self.read(os.path.join(backups, os.listdir(backups)[0])), {"model": "opus"})

    def test_empty_project(self):
        self.assertEqual(cloud.uninstall(self.project), ["nothing to remove"])
        cloud.install(self.project, minutes=5)
        self.assertEqual(self.read(os.path.join(self.folder, "budget.json"))["max_minutes"], 5)
        cloud.uninstall(self.project)
        self.assertEqual(self.read(self.settings_file), {})


if __name__ == "__main__":
    unittest.main()
