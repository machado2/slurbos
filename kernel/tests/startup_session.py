"""A system disk through restarts, a failing shell, damage and shutdown.

Every boot starts from the disk alone. The image differs from the normal
one in a single shell command, `crash`, which divides by zero. After the
first boot the image tool installs the normal kernel on the same disk.
"""
from pathlib import Path
import struct
import sys
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kernel.image import disk

BOOTS = 4
VOLUME = disk.VOLUME_START * 512
LOADED = b"SlurbOS loader: UEFI\nExitBootServices OK\n"
LOCKED = b"locked, use users or login NAME\n> "
RECOVERY = b"SlurbOS recovery\n%s\nType help for the recovery commands.\nrecovery> "


def fixture():
    """Link a separate kernel whose boot volume holds the failing shell."""
    import build
    import shutil

    base, out = build.EFI, ROOT / "build/startup"
    out.mkdir(exist_ok=True)
    package = bytearray((base / "programs.pak").read_bytes())
    slot = 8 + [name for name, *_ in build.PROGRAMS].index("shell") * 24
    assert package[:4] == b"SLPK" and package[slot:slot + 16].rstrip(b"\0") == b"shell"
    position, size = struct.unpack_from("<II", package, slot + 16)
    source = (base / "shell.slurb").read_text(encoding="ascii")
    # Giving up two diagnostics keeps the new image within the old size.
    for old, new in (('"selfhost") == 1) { return 32; }', '"crash") == 1) { return 1 / (length - 5); }'),
                     ('    if (Matches(length, "ipcbench") == 1) { return 51; }\n', ""),
                     ('    if (Matches(length, "waitchain") == 1) { return 55; }\n', "")):
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    (out / "crashing.slurb").write_text(source, encoding="ascii", newline="")
    for part in ("kit.bin", "userkit.bin"):
        shutil.copyfile(base / part, out / part)
    try:
        build.EFI = out
        build.module(out / "crashing.slurb", "crashing", "uefi")
        calls = sorted(set(build.re.findall(r"\b(?:User|Console|Channel)\.(\w+)",
                                            (out / "crashing.asm").read_text(encoding="ascii"))))
        build.run("nasm", "-Werror", "-f", "bin", "-I", str(ROOT / "compiler/mvp") + "/",
                  "-I", str(build.PLATFORM) + "/", "-DTARGET='user-x64'", "-DENTRY=sl_Shell.Main",
                  "-DSOURCE='crashing.asm'", *("-DUSE_" + call for call in calls),
                  "-o", out / "crashing.bin", build.PLATFORM / "x86_64/user.asm", cwd=out)
        image = (out / "crashing.bin").read_bytes()
        assert len(image) <= size - 32, (len(image), size)
        package[position:position + size] = build.executable(image.ljust(size - 32, b"\0"), 16, 192)
        (out / "programs.pak").write_bytes(package)
        adapter = build.assemble(build.PLATFORM / "x86_64/entry.asm", "platform", "uefi")
        units = ["devices", *build.CORE[:-1], "digest", build.CORE[-1]]
        build.link(out / "BOOTX64.EFI", [adapter, *(base / (name + ".obj") for name in units)], "uefi")
    finally:
        build.EFI = base
    return (out / "BOOTX64.EFI").read_bytes()


