# SlurbOS kernel architecture

SlurbOS is designed for everyday desktop use. Users should be able to work offline, find out why an application has stopped responding, inspect its permissions and stop it without losing the rest of the session. The [kernel roadmap](roadmap.md) defines the release criteria. The [desktop design](../desktop/design.md) covers application distribution, data and resource management.

## Kernel MVP

K00–K04 use a single synchronous Slurb core, a trusted shell and a separately compiled Hello program. Each target links one platform adapter. On Linux and Windows the kernel runs as a native process. Both virtual machines boot the same UEFI image. Assembly handles entry and low-level operations until the freestanding compiler can express them. The shell never delegates commands to the host.

For each new device interface, provide a controllable implementation for hosted tests and a hardware implementation for the guest. Exercise the same core logic and interface contracts on both. Verify boot, privileged instructions, interrupt delivery, device timing and isolation separately in the guest.

## Proposed boundaries after the MVP

Start with a modular kernel. Keep the interfaces explicit even when a call is direct. Move a component across a process boundary when the recovery or isolation benefit justifies its measured cost. The first post-MVP experiment should compare two implementations of one service under the same workload.

| Area | Initial placement | Reason and test |
| --- | --- | --- |
| CPU scheduling, page tables, traps, interrupts, rights checks and handle transfer | Kernel | These mechanisms enforce resource ownership and process isolation. Check invalid mappings and unauthorized operations before any side effect. |
| Early device drivers, block I/O and the first filesystem | Kernel modules with direct calls | Establish a baseline and a working recovery path. Compare a later isolated implementation using identical device requests. |
| Network services, additional drivers and filesystem providers | Decide per component | Measure request latency, throughput and restart behavior. A bad driver must not silently compromise other processes. |
| Desktop, file picker, program discovery, preferences and application management | User processes | Preserve a small interface for resource grants and keep desktop directory conventions out of kernel code. |

The planned ownership checker will help trusted code manage resources. The kernel must independently validate memory ranges, lengths, permissions and object lifetimes for every untrusted caller. An isolated driver also needs control over the memory its device can access. Where DMA cannot be confined, record that device as trusted and restrict the isolation claim accordingly.

### K05–K08 · Memory, time, storage and processes

