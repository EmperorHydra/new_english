"""JSON tree interchange and immutable, indexed edits for Sprig64 forms."""

from __future__ import annotations

import json
import re
from dataclasses import replace as with_fields

from ir import MAX_DEPTH, SURROGATE, Fault, Node, parse


MAX_NODES = 100_000
ATOM = re.compile(r'[^\s();"]+')
INDEX = re.compile(r"0|[1-9][0-9]*")


def _check_size(items, children_of):
    count = 0

    def walk(siblings, depth):
        nonlocal count
        for item in siblings:
            count += 1
            if count > MAX_NODES:
                raise Fault(None, f"tree exceeds {MAX_NODES} nodes")
            children = children_of(item)
            if children is not None:
                if depth >= MAX_DEPTH:
                    raise Fault(None, f"list nesting exceeds {MAX_DEPTH} levels")
                walk(children, depth + 1)

    walk(items, 0)


def _children(node):
    return node.children if node.tag == "list" else None


def _valid_atom(text):
    return ATOM.fullmatch(text) is not None and SURROGATE.search(text) is None


def to_data(nodes: list[Node]) -> list:
    """Encode a forest from parse() as JSON-compatible Python data."""
    _check_size(nodes, _children)

    def encode(node):
        if node.tag == "list":
            return [encode(child) for child in node.children]
        if node.tag == "atom" and _valid_atom(node.value):
            return node.value
        if node.tag == "string" and not SURROGATE.search(node.value):
            return {"s": node.value}
        raise Fault(node, "invalid syntax tree node")

    return [encode(node) for node in nodes]


def from_data(data) -> list[Node]:
    """Decode JSON-compatible data, assigning positions in canonical source."""
    if not isinstance(data, list):
        raise Fault(None, "expected a JSON array of top-level forms")
    _check_size(data, lambda item: item if isinstance(item, list) else None)

    def render(item, path):
        if isinstance(item, list):
            children = (render(child, f"{path}.{i}") for i, child in enumerate(item))
            return "(" + " ".join(children) + ")"
        if isinstance(item, str):
            if not _valid_atom(item):
                raise Fault(None, f"invalid atom at {path}")
            return item
        if isinstance(item, dict) and item.keys() == {"s"}:
            value = item["s"]
            if isinstance(value, str) and not SURROGATE.search(value):
                return json.dumps(value, ensure_ascii=True)
            raise Fault(None, f"invalid string literal at {path}")
        raise Fault(None, f"expected an atom, list, or string literal at {path}")

    return parse("\n".join(render(item, str(i)) for i, item in enumerate(data)))


def replace(nodes: list[Node], path_string: str, replacement_source: str) -> list[Node]:
    """Replace one node at a dotted path, sharing unaffected nodes."""
    indexes = path_string.split(".", MAX_DEPTH + 1)
    if len(indexes) > MAX_DEPTH + 1:
        raise Fault(None, f"path exceeds {MAX_DEPTH + 1} indexes")
    def locate(siblings, offset):
        part = indexes[offset]
        if not INDEX.fullmatch(part):
            raise Fault(None, "expected a dotted path such as 0.1.2")
        if len(part) > len(str(len(siblings))) or int(part) >= len(siblings):
            raise Fault(None, f"index out of bounds at {'.'.join(indexes[:offset + 1])}")
        return int(part)

    root_index = locate(nodes, 0)
    target = nodes[root_index]
    parents = []
    for offset in range(1, len(indexes)):
        if target.tag != "list":
            raise Fault(None, f"cannot descend into {target.tag} at {'.'.join(indexes[:offset])}")
        index = locate(target.children, offset)
        parents.append((target, index))
        target = target.children[index]

    replacements = parse(replacement_source)
    if len(replacements) != 1:
        raise Fault(None, "replacement must contain exactly one form")
    new = replacements[0]
    for parent, index in reversed(parents):
        children = list(parent.children)
        children[index] = new
        new = with_fields(parent, children=tuple(children))
    result = list(nodes)
    result[root_index] = new
    _check_size(result, _children)
    return result
