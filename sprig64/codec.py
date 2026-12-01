"""Canonical binary source and JSON Lines interchange for the same records."""
from dataclasses import dataclass, field
import json
import re
import struct

from .errors import Fault
from .isa import BY_ID, BY_NAME, CONDS, ONE_BYTE, SCALES, STRINGS, TYPES, Op


MAGIC = b"S64\0"
VERSION = 1
HEADER = struct.Struct("<4sHHI")
U32 = (1 << 32) - 1
U64 = (1 << 64) - 1
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
HEX = re.compile(r"(?:[a-fA-F0-9]{2})*\Z")
REGISTER = re.compile(r"([xv])(0|[1-9][0-9]?)\Z")


@dataclass
class Record:
    id: int
    op: Op
    args: tuple
    where: dict = field(compare=False, repr=False)

    def fault(self, code, message, operand=None):
        error = Fault(code, message, record=self.id, op=self.op.name, **self.where)
        if operand is not None:
            error.at(operand=operand, role=self.op.fields[operand][0])
        return error


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def record_id(value):
    if not integer(value, 1, U32):
        raise Fault("record_id", "record ID must be an integer from 1 through 4294967295")
    return value


def normalize(kind, value):
    if kind in ("x", "xz", "base", "v"):
        if isinstance(value, str):
            if (kind == "xz" and value in ("zr", "xzr")) or (kind == "base" and value == "sp"):
                return 31
            match = REGISTER.fullmatch(value)
            if match and match[1] == ("v" if kind == "v" else "x"):
                value = int(match[2])
                if value == 31 and kind != "v":
                    raise Fault("operand", "spell register 31 as sp or zr according to its role")
        if integer(value, 0, 31):
            if kind != "v" and value == 18:
                raise Fault("operand", "Apple reserves x18")
            if kind != "x" or value != 31:
                return value
    elif kind == "cond":
        if value in CONDS:
            return CONDS.index(value)
        if integer(value, 0, len(CONDS) - 1):
            return value
    elif kind == "lane" and integer(value, 0, 3):
        return value
    elif kind == "word" and integer(value, -(1 << 63), U64):
        return value & U64
    elif kind == "u12" and integer(value, 0, 4095):
        return value
    elif kind == "frame" and integer(value, 0, 4080) and value % 16 == 0:
        return value
    elif kind in SCALES:
        scale = SCALES[kind]
        if integer(value, 0, 4095 * scale) and value % scale == 0:
            return value
    elif kind == "name" and isinstance(value, str) and IDENT.fullmatch(value):
        return value
    elif kind == "text" and isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise Fault("operand", "text contains an unpaired Unicode surrogate") from None
        return value
    elif kind == "bytes" and isinstance(value, str) and HEX.fullmatch(value):
        return bytes.fromhex(value)
    raise Fault("operand", TYPES[kind])


def json_lines(data):
    for line, raw in enumerate(data.split(b"\n"), 1):
        if not raw.strip():
            continue
        try:
            yield line, json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as error:
            raise Fault("json", error.msg, line=line, column=error.colno) from None
        except (UnicodeError, ValueError, RecursionError) as error:
            raise Fault("json", str(error), line=line) from None


def from_row(row, where):
    if not isinstance(row, list) or len(row) < 2:
        raise Fault("record", "expected [record_id, opcode, ...operands]", **where)
    try:
        rid = record_id(row[0])
        key = row[1]
        if type(key) is int:
            op = BY_ID.get(key)
        elif isinstance(key, str):
            op = BY_NAME.get(key)
        else:
            op = None
        if op is None:
            raise Fault("opcode", f"unknown opcode {key!r}", record=rid)
        if len(row) != 2 + len(op.fields):
            raise Fault("arity", f"expected {len(op.fields)} operands, got {len(row) - 2}",
                        record=rid, op=op.name)
        args = []
        for i, (role, kind) in enumerate(op.fields):
            try:
                args.append(normalize(kind, row[i + 2]))
            except Fault as error:
                raise error.at(record=rid, op=op.name, operand=i, role=role)
        return Record(rid, op, tuple(args), where)
    except Fault as error:
        raise error.at(**where)


def unique(records):
    seen = set()
    for rec in records:
        if rec.id in seen:
            raise rec.fault("duplicate_id", f"duplicate record ID {rec.id}")
        seen.add(rec.id)
    return records


