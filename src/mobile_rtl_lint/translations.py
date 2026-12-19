"""Compares each target language with the base language."""

import os
import re
from collections import defaultdict

from . import arabic, placeholders, resources
from .model import Finding

PLURAL_FORMS = {
    "ar": ("zero", "one", "two", "few", "many", "other"),
    "he": ("one", "two", "other"),
    "fa": ("one", "other"),
    "ur": ("one", "other"),
}
_LETTERS = re.compile(r"[^\W\d_]")
_NUMBER_WORD = re.compile(r"(?:^|[^a-z])(?:zero|one|two|single|1|2)(?:[^a-z]|$)")
_CATEGORY_SUFFIX = re.compile(r"[._-](?:zero|one|two|few|many|other)$", re.I)
_URL = re.compile(r"^\s*(?:https?://|www\.|[\w.+-]+@[\w-]+\.)\S*\s*$")


def _language(name):
    """Normalizes lproj names and Android qualifiers such as ar-rEG or b+ar+EG."""
    if name.startswith("b+"):
        name = name[2:].replace("+", "-")
    name = re.sub(r"-r(?=[A-Z]{2}\b)", "-", name)
    return {"iw": "he"}.get(name, name)


def _matches(language, wanted):
    return language == wanted or language.startswith(wanted + "-")


class Translations:
    def __init__(self, config):
        self.config = config
        self.findings = []
        self.keys = set()
        self._apple = defaultdict(lambda: defaultdict(list))
        self._android = defaultdict(lambda: defaultdict(list))
        self._android_skipped = defaultdict(set)
        self._broken = set()

    def add(self, path, read):
        folder, filename = os.path.split(path)
        stem, extension = os.path.splitext(filename)
        group = name = None
        try:
            if extension == ".xcstrings":
                source, tables, skipped = resources.read_xcstrings(path, read())
                self.keys |= skipped
                group = self._apple[path]
                for language, entries in tables.items():
                    group["base" if language == source else _language(language)] += entries
            elif extension in (".strings", ".stringsdict"):
                parent, lproj = os.path.split(folder)
                if not lproj.endswith(".lproj"):
                    return
                reader = resources.read_strings if extension == ".strings" else resources.read_stringsdict
                language = _language(lproj[: -len(".lproj")])
                group, name = self._apple[os.path.join(parent, stem)], language
                group[name] += reader(path, read())
            elif extension == ".xml":
                parent, values = os.path.split(folder)
                qualifier = values[len("values") :].lstrip("-")
                if stem.lower() == "donottranslate":
                    return
                group, name = self._android[parent], _language(qualifier) or "base"
                entries, skipped = resources.read_android(path, read())
                group[name] += entries
                self._android_skipped[_module(parent)] |= skipped
        except resources.ParseError as error:
            self._broken.add((id(group), name))
            self.findings.append(Finding("parse-error", path, error.line, str(error), str(error)))

    def run(self):
        for group in self._apple.values():
            base = group.get("base") or group.get(self.config.base) or group.get("Base")
            self._check(group, base, "ios")
        modules = defaultdict(lambda: defaultdict(set))
        for resource_dir, group in self._android.items():
            for language, entries in group.items():
                modules[_module(resource_dir)][language] |= {entry.key for entry in entries}
        everywhere = set().union(*(m.get("base", set()) for m in modules.values()))
        for resource_dir, group in self._android.items():
            module = _module(resource_dir)
            self._check(
                group,
                group.get("base"),
                "android",
                translated=modules[module],
                known=everywhere,
                skipped=self._android_skipped[module],
            )
        return self.findings

    def _report(self, rule, entry, message):
        self.findings.append(Finding(rule, entry.path, entry.line, f"'{entry.key}' {message}", entry.key))

    def _check(self, group, base, platform, translated=None, known=(), skipped=()):
        for language, entries in group.items():
            if language == "base" or language in (self.config.base, "Base"):
                self.keys |= {entry.key for entry in entries}
            if language == "base" or any(
                _matches(language, wanted) for wanted in [self.config.base, "Base", *self.config.targets]
            ):
                self._check_file(entries)
        broken = {name for key, name in self._broken if key == id(group)}
        if not base or broken & {"base", self.config.base, "Base"}:
            return
        base_by_key = {}
        for entry in sorted(base, key=lambda item: bool(item.plurals)):
            if not self.config.ignores_key(entry.key):
                base_by_key[entry.key] = entry
        families = {_CATEGORY_SUFFIX.sub("", key) for key in base_by_key if _CATEGORY_SUFFIX.search(key)}
        for wanted in self.config.targets:
            regional = [name for name in group if name != "base" and _matches(name, wanted)]
            target = [entry for name in regional for entry in group[name]]
            exists = bool(regional if platform == "ios" else target)
            if not broken & set(regional):
                self._check_missing(wanted, base_by_key, target, exists, platform, translated)
            for entry in target:
                if self.config.ignores_key(entry.key) or entry.key in skipped:
                    continue
                source = base_by_key.get(entry.key)
                if source:
                    self._compare(source, entry, platform)
                elif entry.key not in known and _CATEGORY_SUFFIX.sub("", entry.key) not in families:
                    self._report("extra-key", entry, f"exists in '{wanted}' but not in the base language")
                self._check_plurals(entry, wanted)

    def _check_file(self, entries):
        seen = {}
        for entry in entries:
            if self.config.ignores_key(entry.key):
                continue
            identity = (entry.path, entry.key)
            if identity in seen:
                first = seen[identity]
                same = list(first.texts()) == list(entry.texts())
                detail = "" if same else " with a different value"
                self._report("duplicate-key", entry, f"is already defined on line {first.line}{detail}")
            seen[identity] = entry
            for text in entry.texts():
                problem = arabic.bidi_problem(text)
                if problem:
                    self._report("bidi-balance", entry, problem)
                    break
            if any(arabic.ARABIC.search(text) for text in entry.texts()):
                self.findings += arabic.check(entry, self.config)
            elif any("\uFE70" <= char <= "\uFEFC" for text in entry.texts() for char in text):
                self.findings += arabic.check(entry, self.config)

    def _check_missing(self, language, base, target, exists, platform, translated):
        present = {entry.key for entry in target}
        for name, keys in (translated or {}).items():
            if name != "base" and _matches(name, language):
                present |= keys
        missing = [
            entry
            for key, entry in base.items()
            if key not in present and not (platform == "android" and _needs_no_translation(entry))
        ]
        if missing and not exists:
            first = missing[0]
            count = f"{len(missing)} string{'s' if len(missing) > 1 else ''}"
            self.findings.append(
                Finding("missing-language", first.path, 1, f"no '{language}' version of this table ({count})", language)
            )
            return
        for entry in missing:
            self._report("missing-key", entry, f"has no '{language}' translation")

    def _compare(self, base, target, platform):
        if target.items is not None and base.items is not None:
            if len(target.items) != len(base.items):
                self._report(
                    "array-size", target, f"has {len(target.items)} items; the base language has {len(base.items)}"
                )
            return
        if target.value is not None and base.value:
            if not target.value.strip():
                self._report("empty-translation", target, "is empty")
                return
            if target.value == base.value and _is_phrase(base.value):
                self._report("untranslated", target, "is the same as the base text")
        if base.check_format and target.check_format:
            for rule, problem in _format_problems(base, target, platform):
                self._report(rule, target, problem)
                break

    def _check_plurals(self, entry, language):
        for name, forms in entry.plurals.items():
            label = f"variable '{name}' " if name else ""
            if "other" not in forms:
                self._report("plural-other", entry, f"{label}has no 'other' form")
            missing = [c for c in PLURAL_FORMS.get(language, ()) if c not in forms and c != "other"]
            if missing:
                self._report("plural-forms", entry, f"{label}is missing plural forms: {', '.join(missing)}")


