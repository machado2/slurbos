"""Run the offline release checks in an empty x86-64 Linux VM.

The host supplies an extracted toolchain, QEMU, cpio and a Linux kernel.
No host directory, disk, network connection or prior build enters the VM.
Only the reports produced by clean.py leave it through the serial port.
"""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
INIT = r"""#!/usr/bin/busybox sh
export PATH=/usr/bin:/bin
/usr/bin/busybox --install -s /bin
mount -t proc proc /proc
mount -t sysfs sys /sys
mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/pts /dev/shm
mount -t devpts devpts /dev/pts
mount -t tmpfs tmpfs /dev/shm
chmod 1777 /tmp
export HOME=/home/builder LC_ALL=C PYTHONUTF8=1
chown -R 1000:1000 "$HOME"
cd "$HOME"
python3 -I -B -c '
import os, sys
os.setgroups([])
os.setgid(1000)
os.setuid(1000)
print("Offline build as uid", os.getuid(), flush=True)
os.execv(sys.executable, ["python3", "-Bu", "compiler/tests/clean.py"])'
rc=$?
if [ "$rc" -ne 0 ]; then
    for f in build/verification/run-*.log; do tail -c 3000 "$f"; done
fi
echo "RELEASE STATUS $rc"
if [ -d build/verification ]; then
    cd build/verification
    echo 'REPORT START'
    tar czf - . | base64
    echo 'REPORT END'
    # The final writes can still be in the UART queue at poweroff.
    python3 -I -B -c 'import termios; termios.tcdrain(1)'
fi
poweroff -f
"""


def prepare(root, sysroot, out):
    shutil.copytree(sysroot, root, symlinks=True)
    for entry in ("bin", "lib", "lib64"):
        if not (root / entry).is_symlink() and not (root / entry).exists():
            (root / entry).symlink_to("usr/" + entry)
    for entry in ("dev", "etc", "proc", "sys", "tmp", "home/builder"):
        (root / entry).mkdir(exist_ok=True, parents=True)
    (root / "init").write_text(INIT)
    (root / "init").chmod(0o755)
    (root / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\nbuilder:x:1000:1000::/home/builder:/bin/sh\n")
    (root / "etc/group").write_text("root:x:0:\nbuilder:x:1000:\n")
    project = root / "home/builder"
    shutil.copy2(ROOT / "build.py", project)
    shutil.copy2(ROOT / "LICENSE", project)
    for part in ("compiler", "kernel", "language", "programs"):
        shutil.copytree(ROOT / part, project / part,
                        ignore=shutil.ignore_patterns("build", "__pycache__", "evidence"))
    with (out / "sources.sha256").open("w") as stream:
        for path in sorted(project.rglob("*")):
            if not path.is_file():
                continue
            data = path.read_bytes()
            if data.startswith((b"\x7fELF", b"MZ")) or path.suffix in (".o", ".obj", ".iso"):
                raise ValueError(f"unexpected build artifact in sources: {path}")
            stream.write(f"{hashlib.sha256(data).hexdigest()}  {path.relative_to(project)}\n")


def extract(out):
    serial = (out / "serial.log").read_bytes().replace(b"\r", b"")
    if b"REPORT START\n" in serial and b"REPORT END\n" in serial:
        body = serial.split(b"REPORT START\n", 1)[1].split(b"REPORT END\n", 1)[0]
        reports = out / "verification"
        reports.mkdir()
        payload = gzip.decompress(base64.b64decode(b"".join(body.split()), validate=True))
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as tar:
            for item in tar:
                if item.isdir():
                    continue
                name = Path(item.name)
                if not item.isfile() or name.parent != Path(".") or name.suffix not in (".txt", ".log"):
                    raise ValueError(f"invalid release report: {item.name}")
                (reports / name).write_bytes(tar.extractfile(item).read())
    if b"RELEASE STATUS 0\n" not in serial or not (out / "verification/sha256.txt").is_file():
        raise RuntimeError(f"clean machine check failed, see {out / 'serial.log'}")


def run_machine(cmd, env, out, timeout):
    # QEMU writes the serial stream one byte at a time. Sending every byte
    # straight to a mounted checkout can stall the guest's UART long enough
    # to lose the end of the report. Drain the pipe concurrently in lines.
    with (out / "serial.log").open("wb") as log, subprocess.Popen(
            cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
        def capture():
            for line in child.stdout:
                log.write(line)
                if line.startswith((b"Offline ", b"Build ", b"Clean ", b"RELEASE ")):
                    log.flush()

        with ThreadPoolExecutor(max_workers=1) as pool:
            reader = pool.submit(capture)
            try:
                status = child.wait(timeout=timeout)
            finally:
                if child.poll() is None:
                    child.kill()
                reader.result()
        if status:
            raise subprocess.CalledProcessError(status, cmd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, required=True, help="unpacked QEMU, cpio, firmware and kernel")
    parser.add_argument("--sysroot", type=Path, required=True, help="unpacked Linux build tools with BusyBox")
    parser.add_argument("--timeout", type=int, default=7200, help="seconds for both builds (default 7200)")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    tools = args.tools.resolve()
    (kernel,) = tools.glob("boot/vmlinuz-*-generic")
    env = dict(os.environ, LD_LIBRARY_PATH=str(tools / "usr/lib/x86_64-linux-gnu"))
    (ROOT / "build").mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="clean-machine-", dir=ROOT / "build"))
    print(f"Clean Linux VM reports in {out}", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "root"
        prepare(root, args.sysroot, out)
        initrd = Path(tmp) / "initrd.cpio"
        names = b"".join(os.fsencode(p.relative_to(root)) + b"\0" for p in sorted(root.rglob("*")))
        with initrd.open("wb") as stream:
            subprocess.run([tools / "usr/bin/cpio", "--null", "-o", "-H", "newc", "--owner=0:0", "--quiet"],
                           cwd=root, input=names, stdout=stream, check=True, env=env)
        cmd = [tools / "usr/bin/qemu-system-x86_64", "-machine", "pc,accel=kvm", "-cpu", "host",
               "-smp", "4", "-m", "4096", "-display", "none", "-nodefaults", "-no-reboot", "-nic", "none",
               "-L", tools / "usr/share/qemu", "-bios", tools / "usr/share/seabios/bios-256k.bin",
               "-kernel", kernel, "-initrd", initrd, "-append", "console=ttyS0 quiet panic=1", "-serial", "stdio"]
        run_machine(cmd, env, out, args.timeout)
    extract(out)
    print((out / "verification/sha256.txt").read_text())


if __name__ == "__main__":
    main()
