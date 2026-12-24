import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "dot_claude/hooks/executable_gradle-queue-backpressure.py"


class BackpressureTest(unittest.TestCase):
    def run_hook(self, command, minutes=30, background=False, cwd="/a/dev/slate/trees/x"):
        with tempfile.TemporaryDirectory() as home:
            queue = Path(home) / "slate-build-queue"
            queue.mkdir()
            if minutes:
                (queue / f"{int((time.time() - minutes * 60) * 1000):020d}-1").touch()
            out = subprocess.run(
                ["/usr/bin/python3", str(HOOK)],
                input=json.dumps({"cwd": cwd, "tool_input": {"command": command, "run_in_background": background}}),
                capture_output=True, text=True, check=True, env={**os.environ, "GRADLE_USER_HOME": home},
            ).stdout
        return json.loads(out)["hookSpecificOutput"] if out else None

    def test_a_foreground_build_is_sent_to_the_background(self):
        for command in (
            "./gradlew :unitTest --tests '*FooTest'",
            "cd /a/services/slate-api-core && ./gradlew spotlessApply :unitTest > /tmp/x.log 2>&1",
            "JAVA_HOME=/j timeout 600 ./gradlew integrationTest | tail -5",
            "/a/b/gradlew -p services/slate-api-core bootJar",
            "make test",
        ):
            result = self.run_hook(command)
            self.assertEqual("deny", result["permissionDecision"], command)
            self.assertIn("run_in_background", result["permissionDecisionReason"])

    def test_a_background_build_starts_and_is_told_the_queue(self):
        result = self.run_hook("./gradlew :unitTest", background=True)
        self.assertNotIn("permissionDecision", result)
        self.assertIn("1 slate builds", result["additionalContext"])
        self.assertIn("30 minutes", result["additionalContext"])

    def test_nothing_is_said_when_no_slot_is_needed_or_the_queue_is_short(self):
        for command in (
            "./gradlew spotlessApply",
            "./gradlew -p services/slate-api-core :spotlessCheck > /tmp/x.log 2>&1",
            "./gradlew --stop",
            "grep -n lock ./gradlew",
            "echo './gradlew test'",
            "make lint",
            "git commit -m 'run ./gradlew test'",
        ):
            self.assertIsNone(self.run_hook(command), command)
        self.assertIsNone(self.run_hook("make test", cwd="/a/dev/supervisor"))
        self.assertIsNone(self.run_hook("./gradlew test", minutes=2))
        self.assertIsNone(self.run_hook("./gradlew test", minutes=0))


if __name__ == "__main__":
    unittest.main()
