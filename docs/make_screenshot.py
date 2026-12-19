"""Draws docs/demo.svg from the real output for examples/demo."""

import os
import sys
from html import escape
from itertools import groupby

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from mobile_rtl_lint import report  # noqa: E402
from mobile_rtl_lint.config import Config  # noqa: E402
from mobile_rtl_lint.engine import Project  # noqa: E402

COLORS = {"error": "#ff7b72", "warning": "#e3b341"}
WIDTH, LINE, TOP = 980, 22, 62


def draw():
    project = Project(os.path.join(ROOT, "examples/demo"), Config())
    findings = project.run()
    y = TOP
    rows = [f'<text x="24" y="{y}" fill="#7ee787">$ mobile-rtl-lint examples/demo</text>']
    y += LINE
    for path, group in groupby(findings, key=lambda finding: finding.path):
        y += 12
        rows.append(f'<text x="24" y="{y}" fill="#f0f6fc" font-weight="bold">{escape(path)}</text>')
        y += LINE
        for item in group:
            rows.append(
                f'<text y="{y}"><tspan x="64" text-anchor="end" fill="#8b949e">{item.line}</tspan>'
                f'<tspan x="80" fill="{COLORS[item.severity]}">{item.severity}</tspan>'
                f'<tspan x="156" fill="#c9d1d9">{escape(item.message)}</tspan></text>'
                f'<text x="{WIDTH - 24}" y="{y}" text-anchor="end" fill="#8b949e">{item.rule}</text>'
            )
            y += LINE
    y += 12
    summary = report.summary(findings, project.scanned)
    rows.append(f'<text x="24" y="{y}" fill="#f0f6fc">{escape(summary)}</text>')
    height = y + 24
    dots = "".join(
        f'<circle cx="{24 + 20 * i}" cy="22" r="6" fill="{c}"/>' for i, c in enumerate(("#ff5f57", "#febc2e", "#28c840"))
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" '
        'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="13">'
        f"<title>mobile-rtl-lint output: {escape(summary)}</title>"
        f'<rect width="{WIDTH}" height="{height}" rx="10" fill="#0d1117"/>{dots}{"".join(rows)}</svg>\n'
    )


if __name__ == "__main__":
    with open(os.path.join(ROOT, "docs/demo.svg"), "w", encoding="utf-8") as handle:
        handle.write(draw())
