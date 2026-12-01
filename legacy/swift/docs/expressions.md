# Expressions, types and patterns

Every row describes a source form. Uppercase metavariables stand for child nodes. A trailing ellipsis means that the preceding node can repeat. The compiler checks form heads and arities, then Swift resolves overloads, generic constraints and types.

## Expressions

| Source | Meaning |
| --- | --- |
| `x`, `self`, `super`, `Self` | Reference a name or the corresponding receiver. |
| `42`, `-7`, `0xff`, `0b1010`, `0o755`, `3.25e-2` | Native integer and floating literals. Digits may contain underscore separators. |
| `true`, `false`, `nil`, `"text"` | Boolean, absent optional or Unicode string. Strings use JSON escaping. |
| `(call F A...)` | Call a function, method or closure. A labeled argument has the form `(: label E)`. |
| `(new T A...)` | Invoke an initializer on type T. Accepts the same arguments as `call`. |
| `(. E name)`, `(. E 0)` | Select a member or tuple element. |
| `(?. E name)`, `(at? E A...)` | Optional-chain member or subscript access. |
| `(.case name)` | Contextual member such as an enum case. Use `(call (.case ok) 5)` for an associated value. |
| `(group E)` | Form an explicit grouping boundary. A postfix member or call normally continues an optional chain. Group the chain to operate on its optional result. |
| `(at E A...)` | Subscript with one or more indices, optionally labeled. |
| `(vec Scalar E...)`, `(splat Scalar width E)` | Construct an explicitly typed SIMD vector from lanes, or broadcast E across all lanes. Supported widths are 2, 3, 4, 8, 16, 32 and 64. |
| `(array E...)`, `(dict (pair K V)...)` | Ordered array or keyed dictionary literal. Context can supply collection element types for empty literals. |
| `(tuple E...)` | Empty tuple or two or more elements. Use `(: label E)` for a labeled element. |
| `(lambda ((x T) ...) R (do S...))` | Typed closure whose return type is R. An optional `(effects async throws)` goes immediately before its body. |
| `(select C A B)` | Evaluate C and return exactly one of A or B. |
| `(try E)`, `(try? E)`, `(try! E)`, `(await E)` | Propagate errors, turn errors into nil, trap on error, or await. Compose effects with `(try (await (call f)))`. |
| `(unwrap E)` | Extract an optional value, trapping for nil. |
| `(as E T)`, `(as? E T)`, `(as! E T)`, `(is E T)` | Coerce, conditionally cast, force a cast, or check a dynamic type. |
| `(type T)` | Produce the metatype value for T. |
| `(keypath T name...)` | Construct a member key path rooted at T. Use `_` for a root inferred from context. |
| `(from E)`, `(through E)`, `(until E)` | Construct one-sided ranges beginning at E, ending at E inclusively, or ending before E. |

Binary operators accept exactly two operands. Their behavior follows the operand types. Swift's fixed-width integer arithmetic traps on overflow for `+`, `-` and `*`. The wrapping forms `&+`, `&-` and `&*` make overflow intentional. Boolean operators and nil coalescing preserve short-circuit evaluation.

~~~text
+ - * / % &+ &- &*                  arithmetic
& | ^ << >> &<< &>>                  bitwise operations
== != === !== < <= > >= ~=            equality, ordering, identity, matching
&& || ??                             short-circuit evaluation
... ..<                              closed and half-open ranges
~~~

Unary `+`, `-`, `!` and `~` accept one operand. Unary `(& x)` passes a mutable location to an inout parameter.

## Types

| Source | Meaning |
| --- | --- |
| `Int`, `UInt8`, `Float`, `String`, `T`, `Self` | Named type or generic parameter visible at this location. |
| `(vec Scalar width)` | Native SIMD vector type, for example `(vec Float 4)`. |
| `(of G T...)` | Instantiate a generic type with one or more type arguments. |
| `(. Base Nested)` | Qualified nested type. |
| `(array T)`, `(dict K V)`, `(opt T)` | Array, dictionary and optional types. |
| `(tuple T...)` | Empty or multi-element tuple type. Supports labeled elements `(: label T)`. |
| `(fn (A...) R)` | Function type with argument types A and return type R. Append `(effects async throws)` for effects. Either effect may be omitted. |
| `(inout T)` | Mutable argument passed by reference, subject to Swift exclusivity rules. |
| `(escaping F)`, `(sendable F)`, `(autoclosure F)` | Apply a function type attribute. Use in a type position where Swift permits the attribute. |
| `(metatype T)` | Type of the metatype value `(type T)`. |
| `(any P)`, `(some P)`, `(and P Q...)` | Existential, opaque and composed protocol constraints. |

Native vector arithmetic can use standard-library SIMD types and the same arithmetic forms as scalars.

~~~lisp
(+ (splat Float 4 1.25) (vec Float 1.0 2.0 3.0 4.0))
~~~

## Patterns

Switch branches accept `_` for a wildcard, literals for value matches, and names for identifiers. A pattern containing `(let x)` or `(var x)` binds the value at that position. Compound patterns include the following forms.

| Source | Meaning |
| --- | --- |
| `(.case item P...)` | Match a variant and its associated values. Labeled payloads use `(: label P)`. |
| `(some P)`, `nil` | Match a present optional and its payload, or match an absent value. |
| `(tuple P...)` | Destructure a tuple. |
| `(is T)`, `(as P T)` | Test a dynamic type or match a value after casting to T. |
| `(value E)` | Expression match, including ranges such as `(value (... 1 10))`. |

For example, `(.case response (: code (let code)) (: body _))` extracts the code from an enum case with labeled associated values.
