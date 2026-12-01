"""Structural declaration and statement lowering for Sprig64."""

from common import Fault, arity, atom, form, ident


NOMINALS = {"struct", "class", "enum", "actor", "protocol", "extension"}
DECL_HEADS = NOMINALS | {
    "import", "fn", "init", "deinit", "require-fn", "require-init",
    "require-var", "associatedtype", "typealias", "var", "let", "case",
    "raw-case", "computed", "subscript", "require-subscript",
}

MODIFIERS = {
    "private", "fileprivate", "internal", "public", "open", "static",
    "class", "final", "override", "mutating", "nonmutating", "lazy",
    "weak", "unowned", "indirect", "convenience", "required",
    "nonisolated", "dynamic", "prefix", "postfix", "infix",
}
ATTRIBUTES = {"main", "MainActor", "Sendable", "discardableResult",
              "inlinable", "usableFromInline", "frozen", "preconcurrency"}
MANY = float("inf")


def _is(n, *heads):
    return (n.tag == "list" and n.children and n.children[0].tag == "atom"
            and n.children[0].value in heads)


def _group(n, head):
    actual, args = form(n)
    if actual != head:
        raise Fault(n, "expected (" + head + " ...)")
    return args


def _qualified(n, allowed):
    word = atom(n)
    if word not in allowed:
        raise Fault(n, "expected one of " + ", ".join(sorted(allowed)))
    return word


def _body(lines):
    return "{\n" + "\n".join(line for line in lines if line) + "\n}"


def _options(nodes, allowed):
    result = {}
    for n in nodes:
        head, args = form(n)
        if head not in allowed:
            raise Fault(n, "unexpected option " + head)
        if head in result:
            raise Fault(n, "duplicate option " + head)
        arity(n, args, 1, MANY)
        result[head] = args
    return result


def _label(n):
    return "_" if n.tag == "atom" and n.value == "_" else ident(n)


