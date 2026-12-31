"""Command line front end. All project paths are relative to --project."""

import argparse
import sqlite3
import sys
import tempfile
from pathlib import Path

from . import Problem, __version__, changes, report, sample
from .console import heading, say
from .model import Client, DEFAULT_MODEL, PORTS
from .workflow import context, investigate
from .workspace import snapshot


def parser():
    cli = argparse.ArgumentParser(
        prog="proofline", description="Test a proposed edit before it reaches your project.",
        epilog="Start here: python -m proofline demo --report proofline-demo.html",
    )
    cli.add_argument("--version", action="version", version=f"Proofline {__version__}")
    commands = cli.add_subparsers(dest="action", metavar="COMMAND")

    def command(name, help_text, *, project=False, model=False, output=False):
        p = commands.add_parser(name, description=help_text, help=help_text)
        if project:
            p.add_argument("--project", type=Path, default=Path.cwd(), help="project folder (default: current)")
        if model:
            p.add_argument("--backend", choices=PORTS, default="ollama")
            p.add_argument("--model", help=f"local model ID (Ollama default: {DEFAULT_MODEL})")
            p.add_argument("--port", type=int, help="local API port (default: 11434 or 1234)")
        if output:
            p.add_argument("--report", type=Path, help="write a new standalone .html report")
        return p

    command("demo", "Watch two sample edits compete against four real tests.", output=True)
    lab = command("lab", "Create a checkout lab. Add --ai to try a live repair.", model=True, output=True)
    lab.add_argument("folder", nargs="?", default=Path("checkout-lab"), type=Path)
    lab.add_argument("--ai", action="store_true", help="try the checkout task using a local model")
    command("doctor", "Check the local model server and list its models.", model=True)
    ask = command("ask", "Ask a read-only question about selected files.", project=True, model=True)
    ask.add_argument("question")
    ask.add_argument("--file", action="append", required=True, help="relative path; repeat to add context")
    chat = command("chat", "Discuss selected files with short-term memory.", project=True, model=True)
    chat.add_argument("--file", action="append", required=True, help="relative path; repeat to add context")
    fix = command("fix", "Reproduce a bug, test an edit and review it.", project=True, model=True, output=True)
    fix.add_argument("task", help="one concrete expected behavior")
    fix.add_argument("--file", required=True, help="the one source file that may change")
    fix.add_argument("--context", action="append", default=[], help="read-only file; repeat as needed")
    fix.add_argument("--attempts", type=int, default=2, choices=[1, 2, 3])
    fix.add_argument("--timeout", type=int, default=30, help="seconds per check (default: 30)")
    fix.add_argument("--check", nargs=argparse.REMAINDER, required=True,
                     help="MUST BE LAST: the command and its arguments, without a shell")
    command("history", "List the project's last 20 applied and undone fixes.", project=True)
    command("undo", "Review and restore the latest unchanged fix.", project=True)
    return cli


def discuss(client, root, names):
    files = context(snapshot(root), names)
    history = []
    say("  Reading: " + ", ".join(files))
    say("  Read-only. /reload refreshes files, /clear resets memory, /exit ends the chat.")
    while True:
        try:
            question = input("\n  You > ").strip()
        except EOFError:
            return
        if question == "/exit":
            return
        if question in {"/clear", "/reload"}:
            if question == "/reload":
                files = context(snapshot(root), names)
                say("  Files reloaded.")
            history.clear()
            say("  Conversation cleared.")
            continue
        if not question:
            continue
        answer = client.ask(question, files, history)
        say("\n  Proofline > " + answer)
        history.append({"question": question[:400], "answer": answer[:900]})
        history = history[-3:]


def dispatch(args):
    heading(args.action)
    output = getattr(args, "report", None)
    if output and (output.exists() or output.is_symlink() or output.suffix.lower() != ".html"
                   or not output.parent.is_dir()):
        raise Problem("Choose a new .html report path inside an existing folder.")
    if args.action == "lab":
        if output and not args.ai:
            raise Problem("Use --ai to create a lab report or try demo --report proofline-demo.html.")
        if args.folder.exists():
            raise Problem("That folder exists. Pick another name, e.g. lab checkout-2 --ai.")
        if args.ai and args.backend == "lmstudio" and not args.model:
            raise Problem("Choose a --model from doctor --backend lmstudio.")
        args.folder.mkdir()
        sample.seed(args.folder)
        say(f"  Created {args.folder} with shipping.py and test_shipping.py.")
        if not args.ai:
            return 0
        args.project, args.task, args.file = args.folder, sample.TASK, "shipping.py"
        args.context, args.check = ["test_shipping.py"], ["python", "-m", "unittest", "-v"]
        args.timeout, args.attempts = 30, 2
    if args.action == "demo":
        say("  Two scripted proposals. Real Python checks. No model or network needed.")
        with tempfile.TemporaryDirectory(prefix="proofline-demo-") as folder:
            root = Path(folder).resolve()
            sample.seed(root)
            record = investigate(root, sample.TASK, "shipping.py", ["test_shipping.py"],
                                 ["python", "-m", "unittest", "-v"], 20, 2)
    else:
        root = getattr(args, "project", Path.cwd()).resolve()
        if not root.is_dir():
            raise Problem("Choose an existing directory for --project.")
        if args.action in ("history", "undo"):
            (changes.history if args.action == "history" else changes.undo)(root)
            return 0
        model = args.model or (DEFAULT_MODEL if args.backend == "ollama" else "")
        client = Client(args.backend, model, args.port)
        if args.action == "doctor":
            names = client.models()
            say(f"  {args.backend} is reachable. Available models:")
            for name in names:
                say(f"  {'*' if name == model else '-'} {name}")
            if model and model not in names and model + ":latest" not in names:
                hint = f"ollama pull {model}" if args.backend == "ollama" else "load the model in LM Studio"
                raise Problem(f"Model not found. Choose --model from the list or {hint}.")
            if not names:
                raise Problem("Load a model in your local server, then try again.")
            return 0
        if not model:
            raise Problem("Use --model with an ID from doctor --backend lmstudio.")
        if args.action == "chat":
            discuss(client, root, args.file)
            return 0
        if args.action == "ask":
            files = context(snapshot(root), args.file)
            say("  Reading: " + ", ".join(files))
            say("\n" + client.ask(args.question, files))
            return 0
        if not args.check or args.timeout < 1:
            raise Problem("Use a positive timeout and end with --check python -m unittest -v.")
        if not args.task.strip():
            raise Problem("Describe the behavior you want to fix.")
        record = investigate(root, args.task, args.file, args.context, args.check, args.timeout,
                             args.attempts, client)
    if output:
        report.save(record, output)
        say(f"\n  Report: {output.resolve()}")
    return 0 if record.passed or record.before.passed else 1


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    cli = parser()
    args = cli.parse_args(argv)
    if not args.action:
        cli.print_help()
        return 0
    try:
        return dispatch(args)
    except (Problem, OSError, sqlite3.Error, ValueError) as exc:
        say(f"\n  Stopped: {exc}", "31")
        return 2
    except KeyboardInterrupt:
        say("\n  Interrupted.")
        return 130
