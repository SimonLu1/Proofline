"""One immutable input tree. Every attempt starts from the same bytes."""

import codecs
import difflib
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from . import Problem

SKIP = {
    ".git", ".svn", ".hg", ".venv", "venv", ".tox", ".nox", "env",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", "__pycache__", ".cache",
    ".idea", ".vscode", ".proofline", "node_modules", "target", "dist", "build",
    ".ssh", ".aws", ".gnupg", ".vscode-test", "coverage", ".next", ".gradle",
}
PRIVATE = (".key", ".pem", ".crt", ".pfx", ".p12", ".jks", ".kdbx", ".keystore")
LIMIT = 32 * 1024 * 1024


def ignored(name: str) -> bool:
    lower = name.lower()
    return (lower in SKIP or lower.startswith((".env", "id_rsa", "id_ed25519"))
            or lower.endswith(PRIVATE + (".pyc", ".pyo"))
            or lower in {".netrc", "_netrc", ".npmrc", ".pypirc", ".git-credentials"}
            or any(word in lower for word in ("credentials", "secrets.", "secret.json")))


def linked(info: os.stat_result) -> bool:
    # On Windows this also excludes junctions.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


@dataclass(frozen=True)
class File:
    data: bytes
    mode: int

    def text(self) -> str:
        if b"\0" in self.data or len(self.data) > 64_000:
            raise Problem("Select a UTF-8 text file smaller than 64 KB.")
        try:
            return self.data.decode("utf-8-sig").replace("\r\n", "\n")
        except UnicodeDecodeError as exc:
            raise Problem("The selected file must be UTF-8.") from exc


def snapshot(root: Path) -> dict[str, File]:
    if not root.is_dir() or root in {Path.home().resolve(), Path(root.anchor)}:
        raise Problem("Choose a project folder, not your home folder or drive root.")
    tree = {}
    size = 0

    def visit(folder: Path):
        nonlocal size
        for path in sorted(folder.iterdir()):
            if ignored(path.name):
                continue
            info = path.lstat()
            if linked(info):
                continue
            if stat.S_ISDIR(info.st_mode):
                visit(path)
            elif stat.S_ISREG(info.st_mode):
                if len(tree) >= 2500 or size + info.st_size > LIMIT:
                    raise Problem("Choose a smaller project (up to 2,500 files and 32 MiB).")
                with path.open("rb") as source:
                    data = source.read(LIMIT - size + 1)
                size += len(data)
                if size > LIMIT:
                    raise Problem("Project exceeds 32 MiB. Choose a smaller folder.")
                tree[path.relative_to(root).as_posix()] = File(data, stat.S_IMODE(info.st_mode))
    visit(root)
    return tree


def select(tree: dict[str, File], value: str) -> str:
    key = Path(value).as_posix()
    if key not in tree:
        raise Problem(f"File missing or excluded: {value}. Use a path relative to --project.")
    return key


def materialize(tree: dict[str, File], dest: Path):
    for name, file in tree.items():
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(file.data)
        path.chmod(file.mode & 0o777)


def propose(source: File, name: str, answer: dict) -> tuple[File, str, str]:
    """Replace one exact block in the user's chosen file; the model picks no paths."""
    if not isinstance(answer, dict) or set(answer) != {"reason", "old", "new"}:
        raise Problem("Expected exactly reason, old and new.")
    if not all(isinstance(value, str) and "\0" not in value for value in answer.values()):
        raise Problem("The proposal contains invalid text.")
    reason, old, new = (answer[k].replace("\r\n", "\n") for k in ("reason", "old", "new"))
    if not reason.strip() or len(reason) > 500 or max(len(old), len(new)) > 8000:
        raise Problem("Use a short reason and one small edit.")
    text = source.text()
    at = text.find(old)
    if not old.strip() or at < 0 or text.find(old, at + 1) != -1:
        raise Problem("The old block must match exactly once, including indentation.")
    if old == new or "\r" in new or "\r" in text:
        raise Problem("No change or unsupported line endings.")
    if b"\r\n" in source.data and b"\n" in source.data.replace(b"\r\n", b""):
        raise Problem("Normalize mixed line endings first.")
    edited = text[:at] + new + text[at + len(old):]
    if not edited.strip():
        raise Problem("Refusing to empty the file.")
    data = edited.encode("utf-8")
    if b"\r\n" in source.data:
        data = data.replace(b"\n", b"\r\n")
    if source.data.startswith(codecs.BOM_UTF8):
        data = codecs.BOM_UTF8 + data
    if len(data) > 64_000:
        raise Problem("Edited file exceeds 64 KB.")
    patch = unified(name, text, edited)
    return File(data, source.mode), patch, reason.strip()


def unified(name: str, before: str, after: str) -> str:
    lines = difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile="a/" + name, tofile="b/" + name,
    )
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                   for line in lines).rstrip("\n")
