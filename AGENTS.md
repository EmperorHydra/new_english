# Authoring native Sprig64

Work from this directory. Use `./sprig spec --index` for a compact vocabulary. Use `./sprig spec NAME` or `./sprig spec NUMBER` for exact roles, operand order and constraints. `./sprig spec abi` gives the Apple register convention. `./sprig spec edit` gives the patch shapes.

## Create

Submit UTF-8 JSON Lines on stdin to `./sprig pack - -o build/program.s64`. A complete executable module returning 42 is four records.

```jsonl
[1,"func","main"]
[2,"li","x0",42]
[3,"ret"]
[4,"end"]
```

Choose unique positive 32-bit record IDs. Their numeric order has no semantic effect. Instructions execute in file order. Branches name labels scoped to the enclosing function. Symbol definitions and imports can appear before or after uses. Every function ends with an explicit `end` after a terminator.

## Inspect and repair

1. Run `./sprig check FILE`. An error includes a code and the available file, record ID, opcode, index and operand role. Text locations add a one-based line. Binary locations add a byte offset. Record indexes and operand indexes start at zero.
2. Request `./sprig inspect FILE --id ID --context 1`. Text inspection also works on syntactically valid JSON rows with invalid operands. `./sprig listing FILE --id ID` shows the native words of an encodable module.
3. Send one JSON array per line to `./sprig edit FILE -`. Use a separate `-o` path for a variant. `.s64` selects packed output, `.jsonl` selects canonical named JSON Lines, and other suffixes preserve the input format.
4. For a revision-dependent change, pass the `sha256` printed by `check` as `--expect DIGEST`. Edits to the same source serialize and each publish uses an atomic rename.
5. Run `./sprig run FILE -- ARG...`. Program stdout, stderr and exit status pass through.

| Action | JSON shape |
| --- | --- |
| Replace contents, keep ID | `["replace",id,opcode,...operands]` |
| Insert before an anchor | `["before",anchor,[new_id,opcode,...operands]]` |
| Insert after an anchor | `["after",anchor,[new_id,opcode,...operands]]` |
| Remove by ID | `["delete",id]` |

Patch actions run in sequence. An insertion may refer to an anchor added earlier in the transaction. The resulting module must have unique IDs, valid operands and resolvable local references. On repair of invalid JSONL operands, the source only needs parseable rows with unique IDs. Fix malformed JSON syntax at the reported line and column first. A damaged binary reports the position where decoding failed.

For a fixed-prototype native call, set argument registers and declare the imported function with `extern` using its C spelling. A returning non-leaf function must preserve its return address. Use `enter` and `leave` for an Apple frame record. Keep live caller-saved values across a call on the stack or in properly preserved callee-saved registers. The checksum example shows outgoing `write` arguments, an aligned stack buffer and two return paths.

The active source format is specified in [docs/format.md](docs/format.md). The archived implementation has its own instructions under `legacy/swift`.
