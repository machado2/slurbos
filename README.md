# Slurb and SlurbOS

**Slurb** is a native programming language with a small x86-64 assembly bootstrap. Its [first edition](language/docs/specification.md) specifies ownership and borrowing without a garbage collector, typed errors with automatic propagation, inferred suspension and checked binary interfaces. The long-term goal is a compiler written in Slurb.

**SlurbOS** is a desktop operating system being designed from scratch in Slurb. The first kernel release will boot the same UEFI ISO in VMware Workstation and VirtualBox. Developers will also run the kernel as an ordinary process on Linux and Windows. All four environments will use the same Slurb core, shell and [Hello World program](programs/hello.slurb).

**What runs today** — The assembly bootstrap compiles and runs a small synchronous subset on Linux and Windows x86-64. It writes typed ELF64 or COFF objects directly. The [planned shell session](kernel/tests/shell.in) and [expected output](kernel/tests/shell.out) define the MVP test. The current compiler cannot compile the call to `Print` in `hello.slurb`. There is no runnable kernel, shell or boot image yet.

## Run the compiler

Install NASM, GNU binutils and Python 3.8 or newer. Windows also needs the binutils import library tools. Run one command from the repository root.

| Host | Build and run the tests | Example executable |
| --- | --- | --- |
| Linux x86-64 | `python3 compiler/bootstrap/build.py --test` | `compiler/bootstrap/build/linux/program` |
| Windows x86-64 | `python compiler/bootstrap/build.py --test` | `compiler/bootstrap/build/windows/program.exe` |

The [sample](compiler/bootstrap/examples/choose.slurb) exits silently with status **37**. The bootstrap accepts `slurb check` and `slurb emit`. The full toolchain will add package builds with `slurb.toml`, `slurb build` and `slurb test`. See the [bootstrap guide](compiler/bootstrap/README.md) for supported syntax, command-line usage and how to link your own program.

## Project map

| Area | Start here |
| --- | --- |
| [Project roadmap](ROADMAP.md) | Delivery order, dependencies and release checks across the compiler and OS |
| [Language](language/docs/specification.md) | Edition 0.1, [detailed rules](language/docs/language.md), [examples](language/docs/examples.md) and [design decisions](language/docs/questions.md) |
| [Compiler](compiler/bootstrap/README.md) | Working assembly seed, [native ABI and metadata](language/docs/compiler.md) and [path to self-hosting and the standard library](language/docs/roadmap.md) |
| [SlurbOS kernel plan](kernel/roadmap.md) | Shared Slurb core, hosted devices, Hello World and boot tests in both hypervisors |
| [Kernel architecture](kernel/architecture.md) | Isolation, service boundaries, replay, I/O, recovery and performance experiments |
| [Desktop design](desktop/design.md) | Copyable applications, private libraries, versioned data, memory policy and responsiveness |
| [Application permissions](desktop/permissions.md) | Local installation identity, user grants, manual updates, removable media and revocation |
| [Desktop roadmap](desktop/roadmap.md) | Testable milestones for running, installing and managing applications |

Linux x86-64 is the primary development platform. Windows remains a supported bootstrap host and a target for the hosted kernel. The UEFI image will run independently of either host's process runtime.
