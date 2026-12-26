"""Offline X1 Carbon experimental job export for a small family of oval badges.

Never send to a printer. Never reuse model commands from the donor. Accept only
the command sequence associated with the reference setup. Reject other starts.
"""
import hashlib
import math
from pathlib import Path
import re
import numpy as np
from inspect_job import _stream, LIMIT
from routes import oval, heights, ease, profile

SIGNATURE='a3d3682325937c0eeace4798320e235845af71ceda65321a4fc0b86e94c1f9cb'
SETTINGS={'printer_model':'Bambu Lab X1 Carbon','printer_settings_id':'Bambu Lab X1 Carbon 0.4 nozzle',
 'nozzle_diameter':'0.4','filament_type':'PLA','filament_diameter':'1.75','curr_bed_type':'Textured PEI Plate',
 'filament_settings_id':'"Bambu PLA Basic @BBL X1C"','textured_plate_temp':'55',
 'textured_plate_temp_initial_layer':'55','use_relative_e_distances':'1'}
F_AREA=math.pi*(1.75/2)**2

def normalized(job):
    with _stream(Path(job)) as inp:
        raw=inp.read(LIMIT+1)
    if len(raw)>LIMIT or b'\x00' in raw:raise ValueError('Invalid or oversized template.')
    data=raw.decode('utf8').replace('\r\n','\n')
    head,sep,tail=data.partition('; EXECUTABLE_BLOCK_START')
    if not sep or '; CHANGE_LAYER' not in tail or '; filament end gcode' not in tail:
        raise ValueError('Missing required X1 start/end markers.')
    cfg=dict(re.findall(r'^; ([a-z0-9_]+) = (.+)$',head,re.M))
    for k,v in SETTINGS.items():
        if cfg.get(k)!=v:raise ValueError('Printer profile mismatch at '+k)
    start=tail.split('; CHANGE_LAYER',1)[0]
    stop=tail.rsplit('; filament end gcode',1)[1].split('; EXECUTABLE_BLOCK_END',1)[0]
    def commands(part):
        if len(part)>100000:raise ValueError('Unexpected printer block length.')
        lines=[]
        for line in part.split('\n'):
            s=line.partition(';')[0].strip()
            if not s or re.fullmatch(r'M73 P\d+ R\d+',s):continue
            if re.fullmatch(r'G29 A X[0-9.]+ Y[0-9.]+ I[0-9.]+ J[0-9.]+',s):s='G29 A X106 Y106 I44 J44'
            if re.fullmatch(r'G1 Z[0-9.]+ F600\b',s) and part is stop:s='G1 Z110 F600'
            if re.fullmatch(r'G1 Z[0-9.]+',s) and part is stop:s='G1 Z108'
            lines.append(s)
        return '\n'.join(lines)
    return commands(start),commands(stop)

def signature(parts):
    return hashlib.sha256(('\n---\n'.join(parts)).encode()).hexdigest()

def machine_blocks(job):
    pair=normalized(job)
    if signature(pair)!=SIGNATURE:
        raise ValueError('This startup or shutdown differs from the tested X1C reference. Use preview only.')
    return pair

def bands(p,first):
    xy=oval(p,first)
    d=np.linalg.norm(np.diff(xy,axis=0),axis=1)
    off=.27 if first else .196
    ax=np.array([p['a'],p['b']])-off
    q=xy/ax
    r=np.linalg.norm(q,axis=1)
    theta=-np.unwrap(np.arctan2(q[:-1,1],q[:-1,0]))
    theta=np.append(theta,theta[-1]+(theta[-1]-theta[-2]))
    if np.any(np.diff(theta)<=0) or np.any(np.diff(r)>.0005):
        raise ValueError('Winding is inconsistent.')
    # Integrate annular sectors between neighbors at the same polar angle.
    mid=.5*(theta[1:]+theta[:-1])
    radii=.5*(r[1:]+r[:-1])
    inside=.5*(radii+np.interp(mid+math.tau,theta,r))
    outside=.5*(radii+np.interp(mid-math.tau,theta,r))
    boundary=1/np.hypot(np.cos(mid)*ax[0]/p['a'],np.sin(mid)*ax[1]/p['b'])
    outside=np.where(mid<theta[0]+math.tau,boundary,outside)
    area=.5*np.prod(ax)*(outside**2-inside**2)*np.diff(theta)
    kernel=np.array([1,3,5,3,1],float)
    w=np.convolve(area,kernel,'same')/np.convolve(d,kernel,'same')
    nominal=.445 if first else .36
    remaining=np.cumsum(d[::-1])[::-1]-.5*d
    w=np.clip(w,.71*nominal,1.24*nominal)
    w=nominal+(w-nominal)*ease(remaining/.55)
    w*=math.pi*p['a']*p['b']/np.dot(d,w)
    if d.min()<.02 or d.max()>.205 or w.min()<.24 or w.max()>.59:
        raise ValueError('Track spacing outside the trial envelope.')
    return xy,d,w,remaining

