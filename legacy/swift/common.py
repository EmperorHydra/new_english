"""Shared validation for the Sprig64 grammar."""
import re

from ir import Fault

IDENT = re.compile(r"[A-Za-z_][A-Za-z_0-9]*\Z")


# Quoting backend keywords keeps a name leaf from becoming Swift control flow.
KEYWORDS = frozenset("""
    associatedtype class deinit enum extension fileprivate func import init inout
    internal let open operator precedencegroup private protocol public rethrows static
    struct subscript typealias var break case catch continue default defer do else
    fallthrough for guard if in repeat return throw switch where while as Any false
    is nil self Self super throws true try await async some any actor borrowing consuming
    sending isolated nonisolated each package macro
""".split())


def atom(node):
    if node.tag != "atom":
        raise Fault(node, "expected an atom")
    return node.value


def ident(node):
    value = atom(node)
    if not IDENT.fullmatch(value):
        raise Fault(node, "expected an ASCII identifier")
    return "`" + value + "`" if value in KEYWORDS else value


def form(node):
    if node.tag != "list" or not node.children:
        raise Fault(node, "expected a nonempty form")
    return atom(node.children[0]), node.children[1:]


def arity(node, args, lo, hi=None):
    hi = lo if hi is None else hi
    if not lo <= len(args) <= hi:
        count = str(lo) if hi == lo else (f"at least {lo}" if hi == float("inf") else f"{lo} to {hi}")
        raise Fault(node, f"{form(node)[0]} expects {count} arguments, got {len(args)}")


def quote(value):
    """Escape arbitrary Unicode data as a single Swift literal, disabling interpolation."""
    escapes = {'"': r'\"', '\\': r'\\', '\n': r'\n', '\r': r'\r', '\t': r'\t'}
    parts = []
    for char in value:
        if char in escapes:
            parts.append(escapes[char])
        elif char.isascii() and char.isprintable():
            parts.append(char)
        else:
            parts.append("\\u{" + format(ord(char), "x") + "}")
    return '"' + "".join(parts) + '"'
