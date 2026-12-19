import re

_VARIABLE = re.compile(r"%(?:\d+\$)?#@(\w+)@")
# Letters such as %o and %c also start ordinary words ("20%off"), so they must stand alone.
_SPECIFIER = re.compile(
    r"%(?:(\d+)\$)?[-+0#,(']*(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|h|ll|l|q|L|z|t|j)?(?:([@a-zA-Z])(?<![aAbBcCeEgGhHoOpPxX])|([a-zA-Z])(?![a-zA-Z]))"
)
_REVERSED = re.compile(r"@%|(?<![A-Za-z])[sd](?:\$\d+)?%")
_TYPES = {
    "ios": {"@": "object", "s": "C string", "S": "C string", "c": "character", "C": "character", "p": "pointer"},
    "android": {"s": "text", "S": "text", "b": "boolean", "B": "boolean", "c": "character", "C": "character"},
}
_INTEGERS = {"ios": "dDiuUxXoO", "android": "doxX"}
_FLOATS = {"ios": "fFeEgGaA", "android": "feEgGaA"}


def _kind(conversion, platform):
    if conversion in _INTEGERS[platform]:
        return "integer"
    if conversion in _FLOATS[platform]:
        return "decimal"
    return _TYPES[platform].get(conversion)


def arguments(text, platform):
    """Maps argument position to its type. Plural variables are keyed by name."""
    text = text.replace("%%", "").replace("%arg", "")
    found = {name: "plural variable" for name in _VARIABLE.findall(text)}
    following = 1
    for match in _SPECIFIER.finditer(_VARIABLE.sub("", text)):
        kind = _kind(match.group(2) or match.group(3), platform)
        if not kind:
            continue
        if match.group(1):
            position = int(match.group(1))
        else:
            position, following = following, following + 1
        found[position] = kind
    return found


def conflict(base, target, platform):
    """Describes the first argument the app can't fill correctly, or returns None."""
    for position, kind in target.items():
        label = f"argument {position}" if isinstance(position, int) else f"'{position}'"
        if position not in base:
            return f"uses {label} ({kind}), which the base text doesn't have"
        if base[position] != kind and not (platform == "android" and kind == "text"):
            return f"{label} is {kind}, but {base[position]} in the base text"
    return None


def dropped(base, target):
    for position, kind in base.items():
        if position not in target:
            label = f"argument {position}" if isinstance(position, int) else f"'{position}'"
            return f"leaves out {label} ({kind})"
    return None


def reversed_placeholder(text):
    """Finds specifiers typed backwards in RTL editors, such as @% instead of %@."""
    match = _REVERSED.search(_SPECIFIER.sub("", text.replace("%%", "")))
    return match.group() if match else None


def template(text):
    """Replaces placeholders with a marker so interpolated Swift keys can be matched."""
    return _SPECIFIER.sub("\0", text.replace("%%", "%\u200b")).replace("\u200b", "")
