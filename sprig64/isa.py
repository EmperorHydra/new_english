"""The v1 operation registry, shared by the editor, codec, checker and encoder."""
from dataclasses import dataclass
from .errors import Fault


@dataclass(frozen=True)
class Op:
    id: int
    name: str
    group: str
    fields: tuple
    form: str
    base: int
    effect: str


BY_ID = {}
BY_NAME = {}


def op(id_, name, group, fields, form, base, effect):
    roles = tuple(tuple(field.split("/")) for field in fields.split())
    value = Op(id_, name, group, roles, form, base, effect)
    if id_ in BY_ID or name in BY_NAME:
        raise ValueError(f"duplicate opcode {name}")
    BY_ID[id_] = BY_NAME[name] = value


# An opcode fixes the operand types and order, including register-31 semantics.
op(1, "func", "module", "symbol/name", "func", 0, "Begin an exported function.")
op(2, "end", "module", "", "end", 0, "End the current function.")
op(3, "extern", "module", "symbol/name", "extern", 0, "Declare an imported function.")
op(4, "label", "flow", "target/name", "label", 0, "Bind a function-local branch target.")
op(5, "utf8", "module", "symbol/name value/text", "utf8", 0, "Read-only UTF-8 bytes, exact length.")
op(6, "const", "module", "symbol/name value/bytes", "const", 0, "Read-only bytes supplied as hex.")
op(7, "data", "module", "symbol/name value/bytes", "data", 0, "Writable initialized bytes supplied as hex.")

op(16, "li", "integer", "dst/x value/word", "li", 0, "Load a 64-bit constant using MOVZ and any necessary MOVKs.")
op(17, "mov", "integer", "dst/x src/xz", "mov", 0xaa0003e0, "Copy a 64-bit register.")
op(18, "addi", "integer", "dst/base left/base imm/u12", "imm", 0x91000000, "Add an unsigned immediate.")
op(19, "subi", "integer", "dst/base left/base imm/u12", "imm", 0xd1000000, "Subtract an unsigned immediate.")
op(20, "cmp", "integer", "left/xz right/xz", "cmp", 0xeb00001f, "Set NZCV flags from left minus right.")
op(21, "cmpi", "integer", "left/base imm/u12", "cmpi", 0xf100001f, "Set NZCV flags from left minus imm.")

for number, name, base, effect in (
    (22, "add", 0x8b000000, "Add."),
    (23, "sub", 0xcb000000, "Subtract."),
    (24, "mul", 0x9b007c00, "Multiply, keeping the low 64 bits."),
    (25, "udiv", 0x9ac00800, "Unsigned integer division."),
    (26, "sdiv", 0x9ac00c00, "Signed integer division towards zero."),
    (27, "and", 0x8a000000, "Bitwise AND."),
    (28, "orr", 0xaa000000, "Bitwise OR."),
    (29, "eor", 0xca000000, "Bitwise XOR."),
    (30, "lsl", 0x9ac02000, "Shift left by the low six bits of right."),
    (31, "lsr", 0x9ac02400, "Shift right logically by the low six bits of right."),
    (32, "asr", 0x9ac02800, "Shift right arithmetically by the low six bits of right."),
):
    op(number, name, "integer", "dst/xz left/xz right/xz", "three", base, effect)
op(33, "msub", "integer", "dst/xz left/xz right/xz from/xz", "msub", 0x9b008000, "Compute from - left * right.")
op(34, "adds", "integer", "dst/xz left/xz right/xz", "three", 0xab000000, "Add and set NZCV flags.")
op(35, "subs", "integer", "dst/xz left/xz right/xz", "three", 0xeb000000, "Subtract and set NZCV flags.")
op(36, "mov32", "integer", "dst/x src/xz", "mov", 0x2a0003e0, "Copy the low word and clear the upper 32 bits.")
op(37, "add32", "integer", "dst/xz left/xz right/xz", "three", 0x0b000000, "Add low words, returning a zero-extended word.")
op(38, "sub32", "integer", "dst/xz left/xz right/xz", "three", 0x4b000000, "Subtract low words, returning a zero-extended word.")
op(39, "cmp32", "integer", "left/xz right/xz", "cmp", 0x6b00001f, "Set NZCV from a 32-bit comparison.")

for number, name, base, scale, effect in (
    (40, "ld8", 0x39400000, 1, "Zero-extend a byte."),
    (41, "ld16", 0x79400000, 2, "Zero-extend a halfword."),
    (42, "ld32", 0xb9400000, 4, "Zero-extend a word."),
    (43, "ld64", 0xf9400000, 8, "Load a doubleword."),
    (44, "st8", 0x39000000, 1, "Store the low byte."),
    (45, "st16", 0x79000000, 2, "Store the low halfword."),
    (46, "st32", 0xb9000000, 4, "Store the low word."),
    (47, "st64", 0xf9000000, 8, "Store a doubleword."),
    (48, "ld8s", 0x39800000, 1, "Sign-extend a byte to 64 bits."),
    (49, "ld16s", 0x79800000, 2, "Sign-extend a halfword to 64 bits."),
    (50, "ld32s", 0xb9800000, 4, "Sign-extend a word to 64 bits."),
    (51, "vld", 0x3dc00000, 16, "Load a 128-bit vector."),
    (52, "vst", 0x3d800000, 16, "Store a 128-bit vector."),
):
    bank = "v" if name in ("vld", "vst") else "xz"
    role = "src" if name.startswith(("st", "vst")) else "dst"
    op(number, name, "memory", f"{role}/{bank} address/base offset/off{scale}", "mem", base, effect)
