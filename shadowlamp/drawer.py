"""Montar las paredes encima de un cajón ya diseñado (pilas y electrónica), sin modificarlo.

El cajón apoya en la pared, tiene la misma huella que la caja de 3 mm (120 x 150) y trae su propio poste. Las paredes
arrancan en su cara superior. Alturas en mm desde la pared.
"""
from pathlib import Path
from typing import NamedTuple

import numpy as np
import trimesh

from . import geometry as G
from . import solids

ASSETS = Path(__file__).resolve().parent / "assets"
BUNDLED = ASSETS / "cajon.stl"           # el cajón del proyecto, tal como se exportó (Cuerpo.stl)

THICKNESS = G.REFERENCE_THICKNESS        # con 3 mm las paredes quedan al ras del cajón
FIT_TOL = 1.0                            # mm que la huella del cajón puede diferir de la de las paredes


class Drawer(NamedTuple):
    path: str
    mesh: trimesh.Trimesh                # centrado en x, y; apoyado en z = 0
    top: float                           # cara superior, donde apoyan las paredes
    half_x: float
    half_y: float
    post_top: float


def load(path=BUNDLED):
    """Lee el STL (por defecto el cajón incluido) y lo mide. Solo lo traslada: la geometría no se toca."""
    if not Path(path).is_file():
        raise FileNotFoundError(f"no existe el cajón: {path}")
    m = trimesh.load(str(path), force="mesh")
    lo, hi = m.bounds
    m.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    half_x, half_y, post_top = m.extents[0] / 2, m.extents[1] / 2, float(m.bounds[1][2])
    want_x, want_y = G.INNER_HALF_X + THICKNESS, G.INNER_HALF_Y + THICKNESS
    if abs(half_x - want_x) > FIT_TOL or abs(half_y - want_y) > FIT_TOL:
        raise ValueError(f"el cajón mide {2 * half_x:.1f} x {2 * half_y:.1f} mm y las paredes van sobre una huella de "
                         f"{2 * want_x:g} x {2 * want_y:g} mm")
    # cara superior: la superficie horizontal más alta que ocupa al menos media huella
    up = m.face_normals[:, 2] > 0.999
    z = np.round(m.triangles_center[up, 2], 2)
    levels, index = np.unique(z, return_inverse=True)
    area = np.bincount(index, weights=m.area_faces[up])
    big = levels[area >= 0.5 * 4 * half_x * half_y]
    if not len(big):
        raise ValueError("no encontré una cara superior plana en el cajón donde apoyar las paredes")
    top = float(big.max())
    v = m.vertices[m.vertices[:, 2] > top + 0.05]
    if len(v) and (np.abs(v[:, 0]).max() >= G.INNER_HALF_X or np.abs(v[:, 1]).max() >= G.INNER_HALF_Y):
        raise ValueError("el cajón tiene partes por encima de su cara superior que chocarían con las paredes")
    return Drawer(str(path), m, top, float(half_x), float(half_y), post_top)


def solid_height(d, emitter):
    """Altura hasta la que la cara interior de la pared queda maciza. Es algo mayor que la del cajón: su borde
    exterior (a `half`) tapa también los rayos que saldrían justo por encima de la cara interior."""
    return max(emitter - (emitter - d.top) * inner / max(half, inner)
               for inner, half in ((G.INNER_HALF_X, d.half_x), (G.INNER_HALF_Y, d.half_y)))
