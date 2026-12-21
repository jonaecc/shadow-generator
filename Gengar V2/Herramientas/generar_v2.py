"""ShadowLamp V2: exported Fusion drawer + vector motif + optical shell (mm)."""
import argparse, json, os
from pathlib import Path

import cv2
import numpy as np
import manifold3d as mf
import trimesh
from PIL import Image,ImageDraw,ImageFont
from shadowlamp import geometry as G, generate as Gen, simulate as S, solids

def box(a,b): return solids.box(a,b)
def boolean(m): return solids.to_manifold(m)
def triangle(a):
    p=np.asarray(a,dtype=float)
    if np.sum(p[:,0]*np.roll(p[:,1],-1)-p[:,1]*np.roll(p[:,0],-1))<0:p=p[::-1]
    return mf.CrossSection([p])
def capsule_line(points, thickness):
    result=mf.CrossSection()
    for a,b in zip(points,points[1:]):
        a,b=np.asarray(a),np.asarray(b); vector=b-a
        norm=np.array([-vector[1],vector[0]])/np.linalg.norm(vector)*thickness/2
        result+=triangle([a-norm,b-norm,b+norm,a+norm])
    for a in points:
        result+=mf.CrossSection.circle(thickness/2,32).translate(tuple(a))
    return result
def motif():
    # Gengar's ears, outline, eyes and grin; round ends usable with a 0.4 mm nozzle.
    points=[(-19,-2),(-20,4),(-23,15),(-12,9),(-6,10),(-4,12),(-1,10),
         (3,12),(6,9),(12,9),(23,15),(20,4),(19,-2),(17,-7),(12,-11),(6,-13),
         (0,-14),(-6,-13),(-12,-11),(-17,-7),(-19,-2)]
    a=capsule_line(points,1.6)
    a+=triangle([(-14,3),(-4,0),(-4,-2.5),(-10,-2.2),(-13,-.5)])
    a+=triangle([(14,3),(4,0),(4,-2.5),(10,-2.2),(13,-.5)])
    a+=capsule_line([(-12,-4),(-9,-6),(-5,-7.2),(0,-7.8),(5,-7.2),(9,-6),(12,-4)],1.65)
    a+=capsule_line([(-4.5,-7),(-4.5,-5.45)],1.45)
    a+=capsule_line([(4.5,-7),(4.5,-5.45)],1.45)
    return a.translate((0,-42))
def shape_mats(a,b,t):
    return {"left":(0,-1,a,a+t,1,-b-t,b+t), "right":(0,1,a,a+t,1,-b-t,b+t),
            "top":(1,1,b,b+t,0,-a,a), "bottom":(1,-1,b,b+t,0,-a,a)}
def fit_focus(mask, scale, led, lip, a,b):
    yy,xx=np.nonzero(mask)
    rx = int(round(a*led/(led-lip)/scale)); ry = int(round(b*led/(led-lip)/scale))
    c=cv2.boxFilter(mask.astype(np.float32),-1,(2*rx+1,2*ry+1),normalize=False,borderType=cv2.BORDER_CONSTANT)
    area=(2*rx+1)*(2*ry+1)
    best=None
    for y in np.linspace(yy.min()+40,yy.max()-40,45).astype(int):
        for x in np.linspace(xx.min()+40,xx.max()-40,45).astype(int):
            if not mask[y,x] or c[y,x]<area*.95:
                continue
            priority=(area-c[y,x])*.025 + ((x-187)**2+(y-259)**2)*.003
            if best is None or priority<best[0]:best=(priority,x,y)
    if best is None: raise ValueError('No focus covers the shadow from the opaque drawer')
    return best[1],best[2]
def project(mask, m, s, fx, fy, L,out,lip,shell_outer):
    kw=dict(L=L,half=473.,N=1000,fill_box=False)
    target=S.mask_on_grid(mask,s,fx,fy,**kw)
    shade=S.shadow(m,**kw)
    X,Y=S.grid(kw["half"],kw["N"])
    k=L/(L-lip)
    forced=(abs(X)<=shell_outer[0]*k)&(abs(Y)<=shell_outer[1]*k)
    def save(f,x):S.save_preview(x,out/f)
    save('V2 - sombra real simulada.png',shade)
    stats=dict(full_iou=S.iou(shade,target),occlusion_projection_mm=[float(2*v*k) for v in shell_outer],
               unavoidable_outside_target_fraction=float((forced&~target).sum()/target.sum()),
               usable_target_fraction=float((target&~forced).sum()/target.sum()))
    Z=[target,shade,forced]; titles=['Silueta objetivo','Sombra del ensamble V2','Zona ocupada por el cajón']
    im=Image.new('RGB',(1440,680),'#ede8f2'); d=ImageDraw.Draw(im)
    font=lambda size,b=False:ImageFont.truetype('C:/Windows/Fonts/segoeui'+('b' if b else '')+'.ttf',size)
    d.text((41,24),'GENGAR  /  SOMBRA V2',fill='#312044',font=font(38,True))
    d.text((41,80),'Trayectoria de la luz a partir de los dos STL. La franja de la horquilla ya no existe.',fill='#514657',font=font(23))
    for i,v in enumerate(Z):
        col=np.zeros(v.shape+(3,),np.uint8);col[:]=[250,248,246];col[v]=[52,38,68]
        if i==1:col[v&~target]=[191,103,61]
        if i==2:col[target]=[187,169,205];col[v]=[97,62,138];col[v&~target]=[191,103,61]
        a=Image.fromarray(col);a.thumbnail((430,430),Image.Resampling.LANCZOS); x=40+i*466
        d.text((x,142),titles[i],fill='#362544',font=font(22,True));im.paste(a,(x,185))
    d.text((41,637),f'Coincidencia: {stats["full_iou"]:.1%}  ·  Naranja: sombra fuera del contorno buscado.',fill='#514657',font=font(22))
    im.save(out/'V2 - comparacion de sombras.png',optimize=True)
    return stats
