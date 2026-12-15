"""The test picture of programs/picture.slurb, and the frame hash the kernel
reports for it, so that every platform can be checked against the same
pixels."""
import struct
import zlib

WIDTH, HEIGHT = 1024, 768


def pixel(x, y):
    """The 0x00RRGGBB value at x, y."""
    if 412 <= x < 612 and 334 <= y < 434:
        if ((x - 412) // 10 + (y - 334) // 10) % 2 == 0:
            return 0xffd700
        return 0x202020
    if x < 4 or y < 4 or x >= 1020 or y >= 764:
        return 0xffffff
    return (x // 4) << 16 | (y // 3) << 8 | ((x // 32 + y // 32) % 2) * 96 + 64


def picture():
    """Every pixel, row by row."""
    return [pixel(x, y) for y in range(HEIGHT) for x in range(WIDTH)]


def frame_hash(pixels):
    """FNV-1a with one step per pixel's 24-bit value, as ScreenClose."""
    h = 2166136261
    for value in pixels:
        h = ((h ^ (value & 0xffffff)) * 16777619) & 0xffffffff
    return h


EXPECTED = None


def expected():
    """The hash the kernel prints after showing the test picture."""
    global EXPECTED
    if EXPECTED is None:
        EXPECTED = frame_hash(picture())
    return EXPECTED


def mismatches(pixels):
    """Positions whose 24-bit value differs from the picture."""
    return [(i % WIDTH, i // WIDTH) for i, (a, b) in enumerate(zip(pixels, picture()))
            if (a ^ b) & 0xffffff]


def read_png(path):
    """Width, height and 0xRRGGBB pixels of an 8-bit RGB or RGBA PNG."""
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    at, packed = 8, b""
    while at < len(data):
        length, kind = struct.unpack(">I4s", data[at:at+8])
        body = data[at+8:at+8+length]
        if kind == b"IHDR":
            width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", body)
            assert depth == 8 and colour in (2, 6) and interlace == 0, (depth, colour, interlace)
            size = 3 if colour == 2 else 4
        elif kind == b"IDAT":
            packed += body
        at += 12 + length
    raw = zlib.decompress(packed)
    stride = width * size
    rows, previous = [], bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        kind, row = raw[start], bytearray(raw[start+1:start+1+stride])
        for i in range(stride):
            left = row[i - size] if i >= size else 0
            up = previous[i]
            corner = previous[i - size] if i >= size else 0
            if kind == 1:
                row[i] = (row[i] + left) & 255
            elif kind == 2:
                row[i] = (row[i] + up) & 255
            elif kind == 3:
                row[i] = (row[i] + (left + up) // 2) & 255
            elif kind == 4:
                p = left + up - corner
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - corner)
                row[i] = (row[i] + (left if pa <= pb and pa <= pc else up if pb <= pc else corner)) & 255
        rows.append(row)
        previous = row
    pixels = [r[i] << 16 | r[i+1] << 8 | r[i+2] for r in rows for i in range(0, stride, size)]
    return width, height, pixels


def centred(width, height, pixels):
    """The 1024 by 768 pixels in the middle of a larger screen, as the
    guest places the surface, and whether everything around them is black."""
    left, top = (width - WIDTH) // 2, (height - HEIGHT) // 2
    inner = [pixels[(top + y) * width + left + x] for y in range(HEIGHT) for x in range(WIDTH)]
    border = all(pixels[y * width + x] == 0 for y in range(height) for x in range(width)
                 if not (left <= x < left + WIDTH and top <= y < top + HEIGHT))
    return inner, border


if __name__ == "__main__":
    print(f"{expected():08x}")
