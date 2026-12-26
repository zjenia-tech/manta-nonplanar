"""Build a fresh, single-plate X1C print archive from a generated Manta dome job.

The input G-code must already have passed its motion checks. This module adds
packaging and schematic thumbnails only. It does not inspect machine commands.
"""
import base64
import hashlib
import io
import json
import math
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import numpy as np

if __package__:
    from .report import _png
else:
    from report import _png


def _xml(root):
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def _metadata(parent, **entries):
    for key, value in entries.items():
        ET.SubElement(parent, "metadata", key=key, value=str(value))


def _json(values):
    return json.dumps(values, separators=(",", ":"), allow_nan=False).encode()


def _images(a, b, cx, cy):
    # Plate previews are cropped. The top view and ID mask share full-bed coordinates.
    def view(size, bed=False, pick=False):
        axis = np.arange(size) + 0.5
        if bed:
            u, v = (axis / 2 - cx) / a, (axis / 2 - cy) / b
        else:
            scale = 0.40 * size / max(a, b)
            u, v = (axis - size / 2) / (a * scale), (axis - size / 2) / (b * scale * 0.78)
        rho = np.hypot(u, v[:, None])
        obj = rho <= 1
        rgba = np.zeros((size, size, 4), dtype=np.uint8)
        if pick:
            rgba[obj] = (22, 0, 0, 255)
        else:
            shade = 249 - 50 * rho ** 2 + 22 * (v[:, None] - u)
            shade -= np.where(rho > 0.974, 45, 0)
            rgba[obj, :3] = np.clip(shade[obj, None] + [0, 2, 7], 0, 255)
            rgba[obj, 3] = 255
        return base64.b64decode(_png(rgba))

    large = view(512)
    return {"plate_1.png": large, "plate_1_small.png": view(128),
            "plate_no_light_1.png": large, "top_1.png": view(512, True),
            "pick_1.png": view(512, True, True)}


def _relationships(entries):
    root = ET.Element("Relationships", xmlns="http://schemas.openxmlformats.org/package/2006/relationships")
    for number, target, kind in entries:
        ET.SubElement(root, "Relationship", Id=f"rel-{number}", Target="/" + target, Type=kind)
    return _xml(root)


