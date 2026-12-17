"""Deterministic ISO 9660, with one EFI El Torito entry and a FAT16 ESP."""
from struct import pack, pack_into, unpack_from
from pathlib import Path
import shutil

SECTOR = 2048
ESP_LBA = 24
ESP_SECTORS = 32768  # 512-byte logical sectors. One sector per cluster.
FAT_SECTORS = (ESP_SECTORS + 255) // 256  # 256 two-byte entries per sector
DATE = b"2026121200000000\0"


def check_efi(data):
    pe, = unpack_from("<I", data, 60)
    machine, count, _, _, _, size, _ = unpack_from("<HHIIIHH", data, pe + 4)
    opt = pe + 24
    if data[pe:pe+4] != b"PE\0\0" or machine != 0x8664 or data[opt:opt+2] != b"\x0b\x02":
        raise ValueError("expected AMD64 PE32+")
    entry, = unpack_from("<I", data, opt + 16)
    if unpack_from("<H", data, opt + 68)[0] != 10 or not entry:
        raise ValueError("expected EFI application with an entry point")
    sections = {}
    for i in range(count):
        name, length, rva, _, pos = unpack_from("<8sIIII", data, opt + size + i * 40)
        sections[name.rstrip(b"\0")] = (rva, data[pos:pos+length])
    code, text = sections[b".text"]
    if not code <= entry < code + len(text) or not sections[b".reloc"][1]:
        raise ValueError("invalid entry or missing relocations")
    if b"SLM1 uefi-x64" not in sections[b".slmeta"][1]:
        raise ValueError("missing freestanding metadata")
    # GNU PE ld can leave an empty, zero-filled import directory.
    imports, length = unpack_from("<II", data, opt + 120)
    if imports or length:
        addr, raw = sections[b".idata"]
        if addr != imports or length > len(raw) or any(raw):
            raise ValueError("EFI image has imports")


def esp(executable, hidden=0):
    """A FAT16 volume. A partition records the sectors that precede it."""
    disk = bytearray(ESP_SECTORS * 512)
    pack_into("<3s8sHBHBHHBHHHII", disk, 0, b"\xeb\x3c\x90", b"SLURBOS ",
              512, 1, 1, 2, 512, ESP_SECTORS, 0xf8, FAT_SECTORS, 32, 64, hidden, 0)
    pack_into("<BBBI11s8s", disk, 36, 0x80, 0, 0x29, 0x534c5552, b"SLURBOS    ", b"FAT16   ")
    disk[510:512] = b"\x55\xaa"
    root = (1 + 2 * FAT_SECTORS) * 512
    base = root + 32 * 512
    blocks = (len(executable) + 511) // 512
    if base + (blocks + 2) * 512 > len(disk):
        raise ValueError("BOOTX64.EFI exceeds FAT image")
    chain = [0xfff8, 0xffff, 0xffff, 0xffff, *range(5, 4 + blocks), 0xffff]
    for sector in (1, 1 + FAT_SECTORS):
        pack_into(f"<{len(chain)}H", disk, sector * 512, *chain)

    def item(pos, name, cluster, length=0):
        pack_into("<11sB12xHHI", disk, pos, name.ljust(11, b" "), 32 if length else 16,
                  (46 << 9) | (12 << 5) | 12, cluster, length)

    item(root, b"EFI", 2)
    for i, (parent, child) in enumerate(((0, b"BOOT"), (2, b"BOOTX64 EFI"))):
        directory = base + i * 512
        item(directory, b".", 2 + i)
        item(directory + 32, b"..", parent)
        item(directory + 64, child, 3 + i, len(executable) if i else 0)
    disk[base + 1024:base + 1024 + len(executable)] = executable
    return disk


def both(n, fmt="I"):
    return pack("<" + fmt, n) + pack(">" + fmt, n)


def directory_record(label, lba, size, flags):
    length = 33 + len(label) + (len(label) % 2 == 0)
    return (bytes([length, 0]) + both(lba) + both(size) +
            bytes([126, 12, 12, 0, 0, 0, 0, flags, 0, 0]) + both(1, "H") +
            bytes([len(label)]) + label).ljust(length, b"\0")


def build(folder):
    executable = (folder / "BOOTX64.EFI").read_bytes()
    check_efi(executable)
    fat = esp(executable)
    (folder / "efi.img").write_bytes(fat)
    total = ESP_LBA + len(fat) // SECTOR + 150
    image = bytearray(total * SECTOR)

    def sector(n):
        return memoryview(image)[n*SECTOR:(n+1)*SECTOR]

    for n, kind in ((16, 1), (17, 0), (18, 255)):
        sector(n)[:7] = bytes([kind]) + b"CD001\x01"
    pvd = sector(16)
    pvd[8:72] = b"SLURBOS".ljust(32) * 2
    pvd[80:88] = both(total)
    pvd[120:132] = both(1, "H") * 2 + both(SECTOR, "H")
    pvd[132:140] = both(10)
    pvd[140:144] = pack("<I", 19)
    pvd[148:152] = pack(">I", 20)
    root = directory_record(b"\0", 21, SECTOR, 2)
    pvd[156:190] = root
    pvd[190:813] = b" " * 623
    pvd[813:881] = DATE * 2 + b"0" * 16 + b"\0" + DATE
    pvd[881] = 1
    for n, order in ((19, "<"), (20, ">")):
        sector(n)[:10] = pack(order + "BBIHBB", 1, 0, 21, 1, 0, 0)
    files = (root + directory_record(b"\1", 21, SECTOR, 2) +
             directory_record(b"EFI.IMG;1", ESP_LBA, len(fat), 0))
    sector(21)[:len(files)] = files
    sector(17)[7:30] = b"EL TORITO SPECIFICATION"
    sector(17)[71:75] = pack("<I", 22)
    catalog = sector(22)
    catalog[:2] = b"\x01\xef"
    catalog[30:32] = b"\x55\xaa"
    catalog[28:30] = pack("<H", -sum(unpack_from("<16H", catalog)) & 65535)
    catalog[32:44] = pack("<BBHBBHI", 0x88, 0, 0, 0, 0, ESP_SECTORS, ESP_LBA)
    image[ESP_LBA * SECTOR:ESP_LBA * SECTOR + len(fat)] = fat
    path = folder / "SlurbOS.iso"
    path.write_bytes(image)
    for suffix in (".vmx", ".vbox"):
        config = path.with_suffix(suffix)
        if not config.exists():  # Hypervisors update registered machine settings.
            shutil.copyfile(Path(__file__).with_name(config.name), config)
    return path
