"""Finds RTL problems and unlocalized text in code, layouts and icons."""

import json
import os
import re

from . import placeholders, xmltree
from .lexer import Source
from .model import Finding

_WORD = re.compile(r"[^\W\d_]{2,}")
_NOT_TEXT = re.compile(r"^\s*(?:https?://\S+|www\.\S+|\S+@\S+\.\S+)\s*$")

_SWIFT_PATTERNS = (
    ("physical-layout", re.compile(r"\.(left|right)Anchor\b"), "use {0}Anchor instead of {1}Anchor"),
    ("physical-layout", re.compile(r"\battribute:\s*\.(left|right)(?:Margin)?\b"), "use .{0} instead of .{1}"),
    ("physical-layout", re.compile(r"(?:\bmake|\.snp)\.(left|right)(?:Margin)?\b(?!\.(?:left|right)\b)"), "use {0} instead of {1}"),
    (
        "text-alignment",
        re.compile(r"\b(?:textAlignment|contentHorizontalAlignment)\s*=\s*\.(left|right)\b"),
        "alignment is fixed to .{1}; use .natural for text or .{0} for controls",
    ),
    (
        "forced-ltr",
        re.compile(r"semanticContentAttribute\s*=\s*\.forceLeftToRight|layoutDirection,\s*\.leftToRight"),
        "this view never mirrors; ignore this rule here if that's intended",
    ),
)
_KOTLIN_PATTERNS = (
    ("text-alignment", re.compile(r"\bTextAlign\.(Left|Right)\b"), "use TextAlign.{0} instead of TextAlign.{1}"),
    ("physical-layout", re.compile(r"\bGravity\.(LEFT|RIGHT)\b"), "use Gravity.{0} instead of Gravity.{1}"),
    ("physical-layout", re.compile(r"\bAbsoluteAlignment\.\w*(Left|Right)\b"), "use Alignment with {0} instead of {1}"),
    ("physical-layout", re.compile(r"\.absolutePadding\("), "use padding(start, end) instead of absolutePadding"),
    ("physical-layout", re.compile(r"\bArrangement\.Absolute\.(Left|Right)\b"), "use Arrangement.{0}"),
    (
        "unmirrored-icon",
        re.compile(
            r"\bIcons\.(?:Default|Filled|Outlined|Rounded|Sharp|TwoTone)\."
            r"(?:ArrowBack|ArrowForward|KeyboardArrowLeft|KeyboardArrowRight|NavigateNext|NavigateBefore)\b"
        ),
        "use the Icons.AutoMirrored version",
    ),
)
_LOGICAL = {"left": "leading", "right": "trailing", "Left": "Start", "Right": "End", "LEFT": "START", "RIGHT": "END"}

_SWIFTUI_TEXT = re.compile(
    r"(?:\b(?:Text|Button|Label|TextField|SecureField|Toggle|Picker|Section|Link|NavigationLink|Menu|Stepper"
    r"|DatePicker|ProgressView|GroupBox|DisclosureGroup)"
    r"|\.(?:navigationTitle|navigationBarTitle|accessibilityLabel|accessibilityHint|alert|confirmationDialog))"
    r"\(\s*$"
)
_UIKIT_TEXT = re.compile(
    r"(?:\.(?:text|title|placeholder|message|prompt|accessibilityLabel|accessibilityHint)\s*=\s*"
    r"|\.setTitle\(\s*|\bUIAlert(?:Controller|Action)\(\s*title:\s*|\bUIAlertController\([^()]*message:\s*)$"
)
_ANDROID_TEXT = re.compile(
    r"(?:\bText\(\s*(?:text\s*=\s*)?|,\s*text\s*=\s*|\.(?:text|hint|title)\s*=\s*|\bcontentDescription\s*=\s*"
    r"|\.(?:setText|setHint|setTitle|setMessage|setPositiveButton|setNegativeButton|setContentDescription)\(\s*"
    r"|\bToast\.makeText\([^,()]*,\s*)$"
)
_SYMBOL = re.compile(
    r"(chevron|arrow|arrowtriangle|arrowshape)\.(left|right)((?:\.(?:2|circle|square|fill|to\.line))*)"
)
_HANDLED = re.compile(r"flipsForRightToLeft|imageFlippedForRightToLeft|isRTL|isArabic|rightToLeft", re.I)
_DIRECTION_CHECK = re.compile(r"isRTL|isArabic|isRightToLeft|rightToLeft|LayoutDirection\.(?:Rtl|Ltr)", re.I)


