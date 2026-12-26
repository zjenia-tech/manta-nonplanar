"""Geometry-only routes and a tightly bounded analytic dome family."""
import math
import numpy as np

TAU=math.tau

def ease(v):
    t=np.clip(v,0.,1.)
    return t*t*(3-2*t)

def profile(tri):
    """Fit a straight-sided elliptical badge with a parabolic crown.

    Reject extra shells, holes, reversed faces and non-matching surfaces.
    Fitting tolerances are for triangulation, not for changing model shape.
    """
    def require(test,msg):
        if not test:
            raise ValueError(msg)
    require(len(tri)<=240000,'Experimental dome fit is limited to 240,000 triangles.')
    v=tri.reshape(-1,3)
    lo,hi=v.min(axis=0),v.max(axis=0)
    a,b=(hi-lo)[:2]*.5
    center=(hi+lo)[:2]*.5
    require(min(a,b)>=8 and max(a,b)<=19 and max(a,b)/min(a,b)<=1.22,
            'Use a round or oval badge 16–38 mm across with axis ratio at most 1.22.')
    peak=hi[2]-lo[2]
    require(1<=peak<=5,'Badge height must be 1–5 mm.')
    r2=np.sum(((tri[:,:,:2]-center)/[a,b])**2,axis=2)
    z=tri[:,:,2]-lo[2]
    normals=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    require(np.all(np.linalg.norm(normals,axis=1)>1e-10),'Degenerate triangles.')
    bottom=np.all(z<1e-5,axis=1)
    side=(np.abs(normals[:,2])<1e-9)&~bottom
    top=~(side|bottom)
    require(top.any() and bottom.any() and side.any(),'Need a flat bottom, vertical rim and curved top.')
    require(np.all(normals[bottom,2]<0) and np.all(normals[top,2]>0),
            'Check the normal directions or remove overhangs.')
    require(np.max(abs(np.sqrt(r2[side])-1))*max(a,b)<.012,
            'Side must be a single vertical elliptical rim.')
    rim=float(z[side].max())
    rise=peak-rim
    require(.15<=rise<=1.10 and 2*rise/min(a,b)<=.13,'Crown rise must be 0.15–1.10 mm and gradient at most 0.13.')
    expect=peak-rise*r2[top]
    require(np.max(abs(z[top]-expect))<.004,'Top must follow the shallow paraboloid profile.')
    # Concave paraboloid interpolation error is bounded by the maximum
    # vertex residual plus the maximum squared normalized edge length / 3.
    edges=(tri[top,:,:2]-np.roll(tri[top,:,:2],1,axis=1))/[a,b]
    require(rise*np.max(np.sum(edges**2,axis=2))/3<.008,'Refine top triangulation.')
    area=math.pi*a*b
    require(abs(normals[top,2].sum()*.5/area-1)<.001 and
            abs(-normals[bottom,2].sum()*.5/area-1)<.001,'Footprint does not match a filled ellipse.')
    vertices,ix=np.unique(v,axis=0,return_inverse=True)
    ix=ix.reshape(-1,3).astype(np.int64)
    e=np.column_stack((ix.ravel(),np.roll(ix,1,axis=1).ravel()))
    directed=e[:,0]*len(vertices)+e[:,1]
    opposed=e[:,1]*len(vertices)+e[:,0]
    require(len(np.unique(directed))==len(directed) and np.array_equal(np.sort(directed),np.sort(opposed)),
            'Expected one closed oriented shell with matching edges.')
    n=math.ceil((peak-.2-.11)/.20)
    require(n>=4 and (rim-.31)/n>=.105,'Increase the vertical rim thickness to support the cap.')
    return dict(a=float(a),b=float(b),origin=center,base=float(lo[2]),peak=float(peak),rise=float(rise),layers=n+2)

def spiral_shape(turns,positive,negative,spacing,angle=-np.pi/2):
    # All revolutions are clockwise. The entry is close to a perimeter.
    # Fade its short radial transition and relax curvature at the center.
    rem=np.linspace(turns,0,int(turns*960)+1)
    t=turns-rem-.55*(np.tanh(turns/.55)-np.tanh(rem/.55))
    f=t%1
    radial=(rem-(ease((f-.895)/.105)-f)*(1-ease(t/10)))/turns
    phi=angle-TAU*t
    xy=positive(phi,radial)
    d=np.linalg.norm(np.diff(xy,axis=0),axis=1)
    target=.045+(spacing-.045)*ease(np.linalg.norm(xy-negative,axis=1)/2.6)
    s=np.r_[0,(d/(.5*(target[:-1]+target[1:]))).cumsum()]
    u=np.linspace(0,s[-1],round(s[-1])+1)
    return np.array([np.interp(u,s,col) for col in xy.T]).T

def oval(p,first=False):
    pitch=.445 if first else .36
    off=.27 if first else .196
    A,B=p['a']-off,p['b']-off
    turns=round(math.sqrt(A*B)/pitch)+.55
    def shape(phi,r):
        return np.column_stack([A*r*np.cos(phi),B*r*np.sin(phi)])
    return spiral_shape(turns,shape,np.zeros(2),.19 if first else .165)

