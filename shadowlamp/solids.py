"""Operaciones sólidas exactas (manifold3d) compartidas por el generador, la base y el ensamblado.

Las mallas de marching cubes son aproximaciones: sus caras "planas" caen sobre nodos de la grilla y salen con
chaflanes de hasta una celda. Para tener aristas rectas y caras exactas se genera el campo SIN recortar, con la pieza
ampliada unos milímetros, y se recorta después con el sólido exacto (caja o anillo) mediante una booleana.
"""
import numpy as np
import trimesh


def to_manifold(mesh):
    """trimesh -> Manifold. Lanza manifold3d.ManifoldError si la malla no es un sólido cerrado válido."""
    import manifold3d as mf
    return mf.Manifold(mf.Mesh(vert_properties=np.asarray(mesh.vertices, np.float32),
                               tri_verts=np.asarray(mesh.faces, np.uint32)))


def from_manifold(M):
    r = M.to_mesh()
    return trimesh.Trimesh(np.asarray(r.vert_properties)[:, :3], np.asarray(r.tri_verts), process=True)


def box(lo, hi):
    import manifold3d as mf
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    return mf.Manifold.cube(tuple(hi - lo), center=False).translate(tuple(lo))


def annulus(r_in, r_out, z0, z1, segments=1440):
    """Anillo r_in <= r <= r_out entre z0 y z1. `segments` caras por circunferencia (error radial < r*(1-cos(pi/n)))."""
    import manifold3d as mf
    outer = mf.Manifold.cylinder(z1 - z0, r_out, r_out, segments).translate((0, 0, z0))
    if r_in <= 0:
        return outer
    inner = mf.Manifold.cylinder(z1 - z0 + 2, r_in, r_in, segments).translate((0, 0, z0 - 1))
    return outer - inner


def clip(mesh, solid):
    """Intersección exacta de `mesh` con un Manifold `solid`. Devuelve (malla, estado):
    "ok" (recortada), "empty" (la intersección es vacía: no hay nada dentro del sólido; malla None) o
    "invalid" (la malla de entrada no es un sólido válido: se devuelve sin tocar)."""
    import manifold3d as mf
    try:
        out = to_manifold(mesh) ^ solid
    except mf.ManifoldError:
        return mesh, "invalid"
    if out.is_empty():
        return None, "empty"
    return from_manifold(out), "ok"
