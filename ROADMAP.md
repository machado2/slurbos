# Slurb and SlurbOS roadmap

**The goal is an installable desktop operating system built in Slurb.** Users should be able to install SlurbOS on an empty disk, sign in, manage files, browse the web, communicate, work on documents, play media and recover from a failed update. Developers should be able to edit source in a Vim-style terminal editor, build and debug a program, then rebuild the operating system without leaving SlurbOS.

The distribution will include the kernel, drivers, system services, a command-line userland, a graphical desktop, everyday applications, developer tools, offline help and recovery media. The text console will remain usable when the graphical session is unavailable.

## Where we are

**19 December 2026.** The original K04 session was demonstrated on both hosts and in VMware and VirtualBox. The current [development profile](IMPLEMENTATION.md) extends the compiler and kernel beyond that baseline and includes an experimental [Slurb shell](programs/shell/README.md). See the [archived test results](kernel/tests/evidence/native/README.md) for the earlier machines and images exercised.

| Area | Working in the development profile | Still ahead |
| --- | --- | --- |
| Slurb | Reproducible bootstrap, application commands on Linux and Windows, classes, generics, moves, loans, typed error handling with selectable handlers, storage that is counted, released and reused, local children, OS threads, executors, mutexes and checked shared libraries with optional loading on first use on both systems. The hosted toolchain includes the [data library](language/library/README.md). SlurbOS can compile and link freestanding programs and rebuild its compiler | OS services, I/O, diagnostics, the remaining library packages and a complete SlurbOS development environment |
| Boot and devices | Checked UEFI handoff, kernel page tables, a 2 GiB user address space, copy-on-write and file mappings, shared memory, compression, encrypted swap, timer and keyboard interrupts and interrupt-driven IDE commands on marked scratch media | Broader device support, fully asynchronous paging and physical-machine testing |
| Shell and programs | Hierarchical volumes, queued file I/O with cancellation and atomic replacement, user-mode programs from a boot volume and files, timer scheduling on up to eight CPUs, handle rights, channels, service recovery with persistent receipts and per-program resource accounting | Login sessions, parallel kernel policy and general-purpose storage drivers |
| Desktop and distribution | [Multi-window compositor](IMPLEMENTATION.md#windows) and [shared Slurb apps](desktop/README.md) on SlurbOS, Linux and Windows. Smooth software 2D, programmable 3D, original glyphs, control classes, prioritized layout, Slurb drawings and PNG export | General guest package support, host integration, accessibility, desktop session, installation, updates and recovery |

## Delivery order

The [language plan](language/docs/roadmap.md) covers the compiler and libraries (M), the [kernel plan](kernel/roadmap.md) covers the core and devices (K), and the [desktop plan](desktop/roadmap.md) covers graphical applications and services (D). This roadmap defines the userland milestones (U) and release criteria for the distribution. Work can proceed in parallel as dependencies become available.

| Milestone | Status | What the milestone demonstrates |
| --- | --- | --- |
| M00–M02 · Language and seed | Verified on Linux and Windows | The native seed compiles the sample on both hosts. Two offline builds in a clean Linux VM reproduced [ten release artifacts](compiler/tests/evidence/README.md), including the compiler, hosted kernel and ISO. An independent Linux build matched all ten. |
| K00–K04 · Kernel MVP | Demonstrated | The [reference session](kernel/tests/shell.in) includes two Hello calls, file redirection and directory removal. A [firmware adapter](kernel/tests/handoff.asm) also verifies retries, malformed maps and failure returns. |
| M03–M08 · Compiler and runtime | Implemented for the x86-64 profiles | Stages 2 and 3 independently build the [edition corpus](compiler/tests/conformance/cases.txt) in debug and release modes. The driver checks library contracts before initialization, caches semantic and native output, builds versioned archives and emits native debug lines. The [implementation report](IMPLEMENTATION.md) documents the language surface, ABI and resource limits. |
| K05 · Memory | [Demand paging](IMPLEMENTATION.md#managing-user-memory) tested | Separate reservations, commitments and resident frames. Test copy-on-write, file generation checks, pressure, rollback, encrypted page replacement, protected sharing, heap shrink and fault cleanup. VMware tests reached physical addresses above 4 GiB. |
| K06–K08 · Time, storage and processes | Tested on virtual hardware | Timer, PS/2 and IDE interrupts, persistent volumes, guarded system calls, isolated faults, preemption with floating-point state, stack and heap growth, and cancellable reads, writes, truncations and file replacement. The [driver limits](IMPLEMENTATION.md#file-requests) describe the remaining synchronous paths. |
| K09–K12 · Services and scaling | Implemented for the VM test profile | Isolated service failure and recovery, bounded traces and wait chains, per-program CPU, memory and I/O accounting, durable retry across reboot and per-CPU work queues. `affinity FILE` verifies 256 resumes and 64 file requests across 16 workers. The boot processor serializes system calls and kernel policy. |
| M09 · Data, text, numerics and time | [Verified on Linux](compiler/tests/ledger/README.md) | The [ledger](language/library/ledger) streams exact balances in Brazilian Portuguese and English. The package includes collections, scalar regular expressions, statistics, calendars and a reader for installed zone files. |
| M10–M16 · Further Slurb libraries | Planned | Release the remaining standard libraries for Linux. Port the required interfaces to SlurbOS and test each against native SlurbOS services. |
| [U01–U03 · Command-line system](#command-line-userland) | U01–U03 prototypes | Run a program, use Slurb at the prompt, filter directory and text data, define commands and save scripts. [Accounts and approvals](desktop/permissions.md#saved-accounts-and-approvals) survive a restart. SlurbOS [starts from its own virtual disk](IMPLEMENTATION.md#starting-from-a-disk) and shuts down cleanly. General job control and the full-screen editor remain open. |
| [U04–U05 · Services and development](#system-services-and-development-tools) | Partial | [Build and test single-module programs](IMPLEMENTATION.md#building-programs-in-slurbos) and verify compiler self-hosting in the guest. Device services, networking, debugging and image creation remain open. |
| [D00–D05 · Graphical desktop](desktop/roadmap.md) | D04 underway | Extend the [software renderer](desktop/rendering.md) and qualify [Slurb-drawn controls](desktop/toolkit.md) in [independent panels](desktop/presentation.md), native windows and the SlurbOS workspace. Exercise [file grants and task recovery](desktop/desk/README.md) alongside the [application lifecycle](desktop/lifecycle.md). Extend [Terminal](desktop/desk/README.md#use-terminal), settings and accessible navigation. |
| [Everyday applications](#everyday-applications) | Planned | Complete the workflows below with the software supplied by the distribution. |
| [Complete distribution](#distribution-release-criteria) | Planned | Install, use, update, repair and rebuild the system on a clean target. |

## Command-line userland

### U01 · Boot into a user session

After K07 and K08, load the system from disk and start the first user-space process. It mounts persistent volumes, starts essential services and offers a console login. Provide local accounts, home directories and a small recovery console for startup failures.

Define the SlurbOS executable format, process entry and system call interface. Supply a native runtime and libraries for files, directories, terminal control, pipes, process launch, wait and exit status. Give each program arguments, a working directory, environment variables and standard input, output and error streams.

**Acceptance.** Boot from a system volume, sign in as two different users, verify private files stay private, restart a failed shell and shut down cleanly. Reboot and verify that the files and settings survive.

**In the test image.** [Saved accounts](desktop/permissions.md#saved-accounts-and-approvals) cover the two-user sign-in and the reboot. The [system disk check](kernel/tests/boot/startup.slurb) starts without the ISO. It signs in two users, keeps their files private, crashes and restarts the shell, reboots, repairs a damaged directory and turns the machine off. Configurable service startup is part of U04. Installing from inside SlurbOS belongs to the [distribution](#distribution-release-criteria).

### U02 · Shell and base utilities

The [prototype](programs/shell/README.md) runs in user space on the boot console and inside [Terminal](desktop/desk/README.md#use-terminal). It uses the Slurb compiler for expressions, statements and typed command declarations. File commands accept literal names and explicit braced values. The current session supports a working directory, history, completion, directory patterns, structured results, buffered text pipelines and saving checked scripts. The [shared transcript](kernel/tests/repl.out) exercises both command and language input.

Integrate the shell with U01. Extend the interactive runtime, provide general streams between programs, propagate exit status and cancellation, and add foreground and background job control. Keep the session's working directory and grants consistent across launches. Decide which remaining utilities need separate programs as their Slurb library interfaces become available.

| Purpose | Current and proposed commands |
| --- | --- |
| Navigate and manage files | `pwd`, `cd`, `list`, `tree`, `mkdir`, `rmdir`, `touch`, `copy`, `move`, `remove`, `compare`, `ln`, `stat`, `find` |
| Inspect and transform text | `echo`, `read`, `lines`, `find`, `sort`, `unique`, `count`, `save`, `less`, `head`, `tail`, `cut`, `diff`, `patch` |
| Control jobs and inspect resources | `ps`, `top`, `jobs`, `fg`, `bg`, `kill`, `mem`, `df`, `du`, `mount`, `umount` |
| Manage sessions and get help | `whoami`, `id`, `passwd`, `env`, `date`, `clear`, `help`, `man`, `logout`, `reboot`, `halt` |
| Package and verify files | `tar`, `gzip`, `zip`, `unzip`, `sha256sum` |

Document the command syntax and exit codes for each utility. Include built-in help and tests. File access follows the caller's granted rights.

**Acceptance.** Run `cat notes.txt | grep TODO | sort > tasks.txt` from a prompt and a script. Check the result after reboot. Interrupt a long pipeline, inspect a background job and verify that a failed command reports an error without terminating the session.

### U03 · Vim-style terminal editor

Build a keyboard-driven editor in Slurb that works on the text console before the graphical desktop exists. Start with full-screen redraw, cursor movement, scrolling, UTF-8 text, line endings and safe file replacement. Add Normal, Insert, Visual and command-line modes, motions and counts, delete, change, yank, paste, undo, redo, search, substitution, multiple buffers, split views and Slurb syntax highlighting.

**In the guest.** Try [edit and view](desktop/desk/README.md#edit-in-the-console-or-terminal) at the console and in Terminal. [The disk test](kernel/tests/boot/ui/modal.slurb) compares both results after reboot and exercises an external change while Text is open.

**Acceptance.** Open a source file, enter Insert mode with `i`, edit a line, press Escape, search with `/`, repeat a change, undo it and save with `:wq`. Reopen the file after reboot. Exercise `:q!`, a read-only file, a full disk and recovery of unsaved changes after a crash. Repeat the same editing script in the graphical terminal once D04 is available.

## System services and development tools

### U04 · Devices, networking and administration

Build on K06–K09. Provide service startup, status and restart, logs, scheduled tasks, device discovery, removable media, power management, audio, printing and network configuration. Start with supported VM devices. Add Ethernet, Wi-Fi, address configuration, DNS, time synchronization, TCP/IP, TLS, downloads, remote login and file transfer as drivers and libraries become available. Supply command-line diagnostics and clients such as `ping`, `curl`, `ssh` and `scp`.

**Acceptance.** Connect to a test network, resolve a name, start a download over HTTPS and disconnect mid-transfer. Keep editing locally, reconnect, resume the download and verify its checksum. Restart a failed service, inspect its log and verify that unrelated sessions keep working.

### U05 · Develop SlurbOS on SlurbOS

Provide the compiler, assembler, linker, build and test tools, debugger, profiler, version control, API documentation and image builder on SlurbOS. Write the tools in Slurb. NASM, GNU binutils and Git stay on the development host and are never ported or bundled. Start with the interfaces needed by the compiler and user programs. Linux remains the primary platform for developing and validating the full language.

**Acceptance.** From a clean SlurbOS account, check out the sources, edit Hello with the U03 editor, build it, set a breakpoint, run its tests and launch it as a separate process. Rebuild the compiler and produce a bootable SlurbOS image inside the guest. Boot that image in a second VM and run the reference session.

## Everyday applications

Start with the file manager, terminal, graphical editor and settings in D04. Add local document, image and media tools as the format libraries and device services become available. Bring up the browser and communication clients against U04 networking. Basic file management, editing, local media, development and help must remain available offline.

The following is the proposed software inventory for the complete distribution. Each row has a user task that the shipped programs must support. The [source rule](#original-work-only) covers every program here, including the browser engine, media codecs and document formats. Support for each format grows with the project's own readers and writers.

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
5. **Qualify the release.** Test the same release on VMware, VirtualBox and the physical machines listed as supported. Publish installation and recovery instructions, hardware and driver coverage, an inventory confirming the [source rule](#original-work-only), checksums, known limitations and reproducible test results.

## Working rules

### Original work only

Everything in this repository and in a release is written for this project and covered by the [MIT License](LICENSE). No file may need another license or a third-party notice.

- Implement published standards from their text. Copy no code, tables, fonts, certificate lists, time-zone data, sample files or test vectors from elsewhere.
- Add no data derived from the Unicode Character Database or the Common Locale Data Repository.
- Use libraries and services already installed on the host through their public interfaces. Never bundle them.
- Test against independent programs installed on the test machine. Generate inputs and expected results while the test runs and keep only the project's own files.
- When a feature cannot meet these rules, leave it out or reduce its scope. Raise any exception with the project owner before adding a file.

### Development

- Keep the seed small and synchronous. Develop the compiler in Slurb and extend the assembly bootstrap only when the next compiler build requires it.
- Keep the shell, command parsing, memory policy and kernel logic in Slurb. Limit architecture-specific assembly to bootstrap, entry, context and hardware operations that Slurb cannot express yet.
- Develop the language and standard library on Linux x86-64. Run the hosted kernel tests on Linux and Windows. Keep separate VMware and VirtualBox boot logs and settings with the common ISO hash.
- Give each target an explicit ABI and metadata identity. Fail a build that binds an incompatible platform implementation. Check the freestanding image for accidental references to either host.
- Keep evidence for successful and failed cases with each milestone. Test firmware handoff, interactive input and program execution independently from the hosted runs.
