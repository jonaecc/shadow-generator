"""Silueta -> 4 paredes (óptica geométrica, fuente puntual).

Idea: un punto P de la lámina es SÓLIDO si el rayo LED -> P aterriza, en el plano z = 0,
dentro de la silueta. El rayo aterriza en Q = (Px, Py) * L / (L - Pz).
Se construye un campo escalar (distancia con signo de la silueta evaluada en Q) y se extrae la superficie con
marching cubes sobre una lámina un poco más grande que la real. Después se recorta con la lámina EXACTA (booleana):
así las caras y aristas salen planas y rectas, sin los chaflanes que deja marching cubes cuando la superficie cae
sobre nodos de la grilla. El bisel del borde superior aparece solo: es la superficie reglada formada por las
rectas desde el LED.
"""
import cv2
import numpy as np
import trimesh
from scipy import ndimage
from skimage import measure

from . import geometry as G
from . import solids
from .geometry import (Z_BASE, Z_MAX, INNER_HALF_X, INNER_HALF_Y)

MIN_PIECE_MM3 = 0.2          # tras recortar, los fragmentos de menos volumen son ruido de marching cubes


# ----------------------------------------------------------------------------- entrada
def load_mask(path, invert=False, threshold=128, min_component=30):
    """Lee una imagen y devuelve la silueta como máscara uint8 (1 = sombra).
    Respeta el canal alfa si la imagen lo trae. Descarta motas de menos de `min_component` px."""
    im = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if im is None:
        raise FileNotFoundError(path)
    if im.ndim == 3 and im.shape[2] == 4:
        gray = cv2.cvtColor(im[:, :, :3], cv2.COLOR_BGR2GRAY)
        alpha = im[:, :, 3]
        dark = (gray < threshold) & (alpha > 128) if alpha.min() < 255 else (gray < threshold)
    else:
        gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) if im.ndim == 3 else im
        dark = gray < threshold
    if invert:
        dark = ~dark
    mask = dark.astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask)
    keep = np.zeros_like(mask)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] >= min_component:
            keep[lab == i] = 1
    return keep


def signed_distance(mask, blur=1.0, subpixel=1.5):
    """Distancia con signo en píxeles (positiva dentro de la silueta). `blur` suaviza el ruido del borde.

    La transformada de distancia de una máscara binaria sale cuantizada por los píxeles del borde. Cerca del LED un
    píxel de silueta equivale a más de 0,5 mm de altura de pared, y esos saltos se ven como escalones en Z. Por eso,
    cerca del borde se reemplaza por la distancia sub-píxel (G - 0,5) / |grad G| de la silueta suavizada con
    sigma = `subpixel` px. Esa fórmula solo es fiable cerca del cruce por cero (G satura lejos), así que se usa plena
    hasta 0,7·sigma y se apaga a 1,5·sigma; más lejos (donde solo importa el signo) queda la transformada.
    `subpixel=0` devuelve la distancia binaria clásica."""
    m = mask.astype(np.float32)
    mb = (cv2.GaussianBlur(m, (0, 0), blur) > 0.5) if blur > 0 else m > 0.5
    mb = mb.astype(np.uint8)
    far = (cv2.distanceTransform(mb, cv2.DIST_L2, 5) - cv2.distanceTransform(1 - mb, cv2.DIST_L2, 5)).astype(np.float32)
    if subpixel <= 0:
        return far
    Gs = cv2.GaussianBlur(m, (0, 0), subpixel)
    gy, gx = np.gradient(Gs)
    near = np.clip((Gs - 0.5) / np.maximum(np.hypot(gx, gy), 1e-3), -4 * subpixel, 4 * subpixel)
    w = np.clip((1.5 * subpixel - np.abs(far)) / (0.8 * subpixel), 0, 1)
    w = w * w * (3 - 2 * w)                                  # smoothstep: empalme continuo con la transformada
    return (w * near + (1 - w) * far).astype(np.float32)


