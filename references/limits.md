# Reading a Manta result

Use this reference for the generic previews and the legacy oval experiment. See [Continuous Solid Spiral V6](v6.md) for the insert planner and Orca workflow.

The STL reader accepts binary or ASCII up to 100 MB and two million facets, subject to a raster work limit. It samples only the highest surface along +Z. Hidden faces, thin details and undercuts can be missed. A top view cannot establish that a mesh is a printable solid.

The comparison accepts 0.04–0.40 mm planar layers and 0.20–0.90 mm extrusion widths. The highlighted area estimates where the planar tread width (layer height divided by local gradient magnitude) reaches two line widths on slopes of at least 0.5°. The cross section is an illustration referenced to the lowest visible sample. The fraction measures projected area. The paths are separate proposals, independent of the orange mask's area.

- **Fine spiral** follows an analytic oval dome from rim to center. This is the legacy layer stack. V6 has a separate above-base stack. For the matching geometry, use auto or spiral and a 0.42 mm comparison width.
- **Inward spiral** samples a roughly round high region, up to 0.64 mm below the peak. The remainder has no print plan. Centering and overlap require review.
- **Straight passes** follow shallow regions in alternating directions along the longer XY dimension. Gaps split paths. Sparse sampling and rapid changes can leave sections untreated.
- **No candidate** means the selected method found no suitable route on this grid. Check scale and orientation and try auto if appropriate.

The inspector reads plain .gcode or an unencrypted .gcode.3mf with one Metadata/plate_N.gcode up to 128 MiB. It needs Bambu-style CHANGE_LAYER markers, G90/G21/M83 and explicit linear moves. It counts XY segments with positive relative extrusion. Heading rotation estimates winding. Firmware, startup and machine clearances remain outside this audit.

## Using the offline viewer with a chat

The viewer uses a grid up to 640 cells on its longest side. The Python STL reader normally uses 520. Their estimates and point counts can differ slightly. The browser plans generic paths. Only the original STL can trigger the fitted oval path, even when a sampled surface looks exactly like a dome.

- **Save brief** exports a small TXT summary with dimensions, settings, two planar estimates and the selected geometry preview. In Wide steps or Planar steps mode it uses Auto. In Paths mode it respects the style menu. Use it for discussion even if code execution is unavailable.
- **Save map** exports the numeric upper surface and settings. The JSON map preserves the sampled XY origin in mm and absolute Z heights, with null cells outside the footprint. A map can reveal the shape of the model. The reader ignores embedded prose, recomputes projected areas and can plan new centerlines. Only upload files the user is willing to share with that service.
- **Save XYZ** exports the entire proposal, regardless of the progress slider. The CSV contains no extrusion or travel plan.
- To share the viewer alone, use **Share the viewer without my part**. The copy contains examples and comparison settings only.

## Legacy oval export conditions

Use a single, closed, outward-oriented, flat-bottomed oval badge with a vertical rim and an axis-aligned elliptical paraboloid crown. The generator fits an analytic surface in millimeters and centers it at X128 Y128. It does not preserve arbitrary surface detail. Never substitute this geometry for another part.

- At most 240,000 triangles, diameters 16–38 mm, long/short ratio at most 1.22, total height 1–5 mm, crown rise 0.15–1.10 mm and maximum gradient 0.13. Additional rim thickness, face orientation, fit, sampling and motion checks apply.
- Require an X1 Carbon, 0.4 mm nozzle, white Bambu PLA Basic, 1.75 mm, Textured PEI at 55 °C. The profile uses 220 °C initial and 210 °C subsequent nozzle targets. No other machine or filament profile is supported.
- Require the user's own trusted matching X1C job as a template. The script checks profile fields and an exact fingerprint of normalized start/end commands. Only the reference sequence is accepted. A standard slicer export can fail even on the same printer. No reference job is distributed. Never recommend downloading random G-code as a template.
- Ask whether the user accepts experimental output when that is unclear. Use `python3 scripts/manta.py export-x1c MODEL.stl --template TRUSTED.gcode.3mf --experimental --out NEW_FOLDER`. The template contributes matching printer blocks only. The leveling footprint, end Z park and progress are standardized. The part is generated anew. Never use this command to reproduce a different job.
- Read summary.json before delivering the experimental .gcode.3mf. Confirm a changing Z during extrusion, a single continuous final run and a lift before the final XY traverse. Time and filament are estimates. The file contains sliced instructions and no editable model.

## Legacy physical limits

The experiment starts with a flat 0.20 mm layer, then gradually increases curvature with one inward spiral per layer. It uses a 0.11 mm final layer, reduces feed and flow near the center, retracts and lifts. This treatment aims to reduce a center bump. It has no measured guarantee of uniform gloss, full coverage, adhesion or surface finish.

The exporter bounds ideal thickness, XY, deposition Z rate and volume rate. Its local tip approximation assumes a radius of 0.62 mm. There is no full toolhead collision simulation, firmware validation or test of actual deposited material. Label every export experimental and unverified on hardware. Require independent review of the full sliced toolpath and setup before considering a supervised test. Stop for scraping, lifting or unexpected motion. Never describe a preview or generated job as certified safe or ready to run.
