# Slurb 0.1 examples

The [edition specification](specification.md) defines the language and standard library. These examples include application-defined types and functions, and intentionally rejected lines are labeled. Statements shown outside a function stand for excerpts of a function body.

## Async calls, tasks, and callbacks

### Executable policy and thread errors

```slurb
[OnUnhandled(ReportFailure)]
int Main()
{
    spawn(onUnhandled: ReportBackupFailure) SaveBackup();
    let worker = spawn RefreshIndex();
    let result = wait worker;
    return result catch (error) => 1;
}

void ReportFailure(in UnhandledError failure)
{
    Std.ReportUnhandled(failure);
}
```

Here `RefreshIndex` returns an integer exit status on success. Its handle is joined, so its failure reaches the local `catch`. The backup handle is discarded. A backup failure observed while the process is running goes to `ReportBackupFailure`. If the backup is still writing when `Main` returns, the process exits and the backup can be left incomplete. A required backup must be joined or completed by an ordinary call before that return. A thread creation failure escapes this `Main` and reaches `ReportFailure`. A program that only needs standard reporting can write `[OnUnhandled(Std.ReportUnhandled)]` directly.

### Implicit suspension and explicit task joins (A1, A4)

```slurb
Profile LoadProfile(string path)
{
    string text = File.ReadText(path);
    return ParseProfile(in text);
}

Profile LoadCurrentProfile()
{
    return LoadProfile("current.json");
}
```

The compiler infers suspension in both functions from `File.ReadText`. The trusted intrinsic that waits for OS completion declares `[Suspending]`. A raw native function that only submits a request keeps its synchronous native ABI. Callers receive the completed value using the ordinary call syntax.

```slurb
Dashboard LoadDashboard()
{
    let settings = start LoadProfile("settings.json");
    let history = start LoadProfile("history.json");
    let settingsResult = wait settings;
    let historyResult = wait history;
    return Dashboard(settingsResult.OrPropagate(), historyResult.OrPropagate());
}
```

Both children can make progress while the current task is waiting. Here they run on the current worker. The first `wait` joins the settings task. It does not govern when the history task becomes eligible to run. To pass around work before starting it, store a callable.

### A callback passed to a synchronous native API (A1–A3)

```slurb
int OnNativeConfigRequest()
{
    let profile = try LoadCurrentProfile();
    return match profile
    {
        Ok(_) => 0,
        Err(_) => -1
    };
}

void InstallCallback()
{
    Native.RegisterConfigCallback(sync OnNativeConfigRequest);
}
```

`OnNativeConfigRequest` can suspend. A Slurb caller can use it directly and inherit that effect. The `sync` conversion supplies a function pointer that a synchronous native API can invoke. The foreign entry point drives the callback on the invoking thread until it can return the integer.

For a Windows example, suppose a Slurb task calls `EnumWindows` and intends to signal an application event as soon as enumeration finishes. Windows calls back for each window and needs the callback's return value to decide whether to continue. The following pseudocode omits the native parameter types. [Win32 EnumWindows](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-enumwindows)

```slurb
void Scan()
{
    Windows.EnumWindows(sync OnWindow, 0);
    ScanFinished.Signal();
}

int OnWindow(Window window, NativeInt context)
{
    ScanFinished.Wait();
    return 1;
}
```

Assume the event starts unsignaled and only this invocation of `Scan` can signal it. At the first window, the same thread has entered `Scan`, then `EnumWindows`, then `OnWindow`. The callback suspends waiting for the signal. Windows needs its return value before enumeration can finish, and `Scan` can signal the event only after Windows returns. The circular wait prevents progress.

If `OnWindow` reads a file instead, the OS can complete the read while Windows waits for the callback. Slurb resumes the callback on the invoking thread. The same applies if the callback starts a local reader and explicitly waits for it. A second window scan queued independently on that thread stays queued. Waiting inside the callback for a signal produced solely by that second scan would deadlock.

### Borrowing, scheduling, and cancellation (A5–A10)

```slurb
let entry = cache.GetMut(0);
Timer.Sleep(10);
entry.Touch();
```