# ----------------------------------------------------------------------------- diagnóstico
def required_heights(mask, L, s_floor, fx, fy, a=INNER_HALF_X, b=INNER_HALF_Y, radius=None):
    """Altura de pared (z, en mm) que necesita cada píxel de sombra: h = L * (1 - r / rho),
    con rho la distancia horizontal del píxel al LED y r la distancia a la que el rayo cruza la pared.
    Caja: r depende del acimut (láminas a `a` y `b`). Lámpara circular (`radius` dado): r = radius en todas las direcciones."""
    ys, xs = np.nonzero(mask)
    X = (xs - fx) * s_floor
    Y = -(ys - fy) * s_floor
    rho = np.hypot(X, Y)
    if radius is not None:
        r = np.full(rho.shape, float(radius))
    else:
        c, s_ = np.abs(X) / np.maximum(rho, 1e-9), np.abs(Y) / np.maximum(rho, 1e-9)
        side = np.abs(Y) * a <= np.abs(X) * b           # |tan(theta)| <= b/a -> láminas laterales
        r = np.where(side, a / np.maximum(c, 1e-9), b / np.maximum(s_, 1e-9))
    h = np.where(rho > r, L * (1 - r / np.maximum(rho, 1e-9)), -np.inf)
    return h, rho


def _ray_samples(mask, fx, fy, n_angles=360, n_rho=500, rmax=None):
    H, W = mask.shape
    if rmax is None:
        ys, xs = np.nonzero(mask)
        rmax = float(np.hypot(xs.max() - xs.min(), ys.max() - ys.min()))
    th = np.linspace(0, 2 * np.pi, n_angles, endpoint=False)
    rr = np.linspace(0, rmax, n_rho)
    px = np.clip(np.round(fx + np.outer(np.cos(th), rr)).astype(int), 0, W - 1)
    py = np.clip(np.round(fy - np.outer(np.sin(th), rr)).astype(int), 0, H - 1)
    return mask[py, px].astype(np.int8), rr


def focal_score(mask, fx, fy, **kw):
    """Fracción (0..1) del ÁREA de la silueta que ve el LED sin ningún hueco de por medio.
    El resto queda 'detrás' de un hueco radial y solo se puede proyectar con piezas flotantes."""
    if not mask[int(round(fy)), int(round(fx))]:
        return 0.0
    ray, rr = _ray_samples(mask, fx, fy, **kw)
    total = float((ray * rr).sum())                       # peso rho ~ área
    first = float((np.cumprod(ray, axis=1) * rr).sum())  # tramo oscuro que arranca en el LED
    return first / max(total, 1e-9)


def find_focal(mask, grid=15, **ray_kw):
    """Busca el píxel del LED que deja la mayor parte de la silueta conectada (sin huecos radiales).
    Búsqueda en dos niveles. Devuelve (fx, fy, puntaje); entre puntos empatados elige el más central
    del conjunto empatado."""
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()

    Hh, Ww = mask.shape

    def scan(fxs, fys):
        fxs, fys = np.clip(fxs, 0, Ww - 1), np.clip(fys, 0, Hh - 1)
        return [(focal_score(mask, fx, fy, **ray_kw), float(fx), float(fy)) for fy in fys for fx in fxs
                if mask[int(round(fy)), int(round(fx))]]

    def core(cands):
        top = max(c[0] for c in cands)
        best = np.array([c for c in cands if c[0] >= top - 0.01])
        cx, cy = best[:, 1].mean(), best[:, 2].mean()
        i = int(np.argmin((best[:, 1] - cx) ** 2 + (best[:, 2] - cy) ** 2))
        return top, best[i, 1], best[i, 2]

    cands = scan(np.linspace(x0, x1, grid), np.linspace(y0, y1, grid))
    if not cands:
        raise ValueError("no se encontró un punto focal dentro de la silueta")
    top, bx, by = core(cands)
    step = max(x1 - x0, y1 - y0) / (grid - 1)
    fine = scan(np.linspace(bx - 2 * step, bx + 2 * step, 17), np.linspace(by - 2 * step, by + 2 * step, 17))
    if fine:
        top, bx, by = core(cands + fine)
    return float(bx), float(by), float(top)


