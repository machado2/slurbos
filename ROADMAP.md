# Slurb and SlurbOS roadmap

**The goal is an installable desktop operating system built in Slurb.** Users should be able to install SlurbOS on an empty disk, sign in, manage files, browse the web, communicate, work on documents, play media and recover from a failed update. Developers should be able to edit source in a Vim-style terminal editor, build and debug a program, then rebuild the operating system without leaving SlurbOS.

The distribution will include the kernel, drivers, system services, a command-line userland, a graphical desktop, everyday applications, developer tools, offline help and recovery media. The text console will remain usable when the graphical session is unavailable.

## Where we are

**14 December 2026.** The original K04 session still runs on both hosts and in VMware and VirtualBox. The current [development profile](IMPLEMENTATION.md) extends the compiler and kernel beyond that baseline. See [recent test results](kernel/tests/evidence/native/README.md) for the machines and image actually exercised.

| Area | Working in the development profile | Still ahead |
| --- | --- | --- |
| Slurb | Reproducible bootstrap, application commands on Linux and Windows, classes, generics, moves, loans, typed error handling with selectable handlers, storage that is counted, released and reused, local children, OS threads, executors, mutexes and checked shared libraries with optional loading on first use on both systems. SlurbOS can compile and link freestanding programs and rebuild its compiler | The standard libraries beyond the edition's foundation and a complete SlurbOS development environment |
| Boot and devices | Kernel page tables, 2 GiB process address spaces, copy-on-write snapshots, private and shared file mappings with queued writeback, protected shared memory, bounded compression and resizable encrypted swap, timer IRQs, scheduled IDE reads, writes and truncations and a marked scratch-disk format for VM tests | Interrupt-driven disk I/O and broader hardware support |
| Shell and programs | Extended shell, hierarchical volumes with up to 2,048 entries and positional file I/O, an executable loader with a boot volume and programs installed in files, user-mode processes whose stack and heap grow, scheduled by timer on up to eight CPUs, handles with rights, channels that carry handles and outlive a command, and isolated checksum requests | User sessions, asynchronous file APIs, a kernel core on more than one CPU, stateful service recovery and diagnostics |
| Desktop and distribution | Keyboard and framebuffer console | Application framework, graphical desktop, installation, updates and recovery |

## Delivery order

The [language plan](language/docs/roadmap.md) covers the compiler and libraries (M), the [kernel plan](kernel/roadmap.md) covers the core and devices (K), and the [desktop plan](desktop/roadmap.md) covers graphical applications and services (D). This roadmap defines the userland milestones (U) and release criteria for the distribution. Work can proceed in parallel as dependencies become available.