def export(M,filename):
    assert M.status()==mf.Error.NoError,M.status()
    m=solids.from_manifold(M);m.export(filename)
    m=trimesh.load(filename,force='mesh')
    assert m.is_volume and len(m.split(only_watertight=False))==1, filename
    print(filename.name,np.round(m.bounds,3).tolist(),len(m.faces),round(m.volume,2))
    return m
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--cad',type=Path,required=True);ap.add_argument('--mask',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True);ap.add_argument('--led',type=float,default=87.);ap.add_argument('--height',type=float,default=600.);ap.add_argument('--pitch',type=float,default=.20)
    args=ap.parse_args();out=args.out;out.mkdir(parents=True,exist_ok=True)
    raw=trimesh.load(args.cad,force='mesh')
    bb=raw.bounds
    assert np.allclose(raw.extents,[119.7,149.7,71.],atol=.05),f'Este no es el CAD V2 esperado: {raw.extents}'
    raw.apply_translation(np.r_[-bb.mean(axis=0)[:2],1-bb[0,2]])
    A,B=raw.extents[:2]/2+.15; A,B=round(A,4),round(B,4)
    t=3.; lip=27.7
    # Keep the user's double-open electronics channel, align its original hanging slot, and complete the bore.
    k=raw.section(plane_origin=[0,0,1.3],plane_normal=[0,0,1])
    loops=k.discrete; assert len(loops)==2
    hole=min(loops,key=lambda p: np.ptp(p[:,0])*np.ptp(p[:,1]))[:-1,:2]
    keyhole=mf.Manifold.extrude(triangle(hole),4.).translate((0,0,-1))
    drawer=boolean(raw)
    localSwitch=(15.2,10.2)
    xc=A; yc=-44.; zc=13.2
    drawer-=box((57.5,yc-localSwitch[0]/2,zc-localSwitch[1]/2),(A+.3,yc+localSwitch[0]/2,zc+localSwitch[1]/2))
    drawer-=mf.Manifold.cylinder(53.,4.32,4.32,128).translate((0,0,21.))
    drawer-=mf.Manifold.extrude(motif(),1).translate((0,0,27.5-.50))
    drawerMesh=export(drawer,out/'02 - Cajon V2 con pilar hueco y motivo.stl')
    assert not drawerMesh.ray.intersects_any(np.array([[0.,0.,24.],[2.5,2.5,24.]]),np.array([[0.,0.,1.],[0.,0.,1.]])).any()
    # Enlarge only enough to seat the as-built Fusion V2 with 0.3 mm TOTAL clearance per axis.
    X,Y=A+t,B+t
    plate=box((-X,-Y,0),(X,Y,1))-keyhole
    skirt=box((-X,-Y,.97),(X,Y,lip+.06))-box((-A,-B,.91),(A,B,lip+.12))
    shell=plate+skirt
    shell-=box((A-.2,yc-11.,zc-7.4),(X+.4,yc+11.,zc+7.4))
    mask=Gen.load_mask(args.mask); yy,xx=np.nonzero(mask); scale=args.height/(yy.max()-yy.min()+1)
    fx,fy=fit_focus(mask,scale,args.led,lip,X,Y)
    print('OPTICAL PARAMETERS',fx,fy,args.led,lip,scale)
    pad=600; sd=Gen.signed_distance(np.pad(mask,pad))
    for name, p in shape_mats(A,B,t).items():
        vol,grid=Gen._wall_volume(p,sd,args.led,scale,fx+pad,fy+pad,args.pitch,lip-.12,args.led-4.,.5)
        m,info=Gen._postprocess(Gen._to_mesh(vol,grid,args.pitch),400,120000,Gen._plate_box(p,lip-.12,args.led-4.))
        assert m is not None, (name,info)
        assert m.is_volume,(name,info)
        shell+=boolean(m)
        print(name,info)
    shellMesh=export(shell,out/'01 - Paredes V2 y placa para colgar.stl')
    ml=boolean(shellMesh)
    interference=(drawer^ml).volume();print('COLLISION final',interference)
    assert abs(interference)<.02
    offsets={}
    for axis,delta in [(0,-.12),(0,.12),(1,-.12),(1,.12)]:
        step=[0.,0.,0.];step[axis]=delta
        v=(drawer.translate(step)^ml).volume();offsets[str(step)]=v
        assert abs(v)<.02,(step,v)
    for dz in (6,15,26,42,55,80):
        v=(drawer.translate((0,0,dz))^ml).volume()
        assert abs(v)<.02,(dz,v)
    stats=project(mask,[shellMesh,drawerMesh],scale,fx,fy,args.led,out,lip,(X,Y))
    stats.update(led_mm=args.led,standoff_mm=args.led-raw.bounds[1,2], lip_mm=lip,cavity_mm=[2*A,2*B],
        front_focus_px=[int(fx),int(fy)],drawer_mm=np.round(raw.extents,3).tolist(),
        shell_mm=np.round(shellMesh.extents,3).tolist(),switch_opening_mm=list(localSwitch),
        outer_switch_window_mm=[22.,14.8], booth_depth_mm=25., switch_center_yz_mm=[yc,zc],
        union_has_overlap_mm3=interference,keyhole_mm=np.ptp(hole,axis=0).tolist(),float_cases=offsets)
    (out/'V2 - medidas y verificacion.json').write_text(json.dumps(stats,indent=2),encoding='utf8')
    print(stats)
if __name__=='__main__': main()

