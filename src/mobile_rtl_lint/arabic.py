import re

from .model import Finding

ARABIC = re.compile(r"[\u0621-\u064A\u0671-\u06D3]")
_PUNCTUATION = re.compile(r"[\u0621-\u0652\u0671-\u06D3][ ]?([,;?])(?=\s|$|[\u0621-\u064A])")
_TASHKEEL = re.compile(r"[\u064B-\u0652\u0670]")
_PRESENTATION = re.compile(r"[\uFB50-\uFD3D\uFD50-\uFDEF\uFE70-\uFEFC]")
_BETTER = {",": "،", ";": "؛", "?": "؟"}
_DIGITS = {
    "western": (re.compile(r"[٠-٩۰-۹]"), "Western digits (0-9)"),
    "arabic-indic": (re.compile(r"[0-9]"), "Arabic-Indic digits (٠-٩)"),
}
_FORMAT = re.compile(r"%[-+0#,.\d$]*[a-zA-Z@]*|https?://\S+")


def check(entry, config):
    def report(rule, message):
        return Finding(rule, entry.path, entry.line, f"'{entry.key}' {message}", entry.key)

    seen = set()
    for text in entry.texts():
        for rule, message in _problems(text, config):
            if rule not in seen:
                seen.add(rule)
                yield report(rule, message)


def _problems(text, config):
    match = _PUNCTUATION.search(text)
    if match:
        mark = match.group(1)
        yield "arabic-punctuation", f"uses '{mark}' after Arabic text; use '{_BETTER[mark]}'"
    if _PRESENTATION.search(text):
        yield "presentation-forms", (
            "contains presentation-form characters, which break search and screen readers; "
            "retype it with normal Arabic letters"
        )
    if _TASHKEEL.search(text):
        yield "arabic-tashkeel", "contains tashkeel"
    pattern, wanted = _DIGITS[config.digits]
    if pattern.search(_FORMAT.sub("", text)):
        yield "arabic-digits", f"should use {wanted}"


def bidi_problem(text):
    embeds = isolates = 0
    for char in text:
        if char in "\u202A\u202B\u202D\u202E":
            embeds += 1
        elif char in "\u2066\u2067\u2068":
            isolates += 1
        elif char == "\u202C":
            embeds -= 1
        elif char == "\u2069":
            isolates -= 1
        if embeds < 0 or isolates < 0:
            return "closes a bidi control character that was never opened"
    if embeds or isolates:
        return "opens a bidi control character and never closes it"
    return None