def exercise(folder, send, wait_for, mark, boot, running):
    log = folder / "COM1.log"

    def transcript(start=0):
        return log.read_bytes()[start:].replace(b"\r\n", b"\n")

    def started(after, ending):
        wait_for(log, mark + ending, 150, after=after)
        assert transcript(after).endswith(LOADED + mark + ending), transcript(after)

    def command(line, *codes, expected=None, prompt=b"\n> "):
        start = log.stat().st_size
        send(line)
        for ask, code in codes:
            wait_for(log, ask, 20, after=start)
            send(code)
        wait_for(log, prompt, 60, after=start)
        reply = transcript(start).decode("ascii")
        if expected is not None:
            assert reply.endswith("\n" + expected + prompt.decode()[1:]) , (line, reply, expected)
        return reply

    def recover(line, expected):
        return command(line, expected=expected, prompt=b"\nrecovery> ")

    def add(line, code, expected):
        command(line, (b"Code: ", code), (b"Repeat code: ", code), expected=expected)

    def login(name, code):
        command("login " + name, (b"Code: ", code), expected="signed in as " + name + "\n")

    def reboot():
        start = log.stat().st_size
        send("reboot")
        wait_for(log, b"restarting\n", 20, after=start)
        return log.stat().st_size

    def poweroff():
        start = log.stat().st_size
        send("poweroff")
        limit = monotonic() + 30
        while running():
            if monotonic() > limit:
                raise TimeoutError("the guest did not turn the machine off")
            sleep(0.5)
        assert transcript(start).endswith(b"powering off\n"), transcript(start)

    if boot == 0:
        started(0, b"> ")
        command("disk", expected="ide\n")
        command("volume", expected="v4 entries 1024 data sectors 260095\n")
        command("swap", expected="swap 256/256 pages enabled\n")
        free = command("pages")
        command("write spare notes", expected="")
        add("setowner op", "operator-one", "operator account saved\n")
        add("adduser ana", "first-ana", "account saved\n")
        add("adduser bia", "first-bia", "account saved\n")
        command("lock", expected="locked\n")
        login("ana", "first-ana")
        command("write page salad", expected="")
        command("mkdir drafts", expected="")
        command("logout", expected="signed out\n")
        login("bia", "first-bia")
        command("write page soup", expected="")
        for path in ("/Users/ana/page", "../ana/page"):
            assert "salad" not in command("cat " + path), path
        # A fault in the shell costs one command, not the session.
        for _ in range(4):
            command("crash", expected="\nthe shell stopped and was started again\n")
            command("whoami", expected="bia\n")
        command("cat page", expected="soup\n")
        command("lock", expected="locked\n")
        login("op", "operator-one")
        assert command("pages").splitlines()[1] == free.splitlines()[1], "the failed shells kept pages"
        after = reboot()
        # The firmware starts the same disk again, and it is locked.
        started(after, LOCKED)
        command("cat spare", expected="locked, use users or login NAME\n")
        login("ana", "first-ana")
        command("cat page", expected="salad\n")
        assert "drafts" in command("list")
        command("logout", expected="signed out\n")
        login("bia", "first-bia")
        command("cat page", expected="soup\n")
        # Three failures in a row open the recovery console, still locked out
        # of every file. A retry returns to the same account.
        for _ in range(2):
            command("crash", expected="\nthe shell stopped and was started again\n")
        command("crash", expected="\nSlurbOS recovery\nthe shell stopped three times in a row\n"
                "Type help for the recovery commands.\n", prompt=b"\nrecovery> ")
        recover("cat page", "unknown recovery command\n")
        command("retry", expected="")
        command("cat page", expected="soup\n")
        poweroff()
    elif boot == 1:
        started(0, RECOVERY % b"1 directory entry is damaged")
        recover("ram", "unknown recovery command\n")
        recover("retry", "1 directory entry is damaged\n")
        command("repair", (b"Type yes to continue: ", "no"), expected="nothing changed\n", prompt=b"\nrecovery> ")
        command("repair", (b"Type yes to continue: ", "yes"),
                expected="damaged entries removed\nlocked, use users or login NAME\n")
        login("op", "operator-one")
        assert "notes" not in command("cat spare")
        command("cat Users/ana/page", expected="salad\n")
        command("cat Users/bia/page", expected="soup\n")
        poweroff()
    elif boot == 2:
        # The damaged entry is the account table, so a repair must not run.
        started(0, RECOVERY % b"1 directory entry is damaged")
        command("repair", (b"Type yes to continue: ", "yes"),
                expected="no account table can be read on this disk, nothing changed\n", prompt=b"\nrecovery> ")
        after = reboot()
        started(after, RECOVERY % b"1 directory entry is damaged")
        poweroff()
    else:
        started(0, RECOVERY % b"the SlurbOS volume on this disk is missing or invalid")
        recover("repair", "unknown recovery command\n")
        command("ram", expected="")
        command("disk", expected="ram\n")
        command("write page only", expected="")
        poweroff()
    print(f"System disk checks passed on boot {boot + 1} in {folder}", flush=True)


def entry(data, match):
    """Offsets of both generations of one directory entry."""
    headers, = struct.unpack_from("<I", data, VOLUME + 28)
    for block in range(0, headers, 2):
        both = VOLUME + (1 + block) * 512
        for place in (both, both + 512):
            if data[place] and match(data[place + 15], bytes(data[place + 16:place + 16 + data[place + 12]])):
                return both
    raise AssertionError("no such entry")


def flip(data, both):
    for place in (both, both + 512):
        data[place + 40] ^= 8


def between(folder, boot):
    """Damage the disk while the machine is off."""
    path = folder / disk.FLAT
    data = bytearray(path.read_bytes())
    saved = folder / "outside.bin"
    if boot == 0:
        assert b"salad" in data[VOLUME:] and b"first-ana" not in data
        disk.update(folder, (ROOT / "build/uefi/BOOTX64.EFI").read_bytes())
        updated = bytearray(path.read_bytes())
        assert updated[VOLUME:] == data[VOLUME:] and updated[:VOLUME] != data[:VOLUME]
        # From here on nothing outside the volume may change.
        data = updated
        saved.write_bytes(data[:VOLUME])
        flip(data, entry(data, lambda kind, name: name == b"spare"))
    elif boot == 1:
        assert b"spare" not in data[VOLUME:VOLUME + 4097 * 512], "the damaged entry is still there"
        flip(data, entry(data, lambda kind, name: kind == 8))
    elif boot == 2:
        data[VOLUME] ^= 1
    if boot == 3:
        # The session in memory left the unusable volume as it was.
        assert data[VOLUME:] == (folder / "volume.bin").read_bytes()
    assert data[:VOLUME] == saved.read_bytes(), "the system partition or the table changed"
    if boot < 3:
        path.write_bytes(data)
    if boot == 2:
        (folder / "volume.bin").write_bytes(data[VOLUME:])