1. Build physical page accounting before promising memory to applications. Distinguish a virtual address reservation, a charge against backing capacity and a resident page. Test the [memory policy](../desktop/design.md#memory-policy) with a tiny pool to force exhaustion.
2. Introduce monotonic time, interrupts and timed waits through the platform interface. Define how a timeout races a device completion. Retire each request exactly once and retain its buffer until the device can no longer access it.
3. Give filesystem objects stable identity while they exist. Detect identity reuse after deletion. Keep permission metadata separate from writable application content. A pathname locates an object. Authorization is checked against the resolved object and operation.
4. Give the first process its own mappings and explicit resource handles. Let the original Hello source write to an authorized console. A sibling program with no such grant must fail cleanly. Test faults, malformed system calls, cleanup and shell survival.

### K09 · Communication and service isolation

Use versioned messages and operation-specific errors. Reuse [Slurb's type information](../language/docs/compiler.md) to check contracts where possible. Define lengths, alignment, ownership and allowed handles on the wire. Never interpret a pointer in another process as a valid local object. Check the message itself even when both binaries export compatible types.

Copy small messages. Batch repeated operations and bound outstanding requests per client. For large transfers, compare copying with shared read-only mappings or explicit transfer of page ownership. Specify who may write, when mappings are withdrawn and which side reclaims pages after a crash. A compositor can accept a completed buffer and a list of changed regions in one submission. Sending a message for every pixel would make the boundary unnecessarily expensive.

| Event | What the caller may conclude |
| --- | --- |
| Request refused before acceptance | No work started. The caller retains its resources. |
| Cancellation confirmed before execution | No effect was committed. Release the request's resources once acknowledged. |
| Operation completed | Return its value or typed failure and the documented ownership outcome. |
| Connection lost after dispatch | The effect may have occurred. Report an unknown outcome unless a durable record establishes the result. |

Use request identifiers to correlate completions and reject late replies from an older service instance. Retry a write only if the operation is idempotent or the service can establish its prior outcome. A timeout alone cannot establish that fact. Backpressure, client death and service death all need bounded cleanup paths.

### K10 · Scheduling and diagnosis

The scheduler chooses runnable OS threads. A Slurb executor runs coroutine state machines on those threads. Thread affinity in the [language contract](../language/docs/specification.md) allows the scheduler to move a thread between CPUs. A continuation must still resume on the same thread. A synchronous thread can run without an executor.

Track which operation a thread or task is waiting for, including a timer, lock, service reply, device completion or child. Retain a bounded chain of request identifiers across services. Show an example such as “Save is waiting for storage, which is waiting for free space” with the relevant process, queue age and resource counters. Keep user data out of these records by default. Restrict inspection across applications and measure trace overhead with tracing disabled and enabled.

Evaluate the [short input boost](../desktop/design.md#responsiveness) on the work needed to produce a visible response. Track causality separately from cancellation. An ordinary Slurb call shares cancellation with its caller. Work created by `start`, `spawn` or independent submission needs an explicit cancellation link. A diagnostic association must never implicitly cancel work or boost an entire process.

### K11 · Recovery and persistent state

Provide a small file replacement operation with explicit guarantees. Readers should see the complete old file or the complete new file. Separately define when the writer can rely on the new state surviving power loss. Stage the replacement, validate it and publish it only after the necessary persistence steps. Exercise interruption before and after each write and flush, including full storage. Keep copy-on-write snapshots and block deduplication optional until ordinary recovery passes.

For an isolated service, close or invalidate old endpoints, account for in-flight effects and release resources before resuming requests. A restarted instance gets a fresh generation. Use a retry limit and show a visible failure when a service repeatedly crashes. Restoring an internal snapshot cannot undo a message already sent or a write to an external device. Keep user-approved program replacement separate from service restart.

### K12 · Multiple CPUs

First make the single-CPU tests reliable. Then measure per-CPU queues, migration, cache locality and load balancing under mixed workloads. Include long computations, sleeping services, I/O completion storms and competing interactive sessions. Verify timer ordering, fairness, thread affinity and resource accounting as CPUs come online. Keep a single-CPU mode for regression tests.

## Evidence for architecture changes

Use the hosted adapters for deterministic scenarios. Record the fixture revision, initial disk image, simulated time, seed and ordered external events. Inject short reads, failed allocations, device removal, delayed replies and interrupted writes. Replay the record on both hosts and compare externally observable results. A single-core replay does not reproduce arbitrary multicore interleavings. Repeat race and hardware tests in the guests.

| Question | Compare | Record |
| --- | --- | --- |
| Is isolation worth the cost for this component? | Same operation as a direct call and through a separate process | Small-request latency, bulk throughput, CPU time, context switches, bytes copied, peak memory and effects of a forced crash |
| Does the desktop stay usable? | Idle, background compilation, large file copy and memory pressure | Input-to-visible-response p50, p95 and p99, missed audio deadlines, total build time and background progress |
| Is service recovery safe? | Fail before dispatch, during a write, after commit and before reply | Final contents, duplicate effects, handles and pages reclaimed, client outcome and time to recover |
| Does an optimization pay for itself? | Same build and workload with the feature enabled and disabled | CPU, memory, I/O, latency distribution, storage saved and worst observed regression |

Set acceptance budgets before examining results. Record hardware or VM settings, build, input, warm-up, repetitions and raw observations. Keep the simpler implementation when a more complex design cannot show a useful gain. A required protection boundary must remain in place even when it costs time.

The [first desktop measurements](../desktop/responsiveness.md) record the budget, input samples, I/O and results on a single virtual CPU. The [block tests](tests/response/blocks.slurb) compare private and shared application data on isolated hosted volumes.
