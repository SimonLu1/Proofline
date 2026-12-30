# Build Proofline step by step

Use the project as a worked example. You can follow the first five steps with Python alone. Run these commands from the directory containing `README.md`. Windows examples use `py`; substitute `python3` on macOS or Linux.

## 1. Reproduce the bug by hand

```powershell
py -m proofline lab practice
py -m unittest discover -s practice -v
```

Open `practice/shipping.py` in VS Code. Predict the result of `shipping_cost(5000)` before reading the failure. The business rule says **at least** $50, but the function tests **more than** $50. Amounts are cents, so no floating-point conversion is needed.

Change `> 5000` to `> 4998`. Run the test command again. The failure moved from an order of $50 to an order of $49.99. Now try `>= 5000`. All four should pass. The original fixture is in `proofline/sample.py`, so you can always make a fresh lab with another folder name.

**Lesson:** an unchanged failure count can hide a new bug. This is why the report compares individual tests.

## 2. Trace a complete run

```powershell
py -m proofline demo --report proofline-walkthrough.html
```

Open the HTML file, expand the first failed attempt, and compare it with the baseline. Then open `proofline/__main__.py`. Python enters `main()` in `cli.py`, which parses `demo` and passes a temporary folder to `investigate()` in `workflow.py`.

To see the variables change in real time, run Python's built-in debugger in the VS Code terminal:

```powershell
py -m pdb -m proofline demo
```

At the `(Pdb)` prompt enter `b proofline/workflow.py:75`, then `c`. This stops at `before = run(...)` in this version. Type `n` to run the baseline. Try `p before.code` and `p before.tests`. Use `c` to continue or `q` to quit.

## 3. Rebuild the smallest useful piece

Create a scratch file named `inspect_run.py` next to the README. This only makes a temporary copy and runs the baseline. No model is involved.

```python
from pathlib import Path
from proofline.workspace import snapshot
from proofline.checks import run

tree = snapshot(Path("practice").resolve())
result = run(tree, ["python", "-m", "unittest", "-v"], timeout=10)
print(result.code)
for name, status in result.tests.items():
    print(f"{status:5} {name}")
```

Run `py inspect_run.py`. If you fixed the practice code in step 1, the exit code is zero. Restore the original `> 5000` condition and run it again to see the failure. Read `checks.py` to find where the command, working directory, time limit and log size are set.

## 4. Test your own candidate in memory

Keep the original, broken `> 5000` in `practice/shipping.py`. Append this to `inspect_run.py`:

```python
from proofline.workspace import propose
from proofline.checks import transitions

proposal = {
    "reason": "Include the exact threshold.",
    "old": "if subtotal_cents > 5000:",
    "new": "if subtotal_cents >= 5000:",
}
edited, diff, reason = propose(tree["shipping.py"], "shipping.py", proposal)
print(reason)
print(diff)
candidate = {**tree, "shipping.py": edited}
after = run(candidate, ["python", "-m", "unittest", "-v"], timeout=10)
fixed, broken, missing = transitions(result, after)
print("exit", after.code, "fixed", fixed, "broken", broken, "missing", missing)
```

Run it again. Check `practice/shipping.py` in the editor. The command tests a replacement in a copy; the source on disk should still be broken. Change `new` to the wrong example from step 1. Predict which names appear in `fixed` and `broken`.

**Design choice:** a model could emit an entire shell command, but then a reviewer has to reason about everything it does. Here, the only accepted proposal is a reason plus the old and new text. `workspace.propose` refuses ambiguous matches. You supply the target and command.

## 5. Add a feature of your own

Try a real edge case: the current checkout function accepts `True` because Python treats a Boolean as an integer. Decide that only integer cents are valid. Add this method inside `ShippingTests` in `practice/test_shipping.py`:

```python
    def test_rejects_non_integer_amounts(self):
        for value in (True, 4999.5, "5000"):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    shipping_cost(value)
```

Restore the correct `>= 5000` condition and run the practice tests. Make the new test pass with a small type check **before** the negative-subtotal branch. Keep negative integers raising `ValueError`. If stuck, check `type(subtotal_cents) is not int`. Run all five tests. You now have a second behavior you can explain and demonstrate. To reuse it in new labs, update both fixture strings and the demo expectations together, or keep your own example in a separate directory.

## 6. Replace the handwritten proposal with a local model

Follow step 2 in [README.md](README.md) to install a model and run `py -m proofline lab --ai`. In `model.py`, inspect `Client.suggest`. It sends your task, selected files, failing output and the last rejection to a local chat endpoint. The JSON response must have the same three fields you wrote by hand. `workflow.py` runs the same validator for the scripted and live versions.

A good experiment: generate a second lab and change only the model or prompt. Compare both reports. Record which edits passed on the first try, how often the parser rejected them and what the models missed. Use actual counts; the scripted demo measures the verifier, not model quality.

## 7. Check rollback and the report

Read `changes.py` for the guarded replacement and SQLite backup. Read `report.py` for the mapping from a run record to the comparison table and expandable check logs. Then run the regression suite:

```powershell
py -m unittest discover -s tests -v
```

In `tests/test_cli.py`, the simulated server is deliberate. Known answers let you verify that a second try really uses the original code and the first failure. In `tests/test_guards.py`, review what happens if someone edits the project during review. Before adding a new model provider, write a failing test for its request and response format.

## 8. Create a separate GitHub repo when you're ready

Create an empty GitHub repository named `Proofline` under your account. Don't add a starter README. Open a terminal at **this project's root**, outside your personal website repository. Confirm you see `proofline`, `tests` and `README.md`. Review the file list before committing; the commands below include only the project files.

```powershell
git init -b main
git add .gitattributes .gitignore .github proofline tests README.md BUILD.md pyproject.toml
git status
git commit -m "Build a local assistant that checks fixes against the original test suite"
git remote add origin https://github.com/SimonLu1/Proofline.git
git push -u origin main
```

If you used a different repository name or account, substitute its HTTPS URL. Don't publish reports from private projects. The GitHub Actions workflow will run the regression tests without requiring a live model.

**A short demo for an interview:** show the failing $50 case, explain why the first edit breaks $49.99, then open the passing diff. Show a change you personally added and the test that made it necessary. Be clear about which parts were scripted, where you used AI, and what you verified yourself.
