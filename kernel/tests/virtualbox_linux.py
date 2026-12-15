"""Run the K04 VirtualBox scenarios inside a disposable Linux/KVM guest.

Use an unpacked Ubuntu 26.04 tool directory with a built vboxdrv.ko.
The module is loaded only by the temporary guest. The two VMs have no
network adapter, shared folder, or writable disk. See kernel/tests/README.md.
"""
import argparse
import base64
from hashlib import sha256
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile

import boot


INIT = r"""#!/bin/busybox sh
/bin/busybox --install -s /bin
mount -t proc proc /proc
mount -t sysfs sys /sys
mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/shm /dev/pts
mount -t tmpfs tmpfs /dev/shm
mount -t devpts devpts /dev/pts
export HOME=/root PATH=/usr/lib/virtualbox:/bin:/usr/bin
export VBOX_USER_HOME=/root/.config/VirtualBox VBOX_APP_HOME=/usr/lib/virtualbox
export VBOX_LOG_DEST=nofile
mkdir -p "$VBOX_USER_HOME"
fail() {
    echo 'FAILED SCENARIO'
    tail -c 2048 /COM1.log
    tail -50 '/root/VirtualBox VMs/SlurbOS/Logs/VBox.log'
    poweroff -f
}
v() { VBoxManage "$@" || fail; }
ctl() { v controlvm SlurbOS "$@"; }
insmod /vboxdrv.ko || fail
v --version
sha256sum /SlurbOS.iso
v createvm --name SlurbOS --ostype Other_64 --register
v modifyvm SlurbOS --cpus 1 --memory 256 --vram 16 --firmware efi64 --graphicscontroller vmsvga \
    --nic1 none --boot1 dvd --boot2 none --boot3 none --boot4 none --keyboard ps2 \
    --uart1 0x3f8 4 --uartmode1 file /COM1.log --vm-execution-engine interpreter
v storagectl SlurbOS --name IDE --add ide
v storageattach SlurbOS --storagectl IDE --type dvddrive --port 0 --device 0 --medium /SlurbOS.iso
v showvminfo SlurbOS --machinereadable
start() {
    echo "COLD BOOT $1"
    v startvm SlurbOS --type headless
    n=0
    until grep -q 'SlurbOS kernel' /COM1.log 2>/dev/null; do
        sleep 1
        n=$((n+1))
        if [ $((n%30)) -eq 0 ]; then echo "Waiting for the kernel, $n s"; fi
        [ "$n" -lt "$boot_limit" ] || fail
    done
}
prompt() {
    n=0
    while [ "$(grep -c '^> ' /COM1.log)" -lt "$1" ]; do
        sleep 0.25
        n=$((n+1))
        [ "$n" -lt 120 ] || fail
    done
}
finish() {
    n=0
    until grep -q '^halted' /COM1.log; do
        sleep 1
        n=$((n+1))
        [ "$n" -lt 30 ] || fail
    done
    ctl screenshotpng /screen.png
    ctl keyboardputstring hello
    ctl keyboardputscancode 1c 9c
    sleep 1
    ctl screenshotpng /after.png
    cmp /screen.png /after.png || fail
    echo "START SERIAL $1"
    base64 /COM1.log
    echo "END SERIAL $1"
    echo "START SCREEN $1"
    base64 /screen.png
    echo "END SCREEN $1"
    ctl poweroff
    sleep 2
    mv /COM1.log /COM1-$1.log
}
"""


def script(scenarios, boot_timeout=300):
    commands = [INIT, f"boot_limit={boot_timeout}"]
    for number, extra in enumerate(scenarios, 1):
        commands.append(f"start {number}")
        for row, line in enumerate(boot.scenario(extra)[0], 1):
            commands.append(f"prompt {row}")
            for index, part in enumerate(line.split("\b")):
                if index:
                    commands.append("ctl keyboardputscancode 0e 8e")
                for pos in range(0, len(part), 8):
                    commands.append("ctl keyboardputstring " + shlex.quote(part[pos:pos + 8]))
                    commands.append("sleep 0.15")
            commands.append("ctl keyboardputscancode 1c 9c")
        commands.append(f"finish {number}")
    return "\n".join(commands + ["echo 'TEST COMPLETE'", "poweroff -f", ""])


