"""Create or update a SlurbOS system disk for VMware.

A new disk gets a GUID partition table, an EFI system partition with the
kernel and an empty SlurbOS volume. Running the tool again replaces only
the kernel. The volume, its accounts and its files are left alone.

A new disk opens the desktop after a start. --start changes that default.
In SlurbOS the operator's own `startup shell` or `startup desktop` comes
before it.
"""
import argparse
from pathlib import Path
import re
import struct
import sys
import uuid
from zlib import crc32

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from kernel.image import iso

ROOT = Path(__file__).resolve().parents[2]
SECTOR = 512
ENTRIES = 128
ESP_START = 2048
VOLUME_START = 36864                    # 1 MiB steps, after a 16 MiB ESP
SWAP_PAGES = 256
ESP_TYPE = uuid.UUID("c12a7328-f81f-11d2-ba4b-00a0c93ec93b")
VOLUME_TYPE = uuid.UUID("e8135226-2403-42cd-89a3-445d5b058270")  # see partition.inc
MACHINE = "SlurbOS.vmx"
DISK = "SlurbOS.vmdk"
FLAT = "SlurbOS-flat.vmdk"


def swap_marker(start, pages=SWAP_PAGES):
    """The marker at byte 64 of a volume which assigns sectors to paging."""
    if not 1 <= pages <= 8192:
        raise ValueError("invalid swap extent")
    return b"SlurbOS swap v1\0" + struct.pack("<IIII", start, pages * 8, start ^ 0xffffffff, (pages * 8) ^ 0xffffffff)


def start_marker(desktop):
    """The marker at byte 96 of a volume: what opens after a start."""
    return b"SlurbOS start 1\0" + struct.pack("<II", int(desktop), int(desktop) ^ 0xffffffff)


def volume(mib, desktop=False):
    """First sector and total length of an empty v4 volume with its swap."""
    if mib not in (64, 128, 256):
        raise ValueError("a system volume has 64, 128 or 256 MiB")
    sectors, headers = mib * 2048, min(4096, mib * 16)
    first = b"SlurbOS scratch disk v4\0" + struct.pack(
        "<IIII", sectors, headers, sectors ^ 0xffffffff, headers ^ 0xffffffff)
    first = first.ljust(64, b"\0") + swap_marker(sectors) + start_marker(desktop)
    return first.ljust(SECTOR, b"\0"), sectors + SWAP_PAGES * 8


def table(sectors, partitions, disk_id):
    """Protective MBR, primary and backup partition tables."""
    entries = b"".join(
        struct.pack("<16s16sQQQ72s", kind.bytes_le, unique.bytes_le, first, last, 0, name.encode("utf-16-le"))
        for kind, unique, first, last, name in partitions).ljust(ENTRIES * 128, b"\0")

    def header(here, other, start):
        data = bytearray(struct.pack("<8sIIIIQQQQ16sQIII", b"EFI PART", 0x10000, 92, 0, 0, here, other, 34,
                                     sectors - 34, disk_id.bytes_le, start, ENTRIES, 128, crc32(entries)))
        struct.pack_into("<I", data, 16, crc32(data))
        return bytes(data).ljust(SECTOR, b"\0")

    mbr = bytearray(SECTOR)
    struct.pack_into("<B3sB3sII", mbr, 446, 0, b"\0\x02\0", 0xee, b"\xff\xff\xff", 1, sectors - 1)
    mbr[510:] = b"\x55\xaa"
    return bytes(mbr) + header(1, sectors - 1, 2) + entries, entries + header(sectors - 1, 1, sectors - 33)


def descriptor(flat, sectors):
    return f"""# Disk DescriptorFile
version=1
CID=12345678
parentCID=ffffffff
createType="monolithicFlat"
RW {sectors} FLAT "{flat}" 0
ddb.adapterType = "ide"
ddb.geometry.cylinders = "{sectors // (16 * 63)}"
ddb.geometry.heads = "16"
ddb.geometry.sectors = "63"
"""


def machine():
    """The reference machine without its optical drive."""
    config = (Path(__file__).with_name("SlurbOS.vmx")).read_text(encoding="utf-8")
    config = re.sub(r'(?m)^(ide1:0|bios\.bootOrder)\b.*\n', "", config)
    return config + (f'\nbios.bootOrder = "hdd"\nide0:0.present = "TRUE"\nide0:0.deviceType = "disk"\n'
                     f'ide0:0.fileName = "{DISK}"\n')