def pack(gcode: bytes, stats: dict) -> bytes:
    """Return a complete .gcode.3mf in memory for the fixed Manta X1C profile."""
    if not isinstance(gcode, bytes) or not gcode or b"\0" in gcode:
        raise ValueError("Expected generated G-code bytes.")
    a, b, cx, cy, peak, grams, length, secs, first, layers = (
        float(stats[k]) for k in ("a", "b", "cx", "cy", "peak", "grams",
                                  "length_mm", "seconds", "first_seconds", "layers"))
    if not (0 < a <= cx <= 256 - a and 0 < b <= cy <= 256 - b and 0 < peak <= 250
            and 0 < grams < 1e6 and 0 < length < 1e9 and 0 <= first <= secs < 1e9
            and 1 <= layers <= 1e5 and layers.is_integer()):
        raise ValueError("Dome or metadata outside X1C bounds.")
    first_height = float(stats.get("first_layer", 0.2))
    nozzle_first = int(stats.get("nozzle_first", 220))
    nozzle = int(stats.get("nozzle", 210))
    title = "Manta-Dome-X1C-04"
    name = "Manta-Dome.stl"
    bbox = [round(v, 5) for v in (cx-a, cy-b, cx+a, cy+b)]
    plate = dict(bbox_all=bbox, bbox_objects=[dict(area=round(math.pi*a*b, 5),
                 bbox=bbox, id=22, layer_height=first_height, name=name)],
                 bed_type="textured_plate", filament_colors=["#FFFFFF"], filament_ids=[0],
                 first_extruder=0, first_layer_time=round(first), is_seq_print=False,
                 nozzle_diameter=0.4, version=2)
    bbl = "http://schemas.bambulab.com/package/2021"
    model = ET.Element("model", unit="millimeter", requiredextensions="p", **{
        "xml:lang": "en-US", "xmlns": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
        "xmlns:p": "http://schemas.microsoft.com/3dmanufacturing/production/2015/06",
        "xmlns:BambuStudio": bbl})
    desc = (f"Experimental {peak:.2f} mm dome. X1 Carbon, 0.4 mm nozzle, white PLA Basic, "
            "Textured PEI 55 C. Inspect and supervise. Stop for scraping or lifting. Do not reslice.")
    for key, value in (("Application", "Manta"), ("BambuStudio:3mfVersion", "1"),
                       ("Title", title), ("Description", desc)):
        ET.SubElement(model, "metadata", name=key).text = value
    ET.SubElement(model, "resources")
    ET.SubElement(model, "build")
    settings = ET.Element("config")
    _metadata(ET.SubElement(settings, "plate"), plater_id=1, plater_name=title,
              locked="false", filament_map_mode="Auto For Flush",
              gcode_file="Metadata/plate_1.gcode", filament_maps=1, filament_volume_maps=0,
              thumbnail_file="Metadata/plate_1.png", thumbnail_no_light_file="Metadata/plate_no_light_1.png",
              top_file="Metadata/top_1.png", pick_file="Metadata/pick_1.png",
              pattern_bbox_file="Metadata/plate_1.json")
    info = ET.Element("config")
    header = ET.SubElement(info, "header")
    for key, val in (("X-BBL-Client-Type", "slicer"), ("X-BBL-Client-Version", "02.08.01.55")):
        ET.SubElement(header, "header_item", key=key, value=val)
    p = ET.SubElement(info, "plate")
    _metadata(p, index=1, extruder_type=0, nozzle_volume_type=0, printer_model_id="BL-P001",
              nozzle_diameters="0.4", timelapse_type=0, prediction=round(secs), weight=f"{grams:.2f}",
              first_layer_time=round(first), outside="false", support_used="false",
              label_object_enabled="true", enable_filament_dynamic_map="false",
              has_filament_switcher="false", filament_maps=1, limit_filament_maps=0)
    ET.SubElement(p, "object", identify_id="22", name=name, skipped="false")
    ET.SubElement(p, "filament", id="1", tray_info_idx="GFA00", type="PLA", color="#FFFFFF",
                  used_m=f"{length/1000:.4f}", used_g=f"{grams:.2f}", group_id="0", nozzle_diameter="0.40",
                  volume_type="Standard", used_for_object="true", used_for_support="false")
    ET.SubElement(p, "warning", msg="bed_temperature_too_high_than_filament", level="3", error_code="1000C001")
    ET.SubElement(p, "nozzle", id="0", extruder_id="1", nozzle_diameter="0.4", volume_type="Standard")
    ET.SubElement(ET.SubElement(p, "layer_filament_lists"), "layer_filament_list",
                  filament_list="0", layer_ranges=f"0 {int(layers)-1}")
    profile = dict(version="02.08.01.55", printer_model="Bambu Lab X1 Carbon",
                   printer_settings_id="Bambu Lab X1 Carbon 0.4 nozzle", printer_variant="0.4",
                   print_settings_id="Manta Dome", nozzle_diameter=["0.4"], gcode_flavor="marlin",
                   use_relative_e_distances="1", curr_bed_type="Textured PEI Plate",
                   printable_area=["0x0", "256x0", "256x256", "0x256"], printable_height="250",
                   filament_settings_id=["Bambu PLA Basic @BBL X1C"], filament_type=["PLA"],
                   filament_vendor=["Bambu Lab"], filament_colour=["#FFFFFF"],
                   filament_diameter=["1.75"], filament_density=["1.26"], filament_flow_ratio=["0.98"],
                   nozzle_temperature=[str(nozzle)], nozzle_temperature_initial_layer=[str(nozzle_first)],
                   textured_plate_temp=["55"], textured_plate_temp_initial_layer=["55"],
                   initial_layer_print_height=str(first_height), layer_height="0.2", enable_prime_tower="0")
    sequence = {"plate_1": dict(nozzle_sequence=[0], optimal_assignment=[0], sequence=[1])}
    types = ET.Element("Types", xmlns="http://schemas.openxmlformats.org/package/2006/content-types")
    for ext, mime in (("rels", "application/vnd.openxmlformats-package.relationships+xml"),
                      ("model", "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"),
                      ("png", "image/png"), ("json", "application/json"), ("gcode", "text/x.gcode")):
        ET.SubElement(types, "Default", Extension=ext, ContentType=mime)
    members = {"[Content_Types].xml": _xml(types), "3D/3dmodel.model": _xml(model)}
    members.update({"Metadata/" + k: img for k, img in _images(a, b, cx, cy).items()})
    members.update({"Metadata/plate_1.json": _json(plate),
                    "Metadata/project_settings.config": _json(profile),
                    "Metadata/plate_1.gcode": gcode,
                    "Metadata/plate_1.gcode.md5": hashlib.md5(gcode, usedforsecurity=False).hexdigest().upper().encode(),
                    "Metadata/_rels/model_settings.config.rels": _relationships([(1, "Metadata/plate_1.gcode", bbl + "/gcode")]),
                    "Metadata/model_settings.config": _xml(settings),
                    "Metadata/slice_info.config": _xml(info),
                    "Metadata/filament_sequence.json": _json(sequence),
                    "_rels/.rels": _relationships([
                        (1, "3D/3dmodel.model", "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"),
                        (2, "Metadata/plate_1.png", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"),
                        (4, "Metadata/plate_1.png", bbl + "/cover-thumbnail-middle"),
                        (5, "Metadata/plate_1_small.png", bbl + "/cover-thumbnail-small")])})
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        for key, payload in members.items():
            archive.writestr(ZipInfo(key), payload, compress_type=ZIP_DEFLATED, compresslevel=6)
    return output.getvalue()
