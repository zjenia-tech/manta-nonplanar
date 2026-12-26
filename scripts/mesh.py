"""Read STL coordinates as mm and estimate wide planar treads on a Z-up mesh.

This is a highest-surface projection. It cannot detect collisions, reconstruct
overhangs, or certify that the input is a closed, printable solid.
"""
from pathlib import Path
import re
import struct

import numpy as np


MAX_BYTES = 100_000_000
MAX_FACES = 2_000_000
MAX_WORK = 90_000_000  # triangle bounding-box samples across the whole height map
_BINARY = np.dtype([("normal", "<f4", 3), ("points", "<f4", (3, 3)), ("attr", "<u2")])
_NUMBER = rb"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
_TRIPLE = rb"\s+".join([_NUMBER] * 3)
_FACET = re.compile(
    rb"facet\s+normal\s+" + _TRIPLE + rb"\s+outer\s+loop"
    + (rb"\s+vertex\s+" + _TRIPLE) * 3 + rb"\s+endloop\s+endfacet(?=\s|$)", re.I
)
_SKIP = re.compile(rb"\s*")
# Stop at a line break, also allowing a header and facet on one line.
_NAME = re.compile(rb"(?:end)?solid\b[^\r\n]{0,4096}?(?=\r|\n|$|[ \t]facet\s+normal\b)", re.I)


def _ascii_values(data):
    pos = _SKIP.match(data, 3 if data.startswith(b"\xef\xbb\xbf") else 0).end()
    opened = False
    count = 0
    while pos < len(data):
        name = _NAME.match(data, pos)
        if name:
            start = data[pos:pos + 5].lower() == b"solid"
            if start == opened:
                raise ValueError("Mismatched STL solid markers.")
            opened = start
            pos = _SKIP.match(data, name.end()).end()
            continue
        facet = _FACET.match(data, pos)
        if not facet:
            raise ValueError("Invalid or incomplete ASCII STL facet.")
        count += 1
        if count > MAX_FACES:
            raise ValueError("Simplify the STL to 2 million faces or fewer.")
        for i, number in enumerate(facet.groups()):
            if len(number) > 80:
                raise ValueError("Invalid STL numeric field.")
            value = float(number)
            if not np.isfinite(value):
                raise ValueError("Non-finite STL number.")
            if i >= 3:  # ignore facet normals
                yield value
        pos = _SKIP.match(data, facet.end()).end()
    if opened or not count:
        raise ValueError("Incomplete or empty ASCII STL.")


def read_stl(path):
    """Return a (faces, 3, 3) array of triangle vertices without any rescaling."""
    try:
        file = Path(path)
        if not file.is_file():
            raise ValueError("Choose a regular STL file.")
        if file.stat().st_size > MAX_BYTES:
            raise ValueError("STL exceeds 100 MB. Try a simplified binary STL.")
        with file.open("rb") as src:
            data = src.read(MAX_BYTES + 1)
    except OSError as exc:
        raise ValueError(f"Unable to open STL file ({exc.strerror}).") from exc
    if len(data) > MAX_BYTES or not data:
        raise ValueError("The STL must be nonempty and no larger than 100 MB.")
    n = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else 0
    end = 84 + n * _BINARY.itemsize
    # Binary headers can also begin with 'solid'. Check the declared size first.
    if 0 < n <= MAX_FACES and 0 <= len(data) - end <= 1024 and not data[end:].strip(b"\0 \t\r\n"):
        facets = np.frombuffer(data, dtype=_BINARY, count=n, offset=84)
        if not np.isfinite(facets["normal"]).all():
            raise ValueError("Non-finite binary facet normal.")
        tri = facets["points"].astype(np.float64)
    elif b"\0" not in data and re.match(rb"(?:\xef\xbb\xbf)?\s*(?:solid|facet)\b", data, re.I):
        tri = np.fromiter(_ascii_values(data), dtype=np.float64).reshape(-1, 3, 3)
    else:
        raise ValueError("Invalid STL or inconsistent binary triangle count.")
    _validate(tri)
    return tri


def _validate(tri):
    if tri.ndim != 3 or tri.shape[1:] != (3, 3) or not 0 < len(tri) <= MAX_FACES:
        raise ValueError("Expected a nonempty array of at most 2 million STL triangles.")
    if not np.isfinite(tri).all() or tri.min() < -1e6 or tri.max() > 1e6:
        raise ValueError("Coordinates must be finite and within 1,000,000 mm of the origin.")


