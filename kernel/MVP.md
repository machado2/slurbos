# SlurbOS MVP

Run `python build.py --test` on Windows or `python3 build.py --test` on Linux from the repository root. The build needs Python 3.8 or newer, NASM, GNU ld and objcopy. On Windows, use x86-64 MinGW binutils with dlltool and as. Check `ld -V` for the `i386pep` emulation when building the ISO. The host-only build on Linux only needs ELF support.

## Development loop

1. Edit [kernel.slurb](core/kernel.slurb), [console.slurb](core/console.slurb) or [hello.slurb](../programs/hello.slurb).
2. Run `python build.py --host-only --test` or its `python3` equivalent. The reference test expects the original greeting. For experiments with a different greeting omit `--test`.
3. Launch `build/windows/slurbos.exe` or `build/linux/slurbos`. Both run as ordinary unprivileged processes. No Python or VM is involved at runtime.
4. Type `help`, `hello`, `mem`, `echo test`, then `halt`. A script must include a newline after `halt`. EOF before that command produces a diagnostic and a nonzero exit code.
5. Run the full build to update `build/uefi/SlurbOS.iso`. Shut down any VM using that file before rebuilding. The build supplies the [Workstation configuration](image/SlurbOS.vmx) and [VirtualBox configuration](image/SlurbOS.vbox) next to the ISO on first use. It preserves existing machine settings on subsequent builds.

The kernel reads and echoes one byte at a time. It accepts up to 127 printable ASCII bytes per line, normalizes CR, CRLF and LF and supports backspace and delete. It reserves 4 MiB of private, initially zeroed memory on each target. The shell has no host command escape or host filesystem API. The trusted Hello entry runs synchronously in the same address space and returns to the shell. There is no scheduler, filesystem, network stack, process isolation or desktop in this release.

## Compiler and static link

[build.py](../build.py) first builds the original assembly seed. A build with `BRIDGE` reuses its lexer, scopes and expression parser and emits NASM for the trusted [compiler source](../compiler/mvp/compiler.slurb). This temporary stage accepts fewer constructs and assumes valid calls. Only use it on the compiler itself.

The resulting stage 1 compiler reads the compiler source again, producing stage 2. Stage 2 does the same for stage 3. The build requires byte-identical NASM output for stages 2 and 3 before compiling the system with stage 3. Each stage links the same small assembly adapter for streams, diagnostics and a private array of 32-bit words. The host compiler runs outside the guest.

The MVP compiler is a filter. Its input is one Slurb module on stdin. It writes NASM on stdout and diagnostics on stderr. Check its exit status before using the output. For example, after a Linux build run

```sh
build/linux/slurb < programs/hello.slurb > build/linux/example.asm
```

The build driver handles assembly, typed static linking, image inspection and packaging. The compiler emits code for functions, recursion, block-scoped locals, conditional branches, loops, break and continue, signed checked arithmetic, comparisons, Boolean values and read-only string literals. It collects signatures before compiling bodies. Module imports bring a single function into scope. `Print` resolves to `Console.Print`. The shell imports `Hello.Main` from the unchanged program. A relink test replaces only the program object and checks both greetings.

This synchronous profile supports integer results and up to eight scalar or literal-reference parameters, 128 active locals, 512 functions including imports, 96 nested parser levels and 1,000,000 input bytes. Keep identifiers ASCII. Strings expose immutable bytes. General ownership, recoverable errors, packages, Unicode text handling and suspension belong to the full edition. Runtime arithmetic failure ends the whole MVP session. There is no stack growth or recovery for unbounded recursion.

### Private x64 convention

The [profile](../compiler/mvp/profile.inc) uses 16-byte stack alignment before calls and no red zone. The caller evaluates arguments left to right and reserves 16 bytes per value. The last argument is at `rsp+8` on entry. The caller reclaims all slots. Callees preserve RBP and RSP and return an int in EAX. A literal reference points to a 32-bit byte length followed by the exact bytes. Each `.slmeta` section identifies the target, layout and effect. Each symbol records its parameter types as digits, with 1 for int, 2 for bool, 3 for string and 0 for no parameters. All functions return int. The driver rejects a missing provider, duplicate definition, mismatched signature or incorrect target before invoking ld.

## Host and firmware boundaries

- [Linux](platform/linux/entry.asm) uses syscalls and termios. [Windows](platform/windows/entry.asm) uses Kernel32 handles and console modes. Both support redirected input and restore the original terminal mode on controlled exits. The kernel cannot extract an address from its [boot record](platform/common.inc).
- The [image writer](image/iso.py) checks the PE32+ entry, EFI subsystem, relocations, metadata and absence of imported functions. It places `EFI/BOOT/BOOTX64.EFI` in an 8 MiB FAT16 image with an EFI El Torito catalog entry. The PE, link map, objects and metadata are in `build/uefi`.
- The [UEFI entry](platform/x86_64/entry.asm) obtains the GOP framebuffer, allocates the arena, gets the final memory map and retries a stale map key up to three times. After `ExitBootServices` it switches to its own stack, installs a GDT and fault gates, configures the i8042 and calls Slurb. The image retains the initial firmware mappings. The map is reserved for later use. The only allocatable memory is the arena.
- [Slurb device code](platform/x86_64/devices.slurb) decodes translated PS/2 scan set 1 with a US layout, maintains text cells and scrolls the screen. Native code polls hardware, blits glyphs and mirrors bytes to COM1. Use a 32-bit RGB or BGR linear framebuffer of at least 640×400. The guest polls with interrupts disabled on one CPU. It can consume a full virtual CPU while idle. `halt` stops that CPU and leaves the final screen visible.

## Repeat the VM checks

Run the following from the project root with the applicable hypervisor installed. Workstation needs vmrun and vmcli. VirtualBox needs VBoxManage. Each invocation starts a new diskless machine, types the fixture through virtual keyboard events, captures the screen and serial output and powers down that test machine. The VirtualBox test unregisters its temporary machine. Logs and settings stay under `build`.

```sh
python kernel/tests/boot.py vmware
python kernel/tests/boot.py vmware --extra
python kernel/tests/boot.py virtualbox
python kernel/tests/boot.py virtualbox --extra
```

Use `python3` on Linux. Add `--interpreter` for VirtualBox software execution. On slower systems the firmware can spend over a minute starting. The default test waits up to five minutes for the Slurb prompt. See [observed results](tests/evidence/README.md) for the tested versions, checksums and individual logs.
