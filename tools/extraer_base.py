"""Extrae de un STL de base (placa + poste roscado) los dos recursos que usa shadowlamp/base.py:

  shadowlamp/assets/base_poste.stl    el poste de Ø20 con su acuerdo y la rosca (más 0,5 mm de placa para solapar)
  shadowlamp/assets/base_ranura.json  contorno del agujero del cable, centrado en (0, 0)

Uso:  python tools/extraer_base.py base.stl [--centro X Y]
`--centro` es la posición del eje del poste en el STL (por defecto el centro de la huella). Necesita shapely (solo aquí).
"""
import argparse, json
from pathlib import Path

import numpy as np
import trimesh
import manifold3d as mf

OUT = Path(__file__).resolve().parent.parent / "shadowlamp" / "assets"
R_POSTE = 15.0         # radio que contiene poste + acuerdo (el pie llega a r = 14,1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stl")
    ap.add_argument("--centro", type=float, nargs=2, default=None)
    a = ap.parse_args()
    m = trimesh.load(a.stl, force="mesh")
    c = np.array(a.centro if a.centro else (m.bounds[0][:2] + m.bounds[1][:2]) / 2)
    m.apply_translation([-c[0], -c[1], 0])
    print("huella tras centrar:", np.round(m.bounds, 3).tolist())

    # poste: intersección con un cilindro, desde z = 0,5 (queda dentro de la placa de 1 mm)
    top = float(m.bounds[1][2])
    mm = mf.Manifold(mf.Mesh(vert_properties=np.asarray(m.vertices, np.float32), tri_verts=np.asarray(m.faces, np.uint32)))
    cyl = mf.Manifold.cylinder(top + 1 - 0.5, R_POSTE, R_POSTE, 256).translate((0, 0, 0.5))
    r = (mm ^ cyl).to_mesh()
    poste = trimesh.Trimesh(np.asarray(r.vert_properties)[:, :3], np.asarray(r.tri_verts), process=True)
    OUT.mkdir(parents=True, exist_ok=True)
    poste.export(OUT / "base_poste.stl")
    print("poste:", len(poste.faces), "caras, z", np.round(poste.bounds[:, 2], 2).tolist(), "cerrado:", poste.is_watertight)

    # agujero del cable: el único hueco interior de la placa a z = 0,5
    sec = m.section(plane_origin=[0, 0, 0.5], plane_normal=[0, 0, 1])
    p2, T = sec.to_2D()
    holes = [i for p in p2.polygons_full for i in p.interiors]
    xy = np.array(holes[0].coords)[:-1]
    w = (np.c_[xy, np.zeros(len(xy)), np.ones(len(xy))] @ T.T)[:, :2]
    ctr = (w.min(0) + w.max(0)) / 2
    json.dump(dict(centro=[round(float(ctr[0]), 3), round(float(ctr[1]), 3)],
                   ancho=round(float(np.ptp(w[:, 0])), 3), largo=round(float(np.ptp(w[:, 1])), 3),
                   contorno=np.round(w - ctr, 3).tolist()), open(OUT / "base_ranura.json", "w"))
    print("agujero del cable: centro", np.round(ctr, 2).tolist(), "tamaño", round(float(np.ptp(w[:, 0])), 2), "x", round(float(np.ptp(w[:, 1])), 2),
          "| vértices", len(w))


if __name__ == "__main__":
    main()
