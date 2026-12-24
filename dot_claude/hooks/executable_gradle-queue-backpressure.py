#!/usr/bin/python3
"""PreToolUse Bash hook: tell an agent how long the slate build queue is before it joins.

Luke, 24 Dec 2026: "lanes may be able to do more helpful things if they are told
there is a 20 min queue just to run unit tests". A note reaches the agent only with
the command's result, so a build in the foreground is refused once the queue is
longer than a foreground command may run (10 minutes), and one in the background
starts and gets the note at once. Nothing is said while the queue is short.
"""

import glob
import json
import os
import re
import shlex
import sys
import time

QUEUE = os.path.join(os.environ.get("GRADLE_USER_HOME") or os.path.expanduser("~/.gradle"), "slate-build-queue")
LONG_WAIT = 8 * 60
MAKE_BUILDS = {"test", "t", "build", "b", "br", "unit-test", "integration-test", "acceptance-test"}
NO_BUILD = {"--version", "-v", "--stop", "--status", "--help", "-h"}
WITH_VALUE = {"-p", "--project-dir", "-x", "--exclude-task", "--tests", "-I", "--init-script", "-g"}

OPTIONS = (
    "Use the wait: carry on with work that needs no build, such as the next change, review threads or the PR text. "
    "Put everything you need into one build instead of several, name only the tests your change can break, "
    "and leave whole suites to CI. If CI on your push would answer the same question sooner, let it. "
    "Do not go round the queue by running java or the Kotlin compiler directly."
)


def simple_commands(command):
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:
        return
    words = []
    for token in tokens + [";"]:
        if token and set(token) <= set(";&|()"):
            if words:
                yield words
            words = []
        else:
            words.append(token)


def waits_for_a_slot(words):
    while words and (re.match(r"\w+=", words[0]) or words[0] in {"time", "env", "command", "exec", "bash", "sh"}):
        words = words[1:]
    if words and words[0] == "timeout":
        words = words[2:]
    if not words:
        return False
    name, args = os.path.basename(words[0]), words[1:]
    if name == "make":
        return any(a in MAKE_BUILDS for a in args)
    if name != "gradlew" or NO_BUILD & set(args):
        return False
    tasks = [a for i, a in enumerate(args) if not a.startswith("-") and (i == 0 or args[i - 1] not in WITH_VALUE)
             and not re.match(r"\d*[<>]", a) and (i == 0 or not re.fullmatch(r"\d*[<>]+", args[i - 1]))]
    return not tasks or not all(t.split(":")[-1].startswith("spotless") for t in tasks)


def queue():
    """(builds waiting, seconds the first of them has waited)."""
    now, ages = time.time(), []
    for path in glob.glob(os.path.join(QUEUE, "*-*")):
        born = os.path.basename(path).partition("-")[0]
        try:
            if born.isdigit() and now - os.stat(path).st_mtime < 60:
                ages.append(now - int(born) / 1000)
        except OSError:
            continue
    return len(ages), max(ages, default=0)


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    tool_input = data.get("tool_input") or {}
    command = tool_input.get("command") or ""
    if "/slate" not in f"{data.get('cwd')} {command}":
        return
    if not any(waits_for_a_slot(words) for words in simple_commands(command)):
        return
    waiting, longest = queue()
    if longest < LONG_WAIT:
        return
    state = f"{waiting} slate builds are waiting for a build slot on this Mac, and the first has waited {longest / 60:.0f} minutes."
    if tool_input.get("run_in_background"):
        output = {"additionalContext": f"This build has joined a queue: {state} {OPTIONS}"}
    else:
        output = {
            "permissionDecision": "deny",
            "permissionDecisionReason": f"{state} That is longer than a foreground command may run. "
            f"If you still need this build, send the same command with run_in_background. {OPTIONS}",
        }
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse", **output}}, sys.stdout)


if __name__ == "__main__":
    main()
