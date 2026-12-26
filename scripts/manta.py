"""Manta 0.3.0 • V6 Continuous Solid Spiral, surface studies and X1C experiments."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import zipfile
import zlib

try:
    import numpy as np
except ImportError:
    raise SystemExit("Manta needs NumPy for STL analysis. Open assets/OPEN-FIRST.html in a browser for local analysis.")
from mesh import read_stl, raster, analyze
from routes import plan, profile
from surface import read_surface
from machine import generate, layers
from report import render
from inspect_job import inspect_job
from pack3mf import pack
from printers import catalog, select, screen, describe
import v6


def preview(tri, args, folder):
    x,y,z = raster(tri) if tri is not None else args.grid
    info,mask = analyze(x,y,z,args.layer,args.width)
    solid = stages = None
    problem = ""
    info["manta_version"] = "0.3.0"
    use_v6 = args.style == "v6" or (args.style == "auto" and tri is not None
              and (not args.selection or args.selection["x1c_trial_profile"]))
    if use_v6:
        try:
            if args.selection and not args.selection["x1c_trial_profile"]:
                raise ValueError("V6 is an X1 Carbon 0.4 mm trial. Use lines or spiral for a generic preview.")
            solid = v6.solve(tri, args.v6_step, args.head)
        except (ValueError, ArithmeticError) as exc:
            problem = str(exc) or "The V6 geometry check could not complete."
            info["v6"] = {"status": "unavailable" if "Shapely" in problem else "rejected",
                          "reason": problem, "build": v6.BUILD}
    if solid:
        stages = solid.stages()
        info["v6"] = solid.metadata
        strategy = "Continuous Solid Spiral · V6"
        routes = [stages[-1][1]]
        note = ("Rising walls, solid fill, descending return and inward finish form one path above "
                f"the planar base. V6 uses a 0.20 mm first layer and {args.v6_step:g} mm base steps. "
                "The planar comparison settings do not change V6 extrusion widths.")
    elif args.style == "v6" or args.head:
        strategy, routes, note = "No V6 path", [], problem
    else:
        strategy,routes,note = plan(tri,x,y,z,mask,args.width,args.style)
        if problem:
            note = "V6 skipped. " + problem + " " + note
    try:
        if tri is None:
            raise ValueError("An upper surface map omits the underside and cannot be used for machine export.")
        p = profile(tri)
        reason = "Oval fits the trial geometry. Printer profile and motion checks still required."
    except ValueError as err:
        p = None
        reason = "Outside experimental export limits. " + str(err)
    if tri is None:
        dims = [float(np.ptp(x)),float(np.ptp(y)),float(np.nanmax(z)-np.nanmin(z))]
        info["input_kind"]="Upper surface grid. Dimensions describe sampled extents and visible Z range only."
    else:
        dims = np.ptp(tri.reshape(-1,3),axis=0).tolist()
    info.update(file=args.model.name, triangles=len(tri) if tri is not None else None, layer=args.layer, width=args.width,
                dimensions_mm=dims, strategy=strategy, note=note,
                paths=len(routes), points=sum(map(len,routes)), status=reason, geometry_fit=p is not None,
                output="Preview only. Geometry in model coordinates (mm). Separate spans have no travel.",
                metric="Wide steps are projected pixels with slopes at least 0.5 degrees and treads at least two line widths. This does not measure path coverage.")
    info["geometry_fit_scope"] = "geometry_fit refers to the legacy oval experiment only. See v6.status for V6."
    if solid:
        info["status"] = "V6 geometry preview only. Inspect the descent and center. No printer job generated."
    elif problem:
        info["status"] = "No V6 path. " + ("Only a separate surface preview is shown." if routes else "Review the reported limit.")
    if args.selection:
        pinfo = screen(args.selection,dims,args.layer,tri is None,x,y,z,routes)
        info["printer"] = pinfo
        info["printer_summary"] = describe(pinfo)
        if not pinfo["x1c_trial_profile"]:
            info["status"] = "Preview only. There is no printer export for this selection."
            if p and strategy=="Fine spiral":
                info["note"] = "Geometric spiral on a fitted oval. Printer-specific extrusion and motion are not planned."
    (folder/"preview.html").write_text(render(x,y,z,mask,info,routes,stages=stages),encoding="utf-8")
    with (folder/"routes.csv").open("w",newline="",encoding="ascii") as f:
        out=csv.writer(f)
        out.writerow(["path","point","x_mm","y_mm","z_mm"])
        for i,line in enumerate(routes,1):
            out.writerows((i,j,*[f"{v:.6f}" for v in point]) for j,point in enumerate(line,1))
    if args.stack and solid:
        solid.save_stack(folder/"stack.csv")
        info["stack_layers"] = len(solid.rows)
        info["stack_note"] = ("V6 rows above the planar base in STL coordinates. Each row begins with "
                              "the previous endpoint. No travel, extrusion, feed or machine commands.")
    elif args.stack and args.selection and not args.selection["x1c_trial_profile"]:
        info["stack_note"]="The layer stack is restricted to the X1 Carbon trial setup."
    elif p and strategy=="Fine spiral" and args.stack:
        with (folder/"stack.csv").open("w",newline="",encoding="ascii") as f:
            f.write("layer,point,x_mm,y_mm,z_mm\n")
            for i,(line,_,_,_) in enumerate(layers(p),1):
                line[:,:2]+=p["origin"]-128
                line[:,2]+=p["base"]
                np.savetxt(f,np.c_[np.arange(1,len(line)+1),line],fmt=str(i)+",%d,%.6f,%.6f,%.6f")
        info["stack_layers"]=p["layers"]
        info["stack_note"]="Fixed trial geometry, independent of the planar comparison height. No travels, extrusion or machine commands."
    elif args.stack:
        info["stack_note"]="No stack available. Requires a successful V6 or legacy Fine spiral preview."
    return info


def export(tri, args, folder):
    g,stats=generate(tri,args.template)
    job=folder/"Manta-Dome-X1C-04-experimental.gcode.3mf"
    job.write_bytes(pack(g,stats))
    with zipfile.ZipFile(job) as archive:
        key="Metadata/plate_1.gcode"
        if (archive.testzip() or archive.read(key)!=g or
            archive.read(key+".md5").decode().lower()!=hashlib.md5(g,usedforsecurity=False).hexdigest()):
            raise ValueError("Packaged job failed its integrity check.")
    audit=inspect_job(job)
    top=audit["last_print_layer"]
    lift=audit["after_final_extrusion"]
    if not (audit["layers"]==stats["layers"] and top["continuous_runs"]==1 and
            top["nonplanar_moves"]>0 and abs(audit["peak_deposition_z_mm"]-stats["peak"])<.0001
            and top["end_xyz_mm"][:2]==[128,128] and lift["retract_before_xy_mm"]==.8
            and lift["first_lift_to_z_mm"]==lift["first_travel_start_z_mm"]==11.2):
        raise ValueError("Packaged job failed the motion audit.")
    return dict(output="Experimental sliced file. Hardware clearance and printer compatibility unverified.",
                settings="X1 Carbon only, 0.4 mm, white PLA Basic, Textured PEI at 55 C.",
                fit="Centered analytic approximation to the STL. Inspect the complete job before use.",
                estimates=stats,audit=audit)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cmds=cli.add_subparsers(dest="cmd",required=True)
    see=cmds.add_parser("preview",help="Create a geometry preview with no print commands.")
    make=cmds.add_parser("export-x1c",help="Legacy oval badge only, separate from V6. Never sends to a printer.")
    plugin=cmds.add_parser("orca-v6",help="Copy the verified Orca V6 plugin and guide. No installation or G-code.")
    plugin.add_argument("--out",type=Path,required=True,help="New output folder")
    for sub in (see,make):
        sub.add_argument("model",type=Path,help="Z-up STL in mm. Preview also accepts a Manta surface JSON.")
        sub.add_argument("--out",type=Path,required=True,help="New output folder")
    ls=cmds.add_parser("printers",help="Browse documented printer limits or view one profile.")
    for s in (ls,see):
        s.add_argument("--printer",help="Exact catalog ID or printer name, such as X1C or Ender-3 V3 SE")
        s.add_argument("--mode",help="Choose a listed tool or configuration for this printer")
        s.add_argument("--nozzle",type=float,help="Nozzle orifice in mm for a listed preset")
    see.add_argument("--layer",type=float,default=None,help="Planar comparison height in mm")
    see.add_argument("--width",type=float,default=None,help="Comparison line width in mm")
    see.add_argument("--style",choices=["auto","v6","spiral","lines"],default=None)
    see.add_argument("--stack",action="store_true",help="Write V6 above-base XYZ rows or the legacy oval stack.")
    see.add_argument("--v6-step",type=float,default=None,help="Constant base layer step for V6 only, default 0.12 mm")
    see.add_argument("--head",type=Path,help="Measured head dimensions JSON for V6 only (references/v6.md)")
    make.add_argument("--template",required=True,type=Path,help="Your trusted matching X1C reference job")
    make.add_argument("--experimental",required=True,action="store_true",help="Acknowledge unverified motion")
    args=cli.parse_args()
    try:
        if args.cmd=="printers":
            if args.printer:
                row=select(args.printer,args.mode,args.nozzle)
                print(json.dumps(row,indent=2,ensure_ascii=False,allow_nan=False))
            else:
                if args.mode or args.nozzle is not None:
                    raise ValueError("Provide --printer to select a nozzle or mode.")
                print("ID | Printer | Modes (first is default) | Available nozzle presets, mm")
                for r in catalog():
                    sizes=sorted({n for v in r["nozzle_sets"].values() for n in v},key=float)
                    print(r["id"],r["brand"]+" "+r["name"],", ".join(r["modes"]),", ".join(sizes) or "size only",sep=" | ")
            return
        saved={}
        if args.out.exists() or args.out.is_symlink():
            raise ValueError("Choose a new output folder. Existing folders will be left alone.")
        if args.cmd=="orca-v6":
            with tempfile.TemporaryDirectory() as tmp:
                folder=Path(tmp)
                info=v6.plugin_files(folder)
                shutil.copytree(folder,args.out)
            print(json.dumps(info,indent=2))
            return
        default_layer,default_width,default_style=.20,.42,"auto"
        if args.model.suffix.lower()==".json":
            if args.cmd!="preview" or args.stack:
                raise ValueError("Surface maps support previews only. Stacks and machine exports require an original STL.")
            args.grid,default_layer,default_width,default_style=read_surface(args.model,saved)
            tri=None
        else:
            tri=read_stl(args.model)
        if args.cmd=="preview":
            args.selection=None
            if not args.printer and saved:
                args.printer=saved['printer']
                if not args.mode:
                    args.mode=saved['mode']
                    if args.nozzle is None:args.nozzle=saved['nozzle']
            if args.printer:
                args.selection=select(args.printer,args.mode,args.nozzle)
            elif args.mode or args.nozzle is not None:
                raise ValueError("A mode or nozzle needs an exact printer name.")
            if args.layer is None: args.layer=default_layer
            if args.width is None: args.width=default_width
            if args.style is None: args.style=default_style
            if args.head or args.v6_step is not None:
                if args.style not in ("auto","v6") or tri is None:
                    raise ValueError("Use V6 head and layer settings only on an STL with auto or v6 style.")
                args.style="v6"
            if args.v6_step is None: args.v6_step=.12
            if not .08<=args.v6_step<=.20:
                raise ValueError("Choose a V6 layer step between 0.08 and 0.20 mm.")
            if not (.04<=args.layer<=.4 and .2<=args.width<=.9):
                raise ValueError("Use a layer height of 0.04–0.40 mm and line width of 0.20–0.90 mm.")
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            info=(preview if args.cmd=="preview" else export)(tri,args,folder)
            report=json.dumps(info,indent=2,allow_nan=False)
            (folder/"summary.json").write_text(report+"\n",encoding="utf-8")
            shutil.copytree(folder,args.out)
        print(report)
    except (OSError,ValueError,EOFError,RuntimeError,zipfile.BadZipFile,zlib.error) as exc:
        cli.error(str(exc))


if __name__=="__main__":
    main()
