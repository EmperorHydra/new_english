# Sprig64 v1 format and execution model

The program is an ordered sequence of records. A stable record ID identifies each declaration or instruction within its module. Operand types come from the opcode's schema. The registry supplies the same definitions to the packer, text importer, binary reader, checker and encoder. Query the current registry with `./sprig spec --index` and `./sprig spec OPCODE`.

## Structured interchange

One UTF-8 JSON array occupies each nonblank line. The first two elements are the ID and opcode, followed by operands in schema order. IDs range from 1 through 4,294,967,295. The opcode can be a mnemonic or its integer ID. Both register names and numeric register indexes are accepted. JSON numbers used for integer operands must be integers. Full 64-bit decimal values require an integer-preserving JSON producer.

```jsonl
[90,"ld64","x0","sp",8]
[91,22,0,0,1]
```

Record 90 loads eight bytes at `sp + 8`. Record 91 adds `x1` to `x0`. Physical file order determines layout even if the IDs decrease. `unpack` prints named records by default. `unpack --numeric` prints numeric opcodes, register indexes and condition codes. Names of symbols and labels remain strings in both views.

## Binary layout

| Field, in file order | Encoding |
| --- | --- |
| Magic | Four bytes `53 36 34 00` |
| Version | Little-endian `u16` equal to 1 |
| Flags | Little-endian `u16` equal to 0 |
| Record count | Little-endian `u32` |
| Each record | Unsigned LEB128 record ID, one opcode byte, then the schema's operands |

Records follow immediately after the 12-byte header. The count determines the end of the stream. The reader rejects excess bytes, incomplete fields, unsupported versions and flags, unknown opcodes, duplicate IDs, invalid operands and overlong integer encodings.

| Operand | Wire encoding and meaning |
| --- | --- |
| `x`, `xz`, `base`, `v`, `cond`, `lane` | One unsigned byte. The schema selects the register bank or enum domain |
| `u12`, `frame`, `offN` | Canonical unsigned LEB128 within a `u32`, then the opcode-specific range and alignment constraint |
| `word` | Canonical unsigned LEB128 within a `u64`. Negative text literals through −2⁶³ normalize to their 64-bit two's-complement pattern |
| `name`, `text` | ULEB128 `u32` byte length and exact UTF-8 bytes. Names must match `[A-Za-z_][A-Za-z0-9_]*` |
| `bytes` | ULEB128 `u32` length and raw bytes. The JSON representation is an even-length hexadecimal string |

ULEB128 stores the least significant seven bits first. Bit 7 marks a following byte. Zero occupies one byte. In the following complete single-record encoding, ID 42 has opcode 16, destination `x3` and immediate 300. This table entry illustrates the wire codec. An executable also needs the enclosing function and return records.

```text
53 36 34 00  01 00  00 00  01 00 00 00   2a 10 03 ac 02
```

The v1 reader has a closed opcode vocabulary. Future incompatible layouts require a version change. Canonical packing makes identical normalized records byte-identical. Text spacing, register aliases and signed spelling of a bit pattern can differ after a round trip.

## Functions, registers and data

`func name` binds an exported function at the current text offset. Each function must end with `ret`, `br` or `b` followed by `end`. A branch to a label binds to the first native instruction after the label. Forward and backward references are resolved after sizing variable-length operations. A function can reuse a label spelling from another function. Calls reference functions via module-level symbols.

`li` emits one MOVZ and as many MOVK instructions as needed for the nonzero 16-bit halfwords. `addr` emits ADRP and ADD with linker relocations. Most other machine operations encode one little-endian 32-bit A64 word. `listing` reports instruction words as conventional eight-digit hex plus section-relative byte offsets. A listing of an object shows placeholders at locations that the linker fixes.

Integer operations use the X register view unless the operation selects a narrower width. `mov32`, `add32` and `sub32` clear the upper half of the destination. `xz` permits `zr` or `xzr`. `base` permits `sp`. Numeric 31 selects the meaning defined by that operand's type. The checker reserves general register 18 for Apple. Vector register 18 is available.

All memory offsets are byte counts. The unsigned offset must be divisible by the transfer size and the scaled value must fit 12 bits. For other addresses, compute the base in a register. `ld8`, `ld16` and `ld32` zero-extend. `ld8s`, `ld16s` and `ld32s` sign-extend to 64 bits. The record type controls the memory operation. At runtime the author is responsible for valid addresses, access permissions and lifetimes.

Module-level `utf8` and `const` allocate read-only bytes. `data` allocates writable initialized bytes. Each definition starts at a 16-byte aligned address. An explicit `\u0000` in a text operand supplies a C string terminator. `addr` takes the address of code or data defined in the current module. `extern` declares a callable symbol resolved at link time.

## Apple ARM64 calls

Fixed-prototype integer and pointer arguments use `x0` through `x7` as available. A 64-bit integer or pointer result uses `x0`. For a C `int`, consume the low 32 bits. Direct `call` and indirect `blr` set `x30`. A returning non-leaf function preserves its incoming return address. Integer registers `x19` through `x28` and the frame pointer `x29` are callee-saved. The linker can use `x16` and `x17` during calls. Apple reserves `x18`, uses `x29` for the frame chain, and requires 16-byte stack alignment. [Apple ARM64 ABI](https://developer.apple.com/documentation/xcode/writing-arm64-code-for-apple-platforms) and [Arm procedure call standard](https://github.com/ARM-software/abi-aa/blob/main/aapcs64/aapcs64.rst).

`enter n` pushes the previous `x29` and `x30` as a 16-byte pair, sets `x29` to that frame record and allocates `n` additional stack bytes. The local area is addressed from `sp`. `n` is a multiple of 16 between 0 and 4080. `leave` resets `sp` from `x29` and pops the pair. `ret` is a separate record. A function that uses further callee-saved registers must save and restore them itself. Authors manage argument placement, stack balance and register liveness. Structural checks cover operand and reference validity.

## Mach-O and linking

The writer produces `MH_MAGIC_64` / `CPU_TYPE_ARM64` / `MH_OBJECT` with `MH_SUBSECTIONS_VIA_SYMBOLS`. Native words occupy `__TEXT,__text`. Constants and writable data occupy `__TEXT,__const` and `__DATA,__data` when used. Definitions precede imports in the `nlist_64` symbol table. Mach-O symbols carry the platform's leading underscore. Source records use C spellings such as `write`.

| Source reference | Relocation or resolution |
| --- | --- |
| `b` | Resolved locally, signed 26-bit instruction displacement |
| `bif`, `cbz`, `cbnz` | Resolved locally, signed 19-bit instruction displacement |
| `call` | `ARM64_RELOC_BRANCH26` against a function symbol |
| `addr` | `ARM64_RELOC_PAGE21` on ADRP and `ARM64_RELOC_PAGEOFF12` on ADD |

Relocations carry the symbol-table index and appear in descending text-offset order. Section and symbol addresses in the object are internal layout values. The final address depends on the linker and loader. The load commands cover sections, build version, normal symbols and dynamic symbol partitions. [Apple’s ARM64 relocation definitions](https://github.com/apple-oss-distributions/xnu/blob/main/EXTERNAL_HEADERS/mach-o/arm64/reloc.h).

For `build`, the driver writes one object per module and invokes `xcrun --sdk macosx ld` with `-arch arm64`, an 11.0 minimum deployment version, the installed SDK, `-e _main` and `-lSystem`. For use with a C program or other system libraries, `obj` exposes the linker input directly. The M1 verification includes a C caller and a separate-module Sprig64 caller.
