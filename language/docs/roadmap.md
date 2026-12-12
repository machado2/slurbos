# Slurb language, compiler and standard library roadmap

Linux x86-64 is the development and release platform for the full edition, self-hosted toolchain and first-party libraries. The [project roadmap](../../ROADMAP.md) connects these milestones to the [kernel track](../../kernel/roadmap.md). That track maintains compatibility with the second seed host, adds a freestanding target and supplies its own device services. A kernel build must remain independent of the hosted standard distribution.

## Release sequence

| ID | Deliverable | Depends on | Current evidence |
| --- | --- | --- | --- |
| M00 | Edition 0.1 specification baseline | None | [Published specification](specification.md) and [59 resolved design questions](questions.md) |
| M01 | Minimal synchronous assembly seed | M00 | [Buildable compiler, example and tests](../../compiler/bootstrap/README.md) |
| M02 | Linux native seed and artifact verification | M01 | Implemented locally, clean-host automation pending |
| M03 | Native functions and control flow | M02 | [Kernel subset](../../kernel/MVP.md) implemented with a private calling convention |
| M04 | Ownership, algebraic types and recoverable errors | M03 | Planned |
| M05 | Generics, native modules and checked ELF shared libraries | M04 | Planned |
| M06 | Synchronous self-hosting toolchain | M05 | [MVP compiler](../../compiler/mvp/compiler.slurb) rebuilds its own subset via NASM. Full edition pending |
| M07 | Thread-affine concurrency and Linux native interop | M05 | Planned in parallel with M06 |
| M08 | Complete edition 0.1 compiler and standard foundation for Linux | M06, M07 | Planned |
| M09 | General-purpose data, text, numerics and time | M08 | Planned |
| M10 | OS services, I/O and operational diagnostics | M08 | Planned |
| M11 | Formats, compression and document processing | M09, M10 | Planned |
| M12 | Networking, secure transports and identity | M09, M10 | Planned |
| M13 | Database, service and distributed application libraries | M11, M12 | Planned |
| M14 | Desktop, media and device libraries | M09, M10, M11 | Planned in parallel with M13 |
| M15 | Linux standard distribution 1.0 | M13, M14 | Planned |
| M16 | Advanced first-party library modules | M15 | Planned |

Close each implementation milestone with a reproducible build and acceptance run on a clean Linux x86-64 host. Record the assembler, compiler, linker and kernel versions and the commands used. CI uses the same native Linux workflow. Track each work package under its milestone with dependencies, a success case, a failure case and a command that reproduces the result.

## M00–M01 · Specification and synchronous seed

**M00.** The [edition](specification.md) defines grammar, ownership, error propagation, execution, typed artifacts and bootstrap requirements. The [native profile](compiler.md) describes the proposed full ABI separately from the seed.

**M01.** Assemble the x86-64 compiler and startup runtime. Compile one synchronous `int Main()` with typed expressions, immutable and mutable locals, branches and returns. The seed emits native machine code and type metadata for either object format. The [conformance suite](../../compiler/bootstrap/tests/conformance.py) checks valid programs, rejected sources, deterministic objects, overflow diagnostics, frame records and executable behavior.

## M02 · Establish the Linux build and release checks

