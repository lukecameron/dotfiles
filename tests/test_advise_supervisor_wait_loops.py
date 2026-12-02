import json
import os
from pathlib import Path
import subprocess
import unittest

HOOK = Path(__file__).resolve().parents[1] / "dot_claude/hooks/executable_advise-supervisor-wait-loops.py"


def run(command, supervisor_agent="hemdate", background=False):
    env = {k: v for k, v in os.environ.items() if k != "SUPERVISOR_AGENT"}
    if supervisor_agent:
        env["SUPERVISOR_AGENT"] = supervisor_agent
    tool_input = {"command": command}
    if background:
        tool_input["run_in_background"] = True
    payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": tool_input})
    result = subprocess.run(["/usr/bin/python3", str(HOOK)], input=payload, capture_output=True, text=True, env=env)
    return result.returncode, result.stdout


class AdviseSupervisorWaitLoopsTests(unittest.TestCase):
    def assert_advises(self, command, **kwargs):
        rc, out = run(command, **kwargs)
        self.assertEqual(rc, 0)
        output = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PreToolUse")
        self.assertNotIn("permissionDecision", output)
        self.assertIn("supervisor signal add", output["additionalContext"])
        self.assertIn("Monitor tool", output["additionalContext"])

    def assert_silent(self, command, **kwargs):
        self.assertEqual(run(command, **kwargs), (0, ""))

    def test_advises_on_until_loop_with_sleep(self):
        self.assert_advises('until gh pr view 1 --json reviewDecision | grep -q APPROVED; do sleep 30; done')

    def test_advises_on_while_loop_with_sleep(self):
        self.assert_advises('while ! test -f /tmp/done; do\n  echo waiting\n  sleep 30\ndone')

    def test_advises_on_for_loop_with_sleep(self):
        self.assert_advises('for i in 1 2 3; do gh run view 9 && break; sleep 60; done')

    def test_silent_on_plain_command(self):
        self.assert_silent('git status')

    def test_silent_on_loop_without_sleep(self):
        self.assert_silent('for f in *.py; do python3 -m py_compile "$f"; done')

    def test_silent_on_quoted_words(self):
        self.assert_silent('git commit -m "while it sleeps"')

    def test_silent_without_supervisor_agent(self):
        self.assert_silent('until false; do sleep 30; done', supervisor_agent=None)

    def test_silent_when_run_in_background(self):
        self.assert_silent('until false; do sleep 30; done', background=True)


if __name__ == "__main__":
    unittest.main()
