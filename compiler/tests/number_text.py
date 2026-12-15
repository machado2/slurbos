"""Generated checks of number text: parsing must round correctly and printing
must give the shortest text that reads back as the same value. Python's
exact arithmetic gives the expected results."""
from decimal import Decimal, getcontext
from fractions import Fraction
import random
import struct


def js(digits, n):
    """Digits d1..dk with value 0.d1..dk * 10^n, formatted as Slurb prints."""
    k = len(digits)
    if k <= n <= 21:
        return digits + "0" * (n - k)
    if 0 < n <= 21:
        return digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return "0." + "0" * -n + digits
    mantissa = digits[0] + ("." + digits[1:] if k > 1 else "")
    return f"{mantissa}e{'+' if n > 0 else '-'}{abs(n - 1)}"


def single(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def shortest(x, is_single):
    if x != x:
        return "NaN"
    if x in (float("inf"), float("-inf")):
        return ("-" if x < 0 else "") + "Infinity"
    if x == 0:
        return "-0" if str(x).startswith("-") else "0"
    sign = "-" if x < 0 else ""
    x = abs(x)
    for p in range(1, 18):
        text = "%.*e" % (p - 1, x)
        try:
            if (single(float(text)) if is_single else float(text)) == x:
                break
        except OverflowError:
            pass
    mantissa, exponent = text.split("e")
    return sign + js(mantissa.replace(".", "").rstrip("0") or "0", int(exponent) + 1)


def round_single(text):
    """Round decimal text to binary32 directly, without rounding through binary64."""
    exact = Fraction(text)
    if exact == 0:
        return -0.0 if text.startswith("-") else 0.0
    try:
        bits = struct.unpack("I", struct.pack("f", float(exact)))[0]
    except OverflowError:
        bits = 0x7F7FFFFF
    best = None
    for step in range(-3, 4):
        b = (bits & 0x7FFFFFFF) + step
        if not 0 <= b <= 0x7F800000:
            continue
        y = struct.unpack("f", struct.pack("I", b))[0]
        error = abs((Fraction(2) ** 128 if b == 0x7F800000 else Fraction(y)) - abs(exact))
        if best is None or error < best[0] or (error == best[0] and b % 2 == 0):
            best = (error, b)
    value = struct.unpack("f", struct.pack("I", best[1]))[0]
    return -value if exact < 0 else value


def texts(is_single, rng):
    if is_single:
        out = ["0", "0.1", "3.4028235e38", "3.4028236e38", "1.4e-45", "7e-46", "7.1e-46",
               "1.17549435e-38", "16777217", "16777219", "3047523.25", "0.333333333333333333333"]
        for _ in range(300):
            x = struct.unpack("f", struct.pack("I", rng.getrandbits(31)))[0]
            if x == x and x != float("inf"):
                out.append(shortest(x, True))
        for _ in range(200):
            digits = "".join(rng.choice("0123456789") for _ in range(rng.randint(1, 30)))
            out.append(f"{digits}e{rng.randint(-60, 30)}")
        return out
    out = ["0", "-0", "1", "0.1", "1e22", "1e23", "9007199254740993", "4.9e-324",
           "2.4703282292062327e-324", "2.4703282292062328e-324", "1e-400",
           "2.2250738585072011e-308", "1.7976931348623157e308", "1.7976931348623158e308",
           ".5", "5.", "+3.25", "0.000001", "1e21", "00000.0000123e+5", "1E-7",
           "0." + "0" * 300 + "2470328229206232720882538" + "9" * 900]
    for _ in range(400):
        x = struct.unpack("d", struct.pack("Q", rng.getrandbits(63)))[0]
        if x == x and x != float("inf"):
            out.append(repr(x))
    for _ in range(300):
        digits = "".join(rng.choice("0123456789") for _ in range(rng.randint(1, 40)))
        out.append(f"{digits}e{rng.randint(-345, 300)}")
    getcontext().prec = 1200
    for _ in range(150):
        # The exact midpoint between two neighbouring values.
        bits = rng.getrandbits(62) + 1
        low = struct.unpack("d", struct.pack("Q", bits))[0]
        high = struct.unpack("d", struct.pack("Q", bits + 1))[0]
        middle = (Decimal(low) + Decimal(high)) / 2
        out.append(format(middle, "e"))
    return out


def literals(is_single, seed=11):
    """Literal tokens and their IEEE encodings, including both sides of
    underflow, ties, long inputs and values not roundable via binary64."""
    items = texts(is_single, random.Random(seed))
    getcontext().prec = 1200
    half = Decimal(2) ** (-150 if is_single else -1075)
    tie = 1 + Decimal(2) ** (-24 if is_single else -53)
    for value in (half, tie, tie * 3 - 2):
        for offset in (-1, 0, 1):
            items.append(format(value * (1 + Decimal(offset).scaleb(-900)), "e"))
    for index, item in enumerate(items):
        text = item.lstrip("+")
        if text.startswith("."):
            text = "0" + text
        if text.endswith("."):
            text += "0"
        if "." not in text and "e" not in text.lower():
            text += ".0"
        if index % 3 == 1 and not text.startswith("-"):
            text = "-" + text
        value = round_single(text) if is_single else float(text)
        if abs(value) != float("inf"):
            yield text, struct.pack(">f" if is_single else ">d", value).hex()


def case(is_single, seed=7):
    """A program printing each parsed value, and its expected output."""
    rng = random.Random(seed)
    items = texts(is_single, rng)
    expected = []
    for text in items:
        value = round_single(text) if is_single else float(text)
        result = shortest(value, is_single)
        expected.append("overflow" if result.endswith("Infinity") else result)
    method = "ParseFloat" if is_single else "ParseDouble"
    source = "\n".join([
        "module Numbers;",
        "[OnUnhandled(Std.ReportUnhandled)]",
        "int Main() {",
        "    let items = [",
        ",\n".join(f'        "{t}"' for t in items),
        "    ];",
        "    foreach (s in items) {",
        f"        let r = try s.{method}();",
        '        match (r) { Ok(x) => Print($"{x}\\n"), Err(e) => Print("overflow\\n") }',
        "    }",
        "    return 0;",
        "}", ""])
    return source.encode(), ("\n".join(expected) + "\n").encode()
