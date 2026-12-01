# Editing a program as data

`./sprig ast FILE` prints a JSON array containing one element per top-level form. Each nested array represents a list in the source. Its first element is the form head. A JSON string represents an atom, including a number or identifier. An object with a single `s` field represents a string literal.

For example, this source defines two constants.

```lisp
(let count Int (+ 3 4))
(let label String "count")
```

Its tree contains the identifier `count` and the literal `"count"` in distinct forms.

```json
[
  ["let", "count", "Int", ["+", "3", "4"]],
  ["let", "label", "String", {"s": "count"}]
]
```

`./sprig from-ast FILE.json` writes canonical Sprig64 source to stdout. This serializes one form per line, removes comments and escapes Unicode in string literals. Atoms must be nonempty and cannot contain whitespace, parentheses, semicolons or double quotes. Both atoms and strings must contain valid Unicode scalar values. Tree operations accept up to 100,000 nodes and 128 nested lists. The outer JSON array groups the forms and does not count toward either limit.

## Replace an expression

Paths use zero-based decimal indexes separated by dots. The first index chooses a top-level form. Each subsequent index chooses a child, counting the head as child zero. In the example, `0.3` selects `(+ 3 4)`, `0.3.0` selects `+` and `0.3.2` selects `4`.

If the example is saved as `counts.sg`, this command changes the final operand to `8` and writes the resulting program to stdout.

```sh
./sprig replace counts.sg 0.3.2 '8'
```

```lisp
(let count Int (+ 3 8))
(let label String "count")
```

A replacement can contain any single form, including a whole declaration. Tree edits validate syntax and size. Run `./sprig check` on the resulting file to validate language forms and types.