def _module(resource_dir):
    return re.split(r"(?:^|/)src/", resource_dir.replace(os.sep, "/"))[0]


def _needs_no_translation(entry):
    return all(
        not _LETTERS.search(placeholders.template(text)) or _URL.match(text) or text.startswith("@") for text in entry.texts()
    )


def _is_phrase(text):
    words = re.findall(r"[A-Za-z]{2,}", re.sub(r"%[\d$.]*\w+|https?://\S+|\S+@\S+", "", text))
    return len(words) > 1 and not arabic.ARABIC.search(text)


def _format_problems(base, target, platform):
    """Yields (rule, message), most serious first."""

    def parse(text):
        return placeholders.arguments(text, platform)

    def check(expected, text, label="", may_omit=False):
        found = parse(text)
        problem = placeholders.conflict(expected, found, platform)
        if problem:
            yield "placeholder-mismatch", label + problem
            return
        problem = placeholders.dropped(expected, found)
        if problem:
            typo = placeholders.reversed_placeholder(text)
            if typo:
                yield "placeholder-mismatch", f"{label}has a placeholder typed backwards: '{typo}'"
            elif not may_omit:
                yield "placeholder-dropped", label + problem

    def check_forms(expected, forms, label=""):
        for category, text in forms.items():
            may_omit = category in ("zero", "one", "two")
            yield from check(expected, text, f"{label}form '{category}' ", may_omit)

    if set(base.plurals) - {""} or set(target.plurals) - {""}:
        if set(base.plurals) == set(target.plurals) and base.value and target.value:
            yield from check(parse(base.value), target.value)
        for name in sorted(set(base.plurals) & set(target.plurals) - {""}):
            if "other" in base.plurals[name]:
                expected = parse(base.plurals[name]["other"])
                yield from check_forms(expected, target.plurals[name], f"variable '{name}' ")
        return
    text = base.plurals[""].get("other") if "" in base.plurals else base.value
    if text is None:
        return
    if "" in target.plurals:
        yield from check_forms(parse(text), target.plurals[""])
    elif target.value is not None:
        yield from check(parse(text), target.value, may_omit=_names_a_number(base.key))


def _names_a_number(key):
    return bool(_NUMBER_WORD.search(re.sub(r"(?<=[a-z])(?=[A-Z])", "_", key).lower()))
