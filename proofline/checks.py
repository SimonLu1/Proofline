"""Run the user's argv in a fresh directory; this is NOT an OS sandbox."""

import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from . import Problem
from .workspace import materialize

EMPTY_SUITE = re.compile(r"(?im)^(?:Ran 0 tests?\b|no tests ran\b|collected 0 items\b)")
TEST_RESULT = re.compile(
    r"^(?P<name>[\w.]+ \([^)]+\)) \.\.\. (?P<outcome>ok|FAIL|ERROR|skipped.*|expected failure|unexpected success)$",
    re.MULTILINE,
)


@dataclass(frozen=True)
class Check:
    code: int
    seconds: float
    log: str

    @property
    def passed(self):
        return self.code == 0

    @property
    def tests(self):
        """Best-effort support for the standard Python unittest -v format."""
        return {name: status for name, status in TEST_RESULT.findall(self.log)}


def transitions(before, after):
    """Track individual results, including a green exit that lost a test."""
    original = before.tests
    current = after.tests
    fixed, regressed, lost = [], [], []
    for name, status in original.items():
        new = current.get(name)
        if status not in {"ok", "FAIL", "ERROR"}:
            continue
        if new not in {"ok", "FAIL", "ERROR"}:
            lost.append(name)
        elif new == "ok" and status != "ok":
            fixed.append(name)
        elif new != "ok" and status == "ok":
            regressed.append(name)
    return fixed, regressed, lost


def stop(proc):
    if os.name == "nt":
        proc.kill()
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait()


def run(tree, command, timeout):
    argv = list(command)
    if not argv or not argv[0]:
        raise Problem("After --check, give a command such as python -m unittest -v.")
    if argv[0] in {"python", "python3", "py"}:
        argv[0] = sys.executable
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", NO_COLOR="1")
    with tempfile.TemporaryDirectory(prefix="proofline-") as folder, tempfile.TemporaryFile() as out:
        materialize(tree, Path(folder))
        start = time.monotonic()
        try:
            proc = subprocess.Popen(
                argv, cwd=folder, shell=False, stdin=subprocess.DEVNULL,
                stdout=out, stderr=subprocess.STDOUT, env=env, start_new_session=os.name != "nt",
            )
        except OSError as exc:
            raise Problem(f"Check could not start: {exc}. Verify the executable.") from exc
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            stop(proc)
            raise Problem(f"Check exceeded {timeout}s. Try a faster check or raise --timeout.") from exc
        except BaseException:
            stop(proc)
            raise
        elapsed = time.monotonic() - start
        length = out.seek(0, os.SEEK_END)
        out.seek(max(0, length - 12_000))
        log = out.read(12_000).decode("utf-8", "replace").replace(folder, "<copy>")
        log = log.replace("\r\n", "\n").strip()
        if length > 12_000:
            log = "[showing the last 12 KB]\n" + log
        if code < 0:
            raise Problem(f"The check stopped on signal {-code}. No edit applied.")
        if EMPTY_SUITE.search(log):
            raise Problem("The check reported zero tests. Verify discovery before continuing.")
        return Check(code, elapsed, log or "(no output)")
