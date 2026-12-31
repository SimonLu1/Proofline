"""Standalone, escaped HTML evidence. This file contains no client-side scripts."""

import os
from html import escape
from pathlib import Path

from . import Problem
from .console import clean
from .workflow import Record

STYLE = """
:root{--ink:#132f35;--dim:#4e686c;--paper:#fafbf8;--line:#d7e1dd;--yes:#006749;--no:#a23429}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);
font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;overflow-wrap:anywhere}
main{max-width:980px;padding:0 32px;margin:auto}header,footer,.row,.brand,.tags,.verdict{display:flex;
align-items:center;gap:14px;flex-wrap:wrap}header,footer,.row{justify-content:space-between}
header{border-bottom:1px solid var(--line);padding:26px 0}.brand{font-size:20px;font-weight:730;
letter-spacing:-.7px;gap:9px}.mark{display:inline-grid;place-items:center;border-radius:9px;width:32px;
height:32px;background:var(--ink);color:#a9f4c7;font:700 22px monospace}
time,small,.desc,footer{color:var(--dim);font-size:14px}.hero{padding:42px 0 26px}
.label{color:var(--dim);text-transform:uppercase;letter-spacing:1.5px;font:700 12px/1.5 ui-monospace,
Consolas,monospace}.hero>.label{color:#047054}h1{font-size:clamp(34px,6vw,58px);
letter-spacing:-.055em;line-height:1.05;margin:14px 0}p{margin:8px 0 0}.goal{font-size:20px}
.tags{margin-top:18px;gap:8px}.tags code{font-size:13px;padding:4px 9px;border-radius:6px;
background:#e8efec;white-space:pre-wrap}.verdict{display:grid;
grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}
.cell,article{background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px}
.cell{display:grid;gap:5px}.cell strong{font-size:23px;letter-spacing:-.6px}
.good{color:var(--yes)}.bad{color:var(--no)}.soft{color:var(--dim)}
h2{font-size:23px;letter-spacing:-.7px;margin:36px 0 12px}h3{margin:0;font-size:17px}
article{margin-bottom:14px;padding:22px}.badge{display:inline-block;border-radius:30px;padding:4px 12px;
font-size:13px;font-weight:650}.badge.good{background:#daf6e8}.badge.bad{background:#ffebe8}
.badge.soft{background:#e8efec}.diff,pre{border-radius:9px;overflow:auto;margin:16px 0 0;
font:14px/1.65 ui-monospace,SFMono-Regular,Consolas,monospace}.diff{background:#f4f7f5;
border:1px solid #e4e9e7}.diff div{padding:0 14px;white-space:pre-wrap;min-height:22px;
tab-size:4}.diff .del{background:#ffe7e3;color:#802818}.diff .add{background:#d5f4e2;color:#005232}
.diff .meta{font-size:12px;color:var(--dim)}.diff .range{background:#e5eef8;color:#385779}
.diff{padding:10px 0}pre{white-space:pre-wrap;color:#e0f1ed;background:#142e35;padding:18px}
.results{background:white;border-radius:12px;border:1px solid var(--line);overflow:auto;margin-top:20px}
table{width:100%;border-collapse:collapse;font-size:14px}td,th{text-align:center;padding:11px}
td{border-top:1px solid var(--line);font-weight:600}thead{color:var(--dim);background:#eff4f1}
th:first-child{text-align:left;padding-left:18px}tbody th{border-top:1px solid var(--line);
font:14px ui-monospace,Consolas,monospace;line-height:1.5}
summary{cursor:pointer;font-size:14px;color:#135f53;font-weight:630;padding:5px 0}
summary:focus-visible{outline:2px solid var(--yes);outline-offset:3px}
details{margin-top:12px}footer{border-top:1px solid var(--line);margin:32px 0;padding:20px 0}
@media(max-width:600px){main{padding:0 16px}.hero{padding:30px 0 22px}
article,.cell{padding:15px}.diff,pre{font-size:12px}.goal{font-size:17px}.verdict{gap:8px}
td,th,tbody th{font-size:12px;padding:7px}th:first-child{padding-left:9px}
.verdict .cell{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap}
.cell strong{font-size:18px}.cell small{font-size:12px}}
@media print{article,.cell{break-inside:avoid}body{background:white}main{padding:0}}
"""


def e(text):
    return escape(clean(text))