# ----------------------------------------------------------------------------- paredes
def _wall_volume(plate, SD, L, s, fx, fy, h, z0, zmax, sigma, forced=None):
    """Campo f de la lámina en una grilla (u, d, z). Se deja SIN recortar dentro de una caja ampliada `2h` por cada lado
    (fuera vale -1): recortar el campo con la distancia a las caras (min) lo satura cerca de ellas y falsea la
    interpolación de marching cubes (el borde superior bajaba ~0,2 mm con celdas de 0,5 mm). La caja exacta se aplica
    después con una booleana (ver `_plate_box`)."""
    ax, sg, d0, d1, lat, u0, u1 = plate
    g, m = 3 * h, 2 * h                       # extensión de la grilla y margen de la caja ampliada
    us = np.arange(u0 - g, u1 + g + 1e-6, h)
    ds = np.arange(d0 - g, d1 + g + 1e-6, h)
    zs = np.arange(z0 - g, zmax + g + 1e-6, h)
    U, D = np.meshgrid(us, ds, indexing="ij")
    sdv = np.empty((len(us), len(ds), len(zs)), np.float32)
    for k, z in enumerate(zs):
        if z >= L - 1e-3:
            sdv[:, :, k] = -50
            continue
        mag = L / (L - z)
        xy = np.zeros((*U.shape, 2))
        xy[..., ax] = sg * D
        xy[..., lat] = U
        col = fx + xy[..., 0] * mag / s
        row = fy - xy[..., 1] * mag / s
        sdv[:, :, k] = ndimage.map_coordinates(SD, [row, col], order=1, mode="constant", cval=-200.0) * s / mag
        if forced is not None:      # zona de la base: sólido si el rayo aterriza en este rectángulo, sin mirar la silueta
            inside_base = np.minimum(forced[0] - np.abs(xy[..., 0]) * mag, forced[1] - np.abs(xy[..., 1]) * mag)
            sdv[:, :, k] = np.maximum(sdv[:, :, k], inside_base / mag)
    if sigma > 0:
        sdv = ndimage.gaussian_filter(sdv, sigma)
    inside = (((us >= u0 - m) & (us <= u1 + m))[:, None, None] & ((ds >= d0 - m) & (ds <= d1 + m))[None, :, None]
              & ((zs >= z0 - m) & (zs <= zmax + m))[None, None, :])
    return np.where(inside, sdv, np.float32(-1.0)), (us, ds, zs, ax, sg, lat)


def _plate_box(plate, z0, zmax):
    """Caja exacta de la lámina (Manifold) en coordenadas del mundo."""
    ax, sg, d0, d1, lat, u0, u1 = plate
    lo, hi = np.zeros(3), np.zeros(3)
    lo[ax], hi[ax] = sorted((sg * d0, sg * d1))
    lo[lat], hi[lat] = u0, u1
    lo[2], hi[2] = z0, zmax
    return solids.box(lo, hi)


def _to_mesh(vol, grid, h):
    us, ds, zs, ax, sg, lat = grid
    v, f, _, _ = measure.marching_cubes(vol, level=0.0, spacing=(h, h, h))
    v[:, 0] += us[0]
    v[:, 1] += ds[0]
    v[:, 2] += zs[0]
    xyz = np.zeros_like(v)
    xyz[:, ax] = sg * v[:, 1]
    xyz[:, lat] = v[:, 0]
    xyz[:, 2] = v[:, 2]
    m = trimesh.Trimesh(xyz, f, process=False)
    if m.volume < 0:
        m.invert()
    return m


def _empty():
    return None, dict(faces=0, faces_raw=0, bodies_total=0, empty=True, floating=0, floating_volumes_mm3=[],
                      open_edges=0, non_manifold=0)


