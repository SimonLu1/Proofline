"""Local undo journal. Only an approved, passing change enters this log."""

import hashlib
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import Problem
from .console import ask_exact, say, show_diff
from .workspace import File, snapshot, unified


def digest(data: bytes):
    return hashlib.sha256(data).hexdigest()


@contextmanager
def journal(root: Path):
    directory = Path(os.environ.get("PROOFLINE_DATA") or Path.home() / ".proofline").resolve()
    if directory.is_relative_to(root):
        raise Problem("Set PROOFLINE_DATA to a folder outside the project.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(directory / "changes.sqlite")
    db.row_factory = sqlite3.Row
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS changes (
            id INTEGER PRIMARY KEY, project TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
            name TEXT, task TEXT, original BLOB, edited_hash TEXT, undone INTEGER DEFAULT 0
        )""")
        with db:
            yield db
    finally:
        db.close()


def replace(root, tree, name, result: File):
    # Stale results are discarded even when someone changed a different test file.
    if name not in tree or snapshot(root) != tree:
        raise Problem("Project changed since review. Nothing written. Run the check again.")
    path = root / name
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(result.data)
        except BaseException:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.chmod(result.mode & 0o777)
        if path.resolve() != path or path.read_bytes() != tree[name].data:
            raise Problem("Target changed since review. Nothing written.")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def apply(root, tree, name, result, task):
    # Persist recovery bytes before touching the target.
    with journal(root) as db:
        row = db.execute(
            "INSERT INTO changes(project,name,task,original,edited_hash) VALUES (?,?,?,?,?)",
            (str(root), name, task, tree[name].data, digest(result.data)),
        ).lastrowid
        db.commit()
        try:
            replace(root, tree, name, result)
        except (Problem, OSError):
            db.execute("DELETE FROM changes WHERE id=?", (row,))
            db.commit()
            raise


def history(root):
    with journal(root) as db:
        rows = db.execute(
            "SELECT id,created,undone,name,task FROM changes WHERE project=? ORDER BY id DESC LIMIT 20",
            (str(root),),
        ).fetchall()
    if not rows:
        say("  No applied changes here yet.")
    for row in rows:
        status = "undone" if row["undone"] else "applied"
        say(f"  #{row['id']}  {row['created']} UTC  {status}  {row['name']}  /  {row['task']}")


def undo(root):
    with journal(root) as db:
        row = db.execute(
            "SELECT * FROM changes WHERE project=? AND undone=0 ORDER BY id DESC LIMIT 1",
            (str(root),),
        ).fetchone()
        if not row:
            raise Problem("No applied change to undo here.")
        name = row["name"]
        tree = snapshot(root)
        if name not in tree or digest(tree[name].data) != row["edited_hash"]:
            raise Problem("File changed after the fix. Undo stopped to protect your edits.")
        current = tree[name]
        original = File(row["original"], current.mode)
        say(f"  Restore {name} from change #{row['id']}:")
        show_diff(unified(name, current.text(), original.text()))
        ask_exact("undo", "Restore these bytes?")
        replace(root, tree, name, original)
        db.execute("UPDATE changes SET undone=1 WHERE id=?", (row["id"],))
        say(f"  Restored {name}.", "32")
