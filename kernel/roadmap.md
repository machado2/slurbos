# Kernel MVP development plan

## Release goal

Boot an x86-64 guest in VMware Workstation, leave firmware boot services, enter Zlang on a kernel-owned stack and accept commands from a keyboard. Run the same Zlang shell and core in ordinary Linux and Windows processes with emulated devices. The three builds must agree on the [reference session](tests/shell.in) and [transcript](tests/shell.out).

**Status** — Design and fixtures only. The current [assembly compiler](../compiler/bootstrap/README.md) can return an integer from `Main`. It cannot call device functions or run a shell. K01 extends that subset. The first release requires no asynchronous scheduler, filesystem, persistent storage, networking, user processes, dynamic loader or hosted standard library.

## Architecture

The kernel owns the command loop, input editing, parsing, output formatting, memory policy, error handling and halt decision. A small platform interface supplies storage, input bytes, output bytes and final machine actions. Select exactly one adapter at link time. No host-specific branch belongs in the shell.

| Planned path | Responsibility |
| --- | --- |
| `kernel/core/` | Zlang entry, bounded memory arena, byte processing, shell and fatal diagnostics |
| `kernel/platform/linux/` | Native process entry, Linux terminal and redirected streams, anonymous memory, exit |
| `kernel/platform/windows/` | Native process entry, Windows console and redirected handles, virtual memory, exit |
| `kernel/platform/x86_64/` | UEFI entry, stack, CPU setup, fault handlers, framebuffer, keyboard, diagnostic serial output and halt |
| `kernel/image/` | Reproducible firmware image, boot media recipe, link map and artifact checks |
| [`kernel/tests/`](tests/) | Shared transcripts, platform contract cases and later recorded boot evidence |

The host CPU executes the kernel's x86-64 instructions directly. Hosted adapters model only the machine services the core uses. Do not run firmware, touch physical memory, issue port I/O or install kernel drivers in either host process. Keep platform access outside ordinary Zlang modules. The initial profile has one CPU, a reserved 4 MiB arena, blocking byte input, byte output and halt. Add a controllable clock, interrupt queue or memory-backed disk when the core first depends on that device.

### Platform contract

| Operation | Common behavior | Hosted implementation | VMware implementation |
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
| `help` | Print `help echo mem halt` |
| `echo TEXT` | Print the bytes after the first separating space. Bare `echo` prints an empty line. |
| `mem` | Report the actual arena size in KiB, initially `arena 4096 KiB` |
| `halt` | Print `halted` and stop. Ignore later input. |
| Any other nonempty command | Print `unknown command` and continue |

Commands are case-sensitive. A blank line produces another prompt. Backspace and delete remove one byte if present. Limit the line to 127 printable ASCII bytes. On overflow discard through the next newline, print `line too long` once and accept the next command. Ignore other control bytes. In scripted mode EOF before `halt` means the test input was incomplete. Treat it as a failure instead of waiting forever.

**Exit test.** Freeze the positive fixture and add cases for empty input, unknown commands followed by a valid command, backspace at column zero, CRLF, exact capacity, one byte over capacity and bytes following halt. Specify per-case exit status and a timeout for a hung adapter. The reference session is already present. K02 supplies the executable runner.

## K01 · Reach a callable Zlang kernel entry

**Dependencies.** K00 and the callable subset of [language milestone M03](../language/docs/roadmap.md). Keep this path independent of self-hosting.

1. Add named functions, scalar parameters, calls, loops and bounded byte operations. Start with integer operations for reading and writing one byte. A fixed buffer and read-only literal bytes are sufficient for commands. Exercise each primitive in a small compiler fixture before the shell uses it.
2. Define a synchronous `KernelMain` and a platform call table with explicit integer widths, failure codes, ownership and bounds. Use a single internal x86-64 convention with adapters at native entries. Keep the seed program's existing `Main` and error behavior intact.
3. Add a distinct freestanding profile. Disable red-zone use and implicit runtime dependencies. Define stack alignment, preserved registers and a terminal error path. Record the profile, platform imports, layouts and signatures in `.zmeta`. Reject a missing or mismatched adapter before emitting an image.
4. Compile a Zlang probe that writes a marker, checks the first and last arena bytes and returns. Link that source once per host with a test adapter. Disassemble the entry and verify saved registers, call alignment, reachable data and error returns.

**Exit test.** Both processes print the same marker and return success. An offset equal to the arena size fails without writing. A wrong ABI or parameter width fails the link with the offending symbol. The original seed suite continues to pass.

## K02 · Run the shell in userland

