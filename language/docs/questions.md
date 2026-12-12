# Slurb 0.1 decision index

The [edition specification](specification.md) defines the rules. Each row records the resolution of an original design question, including features outside the first edition.

## Why these choices fit together

The goal is readable systems code with predictable resource ownership and short rebuilds. Slurb infers effects that can be checked from a body and its imported contracts. It keeps decisions visible when they create concurrent work, request exclusive access, duplicate potentially expensive data or change where a failure is handled. The [examples](examples.md) illustrate the trade-offs below.

### Calling and starting work

Changing a low-level operation to wait for the OS should rarely require rewriting its callers. The compiler follows the call graph and records the resulting suspension contract in each object. It can regenerate affected callers and install executors during a source rebuild. A library substituted after compilation cannot silently change the contract of an imported function. A synchronous foreign callback is the exceptional case where the caller's ABI requires an immediate answer.

An ordinary call keeps the current task, thread and cancellation context. Explicitly starting work introduces a separate lifetime. A local child can borrow stack data because every path must join it. A thread or a submitted root can outlive the caller and needs independent ownership. Ending the process at the return from `Main` avoids an invisible wait for a forgotten global handle. Programs that require completion must arrange it before returning.

### Capturing a failure

Requiring a propagation marker on every checked addition, index or file operation would make the unusual recovery points hard to find. Slurb propagates failures by default and uses `try` at the point where code needs a value representing success or failure. A captured result can be stored, inspected, handled later or explicitly discarded. A joined task already returns a result, so `try wait task` introduces a second layer. The inner result describes the child.

Preserving the original error and its logical trace avoids a chain of conversion functions in unrelated callers. If handling fails, the new failure remains primary and the previous one supplies context. Ordinary memory exhaustion is a separate terminal case. A library for reserving an operation's capacity in advance can expose refusal without changing every allocation in the language.

### Owning, borrowing and copying

One owned class model avoids choosing between two categories of user-defined data before deciding how a value will be used. A cheap copy requires an explicit type contract. Strings satisfy it by design, including automatic conversion from a borrowed text slice when an owned string is needed. This simplifies common text processing and accepts a possible cost for very large strings. An expensive deep copy stays explicit.

An element read borrows consistently even for a small integer. A compiler may optimize the representation while preserving the borrow rules. Assigning a binding and overwriting a borrowed location have distinct spellings. `foreach` chooses one access mode for the entire loop. Consuming the collection only on iterations that happen to take a branch would make subsequent ownership depend on runtime data. `RemoveAt` handles the narrower case of taking one element while retaining the rest.

### Keeping checks local

Use nominal interfaces so a missing member can be diagnosed at the implementation. Keep inferred loan origins in contracts so downstream callers can be checked without reanalyzing every provider. Reject a loan the compiler cannot prove safe and show the conflicting uses. Edition 0.1 deliberately limits the places loans can be stored to avoid user-written lifetime parameters.

Shared generic bodies trade some inlining opportunities for less repeated code generation. Runtime descriptors retain concrete types across module boundaries. Full artifact metadata enables checking the signatures a consumer actually uses and their dependent layouts. This permits unrelated exports to evolve independently while still detecting an incompatible library before its initialization.

## A. Async syntax, scheduling, and cancellation

