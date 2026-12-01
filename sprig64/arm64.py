"""Two-pass A64 assembly. Offsets are bytes relative to the start of a section."""
from dataclasses import dataclass, field
from struct import Struct

from .codec import Record
from .isa import SCALES


WORD = Struct("<I")
BRANCH26, PAGE21, PAGEOFF12 = 2, 3, 4
RELOC_NAMES = {BRANCH26: "BRANCH26", PAGE21: "PAGE21", PAGEOFF12: "PAGEOFF12"}


@dataclass
class Symbol:
    section: str
    offset: int
    record: Record


@dataclass
class Relocation:
    offset: int
    symbol: str
    kind: int
    record: Record


@dataclass
class Module:
    sections: dict = field(default_factory=lambda: {k: bytearray() for k in ("text", "const", "data")})
    symbols: dict = field(default_factory=dict)
    relocs: list = field(default_factory=list)
    spans: dict = field(default_factory=dict)


def instruction(rec):
    """Encode simple instructions and register-only pseudo-ops, in execution order."""
    a = rec.args
    base = rec.op.base
    form = rec.op.form
    if form == "li":
        rd, value = a
        parts = [(shift, (value >> shift) & 0xffff) for shift in (0, 16, 32, 48)
                 if (value >> shift) & 0xffff] or [(0, 0)]
        return [(0xf2800000 if i else 0xd2800000) | (shift // 16 << 21) | imm << 5 | rd
                for i, (shift, imm) in enumerate(parts)]
    if form == "enter":
        words = [0xa9bf7bfd, 0x910003fd]
        if a[0]:
            words.append(0xd10003ff | a[0] << 10)
        return words
    if form == "leave":
        return [0x910003bf, 0xa8c17bfd]
    if form == "fixed":
        word = base
    elif form == "three":
        word = base | a[0] | a[1] << 5 | a[2] << 16
    elif form == "msub":
        word = base | a[0] | a[1] << 5 | a[2] << 16 | a[3] << 10
    elif form == "mov":
        word = base | a[0] | a[1] << 16
    elif form == "two":
        word = base | a[0] | a[1] << 5
    elif form == "imm":
        word = base | a[0] | a[1] << 5 | a[2] << 10
    elif form == "cmp":
        word = base | a[0] << 5 | a[1] << 16
    elif form == "cmpi":
        word = base | a[0] << 5 | a[1] << 10
    elif form == "mem":
        scale = SCALES[rec.op.fields[2][1]]
        word = base | a[0] | a[1] << 5 | (a[2] // scale) << 10
    elif form == "regbranch":
        word = base | a[0] << 5
    elif form == "lane":
        word = base | a[0] | a[1] << 5 | a[2] << 19
    else:
        raise AssertionError(f"missing encoder for {rec.op.name}")
    return [word]


def relative_branch(rec, pc, target):
    form = rec.op.form
    bits = 26 if form == "b" else 19
    delta = (target - pc) // 4
    if not -(1 << (bits - 1)) <= delta < 1 << (bits - 1):
        raise rec.fault("branch_range", f"target outside signed {bits}-bit instruction displacement", len(rec.args) - 1)
    immediate = delta & ((1 << bits) - 1)
    if form == "b":
        return rec.op.base | immediate
    return rec.op.base | immediate << 5 | rec.args[0]


class Assembler:
    def __init__(self):
        self.module = Module()
        self.code = self.module.sections["text"]
        self.function = None
        self.labels = {}
        self.branches = []
        self.last = None

    def symbol(self, rec, section, offset):
        name = rec.args[0]
        if name in self.module.symbols:
            prev = self.module.symbols[name].record.id
            raise rec.fault("duplicate_symbol", f"{name} already declared at record {prev}", 0)
        self.module.symbols[name] = Symbol(section, offset, rec)

    def top_level(self, rec):
        form = rec.op.form
        if self.function:
            raise rec.fault("scope", f"{form} inside function {self.function.args[0]}. Insert end first.")
        if form == "func":
            self.symbol(rec, "text", len(self.code))
            self.module.spans[rec.id] = ("text", len(self.code), 0)
            self.function = rec
            self.last = None
        elif form == "extern":
            self.symbol(rec, "extern", 0)
        else:
            section = "data" if form == "data" else "const"
            buf = self.module.sections[section]
            buf.extend(bytes(-len(buf) % 16))
            start = len(buf)
            self.symbol(rec, section, start)
            value = rec.args[1]
            buf.extend(value.encode("utf-8") if form == "utf8" else value)
            self.module.spans[rec.id] = (section, start, len(buf) - start)

    def end(self, rec):
        if self.last is None:
            raise rec.fault("empty_function", "function must contain an instruction")
        if self.last.op.name not in ("ret", "br", "b"):
            raise self.last.fault("fallthrough", "end the function with ret, br or an unconditional local branch")
        for pc, branch in self.branches:
            label = branch.args[-1]
            if label not in self.labels:
                raise branch.fault("unknown_label", f"unknown label {label} in {self.function.args[0]}", len(branch.args) - 1)
            WORD.pack_into(self.code, pc, relative_branch(branch, pc, self.labels[label]))
        self.labels.clear()
        self.branches.clear()
        self.function = None

    def add(self, rec):
        form = rec.op.form
        pc = len(self.code)
        if rec.op.group == "module" and form != "end":
            self.top_level(rec)
            return
        if self.function is None:
            raise rec.fault("scope", f"{rec.op.name} requires an open function")
        if form == "end":
            self.end(rec)
            self.module.spans[rec.id] = ("text", pc, 0)
            return
        self.last = rec
        if form == "label":
            name = rec.args[0]
            if name in self.labels:
                raise rec.fault("duplicate_label", f"duplicate label {name} in {self.function.args[0]}", 0)
            self.labels[name] = pc
            self.module.spans[rec.id] = ("text", pc, 0)
            return
        if form in ("b", "bif", "cb"):
            self.branches.append((pc, rec))
            words = [0]
        elif form == "call":
            self.module.relocs.append(Relocation(pc, rec.args[0], BRANCH26, rec))
            words = [rec.op.base]
        elif form == "addr":
            rd, name = rec.args
            self.module.relocs.extend((Relocation(pc, name, PAGE21, rec), Relocation(pc + 4, name, PAGEOFF12, rec)))
            words = [0x90000000 | rd, 0x91000000 | rd << 5 | rd]
        else:
            words = instruction(rec)
        for word in words:
            self.code.extend(WORD.pack(word))
        self.module.spans[rec.id] = ("text", pc, len(words) * 4)

    def finish(self):
        if self.function:
            raise self.function.fault("scope", "function is missing its end")
        for reloc in self.module.relocs:
            sym = self.module.symbols.get(reloc.symbol)
            slot = 0 if reloc.kind == BRANCH26 else 1
            if sym is None:
                raise reloc.record.fault("unknown_symbol", f"undeclared symbol {reloc.symbol}", slot)
            if reloc.kind == BRANCH26 and sym.section not in ("text", "extern"):
                raise reloc.record.fault("symbol_kind", f"call requires a function, got {sym.section}", slot)
            if reloc.kind != BRANCH26 and sym.section == "extern":
                raise reloc.record.fault("symbol_kind", "addr requires a definition in this module", slot)
        return self.module


def assemble(records):
    assembler = Assembler()
    for rec in records:
        assembler.add(rec)
    return assembler.finish()
