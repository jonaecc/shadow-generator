"""Compara dos juegos de paredes midiendo, en un corte a mitad de espesor, qué celdas (posición, altura) son sólidas."""
import numpy as np
import trimesh

from .geometry import PLATES


def thickness_map(mesh, name, du=0.5, dz=0.5, zr=(35.0, 84.0)):
    """Espesor sólido atravesado por rayos a lo largo de la profundidad de la lámina, en una grilla (u, z)."""
    ax, sg, d0, d1, lat, u0, u1 = PLATES[name]
    us = np.arange(u0 + 0.5, u1 - 0.5, du)
    zs = np.arange(zr[0], zr[1], dz)
    U, Z = np.meshgrid(us, zs, indexing="ij")
    o = np.zeros((U.size, 3))
    o[:, ax] = sg * (d0 - 3)
    o[:, lat] = U.ravel()
    o[:, 2] = Z.ravel()
    dirs = np.zeros_like(o)
    dirs[:, ax] = sg
    loc, ir, _ = mesh.ray.intersects_location(o, dirs, multiple_hits=True)
    dist = np.abs(loc[:, ax] - o[ir, ax])
    order = np.lexsort((dist, ir))
    ir, dist = ir[order], dist[order]
    cnt = np.bincount(ir, minlength=U.size)
    starts = np.r_[0, np.cumsum(cnt)[:-1]]
    rank = np.arange(len(ir)) - starts[ir]
    thick = np.bincount(ir, weights=np.where(rank % 2 == 1, dist, -dist), minlength=U.size)
    valid = cnt % 2 == 0
    return us, zs, np.where(valid, thick, 0.0).reshape(U.shape), valid.reshape(U.shape)


def compare_wall(gen, ref, name):
    """Devuelve (métricas, (us, zs, ocup_gen, ocup_ref))."""
    us, zs, tg, vg = thickness_map(gen, name)
    _, _, tr, vr = thickness_map(ref, name)
    ok = vg & vr
    og, orf = (tg > 0.05) & ok, (tr > 0.05) & ok
    both = og & orf
    m = dict(wall=name,
             iou=float(both.sum() / max((og | orf).sum(), 1)),
             only_ref=float((orf & ~og).sum() / max(orf.sum(), 1)),
             only_gen=float((og & ~orf).sum() / max(og.sum(), 1)),
             d_thickness_mm=float(np.abs(tg[both] - tr[both]).mean()) if both.any() else float("nan"),
             valid_rays_gen=float(vg.mean()), valid_rays_ref=float(vr.mean()))
    return m, (us, zs, og, orf)
