import json
from collections import Counter
from itertools import groupby
from urllib.parse import quote

from . import __version__
from .model import ERROR, RULES, WARNING


def _count(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


def summary(findings, scanned):
    counts = Counter(finding.severity for finding in findings)
    if not findings:
        return f"No problems in {_count(scanned, 'file')}."
    return f"{_count(counts[ERROR], 'error')}, {_count(counts[WARNING], 'warning')} in {_count(scanned, 'file')} checked."


def text(findings, scanned, color=False):
    def paint(code, value):
        return f"\033[{code}m{value}\033[0m" if color else value

    lines = []
    for path, group in groupby(findings, key=lambda finding: finding.path):
        lines.append(paint("1", path))
        for finding in group:
            severity = paint("31" if finding.severity == ERROR else "33", f"{finding.severity:<7}")
            lines.append(f"  {finding.line:>5}  {severity}  {finding.message}  {paint('2', finding.rule)}")
        lines.append("")
    return "\n".join(lines + [summary(findings, scanned)])


def as_json(findings, scanned):
    rows = [
        {"rule": f.rule, "severity": f.severity, "path": f.path, "line": f.line, "message": f.message}
        for f in findings
    ]
    return json.dumps({"filesChecked": scanned, "findings": rows}, ensure_ascii=False, indent=2)


def github(findings, scanned, prefix=""):
    def escape(value, prop=False):
        value = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        return value.replace(":", "%3A").replace(",", "%2C") if prop else value

    lines = [
        f"::{f.severity} file={escape(prefix + f.path, True)},line={f.line},title={f.rule}::{escape(f.message)}"
        for f in sorted(findings, key=lambda f: f.severity != ERROR)
    ]
    return "\n".join(lines + [summary(findings, scanned)])


def markdown(findings, scanned):
    lines = ["### mobile-rtl-lint", "", summary(findings, scanned)]
    if findings:
        lines += ["", "| Rule | Count | Meaning |", "| --- | ---: | --- |"]
        for rule, count in Counter(f.rule for f in findings).most_common():
            lines.append(f"| `{rule}` | {count} | {RULES[rule].summary} |")
    return "\n".join(lines) + "\n"


def sarif(findings, scanned, prefix=""):
    used = sorted({finding.rule for finding in findings})
    driver = {
        "name": "mobile-rtl-lint",
        "version": __version__,
        "rules": [{"id": rule, "shortDescription": {"text": RULES[rule].summary}} for rule in used],
    }
    results = [
        {
            "ruleId": f.rule,
            "level": f.severity,
            "message": {"text": f.message},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": quote(prefix + f.path)},
                        "region": {"startLine": f.line},
                    }
                }
            ],
        }
        for f in findings
    ]
    document = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{"tool": {"driver": driver}, "results": results}],
    }
    return json.dumps(document, ensure_ascii=False, indent=2)
