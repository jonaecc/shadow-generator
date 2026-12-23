"""Vista previa rápida (sin generar mallas): silueta sobre la pared con LED, sectores y advertencias."""
import math

import cv2
import numpy as np

from .. import geometry as G
from ..generate import _ray_samples

MARGIN = 0.10


def crop_box(mask):
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    m = int(max(x1 - x0, y1 - y0) * MARGIN) + 4
    return int(x0 - m), int(y0 - m), int(x1 + m + 1), int(y1 + m + 1)   # x0, y0, x1, y1 (pueden salirse de la imagen)


def visible_mask(mask, fx, fy, n_angles=2400, n_rho=700):
    """Píxeles de la silueta que ve el LED sin huecos de por medio (primer tramo oscuro de cada rayo)."""
    H, W = mask.shape
    ys, xs = np.nonzero(mask)
    rmax = float(np.hypot(max(abs(xs - fx).max(), 1), max(abs(ys - fy).max(), 1))) + 2
    th = np.linspace(0, 2 * np.pi, n_angles, endpoint=False)
    rr = np.linspace(0, rmax, n_rho)
    px = np.clip(np.round(fx + np.outer(np.cos(th), rr)).astype(int), 0, W - 1)
    py = np.clip(np.round(fy - np.outer(np.sin(th), rr)).astype(int), 0, H - 1)
    ray = mask[py, px].astype(np.int8)
    first = np.cumprod(ray, axis=1).astype(bool)
    vis = np.zeros_like(mask, bool)
    vis[py[first], px[first]] = True
    vis = cv2.dilate(vis.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    return vis & mask.astype(bool)


def sector_of(dx, dy):
    """Pared que proyecta cada dirección (dx, dy) medida desde el LED (y hacia arriba en la pared)."""
    ca = math.degrees(math.atan2(G.INNER_HALF_Y, G.INNER_HALF_X))
    ang = np.degrees(np.arctan2(dy, dx))
    out = np.full(ang.shape, "derecha", dtype=object)
    out[(ang >= ca) & (ang < 180 - ca)] = "superior"
    out[(ang >= 180 - ca) | (ang < -(180 - ca))] = "izquierda"
    out[(ang >= -(180 - ca)) & (ang < -ca)] = "inferior"
    return out


def wall_heights(P):
    """Altura máxima requerida por cada pared (mm). La lámpara circular tiene una sola pared: {"circular": ...}."""
    h = P["h"]
    if P["shape"] == "circle":
        ok = np.isfinite(h)
        return {"circular": float(h[ok].max()) if ok.any() else 0.0}
    X = (P["xs"] - P["fx"]) * P["s_floor"]
    Y = -(P["ys"] - P["fy"]) * P["s_floor"]
    sec = sector_of(X, Y)
    out = {}
    for n in ("izquierda", "derecha", "superior", "inferior"):
        sel = (sec == n) & np.isfinite(h)
        out[n] = float(h[sel].max()) if sel.any() else 0.0
    return out


def render(mask, P, check=None, out_side=760):
    """PNG (bytes) de la silueta con el LED, la huella de la lámpara y los sectores. Devuelve (png, view)."""
    x0, y0, x1, y1 = crop_box(mask)
    cw, ch = x1 - x0, y1 - y0
    k = out_side / max(cw, ch)
    W, H = int(round(cw * k)), int(round(ch * k))
    ys, xs = P["ys"], P["xs"]
    h = P["h"]

    over = np.zeros(mask.shape, bool)
    over[ys[h > P["zmax"]], xs[h > P["zmax"]]] = True
    vis = visible_mask(mask, P["fx"], P["fy"])
    hidden = mask.astype(bool) & ~vis

    cls = np.zeros(mask.shape, np.uint8)          # 0 fondo, 1 ok, 2 oculto, 3 excede
    cls[mask.astype(bool)] = 1
    cls[hidden if check is None else check["loose_img"] & ~check["mask"].astype(bool)] = 2
    cls[over] = 3
    if check is not None and check["modified"]:           # `mask` ya es la reparada
        cls[cv2.dilate(check["added"].astype(np.uint8), np.ones((3, 3), np.uint8)) > 0] = 4
        cls[check["removed"]] = 5
    elif check is not None:
        cls[check["loose_img"]] = 2
    pad = np.zeros((ch, cw), np.uint8)
    sx0, sy0 = max(x0, 0), max(y0, 0)
    sx1, sy1 = min(x1, mask.shape[1]), min(y1, mask.shape[0])
    pad[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = cls[sy0:sy1, sx0:sx1]
    big = cv2.resize(pad, (W, H), interpolation=cv2.INTER_NEAREST)

    img = np.full((H, W, 3), (250, 247, 243), np.uint8)               # BGR, fondo claro
    img[big == 1] = (82, 70, 62)
    img[big == 2] = (40, 140, 245)
    img[big == 3] = (60, 60, 225)
    img[big == 4] = (60, 190, 40)
    img[big == 5] = (200, 40, 220)

    def pt(x, y):
        return int(round((x - x0 + 0.5) * k)), int(round((y - y0 + 0.5) * k))

    fx, fy = P["fx"], P["fy"]
    c = pt(fx, fy)
    px_per_mm = k / P["s_wall"]
    # huella de la lámpara centrada en el LED
    kind, *dims = P["footprint"]
    if kind == "circle":
        cv2.circle(img, c, int(round(dims[0] * px_per_mm)), (200, 120, 30), 2, cv2.LINE_AA)
    else:
        bx, by = dims
        cv2.rectangle(img, (int(c[0] - bx * px_per_mm), int(c[1] - by * px_per_mm)),
                      (int(c[0] + bx * px_per_mm), int(c[1] + by * px_per_mm)), (200, 120, 30), 2, cv2.LINE_AA)
        # sectores: diagonales del LED hacia las esquinas de la caja (el anillo no tiene sectores)
        ca = math.atan2(G.INNER_HALF_Y, G.INNER_HALF_X)
        L = max(W, H) * 1.5
        for s in (1, -1):
            for flip in (0, 1):
                a = ca if s > 0 else -ca
                a = a if not flip else math.pi - a
                e = (int(c[0] + L * math.cos(a)), int(c[1] - L * math.sin(a)))
                cv2.line(img, c, e, (170, 165, 160), 1, cv2.LINE_AA)
    if P.get("base_height", 0) > 0:          # zona que la base deja siempre en sombra
        k_base = P["emitter"] / (P["emitter"] - P["base_height"])
        if kind == "circle":
            cv2.circle(img, c, int(round(P["radius"] * k_base * px_per_mm)), (170, 60, 150), 2, cv2.LINE_AA)
        else:
            ex, ey = G.INNER_HALF_X * k_base * px_per_mm, G.INNER_HALF_Y * k_base * px_per_mm
            cv2.rectangle(img, (int(c[0] - ex), int(c[1] - ey)), (int(c[0] + ex), int(c[1] + ey)),
                          (170, 60, 150), 2, cv2.LINE_AA)
    cv2.circle(img, c, 9, (255, 255, 255), -1, cv2.LINE_AA)
    cv2.circle(img, c, 9, (0, 190, 240), 3, cv2.LINE_AA)
    cv2.drawMarker(img, c, (0, 90, 130), cv2.MARKER_CROSS, 22, 1, cv2.LINE_AA)
    ok, png = cv2.imencode(".png", img)
    return png.tobytes(), dict(x0=x0, y0=y0, cw=cw, ch=ch, W=W, H=H, hidden=float(hidden.sum()) / max(int(mask.sum()), 1))
