"""Base de la lámpara: placa de 1 mm + poste de Ø20 con hueco roscado (M10) donde se enrosca el soporte del LED.

El poste y el contorno del agujero del cable salen de la base original (`tools/extraer_base.py`); la placa se genera
a la medida de la lámpara (caja de 4 paredes o anillo, con el espesor de pared elegido), así que sirve para cualquier
espesor. Con la caja de 3 mm reproduce el STL original (ver tests).

Sistema de coordenadas: el eje del poste es el eje del LED (x = y = 0) y la cara inferior de la placa queda en
`z` (por defecto `Z_BASE`, el mismo plano donde arrancan las paredes, o sea el plano de apoyo en la pared).
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import trimesh

from . import geometry as G
from . import solids

ASSETS = Path(__file__).resolve().parent / "assets"
PLATE_T = 1.0                 # mm, espesor de la placa
POST_TOP = 45.0               # mm sobre la cara inferior de la placa (arriba está el hueco roscado); altura por defecto
MIN_TOWER, MAX_TOWER = 14.0, 280.0
STRETCH_Z = 20.0              # corte en el tramo liso del poste: lo de arriba (la rosca) se desplaza al cambiar la altura
POST_FOOT_R = 14.1            # mm, radio del acuerdo en el pie del poste
SLOT_CLEARANCE = 2.0          # mm mínimos entre el agujero del cable y el pie del poste


@lru_cache(maxsize=1)
def _post():
    return trimesh.load(ASSETS / "base_poste.stl", force="mesh")


@lru_cache(maxsize=1)
def _slot():
    d = json.loads((ASSETS / "base_ranura.json").read_text())
    c = np.asarray(d["contorno"], float)
    if (c[:, 0] * np.roll(c[:, 1], -1) - np.roll(c[:, 0], -1) * c[:, 1]).sum() < 0:    # que sea antihoraria
        c = c[::-1]
    return c, np.asarray(d["centro"], float), float(d["largo"])


def _tower(height):
    """El poste original estirado o acortado para que termine a `height` mm, sin deformar el pie ni la rosca."""
    m = _post().copy()
    v = m.vertices.copy()
    v[v[:, 2] > STRETCH_Z, 2] += height - POST_TOP
    m.vertices = v
    return m


def slot_center(shape="box", radius=None):
    """Centro del agujero del cable en el plano de la placa, o None si no cabe (anillo muy chico).
    Conserva la distancia original entre el agujero y la cara interior de la pared (lado +y)."""
    _, centro, largo = _slot()
    if shape != "circle":
        return float(centro[0]), float(centro[1])
    gap = G.INNER_HALF_Y - float(centro[1])
    y = float(radius) - gap
    if y - largo / 2 < POST_FOOT_R + SLOT_CLEARANCE:
        return None
    return float(centro[0]), y


def build_base(shape="box", radius=None, thickness=G.DEFAULT_THICKNESS, z=G.Z_BASE, segments=1440, tower_height=POST_TOP):
    """Base como malla trimesh cerrada. Devuelve (malla, info)."""
    import manifold3d as mf
    shape, radius, thickness = G.resolve_lamp(shape, radius, thickness)
    if not MIN_TOWER <= tower_height <= MAX_TOWER:
        raise ValueError(f"la altura de la torre debe estar entre {MIN_TOWER:g} y {MAX_TOWER:g} mm")
    if shape == "circle":
        plate = mf.Manifold.cylinder(PLATE_T, radius + thickness, radius + thickness, segments)
    else:
        a, b = G.INNER_HALF_X + thickness, G.INNER_HALF_Y + thickness
        plate = solids.box((-a, -b, 0), (a, b, PLATE_T))
    ctr = slot_center(shape, radius)
    if ctr is not None:
        contour, _, _ = _slot()
        cs = mf.CrossSection([contour + np.asarray(ctr)])
        plate = plate - mf.Manifold.extrude(cs, PLATE_T + 2).translate((0, 0, -1))
    body = plate + solids.to_manifold(_tower(tower_height))
    mesh = solids.from_manifold(body)
    mesh.apply_translation([0, 0, z])
    return mesh, dict(cable_slot=ctr is not None, slot_center=ctr, plate=PLATE_T, post_top=z + tower_height,
                      watertight=bool(mesh.is_watertight), faces=len(mesh.faces))
