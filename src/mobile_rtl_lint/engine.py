import os
import re
from collections import Counter
from fnmatch import fnmatchcase

from . import source_checks
from .model import OFF
from .translations import Translations

_SKIPPED_DIRS = {
    "Pods", "Carthage", "DerivedData", "SourcePackages", "build", "node_modules", "vendor", "androidTest", "test",
}
_SKIPPED_SUFFIXES = (".bundle", ".framework", ".xcframework", "Tests")
_LANGUAGES = {".swift": "swift", ".kt": "kotlin", ".java": "java"}
_IGNORE = re.compile(r"rtl-lint:ignore(-next-line|-file)?(?![\w-])[ \t]*([a-z][a-z-]*(?:[ \t]*,[ \t]*[a-z][a-z-]*)*)?")


def _files(root, config):
    def stop(error):
        raise error

    for folder, folders, names in os.walk(root, onerror=stop):
        relative = os.path.relpath(folder, root)
        prefix = "" if relative == "." else relative.replace(os.sep, "/") + "/"
        folders[:] = sorted(
            name
            for name in folders
            if not name.startswith(".")
            and name not in _SKIPPED_DIRS
            and not name.endswith(_SKIPPED_SUFFIXES)
            and not _excluded(prefix + name, config)
        )
        for name in sorted(names):
            if not _excluded(prefix + name, config) and os.path.isfile(os.path.join(folder, name)):
                yield prefix + name


def _excluded(path, config):
    """Patterns without a slash match a file or folder name at any depth."""
    name = path.rsplit("/", 1)[-1]
    patterns = (pattern.rstrip("/") for pattern in config.exclude)
    return any(fnmatchcase(path if "/" in pattern else name, pattern) for pattern in patterns)


class Project:
    def __init__(self, root, config):
        self.root = root
        self.config = config
        self.scanned = 0

    def _read(self, path):
        with open(os.path.join(self.root, path), "rb") as handle:
            return handle.read()

    def run(self):
        files = list(_files(self.root, self.config))
        translations = Translations(self.config)
        for path in files:
            if path.endswith((".strings", ".stringsdict", ".xcstrings")) or _is_values(path):
                self.scanned += 1
                translations.add(path, lambda path=path: self._read(path))
        findings = translations.run()
        templates = source_checks.key_templates(translations.keys)
        mirrored = {
            os.path.splitext(os.path.basename(path))[0]
            for path in files
            if re.search(r"/drawable[^/]*-ldrtl[^/]*/", "/" + path)
        }
        icons = {
            os.path.splitext(os.path.basename(path))[0]
            if path.endswith(".xml")
            else os.path.basename(os.path.dirname(path))[: -len(".imageset")]
            for path in files
            if path.endswith(".imageset/Contents.json") or re.search(r"/drawable[^/]*/[^/]+\.xml$", "/" + path)
        }
        mirrored |= source_checks.names_with_arabic_version(icons)
        for path in files:
            findings += self._check_source(path, templates, mirrored)
        return self._finish(findings)

    def _check_source(self, path, templates, mirrored):
        folder, name = os.path.split("/" + path)
        kind = os.path.basename(folder)
        extension = os.path.splitext(name)[1]
        if extension in _LANGUAGES:
            text = self._read(path).decode("utf-8", "replace")
            checks = source_checks.check_code(path, text, _LANGUAGES[extension], templates)
        elif name == "AndroidManifest.xml":
            checks = source_checks.check_manifest(path, self._read(path)) if kind == "main" else ()
        elif extension == ".xml" and re.match(r"(?:layout|menu|values)(?:-|$)", kind) and "/res/" in folder + "/":
            checks = source_checks.check_android_xml(path, self._read(path))
        elif extension == ".xml" and re.match(r"drawable(?:-|$)", kind):
            checks = source_checks.check_vector(path, self._read(path), mirrored)
        elif extension in (".storyboard", ".xib"):
            checks = source_checks.check_interface_builder(path, self._read(path))
        elif name == "Contents.json" and kind.endswith(".imageset"):
            checks = source_checks.check_imageset(path, self._read(path), mirrored)
        else:
            return []
        self.scanned += 1
        return list(checks)

    def _finish(self, findings):
        kept, ignores = [], {}
        for finding in findings:
            finding.severity = self.config.severity(finding.rule)
            if finding.severity == OFF:
                continue
            if finding.path not in ignores:
                ignores[finding.path] = _read_ignores(self._read(finding.path))
            if not _is_ignored(finding, ignores[finding.path]):
                kept.append(finding)
        return sorted(kept, key=lambda f: (f.path, f.line, f.rule, f.message))


def _is_values(path):
    parts = path.split("/")
    return path.endswith(".xml") and len(parts) > 1 and bool(re.match(r"values(?:-|$)", parts[-2]))


def _read_ignores(data):
    """Maps a line number (0 for the whole file) to ignored rules; an empty set means all."""
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
    ignores = {}
    if b"rtl-lint" not in data and encoding == "utf-8":
        return ignores
    for number, line in enumerate(data.decode(encoding, "replace").split("\n"), 1):
        for scope, rules in _IGNORE.findall(line):
            target = {"-file": 0, "-next-line": number + 1}.get(scope, number)
            ignores.setdefault(target, []).append({rule.strip() for rule in rules.split(",") if rule.strip()})
    return ignores


def _is_ignored(finding, ignores):
    return any(
        not rules or finding.rule in rules
        for line in {0, finding.line, finding.anchor}
        for rules in ignores.get(line, ())
    )


def subtract_baseline(findings, accepted):
    remaining = Counter(accepted)
    fresh = []
    for finding in findings:
        if remaining[finding.fingerprint] > 0:
            remaining[finding.fingerprint] -= 1
        else:
            fresh.append(finding)
    return fresh
