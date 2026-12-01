"""Typed-language expressions, patterns and type expressions for Sprig64."""

import re

from common import Fault, arity, atom, form, ident, quote


_MANY = float("inf")
_DIGITS = r"[0-9](?:_?[0-9])*"
_NUMBER = re.compile(
    rf"-?(?:{_DIGITS}(?:\.{_DIGITS})?(?:[eE][+-]?{_DIGITS})?"
    r"|0x[0-9a-fA-F](?:_?[0-9a-fA-F])*"
    r"|0b[01](?:_?[01])*|0o[0-7](?:_?[0-7])*)"
)
_BINARY = frozenset(
    "+ - * / % &+ &- &* & | ^ << >> &<< &>> == != === !== "
    "< <= > >= && || ?? ... ..< ~= ".split()
)
_TYPE_WORDS = {"Any", "Self"}
_LITERALS = {"true", "false", "nil"}
_LANE_COUNTS = {"2", "3", "4", "8", "16", "32", "64"}


def _children(n, what):
    if n.tag != "list":
        raise Fault(n, f"expected a list of {what}")
    return n.children


def _starts(n, word):
    return (n.tag == "list" and bool(n.children)
            and n.children[0].tag == "atom" and n.children[0].value == word)


def _effects(n):
    head, flags = form(n)
    order = ("async", "throws")
    names = [atom(flag) for flag in flags]
    if head != "effects" or names != [flag for flag in order if flag in names]:
        raise Fault(n, "expected (effects [async] [throws]) in that order")
    return "".join(" " + name for name in names)


