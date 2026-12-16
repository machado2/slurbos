# Reproducing the compiler and kernel checks

Run the commands from the repository root. The [root build](../../build.py) requires Python 3.11 or later, NASM with reproducible object support and GNU binutils. Check that `ld -V` lists `i386pep` for the firmware build. The native Linux tests use the x86-64 glibc loader, libc and libm. The Windows tests use MinGW binutils including `as` and `dlltool`.

## Hosted and UEFI builds

```sh
python3 build.py --full-test
python3 compiler/tests/clean.py
```

On Windows run `python build.py --full-test`. The first command builds from the assembly seed, compares the self-hosted stages, runs the application and kernel tests, creates the compiler archive and writes `build/uefi/SlurbOS.iso`. The second command repeats the full build in two Linux source trees and compares ten artifacts. See [build outputs and checks](../../IMPLEMENTATION.md#release-checks). The [hosted suite](hosted.py) includes the real UEFI handoff against fake firmware, keyboard queue overflow, an assembly caller, storage corruption and recovery, stop and cancellation races, Ctrl+C at successive scheduling steps, shell transcript comparison and an interactive terminal test. On Linux the terminal test uses a pseudo-terminal. On Windows it uses a hidden console. Both press Ctrl+C during a spinner that never calls the kernel and during compilation, and check what typed input is kept. Every check runs with `SLURB_SCREEN=none`, and the shell transcripts compare the hash of the [test picture](../../programs/picture.slurb) with the one [screen.py](screen.py) computes. They also replay a scripted paint session and compare its frame with [paint.py](paint.py), a model of the paint program. Three sessions fill in the toolkit's form: with the pointer, with the keyboard alone and with Escape. Each compares the printed order and the frame with [form.py](form.py). Four sessions run the form and the tally in the compositor's windows, moving focus, moving and resizing windows, crashing the tally and closing it, and compare what is printed and the frame with [windows.py](windows.py). The full tier also shows the picture in a real window, reads it back from the window system with [window.py](window.py), sends the same paint session to the window as input and checks that the ticker's bar keeps moving. It fills in the form by pointer and by keyboard, comparing the window with the model before the last event. It then moves the focus between two windows of the compositor, crashes the tally and goes on with the form, comparing the window after each step, and closes the form. It then runs the terminal test again with a window, stopping the picture with Ctrl+C. On Windows the check moves the window off the real pointer first, where its monitor leaves room. While it waits for a frame, it tells the window again where the model has the pointer, because the window system makes up moves from a real pointer over the window. Moving the pointer over the window during the check still disturbs it. On Linux these window checks need an X11 `DISPLAY`. For everyday work, `--test` runs the quick tier instead: the shell transcripts, the interactive session and terminal checks, the native tools and all regression probes but three, in parallel, each limited to 30 seconds. It leaves out the language corpus, the hosted probes, and the provider trace, semantics and transfer contract probes, which take longer, some only when other checks run beside them. On a Linux development machine with GDB, run `python3 compiler/tests/debugger.py` to check a live breakpoint and the complete stack back to the native entry point.

## Hypervisor sessions

The runner copies the selected ISO into a fresh directory under `build` and records its SHA-256. Run each reference command twice for independent cold boots. Pass `--iso PATH` to use a saved image. The reference and extended sessions verify the loader markers, all shell bytes, ignored input after halt and a stable screen. The reference session uses [shell.in](shell.in) and [shell.out](shell.out). The separate `--repl` session uses the same [commands](repl.in) and [expected output](repl.out) as the hosted Slurb tests. It checks working directories, expressions, function and command definitions, saving, running a script and recovery from failed evaluation. The disk session also reopens a moved file and runs a saved text pipeline on changed input after reboot.

```sh
python kernel/tests/boot.py vmware
python kernel/tests/boot.py vmware --extra
python kernel/tests/boot.py vmware --repl
python kernel/tests/boot.py vmware --screen
python kernel/tests/boot.py vmware --paint
python kernel/tests/boot.py vmware --form
python kernel/tests/boot.py vmware --windows
python kernel/tests/boot.py virtualbox
python kernel/tests/boot.py virtualbox --extra
python kernel/tests/boot.py vmware --swap-only
python kernel/tests/boot.py vmware --disk --interrupt
python kernel/tests/boot.py vmware --disk --interrupt --smp 4
python kernel/tests/boot.py vmware --disk --smp 2 --disk-mib 16
python kernel/tests/boot.py vmware --disk --smp 8 --memory 5120 --disk-mib 256
```

The `--screen` session shows the test picture on the guest's framebuffer and compares a screenshot with it pixel for pixel. It stops the picture with Ctrl+C and checks that the console comes back, then lets a second picture end by itself. The `--paint` session turns on VMware's VNC server on 127.0.0.1 only, sends the paint session through a small [RFB client](vnc.py), compares the screenshot with the model and checks that the ticker's bar keeps moving. The `--form` session fills in the form through VNC, once by pointer and once by keyboard, and checks the screenshots, the printed orders and the frame hashes. The `--windows` session takes the same steps as the window check through VNC, comparing a screenshot after each, and checks the statuses and the last frame. VMware Workstation needs `vmrun` and `vmcli`. VirtualBox needs `VBoxManage`. Use `--interpreter` with VirtualBox to select its software engine. Only VMware exercises persistence here. The `--interrupt` session presses Ctrl+C during loops, sleeps, channel waits, file copies, compilation, multiprocessor jobs and shell evaluation, then checks the page count and that the commands still work. The runner creates new marked media exclusively inside each test directory. The 16 MiB option creates a legacy v3 volume. The 256 MiB option uses v4 and a separate paging extent. Both boot twice and check file contents, program execution, recovery and memory reclamation. A [native program](tickets.slurb) built inside the guest issues six file requests and verifies out-of-order collection, copy and cancellation. The paging-only check also boots with a damaged extent marker and compares the entire disk before and after that boot. Never attach a personal disk to this development image.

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

The clean machine uses a second directory of unpacked packages. Only this minimal userland and a source copy go into its initial RAM filesystem. It does not receive a Slurb compiler, generated objects, previous caches or the VirtualBox installation.

```sh
mkdir "$box/clean-packages" "$box/toolchain"
cd "$box/clean-packages"
apt-get download python3.14-minimal libpython3.14-stdlib python3-minimal binutils nasm \
  busybox-static libc6 libpython3.14-minimal libexpat1 zlib1g libbz2-1.0 libdb5.3t64 \
  libffi8 liblzma5 libncursesw6 libreadline8t64 libsqlite3-0 libtinfo6 libuuid1 libzstd1 \
  libbinutils libgcc-s1 libgprofng0 libstdc++6 binutils-common binutils-x86-64-linux-gnu \
  libc-gconv-modules-extra libssl3t64 libsframe3 libctf-nobfd0 libctf0 libjansson4 \
  openssl-provider-legacy
for f in *.deb; do dpkg-deb -x "$f" "$box/toolchain"; done
cd "$repo"
python3 compiler/tests/clean_vm.py --tools "$box/tools" --sysroot "$box/toolchain"
```

The launcher writes `sources.sha256`, `serial.log` and `verification/` under a new `build/clean-machine-*` directory. The guest drops to UID 1000 before starting the two source builds. The default timeout for both builds together is 7,200 seconds. Use `--timeout SECONDS` to change it. The guest drains the serial port before poweroff. A failed child, truncated or corrupt report, missing status or absent final digest report fails the check.

To exercise the resulting archive on a development host, run `python3 compiler/tests/installed.py` on Linux or `python compiler/tests/installed.py` on Windows. This extracts the local release in a temporary directory, runs the examples and tests an existing client with compatible and incompatible replacements of its library. The [compiler report](../../compiler/tests/evidence/README.md) includes both verdicts.

### VirtualBox through KVM

Use a Linux host with the kernel build tools for the selected headers, including Make and GCC. Build the driver in the extracted tree. The [runner](virtualbox_linux.py) loads it only in the disposable Linux guest. That guest uses the VirtualBox interpreter to boot the SlurbOS ISO directly.

```sh
(
  cd "$box"
  export LD_LIBRARY_PATH="$box/tools/usr/lib/x86_64-linux-gnu"
  make -j4 -C tools/usr/src/linux-headers-7.0.0-14-generic \
    M="$box/tools/usr/src/virtualbox-7.2.6" modules
)
python3 kernel/tests/virtualbox_linux.py --tools "$box/tools" --iso build/uefi/SlurbOS.iso --boot-timeout 720
```

The default run performs two reference boots and an extended session with a corrected typo, a 128-character command and scrolling. The command allows up to 720 seconds for firmware and kernel startup on the software interpreter. Without that option the limit is 300 seconds. It waits for each prompt before typing. It captures each screen before and after sending another command to the halted guest. The host checks the image hash in the serial stream, compares both reference screens, and checks all three transcripts. The generated init script, machine description, raw serial logs, normalized transcripts and PNG files stay under `build/virtualbox-kvm-*`. Use `--smoke` for a single reference session.

## Hosted endurance test

Run `python3 kernel/tests/endurance.py` on Linux or `python kernel/tests/endurance.py` on Windows. Each invocation starts a new kernel with a private RAM volume. The test generates commands and expected replies independently, compares every output byte and prints the transcript hash. Use `--kernel PATH` for a saved hosted executable and `--rounds 1024` for the longer run.

Each round submits deposits from eight clients, retries them after a separate unkeyed deposit and checks conflicting, stale and out-of-order identifiers. It also checks file request cleanup, concurrent reads, atomic copies and free-page accounting. Finally it fills the balance to 2,147,483,647, verifies that further deposits fail and replays the last receipt for every client.