def _postprocess(m, min_faces, target_faces, solid=None):
    """Limpia la malla cruda de marching cubes: descarta fragmentos, recorta con el sólido exacto `solid`
    (Manifold), decima si hace falta, repara y mide. -> (malla, info)."""
    parts = sorted(m.split(only_watertight=False), key=lambda p: -len(p.faces))
    kept = [p for p in parts if len(p.faces) >= min_faces]
    if not kept:
        return _empty()
    info = dict(faces_raw=len(m.faces), bodies_total=len(parts), clipped=False)
    m = trimesh.util.concatenate(kept)
    m.remove_unreferenced_vertices()
    m.merge_vertices()
    if solid is not None:
        clipped, status = solids.clip(m, solid)
        if status == "empty":                        # el campo no cae dentro de la lámina: nada que proyectar
            return _empty()
        m, info["clipped"] = clipped, status == "ok"
        parts = sorted([p for p in m.split(only_watertight=False) if abs(p.volume) >= MIN_PIECE_MM3],
                       key=lambda p: -abs(p.volume))
    else:
        parts = sorted([p for p in m.split(only_watertight=False) if len(p.faces) >= min_faces],
                       key=lambda p: -len(p.faces))
    if not parts:
        return _empty()
    m = trimesh.util.concatenate(parts)
    m.remove_unreferenced_vertices()
    if target_faces and len(m.faces) > target_faces:
        m = m.simplify_quadric_decimation(face_count=target_faces)
        m.merge_vertices()
        parts = sorted([p for p in m.split(only_watertight=False) if len(p.faces) >= 8], key=lambda p: -len(p.faces))
        m = trimesh.util.concatenate(parts)
        m.remove_unreferenced_vertices()
    trimesh.repair.fix_normals(m)
    if m.volume < 0:
        m.invert()
    _, c = np.unique(m.edges_sorted, axis=0, return_counts=True)
    info.update(empty=False, faces=len(m.faces), floating=len(parts) - 1,
                floating_volumes_mm3=[round(float(p.volume), 1) for p in parts[1:]],
                open_edges=int((c == 1).sum()), non_manifold=int((c > 2).sum()))
    return m, info


def build_wall(name, SD, L, s, fx, fy, h=0.25, z0=Z_BASE, zmax=Z_MAX, sigma=0.5, min_faces=400, target_faces=None,
               thickness=G.DEFAULT_THICKNESS, forced=None):
    """Genera una pared. Devuelve (malla, info). `s` = mm/px en el plano z = 0.
    Si la silueta no cae en esta pared (no hay nada que proyectar) devuelve (None, info con empty=True)."""
    plate = G.plates(thickness)[name]
    vol, grid = _wall_volume(plate, SD, L, s, fx, fy, h, z0, zmax, sigma, forced)
    if float(vol.max()) <= 0:            # ningún punto de la lámina es sólido
        return _empty()
    return _postprocess(_to_mesh(vol, grid, h), min_faces, target_faces, _plate_box(plate, z0, zmax))


# ----------------------------------------------------------------------------- lámpara circular
def _ring_volume(SD, L, s, fx, fy, h, z0, zmax, sigma, r0, r1, forced=None):
    """Campo escalar del anillo r0 <= r <= r1 en una grilla (theta, r, z). Mismo criterio que las láminas:
    un punto es sólido si el rayo LED -> P cae dentro de la silueta. Theta es periódico (se cierra con una columna extra)."""
    g, m = 3 * h, 2 * h                       # extensión de la grilla y margen de la pieza ampliada (ver _wall_volume)
    rs = np.arange(r0 - g, r1 + g + 1e-6, h)
    zs = np.arange(z0 - g, zmax + g + 1e-6, h)
    n_th = max(64, int(np.ceil(2 * np.pi * 0.5 * (r0 + r1) / h)))      # paso de arco ~ h a mitad del espesor
    th = np.arange(n_th) * (2 * np.pi / n_th)
    cs, sn = np.cos(th)[:, None], np.sin(th)[:, None]
    X, Y = cs * rs[None, :], sn * rs[None, :]
    sdv = np.empty((n_th, len(rs), len(zs)), np.float32)
    for k, z in enumerate(zs):
        if z >= L - 1e-3:
            sdv[:, :, k] = -50
            continue
        mag = L / (L - z)
        col = fx + X * mag / s
        row = fy - Y * mag / s
        sdv[:, :, k] = ndimage.map_coordinates(SD, [row, col], order=1, mode="constant", cval=-200.0) * s / mag
        if forced is not None:
            sdv[:, :, k] = np.maximum(sdv[:, :, k], (forced - np.hypot(X, Y) * mag) / mag)
    if sigma > 0:
        sdv = ndimage.gaussian_filter(sdv, sigma, mode=("wrap", "nearest", "nearest"))
    inside = (((rs >= r0 - m) & (rs <= r1 + m))[None, :, None] & ((zs >= z0 - m) & (zs <= zmax + m))[None, None, :])
    vol = np.where(inside, sdv, np.float32(-1.0))
    return np.concatenate([vol, vol[:1]], axis=0), (th[1] if n_th > 1 else 0.0, rs, zs, n_th)


