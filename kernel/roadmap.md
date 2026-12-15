# SlurbOS kernel development plan

## Release goal

Type `hello` at a SlurbOS shell, run [hello.slurb](../programs/hello.slurb), print `Hello, world!` and return to the prompt. All four environments must accept the same [reference session](tests/shell.in) and produce the same [transcript](tests/shell.out).

| Environment | Artifact | Evidence required |
| --- | --- | --- |
| Linux x86-64 userland | ELF64 host process | Redirected transcript, exit status and interactive terminal test |
| Windows x86-64 userland | PE32+ host process | Redirected transcript, exit status and interactive console test |
| VMware Workstation | x86-64 UEFI ISO | Cold boot, post-handoff marker, keyboard input, framebuffer output and serial log |
| VirtualBox | Same UEFI ISO and hash | Independent cold boot, post-handoff marker, keyboard input, framebuffer output and serial log |

The [MVP](MVP.md) established the four-target shell contract. The [historical tests](tests/evidence/README.md) and [current runs](tests/evidence/native/README.md) record the VM and hosted results. The [handoff tests](tests/handoff.asm) drive the real map and exit routine with fake firmware and exercise the keyboard queue through wraparound and overflow.

## Architecture

The Slurb core edits and parses input, dispatches commands, formats output, manages the memory arena and handles errors and shutdown. Hello World is a separate Slurb module. The linker selects one platform adapter. Assembly handles bootstrapping, entry points and low-level firmware, CPU and host operations outside the language subset. Both hypervisors use the same guest adapter.

| Path | Responsibility |
| --- | --- |
| `kernel/core/` | Slurb entry, bounded memory arena, byte processing, shell and fatal diagnostics |
| [`programs/hello.slurb`](../programs/hello.slurb) | Standalone Slurb source with a callable `Main`, compiled separately from the shell |
| `kernel/platform/linux/` | Native process entry, Linux terminal and redirected streams, anonymous memory, exit |
| `kernel/platform/windows/` | Native process entry, Windows console and redirected handles, virtual memory, exit |
| `kernel/platform/x86_64/` | UEFI entry, stack, CPU setup, fault handlers, framebuffer, keyboard, diagnostic serial output and halt |
| `kernel/image/` | UEFI image packaging, VM configurations and image validation |
| [`kernel/tests/`](tests/) | Shared shell transcripts, platform tests and recorded boot sessions |

The host CPU executes the kernel's x86-64 instructions directly. Hosted adapters model only the machine services the core uses. Do not run firmware, touch physical memory, issue port I/O or install kernel drivers in either host process. Keep platform access outside ordinary Slurb modules. The initial profile has one CPU, a reserved 4 MiB arena, blocking byte input, byte output and halt. Add a controllable clock, interrupt queue or memory-backed disk when the core first depends on that device.

### Platform contract

| Operation | Common behavior | Hosted implementation | VMware and VirtualBox |
| --- | --- | --- | --- |
| Entry | Validate the boot record before dispatching to the shell | Create a fresh record and arena for each process | Translate the firmware map and record reservations before handoff |
| Arena | Return the size in bytes and access bytes by checked offset | Allocate zeroed private pages with bounds checks | Reserve and zero a contiguous region before handoff |
| Read | Return an ASCII byte, end of input or a device error | Raw terminal events or redirected bytes, with local echo disabled | Poll a configured keyboard controller and translate scan codes |
| Write | Emit one byte, including prompt and keyboard echo | Write to the terminal or redirected output | Draw glyphs in the framebuffer and mirror the transcript to a virtual serial port |
| Halt | Stop the command loop permanently after the final line | Restore terminal state and exit with status 0 | Disable interrupts and halt in a loop |
| Fatal error | Identify the failing phase and stop without a new prompt | Restore terminal state and exit with a nonzero status | Use a bounded emergency writer and halt |

Treat the 4 MiB as an explicit arena budget, independent of total guest RAM. Make the boot record versioned and size-checked. Record the target, arena base and length, and console capabilities. Keep memory-map stride, framebuffer geometry and hardware addresses private to the native adapter. The hosted record must never grant access to arbitrary host addresses. No shell command can execute a host program or inspect host files.

## K00 · Freeze a reproducible shell contract

**Inputs.** Feed [shell.in](tests/shell.in) one byte at a time. The [expected transcript](tests/shell.out) includes the banner, prompt, input echoed exactly once by the core, responses and final newline. Store fixtures with LF. Translate CRLF or CR to a single newline on input. Normalize only transport line endings on output. Preserve spaces, spelling and prompt placement.