class Expressions:
    def member(self, n):
        if n.tag == "atom" and (n.value in {"init", "self"} or re.fullmatch(r"0|[1-9][0-9]*", n.value)):
            return n.value
        return ident(n)

    def _vector_type(self, scalar, width, location):
        if width not in _LANE_COUNTS:
            raise Fault(location, "SIMD width must be 2, 3, 4, 8, 16, 32 or 64")
        return "SIMD" + width + "<" + self.typ(scalar) + ">"

    def _item(self, n, render):
        """Render a possibly labeled argument, type or tuple member."""
        if _starts(n, ":"):
            _, args = form(n)
            arity(n, args, 2)
            return ident(args[0]) + ": " + render(args[1])
        return render(n)

    def _tuple(self, n, args, render):
        if len(args) == 1:
            raise Fault(n, "a tuple has zero or at least two elements")
        return "(" + ", ".join(self._item(a, render) for a in args) + ")"

    def typ(self, n):
        if n.tag == "atom":
            return n.value if n.value in _TYPE_WORDS else ident(n)
        op, args = form(n)
        if op == "vec":
            arity(n, args, 2)
            return self._vector_type(args[0], atom(args[1]), args[1])
        if op == "of":
            arity(n, args, 2, _MANY)
            return self.typ(args[0]) + "<" + ", ".join(map(self.typ, args[1:])) + ">"
        if op == ".":
            arity(n, args, 2)
            return self.typ(args[0]) + "." + ident(args[1])
        if op in {"array", "opt", "metatype", "inout", "some", "any", "escaping", "sendable", "autoclosure"}:
            arity(n, args, 1)
            inner = self.typ(args[0])
            if op == "array":
                return "[" + inner + "]"
            if op == "opt":
                return "(" + inner + ")?"
            if op == "metatype":
                return "(" + inner + ").Type"
            prefix = {"escaping": "@escaping", "sendable": "@Sendable", "autoclosure": "@autoclosure"}.get(op, op)
            return prefix + " " + inner
        if op == "dict":
            arity(n, args, 2)
            return "[" + self.typ(args[0]) + ": " + self.typ(args[1]) + "]"
        if op == "tuple":
            return self._tuple(n, args, self.typ)
        if op == "and":
            arity(n, args, 2, _MANY)
            return " & ".join(map(self.typ, args))
        if op == "fn":
            arity(n, args, 2, 3)
            inputs = _children(args[0], "input types")
            effects = _effects(args[2]) if len(args) == 3 else ""
            return "(" + ", ".join(map(self.typ, inputs)) + ")" + effects + " -> " + self.typ(args[1])
        raise Fault(n, f"unknown type form {op!r}")

    def _literal(self, n):
        if n.tag == "string":
            return quote(n.value)
        if n.tag == "atom" and (n.value in _LITERALS or _NUMBER.fullmatch(n.value)):
            return n.value
        return None

    def _args(self, nodes):
        return ", ".join(self._item(a, self.expr) for a in nodes)

    def _receiver(self, n):
        rendered = self.expr(n)
        if _starts(n, "lambda") or _starts(n, "keypath") or (n.tag == "atom" and n.value.startswith("-")):
            return "(" + rendered + ")"
        return rendered

    def _dictionary(self, n, pairs):
        items = []
        for pair in pairs:
            op, parts = form(pair)
            if op != "pair":
                raise Fault(pair, "expected (pair key value)")
            arity(pair, parts, 2)
            items.append(self.expr(parts[0]) + ": " + self.expr(parts[1]))
        return "[" + (", ".join(items) or ":") + "]"

    def _lambda(self, n, args):
        arity(n, args, 3, 4)
        params = []
        for param in _children(args[0], "closure parameters"):
            parts = _children(param, "name and type")
            arity(param, parts, 2)
            params.append(ident(parts[0]) + ": " + self.typ(parts[1]))
        effects = _effects(args[2]) if len(args) == 4 else ""
        signature = "(" + ", ".join(params) + ")" + effects + " -> " + self.typ(args[1])
        block = self.block(args[-1])
        return "{ " + signature + " in" + block[1:]

    def expr(self, n):
        literal = self._literal(n)
        if literal is not None:
            return literal
        if n.tag == "atom":
            if n.value in {"self", "super", "Self"}:
                return n.value
            return ident(n)
        op, args = form(n)
        if op == "vec":
            arity(n, args, 1, _MANY)
            vector = self._vector_type(args[0], str(len(args) - 1), n)
            return vector + "(" + ", ".join(map(self.expr, args[1:])) + ")"
        if op == "splat":
            arity(n, args, 3)
            vector = self._vector_type(args[0], atom(args[1]), args[1])
            return vector + "(repeating: " + self.expr(args[2]) + ")"
        if op in {"call", "new"}:
            arity(n, args, 1, _MANY)
            callee = self._receiver(args[0]) if op == "call" else self.typ(args[0])
            return callee + "(" + self._args(args[1:]) + ")"
        if op in {".", "?."}:
            arity(n, args, 2)
            return self._receiver(args[0]) + op + self.member(args[1])
        if op == ".case":
            arity(n, args, 1)
            return "." + ident(args[0])
        if op in {"at", "at?"}:
            arity(n, args, 2, _MANY)
            access = "?[" if op == "at?" else "["
            return self._receiver(args[0]) + access + self._args(args[1:]) + "]"
        if op == "array":
            return "[" + ", ".join(map(self.expr, args)) + "]"
        if op == "dict":
            return self._dictionary(n, args)
        if op == "tuple":
            return self._tuple(n, args, self.expr)
        if op == "group":
            arity(n, args, 1)
            return "(" + self.expr(args[0]) + ")"
        if op == "lambda":
            return self._lambda(n, args)
        if op in {"!", "~", "-", "+", "&"} and len(args) == 1:
            value = self.expr(args[0])
            if op == "&":
                return "&" + value
            return "(" + op + "(" + value + "))"
        if op in _BINARY:
            arity(n, args, 2)
            return "(" + self.expr(args[0]) + " " + op + " " + self.expr(args[1]) + ")"
        if op in {"try", "try?", "try!", "await"}:
            arity(n, args, 1)
            return "(" + op + " " + self.expr(args[0]) + ")"
        if op == "unwrap":
            arity(n, args, 1)
            return "(" + self.expr(args[0]) + ")!"
        if op in {"as", "as?", "as!", "is"}:
            arity(n, args, 2)
            return "(" + self.expr(args[0]) + " " + op + " " + self.typ(args[1]) + ")"
        if op == "select":
            arity(n, args, 3)
            condition, yes, no = map(self.expr, args)
            return "(" + condition + " ? " + yes + " : " + no + ")"
        if op == "type":
            arity(n, args, 1)
            return "(" + self.typ(args[0]) + ").self"
        if op == "keypath":
            arity(n, args, 2, _MANY)
            root = "" if args[0].tag == "atom" and args[0].value == "_" else self.typ(args[0])
            return "\\" + root + "." + ".".join(map(self.member, args[1:]))
        if op in {"from", "until", "through"}:
            arity(n, args, 1)
            value = "(" + self.expr(args[0]) + ")"
            return "(" + (value + "..." if op == "from" else ("..<" if op == "until" else "...") + value) + ")"
        raise Fault(n, f"unknown expression form {op!r}")

    def pattern(self, n):
        literal = self._literal(n)
        if literal is not None:
            return literal
        if n.tag == "atom":
            return "_" if n.value == "_" else ident(n)
        op, args = form(n)
        if op == ".case":
            arity(n, args, 1, _MANY)
            payload = ", ".join(self._item(a, self.pattern) for a in args[1:])
            return "." + ident(args[0]) + ("(" + payload + ")" if payload else "")
        if op == "tuple":
            return self._tuple(n, args, self.pattern)
        if op in {"let", "var", "some", "is", "value"}:
            arity(n, args, 1)
            if op == "some":
                return ".some(" + self.pattern(args[0]) + ")"
            if op == "is":
                return "is " + self.typ(args[0])
            if op == "value":
                return self.expr(args[0])
            return op + " " + self.pattern(args[0])
        if op == "as":
            arity(n, args, 2)
            return self.pattern(args[0]) + " as " + self.typ(args[1])
        raise Fault(n, f"unknown pattern form {op!r}")
