"""The evidence loop, shared by live fixes and the deterministic demo."""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import Problem, changes, sample
from .checks import Check, run, transitions
from .console import ask_exact, confirm, say, show_check, show_diff
from .workspace import propose, select, snapshot

TEST_NAME = re.compile(r"(^|[._-])(tests?|specs?)([._-]|$)", re.IGNORECASE)


@dataclass
class Attempt:
    reason: str
    diff: str = ""
    check: Check | None = None
    blocked: str = ""

    @property
    def accepted(self):
        return self.check is not None and self.check.passed and not self.blocked


@dataclass
class Record:
    task: str
    target: str
    engine: str
    command: list[str]
    before: Check
    attempts: list[Attempt] = field(default_factory=list)
    applied: bool = False
    created: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))

    @property
    def passed(self):
        return any(a.accepted for a in self.attempts)


def context(tree, names):
    files = {key: tree[key].text() for key in (select(tree, name) for name in names)}
    if sum(map(len, files.values())) > 12_000:
        raise Problem("Select less than 12,000 characters of source and context in total.")
    return files


def parse(raw):
    try:
        value = json.loads(raw)
        # Reject isolated Unicode surrogates before attempting to write code.
        json.dumps(value, ensure_ascii=False).encode("utf-8")
        return value
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise Problem("Return one valid JSON object without markdown fences.") from exc


def investigate(root: Path, task, target, extra, command, timeout, tries, client=None):
    demo = client is None
    engine = "Scripted demo" if demo else f"{client.backend} / {client.model}"
    tree = snapshot(root)
    target = select(tree, target)
    if any(TEST_NAME.search(part) or part.lower() == "conftest.py" for part in Path(target).parts):
        raise Problem("Use --file for application code and --context for tests.")
    files = context(tree, [target, *extra])
    say(f"  {task}\n  Target: {target}  /  {engine}")
    if not demo:
        say("  Model input: " + ", ".join(files) + " and check output.")
        say("  Checks use temporary copies, not a security sandbox. Run trusted code only.")
    say("  Check: " + " ".join(command))
    before = run(tree, command, timeout)
    show_check("Baseline", before)
    record = Record(task, target, engine, command, before)
    if before.passed:
        say("\n  Already passing. No model call or edit needed.", "32")
        return record

    examples = sample.suggestions()
    feedback = None
    for number in range(1, tries + 1):
        say(f"\n  Attempt {number}/{tries}  /  starting from original", "1;36")
        raw = (json.dumps(next(examples)) if demo else
               client.suggest(task, files, target, before.log, feedback))
        try:
            result, patch, reason = propose(tree[target], target, parse(raw))
        except Problem as exc:
            feedback = {"validation_error": str(exc)}
            record.attempts.append(Attempt(str(exc)))
            say(f"  Rejected before execution: {exc}", "31")
            continue

        attempt = Attempt(reason, patch)
        record.attempts.append(attempt)
        say("  " + reason + "\n")
        show_diff(patch)
        if not demo and not confirm("Run your check with this code in a fresh copy?"):
            say("  Stopped before running the proposed code. No files changed.")
            return record

        after = run({**tree, target: result}, command, timeout)
        attempt.check = after
        show_check(f"Attempt {number}", after)
        fixed, regressed, lost = transitions(before, after)
        for label, names in (("Fixed", fixed), ("New failure", regressed), ("Missing or skipped", lost)):
            for name in names[:5]:
                say(f"  {label}: {name}", "32" if label == "Fixed" else "31")
        if after.passed and (lost or regressed or any(
                status in {"ERROR", "FAIL"} for status in after.tests.values())):
            attempt.blocked = "Exit 0, but a test disappeared, was skipped or still failed."
        if not attempt.accepted:
            message = attempt.blocked or "The check still fails."
            say(f"  Rejected. {message}", "31")
            feedback = {"rejected_diff": patch[:1400], "failure": after.log[-2000:], "reason": message}
            continue
        if demo:
            say("\n  Passing fix found. Demo copies discarded. No project changed.", "1;32")
            return record

        say("\n  The check now passes in a copy. Review the diff before applying.", "1;32")
        try:
            ask_exact("apply", f"Replace {target} in your project?")
        except Problem as exc:
            say(f"  {exc}")
            return record
        changes.apply(root, tree, target, result, task)
        record.applied = True
        say(f"  Applied to {target}. Restore the previous version with undo.", "1;32")
        return record

    say("\n  No passing proposal. The project was left alone.", "31")
    return record
