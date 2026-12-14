# Slurb and SlurbOS

**Slurb** is a statically typed language that compiles to native x86-64 code. Its [compiler](compiler/mvp/compiler.slurb) is written in Slurb and can rebuild itself from a small assembly bootstrap. The driver checks, builds and tests standalone programs and package targets on Linux and Windows, including Slurb shared libraries that executables check before running any of their code. The current profile includes checked arithmetic on all eight integer types, IEEE `float` and `double`, classes, enums with payloads, tuples, options, results, vectors, boxes and dictionaries, exhaustive pattern matching, loans with borrow checking, deterministic Drop hooks, Clone and derived equality, generic functions, classes, enums and methods with shared bodies, interfaces, closures, lazy iterator adapters, mutable slices, partial moves, overloads, module initializers, strings, text slices and byte buffers, correctly rounded number parsing and printing, error capture with logical traces, local children, OS threads and raw native calls in unsafe code. The [implementation report](IMPLEMENTATION.md) lists the remaining gaps against [Slurb 0.1](language/docs/specification.md).

**SlurbOS** boots from a UEFI ISO in VMware Workstation and VirtualBox. The same Slurb core also runs as a process on Windows and Linux. In the guest, programs loaded from a boot volume or from files run as user-mode processes with their own stacks, heaps, handles and channels. The kernel manages page tables, timers, noncontiguous physical memory and a hierarchical scratch filesystem. It schedules up to 1,024 processes across up to eight virtual CPUs on the supported VMware configuration. The guest can [build and test freestanding programs](IMPLEMENTATION.md#building-programs-in-slurbos) and rebuild the compiler from its bundled source. See the [verification report](kernel/tests/evidence/native/README.md) and [long-term roadmap](ROADMAP.md).

## Run SlurbOS

On an x86-64 host, install Python 3.8 or later, NASM and GNU binutils. Building the ISO requires an `ld` linker with `i386pep` support. Windows also requires `dlltool` and `as`. Run the commands below from the repository root.

| Development host | Build, test and package | Start the shell |
| --- | --- | --- |
| Windows | `python build.py --test` | `.\build\windows\slurbos.exe` |
| Linux | `python3 build.py --test` | `./build/linux/slurbos` |

Type `help` for file commands or `help all` for the full list. Commands are case-sensitive. Try this at the shell prompt to create a directory, write two lines, read them back and remove the test files.

```text
mkdir docs
touch docs/note
echo first > docs/note
echo second >> docs/note
ls docs
cat docs/note
rm docs/note
rmdir docs
ls
```

You should see `note` in the directory listing and `first` and `second` on separate lines. Paths start at the volume root. Use `disk` to check the storage type. On `ram`, all files disappear at reboot.

Type `halt` to end the session. The build also accepts `--host-only` to skip the ISO and `--compiler-only` to stop after rebuilding the compiler.

### Boot the ISO

After a full build, open `build/uefi/SlurbOS.vmx` in VMware Workstation or add `build/uefi/SlurbOS.vbox` in VirtualBox 7.2. Both configurations expect `SlurbOS.iso` in the same directory. Use x64 UEFI with Secure Boot disabled, a PS/2 keyboard and 256 MiB of RAM. The guest needs no virtual hard disk. After `halt` stops the guest CPU, power off the VM.

Use `memcheck`, `pagecheck` and `vmstat` to test memory management and inspect page counts. To try private file mappings, run `echo original > sample`, `run memcheck sample` and `cat sample`.

Diskless sessions use a fresh RAM disk. Run `python kernel/tests/boot.py vmware --swap-only` to test a dedicated encrypted paging disk with the RAM filesystem. For a persistence test, run `python kernel/tests/boot.py vmware --disk`. This creates a disposable test disk and boots twice. Add `--smp 2`, `--smp 4` or `--smp 8` to exercise multiple processors. The disk test compiles a program, verifies compiler self-hosting and reruns the saved program after reboot. See [implementation and limits](IMPLEMENTATION.md) before using VM media.

## Build Linux applications

After `python3 build.py --test`, the following commands use the native compiler and the Linux application runtime. Package manifests require Python 3.11 or later.

```sh
build/linux/slurb check compiler/examples/inventory.slurb
build/linux/slurb test compiler/examples/recovery.slurb
build/linux/slurb build programs/hello.slurb
programs/build/slurb/hello
```

The [examples](compiler/examples) also cover file copying, concurrent reads, cancellation, integer loans and vector operations.

On Windows the same driver builds PE executables and DLLs: `python compiler/driver.py build compiler/examples/inventory.slurb`. See [applications on Windows](IMPLEMENTATION.md#applications-on-windows-x86-64).

## Test the assembly seed separately

The root build already runs the [assembly seed](compiler/bootstrap/README.md). To work on the seed alone, use its own build script from the repository root.

| Host | Build and run the tests | Example executable |
| --- | --- | --- |
| Linux x86-64 | `python3 compiler/bootstrap/build.py --test` | `compiler/bootstrap/build/linux/program` |
| Windows x86-64 | `python compiler/bootstrap/build.py --test` | `compiler/bootstrap/build/windows/program.exe` |

The [sample](compiler/bootstrap/examples/choose.slurb) exits silently with status **37**. The seed accepts `slurb check` and `slurb emit`. The compiler backend reads a module from standard input and writes assembly to standard output. Invoke it directly as `build/linux/stage3` or `build/windows/slurb.exe`.

## Project map

| Area | Start here |
| --- | --- |
| [Project roadmap](ROADMAP.md) | Current progress, next milestone, planned applications and release criteria |
| [Language](language/docs/specification.md) | Edition 0.1, [detailed rules](language/docs/language.md), [examples](language/docs/examples.md) and [design rationale](language/docs/design-rationale.md) |
| [Compiler](compiler/mvp/compiler.slurb) | [Assembly seed](compiler/bootstrap/README.md), [native ABI and metadata](language/docs/compiler.md) and [language milestones](language/docs/roadmap.md) |
| [SlurbOS kernel plan](kernel/roadmap.md) | Shared Slurb core, hosted devices, Hello World and boot tests in both hypervisors |
| [Kernel architecture](kernel/architecture.md) | Isolation, service boundaries, replay, I/O, recovery and performance experiments |
| [Desktop design](desktop/design.md) | Copyable applications, private libraries, versioned data, memory policy and responsiveness |
| [Application permissions](desktop/permissions.md) | Local installation identity, user grants, manual updates, removable media and revocation |
| [Desktop roadmap](desktop/roadmap.md) | Testable milestones for running, installing and managing applications |

Linux x86-64 is the primary development platform for the full toolchain. Both Linux and Windows support the assembly seed, the MVP compiler and the hosted kernel.

## License

Slurb and SlurbOS are distributed under the [MIT License](LICENSE).