def layers(p):
    curves=[bands(p,False),bands(p,True)]
    N=p['layers']
    for i in range(1,N+1):
        xy,d,w,left=curves[int(i==1)]
        # Alternate the start across opposite sides, preserving the same ellipse.
        xy=xy if (N-i)%2==0 else -xy
        target=heights(p,xy)
        if i==1:
            thickness=np.full(len(xy),.20)
            z=thickness
        elif i==N:
            thickness=np.full(len(xy),.11)
            z=target
        else:
            thickness=(target-.31)/(N-2)
            z=.20+(i-1)*thickness
        if thickness.min()<.104 or thickness.max()>.202 or np.any(np.diff(z)<-.0002):
            raise ValueError('Non-monotone layer or unsupported thickness.')
        path=np.c_[xy+[128,128],z].round(5)
        if np.any(path[:,:2]<109) or np.any(path[:,:2]>147) or z.max()>5.001:
            raise ValueError('Coordinates outside the central test area.')
        h=.5*(thickness[:-1]+thickness[1:])
        taper=1-.045*ease((1.4-left)/1.2)-.215*ease((.47-left)/.47)
        E=(.98*w*d*h*taper/F_AREA).round(7)
        speed=13.5 if i==N else (18 if i==1 else 26)
        v=np.minimum(speed,5+22*ease((left-.34)/4.8))
        v=np.minimum(v,10+18*ease((left[0]-left)/2.8))
        angle=np.unwrap(np.arctan2(*np.diff(xy,axis=0).T[::-1]))
        curvature=abs(np.gradient(angle,np.cumsum(d)-d/2))
        v=np.floor(4*np.minimum(v,np.sqrt(240/np.maximum(.01,curvature))))/4
        v=np.minimum(v,np.floor(4*3.1*d/(F_AREA*E))/4)
        if E.min()<=0 or v.min()<2 or (np.abs(np.diff(z))*v/d).max()>2.0:
            raise ValueError('Invalid speed, extrusion or Z rate.')
        yield path,E,v,float(np.sum(np.linalg.norm(np.diff(path,axis=0),axis=1)/v))

def generate(tri,template):
    p=profile(tri)
    start,end=machine_blocks(template)
    # .62 mm test radius across a slope at most .13. A .105 mm gap
    # leaves a theoretical margin above the previous ideal surface.
    # It does not model the full head, tolerances or actual deposited beads.
    if .62*2*p['rise']/min(p['a'],p['b'])>=.104:
        raise ValueError('Inadequate nominal tip clearance.')
    N=p['layers']
    parts=[];length=0.;elapsed=0.;previous=.2
    for i,(path,E,v,seconds) in enumerate(layers(p),1):
        x,y,z=path[0]
        high=path[:,2].max()
        transfer=max(previous,z)+1.1
        s=['; CHANGE_LAYER',f'; Z_HEIGHT: {high:.5f}',f'; LAYER_HEIGHT: {high-previous if i>1 else .2:.5f}',
           f'; layer num/total_layer_count: {i}/{N}',f'M73 L{i}',f'M991 S0 P{i-1}']
        if i==1:s+=['G1 E-0.8 F1800']
        if i==2:s+=['M104 S210','M106 S255','M106 P2 S0']
        s+=['; printing object Manta-Dome.stl id:0 copy 0','; start printing object, unique label id: 22',
            'M624 AQAAAAAAAAA=','M204 S500',f'G1 Z{transfer:.5f} F720',
            f'G1 X{x:.5f} Y{y:.5f} F6000',f'G1 Z{z:.5f} F480','G1 E0.8 F1800',
            '; FEATURE: '+('Bottom surface' if i==1 else 'Top surface' if i==N else 'Internal solid infill'),
            '; LINE_WIDTH: '+('0.49' if i==1 else '0.39')]
        last=0
        for (a,b,c),e,speed in zip(path[1:],E,v):
            feed=f' F{speed*60:.0f}' if speed!=last else ''
            s.append(f'G1 X{a:.5f} Y{b:.5f} Z{c:.5f} E{e:.7f}'+feed)
            last=speed
        s+=['; stop printing object Manta-Dome.stl id:0 copy 0','G1 E-0.8 F1800',
            '; stop printing object, unique label id: 22','M625']
        parts.append(('\n'.join(s),elapsed))
        previous=high
        length+=float(E.sum())
        elapsed+=seconds*1.04+2.
        if i==1:first=elapsed
    model=round(elapsed)
    total=model+436
    grams=length*F_AREA*1.26/1000
    stats=dict(a=p['a'],b=p['b'],cx=128.,cy=128.,seconds=total,first_seconds=round(first+436),
               grams=grams,length_mm=length,layers=N,peak=p['peak'])
    def stamp(t):return '%dm %ds'%divmod(round(t),60)
    lines=['; HEADER_BLOCK_START','; generated by Manta 0.1.0 experimental',
        '; Supervised X1 Carbon 0.4 mm PLA Basic Textured PEI only. No hardware clearance certification.',
        f'; model printing time: {stamp(model)}; total estimated time: {stamp(total)}',
        f'; total layer number: {N}','; model label id: 22','; filament_density: 1.26','; filament_diameter: 1.75',
        f'; max_z_height: {previous:.3f}','; filament: 1','; HEADER_BLOCK_END','; CONFIG_BLOCK_START']
    lines += [f'; {k} = {value}' for k,value in SETTINGS.items()]
    lines += ['; filament_colour = #FFFFFF','; initial_layer_print_height = 0.2','; nozzle_temperature = 210',
              '; nozzle_temperature_initial_layer = 220','; CONFIG_BLOCK_END','; EXECUTABLE_BLOCK_START',
              f'M73 P0 R{math.ceil(total/60)}',start]
    for block,t in parts:
        lines.extend([f'M73 P{min(98,int(100*(436+t)/total))} R{math.ceil((model-t)/60)}',block])
    lines += ['G1 Z11.2 F720','M400','M106 S0','M106 P2 S0','M981 S0 P20000','; FEATURE: Custom',
              '; filament end gcode',end,'M73 P100 R0','; EXECUTABLE_BLOCK_END',
              f'; filament used [mm] = {length:.2f}',f'; filament used [cm3] = {length*F_AREA/1000:.2f}',
              f'; filament used [g] = {grams:.2f}','']
    return ('\n'.join(lines)).encode('ascii'),stats
