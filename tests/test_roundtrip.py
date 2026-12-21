"""Pruebas con una silueta sintética (no depende de ningún modelo de terceros)."""
import numpy as np
import pytest

from shadowlamp import geometry as G
from shadowlamp.generate import generate, find_focal, required_heights, load_mask
from shadowlamp import simulate as S

L = 95.5
S_FLOOR = 2.2            # mm/px en el plano z = 0
SIZE = 420


def star_mask(size=SIZE, r0=0.55, k=0.30, lobes=7):
    yy, xx = np.mgrid[0:size, 0:size]
    dx, dy = xx - size / 2, size / 2 - yy
    th = np.arctan2(dy, dx)
    r = np.hypot(dx, dy) / (size / 2)
    return (r <= r0 * (1 + k * np.cos(lobes * th))).astype(np.uint8)


@pytest.fixture(scope="module")
def walls():
    return generate(star_mask(), L, S_FLOOR, SIZE / 2, SIZE / 2, h=0.5, target_faces=None,
                    thickness=G.REFERENCE_THICKNESS)


def test_scale_conversion_roundtrip():
    s = 1.45
    assert G.to_wall_scale(G.to_floor_scale(s, L), L) == pytest.approx(s)
    assert G.to_floor_scale(s, L) > s            # el plano z = 0 queda más lejos del LED


def test_corner_angle_matches_reference_box():
    assert G.corner_angle_deg() == pytest.approx(51.6, abs=0.1)


def test_focal_is_found_at_center():
    fx, fy, score = find_focal(star_mask(), grid=11)
    # el núcleo de una figura estrellada es una región, no un punto: basta con que caiga dentro y sea válido
    assert abs(fx - SIZE / 2) < 60 and abs(fy - SIZE / 2) < 60
    assert score > 0.9      # el puntaje es una heurística: el escalonado de los píxeles puede partir un rayo en dos tramos


def test_required_heights_within_box():
    h, _ = required_heights(star_mask(), L, S_FLOOR, SIZE / 2, SIZE / 2)
    assert np.isfinite(h).any() and h[np.isfinite(h)].max() < G.Z_MAX


def test_walls_are_clean_solids(walls):
    assert set(walls) == set(G.PLATES)
    for name, (mesh, info) in walls.items():
        assert info["open_edges"] == 0 and info["non_manifold"] == 0, name
        assert mesh.volume > 1000, name


def test_projected_shadow_matches_silhouette(walls):
    half, N = 600.0, 500
    sh = S.shadow({n: m for n, (m, _) in walls.items()}, L, half=half, N=N)
    tgt = S.mask_on_grid(star_mask(), S_FLOOR, SIZE / 2, SIZE / 2, half=half, N=N, L=L)
    assert S.iou(sh, tgt) > 0.90


def test_load_mask_reads_png(tmp_path):
    import cv2
    p = tmp_path / "s.png"
    cv2.imwrite(str(p), (1 - star_mask()) * 255)
    m = load_mask(p)
    assert m.sum() == pytest.approx(star_mask().sum(), rel=0.01)


def test_assemble_box_single_body_and_same_shadow(walls):
    from shadowlamp.assemble import assemble
    meshes = {n: m for n, (m, _) in walls.items()}
    R = assemble(meshes)
    assert R["box"].is_watertight
    assert R["bodies"] == 1
    assert not R["floating"]
    # la caja fusionada proyecta lo mismo que las 4 paredes sueltas
    a = S.shadow(list(meshes.values()), L, half=500, N=300)
    b = S.shadow([R["box"]], L, half=500, N=300)
    assert S.iou(a, b) > 0.995
    assert R["volume"] == pytest.approx(sum(abs(m.volume) for m in meshes.values()), rel=1e-3)


def test_transform_rotate_flip_preserves_shape_and_maps_points():
    from shadowlamp.transform import transform, map_point, unmap_point
    m = np.zeros((100, 200), np.uint8)
    m[40:60, 150:190] = 1
    for ang, flip in ((0, False), (90, False), (0, True), (45, True), (-30, False)):
        t, M = transform(m, ang, flip)
        assert abs(int(t.sum()) - int(m.sum())) / m.sum() < 0.05
        x, y = map_point(M, (170, 50))
        assert t[int(round(y)), int(round(x))] == 1                      # el punto sigue dentro de la figura
        assert unmap_point(M, (x, y)) == pytest.approx((170, 50), abs=1e-6)
    t, _ = transform(m, 90, False)
    assert t.shape == (200, 100)
    ys, xs = np.nonzero(t)
    assert ys.mean() < 50                                                 # la barra de la derecha pasa a arriba (antihorario)


