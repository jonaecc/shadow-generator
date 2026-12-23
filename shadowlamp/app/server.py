"""Servidor local (solo 127.0.0.1) + API JSON para la interfaz del navegador. Sin dependencias web extra."""
import argparse
import base64
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
import zipfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np

from .. import classify as C
from .. import drawer as D
from .. import geometry as G
from .. import pipeline as PL
from ..base import MAX_TOWER, MIN_TOWER, POST_TOP
from ..generate import find_focal, load_mask
from ..transform import map_point, transform, unmap_point
from . import preview as PV

STATIC = Path(__file__).parent / "static"
MAX_SIDE = 1000          # las siluetas más grandes se reducen (no mejora nada tener más píxeles)
OUT_ROOT = Path.home() / "ShadowLamp"


class State:
    def __init__(self):
        self.lock = threading.RLock()
        self.raw = None
        self.name = "silueta"
        self.masks = {}         # invert -> máscara
        self.focal_cache = {}   # (invert, angle, flip) -> (fx, fy, score)  en coords transformadas
        self.check_cache = {}   # parámetros -> (P, clasificación)
        self.job = None
        self.scan = None


S = State()


# ------------------------------------------------------------------------- utilidades
def _num(d, k, default=None, lo=None, hi=None):
    v = d.get(k, default)
    if v is None or v == "":
        return default
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"valor inválido en '{k}'")
    if not np.isfinite(v):
        raise ValueError(f"valor inválido en '{k}'")
    if lo is not None and v < lo:
        raise ValueError(f"'{k}' debe ser ≥ {lo}")
    if hi is not None and v > hi:
        raise ValueError(f"'{k}' debe ser ≤ {hi}")
    return v


def get_mask(invert):
    with S.lock:
        if S.raw is None:
            raise ValueError("primero cargá una silueta (PNG)")
        key = bool(invert)
        if key not in S.masks:
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "in.img"
                p.write_bytes(S.raw)
                m = load_mask(p, invert=key)
            if not m.any():
                raise ValueError("no se encontró silueta en la imagen; probá 'Invertir colores'")
            ys, xs = np.nonzero(m)
            side = max(xs.max() - xs.min() + 1, ys.max() - ys.min() + 1)
            if side > MAX_SIDE:
                k = MAX_SIDE / side
                m = (cv2.resize(m.astype(np.float32), None, fx=k, fy=k, interpolation=cv2.INTER_AREA) > 0.5).astype(np.uint8)
            S.masks[key] = m
        return S.masks[key]


def read_params(d):
    p = dict(
        invert=bool(d.get("invert")), angle=_num(d, "angle", 0.0, -720, 720), flip=bool(d.get("flip")),
        dim=d.get("dim", "alto"), size_cm=_num(d, "size_cm", 77.2, 5, 400), led=_num(d, "led", G.DEFAULT_LED_HEIGHT, 30, 290),
        wall_height=_num(d, "wall_height", None, 20, 290),
        base_height=_num(d, "base_height", 0.0, 0, 250), tower_height=_num(d, "tower_height", POST_TOP, MIN_TOWER, MAX_TOWER),
        focal=d.get("focal"), click=d.get("click"), nudge=d.get("nudge"),
        shape=d.get("shape", "box"), radius=_num(d, "radius", None, G.MIN_RADIUS, G.MAX_RADIUS),
        thickness=_num(d, "thickness", None, G.MIN_THICKNESS, G.MAX_THICKNESS), drawer=d.get("base_type") == "cajon",
    )
    if p["drawer"]:                                  # la base y la torre salen del cajón
        p["base_height"], p["tower_height"] = 0.0, None
    if p["shape"] not in G.SHAPES:
        raise ValueError("forma desconocida")
    if p["focal"] is not None:
        p["focal"] = [float(p["focal"][0]), float(p["focal"][1])]
    return p


@lru_cache(maxsize=1)
def bundled_drawer():
    return D.load()


def lamp_kw(p):
    """Parámetros de la lámpara que comparten la vista previa, la clasificación y la generación."""
    kw = {k: p[k] for k in ("shape", "radius", "thickness", "base_height", "tower_height", "wall_height")}
    if p["drawer"]:
        kw["drawer"] = bundled_drawer()
    return kw


