"""Read a Manta viewer's upper surface for preview only. Never reconstruct a solid."""
import json
import math
from pathlib import Path

import numpy as np


def _number(x, low=-1_000_000, high=1_000_000):
    if type(x) not in (int, float) or not low <= x <= high or not math.isfinite(x):
        raise ValueError('Out-of-range number in the Manta surface map.')
    return float(x)


def read_surface(path, selection=None):
    path = Path(path)
    limit = 12_000_000
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError('Use a Manta surface JSON file up to 12 MB.')
    with path.open('rb') as src:
        raw = src.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('The JSON file exceeds 12 MB.')
    try:
        m = json.loads(raw.decode('utf-8-sig'))
    except (ValueError, RecursionError) as exc:
        raise ValueError('Invalid JSON. Export a fresh map from Manta.') from exc
    if (type(m) is not dict or m.get('format') != 'manta-surface-v1' or
            m.get('unit') != 'mm'):
        raise ValueError('Choose Manta-surface.json. A summary alone has no sampled heights.')
    w, h = m.get('width'), m.get('height')
    if not all(type(n) is int and 3 <= n <= 640 for n in (w, h)):
        raise ValueError('Expected a Manta grid between 3 and 640 cells on each axis.')
    dx = _number(m.get('step_mm'), 1e-6, 1e5)
    x = _number(m.get('x0_mm')) + np.arange(w) * dx
    y = _number(m.get('y0_mm')) + np.arange(h) * dx
    if max(x[-1], y[-1]) > 1_000_001:
        raise ValueError('Grid extent out of range.')
    rows = m.get('rows_z_mm')
    if type(rows) is not list or len(rows) != h:
        raise ValueError('Missing or incomplete surface grid.')
    z = np.empty((h, w), dtype=float)
    for j, row in enumerate(rows):
        if type(row) is not list or len(row) != w:
            raise ValueError('Incorrect surface row width.')
        z[j] = [np.nan if a is None else _number(a) for a in row]
    if np.isfinite(z).sum() < 3:
        raise ValueError('The surface needs at least three samples.')
    style = m.get('style')
    if style not in ('auto', 'lines', 'spiral'):
        raise ValueError('Unknown surface path style.')
    if selection is not None and m.get('printer_choice') is not None:
        saved = m['printer_choice']
        if type(saved) is not dict or set(saved) != {'printer','mode','nozzle'}:
            raise ValueError('Malformed printer selection in map.')
        if any(type(saved[k]) is not str or not 1 <= len(saved[k]) <= 60 for k in ('printer','mode')):
            raise ValueError('Invalid saved model or print mode.')
        if saved['nozzle'] is not None:
            _number(saved['nozzle'], .1, 2.)
        selection.update(saved)
    # Ignore saved prose and measurements. Recompute from the numeric grid.
    return ((x, y, z), _number(m.get('layer_mm'), .04, .4),
            _number(m.get('line_width_mm'), .20, .90), style)