def test_pipeline_plan_reports_oversize():
    from shadowlamp import pipeline as PL
    P = PL.plan(star_mask(), L, height_cm=40)
    assert P["over"] == 0 and P["need"] < P["zmax"]
    P = PL.plan(star_mask(), L, height_cm=400, max_height=84)             # absurdamente grande: no entra en la caja
    assert P["over"] > 0.01
    assert any(k == "err" for k, _ in PL.warnings(P))


def test_wall_without_silhouette_is_skipped_not_a_crash(tmp_path):
    from shadowlamp import pipeline as PL
    m = np.zeros((200, 300), np.uint8)
    m[70:130, 150:260] = 1                                  # figura solo a la derecha del LED
    P = PL.plan(m, L, height_cm=40, focal=(100.0, 100.0))
    res = PL.build(m, P, tmp_path, resolution=1.0, preview=False)
    assert set(res["empty"]) == {"izquierda", "superior", "inferior"}
    assert (tmp_path / "Pared derecha.STL").exists() and not (tmp_path / "Pared izquierda.STL").exists()
    far = np.zeros((200, 300), np.uint8)
    far[5:20, 5:20] = 1
    P2 = PL.plan(far, L, height_cm=5, focal=(250.0, 190.0))
    with pytest.raises(ValueError, match="ninguna pared"):
        PL.build(far, P2, tmp_path / "x", resolution=1.0, preview=False)


# ----------------------------------------------------------------------------- lámpara circular y espesor
RADIUS = 57.0


@pytest.fixture(scope="module")
def ring():
    return generate(star_mask(), L, S_FLOOR, SIZE / 2, SIZE / 2, shape="circle", radius=RADIUS, thickness=1.4,
                    h=0.5, target_faces=None)["circular"]


def test_ring_is_one_clean_closed_solid_with_requested_thickness(ring):
    mesh, info = ring
    assert info["open_edges"] == 0 and info["non_manifold"] == 0      # incluye la costura theta = 0 / 2*pi
    assert info["floating"] == 0 and mesh.is_watertight and mesh.volume > 1000
    r = np.hypot(mesh.vertices[:, 0], mesh.vertices[:, 1])
    assert r.min() == pytest.approx(RADIUS, abs=0.02)                  # la cara interior no se mueve
    assert r.max() == pytest.approx(RADIUS + 1.4, abs=0.02)            # el material crece hacia afuera


def test_ring_shadow_matches_silhouette_and_ignores_thickness(ring):
    fp = G.footprint("circle", RADIUS, 1.4)
    kw = dict(half=600, N=500)
    sh = S.shadow([ring[0]], L, footprint=fp, **kw)
    assert S.iou(sh, S.mask_on_grid(star_mask(), S_FLOOR, SIZE / 2, SIZE / 2, L=L, footprint=fp, **kw)) > 0.95
    thick, _ = generate(star_mask(), L, S_FLOOR, SIZE / 2, SIZE / 2, shape="circle", radius=RADIUS, thickness=6.0,
                        h=0.5, target_faces=None)["circular"]
    # con 6 mm de pared la sombra es la misma (solo cambia la huella que se rellena)
    sh6 = S.shadow([thick], L, footprint=G.footprint("circle", RADIUS, 6.0), **kw)
    assert S.iou(sh, sh6) > 0.99


def test_ring_required_height_is_uniform_radius():
    h, rho = required_heights(star_mask(), L, S_FLOOR, SIZE / 2, SIZE / 2, radius=RADIUS)
    ok = np.isfinite(h)
    assert ok.any()
    assert np.allclose(h[ok], L * (1 - RADIUS / rho[ok]))             # h = L (1 - R / rho), igual en todas las direcciones


