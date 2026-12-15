# SlurbOS verification on 14 December 2026

The [test recipes](../../../README.md) reproduce the hosted runs and boot sessions. The compiler source had SHA-256 `338b3148432836150b99ed6f4d937f8c99b03bca24c565c1471ea62909c337c8`. The two host linkers produced distinct UEFI images. Each hypervisor booted both images.

| Build | SHA-256 of SlurbOS.iso |
| --- | --- |
| Linux x86-64 | `4455de42e2a58364540a74672945a945dae7560c72fd27e0c71a71c4f5ab4e0d` |
| Windows x86-64 | `3221dec64f4d24a2b8bb04cd91cfeffac314b3d3e59c6284c57a3c213d2141d1` |

## Reference sessions

The [Linux](linux.log) and [Windows](windows.log) executables ran the [same input](../../../shell.in) twice apiece. Both exited with status zero, empty stderr and exactly the [591 expected bytes](../../../shell.out). The guest log links below begin at the loader banner and include the successful firmware exit. Each test sent a further command after halt. The reference and extended screens matched byte for byte across the two hypervisors and both builds.

| Build | Hypervisor | Cold boot 1 | Cold boot 2 | Editing, overflow and scrolling |
| --- | --- | --- | --- | --- |
| Linux | VMware | [Serial](vmware-1.log) | [Serial](vmware-2.log) | [Serial](vmware-extra.log) |
| Linux | VirtualBox | [Serial](virtualbox-1.log) | [Serial](virtualbox-2.log) | [Serial](virtualbox-extra.log) |
| Windows | VMware | [Serial](win-vmware-1.log) | [Serial](win-vmware-2.log) | [Serial](win-vmware-extra.log) |
| Windows | VirtualBox | [Serial](win-virtualbox-1.log) | [Serial](win-virtualbox-2.log) | [Serial](win-virtualbox-extra.log) |

[Reference screen](reference.png) · [Scrolled screen](scroll.png) · [Linux EFI link map](BOOTX64.map) · [Windows EFI link map](win-BOOTX64.map) · [Capture hashes](captures.sha256)

The [VMware configuration](../../../../image/SlurbOS.vmx) used Workstation 26.0.1 build 25688693, virtual hardware 20, UEFI, a PS/2 keyboard, an IDE optical drive, COM1 and no network. Both diskless configurations used one CPU and 256 MiB of RAM. The [VirtualBox runner](../../../virtualbox_linux.py) used Ubuntu VirtualBox 7.2.6 r172322 with EFI64, VMSVGA and 16 MiB VRAM. The VirtualBox interpreter ran in a disposable Linux 7.0.0-14 guest under QEMU/KVM. The link maps omit local checkout prefixes. Under load, the interpreter was still in EFI initialization at the initial 300-second deadline. The completed runs used `--boot-timeout 720` for startup. The prompt, transcript, image and halt checks stayed the same.

## VMware storage and scheduling

The [runner](../../../boot.py) created a new marked disk for each pair of boots. The first boot built a Slurb program, checked that the compiler located both declarations of a duplicate local and that two failed builds left the saved executable runnable, rebuilt the compiler from source, and compared two files after a queued copy. The second boot reran the saved program, verified the surviving bytes and recovered the ledger. The free-page count returned to its initial value within each boot. The timings are observations in PIT ticks on this machine.

| Build | CPUs | RAM | Disk | Digest on one CPU and all CPUs, first boot | IDE interrupts / fallback checks / timeouts | Serial logs |
| --- | ---: | ---: | --- | --- | --- | --- |
| Windows | 1 | 256 MiB | 64 MiB v4 | 36 ticks on one CPU | 14 / 0 / 0 | [First](vmware-1cpu-1.log) · [Reboot](vmware-1cpu-2.log) |
| Linux | 2 | 256 MiB | 16 MiB v3 | 53 and 28 ticks | 14 / 0 / 0 | [First](vmware-2cpu-1.log) · [Reboot](vmware-2cpu-2.log) |
| Windows | 4 | 1 GiB | 128 MiB v4 | 67 and 14 ticks | 14 / 0 / 0 | [First](vmware-4cpu-1.log) · [Reboot](vmware-4cpu-2.log) |
| Linux | 8 | 5 GiB | 256 MiB v4 | 56 and 17 ticks | 14 / 1 / 0 | [First](vmware-8cpu-1.log) · [Reboot](vmware-8cpu-2.log) |

The driver can check status on a timer tick if the interrupt has yet to arrive. The 16 workers issued 64 requests and completed 256 resumes with identity and accounting checks. Both images built and ran [tickets.slurb](../../../tickets.slurb) in the guest. Its six external file requests finished without errors. One test races cancellation against completion and accepts either a cancelled request or the actual byte count.

The supervisor interrupted a batch at four commit steps. After reboot the new balance was 1,167. Repeating `deposit 37 1 1` returned the original receipt of 602 without increasing the current balance. Reusing request 1 with a changed amount failed.

The [paging run](paging.log) resized a separate 4,096-slot extent, checked different ciphertext for equal pages in different slots and verified the unused tail. The [second boot](invalid-marker.log) rejected the damaged extent descriptor. The SHA-256 of the entire flat disk was unchanged across that boot.

## Long hosted sessions

The [endurance workload](../../../endurance.py) ran with `--rounds 1024` on both hosts. Each run checked 51,308 commands, 8,192 receipts, 65,536 reads in groups of 64 and 262,144 thread resumes. Both hosts produced the same [transcript digest](endurance.log) for all 2,047,611 bytes. Free pages returned to 65,520 after each round. Deposits stopped at 2,147,483,647 and retries still returned each client's last receipt.

## Scope

These results apply to the tested x86-64 virtual devices. They do not establish physical power-loss durability, hardware-accelerated VirtualBox execution or persistence on VirtualBox. The boot processor handles kernel policy and system calls. Up to seven other processors run user processes and digest batches. The [implementation report](../../../../../IMPLEMENTATION.md) records the controller, memory and service limits.
