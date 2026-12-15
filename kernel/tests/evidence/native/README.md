# Native development profile

The [compiler and kernel qualification runs](qualified/README.md) cover the current reference and scrolling sessions, two boot images, disposable IDE disks, paging, interrupt handling and service recovery. The [compiler evidence](../../../../compiler/tests/evidence/README.md) records the separate build and conformance checks. Older measurements below retain the image hashes from their original runs.

## 14 December 2026

The Windows-built ISO at `0316602` had SHA-256 `23e1073df02f82f2421a20dae4dd49d6e6e7d6ffa02be9207ed342a09b26d127`. It passed the following VMware sessions. In an earlier run, both boots passed the memory checks and the reboot then exceeded the scheduler limit by one tick (31 with a limit of 30). The two-boot test was repeated on fresh media with the threshold unchanged.

| Guest | Result |
| --- | --- |
| [256 MiB, diskless](vmware-paging-ram.log) | A compressed page was restored, no swap was used, private file changes left the original intact and the compiler rebuilt itself. |
| [256 MiB, paging disk](vmware-paging-swap.log) | The filesystem stayed in RAM. The test recorded four encrypted writes and three restores, released all backing and checked the ciphertext on disk. Reproduce with `python kernel/tests/boot.py vmware --swap-only`. |
| [Invalid extent marker](vmware-paging-marker.log) | With the start-sector complement corrupted, swap stayed disabled. The whole virtual disk matched its pre-boot SHA-256. |
| [5 GiB, eight CPUs](vmware-paging-1.log) and [reboot](vmware-paging-2.log) | Both boots recovered their starting free frame counts. The second boot loaded files and executables saved during the first. Reproduce with `python kernel/tests/boot.py vmware --disk --smp 8 --memory 5120 --disk-mib 256`. |

Windows and Linux passed the kernel suite and all 82 focused compiler regressions. Hosted tests exercised corruption rejection, a page-table metadata boundary, all 256 cold slots and reuse after saturation, and restore with no spare commitment capacity.

The Windows-built memory management ISO at `f980d51` had SHA-256 `23f1a27d7f225ec770bff1c127ebdb6dd10d4c3df875718cce7a1486292e0255`. In the [256 MiB VMware session](vmware-memory-small.log), two runs of `memcheck` returned all 42,002 free frames. A separate service stayed responsive during the second run. With 5 GiB, eight CPUs and a 256 MiB scratch disk, the [first boot](vmware-memory-1.log) ran the memory tests, compiled a program using the new calls and rebuilt the compiler. The [second boot](vmware-memory-2.log) repeated the memory checks and verified persistent files and executables. Reproduce the two boots with `python kernel/tests/boot.py vmware --disk --smp 8 --memory 5120 --disk-mib 256`.

The hosted kernel tests on Windows and Linux each ran `memcheck` 200 times alongside a resident service. Both returned to 65,520 free frames after the service stopped, with zero resident frames, pending commitments, shared blocks or retained cache pages. Both hosts passed all 82 focused regressions.

The [file shell session](vmware-files.log) used the Windows-built ISO with SHA-256 `b460cc1cadca126f771440900a167bd6c0a4b35bf8c852c67266c58d2cf28fec`. Windows, Linux and a diskless VMware guest matched the expanded 591-byte [reference transcript](../../shell.out). The test creates a directory and file, redirects and appends two lines, checks their contents, rejects removal of the nonempty directory and removes both entries. The results below predate this shell change.

Two Linux source-only builds in separate temporary directories produced [matching SHA-256 digests](linux-clean.sha256) for the seed sample object, stage-three compiler object, hosted kernel and ISO. Reproduce the comparison with `python3 compiler/tests/clean.py`. Windows and Linux generated identical compiler assembly at stages two and three. Both hosts passed 206 conformance fixtures and 82 focused regressions. The new tests cover borrowed results across modules, reborrows, generic field moves, shared field cleanup and heap growth.

The Windows-built ISO with SHA-256 `61e32f41117e016eb96b3d27389453dbbced030b3de43c882e508cb3c38f9b02` passed both VMware diskless sessions. Its [reference](vmware-1.log) and [extended](vmware-extra.log) serial transcripts matched the saved logs byte for byte after normalizing line endings. VirtualBox remains unverified for this build because the host lacks VBoxManage.

The [Linux-built guest](vmware-linux-eight-1.log) and its [second boot](vmware-linux-eight-2.log) ran in VMware with eight vCPUs, 5 GiB of memory and a new 256 MiB v4 disk. This image has SHA-256 `06ecd2caef6062c5b176301df58f8bec96b920a3e04ba44a48007287f4a28231`. Run the following command from the Windows checkout after copying the Linux ISO to the indicated path.