def test_ring_through_pipeline_exports_one_piece(tmp_path):
    from shadowlamp import pipeline as PL
    P = PL.plan(star_mask(), L, height_cm=40, shape="circle", radius=RADIUS, thickness=2.0)
    assert P["footprint"] == ("circle", RADIUS + 2.0)
    res = PL.build(star_mask(), P, tmp_path, resolution=1.0, preview=True)
    assert (tmp_path / "Lampara circular.STL").exists()
    assert not list(tmp_path.glob("Pared *.STL"))                      # una sola pieza, sin duplicado
    assert res["box"]["bodies"] == 1 and res["box"]["watertight"] and res["iou"] > 0.9


@pytest.mark.parametrize("t", [1.2, 3.0, 8.0])
def test_box_wall_thickness_is_configurable(t):
    plates = generate(star_mask(), L, S_FLOOR, SIZE / 2, SIZE / 2, thickness=t, h=0.5, target_faces=None)
    assert set(plates) == set(G.PLATES)
    for name, (mesh, info) in plates.items():
        assert info["open_edges"] == 0 and info["non_manifold"] == 0, name
    der = plates["derecha"][0].bounds
    assert der[0][0] == pytest.approx(G.INNER_HALF_X, abs=0.02) and der[1][0] == pytest.approx(G.INNER_HALF_X + t, abs=0.02)
    sup = plates["superior"][0].bounds
    assert sup[0][1] == pytest.approx(G.INNER_HALF_Y, abs=0.02) and sup[1][1] == pytest.approx(G.INNER_HALF_Y + t, abs=0.02)


def test_default_thickness_reproduces_reference_box():
    assert G.REFERENCE_THICKNESS == 3.0
    assert G.plates(G.REFERENCE_THICKNESS)["izquierda"] == (0, -1, 57.0, 60.0, 1, -75.0, 75.0)
    assert G.plates() == G.PLATES == G.plates(2.0)                       # por defecto: 2 mm
    assert G.PLATES["izquierda"] == (0, -1, 57.0, 59.0, 1, -74.0, 74.0)
    assert G.footprint("box", None, 3.0) == ("rect", 60.0, 75.0)


def test_lamp_parameter_validation():
    for bad in (dict(thickness=0.1), dict(thickness=50), dict(shape="circle", radius=5), dict(shape="triangle")):
        with pytest.raises(ValueError):
            G.resolve_lamp(**bad)
    assert G.resolve_lamp() == ("box", None, 2.0)
    assert G.resolve_lamp("circle") == ("circle", 50.0, 2.0)


def test_thin_wall_warning():
    from shadowlamp import pipeline as PL
    assert any("frágil" in t for _, t in PL.warnings(PL.plan(star_mask(), L, height_cm=40, thickness=0.8)))
    assert not any("frágil" in t for _, t in PL.warnings(PL.plan(star_mask(), L, height_cm=40, thickness=1.4)))


# ----------------------------------------------------------------------------- calidad: aristas, esquinas y borde en Z
def _ideal_field(mask, fx=SIZE / 2, fy=SIZE / 2):
    """Campo exacto (sin mallar) f(x, y, z): distancia con signo de la silueta, en mm, evaluada donde cae el rayo del LED."""
    from scipy import ndimage
    from shadowlamp.generate import signed_distance
    pad = 800
    SD = signed_distance(np.pad(mask, pad), 1.0)

    def f(P):
        mag = L / (L - P[:, 2])
        return ndimage.map_coordinates(SD, [fy + pad - P[:, 1] * mag / S_FLOOR, fx + pad + P[:, 0] * mag / S_FLOOR],
                                       order=1, mode="constant", cval=-200) * S_FLOOR / mag
    return f


