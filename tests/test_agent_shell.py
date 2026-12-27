import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ZSHENV = Path(__file__).parents[1] / "dot_zshenv"
PROBE = """
echo *.nomatch
v='a  b'; printf '[%s]' $v "$v"; echo
g='*.txt'; echo $g "$g" '*.txt'
"""
AS_BASH = "*.nomatch\n[a][b][a  b]\nx.txt *.txt *.txt\n"


@unittest.skipUnless(shutil.which("zsh"), "zsh is not installed")
class AgentShellTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        shutil.copy(ZSHENV, self.directory / ".zshenv")
        (self.directory / "x.txt").touch()

    def zsh(self, *arguments, agent):
        environment = {**os.environ, "ZDOTDIR": str(self.directory)}
        environment.pop("CLAUDECODE", None)
        if agent:
            environment["CLAUDECODE"] = "1"
        return subprocess.run(
            ["zsh", *arguments],
            cwd=self.directory,
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )

    def test_agent_commands_expand_words_as_bash_does(self):
        self.assertEqual(self.zsh("-c", PROBE, agent=True).stdout, AS_BASH)

    def test_other_shells_keep_zsh_expansion(self):
        options = "[[ -o nomatch && ! -o shwordsplit && ! -o globsubst ]]"
        script = self.directory / "script.zsh"
        script.write_text(options)
        self.assertEqual(self.zsh("-c", options, agent=False).returncode, 0)
        self.assertEqual(self.zsh(str(script), agent=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
