"""Build independent PNG samples and check every imported and re-exported pixel."""
from struct import pack
import subprocess
import zlib

from check_files import PNG, chunk, read_layers, read_png

CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
# Pass membership, independent of the decoder's starting points and strides.
ADAM = ("16462646", "77777777", "56565656", "77777777",
        "36463646", "77777777", "56565656", "77777777")


def header(w, h, mode, depth, interlace=0):
    return chunk(b"IHDR", pack(">2I5B", w, h, depth, mode, 0, 0, interlace))


def filtered(raw, prior, step, kind):
    result = bytearray([kind])
    for i, sample in enumerate(raw):
        a = raw[i - step] if i >= step else 0
        b = prior[i] if prior else 0
        c = prior[i - step] if i >= step and prior else 0
        nearest = min((a, b, c), key=lambda v: abs(a + b - c - v))
        result.append((sample - (0, a, b, (a + b) // 2, nearest)[kind]) & 255)
    return result


def encode_row(values, depth):
    if depth == 16:
        return pack(f">{len(values)}H", *values)
    if depth == 8:
        return bytes(values)
    n = 8 // depth
    # Leave ones in unused bits so a bad sample mask is visible.
    values.extend([(1 << depth) - 1] * (-len(values) % n))
    return bytes(sum(values[i + j] << (8 - depth * (j + 1)) for j in range(n))
                 for i in range(0, len(values), n))


def packet(w, h, mode, depth, interlace, pixels, *, level=6, strategy=0, extra=b"", flush=False):
    rows = bytearray()
    step = (CHANNELS[mode] * depth + 7) // 8
    for number in ("1234567" if interlace else "0"):
        prior = None
        for y in range(h):
            scan = [v for x in range(w) if not interlace or ADAM[y % 8][x % 8] == number
                    for v in pixels[y * w + x]]
            if scan:
                raw = encode_row(scan, depth)
                rows += filtered(raw, prior, step, (y + int(number)) % 5)
                prior = raw
    writer = zlib.compressobj(level, strategy=strategy)
    if flush:
        # Keep the history across a byte-aligned, empty stored block.
        mid = len(rows) // 2
        stream = writer.compress(rows[:mid]) + writer.flush(zlib.Z_SYNC_FLUSH) + writer.compress(rows[mid:])
    else:
        stream = writer.compress(rows)
    stream += writer.flush()
    assert zlib.decompress(stream) == rows
    cuts = sorted({0, 1, 2, len(stream) // 2, len(stream) - 2, len(stream)})
    chunks = b"".join(chunk(b"IDAT", stream[a:b]) for a, b in zip(cuts, cuts[1:]))
    file = (PNG + header(w, h, mode, depth, interlace) + extra + chunk(b"tEXt", b"Key\0Value")
            + chunk(b"IDAT") + chunks + chunk(b"IDAT") + chunk(b"teSt") + chunk(b"IEND"))
    return file, (stream[2] >> 1) & 3


def fixtures():
    for mode, depths in DEPTHS.items():
        for depth in depths:
            maximum = (1 << depth) - 1
            colors = [(i * 41 % 256, (231 - i * 5) % 256, i * 13 % 256) for i in range(min(19, maximum + 1))]
            alphas = [i * 37 % 256 for i in range(len(colors) - 1)]
            key = tuple(maximum // 2 for _ in range(CHANNELS[mode]))
            extra = b""
            if mode in (0, 2):
                extra = chunk(b"tRNS", pack(f">{len(key)}H", *key))
            if mode == 3:
                extra = chunk(b"PLTE", b"".join(map(bytes, colors))) + chunk(b"tRNS", bytes(alphas))
            for w, h, interlace in ((19, 13, 0), (19, 15, 1), (1, 1, 1), (2, 5, 1)):
                values = []
                words = bytearray()
                for i in range(w * h):
                    sample = tuple((i * (j + 21) + j * 919 + i // 7) & maximum for j in range(CHANNELS[mode]))
                    if mode in (0, 2):
                        if i % 11 == 0:
                            sample = key
                        if depth == 16 and i % 11 == 1:
                            sample = (key[0] - 1,) + key[1:]
                    scaled = tuple(round(v * 255 / maximum) for v in sample)
                    if mode == 3:
                        index = i % len(colors)
                        sample = (index,)
                        rgb = colors[index]
                        a = alphas[index] if index < len(alphas) else 255
                    else:
                        rgb = (scaled[0],) * 3 if mode in (0, 4) else scaled[:3]
                        a = scaled[-1] if mode in (4, 6) else (0 if sample == key else 255)
                    values.append(sample)
                    words.extend([a, *((v * a + 127) // 255 for v in rgb)])
                image, kind = packet(w, h, mode, depth, interlace, values, extra=extra)
                yield f"mode{mode}-bits{depth}-{w}x{h}", image, kind, w, h, bytes(words)
    w, h = 320, 144
    sample = [(x % 59, (x + y * 3) % 256, y % 47) for y in range(h) for x in range(w)]
    words = b"".join(bytes((255, *pixel)) for pixel in sample)
    for name, flags in (("stored", {"level": 0}), ("fixed", {"strategy": zlib.Z_FIXED}),
                        ("dynamic", {}), ("mixed", {"flush": True})):
        image, kind = packet(w, h, 2, 8, 0, sample, **flags)
        yield name, image, kind, w, h, words


def stream_for(bits, raw=b"\0\0"):
    """Pack (integer, bit count) fields in the DEFLATE transmission order."""
    n, size = 0, 0
    for value, width in bits:
        n |= value << size
        size += width
    return b"\x78\x01" + n.to_bytes((size + 7) // 8, "little") + pack(">I", zlib.adler32(raw))


def literal_block():
    # Two one-bit literals (0 and end), no distances. Deliberately
    # different from zlib's encoding for these two zeros.
    head = [(5, 3), (0, 5), (0, 5), (14, 4)]
    head += [(n, 3) for n in (0, 0, 1, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2)]
    # Alphabet 18 -> 0, 0 -> 10, 1 -> 11. Repeat 138 + 117 zeros.
    sizes = [(3, 2), (0, 1), (127, 7), (0, 1), (106, 7), (3, 2), (1, 2)]
    return head, sizes


def minimal(stream):
    return PNG + header(1, 1, 0, 8) + chunk(b"IDAT", stream) + chunk(b"IEND")


def rejected():
    raw = b"\0\0"
    compressed = zlib.compress(raw)
    full = minimal(compressed)
    head = header(1, 1, 0, 8)
    end = chunk(b"IEND")
    block = chunk(b"IDAT", compressed)
    palette = chunk(b"PLTE", b"\x80\x40\x20")
    indexed = header(1, 1, 3, 1)
    # Valid checksums around malformed order, dimensions and samples.
    for body in [head + head + block, block + head, head, head + palette + block,
                 indexed + block, indexed + palette * 2 + block, head + chunk(b"ABCD") + block,
                 indexed + chunk(b"PLTE", b"\1") + block, indexed + palette + chunk(b"tRNS", raw) + block,
                 indexed + palette + chunk(b"IDAT", zlib.compress(b"\0\x80")),
                 head + chunk(b"tRNS", b"\1\0") + block, head + chunk(b"tRNS", raw) * 2 + block,
                 head + chunk(b"tRNS", b"\1") + block, head + block + chunk(b"tRNS", raw),
                 head + block + chunk(b"teSt") + chunk(b"IDAT"), head + chunk(b"test") + block,
                 head + chunk(b"acTL", bytes(8)) + block, head + chunk(b"te0t") + block,
                 head + block + chunk(b"IEND", b"\1")]:
        yield PNG + body + end
    for w, h, mode, depth, interlace in [(0, 1, 0, 8, 0), (1, 2**32-1, 0, 8, 0), (2048, 2049, 6, 8, 1),
                                           (1, 1, 5, 8, 0), (1, 1, 3, 16, 0), (1, 1, 0, 8, 2), (1, 1, 2, 1, 0)]:
        yield PNG + header(w, h, mode, depth, interlace) + block + end
    yield full + b"\0"
    yield full[:-1]
    yield full[:40] + bytes([full[40] ^ 1]) + full[41:]
    yield full[:33] + pack(">I", 2**32-1) + full[37:]
    # The outer CRC is valid even when the DEFLATE stream is corrupt.
    h, s = literal_block()
    for data in [compressed + compressed, compressed + b"\0", compressed[:-1], compressed[:1] + b"\0" + compressed[2:],
                 compressed[:-1] + bytes([compressed[-1] ^ 1]), b"\x78\x20\x00\x00\x00\x00" + compressed[2:],
                 zlib.compress(b"\x05\0"), zlib.compress(b"\0"), zlib.compress(bytes(2**20)),
                 b"\x78\x01\x01\x02\0\0\0" + raw + compressed[-4:],
                 stream_for([(7, 3), (0, 16)]),  # reserved block type
                 stream_for([(3, 3), (64, 7), (0, 5), (0, 7)]),  # length before first literal
                 stream_for(h + [(0, 1), (127, 7)] * 2),  # repeat past table end
                 stream_for(h + s[:-2] + [(1, 2), (1, 2)]),  # missing end code
                 stream_for([(5, 3), (0, 14), (1, 3), (1, 3), (1, 3), (0, 3)]),
                 stream_for([(5, 3), (0, 14), (0, 12)]),  # no code-length alphabet
                 stream_for([(5, 3), (31, 5), (0, 9)])]:
        yield minimal(data)


def run(exe, root):
    """Use Draw's actual load, save, reopen and export functions."""
    h, s = literal_block()
    stream = stream_for(h + s + [(4, 3)])
    assert zlib.decompress(stream) == b"\0\0"
    samples = [("zero", minimal(stream), 2, 1, 1, b"\xff\0\0\0"), *fixtures()]
    assert {case[2] for case in samples} == {0, 1, 2}
    for label, data, _, w, h, words in samples:
        source = root / (label + (".bin" if label == "zero" else ".PnG"))
        target, export = root / (label + ".sdraw"), root / (label + "-out.png")
        source.write_bytes(data)
        subprocess.run([exe, "--convert", source, target, export], check=True, timeout=15)
        assert source.read_bytes() == data, label
        assert read_layers(target) == (w, h, [(1, "Image", 1, 100, words)], []), label
        transparent = min(words[::4]) < 255
        pixels = bytearray()
        for i in range(0, len(words), 4):
            a = words[i]
            pixels.extend((v * 255 + a // 2) // a if a else 0 for v in words[i + 1:i + 4])
            if transparent:
                pixels.append(a)
        assert read_png(export, keep_alpha=transparent) == (w, h, bytes(pixels)), label
    invalid = root / "corrupt.png"
    for count, data in enumerate(rejected(), 1):
        invalid.write_bytes(data)
        result = subprocess.run([exe, "--invalid", invalid], timeout=10)
        assert result.returncode == 0, (count, result.returncode, data[:64])
    print(f"PNG import, save and export passed for {len(samples)} images. Rejected {count} damaged or unsupported files.")
