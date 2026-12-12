# Slurb and SlurbOS

**Slurb** is a statically typed language that compiles to native x86-64 code. Its [compiler](compiler/mvp/compiler.slurb) is written in Slurb and can rebuild itself from a small assembly bootstrap. It supports the synchronous subset used by SlurbOS. Ownership checking, typed errors and inferred suspension are part of the [Slurb 0.1 specification](language/docs/specification.md) and remain on the [compiler roadmap](language/docs/roadmap.md).

**SlurbOS** boots from a UEFI ISO in VMware Workstation and VirtualBox. For development, it also runs as a native process on Windows and Linux. All four targets share the [kernel and shell](kernel/core/kernel.slurb), [console](kernel/core/console.slurb) and a separately compiled [Hello World module](programs/hello.slurb).

The [kernel MVP](ROADMAP.md#where-we-are) boots to a shell without a disk. The long-term goal is an installable system with a [command-line userland and Vim-style editor](ROADMAP.md#command-line-userland), a [graphical desktop](desktop/roadmap.md), [everyday applications](ROADMAP.md#everyday-applications) and the tools to rebuild the entire system from source.

## Run SlurbOS

On an x86-64 host, install Python 3.8 or later, NASM and GNU binutils. Building the ISO requires an `ld` linker with `i386pep` support. Windows also requires `dlltool` and `as`. Run the commands below from the repository root.

| Development host | Build, test and package | Start the shell |
| --- | --- | --- |
| Windows | `python build.py --test` | `.\build\windows\slurbos.exe` |
| Linux | `python3 build.py --test` | `./build/linux/slurbos` |

At the prompt, type `hello` to run the linked module. Commands are case-sensitive.

```text
SlurbOS kernel
> help
help echo mem hello halt
> hello
Hello, world!
> mem
arena 4096 KiB
```

Type `halt` to end the session. The build also accepts `--host-only` to skip the ISO and `--compiler-only` to stop after rebuilding the compiler.

### Boot the ISO

After a full build, open `build/uefi/SlurbOS.vmx` in VMware Workstation or add `build/uefi/SlurbOS.vbox` in VirtualBox 7.2. Both configurations expect `SlurbOS.iso` in the same directory. Use x64 UEFI with Secure Boot disabled, a PS/2 keyboard and 256 MiB of RAM. The guest needs no virtual hard disk. After `halt` stops the guest CPU, power off the VM.

The [MVP guide](kernel/MVP.md) describes the build stages, platform interfaces and limitations. The [test report](kernel/tests/evidence/README.md) includes logs and screenshots from the four targets.

## Test the assembly seed separately

The root build already runs the [assembly seed](compiler/bootstrap/README.md). To work on the seed alone, use its own build script from the repository root.

| Host | Build and run the tests | Example executable |
| --- | --- | --- |
| Linux x86-64 | `python3 compiler/bootstrap/build.py --test` | `compiler/bootstrap/build/linux/program` |
| Windows x86-64 | `python compiler/bootstrap/build.py --test` | `compiler/bootstrap/build/windows/program.exe` |

The [sample](compiler/bootstrap/examples/choose.slurb) exits silently with status **37**. The seed accepts `slurb check` and `slurb emit`. The [MVP compiler](kernel/MVP.md#compiler-and-static-link) reads a module from standard input and writes assembly to standard output. Package commands such as `slurb build` and `slurb test` are planned for the full toolchain.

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