The checked `GetMut` operation returns an exclusive loan on success. The checker can accept this when it establishes stable storage and exclusive access for the entire loan. A child created with `start` retains captured loans until a completed explicit `wait`, so code that continues after `start` must respect them. An optional editor hint can identify the implicit suspension.

```slurb
let a = Executor.Submit(() => LoadCurrentProfile());
let b = Executor.Submit(() => BuildIndex("data"));
```

The executor can choose existing worker threads for these roots. Each root's continuations stay on its chosen thread. Both `spawn ComputeHash(bytes)` and `spawn LoadCurrentProfile()` create a new OS thread. If the hash function is synchronous, it runs directly on that thread. The profile load can suspend, so its thread runs an executor. In either case, the caller may discard the thread handle or optionally join it with `wait worker`. A callback capturing an already-open thread-bound window uses `Executor.SubmitLocal` on its owning thread. A regular local child can also create and retain thread-bound state.

Consider `LoadDashboard` when the settings task fails. `wait settings` yields its `Err`, and the history task continues running. Propagating that stored error before `wait history` would exit with an outstanding handle. The compiler rejects that path. The example waits for both tasks before calling `OrPropagate()`. A fast failure in history can remain unobserved while settings is pending. If the task exits because it accepted cancellation, its outcome is `Err(Cancelled)`. A request that arrives after completion leaves the existing outcome intact. A single-use handle rejects a second wait.

For example, `LoadSettings` runs in the caller's task, while saving the draft starts a separate task.

```slurb
void Refresh()
{
    let draft = start SaveDraft();
    let settings = try LoadSettings();
    let saved = wait draft;
    settings.OrPropagate();
    saved.OrPropagate();
}
```

If `Refresh` receives a cancel request during a cancellable read in `LoadSettings`, that read can report `Cancelled`. The capture keeps control in `Refresh` until it joins `draft`. `SaveDraft` receives no request from cancelling `Refresh`. The two operations can share a cancellation signal when the caller explicitly connects them.

A caller can simply write `transaction.Rollback();`. If undoing the transaction requires a network write, the transaction library can protect that write and the wait for its acknowledgement. A pending cancellation request leaves the rollback free to finish. If the connection drops before acknowledgement, the rollback reports that failure. In both cases the request stays pending for the next unprotected cancellation point.

## Ownership and resources

### Moves, borrows, and mutability (B1–B5)

```slurb
let mut source = Buffer.Create();
Inspect(source);             // Read-only loan through an in parameter.
Fill(ref source);            // Exclusive loan.
Buffer destination = source; // Move if Buffer is not Copy.
Inspect(source);             // Compile error after the move.
```

