# SlurbOS MVP

This guide describes the historical K04 baseline. For the current tree see [implementation and verification](../IMPLEMENTATION.md).

From the repository root, run `python build.py --test` on Windows or `python3 build.py --test` on Linux. Install Python 3.8 or later, NASM and GNU binutils, including `ld` and `objcopy`. On Windows, use x86-64 MinGW binutils with `dlltool` and `as`. To build the ISO, check that `ld -V` lists `i386pep`. A host-only Linux build needs just the ELF target.

## Development loop

1. Edit [kernel.slurb](core/kernel.slurb), [console.slurb](core/console.slurb) or [hello.slurb](../programs/hello.slurb).
2. Run `python build.py --host-only --test` or its `python3` equivalent. The reference test expects the original greeting. For experiments with a different greeting omit `--test`.
3. Launch `build/windows/slurbos.exe` or `build/linux/slurbos`. Both run as ordinary unprivileged processes. The shell runs without Python or a virtual machine.
4. Type `help`, `hello`, `mem`, `echo test`, then `halt`. A script must include a newline after `halt`. EOF before that command produces a diagnostic and a nonzero exit code.
5. Run the full build to update `build/uefi/SlurbOS.iso`. Shut down any VM using that file before rebuilding. The build supplies the [Workstation configuration](image/SlurbOS.vmx) and [VirtualBox configuration](image/SlurbOS.vbox) next to the ISO on first use. It preserves existing machine settings on subsequent builds.

The kernel reads and echoes one byte at a time. It accepts up to 127 printable ASCII bytes per line, normalizes CR, CRLF and LF and supports backspace and delete. It reserves 4 MiB of private, initially zeroed memory on each target. The shell cannot run host commands or access host files. The Hello module runs synchronously in the kernel's address space and returns control to the shell. There is no scheduler, filesystem, network stack, process isolation or desktop in this release.

## Compiler and static link

[build.py](../build.py) builds the [assembly seed](../compiler/bootstrap/README.md) and a variant called stage 0. Defining `BRIDGE` enables stage 0 to translate the [Slurb compiler source](../compiler/mvp/compiler.slurb) into NASM assembly. It reuses the seed's lexer, scope handling and expression parser. Stage 0 assumes valid calls and accepts only the constructs needed to build the compiler. Use it only with the compiler source.

Assembling and linking that output produces stage 1. Stage 1 compiles the same source to produce stage 2, which repeats the process for stage 3. The build compares `stage2.asm` and `stage3.asm` byte for byte before using stage 3 to compile SlurbOS. Each stage from 1 to 3 links the same small assembly adapter for streams, diagnostics and a private array of 32-bit words. The compiler runs on the host.

The MVP compiler reads one Slurb module from standard input and writes NASM assembly to standard output. Diagnostics go to standard error. Check its exit status before using the output. On Linux, compile the Hello module with the following command.

```sh
build/linux/slurb < programs/hello.slurb > build/linux/example.asm
```

The build driver handles assembly, typed static linking, image inspection and packaging. The compiler supports functions, recursion, block-scoped locals, conditional branches, loops, `break`, `continue`, checked signed arithmetic, comparisons, Boolean values and read-only string literals. It collects signatures before compiling bodies. Module imports bring a single function into scope. `Print` resolves to `Console.Print`. The shell imports `Hello.Main` from the separately compiled module. A relink test replaces only the program object and checks both greetings.

This synchronous profile supports integer results and up to eight scalar or literal-reference parameters, 128 active locals, 512 functions including imports, 96 nested parser levels and 1,000,000 input bytes. Keep identifiers ASCII. Strings expose immutable bytes. General ownership, recoverable errors, packages, Unicode text handling and suspension belong to the full edition. Runtime arithmetic failure ends the whole MVP session. There is no stack growth or recovery for unbounded recursion.

### Private x64 convention

The [profile](../compiler/mvp/profile.inc) uses 16-byte stack alignment before calls and no red zone. The caller evaluates arguments left to right and reserves 16 bytes per value. The last argument is at `rsp+8` on entry. The caller reclaims all slots. Callees preserve RBP and RSP and return an `int` in EAX. A literal reference points to a 32-bit byte length followed by the exact bytes. Each `.slmeta` section identifies the target, layout and effect. Each symbol records its parameter types as digits, with 1 for `int`, 2 for `bool`, 3 for `string` and 0 for no parameters. All functions return int. The driver rejects a missing provider, duplicate definition, mismatched signature or incorrect target before invoking `ld`.

## Host and firmware boundaries

- [Linux](platform/linux/entry.asm) uses system calls and `termios`. [Windows](platform/windows/entry.asm) uses Kernel32 handles and console modes. Both support redirected input and restore the original terminal mode on controlled exits. The [boot record](platform/common.inc) exposes no host pointers to the Slurb core.
- The [image writer](image/iso.py) checks the PE32+ entry, EFI subsystem, relocations, metadata and absence of imported functions. It places `EFI/BOOT/BOOTX64.EFI` in an 8 MiB FAT16 image with an EFI El Torito catalog entry. The PE, link map, objects and metadata are in `build/uefi`.
- The [UEFI entry](platform/x86_64/entry.asm) obtains the GOP framebuffer, allocates the arena, gets the final memory map and retries a stale map key up to three times. After `ExitBootServices` it switches to its own stack, installs a GDT and fault gates, configures the i8042 and calls Slurb. The image retains the initial firmware mappings. The map is reserved for later use. The only allocatable memory is the arena.
- [Slurb device code](platform/x86_64/devices.slurb) decodes translated PS/2 scan set 1 with a US layout, maintains text cells and scrolls the screen. Native code polls hardware, blits glyphs and mirrors bytes to COM1. Use a 32-bit RGB or BGR linear framebuffer of at least 640×400. The guest polls with interrupts disabled on one CPU. It can consume a full virtual CPU while idle. `halt` stops that CPU and leaves the final screen visible.

## Repeat the VM checks

Run the commands for the installed hypervisor from the project root. VMware Workstation requires `vmrun` and `vmcli`. VirtualBox requires `VBoxManage`. Each run starts a fresh diskless VM, enters the test commands through the virtual keyboard, captures the screen and serial output, then powers off the VM. The VirtualBox test also unregisters its temporary machine. Logs and settings remain under `build/`.

```sh
python kernel/tests/boot.py vmware
python kernel/tests/boot.py vmware --extra
python kernel/tests/boot.py virtualbox
python kernel/tests/boot.py virtualbox --extra
```

Use `python3` on Linux. Add `--interpreter` for VirtualBox software execution. Firmware startup can take over a minute on slower systems. The default test waits up to five minutes for the Slurb prompt. See [observed results](tests/evidence/README.md) for the tested versions, checksums and individual logs.
