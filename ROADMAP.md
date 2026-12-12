# Project roadmap

Build a native Zlang toolchain and use it to develop an operating system from scratch. The immediate OS release is a single-core kernel that accepts shell commands after firmware handoff in VMware. Running the same shell as a process on Linux and Windows gives developers a quick test cycle between VM boots.

The [language roadmap](language/docs/roadmap.md) owns the M milestones. The [kernel development plan](kernel/roadmap.md) owns the K milestones. Each has its own acceptance tests. Completing the entire language and library is unnecessary for the first kernel.

## Delivery order

| Stage | Dependencies | Deliverable and exit test |
| --- | --- | --- |
| M00–M02 · Bootstrap | Local assembler and linker | Compile the sample from source, inspect its typed objects and observe exit 37 on both hosts. The local seed works. Linux release automation remains open. |
| K00 · Shell contract | None | Freeze the input and output fixtures, host isolation rules and boot evidence. The first transcript is in the tree. |
| M03 + K01 · Callable kernel subset | M02, K00 | Add named functions, loops, byte access and a checked platform entry. An identical Zlang probe must call the correct adapter on both hosts. |
| K02 · Hosted shell | K01 | Build a Linux process and a Windows process from the same kernel sources. Both pass the scripted and interactive console tests. |
| K03 · Firmware handoff | K01 | Produce an x86-64 UEFI image. A cold VMware boot must reach a Zlang marker after exiting boot services. Work can overlap K02. |
| K04 · Kernel MVP | K02, K03 | Drive the VM shell, compare its transcript with both hosted runs and verify a clean halt. Publish the image recipe and observed evidence. |
| M04–M08 · Self-hosted language | M03 | Complete ownership checks, typed failures, module validation, self-hosting and inferred suspension on Linux. Stages 2 and 3 must agree on the corpus. |
| M09–M16 · Standard distribution | M08 | Release the modular Linux libraries against application workloads. Keep host dependencies out of the kernel entry and device layer. |
| K05 and later · Operating system | K04 | Introduce memory management, interrupts, storage and isolated programs in independently testable increments. |

## Working rules

- Keep the seed small and synchronous. Implement only the additional subset needed for the next compiler or kernel test. Move compiler development into Zlang as soon as the subset can express it.
- Keep the shell, command parsing, memory policy and kernel logic in Zlang. Limit architecture-specific assembly to bootstrap, entry, context and hardware operations that Zlang cannot express yet.
- Develop the language and standard library on Linux x86-64. Run hosted kernel acceptance on both Linux and Windows. Run the VM gate on VMware and retain the exact VM configuration and image hash.
- Give each target an explicit ABI and metadata identity. Fail a build that binds an incompatible platform implementation. Check the freestanding image for accidental references to either host.
- Keep evidence for successful and failed cases with each milestone. A passing hosted run gives no evidence of a firmware handoff. A boot banner alone gives no evidence of a working shell.

## First development cycle

Start with the [K00 fixtures and K01 compiler work](kernel/roadmap.md). In parallel, make the M02 Linux build repeatable in a clean checkout. After the first callable kernel probe, split work between hosted devices and the UEFI loader. Rejoin at K04 with the same shell tests.
