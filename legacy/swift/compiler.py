"""Lower Sprig forests to Swift and map its byte offsets back to structural paths."""
from bisect import bisect_right
from dataclasses import dataclass
import re

from common import form
from declarations import DECL_HEADS, Declarations
from expressions import Expressions
from ir import Fault, parse


@dataclass(frozen=True)
class Location:
    file: str
    line: int
    column: int
    path: str


class SourceError(Exception):
    def __init__(self, location, message):
        super().__init__(message)
        self.location = location


# User strings are already escaped and all identifiers are validated. These control
# characters are reserved for the intermediate emitter and never reach Swift.
MARK = re.compile("\x01(\\d+|/)\x02")


class SourceMap:
    def __init__(self):
        self.rows = {}

    def add(self, row, col, location):
        columns, origins = self.rows.setdefault(row, ([], []))
        columns.append(col)
        origins.append(location)

    def lookup(self, row, col):
        if row not in self.rows:
            return None
        columns, origins = self.rows[row]
        return origins[max(0, bisect_right(columns, col) - 1)]


def unmark(text, origins):
    mapping, stack, parts = SourceMap(), [], []
    offset, row, col = 0, 1, 1
    for mark in MARK.finditer(text):
        chunk = text[offset:mark.start()]
        parts.append(chunk)
        for i, segment in enumerate(chunk.split("\n")):
            if i:
                row, col = row + 1, 1
            if segment:
                if stack:
                    mapping.add(row, col, origins[stack[-1]])
                col += len(segment.encode("utf-8"))
        if mark[1] == "/":
            stack.pop()
        else:
            stack.append(int(mark[1]))
        offset = mark.end()
    parts.append(text[offset:])
    return "".join(parts), mapping


class Compiler(Declarations, Expressions):
    def __init__(self):
        self.attribute_entry = False
        self.locations = {}
        self.markers = []

    def index(self, node, file, path):
        self.locations[id(node)] = Location(file, node.line, node.column, path)
        for i, child in enumerate(node.children):
            self.index(child, file, f"{path}.{i}")

    def mark(self, node, output):
        idx = len(self.markers)
        self.markers.append(self.locations[id(node)])
        return f"\x01{idx}\x02{output}\x01/\x02"

    def expr(self, node):
        return self.mark(node, super().expr(node))

    def typ(self, node):
        return self.mark(node, super().typ(node))

    def member(self, node):
        return self.mark(node, super().member(node))

    def pattern(self, node):
        return self.mark(node, super().pattern(node))

    def statement(self, node):
        return self.mark(node, super().statement(node))

    def decl(self, node):
        return self.mark(node, super().decl(node))

    def compile(self, sources):
        chunks = []
        for filename, source in sources:
            self.locations.clear()
            try:
                nodes = parse(source)
                for i, node in enumerate(nodes):
                    self.index(node, filename, str(i))
                    head, children = form(node)
                    if head in {"struct", "class", "enum", "actor"}:
                        for option in children[1:]:
                            if option.tag == "list" and option.children and option.children[0].value == "attrs":
                                self.attribute_entry |= any(item.value == "main" for item in option.children[1:])
                    chunks.append(self.decl(node) if head in DECL_HEADS else self.statement(node))
            except Fault as exc:
                n = exc.node
                loc = self.locations.get(id(n)) or Location(filename, n.line if n else 1, n.column if n else 1, "")
                raise SourceError(loc, exc.message) from None
        return unmark("\n".join(chunks) + "\n", self.markers)
