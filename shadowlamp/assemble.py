"""Ensamblado de la caja: une las 4 paredes en un solo sólido y separa las piezas que no se pueden imprimir.

Las paredes se generan ya en coordenadas de la caja (laterales en x = ±57..60, superior/inferior en y = ±72..75,
todas apoyadas en z = Z_BASE), así que ensamblar es una unión booleana de caras que se tocan en las esquinas.
"""
import numpy as np
import trimesh
from scipy.spatial import cKDTree

from . import solids
from .geometry import Z_BASE

GROUND_TOL = 0.3  # mm: un cuerpo "apoya" si su punto más bajo está a menos de esto de la base


_to_manifold = solids.to_manifold


def fuse(meshes):
    """Unión booleana de las mallas. Devuelve (malla, metodo). Sin manifold3d: simple concatenación."""
    meshes = list(meshes)
    try:
        U = _to_manifold(meshes[0])
        for m in meshes[1:]:
            U = U + _to_manifold(m)
        r = U.to_mesh()
        out = trimesh.Trimesh(np.asarray(r.vert_properties)[:, :3], np.asarray(r.tri_verts), process=True)
        return out, "unión booleana"
    except ImportError:
        return trimesh.util.concatenate(meshes), "concatenación (instalá manifold3d para fusionar)"


def attach_base(box, base):
    """Une la base (ver base.py) a la caja o al anillo ya ensamblado, en un solo sólido. Devuelve (malla, metodo).
    La base apoya en el mismo plano z = Z_BASE donde arrancan las paredes, así que la unión es por caras coplanares."""
    return fuse([box, base])


def split_bodies(mesh):
    return mesh.split(only_watertight=False)


def is_grounded(body, z_base=Z_BASE):
    return body.bounds[0][2] <= z_base + GROUND_TOL


def assemble(walls, z_base=Z_BASE, prune=True):
    """walls: {nombre: malla}. Devuelve dict con:
      box        malla fusionada (solo cuerpos apoyados si prune)
      floating   lista de mallas sueltas que quedaron fuera de la caja (no apoyan ni se unen a nada)
      walls      {nombre: malla} sin las piezas flotantes
      method, bodies (cuerpos de la caja), volume
    Una pieza es flotante si el cuerpo fusionado que la contiene no toca la base."""
    walls = {n: m for n, m in walls.items() if m is not None}      # paredes sin material (nada que proyectar)
    if not walls:
        raise ValueError("ninguna pared tiene material: la silueta no cae sobre la lámpara")
    names = list(walls)
    fused, method = fuse([walls[n] for n in names])
    comps = split_bodies(fused)
    grounded = [is_grounded(c, z_base) for c in comps]
    floating = [c for c, g in zip(comps, grounded) if not g]
    kept = [c for c, g in zip(comps, grounded) if g]
    ungrounded = not kept                                   # nada apoya en la base (p. ej. LED fuera de la figura)
    if ungrounded:
        kept, floating = list(comps), []

    # etiqueta de cada vértice de la caja fusionada -> componente
    pts, lab = [], []
    for i, c in enumerate(comps):
        pts.append(c.vertices)
        lab.append(np.full(len(c.vertices), i))
    tree, lab = cKDTree(np.vstack(pts)), np.concatenate(lab)

    out_walls = {}
    for n in names:
        bodies = split_bodies(walls[n])
        keep = []
        for b in bodies:
            _, idx = tree.query(b.vertices[:: max(1, len(b.vertices) // 50)])
            comp = np.bincount(lab[idx]).argmax()
            if grounded[comp] or not prune or ungrounded:
                keep.append(b)
        out_walls[n] = trimesh.util.concatenate(keep) if keep else walls[n].copy()
    box = trimesh.util.concatenate(kept) if (prune and kept) else fused
    return dict(box=box, floating=floating if prune else [], walls=out_walls, method=method, ungrounded=ungrounded,
                bodies=len(kept) if prune else len(comps), volume=float(abs(box.volume)))