def diff_view(patch):
    rows = []
    for i, line in enumerate(patch.split("\n")):
        style = "meta" if i < 2 else {"+": "add", "-": "del", "@": "range"}.get(line[:1], "")
        rows.append(f'<div class="{style}">{e(line)}</div>')
    return '<div class="diff">' + "".join(rows) + "</div>" if patch else ""


def details(result):
    return (f"<details><summary>Check output &nbsp;·&nbsp; exit {result.code}"
            f" &nbsp;·&nbsp; {result.seconds:.2f}s</summary><pre>{e(result.log)}</pre></details>")


def verdict(result):
    if result is None:
        return "soft", "Not run", "No check executed"
    return ("good" if result.passed else "bad",
            "Passed" if result.passed else "Failed", f"Exit {result.code} · {result.seconds:.2f}s")


def card(label, result, blocked=False):
    css, status, info = verdict(result)
    if blocked:
        css, status = "bad", "Blocked"
    return (f'<div class="cell"><span class="label">{label}</span>'
            f'<strong class="{css}">{status}</strong><small>{info}</small></div>')


def matrix(record):
    """Show exactly where a regression appeared, without needing to expand logs."""
    checks = [record.before] + [a.check for a in record.attempts]
    outcomes = [check.tests if check else {} for check in checks]
    names = list(dict.fromkeys(name for result in outcomes for name in result))
    if not names:
        return ""
    columns = "<th>Baseline</th>" + "".join(f"<th>Try {i}</th>" for i in range(1, len(checks)))
    rows = []
    for name in names:
        short = name.split(" (")[0]
        display = name if sum(s.split(" (")[0] == short for s in names) > 1 else short
        cells = []
        for mapping in outcomes:
            result = mapping.get(name, "—")
            color = {"ok": "good", "FAIL": "bad", "ERROR": "bad"}.get(result, "soft")
            label = {"ok": "Pass", "FAIL": "Fail", "ERROR": "Error"}.get(result, result)
            cells.append(f'<td class="{color}">{e(label)}</td>')
        rows.append(f'<tr><th scope="row" title="{e(name)}">{e(display)}</th>{"".join(cells)}</tr>')
    return (f'<div class="results"><table aria-label="Test results"><thead><tr><th>Test</th>'
            f'{columns}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def render(record: Record):
    if record.before.passed:
        title = "The original check passed."
    elif record.passed:
        title = "From failing to passing."
    else:
        title = "No passing fix yet."
    cards = [card("Baseline", record.before)]
    steps = []
    for i, attempt in enumerate(record.attempts, 1):
        cards.append(card(f"Attempt {i:02d}", attempt.check, attempt.blocked))
        css, status, _ = verdict(attempt.check)
        badge = {"Failed": "Rejected", "Passed": "Check passed"}.get(status, status)
        if attempt.blocked:
            css, badge = "bad", "Blocked"
        warning = f'<p class="bad">{e(attempt.blocked)}</p>' if attempt.blocked else ""
        log = details(attempt.check) if attempt.check else ""
        steps.append(f"""<article><div class="row"><h3>Attempt {i:02d}</h3>
        <span class="badge {css}">{badge}</span></div><p>{e(attempt.reason)}</p>
        {warning}{diff_view(attempt.diff)}{log}</article>""")
    label = "Applied to project" if record.applied else "No project files changed"
    tags = "".join(f"<code>{e(t)}</code>" for t in
                   [record.target, " ".join(record.command), record.engine])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Proofline · {e(record.target)} · Check report</title><style>{STYLE}</style></head>
<body><main>
<header><div class="brand"><span class="mark" aria-hidden="true">&gt;_</span>Proofline</div>
<time>{e(record.created)}</time></header>
<section class="hero"><div class="label">Check report &nbsp; / &nbsp; {label}</div>
<h1>{title}</h1><p class="goal">{e(record.task)}</p>
<div class="tags">{tags}</div></section>
<section aria-label="Results" class="verdict">{''.join(cards)}</section>
{matrix(record)}
<h2>What changed</h2>
<article><h3>Baseline</h3><p class="desc">Original files, before any proposed edit.</p>
{details(record.before)}</article>
{''.join(steps)}
<footer>Each attempt starts from the same original files.
A pass covers only the command shown above.</footer>
</main></body></html>"""


def save(record: Record, output: Path):
    if output.suffix.lower() != ".html":
        raise Problem("Use a new .html file for --report.")
    try:
        with open(output, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as file:
            file.write(render(record))
    except FileExistsError as exc:
        raise Problem(f"Report already exists: {output}. Choose a new name.") from exc
