import struct
import unittest

from sprig64.arm64 import assemble, relative_branch
from sprig64.codec import HEADER, MAGIC, U32, as_row, jsonl, line_bytes, pack, read_jsonl, unpack
from sprig64.errors import Fault
from sprig64.isa import BY_ID, describe


def records(*rows):
    return read_jsonl(b"".join(map(line_bytes, rows)))


class RecordTests(unittest.TestCase):
    def test_golden_wire_and_aliases(self):
        original = records([42, "li", "x3", 300])
        golden = bytes.fromhex("53363400 0100 0000 01000000 2a 10 03 ac02")
        self.assertEqual(pack(original), golden)
        self.assertEqual(unpack(golden), original)
        self.assertEqual(jsonl(original, True), b"[42,16,3,300]\n")
        self.assertEqual(jsonl(original), b'[42,"li","x3",300]\n')

    def test_canonical_round_trip(self):
        rs = records([U32, "li", 30, -1], [3, "utf8", "msg", "中\n\0"],
                     [55, "data", "blob", "00FaFF"], [1, "vget4s", "zr", "v31", 3],
                     [97, "subi", "sp", 31, 0], [12, "bif", "le", "loop"])
        binary = pack(rs)
        self.assertEqual(as_row(unpack(binary)[0])[-1], 2**64 - 1)
        self.assertEqual(as_row(rs[2])[-1], "00faff")
        self.assertEqual(unpack(binary), rs)
        for numeric in (True, False):
            self.assertEqual(pack(read_jsonl(jsonl(rs, numeric))), binary)

    def test_numeric_mnemonic_spec_agree(self):
        self.assertEqual(describe("16"), describe("li"))
        index = describe(index=True)["groups"]
        self.assertEqual(sum(map(len, index.values())), len(BY_ID))
        self.assertIn([16, "li"], index["integer"])

    def test_filename_independent_text_locations(self):
        with self.assertRaises(Fault) as exc:
            read_jsonl(b'\n[11,"func","f"]\n[90,"ld64","x1","sp",3]\n')
        error = exc.exception.detail
        self.assertEqual((error["line"], error["index"], error["record"], error["operand"], error["role"]),
                         (3, 1, 90, 2, "offset"))
        with self.assertRaises(Fault) as exc:
            read_jsonl(b"[1, \n")
        self.assertEqual(exc.exception.detail["column"], 5)

    def test_bad_ids_and_operand_types(self):
        for row in ([True, "ret"], [0, "ret"], [U32 + 1, "ret"], [1, True], [1, {}],
                    [1, "li", True, 0], [1, "li", "x18", 1], [1, "li", "x31", 1],
                    [1, "li", "sp", 1], [1, "li", 0, 2**64], [1, "li", 0, -(2**63) - 1],
                    [1, "vld", "x1", 0, 0], [1, "st8", 0, "zr", 0],
                    [1, "ld32", 0, 0, 16384], [1, "addi", 0, 0, -1], [1, "enter", 8],
                    [1, "const", "a", "0"], [1, "func", "a-b"], [1, "ret", 0], [1, "vget4s", 0, 0, 4]):
            with self.subTest(row=row), self.assertRaises(Fault):
                records(row)
        with self.assertRaises(Fault) as exc:
            records([1, "ret"], [1, "end"])
        self.assertEqual(exc.exception.detail["index"], 1)

    def test_binary_boundaries_and_damage_locations(self):
        data = pack(records([155, "utf8", "msg", "hello"], [2, "ret"]))
        for stop in range(len(data)):
            with self.subTest(stop=stop), self.assertRaises(Fault):
                unpack(data[:stop])
        header = HEADER.pack(MAGIC, 1, 0, 1)
        for raw, code, offset in (
            (b"WRNG" + data[4:], "magic", 0), (data[:4] + b"\x02" + data[5:], "version", 4),
            (data[:6] + b"\x01" + data[7:], "version", 6), (data + b"\0", "trailing", len(data)),
            (header + b"\x81\x00", "varint", 12), (header + b"\x01\xff", "opcode", 13),
            (header + b"\x01\x10\x12\x01", "operand", 14),
            (header + b"\x01\x05\x01a\x01\xff", "utf8", 17),
            (header + b"\x01\x10\x00" + b"\xff"*9 + b"\x02", "varint", 15),
        ):
            with self.subTest(code=code, offset=offset), self.assertRaises(Fault) as exc:
                unpack(raw)
            self.assertEqual((exc.exception.detail["code"], exc.exception.detail["offset"]), (code, offset))
        duplicate = HEADER.pack(MAGIC, 1, 0, 2) + b"\x01\x47\x01\x47"
        with self.assertRaises(Fault) as exc:
            unpack(duplicate)
        self.assertEqual(exc.exception.detail["offset"], 14)

    def test_function_scope_and_references(self):
        bad = [
            ([[1, "ret"]], "scope", 1),
            ([[1, "func", "f"], [2, "ret"]], "scope", 1),
            ([[1, "func", "f"], [2, "end"]], "empty_function", 2),
            ([[1, "func", "f"], [2, "nop"], [3, "end"]], "fallthrough", 2),
            ([[1, "func", "f"], [2, "b", "missing"], [3, "end"]], "unknown_label", 2),
            ([[1, "func", "f"], [2, "extern", "g"]], "scope", 2),
            ([[1, "func", "f"], [2, "label", "a"], [3, "label", "a"]], "duplicate_label", 3),
            ([[1, "func", "f"], [2, "ret"], [3, "end"], [4, "extern", "f"]], "duplicate_symbol", 4),
        ]
        for decl, use, code in (([1, "data", "n", "00"], ["call", "n"], "symbol_kind"),
                                ([1, "extern", "g"], ["addr", 0, "g"], "symbol_kind"),
                                ([1, "extern", "g"], ["call", "unknown"], "unknown_symbol")):
            bad.append(([decl, [2, "func", "f"], [3, *use], [4, "ret"], [5, "end"]], code, 3))
        for rows, code, rid in bad:
            with self.subTest(rows=rows), self.assertRaises(Fault) as exc:
                assemble(records(*rows))
            self.assertEqual((exc.exception.detail["code"], exc.exception.detail["record"]), (code, rid))

    def test_local_labels_and_variable_length_li(self):
        rows = [[1, "func", "f"], [2, "label", "loop"], [3, "li", 1, 0x123400005678],
                [4, "cbnz", 1, "loop"], [5, "ret"], [6, "end"],
                [7, "func", "g"], [8, "label", "loop"], [9, "b", "loop"], [10, "end"]]
        code = assemble(records(*rows)).sections["text"]
        self.assertEqual(struct.unpack_from("<I", code, 8)[0], 0xb5ffffc1)
        self.assertEqual(struct.unpack_from("<I", code, 16)[0], 0x14000000)

    def test_signed_branch_limits(self):
        for row, bits in (([1, "b", "far"], 26), ([1, "bif", "ne", "far"], 19), ([1, "cbz", 3, "far"], 19)):
            rec, = records(row)
            limit = 4 * (1 << (bits - 1))
            relative_branch(rec, limit, 0)
            relative_branch(rec, 0, limit - 4)
            for pc, target in ((0, limit), (limit + 4, 0)):
                with self.assertRaises(Fault) as exc:
                    relative_branch(rec, pc, target)
                self.assertEqual(exc.exception.detail["record"], 1)