def check_code(path, text, language, known_templates):
    source = Source(text, language)
    patterns = _SWIFT_PATTERNS if language == "swift" else _KOTLIN_PATTERNS
    seen = set()
    for rule, pattern, message in patterns:
        for match in pattern.finditer(source.code):
            line = source.line(match.start())
            if (rule, line) in seen:
                continue
            seen.add((rule, line))
            if rule in ("physical-layout", "text-alignment") and _is_harmless(source, match.start(), line):
                continue
            side = match.group(1) if pattern.groups else ""
            yield Finding(
                rule, path, line, message.format(_LOGICAL.get(side, ""), side), source.line_text(match.start())
            )
    for literal in source.literals:
        line = source.line(literal.start)
        if language == "swift":
            symbol = _SYMBOL.fullmatch(literal.template)
            if symbol and not _HANDLED.search(source.code[max(0, literal.start - 120) : literal.end + 300]):
                side = {"left": "backward", "right": "forward"}[symbol.group(2)]
                better = f"{symbol.group(1)}.{side}{symbol.group(3)}"
                message = f"SF Symbol '{literal.text}' doesn't mirror; use '{better}'"
                yield Finding("unmirrored-icon", path, line, message, literal.text)
        if _is_hardcoded(source, literal, known_templates):
            shown = re.sub(r"\s+", " ", literal.template.replace("\0", "…")).strip()
            shown = shown if len(shown) <= 50 else shown[:49] + "…"
            yield Finding("hardcoded-text", path, line, f'"{shown}" isn\'t localized', shown)


def _is_harmless(source, offset, line):
    """True inside a direction check, or when the opposite side is set the same way nearby."""
    if _DIRECTION_CHECK.search(source.code[max(0, offset - 250) : offset]):
        return True

    def normalized(text):
        return re.sub(r"[\s,;-]|\.isActive=true", "", text)

    lines = source.code_lines
    current = lines[line - 1]
    opposite = normalized(re.sub("left|right|Left|Right", lambda m: _SWAP[m.group()], current))
    if opposite == normalized(current):
        return False
    return any(normalized(other) == opposite for other in lines[max(0, line - 11) : line + 10])


def _is_hardcoded(source, literal, known_templates):
    if not _WORD.search(literal.text) or _NOT_TEXT.match(literal.text):
        return False
    if source.code[literal.end : literal.end + 40].lstrip().startswith("."):
        return False
    before = source.code[max(0, literal.start - 200) : literal.start]
    if source.language != "swift":
        return bool(_ANDROID_TEXT.search(before))
    if _SWIFTUI_TEXT.search(before):
        return literal.template not in known_templates
    return bool(_UIKIT_TEXT.search(before))


def key_templates(keys):
    return {placeholders.template(key) for key in keys}


_PHYSICAL_ATTRIBUTE = re.compile(
    r"(?:android:(?:layout_margin(?:Left|Right)|padding(?:Left|Right)|drawable(?:Left|Right)"
    r"|layout_alignParent(?:Left|Right)|layout_to(?:Left|Right)Of|layout_align(?:Left|Right))"
    r"|app:(?:layout_constraint(?:Left|Right)_to(?:Left|Right)Of|layout_goneMargin(?:Left|Right)"
    r"|drawable(?:Left|Right)Compat))"
)
_TEXT_ATTRIBUTES = ("android:text", "android:hint", "android:title", "android:contentDescription", "app:title")
_SWAP = {"Left": "Right", "Right": "Left", "left": "right", "right": "left"}


def _logical(name):
    return name.replace("Left", "Start").replace("Right", "End")


def _physical(attributes):
    """Yields left/right attributes that have no start/end twin and no equal opposite side."""
    for name, value in attributes.items():
        if not _PHYSICAL_ATTRIBUTE.fullmatch(name) or _logical(name) in attributes:
            continue
        if attributes.get(re.sub("Left|Right", lambda m: _SWAP[m.group()], name)) != value:
            yield name


def _attribute_line(lines, start, name):
    for number in range(start, min(start + 60, len(lines) + 1)):
        if re.search(rf"(?<![\w:]){re.escape(name)}\s*=", lines[number - 1]):
            return number
    return start


def _with_ignores(node, inherited=frozenset()):
    """Yields every element with the Android Lint checks ignored on it or on a parent."""
    ignored = inherited | {name.strip() for name in node.attrs.get("tools:ignore", "").split(",")}
    yield node, ignored
    for child in node.children:
        yield from _with_ignores(child, ignored)


