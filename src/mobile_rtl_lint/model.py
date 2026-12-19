from dataclasses import dataclass, field
from typing import Dict, List, Optional

ERROR = "error"
WARNING = "warning"
OFF = "off"
SEVERITIES = (ERROR, WARNING, OFF)


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str
    summary: str


RULES = {
    rule.id: rule
    for rule in (
        Rule("parse-error", ERROR, "A localization file can't be read"),
        Rule("missing-language", ERROR, "A strings table has no file for the target language"),
        Rule("missing-key", ERROR, "A key has no translation"),
        Rule("placeholder-mismatch", ERROR, "Format placeholders don't fit the arguments the app passes"),
        Rule("array-size", ERROR, "A string array has a different number of items"),
        Rule("plural-other", ERROR, "A plural has no 'other' form"),
        Rule("supports-rtl", ERROR, "The Android app doesn't enable RTL support"),
        Rule("plural-forms", WARNING, "A plural lacks forms the target language needs"),
        Rule("placeholder-dropped", WARNING, "A translation leaves out a value the base text shows"),
        Rule("extra-key", WARNING, "A translated key doesn't exist in the base language"),
        Rule("duplicate-key", WARNING, "A key is defined more than once"),
        Rule("empty-translation", WARNING, "A translation is empty"),
        Rule("untranslated", WARNING, "A translation is identical to the base text"),
        Rule("arabic-punctuation", WARNING, "Latin , ; ? used after Arabic text"),
        Rule("presentation-forms", WARNING, "Arabic typed with legacy presentation-form characters"),
        Rule("bidi-balance", WARNING, "Bidirectional control characters aren't closed"),
        Rule("hardcoded-text", WARNING, "User-facing text isn't localized"),
        Rule("physical-layout", WARNING, "Layout uses left/right, so it won't mirror"),
        Rule("text-alignment", WARNING, "Text is aligned to a fixed side"),
        Rule("forced-ltr", OFF, "A view is forced to left-to-right"),
        Rule("unmirrored-icon", WARNING, "A directional icon won't mirror"),
        Rule("arabic-tashkeel", OFF, "Arabic text contains diacritics"),
        Rule("arabic-digits", OFF, "Arabic text uses the wrong digit style"),
    )
}


@dataclass
class Finding:
    rule: str
    path: str
    line: int
    message: str
    subject: str = ""
    anchor: Optional[int] = None
    severity: str = ""

    @property
    def fingerprint(self):
        return "|".join((self.rule, self.path, self.subject or self.message))


@dataclass
class Entry:
    """One localized resource. Plurals are keyed by variable name, then category."""

    key: str
    path: str
    line: int
    value: Optional[str] = None
    plurals: Dict[str, Dict[str, str]] = field(default_factory=dict)
    items: Optional[List[str]] = None
    check_format: bool = True

    def texts(self):
        if self.value is not None:
            yield self.value
        for forms in self.plurals.values():
            yield from forms.values()
        yield from self.items or ()