def test_plate_faces_and_edges_are_exact_planes(walls):
    """Las caras salen sobre los planos exactos y las aristas no tienen chaflán (antes: hasta ~0,35 mm)."""
    mesh = walls["derecha"][0]
    (x0, y0, z0), (x1, y1, z1) = mesh.bounds
    assert (x0, x1) == (pytest.approx(57.0, abs=1e-4), pytest.approx(60.0, abs=1e-4))
    assert (y0, y1) == (pytest.approx(-75.0, abs=1e-4), pytest.approx(75.0, abs=1e-4))
    assert z0 == pytest.approx(G.Z_BASE, abs=1e-4)
    v = mesh.vertices
    on_x = np.isclose(v[:, 0], 60.0, atol=1e-4) | np.isclose(v[:, 0], 57.0, atol=1e-4)
    on_y = np.isclose(np.abs(v[:, 1]), 75.0, atol=1e-4)
    assert on_x.sum() > 50 and on_y.sum() >= 4                            # las caras planas son polígonos grandes: pocos vértices
    # la arista vertical exterior (60, 75): hay vértices exactamente sobre ella (antes la cortaba el chaflán)
    assert (np.isclose(v[:, 0], 60.0, atol=1e-4) & np.isclose(v[:, 1], 75.0, atol=1e-4)).sum() >= 2
    # y ningún vértice del borde exterior queda "mordido": a menos de 0,5 mm de x = 60 todos están en 60 o bien lejos del plano
    near60 = (v[:, 0] > 59.5) & (v[:, 0] < 60.0 - 1e-4)
    assert not (near60 & (np.abs(v[:, 1]) > 74.0)).any()


def test_assembled_corners_have_no_voids(walls):
    """Cerca de las 4 esquinas, todo punto que el campo ideal da por sólido está dentro de la caja fusionada."""
    from shadowlamp.assemble import assemble
    box = assemble({n: m for n, (m, _) in walls.items()})["box"]
    f = _ideal_field(star_mask())
    rng = np.random.default_rng(0)
    for sx in (1, -1):
        for sy in (1, -1):
            P = np.c_[sx * rng.uniform(55, 60, 40000), sy * rng.uniform(70, 75, 40000), rng.uniform(10.5, 80, 40000)]
            P = P[(np.abs(P[:, 0]) >= 57) | (np.abs(P[:, 1]) >= 72)]       # dentro de alguna lámina
            fv = f(P)
            solid = fv > 0.3
            assert solid.sum() > 1000
            assert box.contains(P[solid]).mean() > 0.9995, (sx, sy)


def test_top_edge_has_no_z_bias():
    """El borde superior de la pared coincide con el campo ideal (antes: sesgo de -0,2 mm con celdas de 0,5 mm)."""
    mask = star_mask()
    mesh = generate(mask, L, S_FLOOR, SIZE / 2, SIZE / 2, h=0.5, target_faces=None)["derecha"][0]
    f = _ideal_field(mask)
    ys = np.linspace(-55, 55, 221)
    X = 57.3
    hit, ridx, _ = mesh.ray.intersects_location(np.c_[np.full_like(ys, X), ys, np.full_like(ys, 100.0)],
                                                np.tile([0, 0, -1.0], (len(ys), 1)), multiple_hits=False)
    zt = np.full(len(ys), np.nan)
    zt[ridx] = hit[:, 2]
    zs = np.linspace(11, 84, 800)
    zi = np.full(len(ys), np.nan)
    for j, y in enumerate(ys):                                           # raíz más alta de f(X, y, z) = 0 (bisección)
        fv = f(np.c_[np.full_like(zs, X), np.full_like(zs, y), zs])
        k = np.where(fv > 0)[0]
        if len(k) and k.max() < len(zs) - 1:
            a, b = zs[k.max()], zs[k.max() + 1]
            for _ in range(30):
                m = 0.5 * (a + b)
                a, b = (m, b) if f(np.array([[X, y, m]]))[0] > 0 else (a, m)
            zi[j] = 0.5 * (a + b)
    ok = np.isfinite(zt) & np.isfinite(zi) & (zi > 14) & (zi < 83)
    assert ok.sum() > 150
    err = (zt - zi)[ok]
    assert abs(err.mean()) < 0.03 and np.sqrt((err ** 2).mean()) < 0.05      # antes: -0,199 y 0,229


