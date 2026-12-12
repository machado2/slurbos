# Slurb native compiler and bootstrap profiles

This profile is part of the [Slurb 0.1 specification](specification.md). It defines the observable module contract and the acceptance path for a future implementation.

## Native output

Linux x86-64 is the primary development target. The Linux profile uses System V AMD64, ELF64 relocatable objects and ELF executables and shared libraries. The Windows x64 profile uses COFF objects and PE32+ images. A target linker applies relocations and builds the final image. Slurb owns instruction selection, encoding and verification of the actual provider objects. The [assembly seed](../../compiler/bootstrap/README.md) implements one standalone unit on either host. Cross-module checking and self-hosting are [later milestones](roadmap.md).

Test stack alignment, preserved registers, relocations, external calls and unwind information for each profile. A hosted runtime supplies process startup, allocation, scheduling and OS I/O as needed. The [freestanding kernel](../../kernel/roadmap.md) supplies its own entry, memory and device services and must reject hosted imports. [Microsoft PE/COFF specification](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format)

## Typed object files and checked linking

Every Slurb object carries versioned, compiler-generated type metadata alongside machine code. The hosted profiles store this metadata in the read-only `.slmeta` section in objects and shared libraries. The metadata is mandatory for Slurb compilation and linking and has its own schema independent of debugger settings.

| Metadata | Required contents |
| --- | --- |
| Unit identity | Module and package identities, target architecture and OS, metadata schema version, and language ABI version |
| Type graph | Full type definitions, including private types, generic parameters and constraints, concrete instantiations and their arguments, fields and union cases, nullability, ownership and borrowing qualifiers |
| Native representation | Resolved sizes, alignment, field offsets, enum and union discriminants, and target calling and return conventions |
| Functions and data | Source and native symbol identities, types of parameters and returns, declared and inferred local types, relevant lifetime and transfer constraints, inferred suspension effects, and the lowered call entry contract |
| Dependency contracts | The exact definitions and signatures used by the compiler for each import, including layout dependencies, transitive types, and any separately compiled code or constants embedded in the caller |

A typed object or dynamic library serves as its compiled module interface. The importing compiler reads declarations from that artifact. If it uses a cache for faster lookup, the cached interface is tied to the metadata it came from. During linking, validate each import against the metadata of the **actual provider object or archive member** that will satisfy the symbol. Match nominal type identity and compare canonical type records and ABI properties. Hashes can speed up lookup and record what the consumer compiled against. Retain records to identify the exact field, type, effect, or ABI difference in diagnostics.

Compatibility is checked against the compiled signature of each function the consumer actually imports. A signature includes the calling convention, parameter and return types, ownership and borrowing rules, nullability, and suspension effect. Its dependencies include layouts and nested field types required by the caller. An opaque handle can expose its signature contract while keeping the pointee's representation private. Identically laid-out types can still have different contracts. Unrelated changes to other exports or to the library's release version do not affect compatibility. Inlined code and constants may still be dependencies for incremental recompilation.

For example, a client built with a provider whose `ReadTitle(string)` is synchronous must be rebuilt if it links against a provider whose `ReadTitle(string)` now suspends and uses a different entry contract. The same holds if an exported record gains a field and changes its by-value layout. A diagnostic should identify the caller object, provider artifact, symbol, and incompatible property.

When using a system linker, the driver must bind the final link to the providers it validated. Resolving members from archives or allowing aliases and weak symbols requires checking the actual selection. An initial implementation can limit Slurb inputs to explicitly selected objects until archive resolution is integrated. Foreign objects and OS libraries use a distinct, explicit FFI contract. With only a foreign binary and an external declaration, the Slurb compiler lacks the definition needed for the same type guarantee.

### Dynamic libraries

Slurb modules can be distributed as native dynamic libraries. A native Slurb dynamic library carries the complete, versioned type metadata of its units, plus the information needed to resolve and validate its exported types and symbols. The client records what it compiled against. Link-time validation checks any selected providers. At load time, verify the contracts against the actual provider binary before running its Slurb initialization or allowing calls to its exports. Slurb shared libraries have inert native entries and execute no user initialization in ELF constructors, DllMain or native TLS callbacks. Resolve dependencies against the loaded image identities, validate the complete graph, then run Slurb initialization in dependency order and publish the entries to callers. Initialize each module once across concurrent requests. A validation failure publishes no entries from the failed batch. Foreign libraries are governed by the separate trusted foreign boundary. Repeat the checks for transitive Slurb imports. A class whose layout changed or a function that now suspends must not be accepted based on a matching symbol name alone.

