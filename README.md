# Zlang and its operating system

This repository brings together a native programming language, its compiler and a new x86-64 operating system to be written in Zlang. The first OS milestone is a kernel with a small interactive shell. It will boot in VMware and run as an ordinary process on Linux and Windows. The same Zlang code will handle commands on all three targets.

**What runs today** — The assembly bootstrap compiles and runs a small synchronous subset on Linux and Windows x86-64. It writes typed ELF64 or COFF objects directly. The language specification covers features beyond that subset. The kernel is in planning, with a [first shell session](kernel/tests/shell.in) and [expected output](kernel/tests/shell.out). There is no boot image yet.

## Run the compiler

Install NASM, GNU binutils and Python 3.8 or newer. Windows also needs the binutils import library tools. Run one command from the repository root.

| Host | Build and run the tests | Example executable |
| --- | --- | --- |
| Linux x86-64 | `python3 compiler/bootstrap/build.py --test` | `compiler/bootstrap/build/linux/program` |
| Windows x86-64 | `python compiler/bootstrap/build.py --test` | `compiler/bootstrap/build/windows/program.exe` |

The [sample](compiler/bootstrap/examples/choose.zl) exits silently with status **37**. See the [bootstrap guide](compiler/bootstrap/README.md) for supported syntax, command-line usage and how to link your own program.

## Project map

| Area | Start here |
| --- | --- |
| [Project roadmap](ROADMAP.md) | Delivery order, dependencies and release checks across the compiler and OS |
| [Language](language/docs/specification.md) | Edition 0.1, [detailed rules](language/docs/language.md), [examples](language/docs/examples.md) and [design decisions](language/docs/questions.md) |
| [Compiler](compiler/bootstrap/README.md) | Working assembly seed, [native ABI and metadata](language/docs/compiler.md) and [path to self-hosting and the standard library](language/docs/roadmap.md) |
| [Kernel](kernel/roadmap.md) | Shared Zlang core, hosted device emulation, VMware boot and MVP acceptance |

Linux x86-64 is the primary development platform. Windows remains a supported bootstrap host and a target for the hosted kernel. The VMware image will run independently of either host's process runtime.
