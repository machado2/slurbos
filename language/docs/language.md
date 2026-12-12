# Zlang 0.1 detailed language rules

These rules and conformance cases accompany the [edition specification](specification.md). Application-level names in examples stand for functions with the stated contracts.

## Requirements

- Use C# as the starting point for syntax.
- Use a single `class` declaration for user-defined types with fields and methods, with immutability by default.
- Support algebraic data types and exhaustive pattern matching with destructuring and guards.
- Check ownership and borrowing at compile time. Use deterministic lifetime management without a garbage collector.
- Support native dynamic libraries with complete type metadata and compatibility checks on the actual provider at load time.
- Propagate typed recoverable failures through ordinary calls. Use `try` to capture a failure as a `Result` value, and `catch` or `match` to handle that value. Provide `Result<T>` as shorthand for `Result<T, AnyError>`.
- Support nullable values.
- Infer which functions can suspend from their implementation and calls. Require a manual low-level declaration only when the compiler cannot obtain the effect from source or imported metadata.
- Wait implicitly on ordinary calls. Use `start` and explicit `wait` for concurrent tasks on the current thread. Use `spawn` to create a new OS thread. Reserve `sync` for rare interop boundaries that require a callback to return synchronously, such as a native function pointer.
- Let the executor distribute independent root tasks across threads. Bind each root and its ordinary call chain to the thread where it starts.
- Emit x86-64 code directly. Bootstrap in assembly and work toward self-hosting on Linux. Preserve Windows as a host for the seed and kernel tests. Include complete type information in native object files and reject incompatible imports at link time.

Project documentation, source identifiers in project examples, diagnostics, and tooling text are written in English. The [decision register](questions.md) maps design questions to the rules of this edition.

## Source conventions

Use braces for blocks, semicolons for statements, type-before-name parameters and return types, and PascalCase for type and method names in the standard library. Modules may contain functions directly. A class member is private to the class by default, and a declaration at module scope is private to that module by default. Use `public` to expose a declaration. Interface requirements are public to users of the interface. An ambiguous call requires qualification or a different signature. Conditions and match guards require `bool`. Use a pattern to inspect an `Option` or `Result`.

In a package, `module Reports;` sets a file's module explicitly. Several files may declare the same module. Moving a file within the package preserves the identity of its declarations if its module declaration stays the same. Use `import Reports.Build;` to bring a public name into file scope, or call `Reports.Build()` directly. A standalone source file may use an unnamed module. Module and declaration names are case-sensitive.