def prepare(p, want_focal=True, mask=None, fast=False):
    """Devuelve (mask_t, M, plan, focal_orig, manual)."""
    mask0 = mask if mask is not None else get_mask(p["invert"])
    mask_t, M = transform(mask0, p["angle"], p["flip"])
    manual = False
    focal_t = None
    if p.get("click"):
        x0, y0, x1, y1 = PV.crop_box(mask_t)
        u, v = float(p["click"][0]), float(p["click"][1])
        pt_t = (x0 + u * (x1 - x0), y0 + v * (y1 - y0))
        p["focal"] = list(unmap_point(M, pt_t))
    if p.get("focal"):
        manual = True
        focal_t = map_point(M, p["focal"])
        H, W = mask_t.shape
        focal_t = (min(max(focal_t[0], 0), W - 1), min(max(focal_t[1], 0), H - 1))
    if p.get("nudge"):                          # mover el LED (la caja) en mm sobre la pared, y hacia arriba
        ys_, xs_ = np.nonzero(mask_t)
        side = (ys_.max() - ys_.min() + 1) if p["dim"] == "alto" else (xs_.max() - xs_.min() + 1)
        s_wall = p["size_cm"] * 10.0 / side
        if not manual:
            key = (p["invert"], round(p["angle"], 3), p["flip"], bool(fast))
            with S.lock:
                fc = S.focal_cache.get(key)
            if fc is None:
                fc = find_focal(mask_t, grid=9, n_angles=180, n_rho=160) if fast else find_focal(mask_t)
                with S.lock:
                    S.focal_cache[key] = fc
            focal_t = (fc[0], fc[1])
        dx, dy = float(p["nudge"][0]), float(p["nudge"][1])
        H, W = mask_t.shape
        focal_t = (min(max(focal_t[0] + dx / s_wall, 0), W - 1), min(max(focal_t[1] - dy / s_wall, 0), H - 1))
        p["focal"] = list(unmap_point(M, focal_t))
        manual = True
    kw = dict(height_cm=p["size_cm"] if p["dim"] == "alto" else None,
              width_cm=p["size_cm"] if p["dim"] == "ancho" else None, **lamp_kw(p))
    if not manual:
        key = (p["invert"], round(p["angle"], 3), p["flip"], bool(fast))
        with S.lock:
            fc = S.focal_cache.get(key)
        if fc is None:
            fc = find_focal(mask_t, grid=9, n_angles=180, n_rho=160) if fast else find_focal(mask_t)
            with S.lock:
                S.focal_cache[key] = fc
        focal_t = (fc[0], fc[1])
    P = PL.plan(mask_t, G.model_z(p["led"]), focal=focal_t, **kw)
    return mask_t, M, P, unmap_point(M, (P["fx"], P["fy"])), manual


def check(p, mask_t, P, manual):
    """Clasifica la silueta. Con el LED automático puede moverlo a una posición con mejor apoyo.
    Devuelve (P, clasificación); P describe la silueta que hay que generar (clasificación["mask"])."""
    focal = (P["fx"], P["fy"]) if manual else None
    key = (p["invert"], p["angle"], p["flip"], p["dim"], p["size_cm"], p["led"], p["wall_height"],
           p["base_height"], p["tower_height"], p["shape"], p["radius"], p["thickness"], p["drawer"], focal)
    with S.lock:
        hit = S.check_cache.get(key)
    if hit is None:
        hit = C.evaluate(mask_t, G.model_z(p["led"]), focal=focal,
                         height_cm=p["size_cm"] if p["dim"] == "alto" else None,
                         width_cm=p["size_cm"] if p["dim"] == "ancho" else None, **lamp_kw(p))
        with S.lock:
            if len(S.check_cache) > 40:
                S.check_cache.clear()
            S.check_cache[key] = hit
    return hit


