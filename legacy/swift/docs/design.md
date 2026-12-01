# Sprig64 design and implementation plan

The intended author is a code-generating model. It needs to construct programs without inferring punctuation or operator precedence, inspect compiler feedback, and correct a local mistake without rewriting surrounding code. Runtime performance matters once the program reaches the M1. These goals have distinct acceptance tests.

| Stage | Implementation decision | Verification in this release |
| --- | --- | --- |
| 1. Define the interchange | One source tree for prefix syntax and JSON. Form position determines the role of each child. Fixed argument order and canonical serialization produce repeatable edits. | Parse and serialize round trips, indexed replacements, malformed-input rejection and nesting boundaries. |
| 2. Provide a general-purpose type system | Lower declarations, expressions and control flow to Swift. Delegate overload selection, generic constraints, definite initialization, value semantics and actor isolation to its compiler. | Compile and execute generic protocols, associated types, mutable subscripts, recursive enums, closures, error paths and actors. Reject mutations of immutable bindings and incomplete conformances. |
| 3. Target the M1 | Use an explicit ARM64 deployment target and `apple-m1` CPU model. Expose typed vectors, lane construction and broadcast directly in the language. | Build a Mach-O ARM64 executable, run all supported lane widths, and inspect native instructions in a vector kernel. |
| 4. Close the editing loop | Track source file, line, column and tree path through generated Swift. Emit newline-delimited JSON diagnostics and provide a single-subtree replacement command. | Locate an undefined identifier inside a nested expression, substitute a new operand, round-trip through JSON, and run the result. |
| 5. Support real programs | Import native modules, build multi-file executables and separately compiled dynamic libraries, and forward process arguments and exit status. | Link a client with a compiled Sprig64 library. Run a UTF-8 file utility with valid input, missing arguments and unreadable or malformed input. |

## Execution model

The frontend runs in Python and accepts only the defined structural forms. Its intermediate Swift text is a compiler backend interface. The native toolchain resolves and optimizes that text, then links the binary against the appropriate native runtimes. Data layout, ARC for class instances, collection copy-on-write behavior, scheduling, and checked or wrapping arithmetic follow Swift conventions. The actor example uses native child tasks. The vector example uses native SIMD types.

`(vec Float 4)` in a type position denotes a four-lane float vector. `(vec Float 1 2 3 4)` constructs the lanes and `(splat Float 4 2)` broadcasts a scalar. Widths above a hardware vector register can lower to several instructions. Instruction choice depends on types, optimization, and the surrounding computation.

## Scope of version 0.1

The JSON vocabulary and two reference tables define the supported syntax. Swift macros, custom operator declarations, a package registry, and source-level debugging in Sprig64 are outside the current surface. Libraries use the local toolchain's module format. The language delegates strictness of concurrency diagnostics to the installed compiler's default language mode. This release targets macOS CPU programs. GPU and Neural Engine kernels require their own programming interfaces.

The structural repair and instruction tests verify specific capabilities. Comparative model token use, authoring success rate, and application speed relative to hand-authored Swift are open measurement questions.
