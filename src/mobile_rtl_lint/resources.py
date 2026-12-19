"""Readers for .strings, .stringsdict, .xcstrings and Android values XML."""

import json
import plistlib
import re

from . import xmltree
from .model import Entry


class ParseError(Exception):
    def __init__(self, message, line=1):
        super().__init__(message)
        self.line = line


def decode(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ParseError("not valid UTF-8", data[: error.start].count(b"\n") + 1)


_SKIP = re.compile(r"(?:\s+|//[^\n]*|/\*.*?\*/)+", re.S)
_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([\w.$/:-]+)', re.S)
_ESCAPE = re.compile(r"\\(?:[Uu]([0-9A-Fa-f]{4})|(.))", re.S)
_CONTROL = {"n": "\n", "t": "\t", "r": "\r"}


def unescape(text):
    def replace(match):
        if match.group(1):
            return chr(int(match.group(1), 16))
        return _CONTROL.get(match.group(2), match.group(2))

    return _ESCAPE.sub(replace, text)


def read_strings(path, data):
    if data.startswith(b"bplist"):
        return [Entry(k, path, 1, str(v)) for k, v in plistlib.loads(data).items()]
    text = decode(data)
    entries = []
    position, line, counted = 0, 1, 0

    def skip():
        nonlocal position
        match = _SKIP.match(text, position)
        if match:
            position = match.end()

    def current_line():
        nonlocal line, counted
        line += text.count("\n", counted, position)
        counted = position
        return line

    def token(expected):
        nonlocal position
        match = _TOKEN.match(text, position)
        if not match:
            raise ParseError(f"expected {expected}", current_line())
        position = match.end()
        return unescape(match.group(1)) if match.group(1) is not None else match.group(2)

    def symbol(char, after):
        nonlocal position
        if not text.startswith(char, position):
            raise ParseError(f"expected '{char}' after {after}", start_line)
        position += 1

    skip()
    while position < len(text):
        start_line = current_line()
        key = token("a key")
        skip()
        if text.startswith(";", position):
            value = key
        else:
            symbol("=", f"key \"{key}\"")
            skip()
            value = token(f"a value for \"{key}\"")
            skip()
        symbol(";", f"the value of \"{key}\"")
        entries.append(Entry(key, path, start_line, value))
        skip()
    return entries


CATEGORIES = ("zero", "one", "two", "few", "many", "other")


def read_stringsdict(path, data):
    try:
        plist = plistlib.loads(data)
    except Exception as error:
        raise ParseError(f"invalid property list: {error}", getattr(error, "lineno", 1))
    if not isinstance(plist, dict):
        raise ParseError("expected a dictionary at the top level")
    lines = {}
    if not data.startswith(b"bplist"):
        for node in xmltree.parse(data).walk():
            if node.name == "key":
                lines.setdefault(node.text, node.line)
    entries = []
    for key, body in plist.items():
        if not isinstance(body, dict):
            continue
        entry = Entry(key, path, lines.get(key, 1), body.get("NSStringLocalizedFormatKey"))
        for name, rule in body.items():
            if isinstance(rule, dict) and "NSStringFormatSpecTypeKey" in rule:
                entry.plurals[name] = {c: rule[c] for c in CATEGORIES if c in rule}
        entries.append(entry)
    return entries


def _catalog_lines(text):
    lines = {}
    for number, line in enumerate(text.split("\n"), 1):
        match = re.match(r'\s*("(?:[^"\\]|\\.)*")\s*:\s*\{', line)
        if match:
            lines.setdefault(json.loads(match.group(1)), number)
    return lines


def _catalog_forms(node):
    """Returns (value, plural forms) for a localization, ignoring units still marked new."""
    unit = node.get("stringUnit")
    if unit:
        return (None if unit.get("state") == "new" else unit.get("value")), {}
    variations = node.get("variations", {})
    if "plural" in variations:
        forms = {c: _catalog_forms(v)[0] for c, v in variations["plural"].items()}
        return None, {c: v for c, v in forms.items() if v is not None}
    for device in variations.get("device", {}).values():
        return _catalog_forms(device)
    return None, {}


def read_xcstrings(path, data):
    """Returns (source language, {language: entries}, untranslatable keys)."""
    text = decode(data)
    try:
        catalog = json.loads(text)
        source, strings = catalog["sourceLanguage"], catalog["strings"]
    except (ValueError, KeyError, TypeError) as error:
        raise ParseError(f"invalid String Catalog: {error}", getattr(error, "lineno", 1))
    lines = _catalog_lines(text)
    tables, skipped = {source: []}, set()
    for key, body in strings.items():
        if body.get("shouldTranslate") is False or not key.strip():
            skipped.add(key)
            continue
        localizations = dict(body.get("localizations", {}))
        localizations.setdefault(source, {"stringUnit": {"value": key}})
        for language, node in localizations.items():
            value, forms = _catalog_forms(node)
            entry = Entry(key, path, lines.get(key, 1), value)
            if forms:
                entry.plurals[""] = forms
            for name, substitution in node.get("substitutions", {}).items():
                entry.plurals[name] = _catalog_forms(substitution)[1]
            if value is not None or entry.plurals:
                tables.setdefault(language, []).append(entry)
    return source, tables, skipped


def read_android(path, data):
    """Returns (entries, untranslatable keys)."""
    try:
        root = xmltree.parse(data)
    except xmltree.XMLError as error:
        raise ParseError(str(error), error.line)
    entries, skipped = [], set()
    if root.name != "resources":
        return entries, skipped

    def clean(node):
        return unescape(re.sub(r"\s+", " ", node.text).strip())

    for node in root.children:
        key = node.attrs.get("name")
        if not key or node.name not in ("string", "plurals", "string-array"):
            continue
        if node.attrs.get("translatable") == "false":
            skipped.add(key)
            continue
        entry = Entry(key, path, node.line, check_format=node.attrs.get("formatted") != "false")
        items = [child for child in node.children if child.name == "item"]
        if node.name == "string":
            entry.value = clean(node)
        elif node.name == "plurals":
            entry.plurals[""] = {i.attrs.get("quantity", ""): clean(i) for i in items}
        else:
            entry.items = [clean(item) for item in items]
        entries.append(entry)
    return entries, skipped
