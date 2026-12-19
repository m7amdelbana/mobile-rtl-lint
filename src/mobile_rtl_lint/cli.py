import argparse
import json
import os
import sys

from . import __version__, config as configuration, report
from .engine import Project, subtract_baseline
from .model import ERROR, OFF, RULES


def _parser():
    parser = argparse.ArgumentParser(
        prog="mobile-rtl-lint",
        description="Find Arabic localization and right-to-left layout problems in iOS and Android projects.",
    )
    parser.add_argument("path", nargs="?", default=".", help="project folder (default: current folder)")
    parser.add_argument("--config", help=f"config file (default: {configuration.FILENAME} in the project)")
    parser.add_argument("--format", choices=("text", "json", "github", "sarif"), default="text")
    parser.add_argument("--only", metavar="RULES", help="run only these rules, separated by commas")
    parser.add_argument("--fail-on", choices=("error", "warning", "never"), default="error")
    parser.add_argument("--baseline", metavar="FILE", help="hide the problems recorded in this file")
    parser.add_argument("--write-baseline", metavar="FILE", help="record current problems and exit")
    parser.add_argument("--list-rules", action="store_true", help="show every rule and exit")
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def _load_config(arguments):
    path = arguments.config or os.path.join(arguments.path, configuration.FILENAME)
    config = configuration.load(path) if arguments.config or os.path.exists(path) else configuration.Config()
    if arguments.only:
        wanted = {rule.strip() for rule in arguments.only.split(",") if rule.strip()}
        for rule in wanted:
            configuration.check_rule(rule)
        for rule in RULES:
            if rule not in wanted:
                config.rules[rule] = OFF
            elif config.severity(rule) == OFF:
                config.rules[rule] = "warning"
    return config


def _load_baseline(path):
    try:
        with open(path, encoding="utf-8") as handle:
            accepted = json.load(handle)["findings"]
        if not isinstance(accepted, list) or not all(isinstance(item, str) for item in accepted):
            raise ValueError("not a baseline file")
        return accepted
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise configuration.ConfigError(f"{path}: {error}")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    arguments = _parser().parse_args(argv)
    if arguments.list_rules:
        for rule in RULES.values():
            print(f"{rule.id:<22}{rule.severity:<9}{rule.summary}")
        return 0
    if not os.path.isdir(arguments.path):
        print(f"mobile-rtl-lint: '{arguments.path}' is not a folder", file=sys.stderr)
        return 2
    try:
        config = _load_config(arguments)
        accepted = _load_baseline(arguments.baseline) if arguments.baseline else []
    except configuration.ConfigError as error:
        print(f"mobile-rtl-lint: {error}", file=sys.stderr)
        return 2

    project = Project(arguments.path, config)
    try:
        findings = project.run()
    except OSError as error:
        print(f"mobile-rtl-lint: {error}", file=sys.stderr)
        return 2
    if arguments.write_baseline:
        try:
            with open(arguments.write_baseline, "w", encoding="utf-8") as handle:
                json.dump({"findings": sorted(f.fingerprint for f in findings)}, handle, ensure_ascii=False, indent=1)
                handle.write("\n")
        except OSError as error:
            print(f"mobile-rtl-lint: {error}", file=sys.stderr)
            return 2
        print(f"Recorded {len(findings)} problems in {arguments.write_baseline}.")
        return 0
    findings = subtract_baseline(findings, accepted)
    _print(findings, project.scanned, arguments)
    if arguments.fail_on == "never":
        return 0
    return int(any(f.severity == ERROR or arguments.fail_on == "warning" for f in findings))


def _print(findings, scanned, arguments):
    relative = os.path.relpath(arguments.path).replace(os.sep, "/")
    prefix = "" if relative == "." else relative + "/"
    if arguments.format == "json":
        print(report.as_json(findings, scanned))
    elif arguments.format == "sarif":
        print(report.sarif(findings, scanned, prefix))
    elif arguments.format == "github":
        print(report.github(findings, scanned, prefix))
        target = os.environ.get("GITHUB_STEP_SUMMARY")
        if target:
            with open(target, "a", encoding="utf-8") as handle:
                handle.write(report.markdown(findings, scanned))
    else:
        print(report.text(findings, scanned, sys.stdout.isatty() and "NO_COLOR" not in os.environ))