| ID | Edition 0.1 resolution |
| --- | --- |
| A1 | Write `Register(sync Callback)` to supply a blocking entry for a synchronous foreign callback ABI. Slurb callers use the same function declaration directly. |
| A2 | Infer suspension through direct and indirect call contracts. Export effects in compiled metadata. A mixed set of possible targets has a potentially suspending contract. |
| A3 | Nested entry drives only the callback, its local descendants and their wakeups. An unrelated queued task may be unable to satisfy a dependency. Automatic drop is synchronous. Computed getters and user-defined operators are outside 0.1. |
| A4 | `start` creates a local child and requires an explicit `wait` on every reachable exit. `spawn` creates an OS thread. Its entry mode is fixed at compile time and uses a plain thread only on proof that the entire operation is synchronous and needs no executor. |
| A5 | Loans may cross suspension while their storage and access remain valid. `start` retains its loans through explicit `wait`. Support interior borrows of ordinary fields and elements while the owner cannot invalidate them. Diagnostics point to the borrow, conflicting use and relevant wait. Suspension hints are optional editor output. |
| A6 | `Executor.Submit` owns and schedules independent roots. `Executor.SubmitLocal` takes an owned callable and binds it to the current worker. Affinity is fixed once a root starts. Remote worker selection by numeric ID is outside 0.1. |
| A7 | `start` enqueues the child on the current thread and returns before its body runs. A blocking system call stalls its worker. A worker switches local tasks on actual suspension, explicit yield or task completion. A CPU loop must yield or run on a separate thread to let siblings progress. Offloading a blocking foreign call must preserve any thread-affine state. |
| A8 | `wait` yields the child's outcome as a `Result`. An `Err` leaves siblings running. Every path that exits a task-owning scope, including implicit failure propagation, must satisfy its explicit wait obligations. |
| A9 | Ordinary calls share cancellation. A `start` task, thread or submitted root is independent. `RequestCancel`, `Cancellation.Check`, `Cancellation.Token` and `Cancellation.With` provide explicit control. `Cancellation.Protect` defers observation during same-task cleanup. `wait` still completes with the child's result. |
| A10 | An OS thread can outlive its creating scope. `wait` delivers its outcome. While the process runs, a failed thread whose handle was abandoned reports once to its `onUnhandled` override or the executable's handler. Thread creation failure propagates to the creator. Returning from `Main` ends the process even with live threads or pending executor work. A global handle has no effect on shutdown. |

## B. Ownership, allocation, and object model

| ID | Edition 0.1 resolution |
| --- | --- |
| B1 | `Copy` explicitly authorizes implicit copies and `Copy()`. `Copy` supplies `Clone`. `Clone` alone is explicit and derives field-wise when possible. `string` is copyable. String backing and small-string optimization are implementation choices. User opt-in accepts aggregate copy cost. |
| B2 | `in T` borrows for reading with an optional call-site marker. `ref T` borrows exclusively and requires `ref` at the call. Return multiple values as a tuple. Standalone borrow expressions and `out` arguments are outside 0.1. |
| B3 | `x = value` assigns to a mutable binding. `*x = value` writes through an exclusive loan. A `let mut` loan can be rebound to a compatible loan. Borrowed parameters and iteration variables have immutable bindings. Ordinary fields inherit the access available through their owner. |
| B4 | Infer loan origins. Direct calls use implementation origins and interface calls use their verified conservative contract. Return types use `in T` or `ref T`. Owned user fields cannot contain loans. Stack-local views, tuples, options and results can carry checked loans. |
| B5 | Distinct fields and short reborrows are supported. A partial move cannot leave a hole in a value with custom destruction. `SplitAtMut` checks a split and lends two disjoint slices. Movable self-referential types are outside 0.1. |
| B6 | One owned `class`, `Type(...)` construction and visibility-checked mutation. A `mut` receiver requires exclusive mutable access. Use a function or static method with a by-value parameter to consume an owner. |
| B7 | Single-owner heap allocation uses `Box<T>`. The runtime can share storage inside specified immutable or synchronized handles. User-selected allocators, arenas and general shared user-class owners are outside 0.1. |
| B8 | Drop initialized locals in reverse declaration order and owned fields in declaration order. A synchronous `Drop` hook runs before its fields. A failure escaping it triggers panic. Async or fallible completion uses explicit `Close()`. Panic aborts; general `defer` and `using` are outside 0.1. |
| B9 | Declare conformance at the nominal type. Check it locally. Support named direct bounds, conditional conformance on those bounds, and borrowed interface dispatch. External implementations, blanket implementations, defaults and class inheritance are outside 0.1. |
| B10 | Infer borrowed, owned and once-callable captures from use and escape. An escaping owned callback must keep its state alive. A native registration retains context through unregister and all in-flight invocations. General events are library-level. |

## C. Errors, nullability, and guarantees

