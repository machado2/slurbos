# Slurb 0.1 design rationale

A caller can tell where code starts concurrent work, requests exclusive access, makes a potentially expensive copy or takes responsibility for a failure. The compiler infers the details it can check from a function body and its imported contracts, including suspension and the origins of returned borrows.

This document explains those choices. The [specification](specification.md) defines the rules. The decision IDs match the [worked examples](examples.md), and the [roadmap](roadmap.md) records implementation status.

| Topic | Decisions |
| --- | --- |
| [Ownership and borrowing](#ownership-and-borrowing) | B1, B4, B5, B7, B8 |
| [Mutability and iteration](#mutability-and-iteration) | B2, B3, B6, D4, D11, D14 |
| [Error propagation and absence](#error-propagation-and-absence) | C1-C7 |
| [Concurrency and cancellation](#concurrency-and-cancellation) | A2, A4-A10 |
| [Native interoperability](#native-interoperability) | A1, A3, B10, C8, E6 |
| [Source structure and notation](#source-structure-and-notation) | D1-D3, D5, D7, D18 |
| [Type system and value semantics](#type-system-and-value-semantics) | B9, D6, D8, D10, D12, D13, D16 |
| [Generics and separate compilation](#generics-and-separate-compilation) | D9, D15, D17, E1, E2, E12, E13 |
| [Bootstrap and distribution](#bootstrap-and-distribution) | E3-E5, E7-E11 |

## Ownership and borrowing

Who closes a file if a function returns early? Passing the file by value transfers that responsibility to the callee. A borrow leaves it with the caller. The same ownership rule applies whether the file is a local, a field or a value held in a `Box`. Deterministic destruction covers early exits on recoverable failures. Closing a file can itself fail, so code that needs the outcome calls `Close()` explicitly.

An implicit copy of a resource owner could give two values responsibility for the same handle. Slurb therefore requires an explicit `Copy` contract. Immutable strings can satisfy it by sharing storage. Turning a borrowed slice into an owned string can still require copying the selected text. The cost buys an independent lifetime without keeping the entire input alive.

A function can return a view into its input without making the caller read its body. The compiler records which inputs can supply that view. An interface call uses the promises common to every permitted implementation. This can keep a loan live longer than one implementation needs, but adding a new implementation leaves existing callers safe. Restricting stored loans keeps those checks local and avoids lifetime annotations. Long-lived data structures sometimes need to store an owner and an index instead.

| ID | Edition 0.1 decision |
| --- | --- |
| B1 | `Copy` explicitly authorizes implicit copies and `Copy()`. `Copy` supplies `Clone`. `Clone` alone is explicit and derives field-wise when possible. `string` is copyable. String backing and small-string optimization are implementation choices. User opt-in accepts aggregate copy cost. |
| B4 | Infer loan origins. Direct calls use implementation origins and interface calls use their verified conservative contract. Return types use `in T` or `ref T`. Owned user fields cannot contain loans. Stack-local views, tuples, options and results can carry checked loans. |
| B5 | Distinct fields and short reborrows are supported. A partial move cannot leave a hole in a value with custom destruction. `SplitAtMut` checks a split and lends two disjoint slices. Movable self-referential types are outside 0.1. |
| B7 | Single-owner heap allocation uses `Box<T>`. The runtime can share storage inside specified immutable or synchronized handles. User-selected allocators, arenas and general shared user-class owners are outside 0.1. |
| B8 | Drop initialized locals in reverse declaration order and owned fields in declaration order. A synchronous `Drop` hook runs before its fields. A failure escaping it triggers panic. Async or fallible completion uses explicit `Close()`. Panic aborts; general `defer` and `using` are outside 0.1. |

## Mutability and iteration

In `let mut n = items[i];`, the index operation borrows the element for reading, even when it is an integer. The `mut` lets the caller rebind `n` to another element. A write such as `*n = 0;` would fail to compile because the loan is shared. To update the element, obtain an exclusive loan with `items.GetMut(i)`. To change an independent number, use `items[i].Copy()`. This distinction lets a generic collection expose one indexing rule for every element type.

A loop that transfers a noncopyable element inside a conditional poses a harder question. If ownership depended on whether that branch ran, the type checker could rarely prove that the vector was still usable after the loop. Slurb selects one mode for the entire loop. A consuming loop takes the vector at entry, even when it is empty. Code that needs only one item can use `RemoveAt` and retain the rest. The [iteration examples](examples.md#reading-editing-and-consuming-a-vector-d11) show all three modes.

| ID | Edition 0.1 decision |
| --- | --- |
| B2 | `in T` borrows for reading with an optional call-site marker. `ref T` borrows exclusively and requires `ref` at the call. Return multiple values as a tuple. Standalone borrow expressions and `out` arguments are outside 0.1. |
| B3 | `x = value` assigns to a mutable binding. `*x = value` writes through an exclusive loan. A `let mut` loan can be rebound to a compatible loan. Borrowed parameters and iteration variables have immutable bindings. Ordinary fields inherit the access available through their owner. |
| B6 | One owned `class`, `Type(...)` construction and visibility-checked mutation. A `mut` receiver requires exclusive mutable access. Use a function or static method with a by-value parameter to consume an owner. |
| D4 | Field access projects stored data under ordinary visibility and loan rules. Computed accessors use method calls. |
| D11 | Infer a single `foreach` mode from element use. Whole-vector consumption starts at loop entry. `Set` owns the incoming value on success or failure. `GetMut` acquires a slot before a move. `RemoveAt` preserves order. Checked slice splitting, expected-type vector literals and lazy iterators are specified. |
| D14 | Use ordinary lazy iterator adapters and explicit collection. Query syntax is outside 0.1. Allocation and iterator specialization are implementation details when they preserve observable effects. |

## Error propagation and absence

A lookup can fail or find no matching key. Capturing the lookup yields three meaningful outcomes. `Ok(Some(value))` gives the value, `Ok(None)` confirms absence and `Err(error)` means the lookup failed. Ordinary callers can propagate the failure and handle the optional value alone. A caller that can recover uses `try` to inspect both. This keeps recovery points visible even in code with many checked operations.

Recovery can also fail. If a write detects a duplicate key and the rollback loses its connection, the caller needs to act on the lost connection and still find the reason for the rollback. Keeping the first error as context makes both available without requiring intervening functions to translate errors. A handler that propagates the original occurrence preserves its identity.

The same distinction matters when joining a task. A successful `wait h` returns the child's outcome, which can itself be an error. Capturing the join with `try wait h` preserves both layers. For example, `Ok(Err(childError))` means that the join succeeded and the child failed.

| ID | Edition 0.1 decision |
| --- | --- |
| C1 | Ordinary calls propagate typed failures. `try expr` and `try { ... }` capture the outcome as data. `catch` on a stored or freshly captured `Result` handles its error. `Result<T>` defaults to `AnyError` and retains the original typed payload. The source language has no infallibility qualifier. |
| C2 | Capturing a void command yields `Ok()` on success or an error. A bare `Result` value cannot be discarded implicitly. `_ = try Call();` explicitly discards a captured outcome. `_ = Call();` still propagates failures of the call itself. |
| C3 | `AnyError` exposes the concrete typed payload and logical trace. A distinct error escaping `catch` retains its type and trace and links the handled error once as `Context`. Repropagating the original preserves identity. Context belongs to that propagation path. |
| C4 | Bounds, integer overflow, division by zero and malformed text signal typed recoverable errors. Ordinary allocator refusal, a failed `Assert` and explicit panic abort the process with a minimal diagnostic. No unwind, recovery hook or memory-specific `Try...` API in 0.1. |
| C5 | `T?` spells `Option<T>` and `Some(None)` remains distinct from `None`. A successful pattern establishes presence for the lifetime of that proof. Writes or calls capable of invalidating it require a new proof. |
| C6 | Optional chaining flattens one optional member result. Coalescing removes only the outer layer, evaluating the fallback on `None`. Match on the receiver to distinguish nested absence. `null`, `??=` and forced extraction syntax are outside 0.1. |
| C7 | Check definite initialization before use and on successful construction paths. Allow explicit factories. Generic default construction and default zero-initialization of arbitrary classes are outside 0.1. |

## Concurrency and cancellation

A file read can suspend while its caller waits for the contents. The source still expresses the order of operations. The compiler follows the call graph and records suspension in the compiled interface. Changing a synchronous library function to suspend may require a rebuild even when every source call remains valid.

Starting a second read before the first finishes introduces a lifetime that the caller must manage. A local child can borrow stack data because every exit must join it. A failure while preparing the second read still leaves the first child to join. The caller can prepare both sets of arguments up front or capture that failure until after the join. A thread or an independent root can outlive the scope and therefore needs storage that survives it.

Keeping a task on its original thread allows it to hold thread-bound resources across suspension. A blocking call can stall every other task on that worker. Programs with long blocking operations need to account for that cost. Returning from `Main` ends the process, so a program that needs outstanding work to finish must arrange to wait for it.

| ID | Edition 0.1 decision |
| --- | --- |
| A2 | Infer suspension through direct and indirect call contracts. Export effects in compiled metadata. A mixed set of possible targets has a potentially suspending contract. |
| A4 | `start` creates a local child and requires an explicit `wait` on every reachable exit. `spawn` creates an OS thread. Its entry mode is fixed at compile time and uses a plain thread only on proof that the entire operation is synchronous and needs no executor. |
| A5 | Loans may cross suspension while their storage and access remain valid. `start` retains its loans through explicit `wait`. Support interior borrows of ordinary fields and elements while the owner cannot invalidate them. Diagnostics point to the borrow, conflicting use and relevant wait. Suspension hints are optional editor output. |
| A6 | `Executor.Submit` owns and schedules independent roots. `Executor.SubmitLocal` takes an owned callable and binds it to the current worker. Affinity is fixed once a root starts. Remote worker selection by numeric ID is outside 0.1. |
| A7 | `start` enqueues the child on the current thread and returns before its body runs. A blocking system call stalls its worker. A worker switches local tasks on actual suspension, explicit yield or task completion. A CPU loop must yield or run on a separate thread to let siblings progress. Offloading a blocking foreign call must preserve any thread-affine state. |
| A8 | `wait` yields the child's outcome as a `Result`. An `Err` leaves siblings running. Every path that exits a task-owning scope, including implicit failure propagation, must satisfy its explicit wait obligations. |
| A9 | Ordinary calls share cancellation. A `start` task, thread or submitted root is independent. `RequestCancel`, `Cancellation.Check`, `Cancellation.Token` and `Cancellation.With` provide explicit control. `Cancellation.Protect` defers observation during same-task cleanup. `wait` still completes with the child's result. |
| A10 | An OS thread can outlive its creating scope. `wait` delivers its outcome. While the process runs, a failed thread whose handle was abandoned reports once to its `onUnhandled` override or the executable's handler. Thread creation failure propagates to the creator. Returning from `Main` ends the process even with live threads or pending executor work. A global handle has no effect on shutdown. |

## Native interoperability

A native enumerator may need a callback's answer before it can choose the next item. The `sync` adapter lets the foreign caller wait on the invoking thread while the callback completes. Running unrelated queued tasks there could reenter application code while its caller still holds a lock. Restricting the nested executor limits that risk, but a callback that depends on an unrelated queued task can deadlock. The [window enumeration example](examples.md#async-calls-tasks-and-callbacks) illustrates this boundary.

Native code can also retain a pointer after a call returns. A safe registration keeps the context alive through the last callback, including invocations already in flight when registration ends. Keeping loaded providers resident for the process lifetime similarly protects outstanding calls at the cost of retaining library resources.

| ID | Edition 0.1 decision |
| --- | --- |
| A1 | Write `Register(sync Callback)` to supply a blocking entry for a synchronous foreign callback ABI. Slurb callers use the same function declaration directly. |
| A3 | Nested entry drives only the callback, its local descendants and their wakeups. An unrelated queued task may be unable to satisfy a dependency. Automatic drop is synchronous. Computed getters and user-defined operators are outside 0.1. |
| B10 | Infer borrowed, owned and once-callable captures from use and escape. An escaping owned callback must keep its state alive. A native registration retains context through unregister and all in-flight invocations. General events are library-level. |
| C8 | Raw native access is explicitly unsafe. `extern "native"` follows the selected target ABI. Wrappers establish memory, callback and lifetime contracts. Map recoverable errors before returning to foreign code. An escaping Slurb error panics. Foreign unwind across Slurb frames is unsupported. |
| E6 | Validate actual dynamic providers transitively before Slurb initialization or calls. Retain them until process exit. The foreign interface uses the target's native scalar, pointer and callback conventions. Manual unload is outside 0.1. |

## Source structure and notation

A function signature puts the result type before the name and gives each parameter a declared type. This makes the public contract readable without inspecting the body. Inside the function an initializer often makes a local's type clear. The declaration still distinguishes a fixed binding from one that can change.

A module can span files. Keeping imports local to each file prevents a new import in one file from changing name resolution in another. A package lists its sources explicitly so a build can identify its inputs before running any application code. A standalone program can build from a single source file without a manifest.

| ID | Edition 0.1 decision |
| --- | --- |
| D1 | Use braces, semicolons, type-before-name signatures and PascalCase standard-library methods. `let` and `let mut` remain the ordinary local bindings. Conditions and pattern guards require `bool`. |
| D2 | Use case-sensitive explicit modules, file-local qualified imports, package-relative module identity and `public` exports. Multiple files may share one module. Wildcard and global imports are outside 0.1. |
| D3 | Module functions, constructors and static methods are supported. Executables select `Main` and `[OnUnhandled(handler)]`. `slurb.toml` defines package targets. Standalone programs need no manifest. Top-level executable statements and partial or nested type declarations are outside 0.1. |
| D5 | Construct with `Type(...)` and definitely initialize required fields. Post-construction object initializers, primary constructors, `init`, `required` and `with` are outside 0.1. |
| D7 | User-defined operators and extension methods are outside 0.1. Use explicit functions and ordinary method dispatch. |
| D18 | The specified source surface prioritizes inferred suspension, ordinary failure propagation, explicit capture, immutable bindings, nominal interfaces and local borrow checking. |

## Type system and value semantics

Declaring interface conformance on the type gives the compiler a place to report missing operations and conflicting signatures. A generic function can then rely on the bounds in its declaration. This limits how an application can adapt an existing type from another package. A wrapper can supply the desired interface and make the adaptation explicit.

Equality has consequences for stored data. The two spellings U+00E9 and U+0065 U+0301 can look identical and still name distinct dictionary entries. Exact scalar comparison preserves the input. Applications that want canonical equivalence must normalize both insertion and lookup. Separate byte, scalar and grapheme iterators make the unit of a text operation visible.

| ID | Edition 0.1 decision |
| --- | --- |
| B9 | Declare conformance at the nominal type. Check it locally. Support named direct bounds, conditional conformance on those bounds, and borrowed interface dispatch. External implementations, blanket implementations, defaults and class inheritance are outside 0.1. |
| D6 | Use positional calls, exact argument matches before implicit conversions, and diagnose incomparable overloads. Return-, effect- and ownership-only overloads, ordinary named or optional arguments, and variadics are outside 0.1. |
| D8 | Use exact string equality, IEEE float equality and declared field-wise `Equatable`/`Hashable` for eligible user types. Dictionary keys require compatible stable equality and hashing. Raw floating-point keys and universal object identity are outside 0.1. |
| D10 | Closed tagged enums and exhaustive `match` support nested payloads, guards and alternatives. Native enum and flag values enter as explicit integers and permit unknown native values. |
| D12 | `string` contains valid Unicode and `char` is a Unicode scalar. Iterate with `Utf8Bytes()`, `Scalars()` or `Graphemes()`. A bare string has no integer subscript. Equality is exact and normalization explicit. A borrowed text slice converts automatically where an owned `string` is required. Sources and text files default to UTF-8. `File.ReadText` reports `InvalidUtf8` with a zero-based byte offset. `ReadTextLossy` uses U+FFFD, and `ReadBytes` preserves all bytes. A leading UTF-8 BOM is consumed on text file input and omitted by default on output. |
| D13 | Fixed-width signed/unsigned integers, IEEE `float` and `double`, checked integer arithmetic, checked narrowing, typed division and bounds errors, and explicit modular addition. Decimal is a library type. The core specifies literals, implicit integer widening and explicit numeric conversions. |
| D16 | Typed callables carry suspension contracts. Functions, capturing lambdas and borrowed interface dispatch are supported. Built-in attributes have specified meanings. General event syntax, delegate declarations, custom indexers and interface defaults are outside 0.1. |

## Generics and separate compilation

A library may publish a generic operation before a client defines the type it will pass. A shared native body lets that client supply the concrete layout and operations through descriptors. The library can keep its implementation private. Passing descriptors adds arguments and can require indirect operations where specialized code could use a known layout.

Generating a separate body for every concrete type can improve inlining and constant folding. It also repeats compilation work and can increase executable size. Client-side specialization across a library boundary would require access to the implementation and a dependency on its version. The [compiler profile](compiler.md#generic-code-generation) therefore defines a shared entry point. A compiler can specialize internal calls while preserving that entry point. Clean builds, incremental builds and runtime measurements on workloads with many distinct types can guide this choice.

A caller depends on more than the spelling of an imported signature. Changing a returned record's layout, the origin of a loan or a function's suspension behavior can invalidate already compiled code. Checking only the contracts used by the consumer and their dependencies lets a provider add unrelated exports without forcing a rebuild. The [linking example](examples.md#native-linking-and-bootstrap) shows a layout change that preserves the source signature.

| ID | Edition 0.1 decision |
| --- | --- |
| D9 | Share one native body per generic definition. Retain complete runtime type identities, verified bounds and operation tables. Type parameters are invariant. Use direct argument/result inference. The baseline has no specialization requirement. |
| D15 | `typeOf<T>()` exposes concrete type identity. Full object and shared library metadata are mandatory. Unrestricted reflection, dynamic typing, general boxing, expression trees, source generators, user attributes and macros are outside 0.1. |
| D17 | A manifest selects explicit sources for each target. Every consumed signature and layout dependency is checked against the selected artifact. Source conditionals, optional feature resolution and executable build scripts are outside 0.1. |
| E1 | Develop the full edition on Linux x86-64 with System V AMD64 and ELF64. Keep Windows x64 COFF and PE32+ support for the seed and hosted kernel. |
| E2 | The compiler owns x86-64 instruction selection, encoding, object emission and validation of actual providers. The initial toolchain uses the target's system linker for relocation and final image construction. |
| E12 | Validate each function signature actually imported and its relevant type, layout, lifetime, effect and ABI dependencies. A library may add unrelated exports without invalidating an existing consumer. |
| E13 | Typed objects and shared libraries are the module interface. Verify cache provenance. They carry full metadata, including private types. Executables keep descriptors and import contracts needed to run; optional private debug metadata can be stripped. |

## Bootstrap and distribution

A small assembly seed keeps the amount of code needed to start a clean build manageable. Each intermediate compiler must be able to build the next one from documented sources. Rebuilding the same compiler twice and running both stages against the same positive and negative cases checks whether they agree on which programs to accept and how those programs behave.

Byte equality answers a separate question. Paths, timestamps and linker metadata can change an executable without affecting those tests. A reproducibility check can compare the intermediate objects first to isolate differences introduced during linking. The [bootstrap requirements](compiler.md#bootstrap-and-self-hosting) describe the evidence for each stage.

| ID | Edition 0.1 decision |
| --- | --- |
| E3 | The seed and its runtime use x86-64 assembly and direct OS interfaces. Document the smallest subset sufficient to compile the first Slurb compiler. The self-hosted checker must accept its own source under the language rules. |
| E4 | The self-hosting milestone is a clean build from the assembly seed followed by successive rebuilds of the same Slurb compiler source and agreement on the acceptance corpus. The bootstrap path may contain documented intermediate compiler versions. Byte-identical builds add a separate reproducibility check. |
| E5 | Use a small native runtime and direct OS interfaces. Create executors only at statically selected entries. The kernel has a separate freestanding profile and bring-up plan. |
| E7 | Acceptance includes a file-reading CLI, a two-file concurrent reader, compatible and incompatible shared library pairs, ownership rejection cases and the self-hosted compiler. Report clean and incremental timings on a recorded machine and corpus. No unmeasured time limit is promised. |
| E8 | The standard baseline covers text and bytes, vectors, maps, slices, iterators, ownership, cancellation, executors, type descriptors, file I/O and process status. Acceptance requires controllable I/O. Networking, JSON and package registry clients are optional libraries. |
| E9 | Provide `slurb check`, `slurb build` and `slurb test`, English source-span diagnostics and checked-link diagnostics. Editor hints, a formatter and debugger integration are optional tools. |
| E10 | Record the host toolchain and support offline builds with locally installed dependencies. Both sides must understand the same metadata schema and ABI profile and agree on imported contracts. Acceptance compares the behavior of successive compiler stages. Comparing linked executables byte for byte is an optional reproducibility check. |
| E11 | Slurb 0.1 uses `.slurb` source files, the `slurb` driver and the `slurb.toml` manifest. Licensing and publication are independent of technical conformance. The [project license](../../LICENSE) covers this distribution. |
