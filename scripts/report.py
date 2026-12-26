"""Standalone local Manta report. No remote assets or print instructions."""
import base64
from html import escape
import json
import struct
import zlib
import numpy as np


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def _png(rgba):
    """Write a tiny dependency-free RGBA PNG for browsers with scripts off."""
    def chunk(tag, payload):
        crc = zlib.crc32(tag + payload)
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)
    h, w, _ = rgba.shape
    pixels = b"".join(b"\0" + r.tobytes() for r in rgba[::-1])
    header = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return _b64(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
                chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def _inspector(stages, v6, meta):
    """Share endpoints, retain each move, and keep external strings out of JS."""
    roles = ("wall", "inward", "outward", "rim", "terrace", "ramp", "skin")
    spans, segments, end = [], [], 0
    for role, points in stages:
        a = np.asarray(points, dtype=float)
        if (role not in roles or a.ndim != 2 or a.shape[1] != 3 or len(a) < 2
                or not np.isfinite(a).all()):
            raise ValueError("Invalid V6 stage.")
        if segments and not np.allclose(segments[-1][-1], a[0], atol=1e-6, rtol=0):
            raise ValueError("Discontinuous V6 stages.")
        segments.append(a[1:] if segments else a)
        spans.append([roles.index(role), end, end + len(a) - 1])
        end = spans[-1][-1]
    if not spans or end != v6["total_moves"] or spans[-1][0] != roles.index("skin"):
        raise ValueError("Incomplete V6 path.")
    # Local offsets preserve resolution on STLs that are far from the origin.
    origin = [meta["x0"], meta["y0"], meta["low"]]
    xyz = (np.concatenate(segments) - origin).astype("<f4")
    meta.update(stages=spans, coords=_b64(xyz.tobytes()))
    source = "Entered measurements" if v6["head_source"] == "measured" else "Assumed dimensions"
    note = escape(str(v6["head_note"]), quote=True)
    screen = v6.get("profile", {}).get("clearance", {})
    drop = screen.get("max_global_drop_mm")
    measures = "" if drop is None else f"<dt>Max. drop from peak</dt><dd>{float(drop):.3f} mm</dd>"
    details = f"""<article class="solid">
    <div class="eyebrow">V6 · Continuous Solid Spiral</div>
    <h2>{float(v6['skin_turns']):g} turns on the finish</h2>
    <dl><dt>Finish moves</dt><dd>{int(v6['skin_moves']):,}</dd>
    <dt>All V6 moves</dt><dd>{end:,}</dd>
    <dt>Planar base</dt><dd>{int(v6['base_layers'])} layers</dd>
    <dt>Base height</dt><dd>{float(v6['base_z_mm']):.3f} mm</dd>{measures}</dl>
    <p>Base height is measured from the underside. OrcaSlicer supplies the planar base. Its paths are omitted.</p>
    <p class="headnote"><b>Print head · {source}</b><br>{note} Physical clearance remains unverified.</p>
    </article>"""
    return details


_CHOOSER = """
<div id="v6pick" hidden>
  <label class="eyebrow" for="which">V6 stage</label><select id="which"></select>
  <div class="shortcuts"><button id="whole">All</button><button id="down">Descent</button>
  <button id="finish">Spiral</button><button id="center">Center</button></div>
</div>"""
_CHART = """
<div id="v6plot" class="below" hidden>
  <div class="bar"><h2>Height along path</h2><span class="keys" id="zrange"></span></div>
  <canvas id="height" aria-label="Z in millimeters by move number in selected stage"></canvas>
  <p class="small">Drag the progress slider to follow the orange dot. The chart shows model Z in mm by move number, with a separate scale for each view. The base layers are omitted.</p>
</div>"""


def render(x, y, z, mask, info, routes, stages=None) -> str:
    """Render projected areas, a layer section and optional surface centerlines."""
    x, y, z = (np.asarray(a, dtype=float) for a in (x, y, z))
    mask = np.asarray(mask, dtype=bool)
    if z.shape != (len(y), len(x)) or z.shape != mask.shape or min(z.shape) < 2:
        raise ValueError("Invalid surface grid.")
    valid = np.isfinite(z)
    if not valid.any():
        raise ValueError("Empty surface grid.")
    lo, hi = float(z[valid].min()), float(z[valid].max())
    layer, width = float(info["layer"]), float(info["width"])
    if min(layer, width) <= 0:
        raise ValueError("Layer height and line width must be positive.")
    # Display the visible surface from +Z. Mask colors stay independent of lighting.
    gy, gx = np.gradient(z, y, x)
    gy, gx = np.nan_to_num(gy), np.nan_to_num(gx)
    relief = np.clip((gy - gx) / np.hypot(np.hypot(gx, gy), .65), -1, 1)
    relative = np.where(valid, z - lo, 0.)
    levels = np.mod(relative / layer, 1.)
    line = np.minimum(levels, 1-levels) < .08
    shade = 28*relief + 25*relative/max(hi-lo, .001) - 17*line
    rgb = np.where(mask[..., None], [190, 81, 21], [39, 114, 125])
    rgba = np.empty((*z.shape, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(rgb + shade[..., None], 0, 255)
    rgba[:, :, 3] = valid * 255
    # Quantized display heights only. Reserve 65535 for empty pixels.
    levels = np.rint(relative * (65534 / max(hi-lo, 1e-12)))
    grid = np.where(valid, levels, 65535).astype("<u2")
    paths = []
    for route in routes:
        a = np.asarray(route, dtype=float)
        if not a.size:
            continue
        if a.ndim != 2 or a.shape[1] < 3 or not np.isfinite(a[:, :3]).all():
            raise ValueError("Invalid centerline.")
        if len(a) > 1:
            paths.append(a[:, :3])
    lines = np.concatenate(paths) if paths else np.empty((0, 3))
    middle = np.abs(np.arange(len(y)) - len(y)/2) / len(y)
    meta = dict(w=len(x), h=len(y), low=lo, high=hi, step=layer,
                x0=float(x[0]), x1=float(x[-1]), y0=float(y[0]), y1=float(y[-1]),
                row=int(np.argmax(valid.sum(axis=1)-middle)),
                grid=_b64(grid.tobytes()), paths=_b64(lines.astype("<f8").tobytes()),
                counts=[len(a) for a in paths])
    detailed = stages is not None
    details = _inspector(stages, info["v6"], meta) if detailed else ""
    data = json.dumps(meta, allow_nan=False, separators=(",", ":"))
    # Insert only numeric values and base64 into JavaScript. Keep names in text nodes.
    def label(k):
        return escape(str(info[k]), quote=True)
    area = float(info["wide_mm2"])
    total = float(info["projected_mm2"])
    pct = float(info["wide_percent"])
    selection=""
    if info.get("printer"):
        urls=info["printer"]["sources"]
        anchors=" · ".join(f'<a href="{escape(url, quote=True)}" rel="noopener noreferrer" target="_blank">Source {i}</a>' for i,url in enumerate(urls,1))
        selection='<article><div class="eyebrow">Printer geometry</div><p>'+label('printer_summary')+'</p><p class="small">'+anchors+'</p></article>\n  '
    return _HEAD + f"""
<header><div class="logo"><svg width="38" height="30" viewBox="0 0 40 30" aria-hidden="true" fill="none" stroke="#106c74" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.1"><path d="M2 7 Q11 9 20 2 Q29 9 38 7 Q24 17 20 28 Q16 17 2 7Z"/><path d="M10 10 Q16 11 20 7 Q24 11 30 10 M15 14 Q19 14 20 12 Q21 14 25 14 M19 17 L20 16 L21 17"/></svg>Manta</div><div class="eyebrow">Surface study</div></header>
<h1>{label('file')}</h1>
<p class="sub">Upper surface · {x[-1]-x[0]:.2f} × {y[-1]-y[0]:.2f} mm footprint span · {lo:.2f} to {hi:.2f} mm visible Z</p>
<main>
<section class="pane">
  <div class="bar"><h2>Top view</h2>
  <div class="tabs"><button id="steps" aria-pressed="true">Wide steps</button><button id="path" aria-pressed="false" {'disabled' if not paths else ''}>{'V6 stages' if detailed else 'Paths'}</button></div></div>
  {_CHOOSER if detailed else ''}
  <div class="stage" id="stage">
    <div id="sample" style="aspect-ratio:{len(x)} / {len(y)}"><img alt="Top view with broad planar steps highlighted in orange" src="data:image/png;base64,{_png(rgba)}"><canvas id="overlay"></canvas></div>
  </div>
  <div id="legend" class="keys"><span><i></i>Wide steps</span><span><i class="blue"></i>Other surface</span></div>
  <div id="watch" hidden><label for="end">Path progress</label><input type="range" min="1" max="1000" value="1000" id="end"><output id="amount">100%</output></div>
  {_CHART if detailed else ''}
  <div id="cut" class="below"><div class="bar"><h2>Cross section</h2><div class="keys"><span><i class="blue"></i>Model</span><span><i></i>Planar estimate</span></div></div>
  <canvas id="section" aria-label="Model height and planar layers"></canvas><p class="small">Tap the top view to move the section. The vertical scale fits each slice.</p></div>
  <noscript>Open this file in a browser with JavaScript enabled for cross sections and paths.</noscript>
</section>
<aside>
  {details}
  <article><div class="eyebrow">Wide planar steps</div><strong>{pct:.1f}%</strong><div class="meter"><b style="width:{np.clip(pct,0,100):.3f}%"></b></div>
    <p>{area:,.1f} of {total:,.1f} mm² in the top view</p>
    <dl><dt>Layer height</dt><dd>{layer:.3g} mm</dd><dt>Line width</dt><dd>{width:.3g} mm</dd></dl>
  </article>
  <article><div class="eyebrow">Surface plan</div><h2>{label('strategy')}</h2>
    <p>{label('note')}</p>
    <div class="line">{'Final spiral · ' if detailed else ''}{len(paths):,} proposed path{'s' if len(paths)!=1 else ''} · {len(lines):,} points</div>
    <p class="status">{label('status')}</p>
  </article>
  {selection}<article class="warn"><h2>Geometry preview only</h2><p>Centerlines omit travel and machine commands. This view cannot establish clearance or print readiness.</p></article>
</aside>
</main>
<footer>Areas describe the view from above. The orange mask marks sloped regions with estimated steps wider than or equal to two line widths. Sections are idealized with layer heights relative to the lowest visible point. This file contains a sampled view of the part and any proposed paths.</footer>
<script type="application/json" id="payload">{data}</script>
""" + _TAIL


_HEAD = r'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Manta · Surface study</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;width:min(1120px,94%);background:#f5f7f5;color:#12303a;font:15px/1.5 system-ui,sans-serif}
header,.logo,.bar,.keys,.tabs,#watch{display:flex;align-items:center;gap:10px}header,.bar{justify-content:space-between}header{border-bottom:1px solid #d5dfde;padding:18px 0}.logo{font-weight:750;font-size:23px;letter-spacing:-.9px}
.eyebrow{color:#49676d;letter-spacing:1.5px;font-size:11px;text-transform:uppercase;font-weight:740}h1{font-size:clamp(23px,3.25vw,34px);letter-spacing:-.9px;line-height:1.18;margin:22px 0 5px}
h2{font-size:17px;letter-spacing:-.35px;margin:0}h1,h2,p{overflow-wrap:anywhere}p{margin:7px 0 0;font-size:14px;color:#455f67}.sub{margin:0 0 19px}
main{display:grid;grid-template-columns:minmax(0,1fr) 324px;gap:18px;align-items:start}.pane,article{border:1px solid #dbe4e2;border-radius:16px;background:white;overflow:hidden}.bar{flex-wrap:wrap;padding:14px 18px}
.tabs{background:#edf3f2;padding:4px;gap:2px;border-radius:10px}button{font:600 13px system-ui;color:#46656c;background:none;cursor:pointer;padding:7px 11px;border:none;border-radius:7px}button[aria-pressed=true]{color:#0a686e;background:white;box-shadow:0 1px 4px #213d411e}button:disabled{cursor:default;opacity:.55}
.stage{height:clamp(300px,43vh,490px);display:grid;place-items:center;background:radial-gradient(#c6d5d6 .8px,transparent .8px) 0 0/16px 16px,#f9fbfb;border-block:1px solid #e2e8e7}
#sample{position:relative;max-width:95%;max-height:95%;height:auto}#sample img{display:block;max-width:100%;max-height:40vh;object-fit:contain}#overlay{position:absolute;inset:0;width:100%;height:100%;cursor:crosshair}
.keys{flex-wrap:wrap;color:#445e64;font-size:12px;gap:15px}#legend,#watch{padding:13px 18px;font-size:13px}i{display:inline-block;background:#c65d1e;width:9px;height:9px;margin-right:6px;border-radius:50%}i.blue{background:#167580}
#watch input{accent-color:#0a7076;flex:1;min-width:55px}#watch output{width:46px;text-align:right}.below{border-top:1px solid #dce6e4;padding:0 18px 16px}.below .bar{padding-inline:0}#section{width:100%;height:116px;display:block}
aside{display:grid;gap:14px}article{padding:20px}article .eyebrow+h2{margin-top:9px}strong{display:block;font-size:46px;letter-spacing:-2px;color:#146c75;line-height:1.3}
.meter{height:6px;background:#ebf0ed;border-radius:6px;overflow:hidden;margin:5px 0 12px}.meter b{display:block;height:100%;background:#d36a2a}dl{display:grid;grid-template-columns:1fr auto;font-size:14px;gap:6px;margin:15px 0 0;border-top:1px solid #e2e7e6;padding-top:14px}dd{font-weight:650;margin:0}.line,.small,footer{font-size:12px;color:#526b71}.line{margin:14px 0 7px}.status{font-weight:630;color:#126973}.warn{background:#fffbf1;border-color:#e8dcc1}.warn h2{color:#854515;font-size:15px}.warn p{font-size:13px}
footer{padding:17px 0 25px}body [hidden]{display:none!important}
.solid{background:#edf7f5;border-color:#c6e2dc}.solid h2{color:#0a686e;font-size:21px}.headnote{font-size:13px;border-top:1px solid #ccdfdc;padding-top:10px;margin-top:12px}.headnote b{color:#895221}
#v6pick,.shortcuts{display:flex;align-items:center;flex-wrap:wrap;gap:7px}#v6pick{padding:0 16px 12px}#which{min-width:0;max-width:100%;flex:1 0 145px;padding:7px 8px;border:1px solid #c8d9d7;border-radius:7px;background:white;color:#12303a;font:600 13px system-ui}
.shortcuts{gap:2px}.shortcuts button{padding:8px;background:#eff5f4}.shortcuts button[aria-pressed=true]{color:white;background:#146c75}
#height{width:100%;height:105px;display:block}#v6plot .bar{padding-bottom:6px}#v6pick:not([hidden])~.stage #overlay{cursor:default}
@media(max-width:830px){main{grid-template-columns:minmax(0,1fr)}aside{grid-template-columns:repeat(2,minmax(0,1fr))}.warn{grid-column:1/-1}}
@media(max-width:550px){aside{grid-template-columns:1fr}.bar{padding:12px}.stage{height:310px}.keys{gap:10px}article{padding:16px}.shortcuts{width:100%}.shortcuts button{flex:1;padding:8px 4px}#v6pick{padding-inline:12px}}
@media print{.stage{height:330px}button,input{display:none}body{width:100%}main{grid-template-columns:minmax(0,1fr) 260px}}
</style></head><body>'''

_TAIL = r'''<script>
"use strict";
const $=s=>document.getElementById(s),m=JSON.parse($('payload').textContent);
function binary(s){const t=atob(s),a=new Uint8Array(t.length);for(let i=0;i<t.length;i++)a[i]=t.charCodeAt(i);return new DataView(a.buffer)}
const grid=binary(m.grid),paths=binary(m.paths);
const v6=m.stages?binary(m.coords):null;
let row=m.row,route=false;
function canvas(id){
 const a=$(id),r=Math.min(devicePixelRatio||1,2),w=a.clientWidth,h=a.clientHeight;
 a.width=Math.max(1,Math.round(w*r));a.height=Math.max(1,Math.round(h*r));
 const ctx=a.getContext('2d');ctx.scale(r,r);return [ctx,w,h]
}
function profile(){
 const [c,w,h]=canvas("section"),values=[];
 for(let i=0;i<m.w;i++){let n=grid.getUint16(2*(m.w*row+i),true);values.push(n===65535?NaN:m.low+(m.high-m.low)*n/65534)}
 let valid=values.filter(Number.isFinite);
 c.fillStyle="#4d676c";c.font="11px system-ui";
 if(!valid.length){c.fillText("Select a row through the model.",6,34);return}
 let lo=Math.max(m.low,Math.min(...valid)-m.step),hi=Math.max(...valid)+m.step*.4;
 const left=Math.min(w*.4,Math.ceil(11+Math.max(c.measureText(lo.toFixed(2)).width,c.measureText(hi.toFixed(2)).width)));
 const X=i=>left+(w-left-6)*i/(m.w-1),Y=z=>h-13-(z-lo)*(h-28)/(hi-lo);
 for(let z of [hi,(hi+lo)/2,lo]){
   c.fillText(z.toFixed(2),0,Y(z)+4);c.strokeStyle='#dce4e1';c.beginPath();c.moveTo(left,Y(z));c.lineTo(w,Y(z));c.stroke()
 }
 for(let flat of [true,false]){
  let prev=null;c.beginPath();
  values.forEach((z,i)=>{
    if(!Number.isFinite(z)){prev=null;return}
    let y=Y(flat?m.low+Math.floor((z-m.low)/m.step+1e-7)*m.step:z);
    if(prev===null)c.moveTo(X(i),y);else {if(flat)c.lineTo(X(i),prev);c.lineTo(X(i),y)}prev=y
  });
  c.strokeStyle=flat?'#c65d1e':'#0f747b';c.lineWidth=1.7;c.stroke()
 }
}
// The V6 chart and plan view use the same segment indices, including joins.
const names=['Wall','Inward fill','Outward fill','Rim','Solid support','Descent','Spiral finish'];
const inks=['#195166','#568599','#247279','#174465','#78a69b','#ab4716','#106675'];
const axis=(i,k)=>v6.getFloat32(i*12+k*4,true),Z=i=>m.low+axis(i,2);
let ranges=[],mode=0,chart=null;
function setRange(index){
 mode=index;
 const r=ranges[index],slider=$('end');
 $('which').selectedIndex=index;
 slider.min=0;slider.max=r.last-r.first;slider.value=slider.max;
 for(let id of ['whole','down','finish','center']){
  const btn=$(id);btn.setAttribute('aria-pressed',String(index===Number(btn.value)))
 }
 chart=null;
 if(route)draw()
}
function initInspector(){
 const groups=m.stages,last=groups.at(-1)[2],finish=groups.at(-1)[1];
 function add(name,first,last,zoom=false){
  ranges.push({name,first,last,zoom});
  $('which').add(new Option(name,String(ranges.length-1)))
 }
 add('All stages above base',0,last);
 groups.forEach(([k,a,b],i)=>add((i+1)+' · '+names[k],a,b));
 let begin=last,mm=0;
 while(begin>finish&&mm<4){
  mm+=Math.hypot(axis(begin,0)-axis(begin-1,0),axis(begin,1)-axis(begin-1,1));
  begin--
 }
 add('Center · last '+mm.toFixed(1)+' mm',begin,last,true);
 const quick={whole:0,down:1+groups.findIndex(s=>s[0]===5),finish:groups.length,center:groups.length+1};
 for(let [id,i] of Object.entries(quick)){
  const btn=$(id);btn.value=i;btn.onclick=()=>setRange(i);
  if(id==='down'&&!i)btn.hidden=true
 }
 $('which').onchange=()=>setRange($('which').selectedIndex);
 setRange(quick.finish)
}
function heightChart(r,p){
 const el=$('height');
 if(!chart||chart.width!==el.clientWidth||chart.height!==el.clientHeight){
  const [ctx,w,h]=canvas('height');
  let lo=Infinity,hi=-Infinity;
  for(let i=r.first;i<=r.last;i++){const z=Z(i);lo=Math.min(lo,z);hi=Math.max(hi,z)}
  const pad=Math.max(.001,(hi-lo)*.07);
  const X=i=>64+(w-72)*(i-r.first)/(r.last-r.first),Y=z=>h-11-(z-lo+pad)*(h-22)/(hi-lo+2*pad);
  ctx.font='11px system-ui';ctx.fillStyle='#456268';
  for(let z of [hi+pad,(hi+lo)/2,lo-pad]){
   ctx.fillText(z.toFixed(4),0,Y(z)+4);ctx.strokeStyle='#dce4e1';ctx.beginPath();ctx.moveTo(64,Y(z));ctx.lineTo(w,Y(z));ctx.stroke()
  }
  ctx.beginPath();
  for(let i=r.first;i<=r.last;i++)ctx.lineTo(X(i),Y(Z(i)));
  ctx.strokeStyle='#0f747b';ctx.lineWidth=1.4;ctx.stroke();
  const base=document.createElement('canvas');base.width=el.width;base.height=el.height;
  base.getContext('2d').drawImage(el,0,0);
  chart={ctx,width:w,height:h,X,Y,base};
  $('zrange').textContent='Start '+Z(r.first).toFixed(4)+' → End '+Z(r.last).toFixed(4)+' mm'
 }
 const {ctx,width,height,X,Y,base}=chart;
 ctx.clearRect(0,0,width,height);ctx.drawImage(base,0,0,width,height);
 ctx.beginPath();ctx.moveTo(X(p),0);ctx.lineTo(X(p),height);ctx.strokeStyle='#dd602588';ctx.stroke();
 dot(ctx,X(p),Y(Z(p)))
}
function dot(c,x,y){
 c.beginPath();c.arc(x,y,4.6,0,2*Math.PI);c.fillStyle='#dd6025';c.fill();c.strokeStyle='white';c.lineWidth=1.3;c.stroke()
}
function drawStage(c,w,h){
 const r=ranges[mode],p=r.first+Number($('end').value);
 const dx=m.x1-m.x0,dy=m.y1-m.y0;
 let X=i=>w*(.5+(m.w-1)*axis(i,0)/dx)/m.w;
 let Y=i=>h*(.5+(m.h-1)*(dy-axis(i,1))/dy)/m.h;
 $('sample').querySelector('img').style.opacity=r.zoom?0:.11;
 if(r.zoom){
  const cx=axis(r.last,0),cy=axis(r.last,1);
  let radius=.1;
  for(let i=r.first;i<=r.last;i++)radius=Math.max(radius,Math.abs(axis(i,0)-cx),Math.abs(axis(i,1)-cy));
  const scale=.43*Math.min(w,h)/radius;
  X=i=>w/2+(axis(i,0)-cx)*scale;Y=i=>h/2-(axis(i,1)-cy)*scale;
  c.font='12px system-ui';c.fillStyle='#425e62';c.fillText('Center detail',4,14)
 }
 let role=0;
 for(let [k,a,b] of m.stages){
  if(b<=r.first||a>=r.last)continue;
  if(a>p)break;
  const from=Math.max(r.first,a),to=Math.min(p,b);
  c.strokeStyle=inks[k];c.lineWidth=r.zoom||k===5?2.2:1.1;
  c.beginPath();c.moveTo(X(from),Y(from));
  for(let i=from+1;i<=to;i++)c.lineTo(X(i),Y(i));
  c.stroke();role=k;
  if(to===p)break
 }
 dot(c,X(p),Y(p));
 $('amount').textContent=((p-r.first)*100/(r.last-r.first)).toFixed(1)+'%';
 $('legend').textContent=names[role]+' · Move '+(p-r.first).toLocaleString()+' of '+(r.last-r.first).toLocaleString()+' · Z '+Z(p).toFixed(4)+' mm';
 heightChart(r,p)
}
function draw(){
 const [c,w,h]=canvas('overlay');
 if(!route){
  let y=h*(1-(row+.5)/m.h);
  c.beginPath();c.moveTo(0,y);c.lineTo(w,y);c.strokeStyle='#fff';c.lineWidth=2.6;c.stroke();c.setLineDash([6,4]);c.strokeStyle='#193f47';c.lineWidth=1.3;c.stroke();profile();return
 }
 if(v6){drawStage(c,w,h);return}
 let limit=Number($('end').value)/1000,p=0,x,y,z;
 const count=Math.ceil(paths.byteLength/24*limit);
 $('amount').textContent=(limit*100).toFixed(1)+'%';
 c.beginPath();
 for(let n of m.counts){
  for(let i=0;i<n&&p<count;i++,p++){
    x=w*(.5+(m.w-1)*(paths.getFloat64(p*24,true)-m.x0)/(m.x1-m.x0))/m.w;
    y=h*(.5+(m.h-1)*(m.y1-paths.getFloat64(p*24+8,true))/(m.y1-m.y0))/m.h;
    if(!i)c.moveTo(x,y);else c.lineTo(x,y)
  }
  if(p>=count)break
 }
 c.strokeStyle='#125b69';c.lineWidth=1.25;c.stroke();
 if(p){z=paths.getFloat64((p-1)*24+16,true);c.beginPath();c.arc(x,y,4.6,0,2*Math.PI);c.fillStyle='#dd6025';c.fill();c.strokeStyle='white';c.stroke();$('legend').textContent='Point '+p.toLocaleString()+' of '+(paths.byteLength/24).toLocaleString()+'  ·  Z '+z.toFixed(3)+' mm  ·  Surface paths only'}
}
function resize(){
 const w=$('stage').clientWidth-32,h=$('stage').clientHeight-30;
 const scale=Math.min(w/m.w,h/m.h);
 const a=$('sample');a.style.width=m.w*scale+'px';a.style.height=m.h*scale+'px';
 const img=a.querySelector('img');img.style.maxHeight='none';img.style.width='100%';img.style.height='100%';
 draw()
}
const keys=$('legend').innerHTML;
function show(value){
 route=value;$('cut').hidden=route;$('watch').hidden=!route;
 if(v6){$('v6pick').hidden=!route;$('v6plot').hidden=!route}
 $('steps').setAttribute('aria-pressed',String(!route));$('path').setAttribute('aria-pressed',String(route));
 $('sample').querySelector('img').style.opacity=route?.11:1;
 if(!route)$('legend').innerHTML=keys;
 draw()
}
function pick(e){
 if(route)return;
 let r=$('overlay').getBoundingClientRect();row=Math.min(m.h-1,Math.max(0,m.h-1-Math.floor((e.clientY-r.top)/r.height*m.h)));draw()
}
$('overlay').onpointerdown=pick;
$('overlay').onpointermove=e=>{if(e.buttons===1&&e.pointerType==='mouse')pick(e)};
$('steps').onclick=()=>show(false);$('path').onclick=()=>show(true);$('end').oninput=draw;
if(v6){initInspector();show(true)}
window.addEventListener('resize',resize);resize();
</script></body></html>'''
