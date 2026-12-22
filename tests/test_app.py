import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import cv2
import numpy as np
import pytest

from shadowlamp.app import server as SV


@pytest.fixture(scope="module")
def srv():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), SV.Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield httpd.server_address[1]
    httpd.shutdown()


def call(port, method, path, body=None, host=None, origin=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    h = {"Host": host} if host else {}
    if origin:
        h["Origin"] = origin
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    try:
        return r.status, json.loads(data)
    except ValueError:
        return r.status, data


def png_bytes():
    im = np.full((200, 200, 3), 255, np.uint8)
    cv2.circle(im, (100, 100), 50, (0, 0, 0), -1)
    for a in range(0, 360, 40):                                   # estrella con puntas
        x, y = int(100 + 90 * np.cos(np.radians(a))), int(100 - 90 * np.sin(np.radians(a)))
        cv2.line(im, (100, 100), (x, y), (0, 0, 0), 9)
    return cv2.imencode(".png", im)[1].tobytes()


def test_preview_before_load_is_a_clear_error(srv):
    SV.S.raw = None
    SV.S.masks.clear()
    st, j = call(srv, "POST", "/api/preview", json.dumps({}))
    assert st == 400 and "cargá" in j["error"]


def test_load_and_preview_with_rotation(srv):
    st, j = call(srv, "POST", "/api/load?name=prueba.png", png_bytes())
    assert st == 200 and j["bw"] > 100
    for ang in (0, 30):
        st, j = call(srv, "POST", "/api/preview", json.dumps({"angle": ang, "size_cm": 50, "led": 85.5}))
        assert st == 200
        assert j["image"].startswith("data:image/png;base64,")
        assert j["h_cm"] == pytest.approx(50, rel=1e-6)
        assert set(j["walls"]) == {"izquierda", "derecha", "superior", "inferior"}
    # clic manual: el punto focal vuelve en coordenadas de la imagen original
    st, j = call(srv, "POST", "/api/preview", json.dumps({"size_cm": 50, "click": [0.5, 0.5]}))
    assert st == 200 and j["manual"] and 60 < j["focal"][0] < 140


def test_bad_inputs_are_rejected(srv):
    for bad in ({"size_cm": -5}, {"led": 5}, {"angle": "abc"}, {"size_cm": 1e9}):
        st, j = call(srv, "POST", "/api/preview", json.dumps(bad))
        assert st == 400, bad
    st, _ = call(srv, "POST", "/api/load?name=x.png", b"esto no es una imagen")
    assert st == 400


def test_foreign_host_and_path_traversal_blocked(srv):
    st, _ = call(srv, "GET", "/", host="evil.example.com")
    assert st == 403
    st, _ = call(srv, "POST", "/api/preview", "{}", host="evil.example.com:80")
    assert st == 403
    st, _ = call(srv, "POST", "/api/generate", "{}", origin="https://evil.example.com")
    assert st == 403
    SV.S.job = dict(state="done", out=str(SV.OUT_ROOT), files=[])
    st, _ = call(srv, "GET", "/api/file?path=../../../etc/passwd")
    assert st == 404
    SV.S.job = None


def test_nudge_moves_led_in_cm_and_empty_wall_is_reported(srv):
    call(srv, "POST", "/api/load?name=prueba.png", png_bytes())
    st, a = call(srv, "POST", "/api/preview", json.dumps({"size_cm": 50}))
    st, b = call(srv, "POST", "/api/preview", json.dumps({"size_cm": 50, "focal": a["focal"], "nudge": [100, 0]}))   # 10 cm a la derecha
    assert st == 200 and b["manual"]
    assert b["led_cm"][0] - a["led_cm"][0] == pytest.approx(10.0, abs=0.3)
    assert b["led_cm"][1] == pytest.approx(a["led_cm"][1], abs=0.3)
    # LED muy a la izquierda: las paredes superior/inferior/izquierda casi no reciben silueta o ninguna
    st, c = call(srv, "POST", "/api/preview", json.dumps({"size_cm": 50, "click": [0.02, 0.5]}))
    assert st == 200 and c["manual"]


def test_circle_and_thickness_in_preview_and_validation(srv):
    call(srv, "POST", "/api/load?name=prueba.png", png_bytes())
    st, j = call(srv, "POST", "/api/preview", json.dumps({"size_cm": 50, "shape": "circle", "radius": 50, "thickness": 1.4}))
    assert st == 200 and set(j["walls"]) == {"circular"}
    assert j["shape"] == "circle" and j["radius"] == 50 and j["thickness"] == 1.4
    assert j["footprint"] == ["circle", pytest.approx(51.4)]
    st, j = call(srv, "POST", "/api/preview", json.dumps({"size_cm": 50, "thickness": 5}))      # la caja respeta el espesor
    assert st == 200 and j["footprint"] == ["rect", pytest.approx(62.0), pytest.approx(77.0)]
    for bad in ({"thickness": 0}, {"thickness": 99}, {"shape": "circle", "radius": 3}, {"shape": "hexagono"}):
        st, _ = call(srv, "POST", "/api/preview", json.dumps(dict(bad, size_cm=50)))
        assert st == 400, bad


def test_preview_with_base_height_uses_wall_millimetres(srv):
    st, j = call(srv, "POST", "/api/load?name=prueba.png", png_bytes())
    assert st == 200
    st, j = call(srv, "POST", "/api/preview", json.dumps({"size_cm": 50, "led": 85.5, "base_height": 20, "tower_height": 60}))
    assert st == 200
    assert j["emitter"] == 85.5 and j["base_height"] == 20 and j["tower_height"] == 60
    assert j["zmax"] < j["emitter"]
    st, j = call(srv, "POST", "/api/preview", json.dumps({"size_cm": 50, "led": 85.5, "base_height": 90}))
    assert st == 400 and "base" in j["error"]
