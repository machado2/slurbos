# Slurb language, compiler and standard library roadmap

Linux x86-64 is the primary platform for developing and releasing the full toolchain and standard libraries. The assembly seed and [kernel MVP](../../kernel/MVP.md) also run on Windows. The kernel uses a separate freestanding target with its own device services. The [project roadmap](../../ROADMAP.md) shows how these milestones relate to SlurbOS.

The [implementation report](../../IMPLEMENTATION.md) records the current subset, commands and limits. The acceptance tests below still apply.

Every library ships under the project's MIT license alone. The [source rule](../../ROADMAP.md#original-work-only) applies to M09–M16. Write code and data in this repository and keep other implementations outside it as test partners.

## Release sequence

| ID | Deliverable | Depends on | Current evidence |
| --- | --- | --- | --- |
| M00 | Edition 0.1 specification baseline | None | [Published specification](specification.md) and [rationale for 59 design decisions](design-rationale.md) |
| M01 | Minimal synchronous assembly seed | M00 | [Buildable compiler, example and tests](../../compiler/bootstrap/README.md) |
| M02 | Linux native seed and artifact verification | M01 | [Two source-only builds](../../compiler/tests/clean) compare the sample, stages, archive, kernel and boot images. The [offline VM](../../compiler/tests/../../kernel/tests/machine) runs both checks without any installed Slurb tools. |
| M03 | Native functions and control flow | M02 | [Recursive assembly caller](../../compiler/tests/frame.asm), checked arithmetic, loop and handler cleanup, DWARF source lines in debug builds and ELF call frame information. The kernel keeps its private calling convention. |
| M04 | Ownership, algebraic types and recoverable errors | M03 | [Acceptance program and corpus](../../compiler/tests/edition) pass on Linux and Windows |
| M05 | Generics, native modules and checked ELF shared libraries | M04 | Shared generic bodies, descriptors, interfaces and interface tables work within one module. `dll` targets build ELF shared libraries that executables check before initialization. Public classes and interfaces, generic or not, public generic functions and borrowed integer results cross modules and libraries with layout, method, generic and origin contracts. A module may span several files. Libraries may depend on libraries, and each verifies its providers before any initializer runs. Plain functions cross through `slurb-sysv64-1` sync and asynchronous reference entries, and the driver caches semantic results and native objects. Changes to the required contracts invalidate the caller. The suite verifies recovery from corrupt cache entries. Windows builds the same libraries as DLLs, which the runtime binds after the check. Hosted objects and libraries include validated SLMD units. Some concrete type representations still use backend codes |
| M06 | Synchronous self-hosting toolchain | M05 | The [Slurb compiler](../../compiler/mvp/compiler.slurb) rebuilds itself through NASM. Stages 2 and 3 agree on assembly and object bytes. Independent installations check the same positive and negative cases in debug and release modes. |
| M07 | Thread-affine concurrency and Linux native interop | M05 | Local children on their own stacks, per-thread executors, epoll-driven pipe and timer suspension, suspension inference across modules and indirect calls, effect contracts, plain and executor thread entries, synchronous native callbacks, protected and linked cancellation, abandoned-failure reporting with a handler per executable or per thread, and a blocking worker pool for regular files and thread joins are tested. Executor roots, `Mutex<T>` and `sync` entries for suspending callbacks are tested. The same runtime runs on Windows over a layer that answers its system calls |
| M08 | Complete edition 0.1 compiler and standard foundation for Linux | M06, M07 | The [conformance map](../../compiler/tests/conformance/cases.txt) ties every behavioral case and every section of the specification to a fixture or a tagged test, and the suite writes each fixture's outcome and timings. The file-copy example, the two-file reader, an executable with a foreign entry, checked library loading and the three-stage bootstrap run on Linux and on Windows. An [ABI report](../../compiler/driver/abi.slurb) and an [installable archive](../../compiler/tools/package) are checked. Public overloads are checked across module boundaries. See the [offline recipe](../../kernel/tests/README.md#offline-compiler-build), [measured results](../../compiler/tests/evidence/README.md) and [implementation limits](../../IMPLEMENTATION.md). |
| M09 | General-purpose data, text, numerics and time | M08 | [Data library 0.1.0](../library/README.md), [ledger](../library/ledger) and [acceptance results](../../compiler/tests/ledger/README.md) on Linux x86-64 |
| M10 | OS services, I/O and operational diagnostics | M08 | Planned |
| M11 | Formats, compression and document processing | M09, M10 | Planned |
| M12 | Networking, secure transports and identity | M09, M10 | Planned |
| M13 | Database, service and distributed application libraries | M11, M12 | Planned |
| M14 | Desktop, media and device libraries | M09, M10, M11 | Planned in parallel with M13 |
| M15 | Linux standard distribution 1.0 | M13, M14 | Planned |
| M16 | Advanced first-party library modules | M15 | Planned |