| ID | Edition 0.1 resolution |
| --- | --- |
| C1 | Ordinary calls propagate typed failures. `try expr` and `try { ... }` capture the outcome as data. `catch` on a stored or freshly captured `Result` handles its error. `Result<T>` defaults to `AnyError` and retains the original typed payload. The source language has no infallibility qualifier. |
| C2 | Capturing a void command yields `Ok()` on success or an error. A bare `Result` value cannot be discarded implicitly. `_ = try Call();` explicitly discards a captured outcome. `_ = Call();` still propagates failures of the call itself. |
| C3 | `AnyError` exposes the concrete typed payload and logical trace. A distinct error escaping `catch` retains its type and trace and links the handled error once as `Context`. Repropagating the original preserves identity. Context belongs to that propagation path. |
| C4 | Bounds, integer overflow, division by zero and malformed text signal typed recoverable errors. Ordinary allocator refusal, a failed `Assert` and explicit panic abort the process with a minimal diagnostic. No unwind, recovery hook or memory-specific `Try...` API in 0.1. |
| C5 | `T?` spells `Option<T>` and `Some(None)` remains distinct from `None`. A successful pattern establishes presence for the lifetime of that proof. Writes or calls capable of invalidating it require a new proof. |
| C6 | Optional chaining flattens one optional member result. Coalescing removes only the outer layer, evaluating the fallback on `None`. Match on the receiver to distinguish nested absence. `null`, `??=` and forced extraction syntax are outside 0.1. |
| C7 | Check definite initialization before use and on successful construction paths. Allow explicit factories. Generic default construction and default zero-initialization of arbitrary classes are outside 0.1. |
| C8 | Raw native access is explicitly unsafe. `extern "native"` follows the selected target ABI. Wrappers establish memory, callback and lifetime contracts. Map recoverable errors before returning to foreign code. An escaping Slurb error panics. Foreign unwind across Slurb frames is unsupported. |

## D. C# syntax and trade-offs

C# provides precedents for copy-on-assignment for structs, context-dependent continuation scheduling, nullable warnings and resource disposal. [Structs](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/builtin-types/struct) · [Continuation context](https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/quality-rules/ca2007) · [Nullable reference types](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/builtin-types/nullable-reference-types) · [Async return types](https://learn.microsoft.com/en-us/dotnet/csharp/asynchronous-programming/async-return-types) · [Resource disposal](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/statements/using)

| ID | Edition 0.1 resolution |
| --- | --- |
| D1 | Use braces, semicolons, type-before-name signatures and PascalCase standard-library methods. `let` and `let mut` remain the ordinary local bindings. Conditions and pattern guards require `bool`. |
| D2 | Use case-sensitive explicit modules, file-local qualified imports, package-relative module identity and `public` exports. Multiple files may share one module. Wildcard and global imports are outside 0.1. |
| D3 | Module functions, constructors and static methods are supported. Executables select `Main` and `[OnUnhandled(handler)]`. `slurb.toml` defines package targets. Standalone programs need no manifest. Top-level executable statements and partial or nested type declarations are outside 0.1. |
| D4 | Field access projects stored data under ordinary visibility and loan rules. Computed accessors use method calls. |
| D5 | Construct with `Type(...)` and definitely initialize required fields. Post-construction object initializers, primary constructors, `init`, `required` and `with` are outside 0.1. |
| D6 | Use positional calls, exact argument matches before implicit conversions, and diagnose incomparable overloads. Return-, effect- and ownership-only overloads, ordinary named or optional arguments, and variadics are outside 0.1. |
| D7 | User-defined operators and extension methods are outside 0.1. Use explicit functions and ordinary method dispatch. |
| D8 | Use exact string equality, IEEE float equality and declared field-wise `Equatable`/`Hashable` for eligible user types. Dictionary keys require compatible stable equality and hashing. Raw floating-point keys and universal object identity are outside 0.1. |
| D9 | Share one native body per generic definition. Retain complete runtime type identities, verified bounds and operation tables. Type parameters are invariant. Use direct argument/result inference. The baseline has no specialization requirement. |
| D10 | Closed tagged enums and exhaustive `match` support nested payloads, guards and alternatives. Native enum and flag values enter as explicit integers and permit unknown native values. |
| D11 | Infer a single `foreach` mode from element use. Whole-vector consumption starts at loop entry. `Set` owns the incoming value on success or failure. `GetMut` acquires a slot before a move. `RemoveAt` preserves order. Checked slice splitting, expected-type vector literals and lazy iterators are specified. |
| D12 | `string` contains valid Unicode and `char` is a Unicode scalar. Iterate with `Utf8Bytes()`, `Scalars()` or `Graphemes()`. A bare string has no integer subscript. Equality is exact and normalization explicit. A borrowed text slice converts automatically where an owned `string` is required. Sources and text files default to UTF-8. `File.ReadText` reports `InvalidUtf8` with a zero-based byte offset. `ReadTextLossy` uses U+FFFD, and `ReadBytes` preserves all bytes. A leading UTF-8 BOM is consumed on text file input and omitted by default on output. |
| D13 | Fixed-width signed/unsigned integers, IEEE `float` and `double`, checked integer arithmetic, checked narrowing, typed division and bounds errors, and explicit modular addition. Decimal is a library type. The core specifies literals, implicit integer widening and explicit numeric conversions. |
| D14 | Use ordinary lazy iterator adapters and explicit collection. Query syntax is outside 0.1. Allocation and iterator specialization are implementation details when they preserve observable effects. |
| D15 | `typeOf<T>()` exposes concrete type identity. Full object and shared library metadata are mandatory. Unrestricted reflection, dynamic typing, general boxing, expression trees, source generators, user attributes and macros are outside 0.1. |
| D16 | Typed callables carry suspension contracts. Functions, capturing lambdas and borrowed interface dispatch are supported. Built-in attributes have specified meanings. General event syntax, delegate declarations, custom indexers and interface defaults are outside 0.1. |
| D17 | A manifest selects explicit sources for each target. Every consumed signature and layout dependency is checked against the selected artifact. Source conditionals, optional feature resolution and executable build scripts are outside 0.1. |
| D18 | The specified source surface prioritizes inferred suspension, ordinary failure propagation, explicit capture, immutable bindings, nominal interfaces and local borrow checking. |