1. **Host and runtime.** Use direct Linux system calls for process arguments, file I/O, publication, errors and exit. Assemble and link from local sources. The compiler and example must run without a dynamic loader.
2. **Artifacts.** Verify AMD64 ELF64 relocatable objects, the `slurb_seed_Main` symbol, frame relocation, read-only `.slmeta`, non-executable stack and the private `slurb-seed-sysv64-1` ABI. Reserve `slurb-sysv64-1` for the [full profile](compiler.md#hosted-reference-abis).
3. **Release check.** Automate a clean-checkout run on Linux. Archive tool versions, a section and relocation listing, decoded frame data, object hashes and the test log. Rebuild under another checkout path and compare the sample object bytes.

**Acceptance.** The example exits silently with 37. Overflow exits with 1 and reports the operator location. A rejected input preserves an existing object. A fresh host can reproduce the evidence below. The first two work packages run locally. Automating the full release check on a clean Linux host remains open.

```sh
python3 compiler/bootstrap/build.py --test
out=compiler/bootstrap/build/linux
readelf -hSWrs "$out/program.o"
readelf --debug-dump=frames "$out/program.o"
readelf -lW "$out/program"
sha256sum "$out/program.o"
status=0
"$out/program" || status=$?
test "$status" -eq 37
```

## M03 · Functions and control flow

**Work packages.** Add functions with typed parameters, nested calls, recursion, `while`, loop exits and the remaining integer operations. Introduce a typed control-flow representation so semantic checks and code generation can be tested independently. Lower calls using the Linux System V AMD64 profile, checked arithmetic and DWARF call-frame information. Extend English diagnostics and source spans.

**Kernel handoff.** Deliver calls and loops early so [K01](../../kernel/roadmap.md#k01--reach-a-callable-slurbos-kernel-entry) can add bounded byte operations and a freestanding output function. Its first program is [hello.slurb](../../programs/hello.slurb). Compile its `Main` as a callable entry with a literal passed to `Print`. Capture the bytes and exit status on Linux. This narrow static link requires no general module loader or asynchronous runtime.

**Acceptance.** A multi-function program computes a checksum over a fixed integer sequence; a recursive program returns a golden result. Test zero iterations, both loop exits, signed minimum divided by −1, divide by zero, arity/type mismatches and missing returns. A Linux assembly harness calls generated functions and checks register preservation, stack alignment and the reported failing source site. Run the corpus in debug and release configurations.

## M04 · Owned data, pattern matching and errors

**Work packages.** Implement classes and constructors, initialization and moves, shared/exclusive loans, last use and inferred return origins. Add tagged enums, tuples, `Option`, exhaustive `match`, explicit `Copy`/`Clone`, synchronous drop, and checked vector access. Implement `fail`, `try`, `catch`, logical traces and prior-error context. Bring up owned UTF-8 strings, borrowed text slices, byte buffers and synchronous bootstrap file access.

**Acceptance.** Parse a configuration file into an owned tree, look up an optional value, and return a slice of a local string as an independent string. Instrument drops to prove exactly-once cleanup on successful, partial-construction and error paths. Require rejection of use-after-move, two conflicting loans, a returned borrow of a local and nonexhaustive matches. A nested rollback failure exposes both error types and traces. Check for leaked Linux file descriptors across repeated failures.

## M05 · Separate compilation, generics and checked native linking

**Work packages.** Define module/package identity and manifest resolution. Implement nominal conformance, shared generic bodies, concrete nested type descriptors and verified interface tables. Emit full type/layout/effect/origin metadata and transition from the seed-specific profile to the Linux reference ABI published in M02. Resolve actual ELF provider objects and validate the transitive shared-object graph before running Slurb initialization or publishing callable entry points. Keep Slurb user initialization under loader control, including when a dependency is opened dynamically. Add versioned semantic caches.

**Acceptance.** Compile a caller, provider and consumer-defined generic argument independently. Run with a compatible replacement `.so` that adds an unused export. Reject changes to each of a used layout, ownership mode, borrow origin, suspension effect and ABI profile. A sentinel written by the rejected shared library’s initializer must be absent. An unrelated helper-body edit reuses the caller check; changing a consumed contract rebuilds it. Inspect object output for one shared generic body across many instantiations. Record clean and incremental timings with the machine and corpus.

## M06 · First self-hosted compiler

**Work packages.** Extend the assembly seed only to the synchronous subset required by the compiler, or document intermediate bootstrap compilers. Port the scanner, parser, checker, ELF metadata writer and AMD64 emitter to Slurb. Supply the buffer, file and diagnostic facilities that the compiler source actually uses. Package the bootstrap sources and pin the assembler and linker inputs.

**Acceptance.** Starting on Linux with the documented assembler, system linker and local sources, build stage 1, compile the same Slurb compiler source into stage 2, and repeat for stage 3. Stages 2 and 3 must accept, reject and execute the same corpus with the same observable outcomes. Compare deterministic objects from both, recording any remaining linker-only variation separately. The release recipe must work offline without a prebuilt Slurb compiler.

## M07 · Thread-affine execution and interop

**Work packages.** Infer suspension across modules and indirect calls. Implement state machines, same-thread resumption, cooperative scheduling, local `start`/mandatory `wait`, OS `spawn` and executor-owned roots. Add explicit cancellation links, protected cleanup, restricted synchronous native callbacks and exactly-once reporting of abandoned failures. Use Linux worker threads and nonblocking descriptor readiness for sockets and pipes. Integrate wakeups with the executor and use a blocking I/O worker for regular files where needed. Deliver completions to the originating thread. Keep a controllable completion backend for deterministic tests. [Linux descriptor readiness](https://man7.org/linux/man-pages/man7/epoll.7.html)

**Acceptance.** Drive the same operations with immediate, delayed and failed completion. Record thread IDs before and after suspension and inside native callbacks. Verify that an unrelated queued task stays queued during a nested callback, that a local child retains its loans until joined and that cancellation during rollback preserves pending cancellation and real I/O errors. Inspect generated entries for a provably synchronous `spawn` and a mixed indirect target. A separate process exits with the status from `Main` while a global still holds a live thread handle.

## M08 · Edition 0.1 release

**Work packages.** Integrate M07 into the self-hosted compiler and repeat its bootstrap. Implement the entire specified language surface and standard foundation: checked numerics, text, slices, containers, iterators, files, thread/OS handles and diagnostics. Finish `slurb check`, `build` and `test` for standalone and manifest targets. Supply installable artifacts, examples and an ABI compatibility report.

**Acceptance.** Map every normative section of the Linux edition profile and every [behavioral case](language.md#behavioral-cases-for-conformance) to at least one executable or rejection fixture. Run the specification's file-copy example, a two-file concurrent reader, a Slurb ELF executable with an assembly entry, checked `.so` loading and the complete bootstrap on a clean Linux x86-64 machine. A seeded incompatible binary fails before initialization. Publish failures and timings alongside the versioned corpus. M08 closes the **language edition**; later library packages have their own versions.

## M09 · Data, text, numerics and time

**Work packages.** Expand maps, sets, queues, ordered collections, streaming iterators and algorithms. Ship arbitrary-precision integers, decimal arithmetic with explicit rounding, scientific numeric primitives, statistics and reproducible pseudo-random generators. Add Unicode normalization, segmentation, casing, locale formatting and collation, regex, calendars, durations and time-zone data. Publish the Unicode/locale/time-zone dataset versions and update procedure.

**Acceptance.** Run Unicode conformance vectors, decimal rounding and currency aggregation fixtures, randomized collection/reference comparisons and round trips across DST gaps, folds and leap years. A multilingual ledger application streams transactions, groups exact decimal amounts and prints locale-correct totals. Benchmark throughput, peak memory and allocations with pinned datasets.

## M10 · Operating system and diagnostics

**Work packages.** Build streams and buffered I/O, file/path and directory operations, atomic replacement, file watching, pipes, process launch and exit, memory mapping, synchronization, timers and scheduling. Supply structured logging, tracing, metrics, stack symbolization, configuration, environment and test clocks. Specify Linux descriptor ownership, close-on-exec behavior, filesystem path bytes, permissions, partial I/O and cancellation. Provide file-change notifications and process status through the Linux backend.

**Acceptance.** A directory indexer watches a temporary tree, maps files, launches a child, collects its logs and handles rename/delete races. Check for leaked descriptors and unreaped child processes, a cancellation test during a pending pipe read and deterministic clock-based timeout tests. A failed atomic-replace attempt leaves the earlier contents readable. Publish a trace connecting an error in a child task to the originating request.

## M11 · Interchange, archives and documents

**Work packages.** Ship incremental JSON, XML, CSV, binary codecs, schema validation, URL/URI handling, MIME and common archive/compression formats. Define explicit limits and streaming behavior. Add a document layer for structured text, tabular exports and image metadata. Version readers, writers and fixture corpora independently.

**Acceptance.** Round-trip golden files with independent implementations. Feed every byte split to incremental readers, including malformed input and truncation. Read a stream larger than the configured memory budget using bounded buffers. Verify archive extraction honors the selected destination and preserves an existing file on failed writes. A document-conversion CLI produces outputs readable by third-party tools.

## M12 · Networking, secure transports and identity

**Work packages.** Deliver address resolution, sockets, HTTP clients/servers, TLS, WebSocket, certificate validation, standard encodings, signatures, authenticated encryption, secret handling and OS credential integration. Use maintained cryptographic backends, document protocol versions, and publish a provider/update policy. Support client/server timeouts, streaming, backpressure and cancellation.

**Acceptance.** Run protocol and cryptography test vectors plus loopback interoperability against independent clients and servers. Exercise invalid certificates, interrupted requests, partial responses, slow consumers and cancellation with bounded resource use. A signed streaming upload travels over TLS and can be verified independently. Publish the supported protocol/provider matrix.

## M13 · Persistence and services

**Work packages.** Add a database API with parameter binding, transactions, rollback and pooling. Ship first-party SQLite and at least one network database provider. Add service hosting, routing, request cancellation, structured telemetry, background work and messaging primitives. Define compatibility rules for provider plugins and migrations.

**Acceptance.** Run the same transaction suite against both providers. An HTTP service persists an idempotent request, survives restart and reproduces its audit record. Inject disconnects during commit and rollback and verify that uncertain outcomes and both failure contexts remain observable. Saturate a connection pool, cancel waiting clients and show that leases return to baseline.

## M14 · Desktop, media and devices

**Work packages.** Deliver a Linux desktop profile with event-loop integration, clipboard, settings, accessibility, printing, 2D graphics, image/audio codecs and device discovery. Document the display, audio, print and accessibility services needed for the smoke tests. Expose explicit thread affinity at the native boundary. Package these modules separately so a console tool can deploy without loading desktop components.

**Acceptance.** An accessible document viewer opens a standard image/document, exposes a verified accessibility tree, plays audio and prints to a reference output. Run headless golden rendering and codec vectors, plus a smoke run in a Linux graphical session that checks device discovery and accessibility through the native services. Repeatedly opening and closing the viewer releases its descriptors and display resources. A console-only build passes a dependency inspection proving it does not load the desktop profile.

## M15 · Standard distribution 1.0

**Work packages.** Integrate the preceding libraries into one versioned, first-party distribution, with modular installation, API documentation, runnable examples, source and binary compatibility tests, upgrade guides and maintained dependency inventories. Add a release owner, support policy and test corpus for every supported module. Publish the supported Linux environments, minimum kernel version, optional system services, and the calibration machines for performance tests.

**Acceptance.** On a clean Linux x86-64 machine, install the distribution offline and rebuild the ledger, indexer, document converter, TLS service and desktop viewer from their published sources. Upgrade the libraries beneath a previously built client and exercise compatible and deliberately incompatible changes. Ship a module inventory with a maintainer, working example and regression suite for every module advertised as supported.

## M16 · Advanced first-party library modules

**Work packages.** Select additional domains from actual workloads. Candidates include geospatial indexing and projection, columnar analytics with streaming queries, deterministic event replay, or accessible PDF generation and validation. Adopt a domain only with an interoperable format or reference implementation, named maintainers, dedicated compatibility tests and a release commitment.

**Acceptance.** Ship at least three advanced workloads as part of the Linux distribution. For example, query a geospatial columnar dataset, replay a recorded asynchronous workflow deterministically, or generate a document that passes an independent accessibility validator. For each workload, install the published module on a clean Linux x86-64 machine, run a documented program against a versioned fixture, check its output with an independent reader or oracle, and exercise a documented failure case. Publish the fixture, expected output and regression command with the module.