```text
python kernel/tests/boot.py vmware --iso build/linux/SlurbOS.iso --disk --smp 8 --memory 5120 --disk-mib 256
```

The guest detected 2,048 file entries and 520,191 data sectors. It ran 1,024 processes, transferred a compiled file and compared the copy before and after reboot. It built and executed the [wide arithmetic test](../../wide.slurb), rebuilt the compiler and returned to 1,282,283 free pages. These are virtual machine tests on disposable disks.

The earlier [eight-CPU run](vmware-eight-1.log) and [reboot](vmware-eight-2.log) used the Windows ISO with SHA-256 `3f0600968ec4da5177f63c8102390be56d9477ba5c29db152059afecac9e981e`. Run `python kernel/tests/boot.py vmware --disk --smp 8 --memory 5120` with a fresh 128 MiB v4 scratch disk to exercise this configuration. The scheduler ran 1,024 processes. The guest copied generated assembly through positional I/O and compared both files before and after reboot. Self-hosting returned the free page count to 1,282,284.

The earlier four-CPU Windows-built ISO has SHA-256 `de4210f87fd16c51fab2edb236fe2a8ca74246aadf6d9fc4aa812b58fabf3ad2`. Reproduce the disk run with `python kernel/tests/boot.py vmware --disk --smp 4` after building the ISO. This run uses a fresh 16 MiB v3 scratch disk.

The [first boot](vmware-four-1.log) exercised 32 processes across four vCPUs, built a program from a source file, ran it, rejected a syntax error and ran the previous executable again. A temporary test called `User.Yield`. The guest compiled the embedded compiler source, assembled and ran the new compiler, and compared both assembly outputs byte for byte. The free page count returned to 42,872. The [second boot](vmware-four-2.log) ran the saved program from disk and removed the test files.

The Windows and Linux hosted tests compared the guest compiler adapter's assembly with the standalone compiler output, checked malformed source and link failures, and verified that the hosts refused to run newly generated images. Both hosts passed the 59 focused compiler and kernel regression checks. The VirtualBox results below cover an earlier image.

## 13 December 2026

The VMware runs used the Windows-built ISO with SHA-256 `742c44d244a4535daab3b16aa3433f9ff4a24ec400d17b2ec693dd83cf3a0788`. This image adds the executable loader and its boot volume, programs run from files, stacks and heaps that grow, memory beyond the boot arena, channels that carry handles and outlive a command, and processes on the second CPU. The reference and extended sessions still match their golden transcripts. The VirtualBox runs used an earlier image, `1cfc58a25cb5f3717d0e6ff78a9853efb18edd90f24b39ce1d72c45f3d48c0f8`, and have not been repeated because VirtualBox is not installed on the Windows host. See [commands and implementation limits](../../../../IMPLEMENTATION.md). The [older K04 report](../README.md) covers a different image.

| Environment | Results |
| --- | --- |
| Windows x86-64 | [Hosted transcript](windows.log), original console mode restored, redirected streams, compiler and kernel probes passed |
| Ubuntu 26.04 x86-64 under WSL2 | [Hosted transcript](linux.log), terminal restoration, redirected streams, compiler, application and kernel probes passed |
| VMware Workstation 26.0.1 build 25688693 | [First cold boot](vmware-1.log), [second cold boot](vmware-2.log), [editing and scrolling](vmware-extra.log) |
| VirtualBox 7.2.6 Ubuntu r172322, interpreter, earlier ISO | [First cold boot](virtualbox-1.log), [second cold boot](virtualbox-2.log), [editing and scrolling](virtualbox-extra.log) |
| VMware, disposable IDE disk, one CPU | [Write and replace](vmware-ide-1.log), [reboot, read and delete](vmware-ide-2.log), with accounting, ledger recovery, scheduled processes, handle checks, a stall explanation, the fairness check, the memory report, the loader, heap, fill and stack checks, the resident service, an installed executable and the one-CPU bench |
| VMware, disposable IDE disk, two CPUs | [Write and replace](vmware-smp-1.log), [reboot, read and delete](vmware-smp-2.log), with the same checks and the two-CPU bench |

The reference sessions matched all 187 shell bytes. The extended sessions matched 577 shell bytes. Serial logs include the firmware handoff. VirtualBox also includes the firmware terminal prefix. The final VMware screenshots of the current ISO matched the existing [reference](../shell.png) and [scroll](../scroll.png) images byte for byte, as both hypervisors did for the earlier image. All reference and extended sessions sent another Hello after halt.