| Milestone | Status | What the milestone demonstrates |
| --- | --- | --- |
| M00–M02 · Language and seed | Working locally | The native seed compiles the sample on both hosts. Two isolated source builds on Linux agree on the sample, compiler, hosted kernel and ISO. Clean-machine release qualification remains open. |
| K00–K04 · Kernel MVP | Demonstrated | The original session ran Hello twice and halted on all four targets. The [current session](kernel/tests/shell.in) also tests file redirection and directory removal. Further fault injection remains open. |
| M03–M08 · Compiler and runtime | Implemented with limits | The self-hosted compiler and its runtime build and run the edition's programs on Linux and Windows: owned data, loans, pattern matching, drops, errors and traces, generics with one shared body each, interfaces, closures, stackful tasks, threads, executors, mutexes, files, text and containers. Shared libraries are checked against their clients before any initializer runs, as ELF libraries and as DLLs. Every behavioral case and every section of the specification maps to a fixture or a tagged test, and the suite records outcomes and timings, compares library ABIs and builds an installable archive. The [implementation report](IMPLEMENTATION.md) lists the remaining limits. Text operations use UTF-8 bytes and Unicode scalars without property tables. Clean-machine qualification remains open. |
| K05 · Memory | [Demand paging](IMPLEMENTATION.md#managing-user-memory) tested | Separate reservations, commitments and resident frames. Test copy-on-write, file generation checks, pressure, rollback, encrypted page replacement, protected sharing, heap shrink and fault cleanup. VMware tests reached physical addresses above 4 GiB. |
| K06–K08 · Time, storage and processes | Partial | VMware tests exercise timer interrupts, disk persistence, contained user faults, a loader that refuses malformed executables, programs run from the boot volume and from files, processes preempted by the timer with their floating-point state kept apart, stacks that grow on faults, heaps that grow on request, and handle and right checks on every system call. Larger volumes, unrestricted streaming and general device support remain open. |
| K09–K12 · Services and scaling | Experiments | An isolated checksum worker, a request trace, per-program accounting, explained request stalls, a background disk scrub, a persistent ledger recovered at each commit step, a client and a service on bounded channels with an explained stall, a resident service reached through a channel handed to each caller, and up to seven worker CPUs that run processes and one batched work queue exercise selected mechanisms. VMware shows two CPUs completing the digest bench and a pair of busy processes faster than one. |
| M09–M16 · Slurb libraries | Planned | Release the standard libraries for Linux. Port the required interfaces to SlurbOS and test each against native SlurbOS services. |
| [U01–U03 · Command-line system](#command-line-userland) | Planned | Log in, run programs from disk, compose commands and edit persistent files in a full-screen terminal. |
| [U04–U05 · Services and development](#system-services-and-development-tools) | Partial | [Build and test single-module programs](IMPLEMENTATION.md#building-programs-in-slurbos) and verify compiler self-hosting in the guest. Device services, networking, debugging and image creation remain open. |
| [D00–D05 · Graphical desktop](desktop/roadmap.md) | Planned | Build the display and input services, application lifecycle, windows, file manager and accessible desktop session. |
| [Everyday applications](#everyday-applications) | Planned | Complete the workflows below with the software supplied by the distribution. |
| [Complete distribution](#distribution-release-criteria) | Planned | Install, use, update, repair and rebuild the system on a clean target. |

## Command-line userland

### U01 · Boot into a user session

After K07 and K08, load the system from disk and start the first user-space process. It mounts persistent volumes, starts essential services and offers a console login. Provide local accounts, home directories and a small recovery console for startup failures.

Define the SlurbOS executable format, process entry and system call interface. Supply a native runtime and libraries for files, directories, terminal control, pipes, process launch, wait and exit status. Give each program arguments, a working directory, environment variables and standard input, output and error streams.

**Acceptance.** Boot from a system volume, sign in as two different users, verify private files stay private, restart a failed shell and shut down cleanly. Reboot and verify that the files and settings survive.

### U02 · Shell and base utilities

Build a user-space shell on U01. Support quoting, variables, wildcards, history, completion, redirection, pipelines, scripts, foreground and background jobs, interruption and exit status. Keep operations that change the shell's own state, such as `cd`, in the shell. Ship ordinary utilities as separate programs.

| Purpose | Planned commands |
| --- | --- |
| Navigate and manage files | `pwd`, `cd`, `ls`, `tree`, `mkdir`, `rmdir`, `touch`, `cp`, `mv`, `rm`, `ln`, `stat`, `find` |
| Inspect and transform text | `echo`, `printf`, `cat`, `less`, `head`, `tail`, `grep`, `sort`, `uniq`, `cut`, `wc`, `diff`, `patch`, `sed`, `awk` |
| Control jobs and inspect resources | `ps`, `top`, `jobs`, `fg`, `bg`, `kill`, `mem`, `df`, `du`, `mount`, `umount` |
| Manage sessions and get help | `whoami`, `id`, `passwd`, `env`, `date`, `clear`, `help`, `man`, `logout`, `reboot`, `halt` |
| Package and verify files | `tar`, `gzip`, `zip`, `unzip`, `sha256sum` |

Document the command syntax and exit codes for each utility. Include built-in help and tests. File access follows the caller's granted rights.

**Acceptance.** Run `cat notes.txt | grep TODO | sort > tasks.txt` from a prompt and a script. Check the result after reboot. Interrupt a long pipeline, inspect a background job and verify that a failed command reports an error without terminating the session.

### U03 · Vim-style terminal editor

Build a keyboard-driven editor in Slurb that works on the text console before the graphical desktop exists. Start with full-screen redraw, cursor movement, scrolling, UTF-8 text, line endings and safe file replacement. Add Normal, Insert, Visual and command-line modes, motions and counts, delete, change, yank, paste, undo, redo, search, substitution, multiple buffers, split views and Slurb syntax highlighting.

**Acceptance.** Open a source file, enter Insert mode with `i`, edit a line, press Escape, search with `/`, repeat a change, undo it and save with `:wq`. Reopen the file after reboot. Exercise `:q!`, a read-only file, a full disk and recovery of unsaved changes after a crash. Repeat the same editing script in the graphical terminal once D04 is available.

## System services and development tools

### U04 · Devices, networking and administration

Build on K06–K09. Provide service startup, status and restart, logs, scheduled tasks, device discovery, removable media, power management, audio, printing and network configuration. Start with supported VM devices. Add Ethernet, Wi-Fi, address configuration, DNS, time synchronization, TCP/IP, TLS, downloads, remote login and file transfer as drivers and libraries become available. Supply command-line diagnostics and clients such as `ping`, `curl`, `ssh` and `scp`.

**Acceptance.** Connect to a test network, resolve a name, start a download over HTTPS and disconnect mid-transfer. Keep editing locally, reconnect, resume the download and verify its checksum. Restart a failed service, inspect its log and verify that unrelated sessions keep working.

### U05 · Develop SlurbOS on SlurbOS

Bring the compiler, assembler, linker, build and test tools, debugger, profiler, version control, API documentation and image builder to SlurbOS. Start with the interfaces needed by the compiler and user programs. Linux remains the primary platform for developing and validating the full language.

**Acceptance.** From a clean SlurbOS account, check out the sources, edit Hello with the U03 editor, build it, set a breakpoint, run its tests and launch it as a separate process. Rebuild the compiler and produce a bootable SlurbOS image inside the guest. Boot that image in a second VM and run the reference session.

## Everyday applications

Start with the file manager, terminal, graphical editor and settings in D04. Add local document, image and media tools as the format libraries and device services become available. Bring up the browser and communication clients against U04 networking. Basic file management, editing, local media, development and help must remain available offline.

The following is the proposed software inventory for the complete distribution. Each row has a user task that the shipped programs must support.

| Area | Programs and features to ship | Acceptance task |
| --- | --- | --- |
| Desktop essentials | Graphical login, launcher, panel, window switcher, notifications, clipboard, terminal emulator and settings | Open several windows, switch with the keyboard, copy text between applications, lock the session and sign back in. |
| Files and storage | File manager, search, trash, archive manager, disk utility, removable media and backup manager | Find a document, compress it, copy it to removable storage, eject the volume and restore a deleted copy. |
| Text and notes | Vim-style terminal editor, simple graphical text editor, notes and a file comparison tool | Edit the same UTF-8 file in both editors, compare revisions and recover an unsaved note. |
| Office and documents | Word processor, spreadsheet, presentations, PDF and document viewer, print preview and print queue | Write a report with a chart, present it, export a PDF and print selected pages. |
| Web and communication | Web browser, download manager, email, contacts, calendar, messaging and audio/video calls | Browse a site, save an attachment, schedule a meeting and join it with explicit microphone and camera access. |
| Graphics and capture | Image viewer, photo organizer, paint and image editor, screenshot tool, camera and scanner | Capture a window, crop and annotate the image, save it and insert it into a document. |
| Audio and video | Music and video players, playlists, subtitles, audio recorder, mixer and device selection | Play a subtitled video, change outputs and record a clip while another application is busy. |
| Daily utilities | Calculator, clock, alarms, timers, tasks, character map, font viewer and offline help | Schedule a reminder, look up a character and find a command's documentation without a network connection. |
| Administration | Account and permission settings, task manager, service and log viewers, network settings, application manager and system updater | Diagnose a stalled app, stop it, review its grants and roll back a failed update. |
| Development | Terminal, editor, Slurb SDK, debugger, profiler, version control and source browser | Build and debug a graphical application, then launch it from the desktop. |

The [desktop milestones](desktop/roadmap.md) define the common graphical services and application lifecycle. Each application must support keyboard operation, accessible controls, clear errors and the same [local permission rules](desktop/permissions.md). Track file formats, protocol support and compatibility tests separately for each program.

## Distribution release criteria

The complete release brings together the kernel, userland, desktop and application inventory. Run the following sequence on a fresh installation and publish the results alongside the image.

1. **Install and boot.** Boot live UEFI media, inspect disks, explicitly select a blank target, install offline, create a local account, choose language, keyboard and time zone, remove the media and boot from disk.
2. **Use the system.** Complete the U01–U05 checks and every application task above. Repeat essential tasks with keyboard-only navigation, display scaling, high contrast and a screen reader. Verify that a second user cannot read the first user's private state.
3. **Manage software.** Copy, launch, move, manually update and remove applications offline. Verify that copies start without inherited grants, an approved replacement can retain selected grants and each user and release has separate private data. An optional catalog can aid discovery. Direct launch must survive its absence.
4. **Recover.** Back up personal files, interrupt a system update, boot the previous working release, restore a file and repair the installation from recovery media. Verify the user's documents after each step.
5. **Qualify the release.** Test the same release on VMware, VirtualBox and the physical machines listed as supported. Publish installation and recovery instructions, hardware and driver coverage, a software inventory, checksums, known limitations and reproducible test results.

## Working rules

- Keep the seed small and synchronous. Develop the compiler in Slurb and extend the assembly bootstrap only when the next compiler build requires it.
- Keep the shell, command parsing, memory policy and kernel logic in Slurb. Limit architecture-specific assembly to bootstrap, entry, context and hardware operations that Slurb cannot express yet.
- Develop the language and standard library on Linux x86-64. Run the hosted kernel tests on Linux and Windows. Keep separate VMware and VirtualBox boot logs and settings with the common ISO hash.
- Give each target an explicit ABI and metadata identity. Fail a build that binds an incompatible platform implementation. Check the freestanding image for accidental references to either host.
- Keep evidence for successful and failed cases with each milestone. Test firmware handoff, interactive input and program execution independently from the hosted runs.
