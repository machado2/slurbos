"""Boot an isolated, diskless test VM, type shell.in and verify the COM1 transcript."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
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


def scratch_disk(folder, vmx):
    """Private test media only. Never accept or reuse an existing disk path."""
    with (folder / "scratch-flat.vmdk").open("xb") as file:
        file.write(b"SlurbOS scratch disk v1\0")
        file.truncate(32768 * 512)
    with (folder / "scratch.vmdk").open("x", encoding="ascii") as file:
        file.write("""# Disk DescriptorFile
version=1
CID=12345678
parentCID=ffffffff
createType="monolithicFlat"
RW 32768 FLAT "scratch-flat.vmdk" 0
ddb.adapterType = "ide"
ddb.geometry.cylinders = "32"
ddb.geometry.heads = "16"
ddb.geometry.sectors = "63"
""")
    with vmx.open("a", encoding="ascii") as file:
        file.write('\nide0:0.present = "TRUE"\nide0:0.fileName = "scratch.vmdk"\n')


def settle(log, expected, pattern, timeout=30):
    """Wait for the next prompt and match the reply against a pattern."""
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        data = log.read_bytes().replace(b"\r\n", b"\n") if log.exists() else b""
        if data.endswith(b"\n> ") and len(data) > len(data.partition(MARK)[0]) + len(expected):
            reply = data[data.index(MARK) + len(expected):-2].decode("ascii")
            match = re.fullmatch(pattern, reply)
            if not match:
                raise AssertionError(f"Unexpected reply {reply!r}")
            return reply.encode() + b"> ", match
        sleep(0.1)
    raise TimeoutError(f"No reply matching {pattern!r} in {log}")


def disk_session(folder, send, capture, second, smp):
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)
    steps = [("cores", "2 online" if smp else "1 online"), ("disk", "ide"), ("pages", "1008 pages free"), ("isolate", "isolation ok"),
             ("waits", "no stalled requests"), ("service", "service recovered")]
    # The interrupted digest request is explained across the shell, the
    # channel and the digest process. Accounting covers the processes run.
    steps += [("waits", re.compile(r"shell waited on request (\d+) for \d+ ticks\nrequest \1 waited on the digest "
                                   r"process, generation \d+\nthe digest was terminated before replying\n")),
              ("account", re.compile(r"program 0 runs 1 ticks \d+ pages 2 status -2\n(program [123] runs 1 ticks \d+ "
                                     r"pages 2 status -[12]\n){3}program 4 runs 9 ticks \d+ pages 2 status \d+\n"
                                     r"disk reads \d+ writes \d+ flushes \d+\nscrub checked \d+ damaged 0\n")),
              ("ledger", f"ledger recovered at 4 commit steps, balance {1130 if second else 565}")]
    if smp:
        steps.append(("bench", re.compile(r"one cpu (\d+) ticks, two cpus (\d+) ticks, remote 2000 local 2000\n")))
    else:
        steps.append(("bench", re.compile(r"one cpu \d+ ticks\n")))
    if second:
        steps += [("cat note", "after"), ("rm note", ""), ("cat note", "not found")]
    else:
        steps += [("write note before", ""), ("cat note", "before"),
                  ("write note after", ""), ("ls", "ledger\nnote")]
    steps += [("hello", "Hello, world!"), ("halt", "halted")]
    expected = MARK + b"> "
    for command, reply in steps:
        send(command)
        expected += (command + "\n").encode()
        if isinstance(reply, re.Pattern):
            text, match = settle(log, expected, reply)
            expected += text
            if command == "bench" and smp and not int(match.group(2)) < int(match.group(1)):
                raise AssertionError(f"two CPUs were not faster: {text!r}")
            continue
        expected += (reply + "\n" if reply else "").encode()
        if command != "halt":
            expected += b"> "
        wait_for(log, expected, 10)
    capture(folder / f"screen-{int(second)}.png")
    (folder / f"boot-{int(second)}.log").write_bytes(transcript(log, expected))


def vmware(folder, extra, disk, smp):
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

    if smp:
        config = vmx.read_text().replace('numvcpus = "1"', 'numvcpus = "2"')
        vmx.write_text(config + '\ncpuid.coresPerSocket = "2"\n')
    if disk:
        scratch_disk(folder, vmx)
    for i in range(2 if disk else 1):
        run(runner, "-T", "ws", "start", vmx, "nogui")
        try:
            if disk:
                disk_session(folder, send, capture, i == 1, smp)
            else:
                exercise(folder, "VMware", send, capture, extra)
        finally:
            run(runner, "-T", "ws", "stop", vmx, "hard")
        if disk:
            (folder / "COM1.log").rename(folder / f"COM1-{i}.log")
    if disk:
        print(f"VMware disk, reboot, timer, page and isolation probes passed in {folder}")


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
    parser.add_argument("--disk", action="store_true", help="two boots with a new disposable IDE disk")
    parser.add_argument("--smp", action="store_true", help="two-vCPU queue test with --disk")
    args = parser.parse_args()
    if args.smp and not args.disk:
        parser.error("--smp requires --disk")
    if args.disk and (args.engine != "vmware" or args.extra):
        parser.error("--disk requires vmware without --extra")
    dest = Path(tempfile.mkdtemp(dir=ISO.parent.parent, prefix=args.engine + "-"))
    (dest / "iso.sha256").write_text(sha256(ISO.read_bytes()).hexdigest() + "\n", encoding="ascii")
    if args.engine == "vmware":
        vmware(dest, args.extra, args.disk, args.smp)
    else:
        virtualbox(dest, args.extra, args.interpreter)
