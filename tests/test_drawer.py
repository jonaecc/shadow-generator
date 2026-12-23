"""Paredes montadas sobre un cajón existente (cajón sintético: bloque de 119,7 x 149,7 x 27 con poste)."""
import numpy as np
import pytest
import trimesh

from shadowlamp import drawer as D
from shadowlamp import geometry as G
from shadowlamp import pipeline as PL
from shadowlamp import solids


def walls_volume(folder):
    return trimesh.load(folder / "Caja ensamblada.STL").volume


@pytest.fixture(scope="module")
def stl(tmp_path_factory):
    body = solids.box((0, 0, 5), (119.7, 149.7, 32))                    # corrido a propósito: load lo recoloca
    body += solids.box((50, 65, 31.9), (70, 85, 76))
    path = tmp_path_factory.mktemp("cajon") / "cajon.stl"
    solids.from_manifold(body).export(path)
    return path


def test_drawer_is_measured(stl):
    d = D.load(stl)
    assert d.top == pytest.approx(27) and d.post_top == pytest.approx(71)
    assert d.mesh.bounds[0][2] == pytest.approx(0) and np.allclose(d.mesh.bounds[:, :2].mean(axis=0), 0, atol=1e-6)
    assert d.top < D.solid_height(d, 85.5) < d.top + 3.5


def test_walls_stand_on_the_drawer(stl, tmp_path):
    yy, xx = np.mgrid[0:600, 0:600]
    mask = (np.hypot(xx - 300, yy - 300) <= 250).astype(np.uint8)
    d = D.load(stl)
    P = PL.plan(mask, G.model_z(85.5), mm_per_px_wall=1.0, focal=(300, 300), drawer=d)
    assert P["thickness"] == 3 and P["tower_height"] == pytest.approx(71)
    res = PL.build(mask, P, tmp_path, resolution=0.5, faces=None, preview=False, log=lambda m: None)
    full_name = "Caja ensamblada con cajon.STL"
    assert full_name in res["files"] and "Base.STL" not in res["files"]
    assert res["complete"]["bodies"] == 1 and res["complete"]["watertight"]
    full = trimesh.load(tmp_path / full_name)
    assert full.bounds[0][2] == pytest.approx(0, abs=1e-3) and full.volume > walls_volume(tmp_path)
    walls = trimesh.load(tmp_path / "Caja ensamblada.STL")
    assert walls.bounds[0][2] == pytest.approx(d.top, abs=1e-3) and res["box"]["bodies"] == 1
    assert np.allclose(walls.extents[:2], (120, 150), atol=1e-2)
    overlap = solids.to_manifold(walls) ^ solids.to_manifold(d.mesh)
    assert abs(overlap.volume()) < 0.5


def test_bundled_drawer():
    d = D.load()
    assert d.top == pytest.approx(27, abs=0.01) and d.post_top == pytest.approx(71, abs=0.01)
    assert d.mesh.is_watertight and np.allclose(d.mesh.extents, (119.7, 149.9, 71), atol=0.05)


def test_drawer_rejects_conflicting_options(stl):
    m = np.ones((100, 100), np.uint8)
    for bad in (dict(base_height=20), dict(tower_height=50), dict(shape="circle")):
        with pytest.raises(ValueError):
            PL.plan(m, 95.5, mm_per_px_wall=1.0, focal=(50, 50), drawer=D.load(stl), **bad)
