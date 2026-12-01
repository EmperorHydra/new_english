# Sprig64

Sprig64 is a general-purpose, statically typed language for machine-authored programs on Apple Silicon. The source is an ordered tree of prefix forms. A generator can emit either that syntax or its JSON representation, type-check it, and use diagnostic paths to replace a single subtree. The compiler builds native executables and reusable libraries tuned for Apple M1.

## Run it

From this directory, using Python 3.9 or later and Apple's Command Line Tools with Swift 5.8 or later:

```sh
./sprig run examples/dot.sg
./sprig build examples/dot.sg -o build/dot
./build/dot
./sprig asm examples/dot.sg
```

The dot product prints `20.0`. The native target is `arm64-apple-macosx12.0`, with `-target-cpu apple-m1`. Release builds use whole-module optimization. On the development M1, the emitted `dot4` contains `fmul.4s` for its four floating-point lane multiplications. The generated executable runs directly with Apple's system runtimes. Python and the compiler are build-time tools.

## Author a program

```lisp
(fn squared (params (p _ x Int)) Int (do (return (* x x))))
(eval (call print (call squared 9)))
```

`./sprig spec` exports the vocabulary as JSON. `./sprig spec expr` narrows it to expression forms. `./sprig check --json FILE.sg` reports type and syntax diagnostics on stderr. A successful check exits with status zero. Swift diagnostic wording depends on the installed toolchain.

For a concrete repair, the undefined name in `(eval (call print (+ 1 missing)))` produces an error at tree path `0.1.2.2`. This sequence substitutes a value and runs the corrected program.

```sh
printf '%s\n' '(eval (call print (+ 1 missing)))' > broken.sg
./sprig check --json broken.sg
./sprig replace broken.sg 0.1.2.2 41 | ./sprig run -
```

The corrected program prints `42`. Paths refer to one input file and count the form head as child zero. Formatting changes preserve paths. Inserting or deleting a preceding sibling changes later indexes. Parser failures can precede the construction of a valid tree and carry a text position.

## Language and examples

| Program | Features exercised | Result |
| --- | --- | --- |
| [dot.sg](examples/dot.sg) | Native SIMD types, lane construction, broadcast, arithmetic, reduction | `20.0` |
| [evaluator.sg](examples/evaluator.sg) | Recursive enums, exhaustive patterns, a protocol extension, a constrained generic function and a typed closure | `[6, 7, 42]` |
| [actors.sg](examples/actors.sg) | Actor-isolated state, two concurrent child tasks, an explicit join and an asynchronous read | `42` |
| [word-count.sg](examples/word-count.sg) | File I/O, UTF-8, Unicode word splitting, dictionaries, deterministic output and error handling | One sorted row per distinct word |

```sh
./sprig run examples/word-count.sg -- README.md
```

The language includes value and reference types, protocols with associated types, generic constraints, errors, optionals, subscripts, closures, actor isolation, and structured concurrency. Applications can import the Swift standard library's types and installed native modules such as Foundation and Darwin. The [declaration reference](docs/forms.md), [expression reference](docs/expressions.md), and [tree format](docs/trees.md) specify the implemented surface.

## Commands

| Command | Result |
| --- | --- |
| `sprig spec [section]` | Machine-readable language vocabulary |
| `sprig fmt FILE` | Canonical source, one root form per line |
| `sprig ast FILE`, `sprig from-ast FILE` | Convert between source and a JSON tree |
| `sprig replace FILE PATH FORM` | Print a new program with the addressed subtree replaced |
| `sprig check FILE...` | Native type and semantic checks |
| `sprig emit FILE...`, `sprig asm FILE...` | Generated Swift or optimized M1 assembly |
| `sprig build FILE... -o PATH` | Native ARM64 executable |
| `sprig run FILE... -- ARG...` | Compile, execute, forward arguments and exit status |
| `sprig lib FILE... --module NAME -o DIR` | Native dynamic library and matching Swift module |

Source arguments are ordered. Multiple files passed to one invocation share a translation unit and file-private scope. Use a library to create an independent module. For example, compile a file declaring public functions with `./sprig lib math.sg --module MyMath -o build/math`. A client can use `(import MyMath)` and build with `./sprig build client.sg -Ibuild/math -Lbuild/math -lMyMath -o build/client`. The client records an absolute library search path for local development. Rebuild clients and libraries together when changing Swift toolchains.

`--debug` uses debug symbols and disables release optimization for build, run and lib. `SPRIG_MODULE_CACHE` can select a reusable writable Swift module cache. The default is a private directory under the user's temporary directory.

## Design and verification

The [design plan](docs/design.md) records the syntax, runtime, optimization and validation decisions. The complete test suite runs with:

```sh
python3 -m unittest discover -s tests -v
```

Core runtime and linking tests require Apple Silicon macOS and swiftc. They check compilation, behavior, type rejection, source-to-tree diagnostics, binary architecture, native library use, and vector instruction selection.
