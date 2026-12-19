import json
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from typing import Dict, List

from .model import RULES, SEVERITIES

FILENAME = ".rtl-lint.json"
DIGIT_STYLES = ("western", "arabic-indic")


class ConfigError(Exception):
    pass


@dataclass
class Config:
    base: str = "en"
    targets: List[str] = field(default_factory=lambda: ["ar"])
    exclude: List[str] = field(default_factory=list)
    ignore_keys: List[str] = field(default_factory=list)
    digits: str = "western"
    rules: Dict[str, str] = field(default_factory=dict)

    def severity(self, rule):
        return self.rules.get(rule, RULES[rule].severity)

    def ignores_key(self, key):
        return any(fnmatchcase(key, pattern) for pattern in self.ignore_keys)


_FIELDS = {
    "base": ("base", str),
    "targets": ("targets", list),
    "exclude": ("exclude", list),
    "ignoreKeys": ("ignore_keys", list),
    "digits": ("digits", str),
    "rules": ("rules", dict),
}


def load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        raise ConfigError(f"{path}: {error}")
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a JSON object")
    config = Config()
    for name, value in data.items():
        if name == "$schema":
            continue
        if name not in _FIELDS:
            raise ConfigError(f"{path}: unknown option '{name}' (use {', '.join(_FIELDS)})")
        attribute, kind = _FIELDS[name]
        if not isinstance(value, kind):
            raise ConfigError(f"{path}: '{name}' must be a {kind.__name__}")
        if kind is list and not all(isinstance(item, str) for item in value):
            raise ConfigError(f"{path}: '{name}' must contain only strings")
        setattr(config, attribute, value)
    for rule, severity in config.rules.items():
        check_rule(rule)
        if severity not in SEVERITIES:
            raise ConfigError(f"{path}: rule '{rule}' must be one of {', '.join(SEVERITIES)}")
    if config.digits not in DIGIT_STYLES:
        raise ConfigError(f"{path}: 'digits' must be one of {', '.join(DIGIT_STYLES)}")
    return config


def check_rule(rule):
    if rule not in RULES:
        raise ConfigError(f"unknown rule '{rule}' (run with --list-rules)")
