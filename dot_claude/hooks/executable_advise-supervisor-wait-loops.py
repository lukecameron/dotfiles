#!/usr/bin/python3
"""PreToolUse Bash hook: advise supervisor agents against foreground sleep loops.

A supervisor agent that polls with `until ...; do ...; sleep 30; done` holds
its turn, so `supervisor wait` and redrive cannot reach it. Luke's ruling
(2 Dec 2026): steer the agent toward signals, but do not block the loop.
The hook therefore only adds context; it never denies a call.
"""

import json
import os
import shlex
import sys

LOOP_WORDS = {"until", "while", "for"}
SEPARATORS = {";", "&", "&&", "|", "||", "(", ")", "\n", "do", "then", "else", "{"}

ADVICE = (
    "This foreground loop holds your turn while it sleeps, so `supervisor wait` "
    "and redrive cannot reach you until it ends. If you are waiting on a PR, CI, "
    "review, ticket or Slack state, that is what `supervisor wait` and signals "
    "bring back: add it as a signal with `supervisor signal add` and end the turn "
    "with the wait. If you are waiting on local files or processes, use the "
    "Monitor tool or `run_in_background` instead."
)


def tokens(command):
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        return list(lexer)
    except ValueError:
        return command.split()


def command_words(command):
    """Words in command position: first word of each simple command."""
    words, at_start = [], True
    for token in tokens(command):
        if token in SEPARATORS or set(token) <= set(";&|()"):
            at_start = True
            continue
        if at_start:
            words.append(token)
        at_start = token in LOOP_WORDS or token in {"!", "time"}
    return words


def is_sleep_loop(command):
    words = command_words(command)
    return any(word in LOOP_WORDS for word in words) and "sleep" in words


def main():
    if not os.environ.get("SUPERVISOR_AGENT"):
        return
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    tool_input = data.get("tool_input") or {}
    if tool_input.get("run_in_background"):
        return
    if not is_sleep_loop(tool_input.get("command") or ""):
        return
    json.dump(
        {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": ADVICE}},
        sys.stdout,
    )


if __name__ == "__main__":
    main()
    sys.exit(0)