# ------------------------------------------------------------------------- acciones
def api_load(body, q):
    name = Path(q.get("name", ["silueta.png"])[0]).stem or "silueta"
    arr = np.frombuffer(body, np.uint8)
    if cv2.imdecode(arr, cv2.IMREAD_UNCHANGED) is None:
        raise ValueError("no pude leer la imagen (usá PNG, JPG o BMP)")
    with S.lock:
        S.raw, S.name = body, re.sub(r"[^\w\-. ]", "_", name)[:60]
        S.masks.clear()
        S.focal_cache.clear()
        S.check_cache.clear()
    m = get_mask(False)
    ys, xs = np.nonzero(m)
    return dict(ok=True, name=S.name, w=int(m.shape[1]), h=int(m.shape[0]), bw=int(xs.max() - xs.min() + 1),
                bh=int(ys.max() - ys.min() + 1), fill=float(m.mean()))


def check_summary(chk):
    return {k: chk[k] for k in ("category", "label", "reasons", "modified", "led_moved", "loose_frac")}


def api_preview(d):
    p = read_params(d)
    mask_t, M, P, focal_orig, manual = prepare(p)
    P, chk = check(p, mask_t, P, manual)
    focal_orig = unmap_point(M, (P["fx"], P["fy"]))
    png, view = PV.render(chk["mask"], P, chk)
    wh = PV.wall_heights(P)
    warns = [dict(kind=k, text=t) for k, t in PL.warnings(P) if not t.startswith("Hasta el")]
    for n_, v_ in wh.items():
        if v_ <= 0.0 and p["base_height"] <= 0:
            warns.append(dict(kind="info", text="La lámpara no proyecta nada: no hay silueta fuera de su huella." if n_ == "circular"
                              else f"La pared {n_} no proyecta nada (no hay silueta en su sector): saldrá sin esa pared."))
    if manual and not mask_t[int(round(P["fy"])), int(round(P["fx"]))]:
        warns.insert(0, dict(kind="warn", text="El LED quedó fuera de la silueta: probá moverlo hacia adentro del cuerpo."))
    return dict(
        image="data:image/png;base64," + base64.b64encode(png).decode(),
        focal=focal_orig, manual=manual, w_cm=P["w_cm"], h_cm=P["h_cm"], s_wall=P["s_wall"],
        need=max(P["need"] - G.Z_BASE, 0.0), zmax=P["zmax"] - G.Z_BASE,          # alturas en mm desde la pared
        over=P["over"], score=P["score"], hidden=view["hidden"], warnings=warns,
        walls={n: max(v - G.Z_BASE, 0.0) for n, v in wh.items()},
        emitter=P["emitter"], base_height=P["base_height"], tower_height=P["tower_height"], recommend=P["recommend"],
        check=check_summary(chk),
        shape=P["shape"], radius=P["radius"], thickness=P["thickness"], footprint=list(P["footprint"]),
        led=p["led"], led_cm=[float((P["fx"] - P["xs"].min()) * P["s_wall"] / 10), float((P["fy"] - P["ys"].min()) * P["s_wall"] / 10)],
        reach_cm=float(G.to_wall_scale(np.nanmax(P["rho"]), P["L"]) / 10) if len(P["rho"]) else 0,
    )


