"""Capture SlurbOS presentations during a reproducible, headless input script.

Run from a built repository with python kernel/tests/frames.py. A separate
test executable emits damage rectangles and pixel rows on its error stream.
This diagnostic collection measures bytes, not time to physical display.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import os
import struct
import subprocess
import sys
import zlib

import screen
import windows

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import build  # noqa: E402

WIDTH, HEIGHT = 1024, 768
HEADER = struct.Struct("<4s4I")


def link(work, objects=None):
    if objects is None:
        ext = ".obj" if build.HOST == "windows" else ".o"
        objects = [build.OUT / (name + ext) for name in build.hosted_order()]
    adapter = build.PLATFORM / build.HOST / "entry.asm"
    traced = build.assemble(adapter, str(work / "trace-platform"), build.HOST,
                            "-I" + str(build.OUT) + "/", "-DTRACE_SCREEN")
    target = work / ("screen-trace" + build.EXE)
    build.link(target, [traced, *objects[1:]])
    return target


def save_png(path, pixels):
    def chunk(tag, body):
        return (struct.pack(">I", len(body)) + tag + body +
                struct.pack(">I", zlib.crc32(tag + body)))
    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)
    raw = bytearray()
    for y in range(HEIGHT):
        row = pixels[y * WIDTH * 4:(y + 1) * WIDTH * 4]
        rgb = bytearray(WIDTH * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[2::4], row[1::4], row[::4]
        raw.append(0)
        raw.extend(rgb)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
                     chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def pictures(stream):
    pixels = bytearray(WIDTH * HEIGHT * 4)
    offset = 0
    while offset < len(stream):
        magic, x, y, w, h = HEADER.unpack_from(stream, offset)
        if magic != b"SRF1" or not w or not h or x + w > WIDTH or y + h > HEIGHT:
            raise ValueError(f"Invalid presentation at byte {offset}")
        offset += HEADER.size
        size = WIDTH * h * 4
        if offset + size > len(stream):
            raise ValueError("Incomplete presentation")
        pixels[y * WIDTH * 4:(y + h) * WIDTH * 4] = stream[offset:offset + size]
        offset += size
        yield (x, y, w, h), pixels


def record(exe, commands, output=None, every=False):
    result = subprocess.run([exe], env=dict(os.environ, SLURB_SCREEN="none"),
                            input=commands, capture_output=True, timeout=45, check=True)
    rects = []
    checksums = []
    for rect, image in pictures(result.stderr):
        rects.append(rect)
        checksums.append(zlib.crc32(image))
        if every and output:
            save_png(output.with_name(f"{output.name}-{len(rects):03}.png"), image)
    if not rects:
        raise ValueError("No presentations recorded")
    if output:
        save_png(output.with_suffix(".png"), image)
        output.with_suffix(".in").write_bytes(commands)
        output.with_suffix(".txt").write_text(
            "".join(f"{n} {x} {y} {w} {h} {crc:08x}\n"
                    for n, ((x, y, w, h), crc) in enumerate(zip(rects, checksums), 1)), encoding="ascii")
    return result.stdout, image, rects, checksums


def script(events):
    return ("desktop\n" + windows.script(events) + "e\nscreen\npages\nhalt\n").encode()


def examples():
    from windows import keys, click, drag
    apps, beside, switch, tile = (("k", code) for code in (7, 32, 11, 20))
    first = [*keys("3Ana")]
    pair = [*first, apps, beside, *keys("2abc")]
    return {
        "apps": [], "order": first, "beside": pair,
        "resized": [*pair, *drag(512, 360, 606, 360), switch],
        "floating": [*pair, tile, *click(142, 91)],
    }


REFERENCE = {
    "apps": 0x05ea52ea, "order": 0x84ad6b94, "beside": 0x721a8093,
    "resized": 0xdb1a2300, "floating": 0xffec5960,
}


def check(exe, key, data, output=None, every=False):
    stdout, image, rects, checksums = record(exe, data, output, every)
    actual = screen.frame_hash(memoryview(image).cast("I"))
    if f"last frame {actual:08x}\n".encode() not in stdout:
        raise ValueError(f"Captured pixels differ from the kernel hash, {stdout!r}")
    if key in REFERENCE and actual != REFERENCE[key]:
        raise ValueError(f"{key} pixels changed to {actual:08x}, trace {output}, frames {checksums}")
    if key == "order" and (len(rects) < 3 or any(w > 358 or h > 30 for _, _, w, h in rects[-3:])):
        raise ValueError(f"One letter invalidated too much of the form, {rects[-3:]}")
    if key == "beside" and any(w > 248 or h > 44 for _, _, w, h in rects[-3:]):
        raise ValueError(f"Unexpected Tally damage, {rects[-3:]}")
    copied = sum(w * h * 4 for _, _, w, h in rects)
    print(f"{key}  {len(rects)} presentations  {copied:,} bytes  {actual:08x}")


def verify(objects=None, custom=None, every=False):
    dest = build.OUT / "screen-traces"
    dest.mkdir(exist_ok=True)
    scripts = ({"custom": custom.read_bytes()} if custom else
               {key: script(events) for key, events in examples().items()})
    with TemporaryDirectory(dir=build.OUT) as folder:
        exe = link(Path(folder), objects)
        for key, data in scripts.items():
            check(exe, key, data, dest / key, every)
    print(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-frames", action="store_true")
    parser.add_argument("--input", type=Path, help="single session ending with screen, pages and halt")
    args = parser.parse_args()
    verify(custom=args.input, every=args.all_frames)
