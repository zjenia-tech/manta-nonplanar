"""Build two original Z-up binary STL examples in mm. Run examples.py OUTDIR."""

import argparse
import math
from pathlib import Path
import struct


def _triangles(wing, steps=192, rings=40):
    # The wing is a long oval with a swept centerline. Both tops are paraboloids
    # in disk coordinates, with a straight wall down to a flat base.
    def point(radius, angle):
        u, v = radius * math.cos(angle), radius * math.sin(angle)
        if wing:
            return 41 * u, 11 * v - 12 * u * u, 1.2 + 1.7 * (1 - radius * radius)
        return 15 * u, 14 * v, 1.4 + 0.8 * (1 - radius * radius)

    inner = [point(0, 0)] * steps
    for ring in range(1, rings + 1):
        outer = [point(ring / rings, math.tau * j / steps) for j in range(steps)]
        for j in range(steps):
            k = (j + 1) % steps
            yield inner[j], outer[j], outer[k]
            if ring > 1:
                yield inner[j], outer[k], inner[k]
        inner = outer
    floor = [(x, y, 0) for x, y, _ in inner]
    for j in range(steps):
        k = (j + 1) % steps
        yield floor[j], floor[k], inner[k]
        yield floor[j], inner[k], inner[j]
        yield (0, 0, 0), floor[k], floor[j]


def _write(path, wing):
    with path.open("xb") as stream:
        stream.write(struct.pack("<80sI", b"Manta sample in mm", 0))
        for count, (a, b, c) in enumerate(_triangles(wing), 1):
            ux, uy, uz = (v - w for v, w in zip(b, a))
            vx, vy, vz = (v - w for v, w in zip(c, a))
            normal = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
            length = math.hypot(*normal)
            unit = [v / length for v in normal]
            stream.write(struct.pack("<12fH", *unit, *a, *b, *c, 0))
        stream.seek(80)
        stream.write(struct.pack("<I", count))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outdir", type=Path)
    outdir = parser.parse_args().outdir
    paths = [outdir / "dome.stl", outdir / "wing.stl"]
    try:
        outdir.mkdir(exist_ok=True, parents=True)
        for path in paths:
            if path.exists() or path.is_symlink():
                parser.error(f"Refusing to overwrite {path}. Choose a new folder.")
        for path, wing in zip(paths, [False, True]):
            _write(path, wing)
            print(path)
    except OSError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
