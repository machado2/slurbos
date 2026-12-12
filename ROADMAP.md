# Slurb and SlurbOS roadmap

Build a native Slurb toolchain and use it to develop SlurbOS from scratch. The immediate OS release is a single-core kernel whose shell runs [Hello World](programs/hello.slurb) and returns to the prompt. Test it in ordinary Windows and Linux processes during development and boot a single x86-64 UEFI image in both VMware Workstation and VirtualBox.

The [language roadmap](language/docs/roadmap.md) owns the M milestones. The [kernel development plan](kernel/roadmap.md) owns the K milestones. The [desktop roadmap](desktop/roadmap.md) groups the proposed D milestones. Each has its own acceptance tests. The first kernel depends on a small synchronous subset of Slurb.

## Delivery order

| Stage | Dependencies | Deliverable and exit test |
| --- | --- | --- |
| M00–M02 · Bootstrap | Local assembler and linker | Compile the sample from source, inspect its typed objects and observe exit 37 on both hosts. The local seed works. Linux release automation remains open. |
| K00 · Shell contract | None | Specify the program entry, input bytes, expected transcript, host isolation and boot evidence. The reference session invokes `hello` twice. |
| M03 + K01 · Callable kernel subset | M02, K00 | Add functions, loops, byte access, literal output and a checked platform entry. Compile the standalone Hello module and test it with a capture console. |
| K02 · Hosted shell | K01 | Build a Linux process and a Windows process from the same sources. Run the linked `hello` command and compare both sessions with the fixture. |
| K03 · Firmware handoff | K01 | Boot the same UEFI image in VMware Workstation and VirtualBox. Each guest must reach a Slurb marker after exiting boot services. Work can overlap K02. |
| K04 · Kernel MVP | K02, K03 | Run `hello` from the keyboard in both guests, verify return to the prompt, compare all four transcripts and halt. Publish the image recipe and observed evidence. |
| M04–M08 · Self-hosted language | M03 | Complete ownership checks, typed failures, module validation, self-hosting and inferred suspension on Linux. Stages 2 and 3 must agree on the corpus. |
| M09–M16 · Standard distribution | M08 | Release the modular Linux libraries against application workloads. Keep host dependencies out of the kernel entry and device layer. |
| K05–K08 · Process isolation | K04 | Introduce memory management, interrupts, storage, explicit resource handles and isolated programs in independently testable increments. |
| K09 and later · Services and scaling | K08 | Evaluate [service boundaries and failure recovery](kernel/architecture.md) against direct calls. Measure scheduling and I/O under contention. |
| D01–D05 · Desktop | K05–K08 in stages | Verify [local grants](desktop/permissions.md), offline launch, private libraries, data isolation, recovery and desktop responsiveness. |

## Working rules

- Keep the seed small and synchronous. Implement only the additional subset needed for the next compiler or kernel test. Move compiler development into Slurb as soon as the subset can express it.
- Keep the shell, command parsing, memory policy and kernel logic in Slurb. Limit architecture-specific assembly to bootstrap, entry, context and hardware operations that Slurb cannot express yet.
- Develop the language and standard library on Linux x86-64. Run hosted kernel acceptance on Linux and Windows. Keep separate VMware and VirtualBox boot logs and settings with the common ISO hash.
- Give each target an explicit ABI and metadata identity. Fail a build that binds an incompatible platform implementation. Check the freestanding image for accidental references to either host.
- Keep evidence for successful and failed cases with each milestone. A passing hosted run gives no evidence of a firmware handoff. A boot banner alone gives no evidence of a working shell.

## First development cycle

Start with the [K00 fixtures and K01 compiler work](kernel/roadmap.md). In parallel, make the M02 Linux build repeatable in a clean checkout. After the first callable kernel probe, split work between hosted devices and the UEFI loader. Rejoin at K04 with the same shell tests.