def heights(p,xy):
    return p['peak']-p['rise']*np.sum((xy/[p['a'],p['b']])**2,axis=1)

def sample(x,y,z,xy):
    """Bilinear height where all four pixels are present."""
    u=(xy[:,0]-x[0])/(x[1]-x[0])
    v=(xy[:,1]-y[0])/(y[1]-y[0])
    i=np.clip(np.floor(u).astype(int),0,len(x)-2)
    j=np.clip(np.floor(v).astype(int),0,len(y)-2)
    a,b=u-i,v-j
    vals=(1-b)*((1-a)*z[j,i]+a*z[j,i+1])+b*((1-a)*z[j+1,i]+a*z[j+1,i+1])
    return np.where((u>=0)&(v>=0)&(u<len(x)-1)&(v<len(y)-1),vals,np.nan)

def crown(x,y,z,width):
    # Determine a star-shaped section around a single apex. Reject shelves,
    # holes, disconnected peaks, strongly elongated and steep sections.
    dx=x[1]-x[0]
    high=float(np.nanmax(z))
    drop=min(.64,.5*(high-float(np.nanmin(z))))
    if drop<.105 or dx>width*.65:
        return None
    yy,xx=np.where(z>high-drop*.13)
    c=np.array([np.mean(x[xx]),np.mean(y[yy])])
    angles=np.arange(360)*TAU/360
    step=max(dx*.65,.025)
    r=np.arange(0,min(45.,max(np.ptp(x),np.ptp(y))),step)
    if len(r)<8:return None
    grid=c+r[:,None,None]*np.array([np.cos(angles),np.sin(angles)]).T
    shell=sample(x,y,z,grid.reshape(-1,2)).reshape(len(r),-1)
    ok=(shell>high-drop)&np.isfinite(shell)
    nr=np.argmax(~ok,axis=0)
    if nr.min()*step<5*width or nr.max()>1.48*nr.min():return None
    if np.any(np.diff(ok.astype(int),axis=0)>0):return None
    if np.nansum(z>high-drop)*dx**2>np.pi*np.mean((nr*step)**2)*1.05:return None
    if np.any(np.abs(np.diff(shell,axis=0))[ok[1:]]>step*.34):return None
    rr=nr*step-max(.56*width,dx*2)
    for _ in range(4):rr=(np.roll(rr,1)+2*rr+np.roll(rr,-1))*.25
    turns=max(4,round(rr.mean()/(.83*width)))+.55
    def shape(phi,s):
        radius=np.interp(phi%TAU,angles,rr,period=TAU)
        radius=s*(rr.mean()+(radius-rr.mean())*ease(s/.55))
        return c+radius[:,None]*np.c_[np.cos(phi),np.sin(phi)]
    xy=spiral_shape(turns,shape,c,.175)
    zz=sample(x,y,z,xy)
    if not np.all(np.isfinite(zz)) or np.any(zz<high-drop-.015):return None
    if np.max(abs(np.diff(zz))/np.linalg.norm(np.diff(xy,axis=0),axis=1))>.34:return None
    return np.c_[xy,zz]

def lines(x,y,z,mask,width):
    """Keep disconnected spans separate. Do not imply any nozzle travel."""
    swap=np.ptp(y)>np.ptp(x)
    if swap:x,y,z,mask=y,x,z.T,mask.T
    dx=x[1]-x[0]
    if dx>width:return []
    routes=[]
    for row in np.unique(np.round(np.arange(1,len(y)-1,width/dx)).astype(int)):
        good=mask[row].copy()
        # Bridge only sub-degree, nearly level portions inside a gentle slope.
        dz=np.abs(np.diff(z[row]))
        near=np.r_[False,(dz[1:]<dx*.015)&(dz[:-1]<dx*.015),False]
        allowed=good|near
        idx=np.flatnonzero(np.diff(np.r_[False,allowed,False]))
        for a,b in idx.reshape(-1,2):
            if (b-a)*dx<2.5*width or not good[a:b].any():continue
            if not np.all(dz[a:b-1]<dx*.34):continue
            v=np.c_[x[a:b],np.full(b-a,y[row]),z[row,a:b]]
            if swap:v=v[:,[1,0,2]]
            routes.append(v[::-1] if len(routes)%2 else v)
            if len(routes)>4000:return []
    return routes

def plan(tri,x,y,z,mask,width,style='auto'):
    try:p=profile(tri) if tri is not None else None
    except ValueError:p=None
    if style!='lines' and p and abs(width-.42)<1e-6:
        xy=oval(p)
        return 'Fine spiral',[np.c_[xy+p['origin'],heights(p,xy)+p['base']]],'This shallow badge matches the experimental oval geometry. The preview shows its final pass.'
    if style!='lines':
        route=crown(x,y,z,width)
        if route is not None:
            return 'Inward spiral',[route],'Follow the high area toward its center. The surrounding surface and the supporting layers still need a slicer.'
    if style!='spiral':
        routes=lines(x,y,z,mask,width)
        if routes:return 'Straight passes',routes,'Follow shallow slopes in alternating directions. Gaps between individual spans have no travel moves planned.'
    return 'No candidate',[],'No suitable region found for this setting. Check the orientation, resolution and line width or keep the original slice.'
