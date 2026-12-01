"""Serialize an arm64 MH_OBJECT directly from a Sprig64 module."""
from dataclasses import dataclass
import struct

from .arm64 import PAGEOFF12


def aligned(value, boundary):
    return (value + boundary - 1) & -boundary


@dataclass
class Section:
    key: str
    segment: bytes
    name: bytes
    align_power: int
    flags: int = 0
    address: int = 0


def object_bytes(module):
    sections = [Section("text", b"__TEXT", b"__text", 2, 0x80000400)]
    defined = [(name, sym) for name, sym in module.symbols.items() if sym.section != "extern"]
    imports = [(name, sym) for name, sym in module.symbols.items() if sym.section == "extern"]
    used = {s.section for _, s in defined}
    if "const" in used:
        sections.append(Section("const", b"__TEXT", b"__const", 4))
    if "data" in used:
        sections.append(Section("data", b"__DATA", b"__data", 4))

    section_index = {s.key: i for i, s in enumerate(sections, 1)}
    segment_size = 0
    for s in sections:
        s.address = aligned(segment_size, 1 << s.align_power)
        segment_size = s.address + len(module.sections[s.key])

    # LC_SEGMENT_64 (with section_64 entries), LC_BUILD_VERSION, LC_SYMTAB, LC_DYSYMTAB.
    segcmd_size = 72 + 80 * len(sections)
    cmd_size = segcmd_size + 24 + 24 + 80
    data_off = aligned(32 + cmd_size, 16)
    reloc_off = aligned(data_off + segment_size, 8)
    sym_off = aligned(reloc_off + len(module.relocs) * 8, 8)
    symbols = defined + imports
    str_off = sym_off + len(symbols) * 16
    strings = bytearray(b"\0")
    symtab = bytearray()
    symbol_index = {}
    for i, (name, sym) in enumerate(symbols):
        symbol_index[name] = i
        index = section_index.get(sym.section, 0)
        value = sections[index - 1].address + sym.offset if index else 0
        symtab.extend(struct.pack("<IBBHQ", len(strings), 0x0f if index else 0x01, index, 0, value))
        strings.extend(b"_" + name.encode("ascii") + b"\0")
    strings.extend(bytes(-len(strings) % 8))

    header = struct.pack("<8I", 0xfeedfacf, 0x0100000c, 0, 1, 4, cmd_size, 0x2000, 0)
    commands = bytearray(struct.pack("<II16s4Q4I", 0x19, segcmd_size, b"", 0, segment_size,
                                     data_off, segment_size, 7, 7, len(sections), 0))
    for s in sections:
        count = len(module.relocs) if s.key == "text" else 0
        commands.extend(struct.pack("<16s16s2Q8I", s.name, s.segment, s.address, len(module.sections[s.key]),
                                    data_off + s.address, s.align_power, reloc_off if count else 0,
                                    count, s.flags, 0, 0, 0))
    commands.extend(struct.pack("<6I", 0x32, 24, 1, 11 << 16, 0, 0))
    commands.extend(struct.pack("<6I", 2, 24, sym_off, len(symbols), str_off, len(strings)))
    commands.extend(struct.pack("<20I", 0xb, 80, 0, 0, 0, len(defined), len(defined), len(imports), *([0] * 12)))

    out = bytearray(str_off + len(strings))
    out[:32] = header
    out[32:32 + cmd_size] = commands
    for s in sections:
        start = data_off + s.address
        payload = module.sections[s.key]
        out[start:start + len(payload)] = payload
    # Darwin object relocations are ordered by descending section offset.
    for i, reloc in enumerate(sorted(module.relocs, key=lambda r: r.offset, reverse=True)):
        index = symbol_index[reloc.symbol]
        if index >= 1 << 24 or reloc.offset >= 1 << 31:
            raise reloc.record.fault("relocation_range", "relocation exceeds Mach-O object limits")
        pcrel = int(reloc.kind != PAGEOFF12)
        fields = index | pcrel << 24 | 2 << 25 | 1 << 27 | reloc.kind << 28
        struct.pack_into("<iI", out, reloc_off + 8 * i, reloc.offset, fields)
    out[sym_off:str_off] = symtab
    out[str_off:] = strings
    return bytes(out)