The compiler determines transfers from assignment, by-value parameter types, and returns. The `let mut` local grants exclusive mutable access when the borrow checker allows it. An `in` parameter borrows at either spelling of the call, `Inspect(source)` or `Inspect(in source)`. A `ref` parameter requires a marked argument. See [the class example](language.md#classes-and-mutability) for the field and receiver rules.

```slurb
ChangeBoth(ref point.X, ref point.Y);
ChangeBoth(ref values[i], ref values[j]); // Rejected: indexed reads yield shared loans.
```

The first call borrows two distinct fields. To obtain two writable elements at runtime, a collection operation would have to validate their bounds and disjointness.

Suppose `Longer(in Buffer left, in Buffer right)` returns a read-only borrow of whichever buffer is longer. Assuming mutable owners and no other loans, the order of these two statements matters.

```slurb
let selected = Longer(left, right);
// right.Clear();              // Error: the later read may refer to right.
Print(selected.Length);
right.Clear();                 // Allowed after the last use of selected.
```

If a different function reads both buffers but always returns a borrow of `left`, its caller can clear `right` before the print. The compiler derives each contract from the function body and publishes it for callers in other modules.

Suppose the interface `Selector` allows `Choose(left, right)` to return a shared borrow of either buffer. Two independent callers illustrate the difference.

```slurb
void PrintChoice(in Selector selector, in Buffer left, ref Buffer right)
{
    let choice = selector.Choose(left, right);
    // right.Clear();          // Error: Choose could have returned right.
    Print(choice.Length);
    right.Clear();
}

void PrintFirst(in FirstSelector selector, in Buffer left, ref Buffer right)
{
    let choice = selector.Choose(left, right);
    right.Clear();             // Allowed: this concrete method always returns left.
    Print(choice.Length);
}
```

### Allocation, destruction, dispatch, and captures (B6–B10)

```slurb
let node = Node(42);           // Construct an owned value.
let box = Box.Allocate(node);  // Move the node into an explicit heap allocation.
let copy = box.Clone();        // Request an explicit copy if the type supports cloning.
```

The general ownership model is single-owner with loans. Separately, `let copy = original;` implicitly copies a `string` under its cheap-copy contract. An owning vector moves in the same assignment. An explicitly requested `vector.Clone()` can duplicate its storage and clone its elements when their types support that operation.

```slurb
let mut file = File.Open(path);
file.Write(data);
file.Close();                // Propagates a closing error to the caller.
```

Automatic drop can release resources when the scope exits. An explicitly fallible close can report an error to the caller. An explicit `Close()` call may suspend under the ordinary call rules. The compiler rejects automatic drop hooks that could suspend. An escaping callback that borrows a resource requires that resource to outlive the subscription. A callback that owns the resource can release it itself.

## Typed errors and nullable values

### Error propagation and deliberate failure (C1–C4)

```slurb
Config LoadConfig(string path)
{
    string text = File.ReadText(path);
    return ParseConfig(text);
}

let loaded = try LoadConfig(path);
let config = loaded catch (error) => Config.Default();
```

`LoadConfig` propagates either a read failure or a parse failure. The caller captures that failure with `try`. The stored error retains its concrete type and trace. The `catch` expression returns the loaded config or evaluates the fallback. A caller can capture the two operations directly as a group.

```slurb
let loaded = try {
    let text = File.ReadText(path);
    ParseConfig(text)
};
```

A captured void command yields `Ok()` on success. For an ordinary command, `Log.Write(entry);` propagates a failure, while `_ = try Log.Write(entry);` intentionally discards the captured outcome.

```slurb
let result = try items[index]; // Capture a loan or a bounds error.
let item = items[index];       // Borrow the element or propagate the bounds error.
items.Set(index, value);       // Replace an element or propagate the bounds error.
```

```slurb
let view = numbers[index];
let mut number = view.Copy();
number += 1;
```

The owned copy can change independently of the element. `let mut view = numbers[index];` makes the local binding mutable and preserves the read-only loan.

### Integer overflow (D13)

For an `int` parameter `count` whose runtime value is 2,147,483,647, each row shows an independent operation. Debug and release builds have the same outcomes.

| Expression | Outcome |
| --- | --- |
| `count + 1` | Propagates the typed error `Overflow` |
| `try (count + 1)` | Produces `Err` carrying `Overflow` and its trace |
| `TryAdd(count, 1)` | Produces the same captured outcome |
| `WrappingAdd(count, 1)` | Returns −2,147,483,648 |

### Replacing an owned file (D11)

```slurb
void StoreFile(ref Vector<File> files, int index, File file)
{
    files.Set(index, file);
}

void StoreOrUseFallback(ref Vector<File> files, int index, File file)
{
    let destination = try files.GetMut(index);
    match destination
    {
        Ok(slot) => { *slot = file; },
        Err(_)   => { UseFallback(file); }
    };
}
```

`StoreFile` moves the file into `Set` even when the index is invalid. In that case `Set` closes the incoming file as it drops it. `StoreOrUseFallback` first checks for the destination slot. If the index is invalid, the function still owns the open file and can pass it to `UseFallback`.

### Assigning a binding or a borrowed value (B3, D11)

```slurb
void Reset(ref int number)
{
    *number = 0;                 // Writes to the caller's integer.
    // number = 0;               // Error: the parameter binding is immutable.
}

void ReadAtTwoIndices(in Vector<int> numbers, int i, int j)
{
    let mut view = numbers[i];
    Print(view.Copy());
    view = numbers[j];           // Rebinds the local to the second element.
    Print(view.Copy());
    // *view = 0;                // Error: indexed reads yield a shared loan.
}

void ResetAll(ref Vector<int> numbers)
{
    foreach (number in numbers)
    {
        *number = 0;             // Infers exclusive iteration.
        // number = 0;           // Error: the iteration binding is immutable.
    }
}
```

### Reading, editing and consuming a vector (D11)

```slurb
let mut reports = LoadSampleReports();
foreach (report in reports)
{
    Print(report.Title);
}
foreach (report in reports)
{
    report.Reviewed = true;
}
let removed = reports.RemoveAt(index);
Archive(removed);
foreach (report in reports)
{
    if (report.Ready)
    {
        Archive(report);
    }
}
```

Here `LoadSampleReports` returns an owned vector, `Report` is noncopyable and implements `Clone`, and `Archive` takes its argument by value. The first loop borrows each report. The second updates the stored reports. Removing a single report keeps the rest of the vector available. The final loop consumes that vector at entry. Ready reports move to `Archive` and each skipped report drops at the end of its iteration.

Adding `Print(reports.Count);` after the final loop produces this diagnostic.

```text
error: 'reports' is used after this loop consumes it
    Archive(report);
            ^^^^^^ 'Archive' takes ownership of the report here
    Print(reports.Count);
          ^^^^^^^ the vector is used again here
help: use 'Archive(report.Clone())' to keep the original reports
```

The source parameter controls whether a loop may edit the stored reports.

```slurb
void MarkAllReviewed(ref Vector<Report> reports)
{
    foreach (report in reports)
    {
        report.Reviewed = true;
    }
}

void InspectReports(in Vector<Report> reports)
{
    foreach (report in reports)
    {
        report.Reviewed = true; // Error: 'reports' is borrowed for reading.
    }
}
```

### Absence, initialization, and foreign code (C5–C8)

```slurb
string DisplayName(in User? user)
{
    return user?.Nickname ?? "Guest";
}
```

Here `Nickname` has type `string?`. A missing user and a user with no nickname both display as `"Guest"`. An empty nickname is present and displays as an empty string.

```slurb
string? label = settings.Label;
Print(match label
{
    Some(name) => name,
    None       => "Untitled"
});
let lookup = try FindUser(id);
```

`Ok(None)` in the lookup means no matching row. `Err(error)` means the lookup failed. A nested option can distinguish omitted, cleared, and set fields using `None`, `Some(None)`, and `Some(Some(value))`. A domain-specific enum with `Unchanged`, `Clear`, and `Set(string)` cases can name those meanings directly. For initialization, `default(User)` would be invalid under a rule that requires a verified initializer for its non-nullable name. Foreign code such as `unsafe { Native.Fill(pointer, length); }` illustrates the boundary where the caller must establish the buffer size and lifetime before creating a safe view.

## Source forms

| Decision IDs | Edition 0.1 examples |
| --- | --- |
| D1–D3 | `public Report Build() { ... }` can be declared directly in a module. `module Reports;` and `import Reports.Build;` declare the module and import one public name into file scope. |
| D4–D5 | `profile.DisplayName` reads a field. `profile.FetchAvatar()` calls a method that can suspend. `Profile(name, age)` invokes a constructor. |
| D6–D7 | `Read("settings", 10)` passes positional arguments. `Unicode.Normalize(in text)` explicitly names the function. |
| D8–D10 | A class declaring `Equatable` can use field-wise equality. `Sort<T>(ref Vector<T> items) where T : Comparable` uses shared generic code. `enum Token { Number(int value), End }` is a tagged union. |
| D11–D13 | `foreach (item in values)` infers read-only borrowing, exclusive borrowing or consumption from how the body uses the item. For `"é"`, a UTF-8 byte count is two and a scalar count is one. Separate APIs can express those counts. See [integer overflow](#integer-overflow-d13) for arithmetic examples. |
| D14–D16 | Lazy iterator methods express transformations. `typeOf<T>()` gives the concrete type identity even in shared generic code. A library can expose an ordinary subscription handle. |
| D17–D18 | Each manifest target selects its sources explicitly. If a selected provider exposes a different used contract, the linker rejects the mismatch. |

### Reading a UTF-8 file (D12)

Suppose a file contains the three bytes `41 C3 28`. The first byte is ASCII A. The second starts a two-byte sequence, but the next byte is an ASCII opening parenthesis.

| Operation | Outcome |
| --- | --- |
| `File.ReadText(path)` | Propagates `InvalidUtf8` at file byte offset 1 |
| `try File.ReadText(path)` | Captures the same typed error and offset in a `Result` |
| `File.ReadTextLossy(path)` | Returns `"A\uFFFD("` |
| `File.ReadBytes(path)` | Returns all three original bytes |

With a leading UTF-8 BOM, the corresponding error offset is 4. A valid multibyte character split across two I/O buffers decodes as one character.

### Borrowing a string slice and returning an owned string (B1, D12)

```slurb
string ReadKey(string path)
{
    let line = File.ReadText(path);
    let key = line.Before("=");
    Inspect(key);
    return key;
}
```

Here `Before` returns a slice and `Inspect` reads it through a borrow. The declared return type is an owned `string`, so `return key;` automatically copies the selected text before `line` goes out of scope. A ten-byte key can outlive a 100 MB source without retaining the source buffer. `Inspect` is an application function that takes a shared borrow.

### Unicode string keys (D8, D12)

```slurb
let composed = "\u00E9";      // é
let decomposed = "e\u0301";  // e followed by a combining acute accent

let mut exact = Dictionary<string, int>();
exact.Insert(composed, 1);
exact.Insert(decomposed, 2);
// exact.Count == 2

let mut normalized = Dictionary<string, int>();
normalized.Insert(composed.NormalizeNfc(), 1);
let found = normalized.ContainsKey(decomposed.NormalizeNfc()); // true
```

The first dictionary preserves both spellings. The second uses NFC consistently on insertion and lookup so either spelling finds the same entry.

## Native linking and bootstrap

### Linking across incompatible object versions (E1–E2, E10, E12–E13)

```slurb
// Compiled into profile-v1.o.
public class Profile { public int Id; }
public Profile Load(int id) { ... }

// Compiled into profile-v2.o.
public class Profile { public int Id; public long Revision; }
public Profile Load(int id) { ... }
```

A caller compiled against v1 records the type of `Load` and the representation of its return value. The same name and source signature remain in v2. Its by-value return contract changes.

```text
client.o: incompatible import Profiles.Load
  provider: profile-v2.o
  dependency mismatch: return type Profiles.Profile has a different layout
  rebuild client.o against the selected provider
```

A separate change can make `Load` suspend by adding `File.ReadText(...)` in its implementation. A caller previously compiled for a synchronous provider also needs a compatible suspension and call contract. The initial driver binds the system link to the exact provider inputs it validated. If `Profiles` is distributed as a dynamic library, the loader also checks the actual library at runtime. Substituting `profile-v2.so` for a client that expects v1's layout fails validation before that provider is used.

A library can add an unrelated function and still serve an old caller whose used signatures match. The changed by-value layout above is rejected even if the source signature still reads `Profile Load(int id)`. Executables retain the contracts and descriptors needed for dynamic loading and generic code. Additional private debug data is optional.

### First programs, bootstrapping, and tooling (E3–E9, E11)

```text
x86-64 assembly + NASM + linker -> synchronous seed
seed + documented subset extensions + Slurb compiler source -> Stage 1
Stage 1 + Slurb compiler source -> Stage 2
Stage 2 + Slurb compiler source -> Stage 3
```

The file-copy program in the [edition specification](specification.md#a-complete-program) is a first executable acceptance case. A two-file concurrent reader covers scheduling and joins. An assembly callback fixture checks native interop in both directions. Run `slurb check`, `slurb build` and `slurb test` from a package directory. A standalone `.slurb` file can be checked or built directly.
