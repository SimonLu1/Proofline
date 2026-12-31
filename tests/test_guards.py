import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from proofline import Problem, changes, sample
from proofline.checks import Check, run
from proofline.console import clean
from proofline.report import render
from proofline.workflow import Attempt, Record, investigate
from proofline.workspace import File, propose, select, snapshot


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.root = self.folder / "shop"
        self.root.mkdir()
        sample.seed(self.root)
        self.tree = snapshot(self.root)
        self.target = "shipping.py"

    def test_broken_or_ambiguous_edits_are_rejected(self):
        for old in ("", "if subtotal_cents", "unrelated", "return 0"):
            proposal = {"reason": "change comparison", "old": old, "new": "return 0"}
            with self.subTest(old=old), self.assertRaises(Problem):
                propose(self.tree[self.target], self.target, proposal)
        with self.assertRaises(Problem):
            propose(File(b"aaa", 0o644), self.target, {"reason": "x", "old": "aa", "new": "b"})

    def test_source_and_test_drift_block_stale_writes(self):
        candidate = File(b"new content", 0o644)
        with patch.dict(os.environ, PROOFLINE_DATA=str(self.folder / "state")):
            for name in sample.FILES:
                path = self.root / name
                path.write_text("# changed by user")
                with self.assertRaisesRegex(Problem, "Project changed"):
                    changes.apply(self.root, self.tree, self.target, candidate, "task")
                self.assertEqual(path.read_text(), "# changed by user")
                path.write_bytes(self.tree[name].data)
            with changes.journal(self.root) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM changes").fetchone()[0], 0)

    def test_secret_files_and_symlinks_are_not_part_of_a_copy(self):
        for name in (".env.production", "credentials.json", ".git/config", "a/cert.pem"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_text("private")
        try:
            (self.root / "indirect.py").symlink_to(self.root / ".env.production")
            (self.root / "loop").symlink_to(self.root, target_is_directory=True)
        except OSError:  # Windows may not permit symlink creation.
            pass
        self.assertEqual(snapshot(self.root), self.tree)
        for key in ("../shop/shipping.py", str(self.root / self.target), ".env.production", "indirect.py"):
            with self.assertRaises(Problem):
                select(snapshot(self.root), key)

    def test_tests_cannot_be_targeted_directly(self):
        with self.assertRaisesRegex(Problem, "application code"):
            investigate(self.root, sample.TASK, "test_shipping.py", [], ["python"], 2, 1)

    def test_each_check_writes_only_to_its_own_working_copy(self):
        cmd = [sys.executable, "-c",
               'from pathlib import Path; p=Path("shipping.py"); '
               'assert "shipping_cost" in p.read_text(); p.write_text("changed")']
        self.assertTrue(run(self.tree, cmd, 5).passed)
        self.assertTrue(run(self.tree, cmd, 5).passed)
        self.assertEqual(snapshot(self.root), self.tree)

    def test_timeout_failed_launch_and_empty_discovery_are_not_fixes(self):
        with self.assertRaisesRegex(Problem, "exceeded"):
            run(self.tree, [sys.executable, "-c", "import time; time.sleep(5)"], 0.15)
        with self.assertRaisesRegex(Problem, "could not start"):
            run(self.tree, ["no-such-proofline-executable-unknown"], 2)
        with self.assertRaisesRegex(Problem, "zero tests"):
            run({}, ["python", "-m", "unittest", "-v"], 5)

    def test_model_and_log_content_remains_text(self):
        dangerous = '<script>alert("x")</script>\x1b[2J\u202e'
        record = Record(dangerous, self.target, "local", ["python"], Check(1, 0.5, dangerous))
        record.attempts.append(Attempt(dangerous, dangerous, Check(0, 0.4, "ok")))
        html = render(record)
        self.assertNotIn("<script", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("\x1b", clean(dangerous))
        self.assertNotIn("\u202e", clean(dangerous))
