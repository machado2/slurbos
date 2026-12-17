"""Independent checks of Slurb's chunk writer, document reader and PNG export."""
from pathlib import Path
from struct import pack, unpack
import subprocess
import zlib

DRAWING = b"SLDR\r\n\x1a\n"
PNG = b"\x89PNG\r\n\x1a\n"


# Hashes include the canonical binary PPM header, even for PNG comparisons.
RENDERS = {
    "Cove": "75b28f787449d059a4ac10ad5c866001721a16746d2aee86eed13d22c9ebdb57",
    "Draw": "927534d3df64efb9dd323b0ae59ace2d4c796ad786985e25a1ebde41e30867af",
    "Contrast": "db2b607ebd52f1334d402ef30ea31df823bbe4999e5dfe31a3d04b0a38f1a242",
    "SaveAs": "d421ba6b9f04beff62347c1def5bf3a0722614c56823570e7946e0a322925ccf",
    "Enlarged": "b777d98c2a7457d772789d3675232d10ad332261a9ac226ceb32d45b2db8453a",
    "Menu": "002c0c16741c55b85052792649743f4ff70324fc2aecb4f3b842fb7c12ec89fc",
    "Layers": "8188564ab1165b64c1a777df74e881bd8901d07fb7ca4c321033270893de6c0e",
    "Harbor": "ac4913d958cc99fd7feb50f2331ab654d04fcad2d0703d58c88596d4d93b8ee0",
    "Texture": "154d1c4e1ee669d367cf75eaa6084297e9b4c47f09a7abff2a163dc927f43c94",
}


def chunk(tag, data=b""):
    return pack(">I", len(data)) + tag + data + pack(">I", zlib.crc32(tag + data))


def chunks(path, signature):
    stream = path.read_bytes()
    assert stream.startswith(signature), path
    i = len(signature)
    records = []
    while i < len(stream):
        n, tag = unpack(">I4s", stream[i:i + 8])
        data = stream[i + 8:i + 8 + n]
        record = chunk(tag, data)
        assert len(data) == n and stream[i:i + len(record)] == record, (path, tag, i)
        records.append((tag, data))
        i += len(record)
    return records


def read_drawing(path):
    records = chunks(path, DRAWING)
    assert records[0][0] == b"HEAD" and records[1][0] == b"LAYR" and records[-1] == (b"DONE", b"")
    version, w, h, flags = unpack(">4I", records[0][1])
    assert version == 1 and flags == 0 and 0 < w * h <= 4194304
    layer = records[1][1]
    key, encoding = unpack(">II", layer[:8])
    assert key == 1 and encoding in (1, 2)
    pixels = layer[8:]
    if encoding == 2:
        assert len(pixels) % 4 == 0
        raw = bytearray()
        for i in range(0, len(pixels), 4):
            run = pixels[i]
            assert 1 <= run <= w - len(raw) // 3 % w
            raw.extend(pixels[i + 1:i + 4] * run)
        pixels = bytes(raw)
    assert len(pixels) == w * h * 3
    return (w, h, pixels), records[2:-1]


def read_png(path, *, keep_alpha=False):
    records = chunks(path, PNG)
    assert [tag for tag, data in records] == [b"IHDR", b"IDAT", b"IEND"] and not records[-1][1]
    w, h, depth, kind, compression, filtering, interlace = unpack(">2I5B", records[0][1])
    assert (depth, compression, filtering, interlace) == (8, 0, 0, 0) and kind in (2, 6)
    decoder = zlib.decompressobj()
    raw = decoder.decompress(records[1][1]) + decoder.flush()
    assert decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail
    pitch = w * (4 if kind == 6 else 3) + 1
    assert len(raw) == pitch * h and not any(raw[::pitch])
    pixels = b"".join(raw[i + 1:i + pitch] for i in range(0, len(raw), pitch))
    if keep_alpha:
        assert kind == 6
        return w, h, pixels
    if kind == 6:
        assert min(pixels[3::4]) == 255
        rgb = bytearray(3 * w * h)
        for i in range(3):
            rgb[i::3] = pixels[i::4]
        pixels = bytes(rgb)
    return w, h, pixels


def read_ppm(path):
    magic, dimensions, maximum, pixels = path.read_bytes().split(b"\n", 3)
    w, h = map(int, dimensions.split())
    assert magic == b"P6" and maximum == b"255" and len(pixels) == 3 * w * h
    return w, h, pixels


def verify_pair(page):
    expected, annotations = read_drawing(page)
    assert expected == read_png(Path(str(page) + ".png"))
    assert not annotations


def fixture(w, h, payload, *, version=1, flags=0, encoding=1, key=1, extra=b""):
    header = chunk(b"HEAD", pack(">4I", version, w, h, flags))
    layer = chunk(b"LAYR", pack(">II", key, encoding) + payload)
    return DRAWING + header + layer + extra + chunk(b"DONE")


