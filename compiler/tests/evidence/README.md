# Slurb 0.1 compiler verification

The release checks cover the x86-64 Linux and Windows profiles of [Slurb 0.1](../../../language/docs/specification.md). The compiler source had SHA-256 `338b3148432836150b99ed6f4d937f8c99b03bca24c565c1471ea62909c337c8`. See the [implementation report](../../../IMPLEMENTATION.md) for the language surface and limits, and the [kernel results](../../../kernel/tests/evidence/native/qualified/README.md) for tests in SlurbOS.

## Reproduction

Run `python3 build.py --full-test` on Linux or `python build.py --full-test` on Windows. Run `python3 compiler/tests/clean.py` for two source-only builds in different directories. The [offline machine recipe](../../../kernel/tests/README.md#offline-compiler-build) adds an independent Linux installation and captures the reports over the serial port. It requires KVM for the outer machine. These checks need no installed Slurb compiler.

The [assembly bootstrap](../../bootstrap/README.md) built the bridge, which compiled [compiler.slurb](../../mvp/compiler.slurb) to stage 1. Each succeeding stage compiled the same source. Stages 2 and 3 produced byte-for-byte identical assembly, objects and executables on each host. The two hosts also produced identical compiler assembly and boot program packs. The OS image hashes differ between host linkers.

| Test environment | Bootstrap, tool versions and hashes | Full run | Focused regressions | Log |
| --- | --- | ---: | ---: | --- |
| Linux, first source tree | [Stage timings](linux-bootstrap.txt) · [Tool versions](linux-versions.txt) | 1944.223 s | 126 passed | [First build](linux-1.log) |
| Linux, second source tree | [Matching hashes](linux-clean.sha256) | 964.911 s | 126 passed | [Second build](linux-2.log) |
| Windows, fresh source tree | [Stage timings and tools](windows-bootstrap.txt) | 2394.112 s | 126 passed | [Windows build](windows.log) |

The Linux guest ran as UID 1000 on a four-vCPU machine with 4 GiB of RAM. It used an initial RAM filesystem with the local sources and unpacked tools. The test attached no disks, network or host directories. The [ten output hashes](linux-clean.sha256) matched between builds and against a separate Linux build under WSL. A second Windows build in the working tree also matched its isolated build. Windows log paths use `[tree]` for the temporary checkout. Times are wall-clock measurements under concurrent workloads.

During qualification, a preliminary VM shut down before sending the final report bytes. Two other runs reached the original one-hour deadline during the second build. An older runner also captured a watchdog message after a valid archive. The [launcher](../clean_vm.py) now drains the serial output before shutdown, verifies the gzip stream and allows two hours for both builds. The results above use a fresh run with that launcher.

The package lists record the exact Ubuntu downloads for the [guest userland](linux-userland.sha256), [outer VM and VirtualBox](linux-vm-tools.sha256) and [optional debugger](linux-gdb-packages.sha256). To check a matching download, run `sha256sum -c` with the corresponding manifest from its package directory.

The [distribution manifest](artifacts.sha256) includes both toolchains, release archives, hosted shells and EFI images. It uses `build/uefi/` for the Windows-built image and `build/linux/uefi/` for the saved Linux build. From a tree with both sets of outputs, run `sha256sum -c compiler/tests/evidence/artifacts.sha256`. In a Linux-only tree with the default `build/uefi/` path, run `sha256sum -c compiler/tests/evidence/linux-clean.sha256`.

## Language and runtime

The [case map](../conformance/cases.txt) associates the edition's behavioral cases and specification sections with fixtures or tagged tests. The [test driver](../edition.py) builds the two stages' cases in separate installations with separate caches. It compares diagnostics, exit codes and program output. Each report lists every result and its build and execution times.

| Host | Stage 2 debug | Stage 3 release | Incremental build |
| --- | --- | --- | --- |
| Linux | [332 passed](linux-conformance-debug.txt) | [332 passed](linux-conformance.txt) | [Two-module cache workload](linux-incremental.txt) |
| Windows | [332 passed](windows-conformance-debug.txt) | [332 passed](windows-conformance.txt) | [Two-module cache workload](windows-incremental.txt) |

- The [pattern checks](../patterns.py) independently calculated 910 outcomes per stage. They accepted 518 matrices, identified 220 unreachable arms and rejected 172 incomplete matches.
- The [literal checks](../number_text.py) compared compiler immediates to exact arithmetic for 876 binary64 and 503 binary32 values per stage. They include signed zero, ties, subnormals and decimals with very long tails.
- A separate [rounding test](../rounding.py) checked the two adjacent intervals at every representable power of two, including subnormals. It tested the exact midpoint of each interval and values one unit to either side in the 901st significant digit. Both hosts matched all [14,250 expected bit patterns](rounding.txt). Run `python3 compiler/tests/rounding.py` or `python compiler/tests/rounding.py` after building.
- Seven multi-file tests per stage checked exact line and column numbers for duplicates, interface methods, ambiguous overloads, moves and borrows. Both files began with a byte-order mark. One used CR and the other CRLF.
- The additional [field ownership check](../joins.py) ran all 128 ways to move and restore two fields across a branch. Both stages accepted 80 valid programs and rejected 48 with a valid move site. The [diagnostic hashes](joins.txt) agreed across hosts. Run `python3 compiler/tests/joins.py` or `python compiler/tests/joins.py` after building.
- The [incremental workload](../edition.py) measured clean builds, reuse after a private edit, invalidation of a dependent after a public type change, and recovery from misplaced or damaged cache entries. The last two columns report semantic reuse. Damaged native objects still require assembly.

## Installed toolchain and ABI

Run `python3 compiler/tests/installed.py` on Linux or `python compiler/tests/installed.py` on Windows. The [archive test](../installed.py) extracts the archive into a fresh path containing spaces. It runs the public launcher, checks the examples, switches between debug and release builds and verifies library replacements with the installed [ABI tool](../../tools/abi.py).

The Linux archive contained 81 files and the Windows archive contained 82. The 79 files outside `bin` and `build` matched byte for byte. Each archived compiler matched its tested executable.

The [Linux report](linux-installed.txt) and [Windows report](windows-installed.txt) show both verdicts. A previously linked client still printed `11 22` after an export was added. Reordering the fields of `Coords.Pair` changed three contracts. The client rejected that provider before its initializer wrote a marker. Rebuilding the client restored the original output.

The [ELF inspection](linux-elf.txt) covers the seed object, frame information, load segments and compiler sections. The [assembly probe](../frame.asm) exercises stack alignment and preserved registers. The [GDB test](../debugger.py) stopped at a source breakpoint, resolved five recursive calls, `Trace.Main` and the native entry, then observed output `10` and normal termination. See the [live backtrace](gdb.txt). This additional check used GDB 17.1 on Linux under WSL with tracing enabled.

The archive requires Python 3.11 or later, NASM and GNU binutils. The supported Linux runtime uses glibc. Windows uses x86-64 MinGW binutils. The [installation guide](../../tools/INSTALL.md) describes the commands.
