# Native Sprig64 implementation plan

## First milestone

1. Establish a versioned source format with numeric opcodes and schema-typed operands. Provide mnemonic and numeric JSON Lines, permanent record IDs, filtered inspection, and transactional edits.
2. Resolve functions, scoped labels and data. Encode A64 words directly. Check operand classes, immediate alignment, symbol kinds, control-flow targets and branch reach.
3. Write a relocatable arm64 Mach-O object with code, constants, writable data, symbols and relocations. Link with Apple's ld and libSystem. Exercise native calls, an Apple frame record, and a small NEON kernel.
4. Build and run an argv-driven byte checksum utility on this Mac. Cross-check the encoder against Apple's assembler as an independent test, inspect the objects, and link a separately compiled caller.
5. Measure serialized bytes and warm file-load time with equal decoded records. Count full-program and local-edit authoring tokens separately with a named tokenizer. Record the method, results and limits.

## Next milestones and acceptance criteria

The first milestone passed on 2026-12-02 on the M1 MacBook Air. The native tests run an argv-driven executable, link independent modules, call a Sprig64 function from C, and compare the bytes emitted by every instruction operation with Apple's assembler. A packed program can be inspected, patched at one stable ID and executed with the changed result. Source and token measurements are recorded in the [benchmark report](measurements.md).

| Stage | Deliverable | Acceptance test |
| --- | --- | --- |
| Integer and vector coverage | More addressing modes, atomics, scalar FP, lane arrangements and conversions | Compare every encoding family to an independent assembler and run semantics tests on Apple Silicon |
| Typed ABI lowering | Function signatures, aggregate layout, register and stack argument assignment, variadic calls and unwind information | Call C from Sprig64 and Sprig64 from C across register exhaustion, aggregate returns and Darwin varargs |
| Systems language layer | Typed memory layouts, basic blocks, virtual registers, liveness and register allocation, retaining explicit machine operations | Compile a standalone file-processing utility and compare its output with a reference implementation |
| Toolchain scale | Object and library workflows, debug line tables, revision-aware multi-module tooling and version migration | Debug a record by ID across modules and rebuild unchanged modules reproducibly |
| GPT authoring evaluation | Fixed tasks, context and tokenizer, repeated sessions, instrumentation for tool calls and retries | Publish completion rates, input/output and repair tokens, wall time and native correctness against equivalent C or assembly tasks |

The archived Swift prototype is historical source. The active compiler owns the mapping from records to machine instructions and object bytes.