A standalone executable retains the type descriptors and import contracts needed for its generic code and dynamic dependencies. Keeping additional private reflection data in that executable remains a distribution choice. Full artifact metadata supports diagnostics and separate compilation. The loader applies the same used-signature compatibility rule to dynamic imports. The provider's metadata schema and ABI must be understood by the consumer's toolchain. A different compiler release is compatible if it understands the same schema, uses the same native ABI profile and satisfies the used contracts. A changed lowering or runtime representation needs a new ABI profile or an individually checked contract change. Loading a module with an incompatible used signature must produce an error, whether the library is found at startup or opened explicitly later. The initial loader keeps each successfully loaded provider resident until process exit, including its transitive dependencies. Dropping a module handle does not invalidate code, callbacks or type descriptors already in use. A future explicit unload API would need to account for all of them.

## Object metadata schema 1

Each `.slmeta` section contains one or more unit records. Objects carry one record per compilation unit. The linker retains the complete records in native Slurb libraries. Each record starts on an eight-byte boundary with the four ASCII bytes `SLMD`, a little-endian unsigned 32-bit schema number (1) and a little-endian unsigned 64-bit payload length in bytes. A strict UTF-8 JSON object follows, padded with zero bytes to the next eight-byte boundary. Payload length excludes the header and padding. Records reference types by stable nominal identity or by record-local IDs resolvable within the unit. Internal record IDs, declaration order outside layout-sensitive lists, JSON member order and whitespace do not participate in equality.

| Required JSON member | Meaning |
| --- | --- |
| `target`, `abi`, `package`, `module` | Target string (`linux-x86_64` or `windows-x86_64`), exact backend/runtime ABI profile ID, package identity and module name |
| `types` | Full type graph of the unit. Record kind, nominal identity, parameters and bounds, field and variant declarations, ownership and mutability, and all concrete layouts used. Layout records include size, alignment, offsets, tag encoding and payload layout |
| `functions`, `data` | All symbols with visibility, source identity, native entry identity and type. Functions also record local types, full source signature, lowered call convention, result/error slots, suspension and scheduler requirements, and returned-loan origins |
| `conformances` | Concrete nominal type, interface, checked bounds, slot order, method symbols and their verified effects |
| `imports` | Referenced provider identities, symbols, expected contracts, required transitive representations and dependencies embedded by code generation. Record an empty list for a unit without imports |

A profile ID versions the descriptor layout, generic calling convention, sync/async entry and failure convention, runtime ownership operations, and concrete record encoding within these tables. Tools targeting the same profile must implement and document that profile's representation. An unrecognized profile cannot claim binary compatibility through the edition or the magic bytes. Schema 1 specifies the container and required information. This source edition leaves native frame layout to the backend. The producer supplies concrete native layouts for each used representation, including hidden arguments. A process uses one compatible runtime for ownership, errors, scheduling and type identity across Slurb modules.

Readers validate record bounds, schema/profile identity, required members, duplicate definitions or unresolved references, and consistency with actual native symbols before use. Invalid metadata produces an English diagnostic. Compare reachable contract graphs structurally, tracking already compared identity pairs for recursive types. Hashes may index candidate records. A matching hash alone never establishes compatibility. When a source dependency changes its compiled effect or borrow contract, invalidate affected callers and choose their entries again during rebuild. A binary-only incompatible client receives a diagnostic identifying what to rebuild.

## Hosted reference ABIs

The full profiles are `slurb-sysv64-1` and `slurb-win64-1`. They use their platform calling conventions, little-endian data, eight-byte pointers and eight-byte native sizes. Both differ from the private seed ABIs. The runtime owns opaque call contexts, error occurrences and task state. The callee never unwinds the native stack for a recoverable failure.

The following table lists arguments in declaration order. The first five are common to both entries. The synchronous entry returns a 32-bit status in `eax`. The asynchronous entry returns no value and receives a sixth argument.