Safe code can read a local or field only after initialization on every path reaching the read. A constructor must initialize every required field before it returns successfully or exposes the whole value to other code. A type that has a meaningful default can provide a constructor or an explicit factory. This preserves invariants such as a nonempty identifier. [Java definite assignment](https://docs.oracle.com/javase/specs/jls/se21/html/jls-16.html)

## What ordinary code looks like

```zlang
public string ReadTitle(string path)
{
    string text = File.ReadText(path);
    string? title = FindTitle(in text);
    return RequireTitle(title);
}
```

`File.ReadText` can suspend and produces a string on success. A read failure propagates immediately, so `FindTitle` never runs on that path. Here `RequireTitle` extracts a present title or signals `ReadError.MissingTitle`. The caller can write `try ReadTitle(path)` to capture either failure. The signature gives the success type.

## Executable entry point and unhandled errors

Each executable selects its unhandled-error handler on its `Main` declaration with `[OnUnhandled(handler)]`. The compiler resolves the function by name, checks its `void (in UnhandledError)` signature and binds it before startup invokes `Main`. The handler can appear later in the file or in an imported module. Selecting `Std.ReportUnhandled` uses the standard reporter. A missing selection is a build error at `Main`. Libraries inherit the host executable's policy.

A recoverable failure escaping `Main` goes to the selected handler with its original typed error and stack trace. The executable then exits with a nonzero status. While the process is running, `wait` on a spawned thread delivers its outcome to the caller. While the handle can still be joined, the runtime retains a failed outcome. Once both failure and abandonment of the handle have occurred, dispatch the error exactly once, regardless of their order. Use the thread's `onUnhandled` override when supplied, otherwise use the executable's handler. After normal reporting of a thread failure, the process continues. Failure to create the OS thread propagates at the `spawn` expression in the caller.

When `Main` returns, its return status becomes the process exit status and the process terminates immediately. This applies when an async `Main` completes; suspension leaves the process running. Live OS threads, queued tasks and executors cannot extend the process lifetime, even if a global owns their handles. Shutdown performs no implicit join, executor drain or cancellation grace period. Unfinished work can be interrupted mid-operation, without running its remaining cleanup or error handlers. Code requiring completion must arrange it before `Main` returns. The existing explicit `wait` requirement for scoped `start` tasks still applies to every ordinary return from their owning scope. [Go program execution](https://go.dev/ref/spec#Program_execution)

The package manifest, `zlang.toml`, describes package information, dependencies and build targets. Each executable target selects its handler in source. A single-file executable can declare its entry point and error policy without a manifest.

## Async execution

The compiler generates a state machine for a call that needs to suspend. Its frame holds the resume point and the values needed after suspension. The runtime executor schedules ready tasks and resumes each started task on its original thread. An ordinary call runs within the caller's task and uses its executor implicitly.

Several owners can share an executor. For example, a window can keep handles to its independently submitted preview roots and wait for their outcomes while the executor continues serving other windows. Scheduling a task on that executor does not by itself transfer responsibility for waiting or handling its outcome.

### Calls and waiting

- Ordinary signatures describe the completed value. A function inherits the ability to suspend from any directly called operation that may suspend. The inference crosses modules through compiled interface metadata and propagates through recursive call cycles. `Main` follows the same rule. Startup enters an executor if the inferred effect requires one.
- Public APIs expose their inferred suspension effect in compiled metadata. Client compilation can use that effect from the compiled interface. Changing whether an exported function can suspend changes its compiled contract, even when its source signature stays the same.
- A primitive that registers an OS completion and suspends can be an intrinsic or carry a manual low-level marker. A raw OS function that submits a request and immediately returns has its own synchronous foreign ABI. The suspension starts in the operation that waits for the completion, and the compiler records that effect there.
- A direct call runs as part of its caller's task. At a potential suspension point, the compiler implicitly waits and then produces the declared value. Concurrent child execution starts explicitly. For indirect calls, the compiler uses the static callable type or dispatch contract to determine the effect. A callable that may refer to either a synchronous or a suspending implementation has a potentially suspending contract. A particular target may be selected at runtime under that contract without changing the statically selected execution mode.
- Resolve call targets from types and declarations. An expected result type does not switch an async call into a task-producing expression. Start concurrency explicitly.
- Evaluate arguments left to right, including calls that suspend. For `Combine(Left(), Right())`, an async `Left()` completes before `Right()` begins. Preserve short-circuiting for `&&`, `||`, `?.`, `??`, and conditional expressions.

```zlang
public Report LoadReport(string titlePath, string bodyPath)
{
    let titleTask = start File.ReadText(titlePath);
    let bodyTask = start File.ReadText(bodyPath);

    let titleResult = wait titleTask;
    let bodyResult = wait bodyTask;
    return Report(titleResult.OrPropagate(), bodyResult.OrPropagate());
}
```

After its arguments are evaluated, `start` enqueues the child task on the current thread and returns an owned handle before any of the child's body executes. The child becomes eligible immediately and may run when the scheduler next gets control. `wait` consumes the handle and yields the completed outcome as a `Result`, suspending the current task if needed. The compiler requires a completed explicit `wait` on every reachable exit from the scope that owns an outstanding task. Check fallthrough, early return, error propagation, and other transfers of control. Leaving the scope with an unconsumed handle is a compile-time error. An ordinary block does not perform a join on exit.

`LoadReport` waits for both tasks before propagating either error. Calling `titleResult.OrPropagate()` before `wait bodyTask` would allow an error to leave the scope with a child still outstanding. The compiler rejects that path. `OrPropagate()` is the library method for propagating a stored failure.

Use `wait` with a join handle. It yields the child's outcome as a `Result`, including `Ok()` for successful completion of a void operation. A child's `Err` is available as data. Prefix `try` always captures evaluation, so applying it to a completed result does not unwrap that result. Ordinary calls produce their success value or propagate a failure. Editors can display inferred suspension as an optional hint.

### Synchronous foreign callback boundary

```zlang
int OnConfigRequest()
{
    let config = try LoadConfig("settings.json");
    return ToNativeStatus(config);
}

void InstallCallback()
{
    Native.RegisterConfigCallback(sync OnConfigRequest);
}
```

The compiler infers that `OnConfigRequest` may suspend. A Zlang caller that accepts this callable can suspend until it receives the `int`. A foreign API expecting a synchronous native callback needs an entry point that returns the `int` according to its ABI. Write `sync OnConfigRequest` at the conversion to that callback type. The same declaration works for ordinary Zlang callers. An already synchronous function can use ordinary compatible FFI conversion.

The compiler can generate a synchronous ABI entry point for the same function body when that conversion is used. When the foreign caller invokes it, the entry point drives the operation on the calling thread until completion and returns the ABI value. `sync` applies to exporting or converting the callback. Ordinary calls continue to use inference.

When native code calls back on a thread already running a Zlang task, the synchronous entry drives only that callback, its ordinary calls, and local descendants it creates with `start`. The executor processes the I/O completions and wakeups needed to resume them on the invoking thread. Unrelated Zlang tasks ready on that thread stay queued until control returns to the outer executor. If the callback reenters foreign code that calls back again, the same rule applies to the innermost invocation. Explicit `wait` obligations inside a callback still apply.

A callback can wait for independent I/O or work on another thread. If the only producer it needs is an unrelated queued task on this thread, or code after the outer native call, both sides can wait indefinitely. The bridge does not broaden the set of runnable tasks to break the dependency. This scheduling rule governs Zlang's executor. A native library can still invoke its own callbacks according to its API.

### Scheduler and task lifetime

- An executor may distribute independent roots among worker threads before the roots start. Once a root begins on an OS thread, its active call frames, continuations, and thread-affine local children stay on that thread for their lifetime. Scheduling on an occupied worker is cooperative. Other ready tasks can run when the current task actually suspends, explicitly yields, or finishes. An ordinary loop has no implicit scheduler yield. A long computation can yield explicitly or run on its own thread.
- `spawn` creates a new OS thread for the operation. At compile time, each `spawn` site selects its thread entry from the inferred effect or static callable contract. Use an ordinary native entry only when the compiler can prove the operation cannot suspend and needs no executor. Otherwise start an executor on that same thread. Selecting a callable at runtime does not select an executor mode for that site. Ordinary synchronous functions called from an async task retain their synchronous implementation.
- The creating scope may exit while the thread is still running. Its handle may be discarded without waiting or issuing a separate detach operation. Use `wait handle` for an optional thread join. On a thread handle it waits for termination and obtains the operation's result. Executor submission may select an existing worker thread. Data crossing either boundary is subject to the transfer rules, and a spawned thread must not retain a borrow that would become invalid when the creating scope exits. Every spawned thread is bounded by the lifetime of the process.
- The OS or I/O workers can service external operations and post completion to the owning worker. The continuation resumes there. A CPU-intensive loop or blocking call delays other tasks assigned to the same worker.
- A dispatch operation that may move captures or arguments to another worker checks the transferred payload. A root can create a thread-bound resource once it starts. A root that already owns one needs a local entry or a root pinned to that resource's thread. A result delivered across workers and any shared borrows have their own transfer or sharing checks. Ordinary calls and local handles impose no `Send` requirement on their state or on their locals across suspension. Rust provides a reference point for the distinction between transfer and sharing. [Rust Book on Send and Sync](https://doc.rust-lang.org/book/ch16-04-extensible-concurrency-sync-and-send.html)
- A child's completed outcome is a `Result` at `wait`, independent of whether the compiler can prove that its body succeeds. Receiving `Err` leaves the decision to inspect or propagate it to the caller. A child returning an error does not itself cancel sibling tasks. Failure and normal exits must account for all outstanding handles through explicit waits.

### Cooperative cancellation

An ordinary implicitly awaited call continues the caller's task and uses its cancellation request, including across further ordinary calls. The compiler can add or remove a suspension point without changing which task receives a request. Each `start` creates an independent task with its own cancellation state. Requesting cancellation of the caller or one child leaves other tasks alone. To connect separate tasks, code must explicitly request cancellation of the other task or arrange for both to observe a shared signal.

Cancellation is a cooperative request to stop work. An operation can observe the request at cancellable I/O or an explicit check. If it exits because of the request, its outcome is the ordinary typed error `Cancelled`. A request can race with completion. A task that completes normally keeps its successful result, and a task that fails for another reason keeps that error. Repeated requests have the same effect as one. Cleanup runs before task completion. Outstanding I/O may require a cancellation acknowledgement or a late completion before the underlying storage can be released. A loop that never checks for cancellation may delay a wait.

In `LoadReport`, the parent may wait for the title task while the body task has already returned `Err`. The result remains available for `wait bodyTask`. A request to cancel the parent while it is in `wait` leaves the child running. The join completes with the child's outcome and satisfies the explicit wait obligation. Use `Cancellation.Token()` and `Cancellation.With(token, callable)` to connect selected work.

A cleanup function can use `Cancellation.Protect(callable)` for the part of its implementation that must still run after its task receives a cancellation request. A transaction's `Rollback()`, for example, can protect its undo writes and their flush. The caller invokes the method normally. Within the protected region, ordinary calls on the same task can suspend and resume while observation of that task's cancellation request is deferred. A request already pending on entry or received during cleanup remains pending. On success or failure, leaving the region restores the enclosing cancellation behavior. A subsequent unprotected cancellation point can observe the request. A rollback I/O failure propagates with its own error and trace. Protection applies only where the implementation requests it.

### Suspension and reentrancy

A local task may run while another task is suspended. Code that reads shared state, makes an implicit-wait call, and then acts on the earlier value can observe a stale snapshot. Single-threaded ownership avoids data races across threads. Code using a shared mutable snapshot must recheck its assumptions after potential suspension when intervening tasks can change it.

The borrow checker allows a loan to survive suspension in an ordinary, implicitly awaited call or a scoped child task when the call and task contracts establish three facts.

1. **Lifetime.** The owner's storage remains alive until the borrower completes, including any cancellation cleanup. A scoped child can retain the loan while an explicit `wait` is guaranteed before the storage is released. An escaping callback, a detached task, or a longer-lived value cannot retain the loan past the owner's lifetime.
2. **Address stability.** The compiler puts borrowed storage in a location that stays valid through suspension. For example, a live local in a suspended caller can occupy a stable slot in its task frame. Thread affinity describes where code runs. Storage placement determines whether an address stays valid.
3. **Access.** A live `ref` excludes conflicting reads and writes by the caller and any other safe access path. A live `in` permits reads and excludes conflicting writes. Ownership and borrowing rules prevent aliasing through task captures and shared state unless a separate contract permits it.

```zlang
void RefreshTotal(ref Order order)
{
    int newTotal = Pricing.FetchTotal(order.Id); // May suspend.
    order.SetTotal(newTotal);
}
```

For `RefreshTotal(ref order)`, the loan lasts until the direct call returns. For a local child, the loan begins at `start` and stays active until the explicit `wait` completes. Requesting cancellation does not release the loan. Until completion is established, the owner cannot move or drop the value or access it in a way that conflicts with the loan. If the result itself contains a borrow, that returned borrow has its own lifetime.

```zlang
let mut order = Order(42);
let task = start RefreshTotal(ref order);
// PrintSummary(in order); // Compile error: the child still holds the loan.
let outcome = wait task;
outcome.OrPropagate();
PrintSummary(in order); // Allowed after the child completes.
```

The checker can reject references into a container when it cannot establish that the element stays in place. It checks that a borrowed local lives through the explicit wait on every path that leaves the scope. Stable storage and a live owner also remain necessary if another task runs on the same thread. [Rust on ownership](https://doc.rust-lang.org/book/ch04-01-what-is-ownership.html) · [Rust on address stability](https://doc.rust-lang.org/std/pin/index.html)

An editor may highlight implicit suspension points, and the compiler can report their exact location when diagnosing a conflicting loan. [Swift concurrency](https://docs.swift.org/swift-book/LanguageGuide/Concurrency.html) · [Microsoft on continuation context](https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/quality-rules/ca2007)

## Ownership and resources

- The expression that creates a value produces its first owner. That owner can transfer ownership or lend access. Assignment, passing an argument by value, and returning a value implicitly transfer ownership for types outside the cheap-copy contract. After a move, the source becomes unavailable. A mutable local can be reinitialized.
- The `Copy` interface permits implicit copies and includes both small primitives and `string`. A user-defined type must opt in explicitly, for example with `class Point : Copy`. The `Clone` interface exposes copying that callers cannot assume is cheap. Deep-copying a vector is an example of an explicit clone. String copies preserve value semantics. Copying an owned string may share immutable storage. Creating an owned string from a borrowed slice may copy the entire slice. Zlang accepts that cost even for large slices. The backing representation is implementation-defined and its ABI layout is recorded.
- A parameter declared `in T` takes a read-only borrow. Its caller can write `Inspect(buffer)` or mark the borrow explicitly as `Inspect(in buffer)`. A parameter declared `ref T` takes an exclusive mutable borrow and requires `ref` at the argument site, as in `Fill(ref buffer)`. An unqualified parameter takes its argument by value. Borrow rules apply to fields, slices, captures, and references returned from functions. Lifetime relationships are inferred and checked by the compiler. Source code requires no lifetime annotations.
- Infer the kind of loan and its lifetime from arguments, method receivers, and borrowed results. A local may hold a loan returned by an operation such as a checked indexed read. Implicit borrowing at typed boundaries is supported. Standalone borrow expressions are outside 0.1.
- A returned borrow must refer to storage that survives the call. Infer the possible origins from the values that can reach a return, including borrowed results of other calls. If either of two inputs can supply a read-only result, both must remain valid for its uses and both exclude conflicting writes during that time. If only one can supply it, using the other input inside the function adds no restriction after the call. Reject a return path that can expose a local that is about to be dropped. Export the inferred contract in module metadata so callers can check these rules across libraries.
- Distinct ordinary fields of the same mutable owner may be borrowed exclusively at the same time. A loan on the whole owner conflicts with either exclusive loan. Two runtime indices need a checked collection operation or proof of disjointness. Safe code cannot return a reference to a local or keep an element borrow across an operation that may invalidate it. [Rust on splitting borrows](https://doc.rust-lang.org/nomicon/borrow-splitting.html)
- A short reborrow through an exclusive loan temporarily restricts the original access. That access becomes available again after the reborrow ends.
- Owned resources drop deterministically on normal scope exits, including exits due to propagated failures. A scope drops initialized locals in reverse declaration order. An owned value drops its initialized fields in declaration order. Moving transfers the obligation to drop. Assigning a replacement drops the previous value after successful evaluation of the right-hand side. An operation that needs to report a close error exposes an explicit fallible call. Panic terminates the process without guaranteed cleanup. [Rust destructor rules](https://doc.rust-lang.org/reference/destructors.html)
- Automatic drop is synchronous. Check the inferred suspension effect of a cleanup hook, including imported calls, and reject a hook that could suspend. Resources needing an asynchronous flush or close expose an ordinary `Close()` method. After a successful close, drop releases any remaining local resources without repeating the close. A value with a custom cleanup hook must keep its fields initialized for that hook. Moving a field out and leaving it empty is a compile-time error.
- The general object model uses one owner. Borrowing permits shared access without transferring that ownership. The edition provides explicit standard synchronized handles and excludes class inheritance. Dereferencing a raw pointer or trusting an unverified foreign memory contract requires an `unsafe` boundary. A safe wrapper must establish size, alignment, initialization, lifetime and aliasing as applicable. [Rust unsafe obligations](https://doc.rust-lang.org/reference/unsafe-keyword.html)

The example below treats `Buffer` as an owning value. The last use of `size` is independent of the temporary borrow from `Length`.

```zlang
let mut buffer = Buffer.Create();
int size = Length(buffer);
Fill(ref buffer);
Buffer filled = buffer;
Print(size);
Print(Length(filled));
```

### Assignment through a borrow

`x = value` assigns to the binding named `x` and requires a mutable binding. A `let mut` local holding a loan can be rebound to another compatible loan. The previous referent keeps its value. The names introduced by `in` parameters, `ref` parameters and `foreach` are immutable bindings.

`*x = value` replaces the value in the borrowed location and requires an exclusive loan. A checked borrow can be used this way in safe code. A read-only loan rejects the write even when its binding is mutable. The same destination rule applies to compound assignment such as `*x += 1`. Field access already identifies the destination, so `report.Reviewed = true` needs only exclusive access to the field.

## Classes and mutability

The language has one `class` declaration for types that group fields and methods. Its default representation is an owned value. Ordinary assignment uses the ownership rules above. The declaration has value semantics regardless of storage. An explicit owner such as `Box<Item>` can allocate an `Item` on the heap, while an embedded `Item` field can be stored inline. A call such as `Item(...)` invokes the constructor resolved for the type. Construction initializes all required fields before returning the value.

`Box<T>` provides standard single-owner heap storage. Moving a box transfers the allocation. Dropping it destroys the contained value and frees the allocation. A recursive type can use a boxed link so its inline representation has finite size.

Mutability follows the Rust model for local bindings and field access. Use `let` for immutable local declarations and `let mut` to opt into mutable local access. Both can infer the type from the initializer. The `mut` method modifier declares that the caller must have exclusive mutable access to the receiver, as Swift does for mutating methods on value types. [Rust variables](https://doc.rust-lang.org/book/ch03-01-variables-and-mutability.html) · [Rust field access](https://doc.rust-lang.org/book/ch05-01-defining-structs.html) · [Swift methods](https://docs.swift.org/swift-book/documentation/the-swift-programming-language/methods/#Modifying-Value-Types-from-Within-Instance-Methods)

```zlang
public class InventoryItem
{
    public string Sku;
    private int Quantity;

    public InventoryItem(string sku, int quantity)
    {
        Sku = sku;
        Quantity = quantity;
    }

    public int InStock() => Quantity;

    public mut void Restock(int amount)
    {
        Quantity += amount;
    }
}
```

- Fields are initialized during construction. A write after construction requires mutable access to the enclosing value and permission to access the field. Field declarations carry ordinary types and visibility.
- Plain instance methods borrow their receiver read-only. A `mut` method requires an exclusive mutable borrow, equivalent to an implicit `ref` receiver. The compiler checks the same loan conflicts as for a `ref` argument.
- An immutable local gives access to its owned value for reading or moving. A mutable local additionally allows replacing the whole value and lets code borrow it exclusively for mutation. A read-only borrow cannot obtain a mutable access path to an ordinary owned field, including through a nested class. Standard synchronized handles control access to their internal shared storage.

```zlang
let snapshot = InventoryItem("A-42", 10);
Print(snapshot.InStock()); // Allowed.
snapshot.Restock(5);       // Compile error: immutable binding.

let mut item = InventoryItem("A-42", 10);
item.Restock(5);           // Allowed while no conflicting borrow exists.
item.Sku = "B-15";         // Allowed: the field is public and the owner is mutable.
item.Quantity = 0;        // Compile error outside the class: the field is private.
item = InventoryItem("B-15", 0); // Replaces the entire value.
```

## Interface conformance

A named type declares each interface it implements. For example, `class DiskStore : Store` asks the compiler to validate the complete contract at the class declaration. A type with a coincidentally matching set of methods needs its own conformance declaration before it can meet `where T : Store`.

```zlang
public interface Store
{
    string Read(string key);
    bool Contains(string key);
}

public class DiskStore : Store
{
    public bool Contains(string key) => File.Exists(key);
}
```

Report the missing `string Read(string key)` at `DiskStore : Store`, with a reference to the interface declaration. If the class has a close match with different types or ownership qualifiers, report the expected signature and the implementation signature. For a generic call with an unsatisfied constraint, point to the particular `where` clause and the concrete type that failed it.

```zlang
string ReadConfig<T>(in T store) where T : Store
{
    return store.Read("settings.json");
}
```

The generic body can use the requirements it declares, and each caller provides a verified conformance record. A generic class can declare a conditional conformance using direct bounds on its named parameters, such as `class CachedStore<T> : Store where T : Store`. The checker looks up the declared implementation for the specific type and interface and checks its stated bounds. General blanket implementations, overlapping conformances and chains of associated types are outside this edition. These restrictions keep diagnostics focused and limit the number of candidates to inspect. The language supports explicitly parameterized interfaces, such as `Iterator<T>`. [C# interface implementation diagnostics](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/compiler-messages/interface-implementation-errors) · [Rust trait solver](https://rustc-dev-guide.rust-lang.org/solve/trait-solving.html)

Export verified conformance records in compiled metadata alongside types, method signatures, and inferred effects. A consumer can use the records to type-check calls and construct the operation tables required by shared generic code. Declare conformance on the nominal type.

For an interface method returning a borrow, the compiler publishes the possible borrow origins permitted by the interface signature. Include any input or receiver from which a conforming implementation could borrow. Each implementation must stay within this contract and can use fewer origins. A call through the interface uses the published contract even when compiled separately from its implementations. A direct call to a known implementation uses that implementation's inferred contract.

### Cheap copying and explicit cloning

The `Copy` conformance is compiler-derived and supports both implicit copies and an explicit read-only `value.Copy()` operation. Both use the same copy operation, including in shared generic code. The compiler checks each field's eligibility and reports an unsupported field at the conformance declaration. Compiler-provided built-in operations can implement ownership-aware copying for types such as `string`. General user code belongs in explicit `Clone()`.

```zlang
class Point : Copy
{
    public int X;
    public int Y;

    public Point(int x, int y)
    {
        X = x;
        Y = y;
    }
}

let original = Point(2, 3);
let implicitCopy = original;
let explicitCopy = original.Copy();
```

The `Copy` conformance also supplies `Clone` through the same operation, so a generic API requiring explicit duplication can accept cheaply copyable values without a second declaration. This does not grant `Copy` to classes that only implement `Clone`. Rust's opt-in and its relationship between the two traits are reference points. [Rust Copy](https://doc.rust-lang.org/std/marker/trait.Copy.html) · [Rust Clone](https://doc.rust-lang.org/std/clone/trait.Clone.html)

When a class declares `: Clone`, the compiler supplies a field-by-field implementation if all fields support `Clone`, the class has no custom destruction, and it supplies no implementation. A type with custom destruction must define its clone operation when it opts in. A class may provide its own `Clone()` when it needs different behavior. If the compiler cannot derive the declared conformance, report the field that prevents derivation at the class declaration. For a generic class, declared constraints can establish that its fields are clonable.

## Algebraic data types and pattern matching

A `class` with several fields is a product type. A tagged union is a sum type whose value belongs to one of several declared variants. Declare a tagged union with `enum`. Variants can carry different types and numbers of values. `Result<T, E>` has the same shape, with `Ok(T)` and `Err(E)` variants.

```zlang
public enum Token
{
    Number(int value),
    Text(string value),
    End
}

public string Describe(in Token token)
{
    return match token
    {
        Token.Number(n) if n < 0 => "Negative number",
        Token.Number(n)          => $"Number {n}",
        Token.Text(text)         => $"Text: {text}",
        Token.End                => "End of input"
    };
}
```

A `match` expression evaluates the input once and selects the first arm whose pattern and optional guard match. The compiler checks that all variants and payload patterns are covered. A guarded arm alone does not cover its variant. Patterns can bind payloads, nest patterns, combine alternatives with `|`, and ignore parts with `_`. Scrutinizing an `in` borrow can bind views of its payloads. A by-value match can transfer an owned payload under the usual move rules. Guard evaluation must preserve those payloads for subsequent arms until an arm is selected. [Rust enums](https://doc.rust-lang.org/book/ch06-01-defining-an-enum.html) · [Rust match expressions](https://doc.rust-lang.org/reference/expressions/match-expr.html)

The examples use the Rust-style `match value { ... }` spelling and `if` guards. Use explicit integers and checked decoding for native enum and flag inputs.

## Nullable values and results

- `T?` means `Option<T>`, with `Some(T)` and `None` as its two cases. Plain `T` is non-nullable. Nested optionals preserve distinct cases such as `None` and `Some(None)`. Layout may exploit unused bit patterns while preserving these distinctions. [Rust Option](https://doc.rust-lang.org/std/option/) · [Kotlin null safety](https://kotlinlang.org/docs/null-safety.html)
- `receiver?.Member` evaluates the receiver once. On `None` it yields `None` and skips the member access, including argument evaluation for a method call. On `Some(value)` it accesses the member under the ordinary ownership and call rules. A nonoptional member result is wrapped in `Some`. An already optional member result is returned as-is, preserving any deeper nesting. Code that needs to distinguish an absent receiver from an absent member can match on the receiver first.
- Extract payloads with patterns. `maybe ?? fallback` evaluates its left operand once. It unwraps one outer `Some` or evaluates the fallback for `None`, under the same ownership rules as the equivalent match. With a nested optional, `Some(None)` yields the inner `None` and skips the fallback. A fact established by a pattern or guard remains usable while the checked value stays valid. A reassignment or call that can change the checked storage invalidates that fact. [C# null coalescing](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/operators/null-coalescing-operator) · [TypeScript control-flow narrowing](https://www.typescriptlang.org/docs/handbook/2/narrowing.html)
- Ordinary calls produce their declared success value. A recoverable failure skips subsequent operations and propagates to the nearest enclosing capture boundary, across function calls when needed. Infallibility has no source annotation or function-type distinction. A compiler proof can eliminate redundant checks while preserving source types, control flow and public module compatibility.
- `try expr` and `try { ... }` capture evaluation as a `Result`. Success produces `Ok(value)`, or `Ok()` for a void operation. The first propagated failure produces `Err(error)`. A block's final expression supplies its success value. A `Result` returned as ordinary data stays intact, so capturing a successful expression whose value is `Err(e)` produces `Ok(Err(e))`. Expected types and optimization settings do not switch these behaviors.
- `result catch (error) => Handle(error)` yields the success payload on `Ok` and evaluates the handler only on `Err`. The handler can supply a replacement of the success type or propagate a failure to an enclosing boundary. A result can also be stored, matched or explicitly repropagated. `Result<T>` defaults to `AnyError`, which preserves the concrete error and its payload. An explicit `Result<T, E>` can represent a particular error type.
- Propagated failures carry a stack trace by default. Record the origin and the logical call path traversed by the failure, including across suspension. Keep the trace with the captured error through storage, a task join and repropagation. A failure escaping the program entry point is reported with its type and trace. A new failure escaping a `catch` handler retains the handled error as `Context`. Propagating the same error retains its identity without a self-link. Panic aborts the process.
- A bare expression statement cannot discard a `Result` value. For an ordinary void command, `WriteLog(entry);` propagates failure and `_ = try WriteLog(entry);` deliberately discards the captured outcome. A lookup returning `T?` can be captured to distinguish `Ok(None)` for a missing key from `Err(e)` for a lookup failure. The single-valued type `void` can be used as a generic success type. [Kotlin Unit](https://kotlinlang.org/api/core/kotlin-stdlib/kotlin/-unit/)
- A built-in indexed read yields a read-only loan on success and signals `BoundsError` for an invalid index. `try items[index]` captures either outcome. The loan rule is uniform for every element type, including `Copy` types. A mutable binding may be reassigned to a compatible loan. Calling `Copy()` on a borrowed cheaply copyable element produces an independent owned value.
- `items.Set(index, value)` takes its replacement by value. On success it stores the replacement, drops the previous element and completes with `void`. On an invalid index it leaves the vector unchanged, drops the replacement and signals `BoundsError` with the requested index and length. A noncopyable argument moves into the call on either outcome.
- To retain a replacement on a bounds failure, capture `try items.GetMut(index)` first. The success arm receives an exclusive loan and can move the replacement into the slot with `*slot = value`. The error arm still owns the replacement. `items.RemoveAt(index)` transfers ownership of a removed element and preserves the order of the remainder.
- If the allocator reports that an ordinary allocation cannot be satisfied, the runtime raises a panic. The ordinary allocation API has no recoverable out-of-memory result. Panic aborts without unwinding, including at a foreign boundary.

## Numeric and text operations

`int` is a signed 32-bit integer and `long` is a signed 64-bit integer on every target. A literal used where an integer type is required must fit the destination. [C# integral types](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/builtin-types/integral-numeric-types)

Ordinary fixed-width integer arithmetic signals the typed recoverable error `Overflow` when the runtime result falls outside the result type's range. This applies to addition, subtraction, multiplication and their compound assignments in both debug and release builds. For `count += 1`, detect overflow before writing to the counter. `try (price * quantity + fee)` captures overflow from either operation with its original trace. `TryAdd(a, b)` has the outcome of `try (a + b)`. `WrappingAdd(a, b)` performs addition modulo two to the power of the integer's bit width.

An implicit conversion between integer types is allowed when every source value fits the destination. Other conversions of integer variables require an explicit cast. For example, `(byte)count` checks that the value is in 0 through 255 and propagates `Overflow` if it falls outside that range. An integer literal can take any expected integer type that represents its value.

Integer division truncates toward zero. A zero divisor for division or remainder propagates `DivideByZero`. Dividing the minimum signed integer by −1 propagates `Overflow`. Its remainder by −1 is zero, which fits the result type. These rules apply in debug and release builds.

Two strings compare equal with `==` exactly when they contain the same sequence of Unicode scalar values. Dictionaries use this rule for string keys by default. For example, U+00E9 and U+0065 followed by U+0301 are distinct keys. An application that wants canonically equivalent spellings to share a key can normalize to NFC on both insertion and lookup. Equal keys must have equal hashes. [Unicode normalization](https://www.unicode.org/reports/tr15/)

A string slice borrows its source. Binding the slice with `let` or passing it to a read-only text operation can use that borrow directly. Where the expected type is an owned `string`, the slice converts automatically. This applies to a return value, a by-value string parameter, or an owned string field. The resulting string owns its text independently of the source. For a proper slice, the conversion copies the selected text so the rest of the source can be released. Returning a slice of a local as an owned `string` performs this conversion while the local is still alive. A return that promises a borrow still requires a surviving source.

Safe `string` values contain valid Unicode. A `char` is one Unicode scalar value, including supplementary characters and excluding surrogate code points. The in-memory layout of an owned string remains an implementation choice.

A bare string has no integer subscript. `text.Utf8Bytes()`, `text.Scalars()` and `text.Graphemes()` iterate encoded bytes, scalar values of type `char`, and extended grapheme clusters respectively. For U+0065 followed by U+0301, the three sequences contain three UTF-8 bytes, two scalars and one grapheme cluster. Locating the nth cluster can require scanning the text. [Unicode text segmentation](https://www.unicode.org/reports/tr29/)

Zlang source files and the default text file APIs use UTF-8. `File.ReadText(path)` propagates `InvalidUtf8` with the zero-based file byte offset at the start of the first ill-formed sequence. In a source file the compiler reports the same location as a diagnostic. `File.ReadTextLossy(path)` replaces each maximal ill-formed subpart with U+FFFD and resumes decoding. Both readers propagate I/O failures normally. The compiler and both readers consume one optional leading UTF-8 BOM and preserve U+FEFF elsewhere. Offsets count from the beginning of the original file, including the BOM. `File.WriteText` emits UTF-8 without adding a BOM. `File.ReadBytes` preserves the exact byte sequence. [Unicode encoding forms](https://www.unicode.org/versions/Unicode17.0.0/core-spec/chapter-3/) · [Unicode BOM FAQ](https://www.unicode.org/faq/utf_bom.html)

## Collection iteration

`foreach (item in items)` uses the same header for reading, editing and consuming a vector. The compiler selects one mode for the entire loop from its body and the signatures of the operations it calls, including imported signatures.

| Use of an element in the body | Mode and required access |
| --- | --- |
| Read fields or call read-only methods | Borrow for reading, including for `Copy` elements and on the vector's last use |
| Assign through `*item`, write a field, call a mutating method or pass the element to a `ref` parameter | Borrow exclusively for in-place editing. The source must permit exclusive access, for example through a `let mut` owner or a `ref` parameter |
| Transfer the original element to another owner | Consume the owned vector at loop entry and check each use of the owned element under ordinary ownership rules |

In exclusive iteration, editing a field of the current element changes the value stored in the vector. The vector remains available after the loop. An edit through an `in` parameter or immutable owner is a compile-time error. Report the write or mutating call and the declaration that limits access. A live conflicting loan also prevents exclusive iteration. An `if` around an in-place write still requires exclusive access when the loop starts. A body that also transfers an original element selects consuming iteration and must satisfy ordinary move and mutability checks on its individual operations.

In consuming mode the vector moves into the iterator at loop entry, even if the transfer occurs inside an `if` whose condition is false for every element. Each yielded element drops at the end of its iteration unless ownership has transferred. A `break`, early return or propagated error also drops the unvisited elements under normal scope-exit rules. To take one element and keep the vector, use `items.RemoveAt(i)`.

The ordinary move checks apply at loop entry. A borrowed vector, an outstanding conflicting loan, or a later use of the moved vector produces a diagnostic. Point to the operation requiring the element, and to the borrow or use that conflicts. When the caller needs two independent values and the element supports it, suggest an explicit `Copy()` or `Clone()` at the transfer site. The compiler never inserts a clone to repair a conflict. An explicitly constructed iterator yields its declared item type, including a possible `Result` that the caller handles in the body. [C# foreach](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/statements/iteration-statements) · [Rust iterator ownership modes](https://doc.rust-lang.org/book/ch13-02-iterators.html)

Both borrowed modes prevent structural changes that could invalidate the iterator. Lazy iterator adapters start traversal when their items are requested. Collecting an iterator materializes the output explicitly. Writable collections are invariant in their element type. A function accepting a writable collection of a broader type could otherwise insert an element the actual collection cannot hold. Retaining multiple exclusive element loans needs proof of disjointness. `Slice(first, end)` and `SliceMut(first, end)` check half-open bounds. `SplitAtMut(mid)` consumes an exclusive slice and produces two disjoint exclusive views.

## Behavioral cases for conformance

| Case | Required behavior |
| --- | --- |
| A text file contains `EF BB BF 41 C3 28` | Strict reading reports `InvalidUtf8` at original byte offset 4. Lossy reading yields `"A\uFFFD("`. Raw reading returns all six bytes |
| A valid four-byte UTF-8 scalar crosses an I/O buffer boundary | Strict and lossy readers both decode the same scalar |
| A string contains U+0065 followed by U+0301 | Scalar iteration yields two `char` values and grapheme iteration yields one cluster |
| A task completes successfully just before a cancel request | Waiting returns the successful result. A task that exited because of cancellation instead yields `Err(Cancelled)` |
| A task starts a child, then makes an ordinary call that reaches cancellable I/O | A request targeting the parent is visible to that I/O. The child and its own ordinary calls keep their independent cancellation state |
| A cancel request arrives before or during a rollback's protected flush | The flush can suspend on the same task and finish. After success, the next unprotected cancellation check observes the pending request |
| A protected undo write fails while cancellation is pending | The rollback reports the write error. The caller's cancellation behavior is restored and the request remains pending |
| A parent receives a cancellation request during `wait child` | The wait retains the child's loans through completion and delivers the child's result. The request does not cancel the child |
| A cleanup hook calls a library function whose metadata says it may suspend | Compilation rejects the hook and identifies the call that may suspend |
| An integer variable containing 256 is cast to `byte` | The cast propagates `Overflow` in both debug and release builds |
| A signed minimum integer is divided by −1 or used as the dividend in remainder by −1 | Division propagates `Overflow`. Remainder evaluates to zero |
| A source file moves between directories in the same package and retains its module declaration | Qualified names and module visibility remain unchanged |
| A local child has CPU work before its first suspension, or completes without suspending | `start` returns its handle before the child begins that work. The child later runs on the same thread |
| `Main` returns 7 while a globally held thread is parked and an executor has pending work | The process exits with status 7 without waiting for the thread or draining the queue |
| An async `Main` suspends and later returns | Its executor continues driving the program through suspension. The process exits when `Main` completes |
| A signed 32-bit counter at its maximum executes `count += 1` | Propagates `Overflow` before writing in both debug and release builds |
| A call is recompiled after an optimization proves it cannot fail | Its success type, capture behavior and public compatibility contract stay the same |
| The same runtime operands are passed to `TryAdd` or `WrappingAdd` | `TryAdd` returns an overflow error. `WrappingAdd` returns the minimum signed 32-bit value |
| `Left()` and `Right()` both suspend in a normal argument list | `Left()` completes before `Right()` starts |
| The right operand is an async call under a false `&&` | The call never starts |
| A function reaches a suspending leaf through ordinary calls in other modules | The effect propagates through compiled interfaces and each call yields the declared value |
| Two independent roots begin on different workers | Each resumes on its original worker after I/O completion |
| A foreign caller invokes a valid synchronous entry point for a suspending Zlang callback | The entry point runs the callback to completion on the invoking thread and returns the ABI value |
| A nested callback starts and waits for a local file reader while another root is ready on the same thread | The reader runs, its I/O wakes it, and the callback returns to its native caller. The unrelated root stays queued until the outer executor regains control |
| An ordinary Zlang caller invokes the same callback | The effect is inferred and the call waits implicitly |
| A local child owns a thread-bound resource | Allowed on its original executor |
| That resource is sent to a different thread | Rejected at the transfer boundary |
| An implicitly awaited call retains an exclusive borrow into live, stable caller storage | Allowed until the call returns |
| A local child holds an exclusive borrow into live, stable owner storage | Conflicting accesses are rejected before a completed explicit wait and allowed afterward |
| A reachable scope exit leaves a task started with `start` without an explicit wait | Rejected, even if the task captures no loans or could already be complete at runtime |
| `spawn` invokes a function that cannot suspend or need a scheduler | Executes directly on its new OS thread without starting an executor for the call |
| `spawn` invokes a function that can suspend | Runs under an executor on its new OS thread. Its continuations stay on that thread |
| `spawn` invokes a callable that can select either a synchronous or a suspending target | The site uses an executor for either target |
| A child returns an error while a sibling is running | Waiting on the failed child yields its `Err`. The sibling keeps running unless an independent cancellation action applies |
| A join handle is waited on twice | Rejected as use after move |
| An owning value is moved and its original binding read | Rejected. A mutable binding can be read again after reinitialization |
| A plain local is used as the receiver of a mutating method | Rejected because the operation requires an exclusive mutable borrow |
| A mutable owner writes a visible field after construction | Allowed when the borrow checker permits exclusive access |
| A match covers one enum variant only with a guard | Rejected unless other arms cover the values excluded by the guard |
| A nullable local is dereferenced before a proof of presence | Rejected at compile time |
| A function propagates a recoverable failure after acquiring an owned resource | The resource is dropped along the return path |
| A `try` block calls two operations that can signal different typed errors | The first failure ends the block and preserves its concrete type, payload and trace in the captured result |
| A call returning a result appears as a bare expression statement | Rejected. Assigning it to `_` explicitly discards it |
| An indexed read falls outside the collection | Propagates `BoundsError` to the nearest capture boundary |
| An indexed read of a `Copy` element is assigned to a `let mut` binding | The binding holds a read-only loan. Writing through it is rejected |
| A `ref int x` parameter is used in `x = 0` and `*x = 0` | The first assignment is rejected at the immutable parameter binding. The second writes to the caller's integer |
| A mutable local holding a shared loan is assigned another compatible shared loan | Later reads through the local see the new referent. Both stored values are preserved |
| A `foreach` over a mutable vector of integers uses `*item = 0` | Each visited element becomes zero. Plain `item = 0` is rejected at the immutable iteration binding |
| `Set(index, file)` receives an invalid index and an owned file | Drops the incoming file exactly once, keeps the stored files intact and signals a plain `BoundsError` |
| `GetMut(index)` fails before a replacement file is moved | The error arm can still use or transfer the file |
| A shared element loan is used after a call that may reallocate its vector | Rejected at the conflicting call, with a reference to the later use |
| A loop writes a report field through a vector passed by `ref` | Infers exclusive iteration and updates the stored report. The caller can observe the edit after the function returns |
| The same loop writes through a vector passed by `in` | Rejected at the write, with a reference to the read-only parameter |
| A loop edits a field while another shared loan of the vector is still live | Rejected because the edit requires exclusive access |
| A read-only loop is the last use of an owned vector | The loop borrows and the vector follows its ordinary drop scope |
| A conditional arm transfers a noncopyable element and no element meets the condition | The vector still moves at loop entry and all elements are dropped exactly once |
| A vector is used after a loop that transfers an original element | Rejected with both the transfer site and the conflicting later use |
| A loop passes an explicit clone to an owning parameter and later reads the vector | Allowed when the element implements `Clone` and the body otherwise only reads it |
| A consuming loop exits after its first element | Remaining owned elements are dropped exactly once and the source vector remains moved |
| A fallback could suspend and the left operand of `??` is `Some(None)` | The result is the inner `None` and the fallback never runs |
| `user?.Nickname` with an optional nickname | An absent user and a present user with no nickname both yield `None`. A present nickname yields `Some(name)` |
| `user?.Send(BuildMessage())` with an absent user | Neither `BuildMessage()` nor `Send` runs |
