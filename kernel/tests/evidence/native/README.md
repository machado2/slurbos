# Native development profile · 13 December 2026

The VMware runs used the Windows-built ISO with SHA-256 `29b884273755f94f12d5aceea3a2599c8f315ae20ddb8be1006b130c8ee5d2c7`. This image adds accounting, wait diagnostics, the background scrub, the persistent ledger and the batched second-CPU bench. The reference and extended sessions still match their golden transcripts. The VirtualBox runs used an earlier image, `1cfc58a25cb5f3717d0e6ff78a9853efb18edd90f24b39ce1d72c45f3d48c0f8`, and have not been repeated because VirtualBox is not installed on the Windows host. See [commands and implementation limits](../../../../IMPLEMENTATION.md). The [older K04 report](../README.md) covers a different image.

| Environment | Results |
| --- | --- |
| Windows x86-64 | [Hosted transcript](windows.log), original console mode restored, redirected streams, compiler and kernel probes passed |
| Ubuntu 26.04 x86-64 under WSL2 | [Hosted transcript](linux.log), terminal restoration, redirected streams, compiler, application and kernel probes passed |
| VMware Workstation 26.0.1 build 25688693 | [First cold boot](vmware-1.log), [second cold boot](vmware-2.log), [editing and scrolling](vmware-extra.log) |
| VirtualBox 7.2.6 Ubuntu r172322, interpreter, earlier ISO | [First cold boot](virtualbox-1.log), [second cold boot](virtualbox-2.log), [editing and scrolling](virtualbox-extra.log) |
| VMware, disposable IDE disk, one CPU | [Write and replace](vmware-ide-1.log), [reboot, read and delete](vmware-ide-2.log), with accounting, a stall explanation, ledger recovery and the one-CPU bench |
| VMware, disposable IDE disk, two CPUs | [Write and replace](vmware-smp-1.log), [reboot, read and delete](vmware-smp-2.log), with the same checks and the two-CPU bench |

The reference sessions matched all 187 shell bytes. The extended sessions matched 577 shell bytes. Serial logs include the firmware handoff. VirtualBox also includes the firmware terminal prefix. The final VMware screenshots of the current ISO matched the existing [reference](../shell.png) and [scroll](../scroll.png) images byte for byte, as both hypervisors did for the earlier image. All reference and extended sessions sent another Hello after halt.

VMware used virtual hardware 20. The disk sessions added a fresh 16 MiB primary IDE master. The second-CPU runs used two cores per socket. Each disk boot checked page exhaustion, user fault containment, recovery of the checksum service and a subsequent Hello. It then checked the explanation of the interrupted request, the accounting of every process run, ledger recovery at each commit step and the bench. The ledger balance was 565 after the first boot and 1130 after the second, so it persisted on the disk. The two-CPU tests compared 32 pairs of local and remote results and verified rejection of overlapping submissions and duplicate completion reads. Their bench took 23 and 24 ticks on one CPU and 14 and 13 ticks on two. These are single runs in one VM, not a performance qualification.

VirtualBox ran inside a disposable Linux 7.0.0-14 system under QEMU 10.2.1 and KVM. An initial attempt exposing nested hardware virtualization failed in the intermediate VM's VirtualBox driver before guest boot. Successful runs disabled nested VMX/SVM and selected the interpreter. The inner VM used EFI64, one CPU, 256 MiB RAM, VMSVGA with 16 MiB VRAM, an IDE optical drive, PS/2 keyboard, COM1 file output and no network. The temporary system ran VBoxManage commands equivalent to the [Python runner](../../boot.py) and exported the captured bytes through its own serial console. Hardware-accelerated VirtualBox, disk persistence in VirtualBox and physical hardware remain unverified.

## Compiler and hosted checks

The root test command ran on both hosts, including [stage comparisons and language cases](../../../../compiler/tests/edition.py) and [hosted tests](../../hosted.py). Only Linux executed the standalone application tests. Windows used NASM 3.01 and GNU ld 2.47. Ubuntu used NASM 3.01, GNU ld 2.46 and Python 3.14.4. A separate [clean build check](../../../../compiler/tests/clean.py) ran twice on the same Linux host with different source paths. Both passed and matched on all four compared artifacts. The compiler, hosted kernels and ISO below come from the same sources as the VM runs. The Linux-built ISO differs from the Windows-built one used in the VMs. These are local checks, without a clean-machine or performance qualification.

| Artifact | SHA-256 |
| --- | --- |
| Linux seed example object | `f5926a9e275c9cb8374f48a7d96d07e89e4502a52fecf060f80bc41b2fc17963` |
| Linux compiler stage 3 object | `d3ccb709ba70f4d5425cb54071988535bf96f1408e023aca62cdb0ca0a93db62` |
| Windows compiler stage 3 object | `d2d0710f45401c38d30a45fc011142f244c0810407dc2166151244035c178d23` |
| Linux hosted kernel | `9261364df43d7624a79cc27417bc30a6bea59905e06169d580ef6c0beb07ef73` |
| Windows hosted kernel | `2d72abbd0e9eb77361ec9d9bb0efa40792ce1566b15d88cb13e62843444f54d3` |
| Linux-built ISO, compared across two builds | `84aa59d90699e7e4d641dc1648f4f7e9d1ad0f28db35c40ca0b540baa3998676` |
| Windows-built ISO, used in the VMware runs | `29b884273755f94f12d5aceea3a2599c8f315ae20ddb8be1006b130c8ee5d2c7` |