| Position | Argument | Physical representation |
| --- | --- | --- |
| 1 | `call` | Pointer to the current runtime call context |
| 2 | `slots` | Pointer to the array of argument storage addresses |
| 3 | `generic` | Pointer to a read-only pair of pointers to arrays of type descriptors and interface tables |
| 4 | `out_value` | Address of success storage, null for void |
| 5 | `out_error` | Address of the slot for an owned error pointer |
| 6 | `done` | Two-word continuation by value, opaque state pointer followed by a resume entry taking the state pointer |

On System V AMD64 the first five pointers occupy `rdi`, `rsi`, `rdx`, `rcx` and `r8`. The continuation needs two integer registers and therefore travels entirely on the stack. On Windows x64 the first four pointers occupy `rcx`, `rdx`, `r8` and `r9`. The caller reserves 32 bytes of home space. The fifth argument and the pointer to a 16-byte-aligned copy of the continuation follow on the stack.

For a sync entry, return 0 after initializing success storage or 1 after storing an owned runtime error in `*out_error`. For an async entry the caller initializes the error slot to null. Complete exactly once by writing a success value or a non-null error, then invoking `done.resume(done.state)` on the owning thread. Immediate completion is valid. Completion returns control to the caller's logical continuation. The callback may reclaim call storage, so the callee must finish using it before notification. Sync and async entries have different checked signatures. Internal direct calls may use a faster representation if they preserve the exported entries and effects.

Each slot points to correctly aligned storage. Slot zero is the receiver for instance calls, followed by arguments in declaration order. Shared and exclusive borrows point to their referents. The callee takes ownership of by-value inputs when it enters, including on failure. Call storage lives through async completion. A void result has no output storage. A borrowed success writes a referent pointer. Generic arrays follow type-parameter and constraint order in the signature. An interface table is an array of native method entries in the published slot order. Existential interface borrows are a pair of pointers to the receiver and its table. Opaque runtime descriptors and errors are handled only by the matching runtime or its versioned operations. Return owned storage to its recorded allocator/drop operation even when the last owner lives in another shared library.

The reference profile lays out ordinary class fields in declaration order, using natural alignment, rounding offsets up to field alignment and total size up to the maximum alignment. Scalars use their specified widths. A stored Boolean occupies one byte (0 or 1), and a character occupies four. A loan, box or owned immutable string occupies one pointer in this profile. Strings point to runtime-owned immutable UTF-8 storage; the runtime manages release across threads. Tuples use class layout. A tagged sum stores an unsigned 32-bit variant ordinal in declaration order followed by storage aligned for its largest payload, padded to the overall alignment. This rule covers `Option` and `Result` at the reference boundary. Tuples and payloads use the same field rule. Empty payloads use zero bytes. Empty stand-alone value types occupy one byte. Other compiler-provided handles, closures, containers and descriptors use concrete layouts and operation identities published by the profile-matched runtime in metadata. Code consuming opaque descriptors uses the runtime API. A backend changing the profile's native layouts or entries must use a distinct profile identity. Foreign APIs continue to use their actual native signatures.

## Compilation pipeline

| Pass | Responsibility |
| --- | --- |
| Lexer and parser | Produce a syntax tree and retain source spans for diagnostics |
| Name and type resolution | Resolve modules, types, overloads, and nullability from source and imported interfaces |
| Suspension effect inference | Propagate potential suspension through calls, recursive call cycles, imported signatures, and callable contracts. Record the inferred effect, scheduler requirements, explicit synchronous FFI boundaries, and a separate blocking effect where useful |
| Typed control-flow lowering | Make evaluation order, moves, borrows, propagated failure edges, capture boundaries, drops and suspension points explicit |
| Ownership and initialization analysis | Check places, loans, moves, initialized fields, and values live at each suspension edge |
| Layout and async lowering | Choose native layouts, lower generic code using the selected strategy, generate drop paths, and build async frames only for execution that needs to preserve a continuation. Emit requested synchronous interop callback entry points |
| Machine code emission | Select instructions, assign stack slots, emit x86-64 bytes, write sections and relocations, and encode platform and Slurb type metadata |
| Checked linking | Resolve imports to actual providers and validate type and ABI contracts before producing a native executable |

Ordinary function entry points support the common failure convention across module boundaries. A proof of infallibility can remove redundant checks or branches within a compiled unit. It cannot change source-visible types, diagnostics, suspension inference or the published calling convention. Losing that proof in a new build alone does not invalidate a client. Track the failure origin and logical propagation sites for stack traces, including sites in suspended frames.