VMware used virtual hardware 20. The disk sessions added a fresh 16 MiB primary IDE master. The second-CPU runs used two cores per socket. Each disk boot checked page exhaustion, user fault containment, recovery of the checksum service and a subsequent Hello. It then checked the explanation of the interrupted request, the accounting of every process run, ledger recovery at each commit step and the bench. The ledger balance was 565 after the first boot and 1130 after the second, so it persisted on the disk. Each boot also ran the client and service over two channels, two floating-point workers and two register-state probes switched by the timer, and reported `tasks ok`. It ran the handle and right checks against the IDE disk and reported `handles ok`, and `waits` named the client left receiving on its channel. Two processes that never call the kernel ended their budgets after 10 preemptions with comparable shares. The firmware map of the 256 MiB VM showed 249 MiB free in 22 entries, the largest 209 MiB. The pool held 16,368 pages: the 4 MiB arena and 60 MiB of the largest free run. `loader` refused every malformed executable and ran the sound copy. `heap` grew a process to its limit and refused one page more. `fill` held 1,804 pages resident at once, more than the arena's 1,008, and `deep` grew a stack to 7 pages by faults. A resident service answered `call 5` and `call 7` with totals 5 and 12 across an unrelated command and ended with status 0. The first boot installed Hello in a file, and the second boot found it on the disk, ran it, removed it and ran the boot volume's copy. The pool returned to 16,368 free pages after every job. Two busy processes took 40 ticks on one CPU in both one-CPU boots, and 27 and 26 ticks on two CPUs, where the second CPU was given a process 7 times. In two earlier runs with the restore of floating-point state removed from the image, `tasks` failed at the register probe as intended. The two-CPU tests compared 32 pairs of local and remote results and verified rejection of overlapping submissions and duplicate completion reads. Their bench took 25 ticks on one CPU and 15 ticks on two in both boots, and the one-CPU sessions took 26 and 25. These are single runs in one VM, not a performance qualification.

VirtualBox ran inside a disposable Linux 7.0.0-14 system under QEMU 10.2.1 and KVM. An initial attempt exposing nested hardware virtualization failed in the intermediate VM's VirtualBox driver before guest boot. Successful runs disabled nested VMX/SVM and selected the interpreter. The inner VM used EFI64, one CPU, 256 MiB RAM, VMSVGA with 16 MiB VRAM, an IDE optical drive, PS/2 keyboard, COM1 file output and no network. The temporary system ran VBoxManage commands equivalent to the [Python runner](../../boot.py) and exported the captured bytes through its own serial console. Hardware-accelerated VirtualBox, disk persistence in VirtualBox and physical hardware remain unverified.

## Compiler and hosted checks

The root test command ran on both hosts, including [stage comparisons and language cases](../../../../compiler/tests/edition.py) and [hosted tests](../../hosted.py). Both hosts executed the application tests: 206 conformance fixtures with no failure, the package, library, ABI report and archive checks. Linux alone ran the FIFO and descriptor-limit checks. Windows used NASM 3.01 and GNU ld 2.47. Ubuntu used NASM 3.01, GNU ld 2.46 and Python 3.14.4. A separate [clean build check](../../../../compiler/tests/clean.py) ran twice on the same Linux host with different source paths. Both passed and matched on all four compared artifacts. The compiler, hosted kernels and ISO below come from the same sources as the VM runs. The Linux-built ISO differs from the Windows-built one used in the VMs. These are local checks, without a clean-machine or performance qualification.

| Artifact | SHA-256 |
| --- | --- |
| Linux seed example object | `f5926a9e275c9cb8374f48a7d96d07e89e4502a52fecf060f80bc41b2fc17963` |
| Linux compiler stage 3 object | `cf9be50b117f9a9e41fb83c8c16032007cde828d4481ad47a8ee22ff0947c0e0` |
| Windows compiler stage 3 object | `4bb6b9458d89b31ccb9bf6c852036e36b52d3a0b4bc58d24a3328d5635f7c47e` |
| Linux hosted kernel | `9fab8184d1fb70fcb9391066a31d33c1e86949ff89abafcfdd67ba63938d7b18` |
| Windows hosted kernel | `55d68564e56b3aa53f25534cbce84e77dc24912349a933960ac13719ea3dbc0b` |
| Linux-built ISO, compared across two builds | `6affd9a445ffa3c0ac4793387d2bdb800c9f2d20d1253fabf8a507fc6ef5aa9b` |
| Windows-built ISO, used in the VMware runs | `742c44d244a4535daab3b16aa3433f9ff4a24ec400d17b2ec693dd83cf3a0788` |