def layer_record(key, title, pixels, *, encoding=3, visible=1, opacity=100):
    return chunk(b"LAYR", pack(">5I", key, encoding, visible, opacity, len(title) // 4) + title + pixels)


def layered(w, h, records, *, count=None, extra=b""):
    header = chunk(b"HEAD", pack(">4I", 2, w, h, len(records) if count is None else count))
    return DRAWING + header + b"".join(records) + extra + chunk(b"DONE")


def read_layers(path):
    records = chunks(path, DRAWING)
    assert records[0][0] == b"HEAD" and records[-1] == (b"DONE", b"")
    version, w, h, count = unpack(">4I", records[0][1])
    assert version == 2 and 0 < count <= 32 and 0 < w * h * count <= 8_388_608
    layers = []
    for tag, data in records[1:1 + count]:
        assert tag == b"LAYR"
        key, encoding, visible, opacity, length = unpack(">5I", data[:20])
        assert key > 0 and encoding in (3, 4) and visible in (0, 1) and opacity <= 100
        assert 0 < length <= 64 and all(layer[0] != key for layer in layers)
        title = data[20:20 + length * 4].decode("utf-32-be")
        pixels = data[20 + length * 4:]
        if encoding == 4:
            assert len(pixels) % 5 == 0
            words = bytearray()
            for i in range(0, len(pixels), 5):
                run = pixels[i]
                assert 0 < run <= w - ((len(words) // 4) % w)
                words += run * pixels[i + 1:i + 5]
            pixels = bytes(words)
        assert len(pixels) == w * h * 4
        assert all(max(pixels[i + 1:i + 4]) <= pixels[i] for i in range(0, len(pixels), 4))
        layers.append((key, title, visible, opacity, pixels))
    assert len(layers) == count
    notes = records[1 + count:-1]
    assert all(tag[:1].islower() for tag, _ in notes)
    return w, h, layers, notes


def layer_checks(exe, root):
    name = "Açúcar".encode("utf-32-be")
    blue = b"\xff\x00\x00\xff"
    red = b"\xff\xff\x00\x00"
    empty = bytes(4)
    page = layer_record(9, name, red + empty + empty)
    ink = layer_record(3, name, b"\x03" + blue, opacity=50, encoding=4)
    hidden = layer_record(20, name, b"\x03" + red, visible=0, encoding=4)
    source = root / "layers.sdraw"
    target = root / "layers-saved.sdraw"
    export = root / "layers.png"
    source.write_bytes(layered(3, 1, [page, ink, hidden], extra=chunk(b"meta", b"test")))
    subprocess.run([exe, "--convert", source, target, export], check=True, timeout=12)
    assert read_layers(source) == read_layers(target)
    assert read_png(export, keep_alpha=True) == (3, 1, b"\x7f\x00\x80\xff" + 2 * b"\x00\x00\xff\x80")
    # Each malformed record has its own freshly calculated CRC.
    invalid = root / "invalid-layer.sdraw"
    bad = [layered(3, 1, [page, page]), layered(3, 1, [ink], count=2),
           layered(3, 1, [page, ink], count=1), layered(3, 1, [page], count=0),
           layered(3, 1, [page], count=33), layered(3, 1, [page], extra=chunk(b"DATA")),
           layered(2048, 2048, [ink], count=3), layered(3, 1, [ink], extra=chunk(b"LAYR", b"x"))]
    for record in (layer_record(0, name, red * 3), layer_record(1, name, red * 3, encoding=7),
                   layer_record(1, name, red * 3, opacity=101), layer_record(1, name, red * 3, visible=2),
                   layer_record(1, name, red * 2), layer_record(1, name, red * 4),
                   layer_record(1, name, b"\0\xff\0\0" * 3),
                   layer_record(1, name, b"\x04" + blue, encoding=4),
                   layer_record(1, name, b"\x00" + red + b"\x03" + blue, encoding=4),
                   layer_record(1, name, b"\x02" + red, encoding=4),
                   layer_record(1, pack(">I", 0xd800), red * 3),
                   layer_record(1, pack(">I", 0x110000), red * 3),
                   layer_record(1, pack(">I", 10), red * 3), layer_record(1, b"", red * 3),
                   layer_record(1, name * 11, red * 3)):
        bad.append(layered(3, 1, [record]))
    for i, data in enumerate(bad):
        invalid.write_bytes(data)
        result = subprocess.run([exe, "--invalid", invalid], timeout=6)
        assert result.returncode == 0, (i, result.returncode)
    print(f"Editable layers, transparency, hidden pixels and {len(bad)} malformed layer documents passed.")


def png_run_checks(exe, root):
    # Exercise fixed-code length boundaries, the 258-byte maximum match,
    # rows that end exactly at a run, and straight-alpha reconstruction.
    for alpha in (False, True):
        unit = 4 if alpha else 3
        samples = bytearray()
        expected = bytearray()
        for run in range(1, 131):
            value = bytes((run, 255 - run, run ^ 123))
            if alpha:
                a = (run * 7) % 255
                rgb = bytes((c * a + 127) // 255 for c in value)
                samples += (bytes([a]) + rgb) * run
                expected += (bytes((c * 255 + a // 2) // a for c in rgb) + bytes([a])) * run
            else:
                samples += value * run
                expected += value * run
        w, h = len(samples) // unit, 3
        page = (layered(w, h, [layer_record(7, "A".encode("utf-32-be"), samples * h)])
                if alpha else fixture(w, h, samples * h))
        source = root / f"runs-{unit}.sdraw"
        source.write_bytes(page)
        png = source.with_suffix(".png")
        subprocess.run([exe, "--convert", source, root / f"copy-{unit}.sdraw", png], check=True, timeout=15)
        assert read_png(png, keep_alpha=alpha) == (w, h, expected * h)
        assert chunks(png, PNG)[1][1][2] & 7 == 3
        assert png.stat().st_size < len(expected)

    # A raw 640 x 432 RGBA export overflows a 1 MiB guest grant.
    # Transparent runs should leave ample room for sparse art.
    w, h = 640, 432
    title = "Vazio".encode("utf-32-be")
    row = b"".join(bytes([count]) + bytes(4) for count in (255, 255, 130))
    source = root / "transparent.sdraw"
    source.write_bytes(layered(w, h, [layer_record(1, title, row * h, encoding=4)]))
    png = source.with_suffix(".png")
    subprocess.run([exe, "--convert", source, root / "copy-empty.sdraw", png], check=True, timeout=20)
    assert read_png(png, keep_alpha=True) == (w, h, bytes(w * h * 4))
    assert png.stat().st_size < 1048576
    print(f"RGB and RGBA fixed Huffman runs passed. The empty 640 x 432 RGBA image took {png.stat().st_size} bytes.")


def conversions(exe, root):
    layer_checks(exe, root)
    png_run_checks(exe, root)
    # At 28 x 771 a complete RGB stream occupies exactly 65535 bytes,
    # including the filter bytes. Other cases split triples across blocks.
    for w, h in ((1, 1), (28, 771), (28, 772), (320, 200)):
        pixels = bytes((i * 131 + i // w) % 256 for i in range(w * h * 3))
        info = [(b"meta", "Título = São Luís".encode()), (b"fUTR", b"\xff\0\x9c")]
        document = fixture(w, h, pixels, extra=b"".join(chunk(*item) for item in info))
        ppm = f"P6\n{w} {h}\n255\n".encode() + pixels
        for kind, source in (("ppm", ppm), ("sdraw", document)):
            incoming = root / "unlabelled"
            incoming.write_bytes(source)
            saved = root / f"{kind}-{w}-{h}.sdraw"
            png = saved.with_suffix(".PnG" if h == 771 else ".png")
            subprocess.run([exe, "--convert", incoming, saved, png], check=True, timeout=12)
            actual, notes = read_drawing(saved)
            assert actual == (w, h, pixels) == read_png(png)
            assert notes == (info if kind == "sdraw" else [])
    # Intact checksums isolate structural validation from integrity checks.
    pixel = b"abc"
    base = fixture(1, 1, pixel)
    extra = chunk(b"LAYR", pack(">II", 2, 1) + pixel)
    invalid = root / "bad.sdraw"
    for data in (base[:-1], base + b"x", base[:8] + b"\xff" * 4 + base[12:],
                 fixture(1, 1, pixel, version=2), fixture(1, 1, pixel, flags=1),
                 fixture(1, 1, pixel, encoding=3), fixture(1, 1, pixel, key=0),
                 fixture(1, 1, pixel, extra=extra), fixture(1, 1, pixel, extra=chunk(b"FUTR")),
                 fixture(1, 1, pixel, extra=chunk(b"mETA", bytes(65525))),
                 fixture(1, 1, pixel, extra=chunk(b"meta") * 257),
                 fixture(16384, 16384, pixel), fixture(0, 1, pixel), fixture(2, 1, pixel),
                 fixture(2, 1, b"\x00abc", encoding=2), fixture(2, 1, b"\x01abc", encoding=2),
                 fixture(2, 2, b"\x03abc\x01def", encoding=2)):
        invalid.write_bytes(data)
        subprocess.run([exe, "--invalid", invalid], check=True, timeout=6)
    print("Slurb drawings, PPM imports, opaque annotations, malformed chunks and PNG scanlines passed.")
