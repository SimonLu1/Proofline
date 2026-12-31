"""End-to-end tests: real subprocesses, test files, loopback HTTP and undo journal."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from proofline import sample

BASE = Path(__file__).resolve().parents[1]
WRONG, RIGHT = sample.suggestions()


class ModelHandler(BaseHTTPRequestHandler):
    def reply(self, result):
        body = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/tags":
            self.reply({"models": [{"name": "qwen2.5-coder:7b"}]})
        elif self.path == "/v1/models":
            self.reply({"data": [{"id": "local-test"}]})
        else:
            self.send_error(404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.received.append(data)
        if not self.server.answers:
            self.send_error(500, "No answer prepared")
            return
        answer = self.server.answers.pop(0)
        content = answer if isinstance(answer, str) else json.dumps(answer)
        response = {"message": {"content": content}}
        if self.path == "/api/chat":
            self.reply(response)
        elif self.path == "/v1/chat/completions":
            self.reply({"choices": [response]})
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass


class CLI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def setUp(self):
        self.http.received, self.http.answers = [], []
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.root = self.folder / "store with spaces"
        self.root.mkdir()
        sample.seed(self.root)
        self.source = self.root / "shipping.py"
        self.project = ["--project", str(self.root)]
        self.endpoint = ["--port", str(self.http.server_port)]
        self.report = self.folder / "review.html"

    def cli(self, *args, keys="", expect=0):
        proc = subprocess.run(
            [sys.executable, "-m", "proofline", *args], input=keys,
            capture_output=True, encoding="utf-8", cwd=BASE, timeout=20,
            env={**os.environ, "PROOFLINE_DATA": str(self.folder / "data"), "PYTHONIOENCODING": "utf-8"},
        )
        self.assertEqual(proc.returncode, expect, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback (most recent call last)", proc.stderr)
        return proc.stdout

    def fix(self, *options, keys="", expect=0):
        return self.cli("fix", sample.TASK, *self.project, *self.endpoint, "--file", "shipping.py",
                        "--context", "test_shipping.py", *options, "--check", "python", "-m",
                        "unittest", "-v", keys=keys, expect=expect)

    def test_offline_demo_and_report(self):
        out = self.cli("demo", "--report", str(self.report))
        self.assertIn("New failure: test_below_threshold", out)
        self.assertIn("Attempt 2  /  PASS", out)
        html = self.report.read_text(encoding="utf-8")
        self.assertIn("test_at_threshold", html)
        self.assertIn("Scripted demo", html)
        self.assertIn("test_below_threshold", html)
        self.assertEqual(html.count("<details>"), 3)
        self.assertEqual(html.count('scope="row"'), 4)
        self.cli("demo", "--report", str(self.report), expect=2)
        self.assertEqual(self.report.read_text(encoding="utf-8"), html)

    def test_retry_uses_original_and_undo_preserves_crlf_and_bom(self):
        original = b"\xef\xbb\xbf" + sample.SHIPPING.replace("\n", "\r\n").encode()
        self.source.write_bytes(original)
        (self.root / ".env").write_text("LOCAL_SECRET_X")
        self.http.answers.extend([WRONG, RIGHT])
        out = self.fix(keys="y\ny\napply\n")
        self.assertIn("New failure: test_below_threshold", out)
        self.assertEqual(self.source.read_bytes(), original.replace(b"> 5000", b">= 5000"))
        self.assertEqual(len(self.http.received), 2)
        data = self.http.received[-1]
        self.assertNotIn("LOCAL_SECRET_X", str(data))
        self.assertIn("format", data)
        body = json.loads(data["messages"][1]["content"])
        self.assertEqual(body["files"], sample.FILES)
        self.assertIn("test_below_threshold", body["previous_attempt"]["failure"])
        self.assertIn("applied", self.cli("history", *self.project))
        self.cli("undo", *self.project, keys="undo\n")
        self.assertEqual(self.source.read_bytes(), original)
        self.assertIn("undone", self.cli("history", *self.project))
        self.cli("undo", *self.project, keys="undo\n", expect=2)

    def test_user_cannot_accidentally_apply_a_failing_edit(self):
        self.http.answers.append(WRONG)
        self.fix("--attempts", "1", keys="y\napply\n", expect=1)
        self.assertEqual(self.source.read_bytes(), sample.SHIPPING.encode())

    def test_no_approval_means_no_candidate_execution(self):
        self.http.answers.append(RIGHT)
        out = self.fix(keys="", expect=1)
        self.assertIn("Stopped before running", out)
        self.assertNotIn("Attempt 1  /  PASS", out)
        self.assertEqual(self.source.read_text(), sample.SHIPPING)

    def test_approved_check_is_not_write_approval(self):
        self.http.answers.append(RIGHT)
        out = self.fix(keys="yes\nyes\n")
        self.assertIn("Cancelled", out)
        self.assertEqual(self.source.read_text(), sample.SHIPPING)

    def test_passing_baseline_does_not_call_model(self):
        self.source.write_text(sample.SHIPPING.replace("> 5000", ">= 5000"))
        self.assertIn("Already passing", self.fix())
        self.assertEqual(self.http.received, [])

    def test_undo_does_not_clobber_a_newer_edit(self):
        self.http.answers.append(RIGHT)
        self.fix(keys="y\napply\n")
        self.source.write_text("# my changes")
        self.cli("undo", *self.project, keys="undo\n", expect=2)
        self.assertEqual(self.source.read_text(), "# my changes")

    def test_malformed_and_path_bearing_results_are_not_executed(self):
        self.http.answers.extend(["this is not json", dict(RIGHT, path="../other.py")])
        out = self.fix(keys="y\napply\n", expect=1)
        self.assertEqual(out.count("Rejected before execution"), 2)
        self.assertEqual(self.source.read_text(), sample.SHIPPING)

    def test_lm_studio_discovery_chat_and_edit(self):
        studio = ["--backend", "lmstudio", "--model", "local-test"]
        self.assertIn("local-test", self.cli("doctor", *self.endpoint, *studio))
        self.http.answers.extend(["This code returns cents.", RIGHT])
        answer = self.cli("ask", "What units?", *self.project, *self.endpoint, *studio,
                          "--file", "shipping.py")
        self.assertIn("returns cents", answer)
        self.fix(*studio, keys="y\napply\n")
        self.assertIn(">= 5000", self.source.read_text())
        self.assertEqual(self.http.received[-1]["response_format"]["type"], "json_schema")

    def test_ollama_doctor_and_context_selection(self):
        self.assertIn("qwen2.5-coder:7b", self.cli("doctor", *self.endpoint))
        self.http.answers.append("Boundary bug.")
        self.cli("ask", "Why?", *self.endpoint, *self.project, "--file", "shipping.py")
        payload = json.loads(self.http.received[0]["messages"][1]["content"])
        self.assertEqual(payload["files"], {"shipping.py": sample.SHIPPING})

    def test_interactive_chat_uses_and_clears_scoped_history(self):
        self.http.answers.extend(["Cents.", "Yes.", "No history."])
        out = self.cli("chat", *self.endpoint, *self.project, "--file", "shipping.py",
                       keys="What units?\nAre you sure?\n/clear\nRemember?\n/exit\n")
        self.assertIn("Conversation cleared", out)
        turns = [json.loads(d["messages"][1]["content"]) for d in self.http.received]
        self.assertEqual(turns[1]["previous_turns"], [{"question": "What units?", "answer": "Cents."}])
        self.assertFalse(turns[2]["previous_turns"])

    def test_live_lab_command_starts_in_a_new_folder_and_does_not_overwrite(self):
        folder = self.folder / "new checkout"
        self.http.answers.append(RIGHT)
        self.cli("lab", "--ai", *self.endpoint, str(folder), keys="y\napply\n")
        self.cli("lab", "--ai", *self.endpoint, str(folder), expect=2)
        self.assertIn(">= 5000", (folder / "shipping.py").read_text())

    def test_disappearing_test_blocks_a_false_green(self):
        # A test decorator skips the boundary test after the edit, so the process exits 0.
        path = self.root / "test_shipping.py"
        path.write_text(sample.TESTS.replace(
            "    def test_at_threshold", '    @unittest.skipIf(shipping_cost(5000) == 0, "hidden")\n'
            "    def test_at_threshold"))
        self.http.answers.append(RIGHT)
        out = self.fix("--attempts", "1", keys="y\napply\n", expect=1)
        self.assertIn("Exit 0, but", out)
        self.assertEqual(self.source.read_text(), sample.SHIPPING)
