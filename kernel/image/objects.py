"""Consume the ELF64 relocations emitted by NASM on both build hosts.

All host object processing ends here. A guest file has just two regions,
local offsets and indexed imports. No host addresses survive the build.
"""
import struct
from dataclasses import dataclass

HEADER = struct.Struct("<16sHHIQQQIHHHHHH")
SECTION = struct.Struct("<IIQQQQIIQQ")
SYMBOL = struct.Struct("<IBBHQQ")
RELA = struct.Struct("<QQq")
READONLY = (".entry", ".text", ".rodata", "sltrace")
WRITABLE = (".data", ".bss")


def aligned(n, boundary=16):
    if boundary <= 0 or boundary > 16 or boundary & (boundary - 1):
        raise ValueError(f"unsupported section alignment {boundary}")
    return (n + boundary - 1) & -boundary


@dataclass
class Section:
    name: str
    size: int
    alignment: int
    data: bytes
    base: int = 0

    def address(self, value):
        if self.name not in READONLY + WRITABLE or not 0 <= value <= self.size:
            raise ValueError(f"bad address in {self.name}")
        return self.name in WRITABLE, self.base + value


class Object:
    """The input is a build artifact, never supplied by a running app."""

    def __init__(self, path):
        data = path.read_bytes()
        head = HEADER.unpack_from(data)
        if head[0][:7] != b"\x7fELF\x02\x01\x01" or head[1:3] != (1, 62) or head[-3] != SECTION.size:
            raise ValueError(f"{path}: expected a relocatable x64 ELF object")
        headers = [SECTION.unpack_from(data, head[6] + i * SECTION.size) for i in range(head[-2])]

        def contents(h):
            if h[1] == 8:
                return b""  # SHT_NOBITS
            blob = data[h[4]:h[4] + h[5]]
            if len(blob) != h[5]:
                raise ValueError(f"{path}: truncated section")
            return blob

        strings = contents(headers[head[-1]])
        self.sections = []
        for h in headers:
            name = strings[h[0]:strings.index(0, h[0])].decode("ascii")
            if h[2] & 2 and name not in READONLY + WRITABLE + (".slmeta", ".eh_frame"):
                raise ValueError(f"{path}: unsupported allocated section {name}")
            self.sections.append(Section(name, h[5], h[8], contents(h)))
        symtab, = [i for i, h in enumerate(headers) if h[1] == 2]
        strings = self.sections[headers[symtab][6]].data
        self.symbols = []
        self.globals = {}
        for offset, flags, _, index, value, _ in SYMBOL.iter_unpack(self.sections[symtab].data):
            name = strings[offset:strings.index(0, offset)].decode("ascii")
            part = self.sections[index] if 0 < index < len(headers) else None
            self.symbols.append((name, part, value))
            if flags >> 4 == 1 and part and part.name in READONLY + WRITABLE:
                self.globals[name] = (part, value)
        self.relocations = []
        for i, h in enumerate(headers):
            if h[1] not in (4, 9):
                continue
            part = self.sections[h[7]]
            if part.name not in READONLY + WRITABLE:
                continue
            if h[1] != 4 or h[6] != symtab or part.name == ".bss":
                raise ValueError(f"{path}: unsupported relocation table")
            for at, info, addend in RELA.iter_unpack(self.sections[i].data):
                kind = info & 0xffffffff
                if kind not in (1, 2, 4) or at + (8 if kind == 1 else 4) > part.size:
                    raise ValueError(f"{path}: unsupported x64 relocation {kind}")
                name, dest, value = self.symbols[info >> 32]
                self.relocations.append((part, at, name, dest, value, addend, kind == 1))


class Group:
    def __init__(self, paths):
        self.parts, self.relocations, self.symbols = [], [], {}
        for path in paths:
            obj = Object(path)
            repeated = self.symbols.keys() & obj.globals.keys()
            if repeated:
                raise ValueError(f"{path}: duplicate symbols {sorted(repeated)}")
            self.parts.extend(obj.sections)
            self.relocations.extend(obj.relocations)
            self.symbols.update(obj.globals)
        self.imports = {name for _, _, name, dest, *_ in self.relocations
                        if dest is None and name not in self.symbols}

    def location(self, name):
        part, value = self.symbols[name]
        return part.address(value)

    def function(self, name):
        state, offset = self.location(name)
        if state or self.symbols[name][0].name not in (".entry", ".text"):
            raise ValueError(f"{name}: expected code")
        return offset

    def layout(self, calls):
        """Bind same-region PC-relative references on the host. Only
        address constants and cross-region references depend on placement."""
        if len(set(calls)) != len(calls) or set(calls) != self.imports:
            raise ValueError("inconsistent import table")
        text = bytearray()
        slots = {name: i for i, name in enumerate(calls)}
        for name in READONLY:
            if name == "sltrace":
                text.extend(bytes(aligned(len(text), 8) - len(text)))
                self.trace = len(text)
            for part in self.parts:
                if part.name == name:
                    part.base = aligned(len(text), part.alignment)
                    text.extend(bytes(part.base - len(text)))
                    text.extend(part.data)
        self.trace_size = len(text) - self.trace
        if self.trace_size % 24:
            raise ValueError("misaligned stack trace table")
        text.extend(bytes(aligned(len(text)) - len(text)))
        self.code_size = len(text)
        used = 0
        for name in WRITABLE:
            for part in self.parts:
                if part.name == name:
                    part.base = aligned(used, part.alignment)
                    used = part.base + part.size
                    if name == ".data":
                        text.extend(bytes(self.code_size + part.base - len(text)))
                        text.extend(part.data)
        self.state_size = aligned(used)
        self.patches = []
        for part, pos, name, dest, value, addend, absolute in self.relocations:
            writable, field = part.address(pos)
            at = self.code_size * writable + field
            if dest is None and name in slots:
                target_state, target = 2, slots[name]
                if addend != (0 if absolute else -4):
                    raise ValueError(f"nonzero import displacement for {name}")
            else:
                if dest is None:
                    dest, value = self.symbols[name]
                target_state, target = dest.address(value + addend + (0 if absolute else 4))
            if any(text[at:at + (8 if absolute else 4)]):
                raise ValueError(f"occupied relocation in {part.name}")
            if not absolute and writable == target_state:
                struct.pack_into("<i", text, at, target - (field + 4))
            else:
                self.patches.append((at, target, 2 * target_state + absolute))
        self.patches.sort()
        self.payload = bytes(text)