For the language mechanisms behind these questions, see the C# rules for expressions and overload resolution, .NET string encoding, and integer overflow contexts. [C# expressions](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/language-specification/expressions) · [.NET encoding](https://learn.microsoft.com/en-us/dotnet/standard/base-types/character-encoding-introduction) · [C# overflow contexts](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/statements/checked-and-unchecked)

## E. Compiler, bootstrap, tooling, and scope

| ID | Edition 0.1 resolution |
| --- | --- |
| E1 | Develop the full edition on Linux x86-64 with System V AMD64 and ELF64. Keep Windows x64 COFF and PE32+ support for the seed and hosted kernel. |
| E2 | The compiler owns x86-64 instruction selection, encoding, object emission and validation of actual providers. The initial toolchain uses the target's system linker for relocation and final image construction. |
| E3 | The seed and its runtime use x86-64 assembly and direct OS interfaces. Document the smallest subset sufficient to compile the first Slurb compiler. The self-hosted checker must accept its own source under the language rules. |
| E4 | The self-hosting milestone is a clean build from the assembly seed followed by successive rebuilds of the same Slurb compiler source and agreement on the acceptance corpus. The bootstrap path may contain documented intermediate compiler versions. Byte-identical builds add a separate reproducibility check. |
| E5 | Use a small native runtime and direct OS interfaces. Create executors only at statically selected entries. The kernel has a separate freestanding profile and bring-up plan. |
| E6 | Validate actual dynamic providers transitively before Slurb initialization or calls. Retain them until process exit. The foreign interface uses the target's native scalar, pointer and callback conventions. Manual unload is outside 0.1. |
| E7 | Acceptance includes a file-reading CLI, a two-file concurrent reader, compatible and incompatible shared library pairs, ownership rejection cases and the self-hosted compiler. Report clean and incremental timings on a recorded machine and corpus. No unmeasured time limit is promised. |
| E8 | The standard baseline covers text and bytes, vectors, maps, slices, iterators, ownership, cancellation, executors, type descriptors, file I/O and process status. Acceptance requires controllable I/O. Networking, JSON and package registry clients are optional libraries. |
| E9 | Provide `slurb check`, `slurb build` and `slurb test`, English source-span diagnostics and checked-link diagnostics. Editor hints, a formatter and debugger integration are optional tools. |
| E10 | Record the host toolchain and support an offline build from locally installed dependencies. Require matching understood schema/ABI profiles and compatible used contracts. Acceptance compares stage behavior; byte-identical linked executables are an optional reproducibility check. |
| E11 | The edition is Slurb 0.1, sources use `.slurb`, the driver is `slurb`, and the manifest is `slurb.toml`. Licensing and publication are separate from technical conformance. This specification does not grant rights or choose a distribution license on the author's behalf. |
| E12 | Validate each function signature actually imported and its relevant type, layout, lifetime, effect and ABI dependencies. A library may add unrelated exports without invalidating an existing consumer. |
| E13 | Typed objects and shared libraries are the module interface. Verify cache provenance. They carry full metadata, including private types. Executables keep descriptors and import contracts needed to run; optional private debug metadata can be stripped. |
