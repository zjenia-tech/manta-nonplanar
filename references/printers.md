# Using printer geometry with Manta 0.2.0

Choose the exact machine, revision and tool setup. All distances are in millimeters. The catalog has 16 Bambu Lab and 94 Creality model or revision entries, 133 configurations and 208 distinct nozzle records within those configurations. Several configurations can share one set of nozzle records. This is a geometry reference for upright FDM machines. It excludes resin machines and belt printers with an inclined build plane.

## Select a profile

In OPEN-FIRST.html choose **Printer**, then **Configuration** and **Nozzle**. Open a print-oriented STL. The small bed diagram centers the unrotated bounding box in the selected reach. Orange marks exclusions or a placement to review. Select **Paths** for the rise test, then **Geometry and sources** to inspect the limits, evidence and source links. Change layer height and line width separately to match the slicer. Nozzle diameter does not set the line width or calibrate a path.

Use the following commands from the skill folder. Choose fresh output paths.

```sh
python3 scripts/manta.py printers
python3 scripts/manta.py printers --printer "Ender-3 V3 SE"
python3 scripts/manta.py preview part.stl --printer X1C --nozzle 0.4 --out x1-review
python3 scripts/manta.py preview part.stl --printer k1 --mode cfs --nozzle 0.4 --out k1-review
python3 scripts/manta.py preview part.stl --printer h2d --mode shared --out h2d-review
```

Use the first command to list IDs, configurations and the union of recorded diameters. The second shows the resolved profile, including its source URLs. Use explicit values when known. The first listed configuration is the default, with a 0.4 mm nozzle when a preset exists. Omit the nozzle for dimension-only entries. A missing diameter means that Manta lacks a matching preset. Do not substitute a similar tool. Use a generic surface preview if the machine or revision is unknown. Saved Manta maps carry the selection when available. Explicitly choosing a printer starts a new selection.

## Which limits apply

- For the X1 and P1 profiles the standard slicer cap is 250 mm in Z and a corner is reserved. A nominal build volume can overstate usable space.
- For H2D, H2D Pro, H2C and X2D, use **Shared reach** when both nozzles must reach the same area. Select left or right for one active nozzle. Parked tools, switching motions and auxiliary hardware remain unmodeled.
- For the K1 family distinguish the original CFS upgrade, CFS-C and unmodified machines. For example the original upgrade reduces K1 depth to 215 mm. Check the 2025 variants separately. Select the appropriate single or dual color, Sonic Pad or multicolor mode where offered.
- Read `printer.fit` for bed fit. The separate `geometry_fit` flag describes only the restricted oval shape. Use the checked X/Y/Z spans and documented exclusions in the selected record. A size-only entry uses a nominal box with a placeholder origin. It cannot locate the part on a real machine. Negative spare space means an axis exceeds its limit. A centered box touching an exclusion warrants checking another placement in the slicer. Fit ignores rotation, brims, supports, purge moves, bed clips, special wrapping restrictions, motion paths and tool changes.
- A surface map omits the underside and may miss outside edges. Its extents can rule out a fit, but cannot confirm one. Use an original STL for the full bounding box.

## How the rise warning works

For each proposed surface point, the planner looks for the highest sampled finished surface in a surrounding square. It pads for rounding to the nearest grid cell, then rounds outward. It flags the point if the height difference reaches the threshold. Inspect the worst point and count for each check in the printer section of summary.json. The count is path samples, independent of the projected area percentage.

For 44 entries at least one preset supplies a tip height outside the generic common defaults and a clearance radius. The square uses the maximum radius where available. These are coarse slicer settings, often intended for sequential printing. A preset can reuse values from another machine. Neither a radius nor a height describes the complete underside of a moving toolhead. A generic inherited tip value is excluded. Cura head and fan rectangles are shown for context where available. They do not establish vertical clearance.

The original Ender-3 with a 0.4 mm nozzle adds one CAD-based case. Its source is the [original Creality STEP assembly](https://github.com/Creality3DPrinting/Ender-3/blob/88c7758cea9d0d00a54fdb238bedb3b33425f409/Ender-3%20Mechanical/STP/Ender3.STEP). Measurements use the orifice center at the flat tip as origin and the nozzle axis as height. The model shows a 0.4 mm bore and a tip flat of about 0.45 mm radius. The following square envelopes approximate the extracted solids with separate height thresholds.

| Component | XY half-width | Height above tip |
| --- | ---: | ---: |
| Nozzle hex | 4 | 4 |
| Duct | 29 | 5.25 |
| Cover | 40.5 | 6.8 |
| Heater block | 14 | 8 |

Use these only for a matching original assembly. Other revisions, replacement nozzles, probes, ducts and covers can change every measurement. The square tests omit the conical tip below the hex and the precise shape of each component.

A flag can come from material that would be deposited later. A clean result can miss contact at a tip flank, between grid samples, during travel or elsewhere on the machine. No result verifies physical clearance. A valid motion check would need the actual hardware geometry, cumulative deposition and full motion sequence. Keep the restricted X1 Carbon experiment separate. Its own local tip assumption is documented in [limits.md](limits.md).

## Trace a number

[printers.json](printers.json) records the source links for each model, configuration, nozzle and available CAD or Cura record. The source review date is 2026-12-26. The file records the exact revisions of Bambu Studio, Creality Print, OrcaSlicer and Cura. Profile URLs point to those revisions, including inherited data. For dual tools, limits use the selected reach, capped by the published limits. Where the matching slicer and dimensional sources disagree, the fit check uses the smaller applicable span. A nozzle-specific profile can narrow it further.

The evidence label describes the dimensional source. There are 80 manufacturer entries, 21 archived documents, 7 manufacturer slicer entries and 2 older models with corroborated listings. The latter are the Ender-2 and Ender-4. A preset by itself cannot establish retail availability or the exact hardware shipped. Check the model plate, actual configuration and current slicer before relying on any limit. There are 79 entries with nozzle records and 31 with dimensions only. No printer commands or machine templates are included in this catalog.
