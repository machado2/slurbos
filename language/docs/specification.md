# Slurb 0.1 language specification

**Edition 0.1 · 12 December 2026 · x86-64**

Slurb is a statically typed language for native applications and systems programming. A function signature describes the value the caller receives. The compiler tracks suspension, ownership and borrow origins across separately compiled modules. Recoverable failures propagate until captured. The runtime uses deterministic destruction and thread-affine continuations.

This specification defines the grammar and semantics of Slurb 0.1. The [detailed language rules and conformance cases](language.md) and the [native compiler and bootstrap profile](compiler.md) are also normative. This document takes precedence if the three disagree. Where the specification defines only observable behavior, implementations may choose the mechanism.

The [design rationale](design-rationale.md) and [examples](examples.md) are informative. The [roadmap](roadmap.md) tracks which features the compiler implements.

## A complete program

```slurb
module CopyText;

[OnUnhandled(Std.ReportUnhandled)]
int Main()
{
    let text = File.ReadText("input.txt");
    File.WriteText("output.txt", text);
    return 0;
}
```

The file operations may suspend. Both run in the entry task, resume on its starting thread, and execute in source order. A read failure skips the write. A failure escaping either operation reaches the selected handler with its type and trace, and the process exits with status 1. A successful run writes the decoded text as UTF-8 and returns 0. A program that needs identical bytes uses the byte APIs.

## Source and expressions

Source files use the suffix `.slurb`, UTF-8 and an optional initial UTF-8 BOM. Names are case-sensitive. Identifiers use ASCII letters, digits and underscore, beginning with a letter or underscore. A lone underscore is the discard or wildcard. Whitespace separates tokens. Line comments start with `//`, and non-nesting block comments use `/* ... */`. Both LF and CRLF terminate a source line. Core declaration, control-flow, literal and concurrency keywords are reserved. Built-in type and prelude names resolve in the type or value namespace as appropriate. String and character literals contain Unicode. Supported escapes are `\\`, `\"`, `\'`, `\n`, `\r`, `\t`, `\0`, `\uHHHH` and `\u{H…}` (one to six hex digits). An escape must denote a scalar. A character literal contains exactly one scalar. An interpolated string starts with `$"`, evaluates `{expression}` left to right, and uses `{{` or `}}` for a literal brace. Built-in text conversion covers strings, characters, booleans and numbers with locale-independent formatting. Other types supply text via an explicit method call.

The following productions introduce declaration and statement forms. Braces in quotes are literal tokens. Brackets denote an optional part and braces outside quotes denote repetition. Ordinary blocks contain statements. A value block ends in an expression without a semicolon.

```ebnf
declaration = { attribute } [ visibility ] ( function | classDecl | interfaceDecl
            | enumDecl | globalDecl | foreignDecl | intrinsicDecl ) ;
visibility  = "public" | "private" ;
attribute   = "[" path [ "(" path ")" ] "]" | "[" "Command" "(" quotedName ")" "]" ;
classDecl   = "class" name [ typeParams ] [ ":" types ] { bound } "{" { member } "}" ;
member      = [ visibility ] ( type name ";" | name parameters block
            | [ "static" | "mut" ] function ) ;
interfaceDecl = "interface" name [ typeParams ] "{" { [ "mut" ] type name
                [ typeParams ] parameters { bound } ";" } "}" ;
enumDecl    = "enum" name [ typeParams ] [ ":" types ] { bound } "{"
              variant { "," variant } [ "," ] "}" ;
variant     = name [ parameters ] ;
globalDecl  = "static" "let" name ":" type "=" expr ";" ;
foreignDecl = "extern" '"native"' type name parameters ( ";" | block ) ;
intrinsicDecl = "intrinsic" type name parameters ";" ;
unit        = [ "module" path ";" ] { "import" path ";" } { declaration } ;
path        = name { "." name } ;
type        = [ "in" | "ref" ] atomType { "?" } ;
atomType    = path [ "<" type { "," type } ">" ]
            | "(" type "," type { "," type } ")" | "fn" "(" [ types ] ")" "->" type ;
types       = type { "," type } ;
parameters  = "(" [ type name { "," type name } ] ")" ;
function    = type name [ typeParams ] parameters { bound } ( block | "=>" expr ";" ) ;
typeParams  = "<" name { "," name } ">" ;
bound       = "where" name ":" type { "," type } ;
block       = "{" { statement } "}" ;
local       = "let" [ "mut" ] name [ ":" type ] "=" expr ";" | type name "=" expr ";" ;
statement   = local | block | expr ";" | place assignOp expr ";"
            | "return" [ expr ] ";" | "fail" expr ";" | "break" ";" | "continue" ";"
            | "if" "(" expr ")" block [ "else" ( block | ifStatement ) ]
            | "while" "(" expr ")" block | "foreach" "(" name "in" expr ")" block
            | "unsafe" block | command ;
command     = name { commandArg } ";" ;
commandArg  = bareWord | stringLiteral | "{" expr "}" ;
```