Close each implementation milestone with a reproducible build and acceptance run on a clean Linux x86-64 host. Record the assembler, compiler, linker and kernel versions and the commands used. Use the same native Linux workflow for continuous integration. Track each work package under its milestone with dependencies, a success case, a failure case and a command that reproduces the result.

## M00–M01 · Specification and synchronous seed

**M00.** The [edition](specification.md) defines grammar, ownership, error propagation, execution, typed artifacts and bootstrap requirements. The [native profile](compiler.md) describes the proposed full ABI separately from the seed.

**M01.** Assemble the x86-64 compiler and startup runtime. Compile one synchronous `int Main()` with typed expressions, immutable and mutable locals, branches and returns. The seed emits native machine code and type metadata for either object format. The [conformance suite](../../compiler/bootstrap/tests/conformance.slurb) checks valid programs, rejected sources, deterministic objects, overflow diagnostics, frame records and executable behavior.

## M02 · Establish the Linux build and release checks

1. **Host and runtime.** Use direct Linux system calls for process arguments, file I/O, replacing output files, reporting errors and exiting. Assemble and link from local sources. The compiler and example must run without a dynamic loader.
2. **Artifacts.** Verify AMD64 ELF64 relocatable objects, the `slurb_seed_Main` symbol, frame relocation, read-only `.slmeta`, non-executable stack and the private `slurb-seed-sysv64-1` ABI. Reserve `slurb-sysv64-1` for the [full profile](compiler.md#hosted-reference-abis).
3. **Release check.** Automate a clean-checkout run on Linux. Archive tool versions, a section and relocation listing, decoded frame data, object hashes and the test log. Rebuild under another checkout path and compare the sample object bytes.

**Acceptance.** The sample exits with status 37 and prints nothing. An overflow reports the operator location and exits with status 1. Rejecting invalid input leaves any existing object intact. Run `slurb test compiler/tests/clean` for the full release checks or use the [clean Linux VM](../../kernel/tests/README.md#offline-compiler-build) for an isolated userland.

```sh
sh bootstrap.sh
build/linux/slurb test compiler/bootstrap/tests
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

**Kernel integration.** [K01](../../kernel/roadmap.md#k01--reach-a-callable-slurbos-kernel-entry) uses a subset of M03 with calls, loops, bounded byte operations and freestanding output. The first program, [hello.slurb](../../programs/hello.slurb), exports a callable `Main` that passes a string literal to `Print`. The Linux tests capture the output bytes and exit status. Static linking lets the program run without a general module loader or asynchronous runtime.

**Acceptance.** Check the output of two programs against known results. One computes a checksum over a fixed sequence of integers and the other uses recursion. Test zero iterations, both loop exits, signed minimum divided by −1, divide by zero, incorrect argument counts or types and missing returns. A Linux assembly harness calls generated functions and checks register preservation, stack alignment and the reported failing source site. Run the corpus in debug and release configurations.

## M04 · Owned data, pattern matching and errors

**Work packages.** Implement classes and constructors, initialization and moves, shared/exclusive loans, last use and inferred return origins. Add tagged enums, tuples, `Option`, exhaustive `match`, explicit `Copy`/`Clone`, synchronous drop, and checked vector access. Implement `fail`, `try`, `catch`, logical traces and prior-error context. Bring up owned UTF-8 strings, borrowed text slices, byte buffers and synchronous bootstrap file access.

**Acceptance.** Parse a configuration file into an owned tree, look up an optional value, and return a slice of a local string as an independent string. Instrument drops to prove exactly-once cleanup on successful, partial-construction and error paths. Require rejection of use-after-move, two conflicting loans, a returned borrow of a local and nonexhaustive matches. A nested rollback failure exposes both error types and traces. Check for leaked Linux file descriptors across repeated failures.

## M05 · Separate compilation, generics and checked native linking

**Work packages.** Define module and package identity and manifest resolution. Implement nominal conformance, shared generic bodies, concrete nested type descriptors and verified interface tables. Record types, layouts, effects and borrow origins in the metadata. Move from the seed's private ABI to the Linux reference ABI defined in M02. Resolve actual ELF provider objects and validate the transitive shared-object graph before running Slurb initialization or publishing callable entry points. Keep Slurb user initialization under loader control, including when a dependency is opened dynamically. Add versioned semantic caches.

**Acceptance.** Compile the caller, the library and a client-defined type argument separately. Accept a replacement `.so` that adds an unused export. For an imported function, independently change a required layout, ownership mode, borrow origin, suspension effect and ABI profile. Reject each incompatible library before its initializer can write a marker. Reuse the caller's cached checks after an unrelated helper changes and rerun them when an imported contract changes. Verify that many instantiations share one generic body in the object file. Record the test machine, workload and clean and incremental build times.

## M06 · First self-hosted compiler

**Work packages.** Extend the assembly seed only to the synchronous subset required by the compiler, or document intermediate bootstrap compilers. Port the scanner, parser, checker, ELF metadata writer and AMD64 emitter to Slurb. Supply the buffer, file and diagnostic facilities that the compiler source actually uses. Package the bootstrap sources and pin the assembler and linker inputs.

**Acceptance.** Starting on Linux with the documented assembler, system linker and local sources, build stage 1, compile the same Slurb compiler source into stage 2, and repeat for stage 3. Stages 2 and 3 must accept, reject and execute the same corpus with the same observable outcomes. Compare deterministic objects from both, recording any remaining linker-only variation separately. The release recipe must work offline without a prebuilt Slurb compiler.

## M07 · Thread-affine execution and interop

**Work packages.** Infer suspension across modules and indirect calls. Implement state machines, same-thread resumption, cooperative scheduling, local `start`/mandatory `wait`, OS `spawn` and executor-owned roots. Add explicit cancellation links, protected cleanup, restricted synchronous native callbacks and exactly-once reporting of abandoned failures. Use Linux worker threads and nonblocking descriptor readiness for sockets and pipes. Integrate wakeups with the executor and use a blocking I/O worker for regular files where needed. Deliver completions to the originating thread. Keep a controllable completion backend for deterministic tests. [Linux descriptor readiness](https://man7.org/linux/man-pages/man7/epoll.7.html)

**Acceptance.** Drive the same operations with immediate, delayed and failed completion. Record thread IDs before and after suspension and inside native callbacks. Verify that an unrelated queued task stays queued during a nested callback, that a local child retains its loans until joined and that cancellation during rollback preserves pending cancellation and real I/O errors. Inspect generated entries for a provably synchronous `spawn` and a mixed indirect target. A separate process exits with the status from `Main` while a global still holds a live thread handle.

## M08 · Edition 0.1 release

**Work packages.** Integrate M07 into the self-hosted compiler and repeat its bootstrap. Implement the entire specified language surface and standard foundation: checked numerics, text, slices, containers, iterators, files, thread/OS handles and diagnostics. Finish `slurb check`, `build` and `test` for standalone and manifest targets. Supply installable artifacts, examples and an ABI compatibility report.

**Acceptance.** Map every normative section of the Linux edition profile and every [behavioral case](language.md#behavioral-cases-for-conformance) to at least one executable or rejection fixture. Run the specification's file-copy example, a two-file concurrent reader, a Slurb ELF executable with an assembly entry, checked `.so` loading and the complete bootstrap on a clean Linux x86-64 machine. Substitute an incompatible library and verify rejection before initialization. Publish failures and timings alongside the versioned corpus. M08 completes the compiler and standard library for Slurb 0.1. Later library packages have their own versions.

The [edition tests](../../compiler/tests/edition) compare output, exit status and diagnostics for each fixture using separate caches. The reports include per-fixture build and execution times and the two-module incremental workload. The [literal checks](../../compiler/tests/number_text) compare raw IEEE encodings with independent exact arithmetic, including ties on both sides of the subnormal boundary.

## M09 · Data, text, numerics and time

**Work packages.** Expand maps, sets, queues, ordered collections, streaming iterators and algorithms. Ship arbitrary-precision integers, decimal arithmetic with explicit rounding, scientific numeric primitives, statistics and reproducible pseudo-random generators. Keep the core table-free. Regular expressions match exact scalars and ranges written in the pattern, with no Unicode property classes. Write number and date formats for a short list of locales by hand, starting with Brazilian Portuguese and English. Provide calendars and durations. Read time-zone rules from the files installed on the Linux host and ship none. An application can also state its own rules.

**Acceptance.** Run UTF-8 cases generated by the project's own tests, decimal rounding and currency aggregation fixtures, randomized collection/reference comparisons and round trips across DST gaps, folds and leap years using zone rules written for the test. A ledger application streams transactions, groups exact decimal amounts and prints totals in each supported locale. Benchmark throughput, peak memory and allocations with pinned datasets.

**Delivery.** The [library](../library) ships in the toolchain archive as a separately versioned source package. The quick tier builds the client tests against the checked library. The full tier also tests the ledger executable and its diagnostics. The [verification record](../../compiler/tests/ledger/README.md) maps each work package to its dependencies, positive and negative tests and reproduction command.

## M10 · Operating system and diagnostics

**Work packages.** Build streams and buffered I/O, file/path and directory operations, atomic replacement, file watching, pipes, process launch and exit, memory mapping, synchronization, timers and scheduling. Supply structured logging, tracing, metrics, stack symbolization, configuration, environment and test clocks. Specify Linux descriptor ownership, close-on-exec behavior, filesystem path bytes, permissions, partial I/O and cancellation. Provide file-change notifications and process status through the Linux backend.

**Acceptance.** A directory indexer watches a temporary tree, maps files, launches a child, collects its logs and handles rename/delete races. Check for leaked descriptors and unreaped child processes, a cancellation test during a pending pipe read and deterministic clock-based timeout tests. A failed atomic-replace attempt leaves the earlier contents readable. Publish a trace connecting an error in a child task to the originating request.

## M11 · Interchange, archives and documents

**Work packages.** Ship incremental JSON, XML, CSV, binary codecs, schema validation, URL/URI handling, MIME and common archive/compression formats. Write every reader, writer and compressor in Slurb from the published format. Define explicit limits and streaming behavior. Add a document layer for structured text, tabular exports and image metadata. Version readers, writers and fixture corpora independently.

**Acceptance.** Generate the sample files in the tests and round-trip them through independent tools installed on the test machine. Feed every byte split to incremental readers, including malformed input and truncation. Read a stream larger than the configured memory budget using bounded buffers. Verify archive extraction honors the selected destination and preserves an existing file on failed writes. A document-conversion CLI produces outputs readable by third-party tools.

## M12 · Networking, secure transports and identity

**Work packages.** Deliver address resolution, sockets, HTTP clients/servers, TLS, WebSocket, certificate validation, standard encodings, signatures, authenticated encryption, secret handling and OS credential integration. Write the algorithms and protocols in Slurb from their published standards. Support a small set of current algorithms, document protocol versions and publish a security update policy. On Linux use the certificate roots already trusted by the host. On SlurbOS let the operator install roots. Ship no certificate bundle. Support client/server timeouts, streaming, backpressure and cancellation.

**Risk.** New cryptographic code can be correct on every test and still leak secrets through timing. Keep key-dependent branches and table lookups out of it. Label the modules experimental until someone outside the project has reviewed them.

**Acceptance.** Compare each algorithm with an independent implementation on the test machine, using inputs generated during the run. Test loopback interoperability against independent clients and servers. Exercise invalid certificates, interrupted requests, partial responses, slow consumers and cancellation with bounded resource use. A signed streaming upload travels over TLS and can be verified independently. Publish the supported protocol and algorithm matrix.

## M13 · Persistence and services

**Work packages.** Add a database API with parameter binding, transactions, rollback and pooling. Ship an embedded database written in Slurb with its own documented file format, and a client for the network protocol of at least one existing database server. Users install that server themselves. Add service hosting, routing, request cancellation, structured telemetry, background work and messaging primitives. Define compatibility rules for provider plugins and migrations.

**Acceptance.** Run the same transaction suite against both providers. An HTTP service persists an idempotent request, survives restart and reproduces its audit record. Inject disconnects during commit and rollback and verify that uncertain outcomes and both failure contexts remain observable. Saturate a connection pool, cancel waiting clients and show that leases return to baseline.

## M14 · Desktop, media and devices

**Work packages.** Deliver a Linux desktop profile with event-loop integration, clipboard, settings, accessibility, printing, 2D graphics, image and audio codecs written in Slurb and device discovery. Document the display, audio, print and accessibility services needed for the smoke tests. Expose explicit thread affinity at the native boundary. Package these modules separately so a console tool can deploy without loading desktop components.

The [first shared libraries and apps](../../desktop/README.md) provide software paths and gradients, a programmable triangle renderer, a project-authored font, control classes, prioritized constraints, [Slurb drawings and PNG export](../../desktop/drawing.md) and a native X11 adapter. The [static guest port](../../desktop/guest/README.md) links the same classes into SlurbOS applications. Current checks exercise window and document behavior and in-process semantic nodes. The host accessibility and input-method bridges remain to be built.

Use the [D00 graphics architecture](../../desktop/graphics.md) for the native Linux window adapter. Slurb draws the controls inside each application. Coordinate image and lifetime contracts with the [public 2D and 3D interfaces](../../desktop/rendering.md). Keep the M14 Linux release checks independent of 3D hardware availability and the separate [SlurbOS and Windows qualifications](../../desktop/roadmap.md#native-application-checks).

**Acceptance.** An accessible document viewer opens a standard image/document, exposes a verified accessibility tree, plays audio and prints to a reference output. Run headless golden rendering and codec vectors, plus a smoke run in a Linux graphical session that checks device discovery and accessibility through the native services. Repeatedly opening and closing the viewer releases its descriptors and display resources. A console-only build passes a dependency inspection proving it does not load the desktop profile.

## M15 · Standard distribution 1.0

**Work packages.** Integrate the preceding libraries into one versioned, first-party distribution, with modular installation, API documentation, runnable examples, source and binary compatibility tests, upgrade guides and a source inventory. The inventory must show that the release contains only the project's own code and data under the MIT license. Add a release owner, support policy and test corpus for every supported module. Publish the supported Linux environments, minimum kernel version, optional system services, and the calibration machines for performance tests.

**Acceptance.** On a clean Linux x86-64 machine, install the distribution offline and rebuild the ledger, indexer, document converter, TLS service and desktop viewer from their published sources. Upgrade the libraries beneath a previously built client and exercise compatible and deliberately incompatible changes. Ship a module inventory with a maintainer, working example and regression suite for every module advertised as supported.

## M16 · Advanced first-party library modules

**Work packages.** Select additional domains from actual workloads. Candidates include geospatial indexing and projection, columnar analytics with streaming queries, deterministic event replay, or accessible PDF generation and validation. Adopt a domain only with an interoperable format or an independent implementation to test against, named maintainers, dedicated compatibility tests and a release commitment.

**Acceptance.** Ship at least three advanced workloads with the Slurb libraries for Linux. For example, query a geospatial columnar dataset, replay a recorded asynchronous workflow deterministically, or generate a document that passes an independent accessibility validator. For each workload, install the published module on a clean Linux x86-64 machine, run a documented program against a versioned fixture, check its output with an independent reader or a known reference result, and exercise a documented failure case. Publish the fixture, expected output and regression command with the module.