def test_subpixel_signed_distance_is_smoother_and_unbiased():
    from shadowlamp.generate import signed_distance
    yy, xx = np.mgrid[0:200, 0:200]
    r = np.hypot(xx - 100, yy - 100)
    disc = (r <= 50).astype(np.uint8)
    band = np.abs(r - 50) < 6
    sub, old = signed_distance(disc, 1.0), signed_distance(disc, 1.0, subpixel=0)
    assert np.all(np.sign(sub[np.abs(50 - r) > 3]) == np.sign((50 - r)[np.abs(50 - r) > 3]))
    err_sub, err_old = np.abs(sub - (50 - r)), np.abs(old - (50 - r))
    close = np.abs(r - 50) < 1.5                                         # donde se decide la superficie de la pared
    assert err_sub[close].mean() < 0.8 * err_old[close].mean()           # más cerca de la distancia real que la binaria
    assert err_sub[band].max() <= err_old[band].max() + 0.05             # y sin empeorar lejos del borde
    assert np.all(np.diff(sub[100, 130:180]) < 0)                        # el campo sigue siendo monótono (sin pliegues)


# ----------------------------------------------------------------------------- base
def test_base_reproduces_reference_geometry():
    from shadowlamp import base as B
    m, info = B.build_base("box", None, 3.0)
    assert m.is_watertight and len(m.split(only_watertight=False)) == 1
    assert m.bounds[0] == pytest.approx([-60, -75, G.Z_BASE], abs=1e-3)
    assert m.bounds[1] == pytest.approx([60, 75, G.Z_BASE + 45], abs=1e-3)
    assert m.volume == pytest.approx(31644.6, abs=2.0)                   # volumen del STL de referencia
    assert info["cable_slot"] and info["slot_center"] == pytest.approx((0.47, 58.38), abs=0.02)


@pytest.mark.parametrize("shape,radius,t", [("box", None, 1.4), ("box", None, 6.0), ("circle", 57.0, 3.0), ("circle", 40.0, 1.4)])
def test_base_adapts_to_lamp(shape, radius, t):
    from shadowlamp import base as B
    m, info = B.build_base(shape, radius, t)
    assert m.is_watertight and len(m.split(only_watertight=False)) == 1 and info["cable_slot"]
    fp = G.footprint(shape, radius, t)
    ext = (fp[1], fp[1]) if fp[0] == "circle" else (fp[1], fp[2])
    assert m.bounds[1][:2] == pytest.approx(ext, abs=0.01)               # la placa llega justo al borde exterior de las paredes
    cx, cy = info["slot_center"]
    assert np.hypot(cx, cy) < (radius or G.INNER_HALF_Y) - 3             # el agujero queda dentro de la pared


def test_base_omits_cable_slot_when_ring_is_too_small():
    from shadowlamp import base as B
    m, info = B.build_base("circle", 30.0, 3.0)
    assert m.is_watertight and not info["cable_slot"]


@pytest.mark.parametrize("shape,radius", [("box", None), ("circle", 57.0)])
def test_pipeline_exports_base_and_fused_lamp(tmp_path, shape, radius):
    import trimesh
    from shadowlamp import pipeline as PL
    P = PL.plan(star_mask(), L, height_cm=40, shape=shape, radius=radius, thickness=2.0)
    res = PL.build(star_mask(), P, tmp_path, resolution=1.0, preview=False)
    label = "Lampara circular" if shape == "circle" else "Caja ensamblada"
    assert {"Base.STL", f"{label}.STL", f"{label} con base.STL"} <= set(res["files"])
    full = trimesh.load(tmp_path / f"{label} con base.STL")
    assert full.is_watertight and len(full.split(only_watertight=False)) == 1
    assert res["base"]["with_base_bodies"] == 1 and res["base"]["with_base_watertight"]
    walls_only = trimesh.load(tmp_path / f"{label}.STL")
    bs = trimesh.load(tmp_path / "Base.STL")
    assert bs.bounds[0][2] == pytest.approx(0.0, abs=1e-3) and bs.bounds[1][2] == pytest.approx(45.0, abs=1e-3)
    assert full.bounds[0][2] == pytest.approx(0.0, abs=1e-3) and walls_only.bounds[0][2] == pytest.approx(0.0, abs=1e-3)
    assert res["base"]["post_top_z"] == pytest.approx(45.0)
    assert full.volume > walls_only.volume + 5000                       # además de las paredes: placa y poste
    res2 = PL.build(star_mask(), P, tmp_path / "sin", resolution=1.0, preview=False, base=False)
    assert not any("Base" in f or "con base" in f for f in res2["files"])
