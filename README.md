# Proofline

**A local coding assistant that tests a fix before it touches your source file.**

[**Download ZIP**](https://github.com/SimonLu1/Proofline/archive/refs/heads/main.zip) · [Releases](https://github.com/SimonLu1/Proofline/releases) · [Build walkthrough](BUILD.md) · [MIT license](LICENSE)

**Quick start:** Extract the ZIP, open a terminal in the folder containing this README, and run `py -m proofline demo` on Windows or `python3 -m proofline demo` on macOS and Linux. Requires Python 3.11 or newer. No model download is needed for the demo.

A checkout charges $5.99 to ship a $50 order. Changing the cutoff to $49.98 makes that order ship for free. It also gives free shipping to the wrong customer. Proofline reruns the original tests in a fresh copy for every proposal, flags new failures and shows which cases changed.

| Checkout case | Original | First edit | Second edit |
| --- | --- | --- | --- |
| $49.99 pays $5.99 | Pass | **Fail** | Pass |
| $50.00 ships free | **Fail** | Pass | Pass |
| $50.01 ships free | Pass | Pass | Pass |
| Negative cart is rejected | Pass | Pass | Pass |

Run the example, inspect the report, then try the same task with a local language model. No API key or Python packages are required for the demo.

## 1. Get the demo running

Install [Python 3.11 or newer](https://www.python.org/downloads/) if you need it. In VS Code, choose **File → Open Folder** and select the extracted folder that contains this README, `proofline` and `tests`. Open **Terminal → New Terminal**.

```powershell
py --version
py -m proofline demo --report proofline-demo.html
```

On macOS or Linux use `python3` instead of `py`. If Windows recognizes `python` but not `py`, use `python`. Run commands here, not inside the inner `proofline` package or the Python `>>>` prompt.

The baseline fails, the first proposal introduces a new failure, and the second passes. **The two edits in demo mode are scripted.** The copies, Python tests, diffs and report are real. The demo discards the copies. Open `proofline-demo.html` in a browser and expand **Check output** to see the evidence. Use a new filename for another report or omit `--report`.

## 2. Connect a model and try a real fix

Install and open [Ollama for Windows](https://ollama.com/download/windows). Reopen the VS Code terminal after installation. The first command downloads the model; the others check your local server and create a small practice project.

```powershell
ollama pull qwen2.5-coder:7b
py -m proofline doctor
py -m proofline lab --ai --report proofline-live.html
```

Read the diff. Lines beginning with `-` are removed and `+` are added. Enter `y` to run code you trust in a new copy. If the check passes, enter the exact word `apply` to save the edit to `checkout-lab/shipping.py`. Pressing Enter declines. A real model may take more than one try or propose no usable fix.

Prefer a smaller model? Pull `qwen2.5-coder:3b` and add `--model qwen2.5-coder:3b` to each model command. Prefer [LM Studio](https://lmstudio.ai/docs/developer/openai-compat/structured-output)? Start its local server, load a model that supports structured JSON, run `py -m proofline doctor --backend lmstudio`, then add `--backend lmstudio --model "YOUR_MODEL_ID"` using the ID it lists. The default ports are 11434 and 1234 respectively; override with `--port`.

## 3. Learn from the change

```powershell
py -m proofline chat --project checkout-lab --file shipping.py --file test_shipping.py
```

Try “Which test distinguishes `>` from `>=` here?” and then “What nearby value would you add?” The chat keeps excerpts of the last three turns in memory. `/clear` resets them; `/reload` rereads the files and resets the conversation. Type `/exit` to leave. For one question, use `ask "Why does the threshold matter?"` instead of `chat`.

If you applied a fix, inspect its history and try restoring the original:

```powershell
py -m proofline history --project checkout-lab
py -m proofline undo --project checkout-lab
```

Review the reverse diff and type `undo`. If you edited the file after accepting a fix, Proofline stops instead of overwriting your work.

## 4. Try another project

`lab` creates a folder once. To work on a folder that already exists, use `fix`. The example below works on the original checkout lab after undo. Change the project, file paths, expected behavior and command to fit your own code.

```powershell
py -m proofline fix "Orders of 5000 cents or more ship for free" --project checkout-lab --file shipping.py --context test_shipping.py --report proofline-retry.html --check python -m unittest -v
```

- `--project` points to the folder **where the check normally runs**. Paths for `--file` and `--context` are relative to it. Quote paths with spaces.
- `--file` selects one source file. Repeat `--context` for read-only examples or tests. The model supplies one exact old/new snippet, never a path or command.
- `--check` **must come last**. Everything after it is passed to a process without a shell. Use a relative test path or module; an absolute path to original code defeats the comparison. `py`, `python` and `python3` at the start use the interpreter running Proofline. Use a suitable environment if the project has dependencies.
- `--attempts 1` through `--attempts 3` control the number of proposals (default 2). `--timeout 30` sets seconds per test run. An already passing baseline costs no model call.
- `--report` writes a new HTML file relative to your terminal's working directory. Prefer a path outside the project being tested. You can omit it.
- `py -m proofline --help` lists commands. `py -m proofline fix --help` lists repair options. Optional: `py -m pip install -e .` makes a `proofline` command available in that Python environment.

## What a passing result means

The selected command exited successfully in a copied project. With ordinary English `unittest -v` logs, Proofline also compares individual test names and blocks a green exit when a previously active test it can see disappears, is skipped, or still fails. For other test formats, it generally relies on exit codes. A pass is evidence about this check only. Rerun the full project suite before committing.

All attempts start with the same snapshot. A source or test change before approval invalidates the result. The original bytes are saved before the replacement. The local undo journal uses SQLite at `~/.proofline/changes.sqlite`; set `PROOFLINE_DATA` to a folder outside your project to relocate it. It contains tasks and original files, including undone ones. The last 20 entries for the current path appear in `history`. Deleting that database removes all undo history.

**Trust boundary.** Temporary folders isolate normal project writes, not the OS. A check and any approved code run with your permissions, environment and network access. Only use trusted projects and commands. Read each diff before running it. The client contacts only `127.0.0.1`, but your chosen model server determines where inference happens. Requests include chosen files, the task and relevant check output. Logs, source and reports can contain private data; inspect them before sharing.

**Scope.** Intended for small projects: up to 2,500 included files, 32 MiB total, and 12,000 characters of selected UTF-8 context. The copied tree excludes symlinks, common dependency/build folders, Git metadata and common secret filenames (see `workspace.py` for the exact rules). It doesn't evaluate `.gitignore` or detect all secrets. Test paths are blocked as edit targets by common naming conventions, not a full language analysis. Logs keep the last 12 KB. A project that requires excluded files, a service, compiled output or Git metadata may need a smaller self-contained test.

## Develop and test

```powershell
py -m unittest discover -s tests -v
```

Integration tests launch the CLI, run Python checks and simulate both HTTP APIs on loopback. They don't require downloaded models or measure a model's accuracy. The GitHub Actions workflow runs the tests on Windows and Ubuntu. For a guided tour and a hands-on exercise, see [BUILD.md](BUILD.md).

**Inspiration:** [bmap02/Cortex](https://github.com/bmap02/Cortex) inspired the local terminal workflow. Proofline is an independent Python implementation focused on comparing proposed fixes. See the official [Ollama chat API](https://docs.ollama.com/api/chat) and [structured output guide](https://docs.ollama.com/capabilities/structured-outputs) for the model protocol.