The initial emitter can prioritize correctness with stack slots and a small register set. Generic specialization and the async lowering steps enter the pipeline as their features become available. Ownership analysis needs to see both suspension in ordinary calls and explicit waits before lowering them to runtime calls. The runtime records the OS thread that starts a root, enqueues wakeups to that worker, and keeps a suspended frame alive until its task finishes or cancellation cleanup completes, including when external I/O completion arrives late.

### Local checking and compilation time

The ownership checker should work per function on its typed control-flow graph. Track which places are initialized, moved, or borrowed and which loans are live at each suspension point. For a borrowed result, trace possible origins through local aliases and return paths. At calls, map the callee's return origins to the actual arguments or receiver. Record the resulting lifetime relationships in the compiled signature and use them when checking callers. A changed set of origins on a used signature participates in the same dependency and compatibility checks as its other borrowing rules. Runtime memory management uses deterministic drops and explicit ownership, without a garbage collector.

For interface dispatch, use the origin set recorded on the interface method. Check at conformance that the implementation's inferred set is a subset. This permits separate compilation of future implementations. A caller using the interface can be checked without enumerating implementations or knowing which one will execute.

Suspension inference propagates through the call graph within the current compilation unit. For separate compilation, compiler-generated interfaces carry callable effects and borrow contracts, as well as the types needed for checked linking. The incremental build caches these interfaces and invalidates dependent checks when the relevant contracts change. A helper body change can leave downstream callers' semantic checks reusable if their interface and any other compiled dependencies stay unchanged.

