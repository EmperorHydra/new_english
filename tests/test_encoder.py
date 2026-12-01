"""Apple's assembler is an independent test oracle. Production uses the Sprig encoder."""
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from sprig64.arm64 import assemble
from sprig64.codec import line_bytes, read_jsonl
from sprig64.isa import BY_NAME
from sprig64.macho import object_bytes


def text_section(obj):
    num_commands, = struct.unpack_from("<I", obj, 16)
    pos = 32
    for _ in range(num_commands):
        kind, length = struct.unpack_from("<II", obj, pos)
        if kind == 0x19:
            count, = struct.unpack_from("<I", obj, pos + 64)
            for i in range(count):
                start = pos + 72 + 80*i
                name, seg, _, size, offset = struct.unpack_from("<16s16sQQI", obj, start)
                if name.rstrip(b"\0") == b"__text" and seg.rstrip(b"\0") == b"__TEXT":
                    return obj[offset:offset + size]
        pos += length
    raise AssertionError("missing __TEXT,__text")


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("xcrun"), "Apple assembler required")
class EncoderOracle(unittest.TestCase):
    def test_every_registered_operation(self):
        rows, asm, seen = [], [".text", ".globl _probe"], set()

        def emit(name, args, reference=""):
            rows.append([len(rows) + 1, name, *args])
            seen.add(name)
            asm.append(reference)

        emit("extern", ["external"])
        emit("utf8", ["message", "hello"])
        emit("const", ["constant", "12"])
        emit("data", ["storage", "34"])
        emit("func", ["probe"], "_probe:")
        emit("label", ["loop"], "Lloop:")
        emit("nop", [], "nop")
        emit("li", [3, 0], "movz x3, #0")
        emit("li", [4, 0xdead0000beef0000], "movz x4, #0xbeef, lsl #16\nmovk x4, #0xdead, lsl #48")
        emit("li", [5, -1], "movz x5, #65535\nmovk x5, #65535, lsl #16\nmovk x5, #65535, lsl #32\nmovk x5, #65535, lsl #48")
        emit("mov", [13, "zr"], "mov x13, xzr")
        emit("mov32", [13, 30], "mov w13, w30")
        emit("addi", ["sp", 29, 4080], "add sp, x29, #4080")
        emit("subi", [3, "sp", 4095], "sub x3, sp, #4095")
        emit("cmp", [4, 20], "cmp x4, x20")
        emit("cmp32", [4, 20], "cmp w4, w20")
        emit("cmpi", ["sp", 100], "cmp sp, #100")
        for name in ("add", "sub", "mul", "udiv", "sdiv", "and", "orr", "eor", "lsl", "lsr", "asr", "adds", "subs"):
            emit(name, [3, 9, 25], f"{name} x3, x9, x25")
        for name in ("add", "sub"):
            emit(name + "32", [3, 9, 25], f"{name} w3, w9, w25")
        emit("msub", [11, 10, 2, 15], "msub x11, x10, x2, x15")
        for name, mnemonic, reg, scale in (
            ("ld8", "ldrb", "w9", 1), ("ld16", "ldrh", "w9", 2), ("ld32", "ldr", "w9", 4),
            ("ld64", "ldr", "x9", 8), ("st8", "strb", "w9", 1), ("st16", "strh", "w9", 2),
            ("st32", "str", "w9", 4), ("st64", "str", "x9", 8), ("ld8s", "ldrsb", "x9", 1),
            ("ld16s", "ldrsh", "x9", 2), ("ld32s", "ldrsw", "x9", 4), ("vld", "ldr", "q9", 16),
            ("vst", "str", "q9", 16),
        ):
            offset = scale * 4095
            emit(name, [9, "sp", offset], f"{mnemonic} {reg}, [sp, #{offset}]")
        emit("addr", [7, "storage"], "adrp x7, _storage@PAGE\nadd x7, x7, _storage@PAGEOFF")
        emit("call", ["external"], "bl _external")
        emit("blr", [10], "blr x10")
        emit("br", [11], "br x11")
        emit("cbz", [3, "done"], "cbz x3, Ldone")
        emit("cbnz", [9, "loop"], "cbnz x9, Lloop")
        for cond in ("eq", "ne", "hs", "lo", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le"):
            emit("bif", [cond, "loop"], f"b.{cond} Lloop")
        emit("b", ["done"], "b Ldone")
        emit("enter", [0], "stp x29, x30, [sp, #-16]!\nmov x29, sp")
        emit("enter", [48], "stp x29, x30, [sp, #-16]!\nmov x29, sp\nsub sp, sp, #48")
        emit("leave", [], "mov sp, x29\nldp x29, x30, [sp], #16")
        for name, mnemonic in (("vadd4s", "add"), ("vsub4s", "sub"), ("vmul4s", "mul"),
                               ("vfadd4s", "fadd"), ("vfmul4s", "fmul")):
            emit(name, [31, 14, 27], f"{mnemonic}.4s v31, v14, v27")
        emit("vdup4s", [3, 8], "dup.4s v3, w8")
        for i in range(4):
            emit("vget4s", [6, 19, i], f"umov.s w6, v19[{i}]")
        emit("label", ["done"], "Ldone:")
        emit("ret", [], "ret")
        emit("end", [], ".data\n.globl _storage\n_storage: .byte 0x34")
        self.assertEqual(seen, set(BY_NAME))
        with tempfile.TemporaryDirectory() as folder:
            obj = Path(folder) / "reference.o"
            subprocess.run(["xcrun", "clang", "-target", "arm64-apple-macos11", "-x", "assembler",
                            "-c", "-", "-o", obj], input="\n".join(asm) + "\n", text=True, check=True)
            expected = text_section(obj.read_bytes())
        records = read_jsonl(b"".join(map(line_bytes, rows)))
        module = assemble(records)
        actual = text_section(object_bytes(module))
        self.assertEqual(len(actual), len(expected))
        for rec in records:
            if rec.id in module.spans:
                section, start, n = module.spans[rec.id]
                if section == "text":
                    with self.subTest(record=rec.id, op=rec.op.name):
                        self.assertEqual(actual[start:start+n], expected[start:start+n])