def initramfs(root, tools, iso, init, env):
    """Bundle the interpreter, firmware, driver and the exact SlurbOS image."""
    for name in ("bin", "dev", "etc", "proc", "run", "root", "sys", "tmp", "usr/lib", "var/tmp"):
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "init").write_text(init)
    (root / "init").chmod(0o755)
    (root / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\n")
    (root / "etc/group").write_text("root:x:0:\n")
    (root / "etc/hosts").write_text("127.0.0.1 localhost\n")
    (root / "etc/nsswitch.conf").write_text("passwd: files\ngroup: files\nhosts: files\n")
    shutil.copy2(iso, root / "SlurbOS.iso")
    shutil.copy2(tools / "usr/bin/busybox", root / "bin/busybox")
    (module,) = tools.glob("usr/src/virtualbox-*/vboxdrv/vboxdrv.ko")
    shutil.copy2(module, root / "vboxdrv.ko")
    vbox = tools / "usr/lib/virtualbox"
    shutil.copytree(vbox, root / "usr/lib/virtualbox", symlinks=True)
    emit = {"VBoxManage", "VBoxHeadless", "VBoxHeadless.so", "VBoxSVC", "VBoxVMM.so", "VBoxDD.so",
            "VBoxDD2.so", "VBoxRT.so", "VBoxXPCOM.so", "VBoxXPCOMIPCD.so", "VBoxVMMPreload.so"}
    objects = [vbox / name for name in sorted(emit)] + sorted((vbox / "components").glob("*.so"))
    search = dict(env, LD_LIBRARY_PATH=f"{vbox}:{env['LD_LIBRARY_PATH']}")
    for obj in objects:
        libs = subprocess.check_output(["ldd", obj], env=search, text=True)
        for line in libs.splitlines():
            if "not found" in line:
                raise RuntimeError(f"{obj.name} missing dependency {line.strip()}")
            path = line.rsplit(" => ", 1)[-1].strip().split(" (0x")[0]
            if not path.startswith("/"):
                continue
            src = Path(path)
            dst = root / (src.relative_to(tools) if src.is_relative_to(tools) else src.relative_to("/"))
            if not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
    # glibc's default search on Ubuntu includes /lib/x86_64-linux-gnu.
    if not (root / "lib").exists():
        (root / "lib").symlink_to("usr/lib")
    path = root.parent / "initrd.cpio"
    names = b"".join(os.fsencode(p.relative_to(root)) + b"\0" for p in sorted(root.rglob("*")))
    with path.open("wb") as stream:
        subprocess.run([tools / "usr/bin/cpio", "--null", "-o", "-H", "newc", "--owner=0:0", "--quiet"],
                       cwd=root, input=names, stdout=stream, check=True, env=env)
    return path


def extract(folder, scenarios):
    output = (folder / "qemu.log").read_bytes().replace(b"\r", b"")
    digest = (folder / "iso.sha256").read_text().strip().encode()
    if digest + b"  /SlurbOS.iso" not in output or b"TEST COMPLETE" not in output:
        raise RuntimeError(f"Incomplete VirtualBox run. Check {folder / 'qemu.log'}")
    for number, extra in enumerate(scenarios, 1):
        for kind, filename in (("SERIAL", f"COM1-{number}.log"), ("SCREEN", f"screen-{number}.png")):
            label = f"{kind} {number}".encode()
            data = output.split(b"START " + label + b"\n", 1)[1].split(b"END " + label, 1)[0]
            (folder / filename).write_bytes(base64.b64decode(b"".join(data.split()), validate=True))
        text = boot.transcript(folder / f"COM1-{number}.log", boot.scenario(extra)[1])
        (folder / f"boot-{number}.log").write_bytes(text)
        if not (folder / f"screen-{number}.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            raise AssertionError("missing guest screenshot")
    if len(scenarios) > 1 and (folder / "screen-1.png").read_bytes() != (folder / "screen-2.png").read_bytes():
        raise AssertionError("reference boots rendered different screens")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--iso", type=Path, default=boot.ISO)
    parser.add_argument("--smoke", action="store_true", help="only run the first reference session")
    parser.add_argument("--boot-timeout", type=int, default=300,
                        help="seconds per cold boot for EFI and kernel startup (default 300)")
    args = parser.parse_args()
    if args.boot_timeout <= 0:
        parser.error("--boot-timeout must be positive")
    tools = args.tools.resolve()
    scenarios = [False] if args.smoke else [False, False, True]
    build = boot.ROOT / "build"
    build.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="virtualbox-kvm-", dir=build))
    print(f"Running VirtualBox in {folder}", flush=True)
    env = dict(os.environ, LD_LIBRARY_PATH=str(tools / "usr/lib/x86_64-linux-gnu"), LC_ALL="C")
    init = script(scenarios, args.boot_timeout)
    (folder / "init").write_text(init)
    (kernel,) = tools.glob("boot/vmlinuz-*-generic")
    with tempfile.TemporaryDirectory() as tmp:
        initrd = initramfs(Path(tmp) / "root", tools, args.iso, init, env)
        digest = sha256((Path(tmp) / "root/SlurbOS.iso").read_bytes()).hexdigest()
        (folder / "iso.sha256").write_text(digest + "\n")
        command = [tools / "usr/bin/qemu-system-x86_64", "-machine", "pc,accel=kvm", "-cpu", "host,-vmx,-svm",
                   "-smp", "2", "-m", "2048", "-display", "none", "-nodefaults", "-no-reboot", "-nic", "none",
                   "-L", tools / "usr/share/qemu", "-bios", tools / "usr/share/seabios/bios-256k.bin",
                   "-kernel", kernel, "-initrd", initrd, "-append", "console=ttyS0 quiet panic=1", "-serial", "stdio"]
        with (folder / "qemu.log").open("wb") as log:
            subprocess.run(command, env=env, stdin=subprocess.DEVNULL, stdout=log,
                           stderr=subprocess.STDOUT, check=True, timeout=(args.boot_timeout + 120) * len(scenarios))
    extract(folder, scenarios)
    print(f"Passed {len(scenarios)} VirtualBox cold boots for {digest}.")


if __name__ == "__main__":
    main()
