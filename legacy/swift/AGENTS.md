# Writing programs in Sprig64

Use `.sg` for Sprig64 source. From this directory, run `./sprig spec` for the machine-readable vocabulary. Query a section such as `./sprig spec stmt` or `./sprig spec type` to keep the working context small.

Construct ordered prefix forms. Declare each function's argument labels, internal names, parameter types, result type, and effects in their corresponding slots. Use `_` as a binding's type when the initializer provides enough context. Import system modules directly with `(import Foundation)` or `(import Darwin)`.

Check the program with `./sprig check --json FILE.sg`. A located diagnostic includes its source file and often a dotted tree path. Inspect the tree with `./sprig ast FILE.sg`. Use `./sprig replace FILE.sg PATH FORM` to produce revised source on stdout, then check and run it. Paths apply to the revision that produced the diagnostic.

Use `./sprig run FILE.sg -- ARG...` to exercise a program. For a kernel, inspect `./sprig asm FILE.sg` to verify instruction selection. The examples cover structured concurrency, generic protocols, SIMD, and native file I/O.
