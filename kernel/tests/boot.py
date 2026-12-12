"""Boot an isolated, diskless test VM, type shell.in and verify the COM1 transcript."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from time import monotonic, sleep
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ISO = ROOT / "build/uefi/SlurbOS.iso"
VMX = HERE.parent / "image/SlurbOS.vmx"
MARK = b"SlurbOS kernel\n"
INPUT = (HERE / "shell.in").read_bytes()
GOLDEN = (HERE / "shell.out").read_bytes()


def run(*args):
    subprocess.run(args, check=True, timeout=45)


def binary(name, subfolder):
    tool = shutil.which(name)
    if tool:
        return tool
    for var in ("ProgramFiles", "ProgramFiles(x86)"):
        path = Path(os.environ.get(var, "")) / subfolder / (name + ".exe")
        if path.is_file():
            return str(path)
    raise FileNotFoundError(name)


def wait_for(log, ending, timeout=10):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if log.exists() and log.read_bytes().endswith(ending):
            return
        sleep(0.1)
    raise TimeoutError(f"Expected {ending!r} in {log}")


def transcript(log, expected=GOLDEN):
    data = log.read_bytes().replace(b"\r\n", b"\n")
    prefix, sep, tail = data.partition(MARK)
    if not prefix.endswith(b"SlurbOS loader: UEFI\nExitBootServices OK\n") or sep + tail != expected:
        raise AssertionError(f"Unexpected guest transcript: {data!r}")
    return prefix[prefix.index(b"SlurbOS loader:"):] + sep + tail


def exercise(folder, name, send, capture, extra):
    log = folder / "COM1.log"
    wait_for(log, b"SlurbOS kernel\n> ", 300)
    if extra:
        commands = ["helx\blo", "q" * 128, "?", *["echo scroll"] * 16, "hello", "halt"]
        expected = (MARK + b"> helx\b \blo\nHello, world!\n> " + b"q" * 127 +
                    b"\nline too long\n> ?\nunknown command\n" +
                    b"> echo scroll\nscroll\n" * 16 + b"> hello\nHello, world!\n> halt\nhalted\n")
    else:
        commands = INPUT.decode("ascii").splitlines()
        expected = GOLDEN
    for command in commands:
        send(command)
    wait_for(log, b"halted\n")
    send("hello")
    sleep(0.5)
    capture(folder / "screen.png")
    output = transcript(log, expected)
    (folder / "serial.log").write_bytes(output)
    print(f"{name} passed, {len(expected)} shell bytes. Evidence in {folder}")


def vmware(folder, extra):
    runner = binary("vmrun", "VMware/VMware Workstation")
    cli = binary("vmcli", "VMware/VMware Workstation")
    vmx = folder / "SlurbOS.vmx"
    shutil.copyfile(VMX, vmx)
    shutil.copyfile(ISO, folder / ISO.name)

    def send(command):
        for pos in range(0, len(command), 12):
            run(cli, vmx, "MKS", "sendKeySequence", command[pos:pos+12])
        run(cli, vmx, "MKS", "sendKeySequence", "\n")

    def capture(path):
        run(cli, vmx, "MKS", "captureScreenshot", path)

    run(runner, "-T", "ws", "start", vmx, "nogui")
    try:
        exercise(folder, "VMware", send, capture, extra)
    finally:
        run(runner, "-T", "ws", "stop", vmx, "hard")


def virtualbox(folder, extra, interpreter):
    vbox = binary("VBoxManage", "Oracle/VirtualBox")
    name = "SlurbOS-" + uuid4().hex[:10]

    def control(*args):
        run(vbox, "controlvm", name, *args)

    def send(command):
        for i, part in enumerate(command.split("\b")):
            if i:
                control("keyboardputscancode", "0e", "8e")
            for pos in range(0, len(part), 12):
                control("keyboardputstring", part[pos:pos+12])
                sleep(0.1)
        control("keyboardputscancode", "1c", "9c")
        sleep(0.2)

    run(vbox, "createvm", "--name", name, "--ostype", "Other_64", "--basefolder", folder, "--register")
    try:
        options = ["--vm-execution-engine", "interpreter"] if interpreter else []
        run(vbox, "modifyvm", name, "--cpus", "1", "--memory", "256", "--vram", "16",
            "--firmware", "efi64", "--graphicscontroller", "vmsvga", "--nic1", "none",
            "--boot1", "dvd", "--boot2", "none", "--boot3", "none", "--boot4", "none",
            "--keyboard", "ps2", "--uart1", "0x3F8", "4", "--uartmode1", "file",
            folder / "COM1.log", *options)
        run(vbox, "storagectl", name, "--name", "IDE", "--add", "ide")
        run(vbox, "storageattach", name, "--storagectl", "IDE", "--type", "dvddrive",
            "--port", "0", "--device", "0", "--medium", ISO)
        run(vbox, "startvm", name, "--type", "headless")
        try:
            exercise(folder, "VirtualBox", send, lambda path: control("screenshotpng", path), extra)
        finally:
            control("poweroff")
    finally:
        run(vbox, "unregistervm", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("vmware", "virtualbox"))
    parser.add_argument("--extra", action="store_true", help="check editing, overflow and scrolling")
    parser.add_argument("--interpreter", action="store_true", help="use VirtualBox's software engine")
    args = parser.parse_args()
    dest = Path(tempfile.mkdtemp(dir=ISO.parent.parent, prefix=args.engine + "-"))
    (dest / "iso.sha256").write_text(sha256(ISO.read_bytes()).hexdigest() + "\n", encoding="ascii")
    if args.engine == "vmware":
        vmware(dest, args.extra)
    else:
        virtualbox(dest, args.extra, args.interpreter)