| Command | Behavior |
| --- | --- |
| `help` | List basic commands, file operations and the `help all` hint |
| `echo TEXT` | Print the bytes after the first separating space. Bare `echo` prints an empty line. An unquoted `>` or `>>` redirects the line to a file. See the [file commands](../IMPLEMENTATION.md#slurbos). |
| `mem` | Report the actual arena size in KiB, initially `arena 4096 KiB` |
| `hello` | Invoke `Hello.Main` once. It prints `Hello, world!` with one LF and returns 0. Resume the loop with a fresh prompt. |
| `halt` | Print `halted` and stop. Ignore later input. |
| Unknown nonempty command | Print `unknown command` and continue |

Commands are case-sensitive. A blank line produces another prompt. Backspace and delete remove one byte if present. Limit the line to 127 printable ASCII bytes. On overflow discard through the next newline, print `line too long` once and accept the next command. Ignore other control bytes. In scripted mode EOF before `halt` means the test input was incomplete. Treat it as a failure instead of waiting forever.

**Exit test.** The reference session runs `hello` twice with other commands between calls. Exercise blank lines, backspace at column zero, CRLF, exact capacity, one byte over capacity and bytes after halt. Complete sessions exit with status 0 on the hosts. Empty input or EOF before halt must fail with a nonzero status. K02 supplies a runner with a five-second timeout per scripted host session.

## K01 · Reach a callable SlurbOS kernel entry

**Dependencies.** K00 and the callable subset of [language milestone M03](../language/docs/roadmap.md). Keep this path independent of self-hosting.

1. Add named functions, scalar parameters, calls, loops and bounded byte operations. Start with integer operations for reading and writing one byte. A fixed buffer and read-only literal bytes are sufficient for commands. Exercise each primitive in a small compiler fixture before the shell uses it.
2. Define a synchronous `KernelMain` and a platform call table with explicit integer widths, failure codes, ownership and bounds. Use a single internal x86-64 convention with adapters at native entries. Keep the seed program's existing `Main` and error behavior intact.
3. Add a distinct freestanding profile. Disable red-zone use and implicit runtime dependencies. Define stack alignment, preserved registers and a terminal error path. Record the profile, platform imports, layouts and signatures in `.slmeta`. Reject a missing or mismatched adapter before emitting an image.
4. Compile a Slurb probe that writes a marker, checks the first and last arena bytes and returns. Link that source once per host with a test adapter. Disassemble the entry and verify saved registers, call alignment, reachable data and error returns.
5. Add a synchronous `Print` for read-only string literals. Pass the literal address and byte count to a Slurb function that writes through the console adapter. Emit only the supplied bytes. The newline belongs to the program. No heap allocation or host console import is needed in the program.
6. Compile the unmodified [Hello module](../programs/hello.slurb) into its own object for each target. Export a module-qualified entry distinct from kernel startup. Check its `.slmeta` contract at static link time. Bind the shell command `hello` to that entry. A return from `Main` returns control to the caller without exiting the host or halting the guest. The MVP runs this trusted program in the kernel address space. K08 introduces isolation.

**Exit test.** Both probes print the same marker and return success. An offset equal to the arena size fails without writing. A wrong ABI or parameter width fails the link with the offending symbol. Call the Hello entry twice against a capture console. Require two zero statuses and exactly two greeting lines. Omitting the program object must fail the link. The original seed suite continues to pass.

## K02 · Run the shell in userland

1. Implement the core loop and test against byte arrays before connecting a terminal. Keep mutable state in the arena and reset it for each run.
2. Build one native executable per host. Use Linux terminal controls and Windows console modes for interactive input. Support pipes without requiring a console. Save the original terminal state before changes and restore it on every controlled exit.
3. Write a runner that launches each executable, feeds the fixture, captures stdout, stderr and status, enforces a timeout and reports the first differing byte and line. Test short reads, failed writes, closed input, zeroed memory and invalid boot records.
4. Run interactive smoke tests for editing, scrolling, an unknown command and halt. Redirected runs must remain deterministic. Capture the same transcript twice in new processes.
5. Relink with a test copy of the Hello module that prints a different line. Keep the shell object unchanged. Only the two greetings in the session should change. This catches a hard-coded response in the shell or its adapters.

**Exit test.** Linux and Windows each pass the complete K00 corpus as an ordinary user. The reference run exits with status 0 and empty stderr. A failed device operation exits nonzero with a phase diagnostic. No host terminal settings leak. Publish the commands, binaries' hashes and captured transcripts.

## K03 · Boot through UEFI in VMware and VirtualBox

**Dependencies.** K01. Develop the loader in parallel with the hosted shell. Start with the same probe used by K01.

1. Build a relocatable PE32+ x64 EFI application with a small assembly entry and the freestanding Slurb object. Package it as `EFI/BOOT/BOOTX64.EFI` inside a FAT EFI boot image on a UEFI-bootable ISO. Use an EFI El Torito entry. Inspect the machine type, subsystem, relocations, entry address, metadata and absence of host imports before launching the VM. [UEFI removable media boot behavior](https://uefi.org/sites/default/files/resources/UEFI_Spec_2_10_Aug29.pdf#page=170)
2. Create one disposable VM per hypervisor with one virtual CPU, 256 MiB RAM, x64 UEFI firmware, Secure Boot off for the unsigned development image, no hard disk or network, and the same ISO attached at power-on. Record the product build, virtual hardware version and device settings. Confirm keyboard, graphics mode and serial behavior on each configuration.
   - In VMware Workstation, select UEFI firmware and attach the ISO as a virtual optical drive. Capture the first serial port to a fresh log.
   - In VirtualBox, select EFI64, a PS/2 keyboard and a virtual optical drive. Configure COM1 for raw file output to a separate log. See the [VirtualBox firmware and input options](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/vboxmanage.html) and [serial port settings](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/working-with-vms.html).
3. Capture the graphics frame address, size, pixel format and scan-line stride. Reject unsupported layouts. Reserve the image, kernel stack, arena, memory-map buffer and boot record. Initialize a bounded serial logger before the last firmware calls.
4. Obtain the current memory map and key immediately before `ExitBootServices`. Make no intervening allocations or console calls. On a stale key, refresh the map and retry using the reserved buffer with a bounded retry count. After successful exit, never invoke boot services or firmware text I/O. Exercise a stale-key retry with a fake firmware adapter. [UEFI boot service handoff](https://uefi.org/sites/default/files/resources/UEFI_Spec_2_10_Aug29.pdf#page=282)
5. Disable interrupts, switch to the reserved stack, keep required mappings valid and install minimal descriptor and fault tables. Keep firmware-owned and reserved ranges out of the allocator. Enter `KernelMain`. Emit separate early-loader and post-handoff markers so a failed boot identifies the last completed phase.

**Exit test.** Perform two cold boots per hypervisor using the same image. Each serial log must contain the post-handoff marker written by Slurb. The arena probe passes and the guest halts without a firmware return or reset. A malformed boot record must reach the fatal path. Save the ISO hash, link map, both VM configurations and all four logs.

## K04 · Release the kernel MVP

- Integrate the K02 shell and Hello object into the K03 image. Render a bitmap font in the framebuffer, including newline, backspace, wrapping and scrolling. Handle keyboard make and break events and drain the controller on missed interrupts. Verify key translation in both guests.
- Cold boot the final ISO in each hypervisor. Separate the early boot diagnostics from the shell transcript beginning at `SlurbOS kernel`. Mirror output to serial. Type the reference commands using each VM's keyboard. Confirm both `hello` invocations print the greeting on screen and return to a working prompt. Compare each captured session with the reference transcript used on both hosts.
- Repeat with a long line, unknown command, backspace and enough output to scroll. After `halt`, observe a stable final screen, no new prompt, no reboot and no further accepted input. The VM may remain powered on.
- Rebuild from a fresh checkout. Publish the image recipe, both VM configurations, hashes, logs, exact test commands and known hardware limits. Repeat the hosted suite against the same source revision.

**Release gate.** All four environments must match the reference transcript. Require independent VMware Workstation and VirtualBox evidence of firmware exit, visible output and interactive input with the same final ISO hash. A missing run keeps K04 open.

## After the MVP

The [implementation report](../IMPLEMENTATION.md) and [test recipes](tests/README.md) cover K05–K12 on the supported VM profile. The tables retain the acceptance criteria. K07 and K08 enable the [first user sessions and disk-based programs](../ROADMAP.md#command-line-userland). K09 supplies the channel for [graphical clients and system services](../desktop/roadmap.md).

| Milestone | Work | Required evidence |
| --- | --- | --- |
| K05 | Page allocator and kernel-owned mappings | Exhaust and recycle a bounded pool, reject double frees and protect all reserved ranges |
| K06 | Interrupts, monotonic clock and timed waits | Replay deterministic event sequences on both hosts and verify wakeups and interrupt handling in the guest |
| K07 | Block devices and a small filesystem | Run the same read/write and recovery cases against a memory-backed disk and a disposable VM disk |
| K08 | Address-space isolation, system calls and the first isolated user program | Run the same Hello source in a separate address space, contain a fault in a second test program and return to a responsive shell |

K05 establishes page accounting, K06 supplies event timing, K07 provides storage and K08 introduces process boundaries. Plan for stable object identity at K07 and explicit rights on handles at K08. Run the isolated Hello program with a console handle and private memory. Prove it cannot read an unrelated file or another process's memory. The [desktop roadmap](../desktop/roadmap.md) builds on these mechanisms. The application manager, policy UI and selection of library providers belong outside the kernel.

The [architecture notes](architecture.md) describe the post-K08 work. The [service tests](tests/services.slurb) check interrupted writes and copies. The [receipt tests](tests/receipts.slurb) check recovery for independent clients. The [guest sessions](tests/boot.py) record process isolation, request tracing, queue placement, thread identity, disk completion and the effect of adding CPUs.

| Milestone | Work | Required evidence |
| --- | --- | --- |
| K09 | Bounded interprocess communication and one isolated service | Compare direct and isolated calls under load, kill the service mid-request and reclaim its resources without duplicating a write |
| K10 | CPU, memory and I/O accounting, tracing and wait diagnostics | Explain a stalled operation across processes, bound trace overhead and show background progress during foreground work |
| K11 | Recovery of a service with persistent state | Interrupt a replacement at each commit step, reopen a consistent state and return an explicit outcome to every waiting client |
| K12 | Multiple CPUs and queue placement | Compare single-core and multicore workloads and verify Slurb continuations always return to their owning thread |

Revisit concurrency and library reuse after the relevant [compiler and runtime milestones](../language/docs/roadmap.md) pass. Keep privileged operations behind the platform boundary as the kernel grows.
