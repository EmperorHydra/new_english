# Sprig64 for Apple Silicon

Sprig64 is a register-level systems language for GPT-authored native programs. A model submits one structured record per instruction or declaration. The tool packs those records into a versioned binary source file, resolves symbols, encodes A64 instructions and writes a relocatable Mach-O object. Apple's `ld` links the executable against libSystem. Python 3.9 or later runs the development tools. The resulting executable runs directly on Apple Silicon.

## Run the verified example

If you haven't cloned the repository yet, run these commands:

```sh
git clone https://github.com/EmperorHydra/new_english.git
cd new_english
```

From the repository root, run:

```sh
./sprig run examples/sumbytes.s64 -- ABC
```

The result is `198` followed by a newline. The program reads `argv[1]`, sums its UTF-8 bytes, converts the sum to decimal in a stack buffer, and calls the system `write` function. An empty argument prints `0`. An incorrect argument count prints usage on stderr and returns status 2.

```sh
./sprig pack examples/sumbytes.jsonl -o build/sumbytes.s64
./sprig check build/sumbytes.s64
./sprig obj build/sumbytes.s64 -o build/sumbytes.o
./sprig build build/sumbytes.s64 -o build/sumbytes
./build/sumbytes 'café'
```

The last command prints `662`. The packed and text examples produce byte-identical object files. `obj` uses the built-in encoder and object writer. `build` and `run` also require the macOS Command Line Tools.

## Author and edit

Each JSON array has the form `[record_id, opcode, ...operands]`. IDs are chosen by the author and stay attached to their records when neighboring records move. The registry accepts mnemonics and numeric opcodes. For example, `[20,"li","x0",42]` and `[20,16,0,42]` specify the same constant load.

```sh
./sprig spec --index
./sprig spec li
./sprig spec abi
./sprig inspect build/sumbytes.s64 --id 32 --context 1
./sprig edit build/sumbytes.s64 examples/start-at-one.patch.jsonl -o build/seeded.s64
./sprig run build/seeded.s64 -- ABC
```

The last command prints `199`. The patch is the single record `["replace",32,"li","x0",1]`. It changes the accumulator's initial value. For edits against a shared file, `check` supplies the source digest accepted by `edit --expect`.

### Repair a located error

```sh
mkdir -p build
printf '%s\n' '[1,"func","main"]' '[20,"li","v0",42]' '[30,"ret"]' '[40,"end"]' > build/answer.jsonl
./sprig check build/answer.jsonl
```

The error on stderr identifies `record=20`, `operand=0`, `role="dst"` and `line=2`. The `li` destination belongs to the general register bank. Read and replace just that record.

```sh
./sprig inspect build/answer.jsonl --id 20
printf '%s\n' '["replace",20,"li","x0",42]' | ./sprig edit build/answer.jsonl - -o build/answer.s64
./sprig run build/answer.s64
echo "$?"
```

The exit status is `42`. A batch can replace, insert and delete multiple records in one transaction. The tool validates the whole result before publishing it. The [agent guide](AGENTS.md) describes the editing protocol.

## Native surface

| Area | Implemented in v1 |
| --- | --- |
| Registers and arithmetic | Explicit integer, stack, zero and vector register operands. 64-bit constants, integer ALU, multiply, signed and unsigned division, shifts, comparisons, selected 32-bit operations |
| Memory | Byte, halfword, word, doubleword and 128-bit vector loads and stores. Signed and zero extension, scaled byte offsets, read-only constants, writable globals and symbol addresses |
| Control flow | Function-local labels, conditional and unconditional branches, zero tests, direct and indirect calls, indirect branches and return |
| Native ABI | Exported functions and globals, imports, stack-frame entry and exit, explicit register arguments and results, multi-module linking and C-callable objects |
| SIMD | Four-lane 32-bit integer arithmetic, binary32 add and multiply, broadcasts, lane extraction and 128-bit memory transfers |

```sh
./sprig run examples/vector-main.jsonl examples/dot4.jsonl
echo "$?"
./sprig listing examples/dot4.jsonl --id 4
```

The two modules compute a four-lane dot product and return `42`. `listing` shows the encoded word for the vector multiply. A native test also links this function to a separately compiled C caller.

## Commands

| Command | Result |
| --- | --- |
| `spec [query] [--index]` | Discover opcodes, type constraints, the `abi` group or the `edit` protocol |
| `pack SOURCE -o FILE` | Validate and serialize a canonical `.s64` module |
| `unpack SOURCE [--numeric] [-o FILE]` | Emit canonical mnemonic or numeric JSON Lines |
| `inspect SOURCE --id N [--context K]` | Return a record and K neighbors on each side |
| `check SOURCE` | Validate one module, resolve local symbols and branches, report its digest and code size |
| `edit SOURCE PATCH [-o FILE] [--expect SHA256]` | Apply JSON-line edits atomically, in place by default |
| `listing SOURCE [--id N] [--context K]` | Map records to section offsets, native words and link relocations |
| `obj SOURCE -o FILE` | Write an ARM64 Mach-O `.o` suitable for a native linker |
| `build SOURCE... -o FILE` | Link one or more modules with an exported `main` |
| `run SOURCE... [-- ARG...]` | Link, execute, forward arguments and return the child's exit status |
| `bench SOURCE [--patch FILE] [--context FILE]` | Measure serialized bytes and load time. Tokenizer options enable separate authoring counts |

Inputs can be `.s64` or UTF-8 JSON Lines. A single `-` selects stdin or stdout for record and object streams. Compiler diagnostics are JSON on stderr with a stable code and the available source coordinates.

## Measurements and further work

On the development M1, the checksum module occupied 386 bytes packed, 874 bytes as compact numeric JSON Lines and 1,281 bytes with mnemonics. Median warm source loads were 104, 124 and 136 µs respectively. The one-record patch occupied 12 `o200k_base` tokens. Measurements, input-context costs and commands to reproduce them are in the [benchmark report](docs/measurements.md).

This milestone exposes physical registers directly. Authors manage register lifetimes, memory and calling conventions. The next stages add typed function signatures, ABI lowering, data layouts, register allocation and further instruction families. See the [implementation plan](docs/plan.md) and the [binary and native format reference](docs/format.md).

Run `python3 -m unittest discover -s tests -v` from this directory. The native checks use Apple's assembler as an independent encoding oracle, inspect relocations and signing, and execute real programs on the M1. The previous Python-to-Swift implementation and its examples are preserved under [legacy/swift](legacy/swift/README.md).