def read_jsonl(data):
    return unique([from_row(row, {"line": line, "index": i})
                   for i, (line, row) in enumerate(json_lines(data))])


def as_row(rec, numeric=False):
    row = [rec.id, rec.op.id if numeric else rec.op.name]
    for (_, kind), value in zip(rec.op.fields, rec.args):
        if kind == "bytes":
            value = value.hex()
        elif not numeric:
            if kind == "v":
                value = f"v{value}"
            elif kind in ("x", "xz", "base"):
                value = ("sp" if kind == "base" else "zr") if value == 31 else f"x{value}"
            elif kind == "cond":
                value = CONDS[value]
        row.append(value)
    return row


def line_bytes(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8", "backslashreplace")


def jsonl(records, numeric=False):
    return b"".join(line_bytes(as_row(r, numeric)) for r in records)


def put_uint(out, value):
    while value >= 128:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)


def pack(records):
    out = bytearray(HEADER.pack(MAGIC, VERSION, 0, len(records)))
    for rec in records:
        put_uint(out, rec.id)
        out.append(rec.op.id)
        for (_, kind), value in zip(rec.op.fields, rec.args):
            if kind in ONE_BYTE:
                out.append(value)
            elif kind in STRINGS:
                data = value if kind == "bytes" else value.encode("utf-8")
                if len(data) > U32:
                    raise rec.fault("length", "operand exceeds 32-bit length")
                put_uint(out, len(data))
                out.extend(data)
            else:
                put_uint(out, value)
    return bytes(out)


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = HEADER.size

    def byte(self):
        if self.pos == len(self.data):
            raise Fault("truncated", "unexpected end of binary source", offset=self.pos)
        value = self.data[self.pos]
        self.pos += 1
        return value

    def uint(self, bits):
        start = self.pos
        value = 0
        for shift in range(0, bits, 7):
            b = self.byte()
            value |= (b & 127) << shift
            if b < 128:
                if value >= 1 << bits or (shift and b == 0):
                    break
                return value
        raise Fault("varint", f"invalid or noncanonical u{bits} varint", offset=start)

    def operand(self, kind):
        if kind in ONE_BYTE:
            return normalize(kind, self.byte())
        if kind not in STRINGS:
            return normalize(kind, self.uint(64 if kind == "word" else 32))
        size = self.uint(32)
        start = self.pos
        if size > len(self.data) - start:
            raise Fault("truncated", "operand extends beyond end of file", offset=start)
        self.pos += size
        raw = self.data[start:self.pos]
        if kind == "bytes":
            return raw
        try:
            value = raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise Fault("utf8", "invalid UTF-8", offset=start + error.start) from None
        return normalize(kind, value) if kind == "name" else value


def unpack(data):
    if len(data) < HEADER.size:
        raise Fault("header", "incomplete binary header", offset=len(data))
    magic, version, flags, count = HEADER.unpack_from(data)
    if magic != MAGIC:
        raise Fault("magic", "expected Sprig64 binary magic", offset=0)
    if version != VERSION or flags:
        raise Fault("version", f"unsupported version {version} or flags {flags}", offset=4 if version != VERSION else 6)
    reader = Reader(data)
    records = []
    for i in range(count):
        where = {"index": i, "offset": reader.pos}
        rid = None
        try:
            rid = record_id(reader.uint(32))
            op_offset = reader.pos
            opcode = reader.byte()
            op = BY_ID.get(opcode)
            if op is None:
                raise Fault("opcode", f"unknown opcode {opcode}", offset=op_offset)
            args = []
            for n, (role, kind) in enumerate(op.fields):
                start = reader.pos
                try:
                    args.append(reader.operand(kind))
                except Fault as error:
                    raise error.at(op=op.name, operand=n, role=role, offset=start)
            records.append(Record(rid, op, tuple(args), where))
        except Fault as error:
            raise error.at(record=rid, **where)
    if reader.pos != len(data):
        raise Fault("trailing", "bytes follow the declared record count", offset=reader.pos)
    return unique(records)


def is_binary(data, path):
    return data.startswith(MAGIC) or str(path).lower().endswith(".s64")


def decode(data, path):
    return unpack(data) if is_binary(data, path) else read_jsonl(data)
