"""Finite-domain oracle for pattern coverage, independent of compiler lowering."""
from itertools import product
from random import Random
import subprocess


def classify(rows, universe):
    seen = set()
    for _, members, guarded in rows:
        if not members - seen:
            return "unreachable arm"
        if not guarded:
            seen.update(members)
    return "nonexhaustive match" if universe - seen else "accepted"


def combinations(rng, atoms, universe, count):
    for i in range(count):
        rows = []
        live = set()
        for _ in range(rng.randint(1, 10)):
            alternatives = rng.sample(atoms, rng.randint(1, 3))
            pat = " | ".join(x[0] for x in alternatives)
            members = set().union(*(x[1] for x in alternatives))
            guarded = rng.random() < 0.2
            # Generate a mix of valid matches and both failure modes.
            if i % 3 and not members - live:
                continue
            rows.append((pat, members, guarded))
            if not guarded:
                live.update(members)
        if i % 3 == 2 and live != universe:
            rows.append(("_", universe, False))
        yield rows


def cases():
    rng = Random(2701)
    for ty, shape in (("(bool,bool,bool)", "({},{},{})"), ("(bool,(bool,bool))", "({},({},{}))")):
        universe = set(product(("true", "false"), repeat=3))
        atoms = []
        for pat in product(("true", "false", "_"), repeat=3):
            members = {value for value in universe if all(p == "_" or p == v for p, v in zip(pat, value))}
            atoms.append((shape.format(*pat), members))
        for rows in combinations(rng, atoms, universe, 360):
            yield ty, rows, universe

    universe = set(product(("None", "Some(true)", "Some(false)"), ("true", "false")))
    atoms = []
    for left, right in product(("None", "Some(true)", "Some(false)", "Some(_)", "_"), ("true", "false", "_")):
        members = {(x, y) for x, y in universe if (left == "_" or left == x or (left == "Some(_)" and x != "None"))
                   and (right == "_" or right == y)}
        atoms.append((f"({left},{right})", members))
    for rows in combinations(rng, atoms, universe, 180):
        yield "(bool?,bool)", rows, universe

    for ty, first in (("byte", 0), ("sbyte", -128)):
        universe = set(range(first, first + 256))
        rows = [(str(n), {n}, False) for n in sorted(universe)]
        rng.shuffle(rows)
        yield ty, rows, universe
        yield ty, rows[:-1], universe
        yield ty, rows + [("_", universe, False)], universe
        yield ty, rows[:-1] + [("_", universe, False)], universe
        yield ty, rows[:32] + [rows[8]], universe


def test(compilers):
    counts = {}
    for ty, rows, universe in cases():
        expected = classify(rows, universe)
        arms = ", ".join(f"{pat}{' if guard' if guarded else ''} => {i}"
                         for i, (pat, _, guarded) in enumerate(rows))
        data = ("module Cover; int F(" + ty + " x, bool guard) => match x { " + arms + " };\n").encode()
        for compiler in compilers:
            result = subprocess.run([compiler], input=data, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=10)
            if expected == "accepted":
                assert result.returncode == 0, (compiler, data, result.stderr)
            else:
                assert result.returncode != 0 and expected.encode() in result.stderr, (compiler, data, expected, result.stderr)
        counts[expected] = counts.get(expected, 0) + 1
    print(f"Checked {sum(counts.values())} pattern matrices per stage ({counts}).", flush=True)
