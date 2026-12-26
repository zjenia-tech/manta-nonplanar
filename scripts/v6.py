"""Offline Manta interface to the V6 Continuous Solid Spiral planner. AGPL-3.0-or-later."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import shutil

import numpy as np

BUILD = "3bccc47"
PLUGIN_HASH = "f15cb3dd05923fb37550f9f59df79e5cf0e3573bc22b3182de122f61d68857d6"

# Replay dimensions from the archived trial. They never authorize a printer job.
_REPLAY = dict(envelope_radius=70, angle_xpos=1, angle_xneg=1, angle_ypos=1,
               angle_yneg=1, nozzle_height=1.0, gantry_height=34)


def plugin_files(folder):
    """Deliver the actual build for Orca's host. Never import or install it."""
    root = Path(__file__).resolve().parents[1]
    source = root / "assets" / "orca"
    plugin = source / "nonplanar_orca_plugin.py"
    if hashlib.sha256(plugin.read_bytes()).hexdigest() != PLUGIN_HASH:
        raise ValueError("V6 plugin differs from the verified build. No files copied.")
    for name in (plugin.name, "NOTICE.txt", "LICENSE"):
        shutil.copyfile(source / name, folder / name)
    shutil.copyfile(root / "references" / "v6.md", folder / "v6.md")
    return dict(build=BUILD, plugin=plugin.name, sha256=PLUGIN_HASH,
                output="OrcaSlicer 2.5.4 plugin and guide only. No machine job or automatic installation.")


def head_config(path):
    if path is None:
        return dict(head_check="avoid", clearance=_REPLAY.copy(), curved_tops=dict(tip_diameter=1.2))
    if not path.is_file() or path.stat().st_size > 16384:
        raise ValueError("Use a small JSON file containing only measured head dimensions.")
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
        keys = set(_REPLAY) | {"tip_diameter"}
        if (not isinstance(cfg, dict) or set(cfg) != keys or
                not all(type(v) in (int, float) and np.isfinite(float(v)) for v in cfg.values())):
            raise ValueError
    except (ValueError, OverflowError, RecursionError) as exc:
        raise ValueError("Expected eight finite numeric head fields as listed in references/v6.md.") from exc
    return dict(head_check="avoid", curved_tops=dict(tip_diameter=cfg.pop("tip_diameter")), clearance=cfg)


@dataclass
class Solid:
    metadata: dict
    offset: np.ndarray
    start: np.ndarray
    rows: list

    def stages(self):
        """Convert the local planning frame to the original model coordinates."""
        point = self.start
        groups = []
        for _, _, row in self.rows:
            for role, moves, width in row:
                groups.append((role, np.vstack([point, moves[:, :3]]) + self.offset))
                point = moves[-1, :3]
        return groups

    def save_stack(self, path):
        # Preserve the common 5-column XYZ interchange format. First point
        # of each row is the end of the prior row, for independent plotting.
        point = self.start
        with path.open("x", encoding="ascii") as stream:
            stream.write("layer,point,x_mm,y_mm,z_mm\n")
            for row_no, (_, _, groups) in enumerate(self.rows, self.metadata["base_layers"]+1):
                coords = np.vstack([point] + [m[:, :3] for _, m, _ in groups])
                point = coords[-1]
                xyz = coords + self.offset
                np.savetxt(stream, np.c_[np.arange(1, len(xyz)+1), xyz],
                           fmt=str(row_no)+",%d,%.6f,%.6f,%.6f")


def solve(tri, step=0.12, measured=None):
    """Plan the above-base path with the unmodified Orca geometry and head checks."""
    if tri is None:
        raise ValueError("V6 requires the original STL, including the underside.")
    if not .08 <= step <= .20:
        raise ValueError("V6 requires constant layers from 0.08 through 0.20 mm.")
    raw = tri.reshape(-1, 3)
    lo, hi = raw.min(axis=0), raw.max(axis=0)
    size = hi - lo
    if not (20 < len(tri) <= 1_100_000 and (size[:2] >= 12).all() and (size[:2] <= 48).all()
            and .95 < size[2] < 12 and max(size[:2])/min(size[:2]) < 1.64):
        raise ValueError("V6 needs one insert spanning 12–48 mm per XY axis, ratio below 1.64, "
                         "height over 0.95 and below 12 mm, and 21–1,100,000 faces.")
    try:
        import shapely
        if int(shapely.__version__.split(".")[0]) < 2:
            raise ImportError
        from nonplanar_orca.geometry.mesh import Mesh
        from nonplanar_orca.solid_spiral.headguard import Measurements
        from nonplanar_orca.solid_spiral.planning import plan
        from nonplanar_orca.solid_spiral.profile import Profile
    except ImportError as exc:
        raise ValueError("V6 requires NumPy and Shapely 2. See scripts/requirements-v6.txt.") from exc

    cfg = head_config(measured)
    head = Measurements.read(cfg)
    offset = np.array([*(.5*(lo+hi))[:2], lo[2]])
    # Match Orca's centered float32 mesh, restored to a bed-relative Z.
    # Index before conversion so distinct input vertices are never welded
    # merely because the conversion reduced their precision.
    vertices, faces = np.unique(raw, axis=0, return_inverse=True)
    zmid = float(np.float32(size[2] / 2))
    vertices = (vertices - offset - [0, 0, zmid]).astype("f4").astype("f8")
    vertices[:, 2] += zmid
    if not np.isfinite(vertices).all():
        raise ValueError("Invalid STL coordinates.")
    mesh = Mesh(vertices, faces.reshape(-1, 3))
    levels = np.round(.20 + step * np.arange(1 + round((size[2]-.20)/step)), 6)
    try:
        profile = Profile(mesh, levels)
        start, rows = plan(profile, head)
    except shapely.errors.GEOSException as exc:
        raise ValueError("V6 could not form a valid closed section of this mesh.") from exc

    last = rows[-1][2][-1]
    count = sum(len(data) for _, _, groups in rows for _, data, _ in groups)
    result = profile.info
    clearance = result["clearance"]
    if last[0] != "skin" or count != clearance["segments"] or abs(last[1][-1, 2]-profile.top) > .0001:
        raise ValueError("Incomplete V6 crown. No path returned.")
    # Avoid labelling the replay dimensions as a real measurement.
    source = "assumed" if measured is None else "measured"
    clearance["input_tip_diameter_mm"] = clearance.pop("measured_tip_diameter_mm")
    note = ("Trial assumptions only. " if measured is None else "User-supplied dimensions. ")
    note += (f"Tip radius {clearance['tip_radius_mm']:.3f} mm, body height "
             f"{clearance['body_height_mm']:.3f} mm. Predicted overlap with fresh plastic "
             f"{clearance['fresh_overlap_mm']:.3f} mm, with older passes "
             f"{clearance['prior_overlap_mm']:.3f} mm.")
    metadata = dict(status="planned", build=BUILD, base_layers=profile.base_index+1,
                    base_z_mm=profile.base, step_mm=step, first_layer_mm=.2,
                    skin_turns=result["crown_turns"], skin_moves=len(last[1]), total_moves=count,
                    head_source=source, head_note=note, head_mm_degrees=dict(head.sides, tip_diameter=head.face),
                    model_offset_mm=offset.tolist(), profile=result,
                    scope="Experimental upper path only. No host base, start, travel, lift or shutdown. "
                          "Geometry and head checks do not verify a physical printer.")
    return Solid(metadata, offset, start, rows)