The experimental command form gives an ordinary module function one additional spelling in statement position. In `[Command("copy")]` the quoted name must be an unescaped, non-reserved identifier. Command names are unique in a module. An imported function retains its ordinary call syntax. The marked function must be non-generic and take owned parameters. The attribute selects that exact function, even in an overload set. A local binding of the same name takes precedence. Parenthesized calls keep their ordinary meaning.

In `copy notes/a.txt "my folder" {limit + 1};`, whitespace separates arguments. Each bare word is a string containing one or more ASCII letters, digits, underscores, hyphens, dots or forward slashes. A double-quoted string uses normal escape rules. A braced argument evaluates once as a Slurb expression of its own type. Call checking, moves, evaluation order and error propagation are the same as for the underlying function. Bare `42` is a string and `{42}` is an integer. The compiler never searches for programs or expands file patterns. The [command example](../../compiler/examples/commands.slurb) builds as a standalone application.

Here `ifStatement` is the `if` alternative above. Declarations include functions, classes, interfaces, enums, module storage and foreign declarations. `public` exports a declaration. The default visibility of a member is private to the class and that of a module declaration is private to its module. `private` spells the default explicitly. `static` declares an associated function without a receiver. A class contains field declarations (`Type Name;`), constructors (`Name(parameters) { ... }`) and methods. An interface lists method signatures ending in semicolons. A tagged enum lists comma-separated variants, each optionally followed by typed payload fields in parentheses. Type parameters follow the declared name. A colon lists declared interfaces and trailing `where` clauses constrain named parameters. A module can span multiple files. Imports are file-local and explicit. The standard prelude supplies the built-ins used in this document. In `in T?`, optionality belongs to `T`. Write `Option<in T>` for an optional shared loan. Only the trusted runtime can declare an `intrinsic` or attach `[Suspending]` to one. A duplicate declaration in the same namespace is an error, except for a valid overload set.

Primary expressions include names, literals, tuples, vector literals, calls, lambdas, casts, parenthesized expressions and `match`. A lambda uses `(parameters) => expression` or a statement block. Parameter types may come from an expected callable type. A positional argument may carry `in` or `ref`. Evaluate the receiver, arguments, operands and collection elements once in source order unless a short-circuit operator skips them. An assignment resolves its destination before evaluating the replacement. Store only after successful evaluation. Compound assignment evaluates the destination once. Assignment is a statement. Bare `=` rebinds a mutable name; `*loan = value;` writes through an exclusive loan. A field write uses ordinary field access.

| Precedence, tightest first | Forms |
| --- | --- |
| Postfix, left to right | Call, field or method selection, `?.`, indexing, explicit type arguments at a generic call |
| Prefix, right to left | Cast `(T)x`, `!`, `~`, unary `+` and `-`, dereference `*`, `try`, `wait`, `start`, `spawn`, `sync` |
| Binary, highest to lowest | `* / %` then `+ -`, shifts, relational comparisons, equality, bitwise `&`, `^`, `\|`, logical `&&`, `\|\|`, then `??` |
| Conditional | `condition ? value : fallback` |
| Handler | `result catch (error) => expression` or a value block |

Binary operators associate left except `??`, which associates right. The conditional associates right. Logical operators, optional chaining, coalescing and conditionals evaluate only selected operands. Conditions require `bool`. Parentheses widen the operand of a prefix, so `try (a + b)` captures the addition and `try a + b` applies the prefix to `a`. `try wait h` parses as `try (wait h)`. Assignment supports `=` and compound forms of arithmetic, bitwise and shift operators. `while` and `foreach` admit `break` and `continue` to the innermost loop. Locals require initialization. A type-first local is an immutable typed binding. A mutable local uses `let mut`. Module storage uses `static let name: T = initializer;`. Initializers may use constants and designated standard-library empty constructors. Published shared storage must be safe to read from any thread. Use a synchronized owner such as `Mutex<T>` for mutable shared state.

The expression productions below use the precedence table to resolve repetitions. An expression block with no trailing expression has the success value of `void`. A path or literal in a pattern is resolved against the matched type; a fresh unqualified name binds a payload. Built-in variant names `Ok`, `Err`, `Some` and `None` are in the prelude.

```ebnf
expr        = prefix { binaryOp prefix } [ "?" expr ":" expr ]
              { "catch" "(" name ")" "=>" ( expr | valueBlock ) } ;
prefix      = postfix | ( "!" | "~" | "+" | "-" | "*" | "try" | "wait" | "sync" ) prefix
            | "(" type ")" prefix | "try" valueBlock | "start" call
            | "spawn" [ "(" "onUnhandled" ":" path ")" ] call ;
postfix     = primary { ( "." | "?." ) name | "[" expr "]" | [ typeArgs ] arguments } ;
typeArgs    = "<" types ">" ;
arguments   = "(" [ argument { "," argument } ] ")" ;
argument    = [ "in" | "ref" ] expr ;
primary     = name | literal | "(" expr ")" | "(" expr "," expr { "," expr } ")"
            | "[" [ expr { "," expr } ] "]" | lambda | matchExpr ;
lambda      = "(" [ lambdaParam { "," lambdaParam } ] ")" "=>" ( expr | block ) ;
lambdaParam = [ type ] name ;
valueBlock  = "{" { statement } [ expr ] "}" ;
matchExpr   = "match" expr "{" arm { "," arm } [ "," ] "}" ;
arm         = pattern [ "if" expr ] "=>" ( expr | valueBlock ) ;
pattern     = simplePat { "|" simplePat } ;
simplePat   = "_" | literal | path [ "(" [ pattern { "," pattern } ] ")" ]
            | "(" pattern "," pattern { "," pattern } ")" ;
```

