"""Inspect explicit motions in a supplied Bambu-style job, without running it."""
import argparse
from collections import deque
from contextlib import contextmanager
import json
import math
from pathlib import Path
import re
import zipfile
import zlib

LIMIT = 128 * 1024 * 1024
NUMBER = re.compile(r"[XYZEF][+-]?(?:\d{1,10}(?:\.\d{0,12})?|\.\d{1,12})")
PLATE = re.compile(r"Metadata/plate_[1-9]\d*\.gcode")
PROFILE = {"printer_model", "printer_settings_id", "nozzle_diameter",
           "filament_type", "filament_settings_id", "curr_bed_type"}
# Non-motion metadata and ancillary commands present in the X1C exports.
AUX = set(("M73 M204 M991 M624 M625 M106 M400 M17 M104 M1002 M976 M981 M140 "
           "M620 M621 M622.1 M622 M623 M220 M201.2 M73.2 M960 M1006 T255").split())


@contextmanager
def _stream(path):
    if not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError("Use a regular job file up to 128 MiB.")
    if path.name.lower().endswith(".gcode.3mf"):
        with zipfile.ZipFile(path) as archive:
            candidates = [i for i in archive.infolist() if i.filename.lower().endswith(".gcode")]
            if len(candidates) != 1 or not PLATE.fullmatch(candidates[0].filename):
                raise ValueError("Expected a single Metadata/plate_N.gcode entry.")
            item = candidates[0]
            if (item.file_size > LIMIT or item.flag_bits & 1 or
                    item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                raise ValueError("Use an unencrypted, stored or deflated plate up to 128 MiB.")
            with archive.open(item) as f:
                yield f
    elif path.suffix.lower() == ".gcode":
        with path.open("rb") as f:
            yield f
    else:
        raise ValueError("Choose a plain .gcode or single-plate .gcode.3mf.")


class _Layer:
    def __init__(self):
        self.n = self.runs = self.changes = 0
        self.pos = self.neg = 0.0
        self.prev = None
        self.zmin, self.zmax = math.inf, -math.inf
        self.xmin, self.xmax = math.inf, -math.inf
        self.ymin, self.ymax = math.inf, -math.inf

    def segment(self, x, y, z, nx, ny, nz):
        if not self.n:
            self.from_xyz = [x, y, z]
        self.n += 1
        self.changes += nz != z
        self.xmin, self.xmax = min(self.xmin, x, nx), max(self.xmax, x, nx)
        self.ymin, self.ymax = min(self.ymin, y, ny), max(self.ymax, y, ny)
        self.zmin, self.zmax = min(self.zmin, z, nz), max(self.zmax, z, nz)
        self.to_xyz = [nx, ny, nz]
        angle = math.atan2(ny-y, nx-x)
        if self.prev is None:
            self.runs += 1
        else:
            change = math.remainder(angle-self.prev, math.tau)
            if change > 0:
                self.pos += change
            else:
                self.neg -= change
        self.prev = angle

    def summarize(self):
        ccw, cw = self.pos/math.tau, self.neg/math.tau
        cx, cy = (self.xmin+self.xmax)/2, (self.ymin+self.ymax)/2
        r0 = math.hypot(self.from_xyz[0]-cx, self.from_xyz[1]-cy)
        r1 = math.hypot(self.to_xyz[0]-cx, self.to_xyz[1]-cy)
        label = "indeterminate or mixed"
        if self.runs == 1 and self.changes > 0 and max(cw, ccw) >= 2:
            if min(cw, ccw) >= .45*max(cw, ccw) and r1 > .6*r0:
                label = "opposing turns, possible inward and return path"
            elif min(cw, ccw) <= .12*max(cw, ccw) and r1 < .35*r0:
                label = "likely single inward spiral"
        return dict(deposition_moves=self.n, nonplanar_moves=self.changes,
                    continuous_runs=self.runs, z_range_mm=[self.zmin, self.zmax],
                    start_xyz_mm=self.from_xyz, end_xyz_mm=self.to_xyz,
                    xy_winding_estimate=label, clockwise_heading_turns=round(cw, 3),
                    counterclockwise_heading_turns=round(ccw, 3))



# The host may fit arcs to the retained planar base, never to the V6 path.
_ARC = re.compile(NUMBER.pattern.replace("XYZEF", "XYZEFIJP"))
_PROFILE = {"; Solid spiral profile ": "v6", "; MANTA 5 profile ": "v5"}
_PREFIXES = tuple(_PROFILE)
_FINISH = re.compile(r"; TURN [0-9]+ CONTINUOUS INWARD FINISH")


class _Spiral:
    """Read motion, not claimed results, between the experimental Orca markers."""

    def __init__(self, version, raw):
        self.version, self.phase = version, "base"
        try:
            self.header = json.loads(raw)
        except (ValueError, RecursionError):
            self.header = None
        self.moves = self.changes = self.down = self.skin = self.ramp = self.arcs = 0
        self.drop = self.steepest = self.filament = 0.
        self.high = -math.inf
        self.tail = deque(maxlen=512)

    def mark(self, line, z):
        if line == "; BEGIN RISING SPIRAL" and self.phase == "base" and z is not None:
            self.phase = "rise"
        elif line in ("; graded connector", "; V5 graded connector") and self.phase == "rise" and self.moves:
            self.phase, self.ramp_from = "ramp", z
        elif _FINISH.fullmatch(line) and self.phase == "ramp" and self.ramp:
            self.phase, self.join = "skin", z
        elif line == "; END RISING SPIRAL" and self.phase == "skin" and self.skin:
            self.phase = "end"
        else:
            raise ValueError("Unexpected or incomplete solid spiral markers.")

    def segment(self, x, y, z, nx, ny, nz, e):
        length = math.hypot(nx-x, ny-y)
        if not .012 < length < .43:
            raise ValueError("Unexpected XY step inside the solid spiral.")
        self.moves += 1
        self.changes += nz != z
        self.down += nz < z
        self.high = max(self.high, z, nz)
        self.drop = max(self.drop, self.high - nz)
        self.steepest = max(self.steepest, (z-nz)/length)
        self.filament += e
        if self.phase == "ramp":
            self.ramp += 1
        if self.phase == "skin":
            self.skin += 1
            self.tail.append((length, e))

    def taper(self):
        # Compare filament per XY mm in two equal windows, splitting boundary moves.
        d, last, earlier = 0., 0., 0.
        for length, e in reversed(self.tail):
            last += e * max(0., min(d+length, .6)-d) / length
            earlier += e * max(0., min(d+length, 3.6)-max(d, 3.)) / length
            d += length
            if d >= 3.6:
                return dict(last_0_6_mm_E_per_xy_mm=round(last/.6, 7),
                            previous_3_to_3_6_mm_E_per_xy_mm=round(earlier/.6, 7),
                            reduction_percent=round(100*(1-last/earlier), 2))

    def summary(self, layer):
        if self.phase != "end" or self.skin != layer.n or layer.runs != 1:
            raise ValueError("Incomplete solid spiral or unexpected final layer boundaries.")
        turns = (layer.neg-layer.pos)/math.tau
        h = self.header if isinstance(self.header, dict) else {}
        c = h.get("clearance")
        c = c if isinstance(c, dict) else {}
        checks = ((h, "base_z", self.base_z, .000011),
                  (c, "segments", self.moves, 0), (c, "descending_segments", self.down, 0),
                  (c, "max_global_drop_mm", self.drop, 1e-6),
                  (c, "steepest_drop_mm_per_mm", self.steepest, 1e-6),
                  (h, "join_z", self.join, .000011), (h, "top_z", layer.to_xyz[2], .000011),
                  (h, "part_E_mm", self.filament, .00051), (h, "crown_turns", turns, .5))
        mismatches = [k for obj, k, value, tol in checks if
                      type(obj.get(k)) not in (int, float) or not 0 <= obj[k] <= 1e15 or abs(obj[k]-value) > tol]
        return dict(continuous=True, total_moves=self.moves, nonplanar_moves=self.changes,
                    base_arcs=self.arcs, skin_moves=self.skin, skin_turns_estimate=round(turns, 3),
                    connector_moves=self.ramp, connector_drop_mm=round(self.ramp_from-self.join, 5),
                    max_global_drop_mm=round(self.drop, 5), steepest_drop_mm_per_mm=round(self.steepest, 7),
                    exit_taper=self.taper(), header_matches=not mismatches, header_mismatches=mismatches,
                    scope="Explicit positive-E XY moves from BEGIN to END. Taper compares commanded filament per XY mm. "
                          "Header comparison covers counts, drop, slope, base, join, peak, filament and approximate turns only. "
                          "Retained base arcs use endpoints only. No physical clearance or pressure measurement.")


def inspect_job(path):
    """Measure the encoded paths. Ignore startup purges and firmware effects."""
    path = Path(path)
    absolute = relative_e = metric = False
    x = y = z = None
    layer = None
    n = ne = nz = total = 0
    profile = {}
    spiral = None
    peak = -math.inf
    with _stream(path) as stream:
        lineno = 0
        while True:
            raw = stream.readline(65537)
            if not raw:
                break
            lineno += 1
            total += len(raw)
            if len(raw) > 65536 or total > LIMIT or lineno > 3000000 or b'\x00' in raw:
                raise ValueError("Oversize or binary G-code encountered.")
            line = raw.decode("utf-8").strip()
            if not n and line.startswith("; "):
                k, _, v = line[2:].partition(" = ")
                if k in PROFILE and v:
                    profile[k] = v[:150].strip('"')
            if line.startswith(_PREFIXES):
                if n or spiral:
                    raise ValueError("Unexpected or repeated solid spiral profile.")
                prefix = next(k for k in _PROFILE if line.startswith(k))
                spiral = _Spiral(_PROFILE[prefix], line[len(prefix):])
            if line.startswith(";") and (line in ("; BEGIN RISING SPIRAL", "; END RISING SPIRAL",
                                             "; graded connector", "; V5 graded connector") or _FINISH.fullmatch(line)):
                if not spiral or not n:
                    raise ValueError("Missing solid spiral profile or layer.")
                if line == "; BEGIN RISING SPIRAL":
                    spiral.base_z = peak
                spiral.mark(line, z)
            if line == "; CHANGE_LAYER":
                if not (absolute and relative_e and metric):
                    raise ValueError("Require explicit G90, G21 and M83 before layer data.")
                if layer and not layer.n:
                    raise ValueError(f"Layer {n} has no recognized deposition.")
                n += 1
                layer = _Layer()
                continue
            words = line.partition(";")[0].split()
            if not words:
                continue
            op = words[0]
            active = spiral and spiral.phase not in ("base", "end")
            if active and op not in ("G1", "M73", "M991", "M204"):
                raise ValueError(f"Unexpected command inside the solid spiral at line {lineno}.")
            if op in ("G90", "G91", "G21", "G20", "M83", "M82"):
                if len(words) != 1:
                    raise ValueError(f"Unexpected mode parameters at line {lineno}.")
                if op in ("G90", "G91"):
                    absolute, relative_e = op == "G90", False
                elif op in ("G21", "G20"):
                    metric = op == "G21"
                else:
                    relative_e = op == "M83"
                if n and op in ("G91", "G20", "M82"):
                    raise ValueError(f"Unsupported positioning or units at line {lineno}.")
                continue
            if not n or op in AUX:
                continue
            if op == "G92" and len(words) == 2 and re.fullmatch(r"E0(?:\.0+)?", words[1]):
                continue
            base = spiral and spiral.phase == "base"
            if base and op in ("G17", "M971", "M1004"):
                continue
            arc = base and op in ("G2", "G3")
            if (not arc and op not in ("G0", "G1")) or not (absolute and relative_e and metric):
                raise ValueError(f"Unsupported command or mode at line {lineno}.")
            fields = {}
            for word in words[1:]:
                if not (_ARC if arc else NUMBER).fullmatch(word) or word[0] in fields:
                    raise ValueError(f"Unexpected movement fields at line {lineno}.")
                fields[word[0]] = float(word[1:])
            nx, ny, z2 = fields.get("X", x), fields.get("Y", y), fields.get("Z", z)
            e = fields.get("E", 0.)
            moved = (nx != x or ny != y)
            if arc:
                if set(fields) not in (set("XYIJE"), set("ZIJPF")) or fields.get("P", 1) != 1:
                    raise ValueError(f"Unsupported Orca base arc at line {lineno}.")
                spiral.arcs += 1
            if active and not (e > 0 and moved and {"X", "Y", "Z"} <= fields.keys()):
                raise ValueError(f"Interrupted solid spiral at line {lineno}.")
            if e > 0 and moved:
                if None in (x, y, z, nx, ny, z2):
                    raise ValueError(f"Unresolved first print coordinates at line {lineno}.")
                if active:
                    spiral.segment(x, y, z, nx, ny, z2, e)
                elif spiral and spiral.phase == "end":
                    raise ValueError("Unexpected deposition after the solid spiral.")
                layer.segment(x, y, z, nx, ny, z2)
                ne += 1
                nz += z2 != z
                peak = max(peak, z, z2)
                retract = 0.
                first_lift = travel_z = None
            elif moved or z2 != z or e:
                layer.prev = None
                if ne and travel_z is None:
                    if moved:
                        travel_z = z
                    else:
                        if e < 0:
                            retract -= e
                        if z2 > z and first_lift is None:
                            first_lift = z2
            x, y, z = nx, ny, z2
    if not layer or not layer.n:
        raise ValueError("Expected ; CHANGE_LAYER sections with recognized XY extrusion.")
    extra = {spiral.version: spiral.summary(layer)} if spiral else {}
    return dict(file=path.name, declared_profile=profile, layers=n, deposition_moves=ne, **extra,
                nonplanar_moves=nz, peak_deposition_z_mm=peak,
                last_print_layer=layer.summarize(),
                after_final_extrusion=dict(retract_before_xy_mm=round(retract, 6),
                                           first_lift_to_z_mm=first_lift,
                                           first_travel_start_z_mm=travel_z),
                scope=("Read-only geometry summary. Counts XY moves with positive relative E and "
                       "marks those that change Z. Header claims are unverified. Heading turns "
                       "estimate winding, not exact loops. Startup and firmware behavior are "
                       "excluded. No clearance, safety or printability checks."))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("job", type=Path)
    cli.add_argument("--out", type=Path, help="Create a new JSON file instead of printing.")
    args = cli.parse_args()
    try:
        output = json.dumps(inspect_job(args.job), indent=2, allow_nan=False)
        if args.out:
            if args.out.suffix.lower() != ".json":
                raise ValueError("Choose a .json report filename.")
            with args.out.open("x", encoding="utf-8") as f:
                f.write(output + "\n")
        else:
            print(output)
    except (ValueError, OSError, zipfile.BadZipFile, zlib.error, RuntimeError, EOFError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