class Declarations:
    def params(self, n):
        parts = []
        for p in _group(n, "params"):
            args = _group(p, "p")
            arity(p, args, 3, 4)
            label, name = _label(args[0]), ident(args[1])
            names = name if label == name else label + " " + name
            text = names + ": " + self.typ(args[2])
            if len(args) == 4:
                text += " = " + self.expr(args[3])
            parts.append(text)
        return "(" + ", ".join(parts) + ")"

    def _prefix(self, opts):
        attrs = ["@" + _qualified(x, ATTRIBUTES) for x in opts.get("attrs", ())]
        mods = [_qualified(x, MODIFIERS) for x in opts.get("mods", ())]
        return "".join(x + " " for x in attrs + mods)

    def _generic(self, opts):
        names = [ident(x) for x in opts.get("generic", ())]
        return "<" + ", ".join(names) + ">" if names else ""

    def _conforms(self, opts):
        bases = [self.typ(x) for x in opts.get("conforms", ())]
        return ": " + ", ".join(bases) if bases else ""

    def _where(self, opts):
        clauses = []
        for n in opts.get("where", ()):
            h, a = form(n)
            arity(n, a, 2)
            if h not in {"conforms", "same"}:
                raise Fault(n, "expected (conforms Type Protocol) or (same Type Type)")
            op = ": " if h == "conforms" else " == "
            clauses.append(self.typ(a[0]) + op + self.typ(a[1]))
        return " where " + ", ".join(clauses) if clauses else ""

    def _effects(self, opts):
        effects = [_qualified(x, {"async", "throws", "rethrows"}) for x in opts.get("effects", ())]
        if len(set(effects)) != len(effects) or {"throws", "rethrows"} <= set(effects):
            raise Fault(opts["effects"][0], "incompatible or repeated function effects")
        return "".join(" " + word for word in ("async", "throws", "rethrows") if word in effects)

    def decl(self, n):
        h, a = form(n)
        if h in NOMINALS:
            return self._nominal(n, h, a)
        if h in {"fn", "require-fn", "init", "require-init", "subscript", "require-subscript"}:
            return self._callable(n, h, a)
        if h in {"var", "let"}:
            return self._storage(n, h, a)
        if h == "import":
            arity(n, a, 1)
            return "import " + ident(a[0])
        if h == "deinit":
            arity(n, a, 1)
            return "deinit " + self.block(a[0])
        if h == "typealias":
            arity(n, a, 2, MANY)
            opts = _options(a[2:], {"mods", "generic", "where"})
            return (self._prefix(opts) + "typealias " + ident(a[0]) + self._generic(opts)
                    + " = " + self.typ(a[1]) + self._where(opts))
        if h == "associatedtype":
            arity(n, a, 1, MANY)
            opts = _options(a[1:], {"conforms", "where"})
            return "associatedtype " + ident(a[0]) + self._conforms(opts) + self._where(opts)
        if h == "raw-case":
            arity(n, a, 2)
            return "case " + ident(a[0]) + " = " + self.expr(a[1])
        if h == "case":
            arity(n, a, 1, MANY)
            payload = []
            for item in a[1:]:
                if _is(item, ":"):
                    fields = _group(item, ":")
                    arity(item, fields, 2)
                    payload.append(ident(fields[0]) + ": " + self.typ(fields[1]))
                else:
                    payload.append(self.typ(item))
            return "case " + ident(a[0]) + ("(" + ", ".join(payload) + ")" if payload else "")
        if h == "require-var":
            arity(n, a, 2, MANY)
            opts = _options(a[2:], {"mods", "attrs", "access"})
            return (self._prefix(opts) + "var " + ident(a[0]) + ": " + self.typ(a[1])
                    + self._access(opts))
        if h == "computed":
            arity(n, a, 3, MANY)
            opts = _options(a[2:-1], {"attrs", "mods"})
            return (self._prefix(opts) + "var " + ident(a[0]) + ": " + self.typ(a[1])
                    + " " + self._accessors(a[-1]))
        raise Fault(n, "unknown declaration " + h)

    def _access(self, opts):
        access = "get"
        if "access" in opts:
            words = [_qualified(w, {"get", "set"}) for w in opts["access"]]
            if words not in (["get"], ["get", "set"]):
                raise Fault(opts["access"][0], "expected (access get) or (access get set)")
            access = " ".join(words)
        return " { " + access + " }"

    def _accessors(self, n):
        if _is(n, "do"):
            return self.block(n)
        nodes = _group(n, "accessors")
        arity(n, nodes, 1, 2)
        out = []
        expected = ("get", "set")
        for index, accessor in enumerate(nodes):
            h, a = form(accessor)
            if h != expected[index]:
                raise Fault(accessor, "expected " + expected[index] + " accessor")
            arity(accessor, a, 1, 1 if h == "get" else 2)
            name = "(" + ident(a[0]) + ")" if len(a) == 2 else ""
            out.append(h + name + " " + self.block(a[-1]))
        return _body(out)

    def _nominal(self, n, h, a):
        arity(n, a, 1, MANY)
        allowed = {"attrs", "mods", "generic", "conforms", "where"}
        if h == "extension":
            allowed.remove("generic")
        end = 1
        while end < len(a) and _is(a[end], *allowed):
            end += 1
        opts = _options(a[1:end], allowed)
        name = self.typ(a[0]) if h == "extension" else ident(a[0])
        return (self._prefix(opts) + h + " " + name + self._generic(opts)
                + self._conforms(opts) + self._where(opts) + " "
                + _body(self.decl(member) for member in a[end:]))

    def _callable(self, n, h, a):
        required = h.startswith("require-")
        kind = h[8:] if required else h
        mandatory = {"fn": 3, "init": 1, "subscript": 2}[kind]
        arity(n, a, mandatory + (0 if required else 1), MANY)
        allowed = {"attrs", "mods", "effects", "generic", "where"}
        if kind == "init":
            allowed.add("failable")
        if kind == "subscript" and required:
            allowed.add("access")
        opts = _options(a[mandatory:] if required else a[mandatory:-1], allowed)
        if kind == "init":
            name = "init"
            if "failable" in opts:
                values = opts["failable"]
                arity(n, values, 1)
                name += _qualified(values[0], {"?", "!"})
            params, result = self.params(a[0]), ""
        elif kind == "subscript":
            name, params, result = "subscript", self.params(a[0]), " -> " + self.typ(a[1])
        else:
            name = "func " + ident(a[0])
            params, result = self.params(a[1]), " -> " + self.typ(a[2])
        text = self._prefix(opts) + name + self._generic(opts) + params + self._effects(opts) + result + self._where(opts)
        if kind == "subscript":
            if "effects" in opts:
                raise Fault(n, "subscript effects are unsupported")
            return text + (self._access(opts) if required else " " + self._accessors(a[-1]))
        return text if required else text + " " + self.block(a[-1])

    def _storage(self, n, h, a):
        arity(n, a, 2, MANY)
        skip = 2 if len(a) == 2 or _is(a[2], "mods", "attrs") else 3
        opts = _options(a[skip:], {"mods", "attrs"})
        inferred = a[1].tag == "atom" and a[1].value == "_"
        if inferred and skip == 2:
            raise Fault(n, "inferred binding needs an initializer")
        text = self._prefix(opts) + h + " " + ident(a[0])
        if not inferred:
            text += ": " + self.typ(a[1])
        return text + (" = " + self.expr(a[2]) if skip == 3 else "") + ";"

    def block(self, n):
        return _body(self.statement(stmt) for stmt in _group(n, "do"))

    def _condition(self, n):
        if _is(n, "bind", "bind-var"):
            h, a = form(n)
            arity(n, a, 2)
            return ("let " if h == "bind" else "var ") + ident(a[0]) + " = " + self.expr(a[1])
        if _is(n, "match"):
            a = _group(n, "match")
            arity(n, a, 2)
            return "case " + self.pattern(a[0]) + " = " + self.expr(a[1])
        if _is(n, "conditions"):
            a = _group(n, "conditions")
            arity(n, a, 1, MANY)
            return ", ".join(self._condition(x) for x in a)
        return self.expr(n)

    def statement(self, n):
        h, a = form(n)
        if h in DECL_HEADS:
            return self.decl(n)
        if h == "async-let":
            arity(n, a, 3)
            if _is(a[2], "mods", "attrs"):
                raise Fault(n, "async-let needs an initializer")
            return self._storage(n, "async let", a)
        if h == "eval":
            arity(n, a, 1)
            return self.expr(a[0]) + ";"
        if h in {"return", "throw"}:
            arity(n, a, 0 if h == "return" else 1, 1)
            return h + (" " + self.expr(a[0]) if a else "") + ";"
        if h in {"set", "update"}:
            arity(n, a, 2 if h == "set" else 3)
            op = "=" if h == "set" else _qualified(a[0], {
                "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", "&+=", "&-=", "&*="})
            return self.expr(a[-2]) + " " + op + " " + self.expr(a[-1]) + ";"
        if h in {"if", "while", "guard"}:
            arity(n, a, 2, 3 if h == "if" else 2)
            text = h + " " + self._condition(a[0]) + (" else " if h == "guard" else " ") + self.block(a[1])
            if len(a) == 3:
                text += " else " + ("\n" + self.statement(a[2]) if _is(a[2], "if") else self.block(a[2]))
            return text
        if h in {"for", "for-await", "for-try-await"}:
            arity(n, a, 3)
            keyword = {"for": "for", "for-await": "for await", "for-try-await": "for try await"}[h]
            return keyword + " " + self.pattern(a[0]) + " in " + self.expr(a[1]) + " " + self.block(a[2])
        if h == "repeat":
            arity(n, a, 2)
            return "repeat " + self.block(a[0]) + " while " + self.expr(a[1])
        if h == "switch":
            return self._switch(n, a)
        if h == "do":
            return "do " + self.block(n)
        if h == "defer":
            arity(n, a, 1)
            return "defer " + self.block(a[0])
        if h == "do-catch":
            arity(n, a, 2, MANY)
            text = "do " + self.block(a[0])
            for arm in a[1:]:
                fields = _group(arm, "catch")
                arity(arm, fields, 1, 2)
                pattern = " " + self.pattern(fields[0]) if len(fields) == 2 else ""
                text += " catch" + pattern + " " + self.block(fields[-1])
            return text
        if h in {"break", "continue"}:
            arity(n, a, 0, 1)
            return h + (" " + ident(a[0]) if a else "") + ";"
        if h == "fallthrough":
            arity(n, a, 0)
            return h
        if h == "label":
            arity(n, a, 2)
            return ident(a[0]) + ":\n" + self.statement(a[1])
        raise Fault(n, "unknown statement " + h)

    def _switch(self, n, a):
        arity(n, a, 1, MANY)
        lines = []
        for arm in a[1:]:
            h, fields = form(arm)
            if h == "default":
                arity(arm, fields, 1)
                header = "default:"
            elif h == "when":
                arity(arm, fields, 2, MANY)
                header = "case " + ", ".join(self.pattern(x) for x in fields[:-1]) + ":"
            elif h == "where-case":
                arity(arm, fields, 3)
                header = "case " + self.pattern(fields[0]) + " where " + self.expr(fields[1]) + ":"
            else:
                raise Fault(arm, "expected when, where-case or default")
            stmts = _group(fields[-1], "do")
            lines.append(header)
            lines.extend(self.statement(s) for s in stmts)
            if not stmts:
                lines.append("break")
        return "switch " + self.expr(a[0]) + " " + _body(lines)