1. Implement the core loop and test against byte arrays before connecting a terminal. Keep mutable state in the arena and reset it for each run.
2. Build one native executable per host. Use Linux terminal controls and Windows console modes for interactive input. Support pipes without requiring a console. Save the original terminal state before changes and restore it on every controlled exit.
3. Write a runner that launches each executable, feeds the fixture, captures stdout, stderr and status, enforces a timeout and reports the first differing byte and line. Test short reads, failed writes, closed input, zeroed memory and invalid boot records.
4. Run interactive smoke tests for editing, scrolling, an unknown command and halt. Redirected runs must remain deterministic. Capture the same transcript twice in new processes.

**Exit test.** Linux and Windows each pass the complete K00 corpus as an ordinary user. The reference run exits with status 0 and empty stderr. A failed device operation exits nonzero with a phase diagnostic. No host terminal settings leak. Publish the commands, binaries' hashes and captured transcripts.

## K03 · Boot through UEFI in VMware

**Dependencies.** K01. Develop the loader in parallel with the hosted shell. Start with the same probe used by K01.

1. Build a relocatable PE32+ x64 EFI application with a small assembly entry and the freestanding Zlang object. Package it as `EFI/BOOT/BOOTX64.EFI` inside a FAT EFI boot image on a UEFI-bootable ISO. Use an EFI El Torito entry. Inspect the machine type, subsystem, relocations, entry address, metadata and absence of host imports before launching the VM. [UEFI removable media boot behavior](https://uefi.org/sites/default/files/resources/UEFI_Spec_2_10_Aug29.pdf#page=170)
2. Create a disposable VMware Workstation VM with one virtual CPU, 256 MiB RAM, UEFI firmware, Secure Boot off for the unsigned development image, no disk or network, and the ISO attached at power-on. Configure a virtual serial port for log capture. Record the product build, virtual hardware version and device settings. Confirm keyboard, graphics mode and serial behavior on that configuration.
3. Capture the graphics frame address, size, pixel format and scan-line stride. Reject unsupported layouts. Reserve the image, kernel stack, arena, memory-map buffer and boot record. Initialize a bounded serial logger before the last firmware calls.
4. Obtain the current memory map and key immediately before `ExitBootServices`. Make no intervening allocations or console calls. On a stale key, refresh the map and retry using the reserved buffer with a bounded retry count. After successful exit, never invoke boot services or firmware text I/O. Exercise a stale-key retry with a fake firmware adapter. [UEFI boot service handoff](https://uefi.org/sites/default/files/resources/UEFI_Spec_2_10_Aug29.pdf#page=282)
5. Disable interrupts, switch to the reserved stack, keep required mappings valid and install minimal descriptor and fault tables. Keep firmware-owned and reserved ranges out of the allocator. Enter `KernelMain`. Emit separate early-loader and post-handoff markers so a failed boot identifies the last completed phase.

**Exit test.** On two cold boots of the same image the serial log contains the post-handoff marker written by Zlang, the arena probe passes and the guest halts without a firmware return or reset. A malformed boot record must reach the fatal path. Save the ISO hash, link map, VM configuration and both logs.

## K04 · Release the kernel MVP

- Integrate K02 with the K03 image. Render a small bitmap font in the selected framebuffer, including newline, backspace, wrapping and scrolling. Poll the VM keyboard and handle make and break events. Verify key translation on the actual VM configuration.
- Send early boot diagnostics to a separate log phase. Start the shell transcript at `Zlang kernel`. Mirror output to serial and drive the shell from the VM keyboard. Feed the reference input and compare the captured shell bytes with the same golden output used on both hosts.
- Repeat with a long line, unknown command, backspace and enough output to scroll. After `halt`, observe a stable final screen, no new prompt, no reboot and no further accepted input. Guest halt does not imply that VMware powers off the VM.
- Rebuild from a fresh checkout. Publish the image recipe, VM settings, hashes, logs, exact test commands and known hardware limits. Repeat the hosted suite against the same source revision.

**Release gate.** All three targets must match the reference transcript. Only an observed VMware boot past firmware exit and interactive keyboard input count toward VM acceptance. Hosted runs cannot close this milestone on their own.

## After the MVP

| Milestone | Work | Required evidence |
| --- | --- | --- |
| K05 | Page allocator and kernel-owned mappings | Exhaust and recycle a bounded pool, reject double frees and protect all reserved ranges |
| K06 | Interrupts, monotonic clock and timed waits | Replay deterministic event sequences on both hosts and verify wakeups and interrupt handling in the guest |
| K07 | Block devices and a small filesystem | Run the same read/write and recovery cases against a memory-backed disk and a disposable VM disk |
| K08 | Address-space isolation, system calls and a first user program | Launch a separately compiled Zlang program, contain an invalid access and return to a responsive shell |

Revisit concurrency and library reuse after the relevant [compiler and runtime milestones](../language/docs/roadmap.md) pass. Keep privileged operations behind the platform boundary as the kernel grows.
