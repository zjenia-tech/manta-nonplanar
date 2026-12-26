"""Advisory finished-surface relief screen for Manta, in millimetres."""
import math
import numpy as np


def _maximum(a, k, axis):
    """Maximum within k cells, with linear work even for a very wide window."""
    a = np.moveaxis(a, axis, -1)
    n = a.shape[-1]
    if k >= n - 1:
        out = np.broadcast_to(a.max(axis=-1, keepdims=True), a.shape)
    else:
        # Each window spans one suffix and one prefix of width-sized blocks.
        width = 2*k + 1
        tail = (-(n + 2*k)) % width
        buf = np.pad(a, ((0, 0), (k, k + tail)), constant_values=-np.inf)
        blocks = buf.reshape(len(a), -1, width)
        left = np.maximum.accumulate(blocks, axis=-1).reshape(buf.shape)
        right = np.maximum.accumulate(blocks[..., ::-1], axis=-1)[..., ::-1]
        out = np.maximum(right.reshape(buf.shape)[:, :n], left[:, 2*k:2*k+n])
    return np.moveaxis(out, -1, axis)


def _positive(v):
    if v is None:
        return None
    n = float(v)
    return n if math.isfinite(n) and n > 0 else None


def assess(x, y, z, routes, radius, height):
    """Compare the local maximum sampled Z with each proposed point's Z."""
    radius, height = _positive(radius), _positive(height)
    result = dict(assessed=False, radius_mm=radius, threshold_mm=height,
                  peak_rise_mm=None, points_checked=0, flagged_points=0,
                  worst_xyz_mm=None, explanation='')
    if radius is None or height is None:
        result['explanation'] = 'Missing a positive profile radius or height threshold.'
        return result
    if routes is None or not any(len(r) for r in routes):
        result['explanation'] = 'No proposed path points to check.'
        return result
    x, y, z = [np.asarray(a, dtype=float) for a in (x, y, z)]
    if (x.ndim != 1 or y.ndim != 1 or min(len(x), len(y)) < 2 or
            max(len(x), len(y)) > 2048 or z.shape != (len(y), len(x))):
        raise ValueError('Expected a regular XY grid with at most 2048 cells per axis.')
    steps = [(a[-1]-a[0]) / (len(a)-1) for a in (x, y)]
    if not all(math.isfinite(s) and s > 0 and np.allclose(np.diff(a), s)
               for a, s in zip((x, y), steps)):
        raise ValueError('Expected uniformly spaced, increasing XY coordinates.')
    field = np.where(np.isfinite(z), z, -np.inf)
    # The query snaps to the nearest sample. Allow half a cell for that
    # shift and round the remaining margin out to include boundary cells.
    for axis, step in enumerate(steps[::-1]):
        k = math.ceil(min(field.shape[axis], radius/step + .5))
        field = _maximum(field, k, axis)
    best = -math.inf
    for path in routes:
        if not len(path):
            continue
        points = np.asarray(path, dtype=float)
        if (points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all()):
            raise ValueError('Invalid path samples for the relief screen.')
        indices = []
        for dim, (axis, step) in enumerate(zip((x, y), steps)):
            pos = (points[:, dim]-axis[0])/step
            if pos.min() < -1 or pos.max() > len(axis):
                result['explanation'] = 'Path extends beyond the sampled surface grid.'
                return result
            indices.append(np.rint(pos).clip(0, len(axis)-1).astype(np.intp))
        rise = field[indices[1], indices[0]] - points[:, 2]
        if not np.isfinite(rise).all():
            result['explanation'] = 'Some points lack nearby surface samples. Screen incomplete.'
            return result
        result['points_checked'] += len(points)
        result['flagged_points'] += int(np.count_nonzero(rise >= height))
        at = int(np.argmax(rise))
        if rise[at] > best:
            best = float(rise[at])
            result['worst_xyz_mm'] = points[at].tolist()
    result.update(assessed=True, peak_rise_mm=max(0., best), explanation=(
        'Counts path samples where nearby finished material rises by at least the '
        'threshold. The square half-width uses the listed radius, padded by half a '
        'grid cell and rounded outward. Print order, travel, gaps between samples '
        'and exact tip, shroud and clamp shapes are omitted. Flags require review. '
        'Zero flags do not establish clearance.'))
    return result