def check_android_xml(path, data):
    try:
        root = xmltree.parse(data)
    except xmltree.XMLError:
        return
    lines = data.decode("utf-8", "replace").split("\n")
    folder = os.path.basename(os.path.dirname(path))

    def report(rule, node, name, message, subject):
        return Finding(rule, path, _attribute_line(lines, node.line, name), message, subject, node.line)

    if folder.startswith("values"):
        for style in (node for node in root.walk() if node.name == "style"):
            items = {child.attrs.get("name", ""): child for child in style.children}
            for name in _physical({key: child.text.strip() for key, child in items.items()}):
                subject = f"{style.attrs.get('name')} {name}"
                yield Finding("physical-layout", path, items[name].line, f"use {_logical(name)} instead of {name}", subject)
        return

    for node, ignored in _with_ignores(root):
        identity = node.attrs.get("android:id", node.name)
        if not ignored & {"RtlHardcoded", "all"}:
            for name in _physical(node.attrs):
                yield report(
                    "physical-layout", node, name, f"use {_logical(name)} instead of {name}", f"{identity} {name}"
                )
            for name in ("android:gravity", "android:layout_gravity"):
                sides = {"left", "right"} & set(node.attrs.get(name, "").split("|"))
                if len(sides) == 1:
                    side = sides.pop()
                    better = {"left": "start", "right": "end"}[side]
                    yield report(
                        "physical-layout", node, name, f'use {name}="{better}" instead of "{side}"', f"{identity} {name}"
                    )
        if not ignored & {"HardcodedText", "all"}:
            for name in _TEXT_ATTRIBUTES:
                value = node.attrs.get(name, "")
                if value[:1] not in ("@", "?") and _WORD.search(value) and not _NOT_TEXT.match(value):
                    yield report("hardcoded-text", node, name, f'{name} "{value}" isn\'t localized', value)


def check_manifest(path, data):
    try:
        root = xmltree.parse(data)
    except xmltree.XMLError:
        return
    launches = any(
        node.attrs.get("android:name") == "android.intent.category.LAUNCHER" for node in root.walk()
    )
    for node in root.children:
        if node.name == "application" and launches and node.attrs.get("android:supportsRtl", "false") == "false":
            yield Finding(
                "supports-rtl", path, node.line, 'add android:supportsRtl="true", or layouts never mirror', "application"
            )


def check_interface_builder(path, data):
    try:
        root = xmltree.parse(data)
    except xmltree.XMLError:
        return
    symmetric = _symmetric_constraints(root)
    for node in root.walk():
        identity = node.attrs.get("id", node.name)
        if node.name == "constraint" and identity not in symmetric:
            for name in ("firstAttribute", "secondAttribute"):
                side = re.fullmatch(r"(left|right)(?:Margin)?", node.attrs.get(name, ""))
                if side:
                    better = _LOGICAL[side.group(1)]
                    message = f"constraint uses {side.group(1)}; use {better}"
                    yield Finding("physical-layout", path, node.line, message, identity)
                    break
        if node.attrs.get("textAlignment") in ("left", "right"):
            message = f"text is aligned {node.attrs['textAlignment']}; use natural"
            yield Finding("text-alignment", path, node.line, message, identity)
        if node.attrs.get("semanticContentAttribute") == "forceLeftToRight":
            message = "this view never mirrors; ignore this rule here if that's intended"
            yield Finding("forced-ltr", path, node.line, message, identity)


def _symmetric_constraints(root):
    """Finds left/right pairs that pin the same two views by the same amount."""
    pinned = {}
    for view in root.walk():
        for group in (child for child in view.children if child.name == "constraints"):
            for item in group.children:
                first, second = item.attrs.get("firstAttribute"), item.attrs.get("secondAttribute")
                if first != second or first not in ("left", "right"):
                    continue
                owner = view.attrs.get("id")
                views = frozenset((item.attrs.get("firstItem", owner), item.attrs.get("secondItem", owner)))
                pinned.setdefault((views, item.attrs.get("constant", "0")), {})[first] = item.attrs.get("id")
    return {identity for sides in pinned.values() if len(sides) == 2 for identity in sides.values()}


_ARABIC_WORDS = {"ar", "arabic", "rtl"}


def names_with_arabic_version(names):
    """Returns icons such as back_arrow that come with a back_arrow_ar twin."""
    matches = (re.fullmatch(r"(.+)[_-](?:ar|arabic|rtl)", name, re.I) for name in names)
    return {match.group(1) for match in matches if match}


def is_directional_icon(name):
    words = {word.lower() for word in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", name)}
    if words & {"up", "down", "top", "bottom", "expand", "dropdown", "undo", "redo", "play"}:
        return False
    if words & _ARABIC_WORDS:
        return False
    pointing = words & {"left", "right", "start", "end", "next", "previous"}
    return bool(words & {"back", "forward"} or (pointing and words & {"arrow", "chevron"}))


def check_vector(path, data, mirrored_names):
    name = os.path.splitext(os.path.basename(path))[0]
    if not is_directional_icon(name) or name in mirrored_names:
        return
    try:
        root = xmltree.parse(data)
    except xmltree.XMLError:
        return
    if root.name == "vector" and root.attrs.get("android:autoMirrored") != "true":
        yield Finding("unmirrored-icon", path, root.line, f'{name} needs android:autoMirrored="true"', name)


def check_imageset(path, data, mirrored_names):
    name = os.path.basename(os.path.dirname(path))[: -len(".imageset")]
    if not is_directional_icon(name) or name in mirrored_names:
        return
    try:
        images = json.loads(data).get("images", [])
    except (ValueError, AttributeError):
        return
    if images and not any("language-direction" in image for image in images):
        message = f"image '{name}' doesn't mirror; set its Direction in the asset catalog"
        yield Finding("unmirrored-icon", path, 1, message, name)