def _ring_to_mesh(vol, grid):
    dth, rs, zs, n_th = grid
    v, f, _, _ = measure.marching_cubes(vol, level=0.0)
    ang, r, z = v[:, 0] * dth, rs[0] + v[:, 1] * (rs[1] - rs[0]), zs[0] + v[:, 2] * (zs[1] - zs[0])
    m = trimesh.Trimesh(np.c_[r * np.cos(ang), r * np.sin(ang), z], f, process=False)
    m.merge_vertices()          # cierra la costura theta = 0 / 2*pi ANTES de separar cuerpos (si no, una pieza que la cruce se parte en dos)
    if m.volume < 0:
        m.invert()
    return m


def build_ring(SD, L, s, fx, fy, radius, thickness=G.DEFAULT_THICKNESS, h=0.25, z0=Z_BASE, zmax=Z_MAX, sigma=0.5,
               min_faces=400, target_faces=None, forced=None):
    """Genera la lámpara circular: un anillo de radio interior `radius` y espesor `thickness` (crece hacia afuera).
    Devuelve (malla, info) igual que build_wall."""
    vol, grid = _ring_volume(SD, L, s, fx, fy, h, z0, zmax, sigma, radius, radius + thickness, forced)
    if float(vol.max()) <= 0:
        return _empty()
    segments = int(min(max(720, grid[3]), 3600))
    return _postprocess(_ring_to_mesh(vol, grid), min_faces, target_faces,
                        solids.annulus(radius, radius + thickness, z0, zmax, segments))


def generate(mask, L, s_floor, fx, fy, blur=1.0, shape="box", radius=None, thickness=None, base_height=0.0, **kw):
    """Genera la lámpara. `s_floor` = mm/px en el plano z = 0 (ver geometry.to_floor_scale).
    shape="box": las 4 paredes {izquierda, derecha, superior, inferior}. shape="circle": un anillo {"circular"}
    de radio interior `radius` mm. `thickness` = espesor de pared en mm (cara interior fija, crece hacia afuera).
    `base_height` = altura en mm (desde la pared) de la base que hay dentro de las paredes: hasta ahí las paredes
    quedan macizas (con el borde biselado hacia el LED) y la silueta solo se recorta por encima.
    Devuelve {nombre: (malla, info)}."""
    shape, radius, thickness = G.resolve_lamp(shape, radius, thickness)
    pad = 800
    SD = signed_distance(np.pad(mask, pad), blur)
    forced = None
    if base_height > 0:
        k = G.base_scale(L, base_height)
        forced = radius * k if shape == "circle" else (G.INNER_HALF_X * k, G.INNER_HALF_Y * k)
    if shape == "circle":
        return {"circular": build_ring(SD, L, s_floor, fx + pad, fy + pad, radius, thickness, forced=forced, **kw)}
    return {n: build_wall(n, SD, L, s_floor, fx + pad, fy + pad, thickness=thickness, forced=forced, **kw)
            for n in G.PLATES}
