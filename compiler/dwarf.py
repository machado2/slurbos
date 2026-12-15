"""DWARF 4 source lines and function ranges for hosted ELF and PE images.

The compiler emits source byte offsets and the driver knows the constituent
files of a module. Keep source paths out of cached assembly. Only the final
debug build adds the paths and relocations against local code labels.
"""
from bisect import bisect_right
import re
import struct


def leb(value, signed=False):
    encoded = bytearray()
    while True:
        byte = value & 127
        value >>= 7
        if value == (-1 if signed and byte & 64 else 0):
            encoded.append(byte)
            return bytes(encoded)
        encoded.append(byte | 128)


def data(blob):
    # Emit paths as data even if they contain quotes, spaces or NASM tokens.
    return b"".join(b"db " + b",".join(str(x).encode() for x in blob[i:i+48]) + b"\n"
                    for i in range(0, len(blob), 48))


class DebugImage:
    def __init__(self, windows):
        self.flags = b"debug" if windows else b"progbits noalloc noexec nowrite"
        self.offset = 0

    def section(self, name):
        return b"section .debug_" + name + b" " + self.flags + b" align=1\n"

    def annotate(self, unit, assembly):
        files = []
        starts = []
        lines = []
        offset = 0
        for file, source in zip(unit.files, unit.parts):
            if source.startswith(b"\xef\xbb\xbf"):
                source = source[3:]
            starts.append(offset)
            lines.append([m.end() for m in re.finditer(rb"\r\n?|\n", source)])
            offset += len(source) + int(not source.endswith(b"\n"))
            files.append(str(file.resolve()).encode("utf-8") + b"\0")

        header = bytes([1, 1, 1, 251, 14, 13, 0, 1, 1, 1, 1, 0, 0, 0, 1, 0, 0, 1, 0])
        header += b"".join(file + bytes(3) for file in files) + bytes(1)
        out = [b"section .text\n..@sl_unit_start:\n"]
        program = []
        functions = []
        function_bytes = 0
        size = 0
        previous = 1
        active = False
        for i, line in enumerate(assembly.splitlines(keepends=True)):
            point = line.startswith(b"; source ")
            end = active and line.startswith(b"sl_trace ")
            if not point and not end:
                out.append(line)
                continue
            label = b"..@sl_position_" + str(i).encode()
            out.append(label + b":\n")
            # DW_LNE_set_address. No estimates of encoded instruction sizes.
            program.append(b"db 0,9,2\ndq " + label + b"\n")
            if end:
                record = bytes([0, 1, 1])  # DW_LNE_end_sequence
                # Use the same range as the logical trace. Otherwise a
                # debugger can report an internal NASM label as the caller.
                name = line.split()[1]
                symbol = b"sl_" + name
                die = b"\x02" + name + b"\0" + leb(first_file)
                functions.append(data(die))
                functions.append(b"dq " + symbol + b", " + label + b" - " + symbol + b"\n")
                function_bytes += len(die) + 16
                previous = 1
                active = False
            else:
                pos = int(line.split()[2])
                f = bisect_right(starts, pos) - 1
                if not active:
                    first_file = f + 1
                within = pos - starts[f]
                row = bisect_right(lines[f], within) + 1
                column = within + 1 - (lines[f][row - 2] if row > 1 else 0)
                record = (b"\x04" + leb(f + 1) + b"\x05" + leb(column) +
                          b"\x03" + leb(row - previous, True) + b"\x01")
                previous = row
                active = True
            program.append(data(record))
            size += 11 + len(record)
            out.append(line)
        if not program:
            return assembly
        if active:
            raise ValueError(f"{unit}: unterminated source range")
        out.append(b"section .text\n..@sl_unit_end:\n")
        out.append(self.section(b"line"))
        length = 6 + len(header) + size
        out.append(data(struct.pack("<IHI", length, 4, len(header)) + header))
        out.extend(program)
        # A DW_TAG_compile_unit with DW_TAG_subprogram children. Each
        # function carries its qualified name, source file and code range.
        # The linker concatenates byte-aligned contributions in input order.
        if self.offset == 0:
            out.append(self.section(b"abbrev"))
            out.append(data(bytes([1, 17, 1, 3, 8, 16, 23, 17, 1, 18, 7, 0, 0,
                                   2, 46, 0, 3, 8, 58, 15, 17, 1, 18, 7, 0, 0, 0])))
        out.append(self.section(b"info"))
        out.append(data(struct.pack("<IHIBB", 29 + len(files[0]) + function_bytes, 4, 0, 8, 1) + files[0]))
        out.append(data(struct.pack("<I", self.offset)))
        out.append(b"dq ..@sl_unit_start, ..@sl_unit_end - ..@sl_unit_start\n")
        out.extend(functions)
        out.append(b"db 0\n")
        self.offset += length + 4
        return b"".join(out)
