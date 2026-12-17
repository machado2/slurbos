"""Share one private build of the desktop libraries across timed test processes."""
import json
from pathlib import Path
import sys

from compiler import driver

DESKTOP = Path(__file__).resolve().parent


def commands(stage):
    built = {}
    for package in ("graphics", "gui", "apps"):
        root = DESKTOP / package
        for name, *_ in driver.targets(root, None, True):
            # Keep every executable, its runtime and its provider copies private.
            # dependencies() still validates each package graph and reuses the
            # same provider builds for the duration of this suite only.
            output = stage / package / name
            libraries = driver.dependencies(root, output, stage, built)
            yield (f"{package} {name}",
                   [sys.executable, "-m", "desktop.quick", package, name, output, json.dumps(libraries)])


def test(package, name, output, libraries):
    root = DESKTOP / package
    (target,) = driver.targets(root, name, True)
    _, sources, entry, kind, native = target
    return driver.compile_target(name, sources, entry, Path(output), "test", kind, json.loads(libraries),
                                 native, root / "build/slurb/.cache", driver.manifest(root)["package"]["name"],
                                 quick_assembly=driver.WINDOWS)


if __name__ == "__main__":
    sys.exit(test(*sys.argv[1:]))