def api_scan_start(d):
    p = read_params(d)
    get_mask(p["invert"])
    step = max(5, min(90, int(_num(d, "step", 15))))
    angles = list(range(0, 360, step))
    sc = dict(state="running", done=0, total=len(angles) * (2 if d.get("both_flips") else 1), results=[], error=None)
    with S.lock:
        S.scan = sc

    def work():
        try:
            base = get_mask(p["invert"])
            ys, xs = np.nonzero(base)
            crop = base[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            k = min(1.0, 200 / max(crop.shape))
            small = (cv2.resize(crop.astype(np.float32), None, fx=k, fy=k, interpolation=cv2.INTER_AREA) > 0.5).astype(np.uint8)
            small = np.pad(small, 6)
            for flip in ([p["flip"]] if not d.get("both_flips") else [False, True]):
                for a in angles:
                    q = dict(p, angle=float(a), flip=flip, focal=None, click=None)
                    try:
                        _, _, P, _, _ = prepare(q, mask=small, fast=True)
                        sc["results"].append(dict(angle=a, flip=flip, score=P["score"], need=P["need"], over=P["over"],
                                                  w_cm=P["w_cm"], h_cm=P["h_cm"], zmax=P["zmax"]))
                    except ValueError:
                        pass
                    sc["done"] += 1
            sc["state"] = "done"
        except Exception as e:                                      # noqa: BLE001
            sc["state"], sc["error"] = "error", str(e)

    # la caché de punto focal de la vista previa no sirve aquí (otra resolución): se usa una clave propia
    threading.Thread(target=work, daemon=True).start()
    return dict(ok=True, total=sc["total"])


def api_scan_status():
    with S.lock:
        sc = S.scan
    return sc or dict(state="idle", done=0, total=0, results=[])


def api_generate(d):
    with S.lock:
        if S.job and S.job["state"] == "running":
            raise ValueError("ya hay una generación en curso")
    p = read_params(d)
    quality = d.get("quality", "fast")
    mask_t, M, P, focal_orig, manual = prepare(p)
    P, chk = check(p, mask_t, P, manual)
    focal_orig = unmap_point(M, (P["fx"], P["fy"]))
    modified = chk["modified"] and bool(d.get("repair", True))
    if chk["category"] == "no_apta" and not d.get("force"):
        raise ValueError("Imagen no apta, no se generó el STL. " + " ".join(chk["reasons"])
                         + " Marcá «Generar igual» si querés el STL de todos modos.")
    target = mask_t
    if modified:
        target = chk["mask"]
    elif chk["modified"]:                        # reparable, pero el usuario no quiere tocar la imagen
        P = PL.plan(mask_t, G.model_z(p["led"]), focal=(P["fx"], P["fy"]), mm_per_px_wall=P["s_wall"], **lamp_kw(p))
    stem = S.name
    out = OUT_ROOT / f"{stem}_{datetime.now():%Y%m%d-%H%M%S}"
    job = dict(state="running", progress=0.0, log=[], out=str(out), files=[], iou=None, floating=0, box=None, error=None,
               params=dict(angle=p["angle"], flip=p["flip"], size_cm=p["size_cm"], dim=p["dim"], led=p["led"],
                           shape=P["shape"], radius=P["radius"], thickness=P["thickness"],
                           base_height=P["base_height"], tower_height=P["tower_height"]),
               warnings=[dict(kind=k, text=t) for k, t in PL.warnings(P)],
               check=dict(check_summary(chk), modified=modified))
    with S.lock:
        S.job = job

    def work():
        try:
            extra = []
            if modified or chk["category"] == "no_apta":
                out.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(out / "cambios.png"), C.comparison_image(mask_t, chk))
                extra.append("cambios.png")
            if modified:
                cv2.imwrite(str(out / "silueta_modificada.png"), (target == 0).astype(np.uint8) * 255)
                extra.append("silueta_modificada.png")
            res = PL.build(target, P, out, resolution=0.5 if quality == "fast" else 0.25,
                           faces=100000 if quality == "fast" else 150000, box=True, keep_floating=bool(d.get("keep_floating")),
                           preview=bool(d.get("simulate", True)), log=lambda m: job["log"].append(m),
                           progress=lambda f, m: job.__setitem__("progress", f), base=bool(d.get("base", True)))
            (out / "parametros.txt").write_text(
                f"silueta: {stem}\nLED: emite a {P['emitter']:g} mm de la pared\n"
                f"altura de la base: {P['base_height']:g} mm | torre porta LED: {P['tower_height']:g} mm\ntamaño de la sombra ({p['dim']}): {p['size_cm']} cm\n"
                f"forma: {'circular, radio interior ' + format(P['radius'], 'g') + ' mm' if P['shape'] == 'circle' else 'caja de 4 paredes'}"
                f" | espesor de pared: {P['thickness']:g} mm | base: {'sí' if d.get('base', True) or p['drawer'] else 'no'}"
                f" | tipo de base: {'cajón' if p['drawer'] else 'placa'}\n"
                f"categoría: {chk['label']} | imagen modificada: {'sí' if modified else 'no'}\n"
                f"giro: {p['angle']} grados | espejado: {p['flip']}\npunto focal (px de la imagen original): "
                f"{focal_orig[0]:.1f}, {focal_orig[1]:.1f}\ntope de pared: {P['zmax'] - G.Z_BASE:g} mm desde la pared | calidad: {quality}\n", encoding="utf-8")
            job.update(files=res["files"] + extra + ["parametros.txt"], iou=res["iou"], floating=res["floating"], box=res["box"], base=res.get("base"), complete=res.get("complete"), empty=res["empty"], ungrounded=res["ungrounded"])
            job["state"] = "done"
        except Exception as e:                                      # noqa: BLE001
            job["state"], job["error"] = "error", str(e)
            job["log"].append(traceback.format_exc())

    threading.Thread(target=work, daemon=True).start()
    return dict(ok=True, out=str(out))


