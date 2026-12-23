import cv2
import numpy as np

from shadowlamp import classify as C

KW = dict(height_cm=60)


def disk(r=200, size=600):
    m = np.zeros((size, size), np.uint8)
    cv2.circle(m, (size // 2, size // 2), r, 1, -1)
    return m


def test_solid_shape_is_direct():
    _, res = C.evaluate(disk(), 95.5, **KW)
    assert res["category"] == "directa" and not res["modified"]


def test_small_island_is_bridged():
    m = disk()
    c = (300, 130)
    cv2.circle(m, c, 45, 0, -1)          # ventana ...
    cv2.circle(m, c, 20, 1, -1)          # ... con una isla adentro
    P, res = C.evaluate(m, 95.5, focal=(300, 300), **KW)
    assert res["category"] == "reparable" and res["modified"] and res["bridges"] >= 1
    assert res["added"].any()
    after = C.analyze(res["mask"], P)
    assert after["pieces"] == 0 and after["necks"] == 0


def test_detached_ring_is_rejected():
    m = disk(120, 800)
    cv2.circle(m, (400, 400), 320, 1, 50)     # aro separado del centro: no hay forma "leve" de unirlo
    _, res = C.evaluate(m, 95.5, **KW)
    assert res["category"] == "no_apta" and not res["modified"]


def test_large_image_keeps_its_resolution():
    m = cv2.resize(disk(), (1800, 1800), interpolation=cv2.INTER_NEAREST)
    _, res = C.evaluate(m, 95.5, **KW)
    assert res["mask"].shape == m.shape and res["category"] == "directa"


def test_hairline_drawing_is_rejected():
    m = disk(100, 800)
    for a in np.linspace(0, 2 * np.pi, 24, endpoint=False):      # rayos de 1 px: no se pueden imprimir
        cv2.line(m, (400, 400), (int(400 + 330 * np.cos(a)), int(400 + 330 * np.sin(a))), 1, 2)
    _, res = C.evaluate(m, 95.5, focal=(400, 400), **KW)
    assert res["category"] == "no_apta"


def test_base_band_is_solid_and_supports_islands():
    m = disk()
    c = (300, 190)                      # ventana con isla a 110 px del LED: debajo de una base alta
    cv2.circle(m, c, 25, 0, -1)
    cv2.circle(m, c, 10, 1, -1)
    kw = dict(focal=(300, 300), mm_per_px_wall=1.0)
    _, without = C.evaluate(m, 95.5, **kw)
    assert without["pieces"] == 1
    P, res = C.evaluate(m, 95.5, base_height=40.0, **kw)      # la base llega hasta r = 57 * 85,5 / 45,5 = 107 mm
    wall = C.unroll(m, P)
    assert wall[: int(39 / C.RES)].all()
    assert res["pieces"] <= without["pieces"]


def test_light_hidden_by_base_is_reported():
    m = disk(250)
    m[280:320, 368:420] = 0             # ventana a 68-120 mm del eje
    P, res = C.evaluate(m, 95.5, focal=(300, 300), mm_per_px_wall=1.0, base_height=27.7)
    assert P["lost_cm2"] > 1 and P["recommend"]["ok"]
    assert any("La base tapa" in r for r in res["reasons"])


def test_auto_focus_avoids_the_base_zone():
    m = disk(280, 700)
    m[330:370, 420:470] = 0             # ventana a la derecha: se evita corriendo el punto focal a la izquierda
    kw = dict(mm_per_px_wall=1.0, base_height=27.7)
    P_fixed, _ = C.evaluate(m, 95.5, focal=(350, 350), **kw)
    P, res = C.evaluate(m, 95.5, **kw)
    assert P_fixed["lost_cm2"] > 1 and P["lost_cm2"] <= 0.5 and res["category"] != "no_apta"
