"""Check both sides of every binary32 and binary64 power-of-two transition."""
from decimal import Decimal, getcontext
from hashlib import sha256
from pathlib import Path
import re
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
WINDOWS = sys.platform == "win32"
COMPILER = ROOT / ("build/windows/slurb.exe" if WINDOWS else "build/linux/stage3")


def boundaries(fraction_bits, exponent_bits, code):
    """The values on either side of each midpoint have known bit patterns."""
    width = 1 + fraction_bits + exponent_bits
    sign_bit = 1 << (width - 1)

    def value(bits):
        return Decimal.from_float(struct.unpack(code, bits.to_bytes(width // 8, "big"))[0])

    # Include zero and each subnormal leading bit, then all normal exponents.
    transitions = [1 << bit for bit in range(fraction_bits)]
    transitions.extend(exp << fraction_bits for exp in range(1, (1 << exponent_bits) - 1))
    for index, transition in enumerate(transitions):
        # Probe both adjacent spacings, including the point where they differ.
        for left in (transition - 1, transition):
            middle = (value(left) + value(left + 1)) / 2
            # Move by one unit in the 901st significant digit. Correct rounding
            # must account for the tail even after the first 800 digits agree.
            step = Decimal(1).scaleb(middle.adjusted() - 900)
            for offset in (-1, 0, 1):
                x = middle + offset * step
                expected = left + int(offset > 0 or (offset == 0 and left % 2))
                if (index + left + offset) % 2:
                    x = -x
                    expected |= sign_bit
                yield format(x, "e"), expected.to_bytes(width // 8, "big").hex()


def main():
    # Every dyadic midpoint fits in fewer than 800 decimal digits.
    getcontext().prec = 1050
    for kind, frac, exp, code, reg in (("float", 23, 8, ">f", "eax"), ("double", 52, 11, ">d", "rax")):
        cases = list(boundaries(frac, exp, code))
        digest = sha256()
        for start in range(0, len(cases), 32):
            batch = cases[start:start + 32]
            source = "module Boundaries;\n" + "".join(
                f"{kind} F{i}() => {number};\n" for i, (number, _) in enumerate(batch))
            run = subprocess.run([COMPILER], input=source.encode(), capture_output=True, timeout=60)
            if run.returncode:
                raise RuntimeError((kind, start, run.stderr, run.stdout[-200:]))
            bits = re.findall(rf"^mov {reg},0x([a-f0-9]+)$", run.stdout.decode(), re.M)
            if len(bits) != len(batch):
                raise RuntimeError((kind, start, len(bits)))
            for (number, expected), actual in zip(batch, bits):
                if actual != expected:
                    raise RuntimeError((kind, number, expected, actual))
                digest.update(bytes.fromhex(actual))
        print(f"{len(cases)} {kind} values passed, SHA-256 {digest.hexdigest()}", flush=True)


if __name__ == "__main__":
    main()