def open_folder(path):
    path = str(path)
    if sys.platform.startswith("win"):
        os.startfile(path)                                          # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


# ------------------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "ShadowLamp"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _guard(self):
        # solo la propia página (evita que otra web abierta en el navegador use la API local)
        host = self.headers.get("Host", "")
        if not re.match(r"^(127\.0\.0\.1|localhost)(:\d+)?$", host):
            self._send(403, {"error": "host no permitido"})
            return False
        origin = self.headers.get("Origin")
        if origin and not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", origin):
            self._send(403, {"error": "origen no permitido"})
            return False
        return True

    def do_GET(self):
        if not self._guard():
            return
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/scan":
                return self._send(200, api_scan_status())
            if u.path == "/api/job":
                with S.lock:
                    j = S.job
                return self._send(200, j or dict(state="idle"))
            if u.path in ("/api/file", "/api/zip", "/api/open"):
                with S.lock:
                    j = S.job
                if not j or j["state"] != "done":
                    return self._send(404, {"error": "no hay resultados todavía"})
                root = Path(j["out"]).resolve()
                if u.path == "/api/open":
                    open_folder(root)
                    return self._send(200, {"ok": True})
                if u.path == "/api/zip":
                    buf = io.BytesIO()
                    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                        for f in root.rglob("*"):
                            if f.is_file():
                                z.write(f, f.relative_to(root).as_posix())
                    return self._send(200, buf.getvalue(), "application/zip",
                                      {"Content-Disposition": f'attachment; filename="{root.name}.zip"'})
                f = (root / q.get("path", [""])[0]).resolve()
                if root not in f.parents or not f.is_file():
                    return self._send(404, {"error": "archivo no encontrado"})
                ctype = "image/png" if f.suffix.lower() == ".png" else "application/octet-stream"
                extra = {} if ctype == "image/png" and q.get("inline") else {"Content-Disposition": f'attachment; filename="{f.name}"'}
                return self._send(200, f.read_bytes(), ctype, extra)
            self._send(404, {"error": "no encontrado"})
        except Exception as e:                                      # noqa: BLE001
            self._send(500, {"error": str(e)})

    def do_POST(self):
        if not self._guard():
            return
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", 0) or 0)
        if n > 60_000_000:
            return self._send(413, {"error": "archivo demasiado grande"})
        body = self.rfile.read(n)
        try:
            if u.path == "/api/load":
                return self._send(200, api_load(body, parse_qs(u.query)))
            d = json.loads(body or b"{}")
            if u.path == "/api/preview":
                return self._send(200, api_preview(d))
            if u.path == "/api/scan":
                return self._send(200, api_scan_start(d))
            if u.path == "/api/generate":
                return self._send(200, api_generate(d))
            self._send(404, {"error": "no encontrado"})
        except ValueError as e:
            self._send(400, {"error": str(e)})
        except Exception as e:                                      # noqa: BLE001
            traceback.print_exc()
            self._send(500, {"error": f"{type(e).__name__}: {e}"})


def _free_port(start):
    for port in range(start, start + 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise OSError("no hay puertos libres")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="shadowlamp app", description="Interfaz gráfica local (se abre en el navegador)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    port = _free_port(a.port)
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"ShadowLamp listo en {url}\nLos archivos generados se guardan en {OUT_ROOT}\n(cerrá esta ventana para terminar)")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