Here `call` is a postfix expression ending in an argument list. A `place` is an assignable name, projected field or dereferenced exclusive loan (or native pointer in unsafe code). The precedence table defines the binary operator groups. Shifts are `<<` and `>>`, relational operators are `<`, `<=`, `>` and `>=`, and equality operators are `==` and `!=`. The assignment forms append `=` to an arithmetic, bitwise or shift operator. Numeric and textual literals are defined in this section and the next. `true` and `false` are Boolean literals. A parenthesized name in a cast must resolve to a type. Angle brackets after a callable name form type arguments only if they resolve as types and are followed by an argument list. In type context successive `>` characters close nested generic arguments, and successive `?` characters add separate optional layers. Foreign pointer types use a postfix `*`. The constructor name must match its enclosing class. A function returning a value must return, fail or diverge on every reachable path. Falling through a void function returns the void success value.

## Values, numbers and text

| Type | Values and behavior |
| --- | --- |
| `bool`, `void` | `true` or `false` for `bool`, and one success value for a void operation |
| `sbyte`, `short`, `int`, `long` | Signed integers of 8, 16, 32 and 64 bits respectively, with two's-complement representation |
| `byte`, `ushort`, `uint`, `ulong` | Unsigned integers of 8, 16, 32 and 64 bits respectively |
| `float`, `double` | IEEE binary32 and binary64, round to nearest with ties to even. Preserve signed zero and IEEE comparisons, including unordered NaN |
| `char`, `string` | A Unicode scalar and an immutable sequence of scalars. `string` implements `Copy` |
| `(A, B)`, `T?`, `Result<T,E>` | Ordered product, optional value, success or error data |

Integer literals can be decimal, hexadecimal (`0x`) or binary (`0b`), with single underscores between digits. A literal with an expected integer type must fit that type. With no expected type, use the first fitting type in `int`, `long`, `ulong`. A negative signed minimum literal is representable as one constant. A decimal fraction or exponent denotes a floating literal, defaulting to `double`. Constant evaluation applies the runtime rules. A mandatory constant that cannot be represented is a compile error. In ordinary code an optimizer must preserve a catchable failure.

An implicit numeric conversion must preserve every value of its source type. Version 0.1 provides integer widening and `float` to `double` as implicit conversions. For binary arithmetic on differing integer types use the smallest standard integer type representing both input ranges, or require an explicit cast if none exists. Same-type operands preserve their type. Mixed integer/floating arithmetic requires a cast. Explicit integer narrowing checks range. Float-to-integer truncates toward zero then checks range, and signals `Overflow` for an unrepresentable value, infinity or NaN. Explicit conversion to a floating type rounds to its precision. Floating arithmetic uses IEEE results, including infinity and NaN. Integral addition, subtraction, multiplication, unary negation and division are checked in every build. Integer division truncates toward zero. A zero divisor signals `DivideByZero`. Signed minimum divided by −1 signals `Overflow` and its remainder by −1 is zero. Bitwise operations act on fixed-width bits. Right shift sign-extends signed inputs. Left shift discards shifted-out bits, and a negative or out-of-width shift count signals `BoundsError`. Modular arithmetic is available explicitly, including `WrappingAdd`. Decimal money types may be provided by libraries.

