"""Geometry screening only. No machine code is composed or dispatched here."""
from functools import lru_cache
from pathlib import Path
import json
import math
import re

from relief import assess


@lru_cache(maxsize=1)
def catalog():
    path = Path(__file__).resolve().parents[1] / 'references' / 'printers.json'
    return json.loads(path.read_text(encoding='utf-8'))['printers']


def locate(name):
    raw = re.sub('[^a-z0-9]', '', name.lower())
    key = re.sub('^(bambulab|bambu|creality)', '', raw)
    key = {'x1c':'x1carbon','ender5pro2019':'ender5pro'}.get(key, key)
    for entry in catalog():
        if entry['id'] == key and (key == raw or
            (not raw.startswith('bambu') or entry['brand']=='Bambu Lab') and
            (not raw.startswith('creality') or entry['brand']=='Creality')):
            return entry
    raise ValueError('Unrecognized printer. Use the printers command and select an exact ID.')


def select(name, mode=None, nozzle=None):
    model = locate(name)
    modes = model['modes']
    key = mode.lower() if mode else next(iter(modes))
    if key not in modes:
        raise ValueError('Select a documented mode for this model from '+', '.join(modes))
    m = modes[key]
    options = model['nozzle_sets'].get(m.get('preset'), {})
    size = str(float(nozzle)) if nozzle is not None else ('0.4' if options else None)
    if size and size not in options:
        raise ValueError('No preset for this nozzle. '+('Available in mm: '+', '.join(options)
                         if options else 'Omit the nozzle for a size-only check.'))
    p = options.get(size, {})
    bounds = m['bounds'][:]
    if p:
        for i, limit in enumerate(p['bounds']):
            bounds[i] = (max if i in (0,2) else min)(bounds[i],limit)
    x0,x1,y0,y1,zmax = bounds
    sources = [model['source'],m['source'],model.get('additional_source'),*p.get('sources',[])]
    sources.extend(model.get('cura',{}).get('sources',[]))
    cad = model.get('cad_04') if size=='0.4' else None
    if cad:
        sources.append(cad['source'])
    radius = p.get('max_radius') or p.get('radius')
    tip = p.get('tip_z') if not p.get('tip_inherited') else None
    if cad:
        radius,tip = 4.,cad['hex_z_mm']
    return dict(id=model['id'],name=model['brand']+' '+model['name'],mode=key,
                nozzle_mm=float(size) if size else None,listed_mm=model['listed_mm'],
                evidence=model['evidence'],limit_type=m['limit_type'],note=m['note'],
                bounds_mm=bounds,checked_size_mm=[x1-x0,y1-y0,zmax],
                exclude_mm=p.get('keepout',[]),preset=p,cura=model.get('cura'),
                cad_04=cad,screen_radius_mm=radius,screen_height_mm=tip,
                sources=list(dict.fromkeys(x for x in sources if x)),
                x1c_trial_profile=model['id']=='x1carbon' and key=='standard' and size=='0.4')


def fit(selected, dims, layer=None, upper_only=False):
    if len(dims)!=3 or not all(math.isfinite(d) and d>=0 for d in dims):
        raise ValueError('Expected three nonnegative spans in millimeters.')
    sizes=selected['checked_size_mm']
    spare=[a-b for a,b in zip(sizes,dims)]
    outside=[axis for axis,n in zip('XYZ',spare) if n < -1e-5]
    x0,x1,y0,y1,_=selected['bounds_mm']
    w,d,h=dims
    x,y=(x0+x1)/2,(y0+y1)/2
    center_box=[x-w/2,x+w/2,y-d/2,y+d/2]
    touched=any(center_box[0]<=b and center_box[1]>=a and center_box[2]<=f and center_box[3]>=c
                for a,b,c,f in selected['exclude_mm'])
    # A surface map provides only a lower bound for the full XYZ extents.
    if outside:
        status='Exceeds selected limits on '+', '.join(outside)
    elif upper_only:
        status='Sampled spans only. Full fit unknown'
    elif touched:
        status='Centered bounding box touches a reserved area'
    elif min(spare)<=1e-5:
        status='At a listed limit with no margin'
    else:
        status='Inside listed dimensions at center'
    p=selected['preset']
    warnings=[]
    if layer is not None and (layer<p.get('min_layer',0) or layer>p.get('max_layer',math.inf)):
        warnings.append('Comparison layer is outside the selected slicer range.')
    if upper_only:
        warnings.append('The map omits the underside and may miss edges.')
    if not p: warnings.append('No matching nozzle preset. Size check only.')
    if selected['note']:warnings.append(selected['note'])
    return dict(status=status,exceeds_axes=outside,centered_box_xy_mm=center_box,
                centered_box_touches_exclusion=touched,spare_xyz_mm=None if upper_only else spare,
                warnings=warnings,scope='Unrotated bounding box centered in selected reach. No brim, supports, clamps, purge or travel checks.')


def screen(selected,dims,layer,upper_only,x,y,z,routes):
    result = dict(selected)
    result['fit']=fit(selected,dims,layer,upper_only)
    r,h=selected['screen_radius_mm'],selected['screen_height_mm']
    tests=[('head',r,h)]
    if selected.get('cad_04'):
        c=selected['cad_04']
        tests=[('nozzle hex',r,h),('duct',c['duct_xy_half_span_mm'],c['duct_z_mm']),
               ('cover',c['cover_xy_half_span_mm'],c['cover_z_mm']),
               ('heater block',14.,c['block_z_mm'])]
    result['rise_checks']={name:assess(x,y,z,routes,radius,height) for name,radius,height in tests}
    return result


def describe(result):
    text=[result['name']+' · '+result['mode']+
          (f" · {result['nozzle_mm']:g} mm nozzle" if result['nozzle_mm'] else '')]
    text.append(' × '.join(f'{d:g}' for d in result['checked_size_mm'])+' mm. '+result['fit']['status']+'.')
    text.append('Dimensions from '+result['evidence'].lower()+'.')
    text.extend(result['fit']['warnings'])
    if result['fit']['centered_box_touches_exclusion'] and 'reserved' not in result['fit']['status']:
        text.append('The centered box also touches a reserved region.')
    for label,check in result['rise_checks'].items():
        if check['assessed']:
            text.append(f"{label.capitalize()} screen. Peak rise {check['peak_rise_mm']:.2f} mm against {check['threshold_mm']:g} mm. "
                        f"{check['flagged_points']:,} of {check['points_checked']:,} samples flagged.")
        else:
            text.append('No rise estimate. '+check['explanation'])
    text.append('Finished surface only. No toolhead clearance certification.')
    return ' '.join(text)
