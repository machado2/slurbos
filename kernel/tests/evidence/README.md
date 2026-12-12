# SlurbOS smoke tests · 12 December 2026

The [input](../shell.in) ran to completion on all four targets. All four produced the same 187 bytes from `SlurbOS kernel` through the newline after `halted`. Both native processes returned 0 with empty stderr. Both guests wrote `ExitBootServices OK` before the first Slurb output. VirtualBox also emitted firmware terminal control sequences before the loader marker. The raw logs retain those bytes.

| Target | Reference session | Additional checks |
| --- | --- | --- |
| Windows x64 | [stdout](windows.log) | Private Windows console, input records, screen buffer, original mode restored |
| Ubuntu 26.04 x86-64 under WSL2 | [stdout](linux.log) | Linux pseudo-terminal, echo disabled, original termios restored |
| VMware Workstation 26.0.1 build 25688693 | [cold boot 1](vmware-1.log), [cold boot 2](vmware-2.log) | [Editing, overflow and scrolling](vmware-extra.log) |
| VirtualBox 7.2.6 Ubuntu r172322 | [cold boot 1](virtualbox-1.log), [cold boot 2](virtualbox-2.log) | [Editing, overflow and scrolling](virtualbox-extra.log) |

Both VMs received keyboard events. A further `hello` after `halt` produced no output. The extended test corrected a typo with backspace, entered 128 characters, tried an unknown command, scrolled through 16 echo commands and ran Hello again. Both hypervisors produced identical PNG bytes for the same final state. One copy of each screen is retained.

[Reference screen](shell.png) · [Scrolled screen](scroll.png)

## Environment and replay

The host runs used `python build.py --test` on Windows and `python3 build.py --test` on Linux, including a separate source-tree copy without build outputs. NASM 3.01 was used on both. Both hosts produced the same stage 2 and stage 3 compiler assembly. Only the Windows-built ISO was used for the six guest boots. GNU ld 2.46 on Linux and MinGW ld 2.47 on Windows recorded different linker versions and PE checksums. Those were the only differences in the two EFI executables.

| Artifact | SHA-256 |
| --- | --- |
| Windows-built SlurbOS.iso used in both VMs | `5e5609480e37319a7580a4a169ff9c5b65c5e6b57c19bd4bba16144aa51f55ca` |
| Windows slurbos.exe | `c34b021927903dfd2ad03ab5452566d3be1bb134f1188c08f4fcec680c2e0b96` |
| Linux slurbos | `deb21921ab982adec4d942235d34d4c183bf1e5a418b078bd8f7fd4f4dc42133` |
| Stage 3 compiler NASM on both hosts | `75deba8382031fc42c043b703397d98e884e633658fabb572edeaa37dc8ec9ee` |
| Reference shell bytes | `f602f13fb6ce975546ad05af7961dc8e9e7abf7d96041742880d473f7e50b945` |

Workstation used [virtual hardware 20](../../image/SlurbOS.vmx) with vmrun and vmcli. Run `python kernel/tests/boot.py vmware` twice and once with `--extra`.

VirtualBox ran headless inside a disposable Linux 7.0.0-14 VM under QEMU/KVM in WSL2. The first attempt at nested CPU virtualization failed before booting the ISO. Successful runs used VirtualBox's own interpreter, EFI64, a PS/2 keyboard, VMSVGA with 16 MiB video RAM, IDE DVD and COM1 file output. The two reference runs used VBoxManage to create the VM. The extended run registered [SlurbOS.vbox](../../image/SlurbOS.vbox) and selected the interpreter. Both VM types had one CPU, 256 MiB RAM, Secure Boot off, no network and no hard disk. No VirtualBox driver was installed on the Windows host.

For a local repeat use `python3 kernel/tests/boot.py virtualbox --interpreter` twice and then add `--extra`. This runner issues the equivalent VBoxManage commands. The recorded VirtualBox runs used a shell inside the disposable environment to invoke VBoxManage, send keyboard events, take a screenshot and export COM1. Hardware-accelerated VirtualBox remains unverified.

The tests cover actual firmware handoff. They do not force a stale memory-map key or every CPU fault. See the [MVP guide](../../MVP.md) for the boundaries of the implementation.
