# Declarations and control flow

A file contains an ordered sequence of declarations and executable statements. Functions, methods, initializers and control structures enclose their ordered statements in `(do ...)`. A standalone `(do ...)` introduces a local scope. In the tables, square brackets denote optional grammar components and an ellipsis denotes repetition. These symbols are documentation notation.

## Bindings and declarations

| Form | Meaning |
| --- | --- |
| `(import Module)` | Import one installed Swift module, including Foundation or Darwin. |
| `(let name Type [value] [options...])` | Immutable local, global or stored property. |
| `(var name Type [value] [options...])` | Mutable local, global or stored property. |
| `(fn name (params p...) Result [options...] (do ...))` | Function or method. Use `Void` for no returned value. |
| `(init (params p...) [options...] (do ...))` | Initializer. Use `(failable ?)` or `(failable !)` for failable initialization. |
| `(deinit (do ...))` | Deinitializer. |
| `(struct Name [options...] members...)` | Value type. |
| `(class Name [options...] members...)` | Reference type with inheritance. |
| `(actor Name [options...] members...)` | Actor-isolated reference type. |
| `(enum Name [options...] members...)` | Enumeration with optional payloads or raw values. |
| `(case name Type...)` | Enum case. Labeled payloads use `(: label Type)`. |
| `(raw-case name literal)` | Raw-valued enum case. Supply the raw type in `(conforms RawType)` on the enum. |
| `(protocol Name [options...] requirements...)` | Protocol, including associated types and requirements. |
| `(extension Type [options...] members...)` | Type extension or conditional conformance. |
| `(typealias Name Type [options...])` | Type alias, optionally generic. |
| `(associatedtype Name [options...])` | Protocol associated type with optional conformance or where clauses. |
| `(computed name Type [options...] accessors)` | Computed property. |
| `(subscript (params p...) Type [options...] accessors)` | User-defined indexing. |
| `(require-var name Type [options...])` | Protocol property requirement, readable by default. |
| `(require-fn name (params p...) Result [options...])` | Protocol method requirement. |
| `(require-init (params p...) [options...])` | Protocol initializer requirement. |
| `(require-subscript (params p...) Type [options...])` | Protocol subscript requirement. |

A parameter is `(p external internal Type [default-expression])`. Use `_` as the external name for positional calls. Supply the same external and internal names for an ordinary labeled parameter. A binding with an initializer may use `_` in its type slot for inference. A bare typed property such as `(let x Double)` can receive a value during initialization.

An accessor is a single `(do ...)` for a getter, or `(accessors (get (do ...)) (set [parameter] (do ...)))`. The setter is optional and its default value parameter is `newValue`.

## Options

Each option occurs at most once per declaration. Nominal type options appear before the first member. Binding options follow the optional initializer.

| Option | Operands and use |
| --- | --- |
| `(generic T ...)` | Type parameters on types, functions, initializers, subscripts and aliases. On protocols these are primary associated type names and require corresponding associated type declarations. |
| `(conforms Base ...)` | Inherited class, enum raw type or protocol conformances on a nominal type or extension. Also accepted on associated types. |
| `(where constraint ...)` | Constraints are `(conforms Type Protocol)` or `(same Type Type)`. Accepted on nominal types, callables, aliases and associated types. |
| `(effects async throws)` | Choose `async`, `throws`, `rethrows`, or one asynchronous effect and one throwing effect on a function or initializer. |
| `(mods modifier ...)` | Access, storage, dispatch and mutability modifiers, such as `private`, `public`, `final`, `static`, `mutating`, `required`, `override`, `indirect` and `nonisolated`. |
| `(attrs attribute ...)` | Attribute names include `main`, `MainActor`, `Sendable`, `discardableResult`, `inlinable`, `usableFromInline`, `frozen` and `preconcurrency`. The native checker validates where each applies. |
| `(access get [set])` | Readability and writability of a protocol property or subscript requirement. |

## Statements

| Form | Meaning |
| --- | --- |
| `(async-let name Type expression)` | Start a scoped child task. Consume its result with `(await name)`, adding `try` when the child can throw. |
| `(eval expression)` | Evaluate an expression for its effects. |
| `(set target expression)` | Assign to a writable variable, property or index. |
| `(update op target expression)` | Compound assignment using `+=`, `-=`, `*=`, `/=`, `%=`, `&=`, `\|=`, `^=`, `<<=`, `>>=`, `&+=`, `&-=` or `&*=`. |
| `(return [expression])` | Return from the current function or closure. |
| `(throw expression)` | Throw an error. |
| `(if condition (do ...) [(do ...)])` | Conditional. The else arm can also be another `(if ...)`. |
| `(guard condition (do ...))` | Execute the exiting block if the condition fails. Bindings survive the successful guard. |
| `(while condition (do ...))` | Test before each iteration. |
| `(repeat (do ...) condition)` | Test after each iteration. |
| `(for pattern sequence (do ...))` | Synchronous iteration. `for-await` and `for-try-await` iterate asynchronous sequences. |
| `(switch expression arm...)` | Pattern matching. Arms are `(when pattern... (do ...))`, `(where-case pattern condition (do ...))` or `(default (do ...))`. An empty arm ends with an implicit break. |
| `(do-catch (do ...) (catch [pattern] (do ...)) ...)` | Error handling. A catch without a pattern binds the standard `error` value. |
| `(defer (do ...))` | Run the block when its enclosing scope exits. |
| `(label name statement)` | Label a loop, conditional or switch. |
| `(break [label])`, `(continue [label])`, `(fallthrough)` | Branch to the corresponding control target. |

Conditions accept Boolean expressions, `(bind name optional)`, `(bind-var name optional)`, `(match pattern expression)` or `(conditions condition ...)`. Multiple conditions evaluate in order so later ones can use bindings from earlier ones.

## Example

```lisp
(protocol Sized
  (require-var size Int))

(struct Batch (generic T) (conforms Sized)
  (let values (array T))
  (computed size Int (do (return (. values count)))))

(enum Lookup (generic T)
  (case hit T)
  (case miss))

(fn status (params (p _ result (of Lookup Int))) String
  (do
    (switch result
      (when (.case hit (let score))
        (do (return (call String score))))
      (when (.case miss)
        (do (return "missing"))))))

(let batch (of Batch Int) (call Batch (: values (array 1 2 3))))
(eval (call print (call status (call (.case hit) (. batch size)))))
```
