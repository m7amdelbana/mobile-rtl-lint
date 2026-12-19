"""Separates code, comments and string literals in Swift, Kotlin and Java."""

import re
from dataclasses import dataclass

_CHAR = re.compile(r"'(?:\\u[0-9a-fA-F]{4}|\\.|[^\\'\n])'")
_PREVIEWS = {
    "swift": re.compile(r"#Preview\b|\b(?:struct|class)\s+\w+\s*:\s*[\w\s,.]*\bPreviewProvider\b"),
    "kotlin": re.compile(r"@(?:\w*Preview\w*)\b(?=[^{}]*?\bfun\b)"),
}


@dataclass
class Literal:
    start: int
    end: int
    template: str

    @property
    def text(self):
        return self.template.replace("\0", "")


class Source:
    """`code` has the same offsets as the input, with comments and literals blanked."""

    def __init__(self, text, language):
        self.text = text
        self.language = language
        self.literals = []
        self._blank = []
        self._scan(0, None, True)
        chars = list(text)
        for start, end in self._blank:
            for index in range(start, min(end, len(chars))):
                if chars[index] != "\n":
                    chars[index] = " "
        self.code = "".join(chars)
        self._drop_previews()
        self.code_lines = self.code.split("\n")
        self._starts = [0] + [m.end() for m in re.finditer("\n", text)]

    def line(self, offset):
        low, high = 0, len(self._starts)
        while high - low > 1:
            middle = (low + high) // 2
            if self._starts[middle] <= offset:
                low = middle
            else:
                high = middle
        return low + 1

    def line_text(self, offset):
        number = self.line(offset)
        start = self._starts[number - 1]
        end = self._starts[number] if number < len(self._starts) else len(self.text)
        return self.text[start:end].strip()

    def _scan(self, i, close, top):
        text, size = self.text, len(self.text)
        opener = {")": "(", "}": "{"}.get(close)
        depth = 0
        while i < size:
            char = text[i]
            if char == "/" and text.startswith("//", i):
                end = text.find("\n", i)
                end = size if end < 0 else end
                self._blank.append((i, end))
                i = end
            elif char == "/" and text.startswith("/*", i):
                end = self._comment(i)
                self._blank.append((i, end))
                i = end
            elif char == '"':
                i = self._string(i, 0, top)
            elif char == "#" and self.language == "swift":
                hashes = 1
                while text.startswith("#", i + hashes):
                    hashes += 1
                if text.startswith('"', i + hashes):
                    i = self._string(i, hashes, top)
                else:
                    i += hashes
            elif char == "'" and self.language != "swift":
                match = _CHAR.match(text, i)
                i = match.end() if match else i + 1
                if match:
                    self._blank.append(match.span())
            elif close and char == opener:
                depth += 1
                i += 1
            elif close and char == close:
                i += 1
                if depth == 0:
                    return i
                depth -= 1
            else:
                i += 1
        return i

    def _comment(self, i):
        depth, nests = 1, self.language != "java"
        i += 2
        while i < len(self.text) and depth:
            if self.text.startswith("*/", i):
                depth -= 1
                i += 2
            elif nests and self.text.startswith("/*", i):
                depth += 1
                i += 2
            else:
                i += 1
        return i

    def _string(self, start, hashes, top):
        text, size = self.text, len(self.text)
        i = start + hashes
        multiline = text.startswith('"""', i)
        quote = '"""' if multiline else '"'
        closing = quote + "#" * hashes
        raw = self.language == "kotlin" and multiline
        escape = "\\" + "#" * hashes
        i += len(quote)
        parts = []
        while i < size:
            if text.startswith(closing, i):
                i += len(closing)
                break
            if text[i] == "\n" and not multiline:
                break
            if not raw and text.startswith(escape, i):
                i += len(escape)
                if self.language == "swift" and text.startswith("(", i):
                    i = self._scan(i + 1, ")", False)
                    parts.append("\0")
                else:
                    parts.append({"n": "\n", "t": "\t"}.get(text[i : i + 1], text[i : i + 1]))
                    i += 1
            elif self.language == "kotlin" and text.startswith("${", i):
                i = self._scan(i + 2, "}", False)
                parts.append("\0")
            elif self.language == "kotlin" and re.match(r"\$[A-Za-z_]", text[i : i + 2]):
                i = re.compile(r"\$\w+").match(text, i).end()
                parts.append("\0")
            else:
                parts.append(text[i])
                i += 1
        if top:
            self.literals.append(Literal(start, i, "".join(parts)))
            self._blank.append((start, i))
        return i

    def _drop_previews(self):
        pattern = _PREVIEWS.get(self.language)
        ranges, position = [], 0
        while pattern:
            match = pattern.search(self.code, position)
            opening = self.code.find("{", match.end()) if match else -1
            if opening < 0:
                break
            depth, end = 0, opening
            while end < len(self.code):
                depth += {"{": 1, "}": -1}.get(self.code[end], 0)
                end += 1
                if not depth:
                    break
            ranges.append((match.start(), end))
            position = end
        for start, end in ranges:
            self.code = self.code[:start] + re.sub(r"[^\n]", " ", self.code[start:end]) + self.code[end:]
        self.literals = [
            item for item in self.literals if not any(s <= item.start < e for s, e in ranges)
        ]
