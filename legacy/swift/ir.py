"""Read and canonically serialize Sprig64 S-expressions."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Node:
    tag: str
    value: str
    children: tuple[Node, ...]
    line: int
    column: int


class Fault(Exception):
    def __init__(self, node: Optional[Node], message: str):
        self.node = node
        self.message = message
        super().__init__(message)


MAX_DEPTH = 128
TOKEN = re.compile(r'\s+|;[^\r\n]*|[()"]|[^\s();"]+')
NEWLINE = re.compile(r"\r\n?|\n")
SURROGATE = re.compile(r"[\ud800-\udfff]")
DECODER = json.JSONDecoder()


def _advance(line: int, column: int, text: str) -> tuple[int, int]:
    last = 0
    for match in NEWLINE.finditer(text):
        line += 1
        column = 1
        last = match.end()
    return line, column + len(text) - last


def parse(source: str) -> list[Node]:
    roots: list[Node] = []
    stack: list[tuple[Node, list[Node]]] = []
    index, line, column = 0, 1, 1
    while index < len(source):
        match = TOKEN.match(source, index)
        assert match is not None
        token = match.group()
        end = match.end()
        here = Node("atom", token, (), line, column)
        node = None
        if token == "(":
            if len(stack) >= MAX_DEPTH:
                raise Fault(here, f"list nesting exceeds {MAX_DEPTH} levels")
            stack.append((here, []))
        elif token == ")":
            if not stack:
                raise Fault(here, "unexpected ')'")
            opening, children = stack.pop()
            node = Node("list", "", tuple(children), opening.line, opening.column)
        elif token == '"':
            try:
                value, end = DECODER.raw_decode(source, index)
            except json.JSONDecodeError as exc:
                bad_line, bad_column = _advance(line, column, source[index:exc.pos])
                bad = Node("string", "", (), bad_line, bad_column)
                raise Fault(bad, f"invalid string: {exc.msg}") from None
            if SURROGATE.search(value):
                raise Fault(here, "string contains an unpaired Unicode surrogate")
            token = source[index:end]
            node = Node("string", value, (), line, column)
        elif not (token.isspace() or token.startswith(";")):
            if SURROGATE.search(token):
                raise Fault(here, "atom contains an unpaired Unicode surrogate")
            node = here
        if node is not None:
            target = stack[-1][1] if stack else roots
            target.append(node)
        line, column = _advance(line, column, token)
        index = end
    if stack:
        raise Fault(stack[-1][0], "expected ')' to close this list")
    return roots


def _render(node: Node) -> str:
    if node.tag == "list":
        return "(" + " ".join(_render(child) for child in node.children) + ")"
    if node.tag == "string":
        return json.dumps(node.value, ensure_ascii=True)
    return node.value


def canonical(nodes: list[Node]) -> str:
    """Serialize one form per line, with a final newline for nonempty input."""
    return "".join(_render(node) + "\n" for node in nodes)