Text equality compares the scalar sequence exactly. `Dictionary<string,V>` uses the same rule. `Utf8Bytes()` iterates encoded bytes and `Scalars()` iterates Unicode scalar values. Edition 0.1 uses no Unicode property tables and provides no normalization or grapheme segmentation. A bare string has no integer index. A `TextSlice` borrows valid text and automatically materializes only the selected text whenever an owned `string` is required. This includes returns, fields and by-value arguments. A small owned substring can outlive a huge input without retaining it. A later copy of that owned string may share immutable backing. Neither internal allocation strategy nor constant-time materialization is part of the language contract. File text decoding is strict UTF-8, with a typed error and zero-based file byte offset. `ReadTextLossy` substitutes U+FFFD per maximal ill-formed subpart. The text readers strip one leading BOM. `ReadBytes` preserves all bytes. [Unicode 17.0](https://www.unicode.org/versions/Unicode17.0.0/)

## Ownership, access and cleanup

A value begins with one owner. Assigning it to an owning destination, passing it by value or returning it transfers ownership. A moved place is unavailable until reinitialized. Types explicitly conforming to `Copy` duplicate implicitly and support `.Copy()`. Primitives, immutable strings and tuples of copyable components support copying. A class or enum opts in by name, has only copyable components, and cannot have custom destruction. The author assumes the cost of copying its complete representation. `Copy` supplies `Clone`. Declared `Clone` derives field-wise cloning where possible and accepts a custom implementation. A type with custom destruction must supply its own `Clone` if it opts in, because duplicating a resource identifier can duplicate the responsibility for closing it. Cloning a vector is explicit. If a clone fails partway, already constructed components are destroyed.

An unqualified parameter is owned, `in T` borrows for reading, and `ref T` borrows exclusively. Passing a `ref` requires a `ref` argument. A mutable binding or receiver grants access down to its visible fields. Plain methods borrow the receiver for reading. A `mut` method borrows it exclusively. A consuming operation is an ordinary function or a static method taking an owned argument. Borrowed parameters, iteration variables and bare parameter bindings cannot be rebound. The returned type can be `in T` or `ref T`. A return of this type borrows a compatible input, receiver or a place projected from it. Every returned loan must have surviving storage. Calls to a known implementation use its inferred set of possible origins. Interface calls use all signature-permitted origins. No lifetime names appear in source.

The checker tracks initialized places, live loans and moves per function across control-flow edges. One exclusive loan or multiple shared loans may be live at a time for overlapping places. Distinct ordinary fields are disjoint. A reborrow temporarily restricts the original loan. Access resumes after the last possible use of the reborrow. Joining branches takes the union of possible origins and requires initialization on every path to a read. A loop must satisfy the rules on every back edge. A live borrow can cross suspension if the owner remains accessible, stable in address and free of conflicting access. A direct call completes before its caller continues. A scoped child retains captured loans through its explicit join. Borrowing a container element prevents changes that could invalidate its location.

Local tuples, options and results can carry loans. Shared slices and exclusive slices are checked views. Ordinary user-declared stored fields in 0.1 must own their contents. Types containing a loan cannot escape into long-lived heap storage or globals. This edition excludes movable self-referential values. For persistent data use an owner, an index into an owned collection, or materialize an owned string. An owned `Box<T>` provides explicit indirection. The standard runtime may use reference counting for specific immutable or synchronized handles. There is no tracing collector or implicit shared ownership for arbitrary classes.

Drop initialized locals in reverse declaration order and initialized fields in declaration order on ordinary and recoverable-error exits. On partial construction, clean up only initialized fields. The user hook is `mut void Drop()` on a type declaring `: Drop`; run the hook before dropping its fields and at most once per fully constructed value. The hook must be synchronous. A recoverable failure escaping the hook is a panic. A partial move cannot leave a hole in a value with custom destruction. Use explicit `Close()` for meaningful close errors or asynchronous cleanup. A reported allocation failure, a failed always-enabled `Assert`, or explicit `panic(message)` terminates the process. Panic bypasses `try`, application error handlers and unwinding. The runtime attempts a minimal diagnostic and terminates with nonzero status. No cleanup on that path is guaranteed.

Closures capture free places according to use. Local read/write captures borrow unless the body needs ownership. A closure that escapes into owned storage captures owned values, moving or copying them from the source at construction. An escaping closure confined to the owning thread may own thread-bound values. Cross-thread transfer is checked only when the closure actually crosses a thread boundary. A closure that consumes a capture is callable once. A closure mutating a capture needs exclusive access to invoke. Borrowed captures cannot outlive their owners. Escaping an existing loan by secretly cloning its referent is a compile error.

## Interfaces, generics and collections

Classes and tagged enums declare nominal interface conformance in their type declarations. Check each required signature there, including ownership and result origin constraints. Report the missing or mismatched method and the declaring interface. A generic body may rely only on its direct named bounds. Conditional conformance can depend on those bounds. Each type/interface pair has one implementation. Version 0.1 supports parameterized interfaces, invariant type arguments and borrowed dynamic interface dispatch (`in Store` or `ref Store`, with the concrete receiver and its verified method table). There is no automatic boxing. For a call through an extensible interface, the suspension effect is conservatively potentially suspending unless a closed target set is proved. Export that contract. Calling a known concrete method can use a more precise contract.

Compile one shared native body per generic definition. The caller supplies concrete type descriptors and verified operation tables. Nested identities such as `Vector<Vector<int>>` survive shared library boundaries. `typeOf<T>()` returns the concrete descriptor's stable nominal identity for the loaded ABI. Generic arguments may be inferred by unifying actual arguments and an available expected result with the declared signature. Unresolved or conflicting arguments require explicit type arguments. The baseline requires neither user-visible reification nor whole-program specialization.

Overloads may differ in arity or ordinary parameter types. Return type, borrowing mode and suspension alone cannot distinguish declarations. Filter by arity, argument mode, type compatibility and declared constraints. Prefer exact argument types over an implicit conversion at each position. A candidate must be at least as good at every position and better at one to dominate another. Prefer a nongeneric declaration on otherwise equal ranks. If there is no unique winner, diagnose the candidates. No import-order tiebreak. Version 0.1 uses positional arguments; the named `spawn(onUnhandled: ...)` option belongs to that form's grammar.

Tagged `enum` variants are closed. A `match` checks arms top to bottom and must cover the input, including every union variant or a wildcard. Support variant, literal, tuple, binding, wildcard, alternative and nested patterns. Multiple arms must have compatible success types, ignoring paths that exit. Alternatives bind the same names and types. An arm may have an `if` guard. Guarded arms do not establish exhaustiveness, and a rejected guard cannot move an owned payload. Scrutinizing a borrow lends payloads with compatible access. An owned match may move payloads in the selected arm. Extending an enum used exhaustively changes its published contract. Import a native enum or flag mask as its underlying integer and decode explicitly, including unknown values.

`T?` means `Option<T>` with `Some(T)` and `None`. There is no implicit null for ordinary types. `Some(None)` differs from outer `None`. A successful match refines a place only while its proof is valid. `?.` skips a call on absence and flattens one optional member result. `??` unwraps one outer level and evaluates its fallback only on absence. A vector literal `[a, b]` takes its element type from the expected `Vector<T>` or agreeing element types after literal inference. An empty literal requires an expected type. Index and slice offsets are zero-based whole numbers; negative or out-of-range values signal `BoundsError` without modifying the collection.

| Collection operation | Contract |
| --- | --- |
| `items[i]` | Produces a shared loan for every element type, including integers. `let mut n = items[i];` permits rebinding the loan. `let mut n = items[i].Copy();` creates an owned number |
| `GetMut(i)`, `Set(i, value)`, `RemoveAt(i)` | Get an exclusive loan, replace an owned value, or remove and return an owned element preserving order. `Set` takes ownership even on a bounds failure and drops the replacement in that case |
| `Slice(first, end)`, `SliceMut(first, end)` | Shared or exclusive half-open view. Require `0 <= first <= end <= length`. `SplitAtMut(mid)` on an exclusive slice consumes its view and returns two exclusive disjoint views, with the split point checked once |
| `foreach (x in items)` | Infer one mode for the whole loop. Reads borrow shared. Writes or a mutating call borrow exclusively. Moving an original noncopyable element consumes the vector at entry, even under a conditional. Diagnose a subsequent use of the moved vector. Drop unvisited items on early exit |
| `Iterator<T>.Next()` | A mutating operation yields `T?`; `None` ends traversal. A fallible step may propagate a typed failure. An iterator yielding `Result` supplies it as data. Map/filter adapters are lazy and collection is explicit |

Built-in scalar equality uses value equality. Tuples, options, results and enums support derivation when their components support it. Built-in aggregates derive it automatically. User classes and enums opt into derived field/variant equality with `Equatable`, and into compatible hashing with `Hashable` (which includes equality). Dictionary keys must implement `Hashable`. A stored key's equality and hash must stay stable. An enum opts in at its declaration, and its tag participates in both operations. Version 0.1 derives these conformances for eligible immutable key representations; raw floats and types containing them have no derived hash-key conformance. Floating comparison still has ordinary IEEE semantics. There is no universal identity operator on values.

## Recoverable errors and their context

An ordinary function declares its success type. `fail value;` raises a recoverable error to the nearest dynamically enclosing capture in that task. A domain enum or class can be raised directly. No conversion boilerplate or error list is required. Error payloads must be owned and safe to transfer across threads so a joined failure can retain its type, fields and trace. A native resource can be described in the payload by an owned diagnostic snapshot. The error occurrence carries the concrete payload, its logical origin and propagation trace, and an optional prior error as context. Source-level infallibility annotations are absent. Optimization may remove redundant checks but cannot change types or public contracts.

| Expression | Observable result |
| --- | --- |
| `Read()` | Produces the declared success value or propagates a failure |
| `try Read()`, `try { A(); B() }` | Captures the first escaping failure as `Err(error)`. Success is `Ok(value)` or `Ok()` for void. A successful result-valued expression yields a nested result |
| `result catch (e) => fallback` | Produces the original success, or evaluates the handler for the error. The two successful paths have a common type |
| `result.OrPropagate()` | Produces the success payload or propagates the original error occurrence |
| `wait handle`, `try wait handle` | A completed join returns the child's `Result<T>`. Capturing a successful join yields `Ok(childResult)`, even if the child result is `Err` |
| `_ = try Call();` | Explicitly discards the outcome. A bare result-valued expression statement is a compile error. `_ = Call();` still propagates an error raised by the call |

`Result<T>` abbreviates `Result<T, AnyError>`. `Result<T,E>` may also be constructed as ordinary tagged data. For captured errors `AnyError.Is<E>()` tests the nominal type and `As<E>()` yields an optional shared view of the payload. Raising an existing captured error preserves its occurrence and origin. `Err(e)` as a return value is normal data; `fail e;` propagates. Unwrapping an ordinary error payload with `OrPropagate()` creates an occurrence at that site if it has none yet.

`AnyError.Context` yields the optional prior occurrence. `AnyError.Trace` provides read-only frames ordered from origin outward, with module and function identities and a source span when available. A physical thread switch or an internal runtime frame cannot replace the logical propagation path. `UnhandledError` contains the escaping `AnyError` and identifies the reporting entry (`Main`, thread or executor root). The standard reporter prints the primary error followed by its context chain.

When a distinct failure escapes a `catch` handler, the escaping failure stays primary and retains its concrete type and original trace. Attach the handled occurrence as diagnostic context automatically. For example, a write raises `DuplicateKey`, the handler calls `Rollback()`, and rollback raises `ConnectionLost`. The caller can still match `ConnectionLost` and inspect `DuplicateKey` through `Context`. A successful recovery exports no active error. Rethrowing the same occurrence adds no self-link. Preserve an existing chain, appending the prior occurrence once and stopping at an already included occurrence to avoid cycles. Context belongs to the propagation path; attaching it in one handler does not change another stored copy or an unrelated task. `match` on a result is ordinary pattern matching and creates no implicit handler context.

```slurb
enum ConfigError { Empty }

string ReadName(string path)
{
    let text = File.ReadText(path);
    if (text == "") { fail ConfigError.Empty; }
    return text;
}

string ReadNameOrDefault(string path)
{
    let outcome = try ReadName(path);
    return outcome catch (error) => {
        if (error.Is<ConfigError>()) { return "Guest"; }
        fail error;
    };
}
```

In this example the `return` in the handler returns from the enclosing function. A handler value block can instead end in a replacement expression. A control transfer such as an enclosing-function return or a propagated failure does not need a value for the unreachable end of that block.

## Tasks, threads and the process

The compiler infers suspension from bodies, recursive call groups and compiled contracts. An opaque imported or indirect call is potentially suspending unless proven synchronous. The trusted runtime declares primitives that register or await OS completions with `[Suspending]` on intrinsic declarations. There is no ordinary source-level `async`, `await` or negative suspension modifier. Ordinary calls implicitly await on the same task. Once a root starts on an OS thread, its entire ordinary call chain and local continuations stay on that thread. A worker switches tasks only at actual suspension, explicit `Task.Yield()` or task completion. A blocking OS call blocks its worker.

| Form | Execution and ownership |
| --- | --- |
| `start Work(args)` | Evaluate arguments at the site. Enqueue the child on the current thread and return its unique `Task<T>` handle before its body starts. Every reachable exit of the owning scope must account for the child by explicit `wait`, including failure exits. A move between locals transfers the obligation. A scoped child handle cannot escape its owning scope |
| `spawn Work(args)` | Create a new OS thread. A site proven entirely synchronous with no scheduler requirement uses a plain entry, otherwise its compiled entry installs an executor. Selection is static even for mixed callable targets. Thread creation failure propagates in the creator. Its unique `Thread<T>` handle can escape, be returned, be joined once or be abandoned |
| `Executor.Submit(callable)` | Submit an owned independent root to the worker pool. The executor owns its execution to completion. The optional unique root handle can be joined. `Executor.SubmitLocal(callable)` pins an independent owned root to the current worker. Abandoned root failures follow the same reporting policy as abandoned threads |
| `h.IsCompleted()` | Read whether the result is ready for `wait`, including a failure. This query on a live local task, thread or root handle never suspends, consumes the handle or releases its loans. A scoped task still needs its explicit join. Use an event wait or yield between observations so tasks on this thread can run. |
| `wait h` | Consume a task, thread or root handle. Return its result after completion. Independent thread/root outcomes are retained until joined or abandoned. A waiting parent's cancellation does not substitute its own result for the child's |
| `sync Callback` | Supply a blocking entry at a native synchronous callback boundary. Drive the callback on the invoking thread until the native return value is available |

A local child may borrow through its required join. A scoped handle cannot be overwritten, dropped or lost inside an aggregate. A moved handle remains subject to exactly one explicit join. The compiler must reject a reachable failure exit before all live scoped children are joined. A second `start` that takes fallible arguments can itself create such a path; evaluate those arguments first or capture that failure and join the first task on both paths. Independent roots and new threads own their captures or retain storage with adequate lifetime. Cross-thread inputs and returned values must be transferable. Infer transfer recursively for owned data and immutable strings. A trusted native wrapper marked `[ThreadBound]` and values containing it stay on their owner thread. Raw pointers are outside safe transfer. Shared mutable cross-thread access requires a synchronization type. This imposes no transfer bound on ordinary async calls or local tasks. An exclusive loan does not make an already thread-bound resource transferable.

Cancellation is cooperative and requests are idempotent. `handle.RequestCancel()` requests cancellation without consuming the handle. `Cancellation.Check()` observes a pending task request as typed `Cancelled`. Standard cancellable I/O observes at its documented cancellation points. Ordinary implicit calls share the request. Every `start`, `spawn` and submitted root starts with independent cancellation state. To connect them explicitly, capture the parent's read-only `Cancellation.Token()` before starting work and use `Cancellation.With(token, () => Work())` inside the new task. Within that dynamic call, a request on either the task or the supplied token is observable. Leaving restores the preceding context. A token carries request state independently of the lifetime of its originating task. `Cancellation.Protect(() => Cleanup())` defers observation of ambient requests in the same task through suspensions and nested calls, restores the previous behavior on every exit, and leaves pending requests intact. Ordinary I/O failures still propagate. `Rollback()` may use this protection internally. Joining a scoped child remains mandatory. Neither cancellation nor leaving a scope implicitly cancels a sibling.

When native code reenters Slurb on an active worker, the synchronous bridge drives only that callback, its local descendants and the completions required to resume them. Other tasks on that worker stay queued. An inner foreign callback uses the same rule recursively. A callback that needs an unrelated queued task, a lock held by the caller or code after the native call may deadlock. The runtime cannot generally prove progress. On a fresh foreign thread the bridge installs a local executor only if the compiled callback entry needs one. A synchronous body needs no coroutine machinery.

An executable provides exactly one `[OnUnhandled(handler)]` on its selected module-level `Main`. Accepted entry signatures are `void Main()`, `int Main()` and either result with an owned `Vector<string> args` parameter excluding the program name. The handler has signature `void Handler(in UnhandledError error)`. The standard handler is `Std.ReportUnhandled`. A failure escaping `Main` invokes its handler and exits with status 1. An abandoned failed thread or independent root reports once when both failure and abandonment have occurred while the process is alive. A thread may specify `spawn(onUnhandled: Handler) Work()`. A failure escaping the reporting handler itself triggers panic to prevent recursive reporting. On normal return from `Main`, exit immediately with its status (zero for void). Global handles, live threads and executor queues do not delay exit or receive a cleanup grace period.

## Native modules and foreign calls

The primary development target is `linux-x86_64` with ELF64 objects, executables and shared libraries. The `windows-x86_64` host uses COFF objects, PE32+ executables and DLLs. Generate native x86-64 instructions directly and use a target linker for final image construction. Every Slurb object and shared library contains complete compiler-generated type metadata. The build driver and runtime loader validate the objects and libraries that supply each import. When an imported contract changes, the compiler can rebuild affected callers from source. The loader must reject an incompatible binary before running any Slurb initializer or calling an exported function. No runtime choice changes a synchronous call site into a suspending one. The [kernel plan](../../kernel/roadmap.md) defines a separate freestanding target outside the hosted edition.

The [compiler profile](compiler.md) specifies the versioned metadata envelope, ABI identity, comparison rules, loader and bootstrap. For each imported function, compare its signature and the type identities, layouts, generic constraints, borrow origins and suspension effects it depends on. Validate transitive dependencies against the selected providers. Unrelated added exports and package release numbers do not break a matching binary contract. The loader keeps accepted shared libraries resident until process exit. Executables retain the descriptors and dependency records needed for execution and dynamic checking. Shipping additional private debug information is an implementation choice.

Raw native imports use `extern "native" ReturnType Name(parameters);`. Native exports use `public extern "native" ReturnType Name(parameters) { ... }`. Raw foreign calls and pointer dereferences occur inside `unsafe { ... }`. The foreign value subset is fixed-width integers, native pointers (`T*` in foreign or unsafe code), binary32/64, void results and compatible function pointers. Use an integer of the declared ABI width for native flags such as `BOOL` on Windows. Opaque pointers represent foreign records in this edition. Examples that call a wrapper assume it provides a checked, safe interface. Safe wrappers establish bounds, alignment, initialization, lifetime, affinity, aliasing and deallocation contracts. Write a raw function pointer as `native fn(int, double) -> int` in a foreign declaration or unsafe block. Calling one requires unsafe code. A raw callback pointer can name a noncapturing function with a compatible ABI. Taking a foreign import as a value requires its exact explicit function pointer type. A callback converts to an opaque void pointer where a foreign declaration requires one. A registration retaining context must own that context until unregister and completion of any in-flight calls. A native boundary cannot carry recoverable Slurb failures or unwind through foreign frames. A wrapper maps anticipated errors to the API's documented value or out storage. An escaping Slurb error at that boundary triggers panic, as does a violated runtime foreign-unwind boundary when detectable. A native OS API does not supply Slurb metadata. Its explicit foreign declaration is a trusted boundary.

## Package and compiler tools

The compiler executable is `slurb`. Each command accepts a source file or package directory and defaults to the current directory.

| Command | Behavior |
| --- | --- |
| `slurb check` | Parse the source, resolve names and check the program |
| `slurb build` | Check the program, emit and validate objects, then link the target |
| `slurb test` | Build and run test executables. Fail on a compilation error or a nonzero exit status |

A standalone source file needs no manifest. For example, `slurb build hello.slurb` builds one file. Package builds accept `--target NAME` to select a manifest target.

Diagnostics use English and identify the primary source span and relevant declarations, moves or borrows. Link errors identify the importer, provider, symbol and first incompatible part of the contract. Source compatibility does not depend on exact diagnostic wording, editor hints or formatter integration.

```toml
[package]
name = "copy-text"
version = "0.1.0"

[[target]]
name = "copy-text"
kind = "exe"
sources = ["src/main.slurb"]
entry = "CopyText.Main"
```

`slurb.toml` uses TOML 1.0. `package.name` provides the package's nominal identity within a dependency graph. `version` is a release label. Target kinds are `exe`, `dll` (a shared library on either host) and `test`. Source paths are explicitly listed, relative to the manifest. Executable and test targets select their entry. Shared library targets export public declarations and omit `entry`. Add a local dependency with `[dependencies]` and an entry such as `reports = { path = "../reports", target = "reports" }`. The key identifies the dependency package and the target must be a shared library. Resolve paths from the declaring manifest. Reject conflicting providers of one package identity, dependency cycles between packages and duplicate public identities. Multiple files of one module can be mutually recursive. A standalone unit has one implicit executable target. When a package has several executable targets, building without a selection builds all targets. Standard-library names come from the prelude; project dependencies do not implicitly import their names. The recorded toolchain and all manifest dependencies can be installed locally for an offline build. [TOML 1.0](https://toml.io/en/v1.0.0)

An `exe` target may set `windowed = true`. The default is `false`. A Windows windowed executable uses the GUI subsystem and starts without allocating a console. It keeps the ordinary Slurb entry point, arguments and optional redirected streams. Output to an absent standard output or error stream is discarded in this mode. Writes to supplied handles still report I/O errors. On Linux both settings produce an ELF executable. The application opens its own windows through its adapter.

A target may add `[target.platform.windows]` and `[target.platform.linux]` tables containing `sources` and `native` lists. The driver validates both tables, then appends only the active host's files and library names to the common ones, in order, before resolving modules. An unselected adapter can define the same public names without entering the build. At least one source must remain. This selects the current host ABI. See the [desktop targets](../../desktop/apps/slurb.toml) for examples.

The bootstrap starts with the [synchronous x86-64 assembly seed](../../compiler/bootstrap/README.md), an assembler and a native linker. The seed emits typed objects directly. The full toolchain must bootstrap from a synchronous subset including named functions and modules, classes and enums, branches and loops, integer and byte operations, owned buffers and strings, fallible file I/O and diagnostics. Document each intermediate compiler and its accepted subset. A clean build must produce a compiler written in Slurb. Recompile the same source twice and run the same acceptance suite against stages 2 and 3. Both stages must pass. Reproducible object comparison is a separate check with normalized build inputs. Specify and record clean and incremental build workloads and toolchain versions. This edition makes no numerical build-time promise without a reference measurement.

## Standard library boundary

Read-only built-in members such as `Count` expose collection state without permitting assignment. The required surface includes the types, methods and error behaviors specified above, `File.ReadText`, `ReadTextLossy`, `ReadBytes`, `WriteText`, `WriteBytes`, `Box.Allocate(value)`, `Vector<T>`, `Dictionary<K,V>`, options, results, strings, slices, iterators, synchronization, task and thread handles, and an executor. `Vector<T>()` creates an empty vector. `Add` appends and `Count` reads the element count. `Reserve(int capacity)` on a mutable vector makes space for at least that many total elements. Existing elements retain their values and ownership. The count stays unchanged. Negative capacities and values above 268435456 signal `BoundsError` before mutation. Reserving can move the storage and requires the same exclusive access as `Add`. Slices cannot reserve. `Dictionary.Insert(k,v)` inserts or replaces the owned value of an equal key. `ContainsKey` tests membership. `TextSlice Before(in string separator)` on a string returns its prefix before the first occurrence, the entire slice if absent, and the empty prefix for an empty separator. `Box<T>` moves its allocation when moved and can clone its contents if `T : Clone`. `Mutex<T>` owns synchronized state. Acquiring it gives an exclusive guard whose destruction releases the lock. A thread-affine guard cannot transfer. Holding a lock across a suspending operation may deadlock.

Bounds failures, overflow, division by zero, malformed input, OS I/O errors and cooperative cancellation are recoverable. File errors preserve the native error code when supplied by the OS. Opaque OS handles can be owned, explicitly closed or dropped. Native interop permits calls into other OS APIs. General networking, package registries, user allocators, arenas and standard event frameworks are outside the edition's required library. Application examples may define their own types such as `Order`, `Transaction` or `Config`.

The language surface excludes class inheritance, multiple class representations, external or overlapping interface implementations, interface default bodies, lifetime annotations, arbitrary macros and build scripts, unrestricted reflection, general dynamic typing and implicit user conversions. Computed properties, user-defined operators and indexers, extension methods, language-level events, `using`, `defer`, built-in query expressions, `out` parameters, named or optional function arguments, variadics, partial types and wildcard imports are outside 0.1. Libraries use ordinary functions and explicit calls for these operations. Floats can be wrapped in a value with an explicitly chosen canonical integer representation when used as keys. Libraries may provide higher-level features without changing language syntax.

## Acceptance

A conforming implementation must accept the complete program above, reject invalid programs with diagnostics, produce the specified observable outcomes and preserve those outcomes in debug and release builds. The [behavioral cases](language.md#behavioral-cases-for-conformance) and [bootstrap and native milestones](compiler.md#evidence-for-each-milestone) are part of acceptance.

| Program or build | Expected result |
| --- | --- |
| A failed operation enters a handler whose rollback fails differently | The rollback error remains primary with its type and trace. Its context contains the handled error and its trace once |
| A handler propagates its original error | The occurrence remains the same and its context has no cycle |
| A captured failing child produces `try wait h` | The handle is consumed once. The value is `Ok(Err(childError))` |
| A class stores a borrow of a constructor local in an owned field | Rejected at the stored field or escaping assignment |
| An inline payload grows in a public type returned by a used shared library function | Checked linking/loading rejects the actual provider before initialization |
| An unused library export changes while all used contracts and their dependencies still match | The original caller can load the new library |
| The manifest's provider cannot be found, its metadata is missing, or its ABI profile is unknown | Fail the build or load with the provider identity; execution never enters that Slurb provider |
| A source-only internal helper changes without changing any exported contract or embedded dependency | Rebuild its unit; unchanged dependent semantic checks are reusable |
