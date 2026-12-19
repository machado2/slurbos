# Slurb and SlurbOS

**Slurb** is a statically typed language that compiles to native x86-64 code. Its [compiler](compiler/mvp/compiler.slurb) is written in Slurb and can rebuild itself from a small assembly bootstrap. The driver checks, builds and tests standalone programs and package targets on Linux and Windows, including Slurb shared libraries that executables check before running any of their code. The current profile includes checked arithmetic on all eight integer types, IEEE `float` and `double`, classes, enums with payloads, tuples, options, results, vectors, boxes and dictionaries, exhaustive pattern matching, loans with borrow checking, deterministic Drop hooks, Clone and derived equality, generic functions, classes, enums and methods with shared bodies, interfaces, closures, lazy iterator adapters, mutable slices, partial moves, overloads, module initializers, strings, text slices and byte buffers, correctly rounded number parsing and printing, error capture with logical traces, local children, OS threads and raw native calls in unsafe code. Use `--debug` for native source lines in executables and shared libraries. The [implementation report](IMPLEMENTATION.md) describes the limits of [Slurb 0.1](language/docs/specification.md).

**SlurbOS** boots from a UEFI ISO in VMware Workstation and VirtualBox. The same Slurb core also runs as a process on Windows and Linux. In the guest, programs loaded from a boot volume or from files run as user-mode processes with their own stacks, heaps, handles and channels. The kernel manages page tables, timers, noncontiguous physical memory and a hierarchical scratch filesystem. Applications can queue reads, writes, truncations and whole-file copies, then poll, wait or cancel by ticket. It schedules up to 1,024 processes across up to eight virtual CPUs on the supported VMware configuration. The guest can [build and test freestanding programs](IMPLEMENTATION.md#building-programs-in-slurbos) and rebuild the compiler from its bundled source. See the [verification report](kernel/tests/evidence/native/README.md) and [long-term roadmap](ROADMAP.md).

## Run SlurbOS

On an x86-64 host, install NASM and GNU binutils. Building the ISO requires an `ld` linker with `i386pep` support. Windows also requires `dlltool` and `as`. Run the commands below from the repository root. The full test command creates `build/<host>/slurb-0.1-<host>-x86_64.tar.gz`. To use the compiler outside the repository, unpack that archive and run `bin/slurb --version` on Linux or `.\bin\slurb.exe --version` on Windows. See the [installation guide](compiler/tools/INSTALL.md) and [test recipes](kernel/tests/README.md) for a clean Linux build and boot checks.

Bootstrap once from the repository root. On Windows run `.\bootstrap.cmd` in PowerShell, then `$env:Path = "$PWD\build\windows;$env:Path"`. On Linux run `sh bootstrap.sh`, then `export PATH="$PWD/build/linux:$PATH"`. The commands in this repository use that native `slurb` driver. The bootstrap scripts assemble the seed and hand control to Slurb. The build, package tools and test runners are Slurb programs.

| Development host | Build and test | Start the shell |
| --- | --- | --- |
| Windows | `slurb run . --test` | `.\build\windows\slurbos.exe` |
| Linux | `slurb run . --test` | `./build/linux/slurbos` |

`--test` takes a few minutes with a built compiler. It runs up to three checks at a time and gives each 30 seconds. Run `slurb run .` to build the hosted system and the UEFI ISO without running the suites. `slurb run . --full-test` takes about half an hour per host. It rebuilds the compiler from the seed, runs the full hosted suites and creates the ISO and the compiler archive. Hypervisor sessions run separately.

The experimental [Slurb shell](programs/shell/README.md) accepts short file commands and Slurb code at the same prompt. Type `help` for files, `help slurb` for the language or `help all` for system tools. Commands are case-sensitive.

```text
echo first > A
copy A B
let folder = "my docs";
mkdir {folder}
move B {folder}
list "my docs"
let files = previous;
files[0].Size
[Command("backup")] void Backup(string p) { copy {p} {$"{p}.bak"}; }
backup A
read A.bak
```

The listing contains `B`. The size is 6 bytes including the newline. The last line prints `first`. A bare word in a file command is literal. Braces pass one evaluated value. Both `copy` and `move` refuse to overwrite files. Paths are relative to the current directory, which starts at `/`. Use `disk` to check storage. On `ram`, all files disappear at reboot.

Type `halt` to end the session. In a virtual machine, `poweroff` turns it off and `reboot` restarts it. The build also accepts `--host-only` to skip the ISO and `--compiler-only` to stop after rebuilding the compiler.

### Boot the ISO

After a full build, open `build/uefi/SlurbOS.vmx` in VMware Workstation or add `build/uefi/SlurbOS.vbox` in VirtualBox 7.2. Both configurations expect `SlurbOS.iso` in the same directory. Use x64 UEFI with Secure Boot disabled, a PS/2 keyboard and 256 MiB of RAM. The guest needs no virtual hard disk. Type `poweroff` to turn the VM off.

### Boot from a system disk

To keep files and accounts, let SlurbOS start from its own virtual disk. After a full build, run:

```text
slurb run kernel/image
```

Open `build/system/SlurbOS.vmx` in VMware Workstation. This machine has no optical drive. Run the same command again after a later build to update the kernel with the VM turned off. It leaves the files and accounts alone. To start over, delete the `build/system` folder. To keep the machine somewhere else, add the folder to the command, as in `slurb run kernel/image C:\VM\SlurbOS`, and use the same folder for later updates. The tool creates its files only in a folder that has none of them yet, and it updates a machine that is merely open in a VMware window. The tool only creates virtual disks and never touches a physical one. See [starting from a disk](IMPLEMENTATION.md#starting-from-a-disk) for the recovery console and limits.

A new system disk opens the [desktop](desktop/README.md#open-apps-in-one-session) by itself after a start. Press Esc on the empty desktop to reach the shell. There, `startup` shows what opens after a start, and the operator changes it with `startup shell` or `startup desktop`. To create a disk that waits at the shell, add `--start shell`. A disk created before this option keeps starting in the shell until you choose otherwise.

Use `memcheck`, `pagecheck` and `vmstat` to test memory management and inspect page counts. To try private file mappings, run `echo original > sample`, `run memcheck sample` and `cat sample`.

Diskless sessions use a fresh RAM disk. Run `slurb run kernel/tests/boot vmware --swap-only` to test a dedicated encrypted paging disk with the RAM filesystem. For a persistence test, run `slurb run kernel/tests/boot vmware --disk`. This creates a disposable test disk and boots twice. Add `--smp 2`, `--smp 4` or `--smp 8` to exercise multiple processors. The disk test compiles a program, verifies compiler self-hosting and reruns the saved program after reboot. See [implementation and limits](IMPLEMENTATION.md) before using VM media.

To exercise asynchronous I/O, use a new disposable file. The program deliberately replaces the file contents. `cat scratch` should print `OK`. The final two commands show the global queue and per-program counters.

To try the screen, type `run picture`. The guest, or a window on Windows and on Linux with an X11 display, shows a test picture for ten seconds. Press Ctrl+C to end it sooner. The console comes back afterwards, and `screen` prints a hash of the last frame. Type `paint` to draw with the mouse while another program keeps computing: its progress moves the bar at the top. Press q to quit. In VMware, click into the window to give the guest the pointer. Type `run form` for a small form built with the toolkit: fill it in with the mouse, or with Tab, Shift+Tab, the arrows, Space and Enter alone. Type `windows` to run the form and a key counter side by side in movable, resizable windows. Keys go to the window you clicked last, and the counter's Crash button shows that the form survives a crash. See [the screen](IMPLEMENTATION.md#screen), [input](IMPLEMENTATION.md#input), [the toolkit](IMPLEMENTATION.md#toolkit) and [windows](IMPLEMENTATION.md#windows).

```text
touch scratch
runrw iocheck scratch
cat scratch
affinity scratch
iostat
ioaccount
```

## Try the graphics and GUI toolkit

The [desktop guide](desktop/README.md) covers the drawing app, coffee form, counter and tests. For a [portable archive](desktop/README.md#portable-examples) with all three apps, four program examples and two editable drawings, run `slurb run desktop/bundle` after building the compiler. Build the native drawing app from the repository root with `slurb build desktop/apps --target draw`. Run `.\desktop\apps\build\slurb\draw.exe` on Windows. On Linux run `./desktop/apps/build/slurb/draw` with an X11 display. Pick Pencil, Line, Eraser or Pan, zoom with the wheel and undo with Ctrl+Z. Ctrl+S saves a [Slurb drawing](desktop/drawing.md). Ctrl+Shift+S saves to a new path. Ctrl+E exports PNG. Existing P6 drawings remain readable. Press Ctrl+Shift+L to edit [pixel layers](desktop/README.md#paint-with-layers). Add `--contrast` for high contrast and press Ctrl+Shift+I to enlarge the entire interface.

Enter `desktop` to [open and arrange apps](desktop/README.md#open-apps-in-one-session) without restarting the desktop. Ctrl+G opens the menu. Choose **Open beside** for a second app or use Ctrl+T to split two windows and restore them. In this session Draw starts with a scratch page.

In a SlurbOS guest, enter `studio`, `coffee` or `viewer` for the same drawing app, order form and 3D viewport. To keep a drawing for the session and export a PNG, use `touch page`, `touch output`, then `studio page output`. Save with Ctrl+S and export with Ctrl+E. Close with Ctrl+W and reopen with `studio page`. To also enable Save As, use `touch export2`, `touch backup` and `studio page export2 backup`. Both destinations must be distinct and empty when you launch the app. See [guest controls](desktop/README.md#slurbos).

To install two apps that need incompatible editions of one library, use the [offline walkthrough](desktop/installation.md). To try one Draw installation with two independent users, follow the [account walkthrough](desktop/permissions.md#try-the-current-implementation). Use a disposable volume and throwaway codes. The test image boots into a development console with full access until you set up accounts on its disk.

A program can use the [toolkit without a window](desktop/presentation.md). Enter `run snapshot` in a SlurbOS guest to render a form in memory. Use `workspace studio` for Draw and the separate 3D viewer side by side. Drag the divider to resize, press Ctrl+K to switch and Ctrl+L to expand or restore. To make a mark in Draw appear on the cube, start `workspace preview` instead. [Watch the 41-second demo](desktop/examples/workspace.mp4) or [try the three arrangements](desktop/presentation.md#try-it-with-a-drawing).

The hosted OS and guest both include the [small P6 client](desktop/README.md#small-freestanding-clients). Use `draw` for a scratch page or `draw page stage` with two distinct files. **This client's second file is disposable staging space.**

## Build Linux applications

After `slurb run . --test`, the following commands use the native compiler and the Linux application runtime.

```sh
build/linux/slurb check compiler/examples/inventory.slurb
build/linux/slurb test compiler/examples/recovery.slurb
build/linux/slurb build programs/hello.slurb
programs/build/slurb/hello
```

The [examples](compiler/examples) also cover file copying, concurrent reads, cancellation, integer loans and vector operations.

Try the [data library](language/library/README.md) with a ledger that sums exact decimal amounts by account and currency. It prints the same balances in Brazilian Portuguese and English.

```sh
slurb build language/library/ledger --target ledger
printf '%s\n' '2024-02-29|Café|BRL|23.335' '2024-03-01|Café|BRL|1.01' | language/library/ledger/build/slurb/ledger
```

On Windows the same driver builds PE executables and DLLs. Try `slurb build compiler/examples/inventory.slurb`. See [applications on Windows](IMPLEMENTATION.md#applications-on-windows-x86-64).

## Test the assembly seed separately

The root build assembles the [seed](compiler/bootstrap/README.md) and its sample. After bootstrapping, run the seed tests from the repository root.

| Host | Build and run the tests | Example executable |
| --- | --- | --- |
| Linux x86-64 | `build/linux/slurb test compiler/bootstrap/tests` | `compiler/bootstrap/build/linux/program` |
| Windows x86-64 | `.\build\windows\slurb.exe test compiler/bootstrap/tests` | `compiler/bootstrap/build/windows/program.exe` |

The [sample](compiler/bootstrap/examples/choose.slurb) exits silently with status **37**. The seed under `compiler/bootstrap/build/<host>` accepts `check` and `emit`. The compiler backend reads a module from standard input and writes assembly to standard output. Invoke it directly as `build/linux/stage3` or `build/windows/stage3.exe`.

## Project map

| Area | Start here |
| --- | --- |
| [Project roadmap](ROADMAP.md) | Current progress, next milestone, planned applications and release criteria |
| [Language](language/docs/specification.md) | Edition 0.1, [detailed rules](language/docs/language.md), [examples](language/docs/examples.md) and [design rationale](language/docs/design-rationale.md) |
| [Data library](language/library/README.md) | Collections, exact numerics, statistics, scalar text, calendars and locales, with [tests and ledger benchmarks](compiler/tests/ledger/README.md) |
| [Compiler](compiler/mvp/compiler.slurb) | [Assembly seed](compiler/bootstrap/README.md), [native ABI and metadata](language/docs/compiler.md) and [language milestones](language/docs/roadmap.md) |
| [Compiler checks](compiler/tests/evidence/README.md) | Build hashes, per-fixture timings, library replacements and a GDB backtrace |
| [SlurbOS kernel plan](kernel/roadmap.md) | Shared Slurb core, hosted devices, Hello World and boot tests in both hypervisors |
| [Kernel checks](kernel/tests/evidence/native/qualified/README.md) | Guest transcripts, screenshots, disk recovery and scheduling on one to eight CPUs |
| [Kernel architecture](kernel/architecture.md) | Isolation, service boundaries, replay, I/O, recovery and performance experiments |
| [Shell guide](programs/shell/README.md) | Interactive Slurb, paths, typed results, pipelines, commands and saving scripts |
| [Desktop design](desktop/design.md) | Copyable applications, private libraries, versioned data, memory policy and responsiveness |
| [Desktop demos](desktop/README.md) | Build, run and test Slurb Draw, Coffee and the 3D viewer and session launcher |
| [Graphics and GUI decisions](desktop/questions.md) | Window ownership, public graphics APIs, original fonts, constraints and the first drawing app |
| [Graphics system](desktop/graphics.md) | Native windows on three targets, application rendering, window protocol, buffer ownership, scaling and input |
| [Public 2D and 3D APIs](desktop/rendering.md) | Common images, drawing and render passes, a mixed viewport and a software desktop |
| [GUI toolkit](desktop/toolkit.md) | Window and control classes, direct handlers, layout, text editing and accessibility |
| [Application permissions](desktop/permissions.md) | Local installation identity, user grants, manual updates, removable media and revocation |
| [Desktop roadmap](desktop/roadmap.md) | Testable milestones for running, installing and managing applications |

Linux x86-64 is the primary development platform. Both Linux and Windows support the assembly seed, the self-hosted 0.1 compiler, the hosted kernel and UEFI image creation.

## License

Slurb and SlurbOS are distributed under the [MIT License](LICENSE).