def raster(tri, n=520):
    """Sample the highest triangle at each XY point. Missing cells are NaN.

    A bounded vectorized scan processes one triangle batch at a time. Sorting
    faces or trusting their winding is unnecessary, even for overlapping parts.
    """
    if not isinstance(n, (int, np.integer)) or not 3 <= n <= 2048:
        raise ValueError("Resolution must be an integer from 3 to 2048.")
    tri = np.asarray(tri, dtype=np.float64)
    _validate(tri)
    pts = tri.reshape(-1, 3)
    origin = pts.min(axis=0)[:2]
    spans = pts.max(axis=0)[:2] - origin
    dx = float(max(spans)) / (n - 1)
    if dx < 1e-8 or min(spans) < 2 * dx:
        raise ValueError("Top view is too small or narrow. Check units and orientation.")
    w, h = np.minimum(n, 1 + np.floor(spans / dx + 1e-8).astype(int))
    x = origin[0] + dx * np.arange(w)
    y = origin[1] + dx * np.arange(h)
    z = np.full(w * h, np.nan)
    budget = MAX_WORK
    eps = 1e-7
    for base in range(0, len(tri), 32_768):
        block = tri[base:base + 32_768]
        grid = (block[:, :, :2] - origin) / dx
        ax, ay = grid[:, 0].T
        ux, uy = (grid[:, 1] - grid[:, 0]).T
        vx, vy = (grid[:, 2] - grid[:, 0]).T
        az, bz, cz = block[:, :, 2].T
        det = ux * vy - uy * vx
        lower = np.maximum(0, np.ceil(grid.min(axis=1) - eps).astype(np.int64))
        upper = np.minimum([w - 1, h - 1], np.floor(grid.max(axis=1) + eps).astype(np.int64))
        nx, ny = np.maximum(0, upper - lower + 1).T
        sizes = np.where(np.abs(det) > 1e-12, nx * ny, 0)
        ends = np.cumsum(sizes)
        budget -= int(ends[-1])
        if budget < 0:
            raise ValueError("Projection is too expensive. Simplify the mesh or reduce resolution.")
        # Flatten box samples so that even a single huge facet fits the memory cap.
        for left in range(0, ends[-1], 200_000):
            seq = np.arange(left, min(left + 200_000, ends[-1]), dtype=np.int64)
            k = np.searchsorted(ends, seq, side="right")
            offset = seq - (ends[k] - sizes[k])
            a = lower[k, 0] + offset % nx[k]
            b = lower[k, 1] + offset // nx[k]
            rx, ry = a - ax[k], b - ay[k]
            u = (rx * vy[k] - ry * vx[k]) / det[k]
            v = (ry * ux[k] - rx * uy[k]) / det[k]
            keep = (u >= -eps) & (v >= -eps) & (u + v <= 1 + eps)
            ix = k[keep]
            # Clip floating-point overshoot at shared edges before interpolation.
            weights = np.maximum(0, np.stack((1 - u[keep] - v[keep], u[keep], v[keep])))
            top = (weights[0] * az[ix] + weights[1] * bz[ix] + weights[2] * cz[ix]) / weights.sum(axis=0)
            np.fmax.at(z, b[keep] * w + a[keep], top)
    if np.isfinite(z).sum() < 3:
        raise ValueError("No usable top surface. Check the print orientation and mesh.")
    return x, y, z.reshape(h, w)


def analyze(x, y, z, layer, width):
    """Estimate projected area with treads at least two line widths across."""
    try:
        layer, width = float(layer), float(width)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Expected numeric layer height and line width in mm.") from exc
    if not (1e-6 <= layer <= 100 and 1e-6 <= width <= 100):
        raise ValueError("Layer height and line width must be between 0.000001 and 100 mm.")
    x, y, z = (np.asarray(a, dtype=float) for a in (x, y, z))
    if (x.ndim != 1 or y.ndim != 1 or z.shape != (len(y), len(x)) or min(z.shape) < 3
            or not np.isfinite(x).all() or not np.isfinite(y).all() or np.isinf(z).any()):
        raise ValueError("Expected an XY grid and heights from raster().")
    dx, dy = (float((a[-1] - a[0]) / (len(a) - 1)) for a in (x, y))
    if not (1e-8 <= dx <= 1e6 and 1e-8 <= dy <= 1e6):
        raise ValueError("Invalid XY spacing.")
    if not (np.allclose(np.diff(x), dx, atol=1e-9) and np.allclose(np.diff(y), dy, atol=1e-9)):
        raise ValueError("Use a uniform grid from raster().")
    valid = np.isfinite(z)
    n = int(valid.sum())
    if not n:
        raise ValueError("No height samples available.")
    gx = (z[1:-1, 2:] - z[1:-1, :-2]) / (2 * dx)
    gy = (z[2:, 1:-1] - z[:-2, 1:-1]) / (2 * dy)
    slope = np.hypot(gx, gy)
    mask = np.zeros_like(valid)
    mask[1:-1, 1:-1] = (valid[1:-1, 1:-1] & np.isfinite(slope)
                        & (slope >= np.tan(np.radians(0.5))) & (slope <= layer / (2 * width)))
    wide = int(mask.sum())
    return {"wide_percent": 100.0 * wide / n, "projected_mm2": n * dx * dy,
            "wide_mm2": wide * dx * dy, "grid_mm": dx}, mask
