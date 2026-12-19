from xml.parsers import expat


class XMLError(Exception):
    def __init__(self, message, line):
        super().__init__(message)
        self.line = line


class Node:
    """An XML element that remembers its source line and keeps raw prefixed names."""

    __slots__ = ("name", "attrs", "line", "content")

    def __init__(self, name, attrs, line):
        self.name = name
        self.attrs = attrs
        self.line = line
        self.content = []

    @property
    def children(self):
        return [part for part in self.content if isinstance(part, Node)]

    @property
    def text(self):
        return "".join(p.text if isinstance(p, Node) else p for p in self.content)

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


def parse(data):
    parser = expat.ParserCreate()
    parser.buffer_text = True
    root = Node("", {}, 1)
    stack = [root]

    def start(name, attrs):
        node = Node(name, attrs, parser.CurrentLineNumber)
        stack[-1].content.append(node)
        stack.append(node)

    parser.StartElementHandler = start
    parser.EndElementHandler = lambda name: stack.pop()
    parser.CharacterDataHandler = lambda text: stack[-1].content.append(text)
    try:
        parser.Parse(data, True)
    except expat.ExpatError as error:
        raise XMLError(expat.ErrorString(error.code), error.lineno)
    except (LookupError, ValueError) as error:
        raise XMLError(str(error), 1)
    return root.children[0]
