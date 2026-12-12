# Slurb and SlurbOS

**Slurb** is a native programming language with a small x86-64 assembly bootstrap. The [compiler written in Slurb](compiler/mvp/compiler.slurb) can compile itself and the synchronous subset used by SlurbOS. The [full edition](language/docs/specification.md) also specifies ownership, typed errors and inferred suspension. These features remain on the roadmap.

**SlurbOS** runs as a native Windows or Linux process for development and boots from one x86-64 UEFI ISO in VMware Workstation and VirtualBox. All four environments use the same [kernel and shell](kernel/core/kernel.slurb), [console](kernel/core/console.slurb) and separately compiled [Hello World program](programs/hello.slurb).

The [current milestone](ROADMAP.md#where-we-are) is a diskless kernel MVP. The goal is an installable desktop distribution with a [command-line userland and Vim-style editor](ROADMAP.md#command-line-userland), [graphical desktop](desktop/roadmap.md), [everyday applications](ROADMAP.md#everyday-applications) and tools to rebuild SlurbOS on SlurbOS itself.

## Run SlurbOS

Use Python 3.8+, NASM and GNU binutils on x86-64. The ISO needs an `ld` supporting `i386pep`. Windows also needs `dlltool` and `as`. Run from the repository root.

| Development host | Build, test and package | Start the shell |
| --- | --- | --- |
| Windows | `python build.py --test` | `.\build\windows\slurbos.exe` |
| Linux | `python3 build.py --test` | `./build/linux/slurbos` |

Type `hello` to print `Hello, world!` and return to the prompt. Try `help`, `mem`, `echo some text` and `halt`. The commands are case-sensitive. Use `--host-only` during development to skip the image, or `--compiler-only` to stop after bootstrapping.

For VMware Workstation, open `build/uefi/SlurbOS.vmx`. For VirtualBox 7.2, add `build/uefi/SlurbOS.vbox`. Both reference `SlurbOS.iso` in the same directory. Use x64 UEFI, Secure Boot off, a PS/2 keyboard and 256 MiB RAM. No virtual hard disk is needed. After `halt` the guest CPU stops and the VM can be powered off.

See the [MVP guide](kernel/MVP.md) for build details, the native interfaces, limitations and the [recorded runs](kernel/tests/evidence/README.md).

## Run the original assembly seed

Install NASM, GNU binutils and Python 3.8 or newer. Windows also needs the binutils import library tools. Run one command from the repository root.

| Host | Build and run the tests | Example executable |
| --- | --- | --- |
| Linux x86-64 | `python3 compiler/bootstrap/build.py --test` | `compiler/bootstrap/build/linux/program` |
| Windows x86-64 | `python compiler/bootstrap/build.py --test` | `compiler/bootstrap/build/windows/program.exe` |

The [sample](compiler/bootstrap/examples/choose.slurb) exits silently with status **37**. The bootstrap accepts `slurb check` and `slurb emit`. The full toolchain will add package builds with `slurb.toml`, `slurb build` and `slurb test`. See the [bootstrap guide](compiler/bootstrap/README.md) for supported syntax, command-line usage and how to link your own program.

## Project map

| Area | Start here |
| --- | --- |
| [Project roadmap](ROADMAP.md) | Current progress, next milestone, planned software inventory and distribution release criteria |
| [Language](language/docs/specification.md) | Edition 0.1, [detailed rules](language/docs/language.md), [examples](language/docs/examples.md) and [design decisions](language/docs/questions.md) |
| [Compiler](compiler/mvp/compiler.slurb) | [Assembly seed](compiler/bootstrap/README.md), [native ABI and metadata](language/docs/compiler.md) and [language milestones](language/docs/roadmap.md) |
| [SlurbOS kernel plan](kernel/roadmap.md) | Shared Slurb core, hosted devices, Hello World and boot tests in both hypervisors |
| [Kernel architecture](kernel/architecture.md) | Isolation, service boundaries, replay, I/O, recovery and performance experiments |
| [Desktop design](desktop/design.md) | Copyable applications, private libraries, versioned data, memory policy and responsiveness |
| [Application permissions](desktop/permissions.md) | Local installation identity, user grants, manual updates, removable media and revocation |
| [Desktop roadmap](desktop/roadmap.md) | Testable milestones for running, installing and managing applications |

Linux x86-64 is the primary development platform. Windows remains a supported bootstrap host and a target for the hosted kernel. The UEFI image runs independently of either host's process runtime.

## License

Slurb and SlurbOS are distributed under the [MIT License](LICENSE).