op(53, "addr", "memory", "dst/x symbol/name", "addr", 0, "Materialize the address of locally defined code or data.")

op(64, "b", "flow", "target/name", "b", 0x14000000, "Branch to a local label.")
op(65, "bif", "flow", "condition/cond target/name", "bif", 0x54000000, "Branch when the NZCV condition holds.")
op(66, "cbz", "flow", "test/xz target/name", "cb", 0xb4000000, "Branch on zero.")
op(67, "cbnz", "flow", "test/xz target/name", "cb", 0xb5000000, "Branch on nonzero.")
op(68, "call", "flow", "symbol/name", "call", 0x94000000, "Call a defined or imported function, setting x30.")
op(69, "blr", "flow", "target/x", "regbranch", 0xd63f0000, "Call through a register, setting x30.")
op(70, "br", "flow", "target/x", "regbranch", 0xd61f0000, "Branch through a register.")
op(71, "ret", "flow", "", "fixed", 0xd65f03c0, "Return through x30.")
op(72, "enter", "abi", "locals/frame", "enter", 0, "Save x29/x30, establish a frame and reserve local bytes.")
op(73, "leave", "abi", "", "leave", 0, "Discard local bytes and restore x29/x30.")
op(74, "nop", "flow", "", "fixed", 0xd503201f, "Execute one no-op.")

for number, name, base, effect in (
    (80, "vadd4s", 0x4ea08400, "Add four 32-bit integer lanes."),
    (81, "vsub4s", 0x6ea08400, "Subtract four 32-bit integer lanes."),
    (82, "vmul4s", 0x4ea09c00, "Multiply four 32-bit integer lanes."),
    (83, "vfadd4s", 0x4e20d400, "Add four binary32 lanes."),
    (84, "vfmul4s", 0x6e20dc00, "Multiply four binary32 lanes."),
):
    op(number, name, "simd", "dst/v left/v right/v", "three", base, effect)
op(85, "vdup4s", "simd", "dst/v src/xz", "two", 0x4e040c00, "Broadcast the low 32 bits into four lanes.")
op(86, "vget4s", "simd", "dst/xz src/v lane/lane", "lane", 0x0e043c00, "Zero-extend a 32-bit lane to a general register.")

CONDS = ("eq", "ne", "hs", "lo", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le")
ONE_BYTE = {"x", "xz", "base", "v", "lane", "cond"}
STRINGS = {"name", "text", "bytes"}
SCALES = {f"off{size}": size for size in (1, 2, 4, 8, 16)}
TYPES = {
    "name": "ASCII identifier [A-Za-z_][A-Za-z0-9_]*. Use C spelling for external symbols.",
    "text": "UTF-8 string, with no implicit NUL terminator.",
    "bytes": "Even-length hexadecimal byte string.",
    "x": "x0..x30 or integer index, excluding Apple's reserved x18.",
    "xz": "General register, also zr or 31 for the zero register.",
    "base": "General register, also sp or 31 for the stack pointer.",
    "v": "v0..v31 or integer index.",
    "word": "64-bit bit pattern. Accepts -2^63 through 2^64-1, printed unsigned.",
    "u12": "Unsigned integer 0..4095.",
    "frame": "Local stack bytes 0..4080 in multiples of 16.",
    "lane": "32-bit vector lane 0..3.",
    "cond": "NZCV condition mnemonic or index in " + ",".join(CONDS),
    **{kind: f"Byte offset 0..{4095 * scale} in multiples of {scale}." for kind, scale in SCALES.items()},
}

ABI = {
    "target": "arm64-apple-macos11", "integer_pointer_arguments": [f"x{i}" for i in range(8)],
    "integer_pointer_result": "x0", "simd_argument_registers": [f"v{i}" for i in range(8)],
    "reserved": ["x18"], "callee_saved_gpr": [f"x{i}" for i in range(19, 30)],
    "callee_saved_simd_low64": [f"v{i}" for i in range(8, 16)],
    "frame_pointer": "x29", "link_register": "x30", "stack_alignment_bytes": 16,
    "calls": "Explicit registers and frame management. Save any live caller-saved values before call or blr.",
    "scope": "Fixed-prototype integer and pointer calls can use these registers directly. Complex ABI lowering is manual.",
}

EDIT_SPEC = {
    "version": 1, "transaction": "one JSON array per line, applied in order, checked together",
    "actions": [["replace", "existing_id", "opcode", "...operands"], ["delete", "existing_id"],
                ["before", "existing_id", ["new_id", "opcode", "...operands"]],
                ["after", "existing_id", ["new_id", "opcode", "...operands"]]],
    "revision": "check returns the input SHA-256 for edit --expect",
}


def describe(query=None, index=False):
    if query == "edit":
        return EDIT_SPEC
    ops = list(BY_ID.values())
    if query:
        ops = [o for o in ops if query in (o.name, o.group, str(o.id))]
        if not ops:
            raise Fault("spec", f"unknown operation or group {query!r}")
    if index:
        groups = {}
        for item in ops:
            groups.setdefault(item.group, []).append([item.id, item.name])
        return {"version": 1, "groups": groups, "additional_queries": ["edit"]}
    kinds = {kind for op_ in ops for _, kind in op_.fields}
    result = {"version": 1, "record": ["id", "opcode", "...operands"],
            "types": {k: v for k, v in TYPES.items() if k in kinds},
            "ops": [{"id": o.id, "name": o.name, "group": o.group,
                     "operands": [{"role": role, "type": kind} for role, kind in o.fields],
                     "effect": o.effect} for o in ops]}
    if query == "abi":
        result["calling_convention"] = ABI
    return result
