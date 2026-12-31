"""Readable output in terminals and plain logs."""

import os
import sys
import unicodedata

from . import Problem


def clean(value):
    return "".join(
        ch if ch in "\n\t" or unicodedata.category(ch) not in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        else (f"\\u{ord(ch):04x}" if ord(ch) <= 65535 else f"\\U{ord(ch):08x}")
        for ch in str(value)
    )


def say(value="", color=""):
    text = clean(value)
    if color and sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.name != "nt":
        text = f"\033[{color}m{text}\033[0m"
    print(text, flush=True)


def heading(title):
    say(f"\n  PROOFLINE  /  {title}", "1;36")


def show_diff(patch):
    for line in patch.split("\n"):
        color = {"+": "32", "-": "31", "@": "36"}.get(line[:1], "")
        say("    " + line, color)


def show_check(label, result):
    verdict = "PASS" if result.passed else "FAIL"
    say(f"\n  {label}  /  {verdict}   exit {result.code}  /  {result.seconds:.2f}s",
        "1;32" if result.passed else "1;31")
    lines = result.log.splitlines()
    if len(lines) > 18:
        say("    ... last 18 lines")
    for line in lines[-18:]:
        say("    " + line)


def confirm(question):
    try:
        return input("\n  " + question + " [y/N] ").strip().lower() in {"y", "yes"}
    except EOFError:
        return False


def ask_exact(word, question):
    try:
        approved = input("\n  " + question + f" Type '{word}' to confirm: ").strip()
    except EOFError:
        approved = ""
    if approved != word:
        raise Problem("Cancelled. No source files changed.")
