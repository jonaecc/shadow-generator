"""Altura de la base, torre porta LED y recomendaciones (silueta sintética)."""
import numpy as np
import pytest
import trimesh

from shadowlamp import geometry as G
from shadowlamp import pipeline as PL
from shadowlamp import simulate as S
from shadowlamp.base import POST_TOP, build_base
from shadowlamp.generate import generate

L = 95.5
EMITTER = L - G.Z_BASE
S_WALL = 1.0
SIZE = 600
C = SIZE / 2
HB = 27.7


def holed_mask():
    """Disco oscuro con una ventana iluminada a 75-95 mm del eje: cae dentro de la zona de una base de 27,7 mm."""
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    m = (np.hypot(xx - C, yy - C) <= 250).astype(np.uint8)
    m[int(C - 20):int(C + 20), int(C + 68):int(C + 120)] = 0
    return m


def make(**kw):
    s_floor = G.to_floor_scale(S_WALL, L)
    W = generate(holed_mask(), L, s_floor, C, C, h=0.5, target_faces=None, thickness=G.REFERENCE_THICKNESS, **kw)
    return {n: m for n, (m, _) in W.items() if m is not None}


@pytest.fixture(scope="module")
def plain():
    return make()


@pytest.fixture(scope="module")
def raised():
    return make(base_height=HB)


def wall_hits(walls, z):
    """True por cada rayo horizontal (desde el eje, a altura z sobre la pared) que choca con una pared."""
    m = trimesh.util.concatenate(list(walls.values()))
    ang = np.linspace(0, 2 * np.pi, 1441)[:-1] + 1e-4
    d = np.c_[np.cos(ang), np.sin(ang), np.zeros(len(ang))]
    o = np.tile([0.0, 0.0, G.Z_BASE + z], (len(ang), 1))
    return m.ray.intersects_any(o, d)


def test_zero_base_height_changes_nothing(plain):
    again = make(base_height=0.0)
    for n in plain:
        assert np.array_equal(plain[n].vertices, again[n].vertices), n


def test_no_openings_below_the_base(plain, raised):
    assert not wall_hits(plain, 15.0).all()
    for z in (0.5, 8.0, 15.0, 22.0, HB - 1.0):
        assert wall_hits(raised, z).all(), z
    for n, m in raised.items():
        assert m.is_watertight, n


def test_shadow_only_changes_inside_the_base_zone(plain, raised):
    half, N = 300.0, 601
    a = S.shadow(plain, L, half=half, N=N, footprint=None)
    b = S.shadow(raised, L, half=half, N=N, footprint=None)
    step = 2 * half / (N - 1)
    k_wall = EMITTER / (EMITTER - HB)
    t = G.REFERENCE_THICKNESS
    ys, xs = np.nonzero(a ^ b)
    x_wall = (np.abs(xs - (N - 1) / 2) * step) * EMITTER / L
    y_wall = (np.abs(ys - (N - 1) / 2) * step) * EMITTER / L
    assert len(xs) > 0
    assert np.all((x_wall <= (G.INNER_HALF_X + t) * k_wall + 3) & (y_wall <= (G.INNER_HALF_Y + t) * k_wall + 3))


def test_lost_light_and_recommendation():
    m = holed_mask()
    assert PL.lost_light_cm2(m, EMITTER, S_WALL, C, C, 0.0) == 0.0
    P = PL.plan(m, L, mm_per_px_wall=S_WALL, focal=(C, C), base_height=HB)
    assert P["lost_cm2"] > 1.0
    r = P["recommend"]
    assert r["ok"] and r["emitter"] > EMITTER and r["led_height"] == r["emitter"] + G.Z_BASE
    assert r["tower_height"] == pytest.approx(POST_TOP + r["emitter"] - EMITTER)
    text = " ".join(t for _, t in PL.warnings(P))
    assert "--led-height" in text and "--wall-height" in text and "--tower-height" in text
    Q = PL.plan(m, r["led_height"], mm_per_px_wall=S_WALL, focal=(C, C), base_height=HB,
                wall_height=r["wall_height"], tower_height=r["tower_height"])
    assert Q["lost_cm2"] <= PL.LOST_TOL_CM2 and Q["recommend"] is None and Q["over"] == 0
    lower = PL.lost_light_cm2(m, r["emitter"] - 0.5, S_WALL, C, C, HB)
    assert lower > PL.LOST_TOL_CM2


def test_invalid_heights_are_rejected():
    m = holed_mask()
    kw = dict(mm_per_px_wall=S_WALL, focal=(C, C))
    for bad in (dict(base_height=EMITTER), dict(base_height=-1), dict(base_height=30, wall_height=25),
                dict(tower_height=5), dict(wall_height=70, max_height=80)):
        with pytest.raises(ValueError):
            PL.plan(m, L, **kw, **bad)


def test_tower_height_stretches_only_the_post():
    default, info0 = build_base()
    tall, info1 = build_base(tower_height=70.0)
    assert info1["post_top"] - info0["post_top"] == pytest.approx(70.0 - POST_TOP)
    for m in (default, tall):
        assert m.is_watertight and len(m.split(only_watertight=False)) == 1
    assert tall.bounds[1][2] == pytest.approx(G.Z_BASE + 70.0, abs=1e-3)
    assert np.allclose(tall.bounds[:, :2], default.bounds[:, :2])