def boot_partition(executable):
    iso.check_efi(executable)
    return iso.esp(executable, ESP_START)


def create(folder, executable, mib=128, desktop=False):
    """Write a new disk and machine. An existing file is never replaced."""
    esp = boot_partition(executable)
    first, length = volume(mib, desktop)
    end = VOLUME_START + length
    sectors = (end + 33 + 2047) // 2048 * 2048
    front, back = table(sectors, (
        (ESP_TYPE, uuid.uuid4(), ESP_START, ESP_START + len(esp) // SECTOR - 1, "SlurbOS boot"),
        (VOLUME_TYPE, uuid.uuid4(), VOLUME_START, end - 1, "SlurbOS volume")), uuid.uuid4())
    folder.mkdir(parents=True, exist_ok=True)
    for name in (FLAT, DISK, MACHINE):
        # Check all three first, so that a refusal leaves nothing behind.
        if (folder / name).exists():
            raise FileExistsError(f"{folder / name} already exists")
    with (folder / FLAT).open("xb") as file:
        file.truncate(sectors * SECTOR)
        for position, data in ((0, front), (ESP_START, esp), (VOLUME_START, first), (sectors - 33, back)):
            file.seek(position * SECTOR)
            file.write(data)
    for name, text in ((DISK, descriptor(FLAT, sectors)), (MACHINE, machine())):
        with (folder / name).open("x", encoding="utf-8", newline="\n") as file:
            file.write(text)


def update(folder, executable, desktop=None):
    """Replace the kernel on a disk which this tool created.

    Given a default for what opens after a start, replace that as well.
    """
    esp = boot_partition(executable)
    # VMware locks the disk only while the machine is on. The lock on the
    # machine file also exists while it is merely open in a window.
    if (folder / (DISK + ".lck")).exists():
        raise ValueError("the virtual machine is running, turn it off first")
    with (folder / FLAT).open("r+b") as file:
        front = file.read(34 * SECTOR)
        header = bytearray(front[SECTOR:SECTOR + 92])
        check, = struct.unpack_from("<I", header, 16)
        struct.pack_into("<I", header, 16, 0)
        entries = front[2 * SECTOR:]
        found = [struct.unpack_from("<16s16sQQ", entries, i * 128) for i in range(2)]
        if (header[:8] != b"EFI PART" or crc32(header) != check or
                crc32(entries) != struct.unpack_from("<I", header, 88)[0] or
                found[0][0] != ESP_TYPE.bytes_le or found[1][0] != VOLUME_TYPE.bytes_le or
                found[0][2:] != (ESP_START, ESP_START + len(esp) // SECTOR - 1) or found[1][2] != VOLUME_START):
            raise ValueError("this is not a SlurbOS system disk")
        file.seek(VOLUME_START * SECTOR)
        if desktop is not None and file.read(24) != b"SlurbOS scratch disk v4\0":
            raise ValueError("the volume on this disk is not usable")
        file.seek(ESP_START * SECTOR)
        file.write(esp)
        if desktop is not None:
            file.seek(VOLUME_START * SECTOR + 96)
            file.write(start_marker(desktop))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", nargs="?", type=Path, default=ROOT / "build/system")
    parser.add_argument("--efi", type=Path, default=ROOT / "build/uefi/BOOTX64.EFI", help="kernel to install")
    parser.add_argument("--mib", type=int, choices=(64, 128, 256), default=128, help="volume size of a new disk")
    parser.add_argument("--start", choices=("desktop", "shell"),
                        help="what opens after a start (a new disk opens the desktop)")
    args = parser.parse_args()
    if not args.efi.is_file():
        parser.error(f"missing {args.efi}, run build.py first")
    executable = args.efi.read_bytes()
    try:
        if (args.folder / FLAT).exists():
            update(args.folder, executable, args.start and args.start == "desktop")
            print(f"Updated the kernel in {args.folder / FLAT}. Files and accounts were not touched.")
            if args.start:
                print(f"It now opens the {args.start} after a start, unless startup in SlurbOS chose otherwise.")
        else:
            create(args.folder, executable, args.mib, args.start != "shell")
            print(f"Created {args.folder / MACHINE}")
    except (ValueError, FileExistsError) as error:
        sys.exit(f"error: {error}")


if __name__ == "__main__":
    main()