For scoped children, track outstanding handles and captured loans from `start` through handle moves and explicit `wait`. A control-flow merge preserves the obligation for any child that may still need to be waited on. Reject scope exits that leave an outstanding task on any reachable path, including implicit failure paths. A `try` capture that keeps control in the owning scope can store the outcome until the child is joined. The same local analysis checks loan lifetime and conflicting accesses. Lower `spawn` to explicit OS thread creation and check values transferred across that boundary. Measure clean builds and incremental edits separately as the compiler grows. [Rust Compiler Development Guide on per-function borrow checking](https://rustc-dev-guide.rust-lang.org/borrow-check.html)

At `spawn`, select a plain thread entry or an executor entry at compile time using the inferred effect or static call contract, including for indirect calls and imported code. Select the plain entry only on proof that the operation is synchronous and requires no scheduler. Use the executor for all other sites, including one that can choose a synchronous or a suspending target. A runtime effect tag on a callable does not select the entry mode. A runtime branch may reach different `spawn` sites whose modes were each fixed during compilation. Creation of a thread does not make the spawning function inherit the thread body's suspension effect. A later explicit `wait` can suspend the caller. Code that can never suspend keeps ordinary call frames. For code with potential suspension, save continuation state on paths that actually suspend when practical. A single body may need a resumable entry even if one execution takes a synchronous branch.

### Generic code generation choices

Type-check a generic body once against its declared constraints, such as `where T : Clone`. The default backend shares machine code. The following comparison explains the choice of shared bodies for edition 0.1.

| Strategy | Native output and trade-offs |
| --- | --- |
| Specialize each instantiation | Generate distinct bodies for uses such as `Vector<int>` and `Vector<string>`. Code can use exact layouts and direct operations. Many instantiations can increase code generation, optimization work, and binary size. |
| Share a single implementation | Pass type descriptors or operation tables with layout, copy, clone, and drop functions as needed. Preserve static type checking at source level. Share object code across concrete types at the cost of extra ABI machinery and some indirect operations. |
| Mix the two | Share code that needs few type-dependent operations. Specialize code that benefits from a concrete layout or hot inner loop. Define a policy for separate builds and measure clean and incremental build times. |

The dynamic library boundary affects the available choices. A library can export specific compiled instantiations with exact contracts, or export a shared generic entry point with a versioned descriptor ABI. A client that specializes new types from a library's generic implementation needs its body in a suitable exported representation and a dependency on its version. Type signatures and layouts alone supply too little information for client-side specialization.

### Shared code for fast builds

Compile one shared native body per generic definition. The caller supplies a compact descriptor for each type argument and operation tables for the constraints the body needs. A descriptor identifies the full concrete type, including nested generic arguments, and describes its layout and ownership operations. The compiler supplies these descriptors automatically. A generic function can use its type argument at runtime without requiring a source-level `reified` modifier or mandatory inlining. Runtime type identity and code specialization are independent. [Swift generics calling convention](https://download.swift.org/docs/assets/generics.pdf#page=20) · [Kotlin reified type parameters](https://kotlinlang.org/docs/inline-functions.html#reified-type-parameters)

Shared body code can access a value indirectly using its size, alignment, and operations. A vector can keep elements inline in its buffer and use the element stride for indexing. The generic ABI need not allocate or box each value merely because its type is generic. Costs include descriptor arguments, indirect operations, and less scope for constant folding or inlining in generic loops. The loader validates descriptor schema, type identities, and required conformance contracts as part of the module ABI. Dropping a type or invoking one of its operations must follow Slurb ownership rules.

This approach allows a dynamic library to export a shared generic using a versioned descriptor ABI. A client can supply a type created after the library was built if it satisfies the compiled contract. The consumer can type-check the call from metadata and reuse the native body already present in the library. Compare clean and incremental builds with workloads that instantiate many distinct types. Consider selective specialization for release builds after measuring runtime performance and compilation cost. [Rust compiler guide on the cost of monomorphization](https://rustc-dev-guide.rust-lang.org/backend/monomorph.html)

## Bootstrap and self-hosting

```text
x86-64 assembly sources + NASM + native linker
  -> synchronous seed and documented subset extensions
     -> Stage 1 compiler executable from Slurb source
        -> Stage 2 compiler executable from the same Slurb source
           -> Stage 3 compiler executable from the same Slurb source
```

1. **Native compiler seed.** Assemble the x86-64 tokenizer, parser, checker, native emitter and host adapters with NASM. Link the matching assembly runtime with the emitted object. Test checked expressions, locals, branches, returns, diagnostics and type metadata using the [seed suite](../../compiler/bootstrap/tests/conformance.py). Validate imports as soon as the subset supports separate compilation.
2. **Bootstrap subset.** Add the record and collection facilities, byte and string operations, control flow, modules, and filesystem access needed to write the compiler. Keep additional conveniences outside the seed when the compiler can express its work using a smaller core. If the seed accepts a simplification, the self-hosted compiler must type-check its own source under the resulting language rules.
3. **Self-hosted compiler.** Write the compiler in that subset. Build it with the assembly seed, then use its output to rebuild the same source twice. Verify that Stage 2 and Stage 3 pass the same positive and negative corpus. Compare reproducible compiler outputs once paths, timestamps, and linker metadata are controlled. Investigate differences at the object level when the executable linker introduces volatile metadata.
4. **Language growth.** Boxed ownership, lifetime analysis, and guaranteed cleanup need real executable and rejection cases. Add nullable values, typed errors, generics, and async incrementally to the self-hosted compiler according to the edition rules. The bootstrap path must still build the current sources from the assembly seed, either directly through the subset or through a documented sequence of compiler versions.
5. **Distribution.** Test a clean source build starting with the documented assembler and linker. Test self-hosted builds separately. Record whether the final binaries require a system linker or runtime prerequisites.

### Evidence for each milestone

| Milestone | Completion criterion |
| --- | --- |
| Native machine code | An independently inspected object contains the expected instructions and relocations, and the linked program runs on the target |
| Checked linking | Objects built against incompatible versions fail before executable generation, including signature, layout, and inferred-suspension changes. Objects with matching contracts link and run |
| Checked dynamic loading | A client accepts a different release with matching used signatures and rejects a substituted dynamic library with an incompatible used signature before any Slurb export or initializer executes |
| Imported suspension effect | A consumer infers its callers' effects from object or dynamic library metadata. A changed effect on a used provider signature invalidates the old binary contract |
| Borrow checker | Positive and negative programs exercise move, alias, escape, reinitialization, and drop behavior |
| Typed errors and nullable values | The compiler rejects bare discarded Result expressions and accepts ordinary calls that propagate failures, and generated branches and cleanup pass executable tests |
| Thread-affine async | Controllable I/O verifies same-thread resumption on multiple workers, implicit sequencing, synchronous callback completion, cancellation cleanup, and rejection of illegal payload transfers |
| Self-hosting | A clean build from the assembly seed produces a compiler that rebuilds the compiler source and validates the same programs in successive stages |

A bootstrap report records the assembler, system linker, host and target profiles, Slurb stage versions, test corpus, and clean and incremental commands. The seed and each intermediate stage must build from documented local sources. The required commands and source subset appear in the edition specification.
