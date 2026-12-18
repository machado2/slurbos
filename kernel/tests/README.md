# Reproducing the compiler and kernel checks

Run the commands from the repository root. The [root build](../../build.slurb) requires NASM with reproducible object support and GNU binutils. Check that `ld -V` lists `i386pep` for the firmware build. The native Linux tests use the x86-64 glibc loader, libc and libm. The Windows tests use MinGW binutils including `as` and `dlltool`.

## Hosted and UEFI builds

First [bootstrap the driver](../../README.md#run-slurbos) and add its folder to your path. For a quick check of the VM runner without a hypervisor, run `slurb run kernel/tests/boot --self-test`. It checks screen and clock decoding, window titles, captions and speech framing.

```sh
slurb run . --full-test
slurb test compiler/tests/clean
```

On Windows run `slurb run . --full-test`. The first command builds from the assembly seed, compares the self-hosted stages, runs the application and kernel tests, creates the compiler archive and writes `build/uefi/SlurbOS.iso`. The second command repeats the full build in two Linux source trees and compares ten artifacts. See [build outputs and checks](../../IMPLEMENTATION.md#release-checks). The [hosted suite](hosted) includes the real UEFI handoff against fake firmware, keyboard queue overflow, an assembly caller, storage corruption and recovery, stop and cancellation races, Ctrl+C at successive scheduling steps, shell transcript comparison and an interactive terminal test. On Linux the terminal test uses a pseudo-terminal. On Windows it uses a hidden console. Both press Ctrl+C during a spinner that never calls the kernel and during compilation, and check what typed input is kept. Every check runs with `SLURB_SCREEN=none`, and the shell transcripts compare the hash of the [test picture](../../programs/picture.slurb) with the one [models/screen.slurb](models/screen.slurb) computes. They also replay a scripted paint session and compare its frame with [models/paint.slurb](models/paint.slurb), a model of the paint program. Three sessions fill in the toolkit's form: with the pointer, with the keyboard alone and with Escape. Each compares the printed order and the frame with [models/form.slurb](models/form.slurb). Four sessions run the form and the tally in the compositor's windows, moving focus, moving and resizing windows, crashing the tally and closing it, and compare what is printed and the frame with [models/windows.slurb](models/windows.slurb). The full tier also shows the picture in a real window, reads it back from the window system with [hosted/window.slurb](hosted/window.slurb), sends the same paint session to the window as input and checks that the ticker's bar keeps moving. It fills in the form by pointer and by keyboard, comparing the window with the model before the last event. It then moves the focus between two windows of the compositor, crashes the tally and goes on with the form, comparing the window after each step, and closes the form. It then runs the terminal test again with a window, stopping the picture with Ctrl+C. On Windows the check moves the window off the real pointer first, where its monitor leaves room. While it waits for a frame, it tells the window again where the model has the pointer, because the window system makes up moves from a real pointer over the window. Moving the pointer over the window during the check still disturbs it. On Linux these window checks need an X11 `DISPLAY`. For everyday work, `--test` runs the quick tier instead: the shell transcripts, the interactive session and terminal checks, the native tools and all regression probes but three, in parallel, each limited to 30 seconds. It leaves out the language corpus, the hosted probes, and the provider trace, semantics and transfer contract probes, which take longer, some only when other checks run beside them. On a Linux development machine with GDB, run `slurb run compiler/tests/debugger` to check a live breakpoint and the complete stack back to the native entry point.

## Graphics and GUI tests

The quick tier also runs the [desktop packages](../../desktop/README.md#verification) without a display. The [quick runner](../../desktop/../build.slurb) builds each shared library once per suite. Each test target compiles and runs in its own process with a private copy of its dependencies and a 30-second limit. The Windows quick tier uses NASM `-O1` on the test objects to bound assembly time. Full and regular builds retain the ordinary optimization settings. The suite also runs `--check window_service` and `--check drawing` in the hosted shell. These compare frame hashes, process outcomes and page counts for multi-window service behavior, client loss and document editing. The [drawing model](models/sketch.slurb) predicts the scaled line independently of the guest.

The full tier adds the optional scene library, mixed 3D and GUI overlay tests, exact preview frames and native window and document checks. These need the X11 runtime library on Linux in addition to a display. Run `slurb run desktop/tests preview` to render the local sample in two themes and `slurb run desktop/tests measure` for a separate submission-time comparison. The timed measurement is diagnostic and has no machine-specific threshold.

The [response harness](response/README.md) times the pencil in Draw under compilation, memory pressure, copies and software mixing. The full hosted checks replay its saved observations. Fresh VM timings and the two-host block-sharing experiment run separately. See the [D05 results](../../desktop/responsiveness.md).

## Hypervisor sessions

The runner copies the selected ISO into a fresh directory under `build` and records its SHA-256. Run each reference command twice for independent cold boots. Pass `--iso PATH` to use a saved image. The reference and extended sessions verify the loader markers, all shell bytes, ignored input after halt and a stable screen. The reference session uses [shell.in](shell.in) and [shell.out](shell.out). The separate `--repl` session uses the same [commands](repl.in) and [expected output](repl.out) as the hosted Slurb tests. It checks working directories, expressions, function and command definitions, saving, running a script and recovery from failed evaluation. The disk session also reopens a moved file and runs a saved text pipeline on changed input after reboot.

```sh
slurb run kernel/tests/boot vmware
slurb run kernel/tests/boot vmware --extra
slurb run kernel/tests/boot vmware --repl
slurb run kernel/tests/boot vmware --screen
slurb run kernel/tests/boot vmware --paint
slurb run kernel/tests/boot vmware --form
slurb run kernel/tests/boot vmware --windows
slurb run kernel/tests/boot vmware --draw
slurb run kernel/tests/boot vmware --studio
slurb run kernel/tests/boot vmware --picker --disk
slurb run kernel/tests/boot vmware --permissions
slurb run kernel/tests/boot vmware --offline
slurb run kernel/tests/boot vmware --lifecycle --disk
slurb run kernel/tests/boot vmware --accounts --disk
slurb run kernel/tests/boot vmware --startup
slurb run kernel/tests/boot vmware --disk --system
slurb run kernel/tests/boot vmware --clients
slurb run kernel/tests/boot vmware --desktop
slurb run kernel/tests/boot vmware --terminal
slurb run kernel/tests/boot vmware --modal --disk
slurb run kernel/tests/boot vmware --desktop --disk
slurb run kernel/tests/boot vmware --signin
slurb run kernel/tests/boot vmware --desk
slurb run kernel/tests/boot vmware --installed
slurb run kernel/tests/boot vmware --preferences --disk
slurb run kernel/tests/boot vmware --reader
slurb run kernel/tests/boot vmware --speech
slurb run kernel/tests/boot vmware --notifications
slurb run kernel/tests/boot vmware --enlargement
slurb run kernel/tests/boot vmware --workspace
slurb run kernel/tests/boot vmware --preview
slurb run kernel/tests/boot virtualbox
slurb run kernel/tests/boot virtualbox --extra
slurb run kernel/tests/boot vmware --swap-only
slurb run kernel/tests/boot vmware --disk --interrupt
slurb run kernel/tests/boot vmware --disk --interrupt --smp 4
slurb run kernel/tests/boot vmware --disk --smp 2 --disk-mib 16
slurb run kernel/tests/boot vmware --disk --smp 8 --memory 5120 --disk-mib 256
```

The `--screen` session shows the test picture on the guest's framebuffer and compares a screenshot with it pixel for pixel. It stops the picture with Ctrl+C and checks that the console comes back, then lets a second picture end by itself. The `--paint` session turns on VMware's VNC server on 127.0.0.1 only, sends the paint session through a small [RFB client](boot/vnc.slurb), compares the screenshot with the model and checks that the ticker's bar keeps moving. The `--form` session fills in the form through VNC, once by pointer and once by keyboard, and checks the screenshots, the printed orders and the frame hashes. The `--windows` session takes the same steps as the window check through VNC, comparing a screenshot after each, and checks the statuses and the last frame. The `--draw` session checks six frames, including the drawing after a counter crash, its saved state and a reopened file. It uses a disposable RAM filesystem.

`--desktop` selects Brazilian ABNT2, types “Pão de açúcar” on the physical keys, compares the result with the Slurb reference frame and reopens the selector. It opens Draw, launches the viewer beside it, rotates the cube, restores movable windows, snaps a title to the edge and closes both apps. It launches Coffee and its counter in the same session and checks page recovery after exiting. The [hosted checks](hosted) also cover denied launches, reusable slots, capture, crashes and a background service. Use `slurb run . --check desktop_session` with an existing hosted build. [Frame traces](../../desktop/verification.md#hosted-desktop-frames) compare damage and final pixels without a display.

Combine `--desktop` with `--disk` to reboot on a new disposable virtual disk. The second session verifies that setup is skipped and that the saved keyboard is still selected. It previews a change and cancels, exits to the shell, checks the original preference and compares free pages. With `--system` the disk is installed to open the desktop. The first session waits for it without typing a command and then chooses the shell, where the second boot must wait.

[Settings](boot/ui/preferences.slurb) uses `--preferences --disk` for two boots with live scale changes, a magnifier, clock checks, Portuguese, a large keyboard picker and persisted preferences. [Keyboard review](boot/ui/reader.slurb) uses `--reader` to inspect caption pixels while editing, changing the same file in Terminal, detecting a conflict, saving a copy and masking the lock screen. [Speech](boot/ui/speech.slurb) uses `--speech` to attach a private temporary COM2 pipe. It checks consent, interruption, explicit disconnect, lock and silence after unlocking. There is no voice playback in these tests. Run `slurb run desktop/reader --check` for local in-memory synthesis.

[Notifications](boot/ui/notifications.slurb) uses `--notifications` to save a file, revoke access, review and dismiss notices, enable Do not disturb at 200%, save a separate copy and lock the session. It tests the scaled panel, window buttons, Tasks, split and floating modes by clicking them. It compares the saved documents, free pages and an empty history in the next session.

[Enlargement](boot/ui/enlargement.slurb) uses `--enlargement` to launch Draw from the 200% Apps menu, open the 3D viewer beside it, choose a brush, paint a pixel, add a layer, undo both edits and rotate the cube. It checks that editing leaves the independent viewer unchanged and that closing both apps returns the free page count to its starting value.

`--workspace` starts Draw and the viewer in separate processes. The [workspace check](boot/ui/workspace.slurb) exercises the divider, focus, rotation, reset, expanded and restored panes, drawing, save, export and closing the apps. The hosted `slurb run . --check split_workspace` scripts compare whole frames and page counts, including the surviving form after a counter crash.

`--preview` compares separate programs with the [live preview](../../desktop/guest/README.md#live-preview). The test paints the same three dots and turns the cube by the same amount twice. The two Draw panes must match pixel for pixel. With independent programs the cube keeps its pattern even after Save. With live preview a held stroke stays in Draw and releasing the pointer transfers the finished picture to the cube before Save. The test also checks Undo and Redo at the changed angle, closes each process first in separate sessions and verifies the page count after each run.

[`--picker`](boot/ui/picker.slurb) starts Draw in Apps, cancels a first save, edits while the chooser is open and reopens the saved snapshot. A second window forces a conflict. It checks that Save As rejects a collision, preserves both drawings and exports a PNG. Import the PNG through the chooser, add a mark and save as a third drawing. With `--disk` the operator reopens all four files after a reboot. An independent reader checks the sector chains, the PNG and every saved pixel after each shutdown. Use `--disk-mib 16` with `--disk` for the shorter v3 headers.

`--studio` runs [the class-based drawing app](../../desktop/guest/README.md) in the guest. It checks invalid grants and atomic file replacement, draws, undoes and redoes a line, cancels closing a dirty window, switches between two pages and checks that the scratch page cannot use the granted files. It zooms, erases, restores the line, exports a PNG and saves a Slurb drawing. After reopening it compares a second PNG export against the first. It cancels and accepts Save As, checks both window titles, saves an edit into the copy, verifies the original bytes and reopens the copy. It also sends a five-layer document through two snapshot blocks, changes the active revision while the worker saves, checks the dirty marker and reopens the result. `--clients` first runs [the same form off screen](../../desktop/guest/snapshot.slurb), checks the PNG receipt, compares two files, refuses an overwrite and checks that the screen stayed unused. It then drives the class-based order form, counter and software 3D viewer. Both runs check page counts. The [client frames](boot/ui/clients.slurb) use the same pixel hashes as the native test `slurb run desktop/tests preview`. The compositor owns a 12 × 12 resize grip outside that comparison.

`--offline` uses the [application transcript](models/offline.slurb) to launch two programs with different private providers, check their initialization order, refuse transitive signature and effect mismatches, and exercise system fallback, explicit shared releases, copies, moves and index rebuilding. Run `slurb run . --check offline_applications` after the hosted build to check the same resolver without executing guest machine code.

[The release test](boot/lifecycle.slurb) uses `--lifecycle --disk` with a fresh scratch disk. It checks partial and timed-out imports, successful migration of incompatible saves, rollback, user separation, uninstallation, portable copies and the exact exported bytes after shutdown. See [the walkthrough](../../desktop/lifecycle.md). Add `--disk-mib 16` to exercise the older 31-byte path layout.

`--signin` checks account selection, rejected codes, lock and unlock with retained app pixels, sign-out and switching users. [`--desk`](boot/ui/desk.slurb) opens and saves files as a new user, rejects a duplicate name, cancels a picker, revokes a live grant, saves edits under another name, drops a second file into Text and checks clipboard operations. It reviews a file, cancels, approves it as read only and verifies one allowed launch and two denied launches. A second desktop session approves a folder for editing, includes a file added later, rejects an adjacent file and tests revocation. Both tests return to the shell and compare free pages.

[`--installed`](boot/ui/installed.slurb) launches a shared graphical application by pointer and keyboard, checks its private interface scale after clearing the index, excludes a console application and checks access to a private file.

[`--terminal`](boot/ui/terminal.slurb) hands a user's folder and variable to the graphical shell, uses history, evaluates Slurb, attempts an out-of-scope path and interrupts a multiline command. The [hosted scheduler test](terminal.slurb) also verifies the exact transcript and that detaching a terminal releases its shell. [`--modal --disk`](boot/ui/modal.slurb) runs the same sequence in the console editor and Terminal and checks both files after reboot. It checks a conflicting write from Text, Save as, read-only and discard. It hard-stops the guest with two outstanding drafts. After reboot, it checks that the saved files are intact, defers one recovery, restores from Terminal into the console editor, then changes the other file and restores its draft with the pointer in Text. Saving a new copy must leave the external change intact. The hosted test interrupts draft writes at four stages and exercises recovery of a deleted document. Omit `--disk` to run just the editing checks in memory.

For [task recovery](boot/ui/recovery.slurb), build the regular UEFI image on Linux and run `slurb run kernel/image/check recovery` from that checkout. This creates a separate image in `build/recovery/` that substitutes a stalled client for Coffee. Run `slurb run kernel/tests/boot vmware --iso build/recovery/SlurbOS.iso --recovery` from Windows. The test fills all four client slots, checks the ordinary close timeout, cancels a warning and confirms a second one. It then edits and saves in the surviving Text process, reads back `keeping` and compares free pages. The standard ISO never includes the stalled client.

[`--accounts --disk`](boot/accounts.slurb) boots three times on one fresh disk. The first boot sets up two accounts, approves a file and changes a code. The second starts locked, refuses the old code and launches with the saved approval. The runner then deletes the virtual machine's firmware storage. The third boot must treat the disk as foreign, admit only the operator and drop every approval. The raw disk is searched for the codes after each boot. `slurb run . --check saved_accounts` runs the same kernel code against simulated restarts and [edited records](accountcheck.slurb). `--check seals` compares SHA-256, HMAC and PBKDF2 with independent test vectors. `--check firmware` runs the loader's firmware calls against a [fake service table](handoff.asm).

[`--startup`](boot/startup.slurb) creates a system disk and boots it without an ISO. A separate kernel in `build/startup/` adds one shell command that divides by zero. The session crashes the shell, opens the recovery console, restarts and turns the machine off from inside. Between boots the runner updates the kernel, damages a file entry, the account table and then the volume marker. It compares every byte outside the volume. Add `--smp` or `--memory` to vary the machine. `--system` runs the plain `--disk`, `--accounts`, `--desktop`, `--modal` and `--preferences` sessions from a system disk. On the host, `slurb run . --check startup` and `--check damaged_volume` cover the recovery console, the `startup` command, a start which opens the desktop and [directory damage](damagecheck.slurb). `--check firmware` also feeds the loader 23 valid and altered partition tables.

`--permissions` installs and renames Draw, grants a directory, denies another file, saves through the worker, revokes access, reopens read-only and removes the installation. It then signs two users into a shared installation. It verifies that an identically named drawing and the 200% scale preference stay private, checks the toolbar pixels, logs out, revokes the approval and tries it again. `slurb run . --check application_sessions` exercises the console flow on a built host. [Kernel-level tests](permissions.slurb) additionally cover a running handle, changed code with matching header checksums, manual updates and a remount.

VMware Workstation needs `vmrun` and `vmcli`. VirtualBox needs `VBoxManage`. Use `--interpreter` with VirtualBox to select its software engine. Only VMware exercises persistence here. The `--interrupt` session presses Ctrl+C during loops, sleeps, channel waits, file copies, compilation, multiprocessor jobs and shell evaluation, then checks the page count and that the commands still work. The runner creates new marked media exclusively inside each test directory. The 16 MiB option creates a legacy v3 volume. The 256 MiB option uses v4 and a separate paging extent. Both boot twice and check file contents, program execution, recovery and memory reclamation. A [native program](tickets.slurb) built inside the guest issues six file requests and verifies out-of-order collection, copy and cancellation. The paging-only check also boots with a damaged extent marker and compares the entire disk before and after that boot. Never attach a personal disk to this development image.

## Isolated Linux test tools

The following additional recipes use an x86-64 Linux host with access to `/dev/kvm`. The tested host was Ubuntu 26.04. The versioned package names below describe that run. Use a kernel and matching headers from one archive. Preparing tools requires the packages or a local mirror. Once unpacked, the checks run offline. No host driver installation is involved.

```sh
repo=$PWD
box=$(mktemp -d)
mkdir "$box/packages" "$box/tools"
cd "$box/packages"
apt-get download busybox-static libaio1t64 libdaxctl1 libdw1t64 libelf1t64 libfdt1 \
  libibverbs1 libjpeg-turbo8 libndctl6 libnl-3-200 libnl-route-3-200 libnuma1 libpmem1 \
  librdmacm1t64 libslirp0 libtpms0 liburing2 linux-headers-7.0.0-14 \
  linux-headers-7.0.0-14-generic linux-image-7.0.0-14-generic qemu-system-common \
  qemu-system-data qemu-system-x86 seabios liblzf1 virtualbox virtualbox-dkms cpio libvpx12 \
  libogg0 libvorbisenc2 libvorbis0a
for f in *.deb; do dpkg-deb -x "$f" "$box/tools"; done
cd "$repo"
```

QEMU, cpio, SeaBIOS and the kernel are enough for the offline compiler check if QEMU's shared libraries are present. The extra packages supply the VirtualBox test. The launchers run under the current user. The outer VM has no network, disks or host mounts and exits after sending the evidence through its serial port.

### Offline compiler build

The clean machine uses a second directory of unpacked packages. Resolve dependencies against an empty package status file so libraries already installed on the host are included. The guest needs the glibc linker files for the seed driver, Xvfb for native windows and a private D-Bus session for accessibility and file chooser tests. Only this userland and a source copy go into its initial RAM filesystem. It does not receive a Slurb compiler, generated objects, previous caches or the VirtualBox installation.

```sh
mkdir "$box/clean-packages" "$box/toolchain"
cd "$box/clean-packages"
mkdir partial
touch "$box/empty-status"
apt-get -o Dir::State::status="$box/empty-status" -o Dir::Cache::archives="$PWD" \
  -o Debug::NoLocking=1 --no-install-recommends --download-only -y install \
  binutils nasm busybox-static libc6-dev libx11-6 xvfb xkb-data x11-xkb-utils \
  dbus-daemon dbus-bin at-spi2-core libglib2.0-bin
for f in *.deb; do dpkg-deb -x "$f" "$box/toolchain"; done
cd "$repo"
slurb run kernel/tests/machine clean --tools "$box/tools" --sysroot "$box/toolchain"
```

The launcher writes `sources.sha256`, `serial.log` and `verification/` under a new `build/clean-machine-*` directory. The guest drops to UID 1000 before starting the two source builds. The default timeout for both builds together is 7,200 seconds. Use `--timeout SECONDS` to change it. The guest drains the serial port before poweroff. A failed child, truncated or corrupt report, missing status or absent final digest report fails the check.

To exercise the resulting archive on a development host, run `slurb run compiler/tests/installed`. This extracts the local release in a temporary directory, runs the examples and tests an existing client with compatible and incompatible replacements of its library. The [compiler report](../../compiler/tests/evidence/README.md) includes both verdicts.

### VirtualBox through KVM

Use a Linux host with the kernel build tools for the selected headers, including Make and GCC. Build the driver in the extracted tree. The [runner](machine) loads it only in the disposable Linux guest. That guest uses the VirtualBox interpreter to boot the SlurbOS ISO directly.

```sh
(
  cd "$box"
  export LD_LIBRARY_PATH="$box/tools/usr/lib/x86_64-linux-gnu"
  make -j4 -C tools/usr/src/linux-headers-7.0.0-14-generic \
    M="$box/tools/usr/src/virtualbox-7.2.6" modules
)
slurb run kernel/tests/machine virtualbox --tools "$box/tools" --iso build/uefi/SlurbOS.iso --boot-timeout 720
```

The default run performs two reference boots and an extended session with a corrected typo, a 128-character command and scrolling. The command allows up to 720 seconds for firmware and kernel startup on the software interpreter. Without that option the limit is 300 seconds. It waits for each prompt before typing. It captures each screen before and after sending another command to the halted guest. The host checks the image hash in the serial stream, compares both reference screens, and checks all three transcripts. The generated init script, machine description, raw serial logs, normalized transcripts and PNG files stay under `build/virtualbox-kvm-*`. Use `--smoke` for a single reference session.

## Hosted endurance test

Run `slurb run kernel/tests/hosted endurance`. Each invocation starts a new kernel with a private RAM volume. The test generates commands and expected replies independently, compares every output byte and prints the transcript hash. Use `--kernel PATH` for a saved hosted executable and `--rounds 1024` for the longer run.

Each round submits deposits from eight clients, retries them after a separate unkeyed deposit and checks conflicting, stale and out-of-order identifiers. It also checks file request cleanup, concurrent reads, atomic copies and free-page accounting. Finally it fills the balance to 2,147,483,647, verifies that further deposits fail and replays the last receipt for every client.
