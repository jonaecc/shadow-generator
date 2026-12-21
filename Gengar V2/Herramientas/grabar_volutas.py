"""Graba el marco y las volutas en la cara del cajón V2 sin cambiar el encastre."""
from pathlib import Path
import hashlib, json, shutil
import numpy as np
import manifold3d as mf
import trimesh
from shadowlamp.solids import to_manifold,from_manifold
p=Path.cwd()
out=p/'Motivos grabados';out.mkdir(exist_ok=True)
name='01 - Paredes V2 y placa para colgar.stl'
src='02 - Cajon V2 con pilar hueco y motivo.stl'
dst='02 - Cajon V2 con Gengar, volutas y marco.stl'
def cubic(seg):
    a,b,c,d=np.asarray(seg,dtype=float)
    q=np.linspace(0,1,36,endpoint=False)[:,None]
    return ((1-q)**3*a + 3*(1-q)**2*q*b + 3*(1-q)*q**2*c + q**3*d)
def stroke(path,width):
    points=np.vstack([cubic(seg) for seg in path])
    if np.linalg.norm(points[0]-points[-1])<1e-7:points=points[:-1]
    if np.sum(points[:,0]*np.roll(points[:,1],-1)-points[:,1]*np.roll(points[:,0],-1))<0: points=points[::-1]
    geom=mf.CrossSection([points])
    ring=geom.offset(width/2,mf.JoinType.Round,2.,24)-geom.offset(-width/2,mf.JoinType.Round,2.,24)
    assert ring.area()>0
    return ring
pattern=[
    [((-43,43),(-51,56),(-34,63),(-25,51)),((-25,51),(-38,54),(-34,44),(-22,45)),((-22,45),(-17,46),(-12,50),(-5,45)),((-5,45),(-22,43),(-30,31),(-43,43))],
    [((47,39),(45,54),(31,59),(25,51)),((25,51),(35,52),(35,43),(24,40)),((24,40),(18,40),(13,40),(8,35)),((8,35),(25,28),(43,28),(47,39))],
    [((-45,-10),(-51,1),(-40,5),(-35,-3)),((-35,-3),(-44,1),(-40,-10),(-32,-9)),((-32,-9),(-28,-8),(-24,-9),(-21,-13)),((-21,-13),(-34,-10),(-38,-19),(-45,-10))],
    [((45,-16),(51,-5),(38,-3),(34,-9)),((34,-9),(41,-8),(39,-15),(29,-16)),((29,-16),(26,-16),(24,-18),(22,-21)),((22,-21),(33,-20),(41,-24),(45,-16))],
    [((-46,-55),(-50,-47),(-40,-43),(-34,-49)),((-34,-49),(-44,-46),(-44,-56),(-35,-57)),((-35,-57),(-29,-58),(-24,-57),(-21,-60)),((-21,-60),(-33,-61),(-43,-62),(-46,-55))],
    [((46,-55),(50,-47),(40,-43),(34,-49)),((34,-49),(44,-46),(44,-56),(35,-57)),((35,-57),(29,-58),(24,-57),(21,-60)),((21,-60),(33,-61),(43,-62),(46,-55))]
]
def straight(a,b):return (a,tuple((2*x+y)/3 for x,y in zip(a,b)),tuple((x+2*y)/3 for x,y in zip(a,b)),b)
def border(x,y,r):
    t=.55228475;k=r*t
    return [straight((-x+r,y),(x-r,y)),((x-r,y),(x-r+k,y),(x,y-r+k),(x,y-r)),
    straight((x,y-r),(x,-y+r)),((x,-y+r),(x,-y+r-k),(x-r+k,-y),(x-r,-y)),
    straight((x-r,-y),(-x+r,-y)),((-x+r,-y),(-x+r-k,-y),(-x,-y+r-k),(-x,-y+r)),
    straight((-x,-y+r),(-x,y-r)),((-x,y-r),(-x,y-r+k),(-x+r-k,y),(-x+r,y))]
# The 2 mm face at z=28 mm is carved to z=27.4 mm, leaving 1.4 mm beneath the new graphics.
sections=[stroke(curve,1.6) for curve in pattern]
sections.extend([stroke(border(53,67,8),1.55),stroke(border(50.7,64.7,6),1.4)])
cross=sections[0]
for s in sections[1:]:cross+=s
cutter=mf.Manifold.extrude(cross,1.15).translate((0,0,27.4))
a=trimesh.load(p/src,force='mesh'); cad=to_manifold(a)
removed=cad^cutter; vol=removed.volume()
assert vol>100,list(removed.bounding_box())
assert removed.bounding_box()[2]>=27.3999 and removed.bounding_box()[-1]<=28.0001
gain=cad-cutter
m=from_manifold(gain);m.export(out/dst)
m=trimesh.load(out/dst,force='mesh')
assert m.is_volume and len(m.split(only_watertight=False))==1
assert np.allclose(m.bounds,a.bounds,atol=1e-4)
assert abs((a.volume-m.volume)-vol)<.01
assert not m.ray.intersects_any([[0,0,24],[2.5,2.5,24]],[[0,0,1],[0,0,1]]).any()
case=trimesh.load(p/name,force='mesh')
assert abs((to_manifold(m)^to_manifold(case)).volume())<.02
shutil.copy2(p/name,out/name)
h=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
assert h(p/name)==h(out/name)
details=dict(cajon_volumen_retocado_mm3=vol,decoracion_area_mm2=cross.area(),
    cajon_cerrado=bool(m.is_volume),cuerpos=1,volutas=len(pattern),marco_lineas=2,
    profundidad_mm=.6,pared_restante_nominal_mm=1.4,espesores_trazo_mm=[1.4,1.55,1.6],medidas_cajon_mm=np.round(m.extents,3).tolist(),
    sha256_carcasa=h(out/name),sha256_cajon=h(out/dst))
(out/'Verificacion motivos.json').write_text(json.dumps(details,indent=2),encoding='utf8')
print(details)


