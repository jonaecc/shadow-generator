"""Clasifica una silueta según su dificultad para convertirse en STL y repara las que tienen arreglo.

Idea: cada punto de la pared es sólido si el rayo LED -> punto cae dentro de la silueta, así que la lámpara
"desenrollada" (perímetro x altura) es una deformación continua de la imagen. Qué queda en el aire se puede
saber ahí, en 2D y en milisegundos, sin generar mallas: es flotante todo lo que no llega a la fila de abajo.

Categorías:
  directa    sin piezas sueltas ni uniones más finas que MIN_NECK_MM
  reparable  se arregla agregando pocos puentes (se modifica la imagen de entrada)
  no_apta    haría falta cambiar demasiado el dibujo
"""
import math

import cv2
import numpy as np
from scipy import ndimage

from . import geometry as G

RES = 0.2              # mm por celda de la pared desenrollada
MIN_NECK_MM = 0.8      # una unión más fina que esto no se imprime (2 perímetros de boquilla 0,4)
WARN_NECK_MM = 1.2     # entre los dos valores se imprime, pero queda frágil (solo aviso)
BRIDGE_MM = 1.8        # ancho de los puentes que se agregan
MIN_ISLAND_MM2 = 1.0   # menos que esto es ruido (el generador lo descarta)
ERASE_MM2 = 6.0        # islas más chicas que esto se borran en vez de puentearlas

# límites para considerar que la reparación es "leve" (ajustables)
MAX_BRIDGES = 10
MAX_LOOSE_FRAC = 0.15  # fracción de la sombra que estaba suelta
MAX_CHANGE_FRAC = 0.05  # píxeles agregados + borrados, respecto de la silueta
MAX_COVERED_FRAC = 0.02  # al buscar el LED: cuánto dibujo claro puede quedar tapado por la propia lámpara
MAX_THIN_FRAC = 0.08     # fracción de la sombra hecha de líneas más finas que MIN_NECK_MM (se desarman al generar)
MAX_SIDE = 1000          # el diagnóstico trabaja con la silueta reducida a este tamaño

LABELS = {"directa": "Lista para generar", "reparable": "Reparable (la imagen se modifica)",
          "no_apta": "No apta: no es físicamente imprimible sin cambiar el diseño"}


# ----------------------------------------------------------------------------- geometría
def _perimeter(P):
    """Longitud (mm) de la cara interior de la lámpara."""
    if P["shape"] == "circle":
        return 2 * math.pi * P["radius"]
    return 4 * (G.INNER_HALF_X + G.INNER_HALF_Y)


def _wall_xy(u, P):
    """Punto (x, y) de la cara interior a distancia `u` del recorrido (antihorario, periódico)."""
    if P["shape"] == "circle":
        t = u / P["radius"]
        return P["radius"] * np.cos(t), P["radius"] * np.sin(t)
    a, b = G.INNER_HALF_X, G.INNER_HALF_Y
    cuts = [2 * b, 2 * b + 2 * a, 4 * b + 2 * a]
    side = np.searchsorted(cuts, u, side="right")
    x = np.choose(side, [np.full(u.shape, a), a - (u - cuts[0]), np.full(u.shape, -a), -a + (u - cuts[2])])
    y = np.choose(side, [-b + u, np.full(u.shape, b), b - (u - cuts[1]), np.full(u.shape, -b)])
    return x, y


def _xy_to_u(X, Y, P):
    """Dirección (X, Y) desde el LED -> (distancia horizontal r hasta la pared, posición u en el recorrido)."""
    rho = np.maximum(np.hypot(X, Y), 1e-9)
    if P["shape"] == "circle":
        R = P["radius"]
        return np.full(X.shape, R), (np.arctan2(Y, X) % (2 * math.pi)) * R
    a, b = G.INNER_HALF_X, G.INNER_HALF_Y
    t = 1.0 / np.maximum(np.maximum(np.abs(X) / a, np.abs(Y) / b), 1e-12)   # factor hasta la cara del rectángulo
    x, y = X * t, Y * t
    lat = np.abs(X) / a >= np.abs(Y) / b
    u = np.where(lat, np.where(X >= 0, y + b, 2 * b + 2 * a + (b - y)),
                 np.where(Y >= 0, 2 * b + (a - x), 4 * b + 2 * a + (x + a)))
    return rho * t, u % _perimeter(P)


def unroll(mask, P):
    """Pared desenrollada: bool [filas z (0 = base), columnas u]. Hasta la altura de la base es maciza."""
    L, s = P["L"], P["s_floor"]
    nu = int(round(_perimeter(P) / RES))
    nz = max(int(math.ceil((P["zmax"] - G.Z_BASE) / RES)), 1)
    u = (np.arange(nu) + 0.5) * (_perimeter(P) / nu)
    z = G.Z_BASE + (np.arange(nz) + 0.5) * RES
    x, y = _wall_xy(u, P)
    mag = (L / (L - z))[:, None]
    mx = (P["fx"] + x[None, :] * mag / s).astype(np.float32)
    my = (P["fy"] - y[None, :] * mag / s).astype(np.float32)
    soft = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 1.0)
    wall = cv2.remap(soft, mx, my, cv2.INTER_LINEAR, borderValue=0) > 0.5
    wall[z <= G.Z_BASE + P["base_height"]] = True          # mismo criterio que `generate(base_height=...)`
    return wall


def image_to_wall(shape, P):
    """Para cada píxel de la imagen: índice (fila, columna) en la pared desenrollada y máscara `on` de los
    píxeles cuyo valor decide la pared (por encima de la base y dentro del tope de altura)."""
    H, W = shape
    L, s = P["L"], P["s_floor"]
    yy, xx = np.mgrid[0:H, 0:W]
    X = (xx - P["fx"]) * s
    Y = -(yy - P["fy"]) * s
    r, u = _xy_to_u(X, Y, P)
    rho = np.maximum(np.hypot(X, Y), 1e-9)
    z = L * (1 - r / rho)
    on = (z >= G.Z_BASE + P["base_height"]) & (z <= P["zmax"])
    nu = int(round(_perimeter(P) / RES))
    nz = max(int(math.ceil((P["zmax"] - G.Z_BASE) / RES)), 1)
    row = np.clip(((z - G.Z_BASE) / RES).astype(int), 0, nz - 1)
    col = (u / (_perimeter(P) / nu)).astype(int) % nu
    return row, col, on


# ----------------------------------------------------------------------------- análisis de la pared
def _label(a):
    """Componentes conexas con la columna 0 pegada a la última (la pared da la vuelta)."""
    lab, n = ndimage.label(a, structure=np.ones((3, 3)))
    parent = np.arange(n + 1)

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for dz in (-1, 0, 1):
        left, right = lab[:, 0], np.roll(lab[:, -1], dz)
        for p, q in zip(left[(left > 0) & (right > 0)], right[(left > 0) & (right > 0)]):
            rp, rq = root(p), root(q)
            if rp != rq:
                parent[rq] = rp
    lut = np.array([root(i) for i in range(n + 1)])
    return lut[lab]


def _open(a, width_mm):
    """Apertura morfológica: elimina todo lo más fino que `width_mm`. La base cuenta como material."""
    k = int(round(width_mm / RES)) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    pad = np.pad(a.astype(np.uint8), ((0, 0), (k, k)), mode="wrap")
    pad = np.pad(pad, ((k, k), (0, 0)), mode="constant")
    pad[:k] = 1
    out = cv2.morphologyEx(pad, cv2.MORPH_OPEN, kernel)
    return out[k:-k, k:-k].astype(bool) & a


def _loose(a):
    """Etiquetas y lista (etiqueta, área mm²) de los cuerpos que no llegan a la base."""
    lab = _label(a)
    ids, counts = np.unique(lab[lab > 0], return_counts=True)
    grounded = set(np.unique(lab[0]))
    out = [(int(i), float(c) * RES * RES) for i, c in zip(ids, counts)
           if i not in grounded and c * RES * RES >= MIN_ISLAND_MM2]
    return lab, out


def analyze(mask, P, warn=True):
    """Diagnóstico sin modificar nada."""
    wall = unroll(mask, P)
    lab, loose = _loose(wall)
    opened = _open(wall, MIN_NECK_MM)
    lab_o, loose_o = _loose(opened)
    # cuello fino: cuerpo que solo se suelta al quitar lo más fino que MIN_NECK_MM
    loose_ids = np.array([i for i, _ in loose], int)
    weak = [(i, a) for i, a in loose_o if not np.isin(lab[lab_o == i], loose_ids).any()]

    row, col, on = image_to_wall(mask.shape, P)
    sil = mask.astype(bool) & on
    total = max(int(sil.sum()), 1)
    bad = np.isin(lab, loose_ids) | np.isin(lab_o, np.array([i for i, _ in weak], int))
    bad_img = sil & bad[row, col]
    fragile = 0
    if warn:
        lab_w, loose_w = _loose(_open(wall, WARN_NECK_MM))
        fragile = max(len(loose_w) - len(loose_o), 0)
    thin = wall & ~opened
    return dict(thin_frac=float((sil & thin[row, col]).sum()) / total, pieces=len(loose), necks=len(weak), fragile=fragile, loose_frac=float(bad_img.sum()) / total,
                loose_img=bad_img, wall=wall)


def corner_pieces(wall, P):
    """Partes que en la caja armada se sostienen, pero en la pared suelta (un STL por pared) quedan en el aire."""
    if P["shape"] == "circle":
        return 0
    a, b = G.INNER_HALF_X, G.INNER_HALF_Y
    cut = wall.copy()
    for u in (0, 2 * b, 2 * b + 2 * a, 4 * b + 2 * a):                      # las 4 esquinas
        cut[:, int(round(u / RES)) % wall.shape[1]] = False
    return max(len(_loose(cut)[1]) - len(_loose(wall)[1]), 0)


# ----------------------------------------------------------------------------- reparación
def _bridge_wall(wall, max_bridges):
    """Une cada isla a lo que apoya en la base con el puente más corto (preferentemente vertical, que se
    imprime sin soportes). Devuelve (puentes, borrado, cantidad de puentes, quedan_sueltas)."""
    work = wall.copy()
    bridges = np.zeros_like(wall)
    erased = np.zeros_like(wall)
    lab, loose = _loose(work)
    for i, area in loose:
        if area < ERASE_MM2:
            erased |= lab == i
    work &= ~erased
    nu = wall.shape[1]
    width = max(int(round(BRIDGE_MM / RES)), 2)
    count = 0
    while True:
        opened = _open(work, MIN_NECK_MM)
        lab, loose = _loose(opened)
        lab_raw, loose_raw = _loose(work)
        seen = {int(v) for i, _ in loose for v in np.unique(lab_raw[lab == i])}
        extra = [i for i, _ in loose_raw if i not in seen]                   # islas enteras finas
        targets = np.isin(lab, [i for i, _ in loose]) | np.isin(lab_raw, extra)
        if not targets.any():
            return bridges, erased, count, False
        if count >= max_bridges:
            return bridges, erased, count, True
        core = np.isin(lab, np.unique(lab[0])) & (lab > 0)
        core = np.concatenate([core, core, core], axis=1)
        base = np.zeros((1, core.shape[1]), bool) | True                     # la base también sirve de apoyo
        core = np.concatenate([base, core], axis=0)
        dist, (ir, ic) = ndimage.distance_transform_edt(~core, sampling=(1.0, 1.8), return_indices=True)
        tz, tu = np.nonzero(targets)
        k = int(np.argmin(dist[tz + 1, tu + nu]))
        z0, u0 = int(tz[k]), int(tu[k])
        z1, u1 = int(ir[z0 + 1, u0 + nu]) - 1, int(ic[z0 + 1, u0 + nu]) - nu
        # prolonga los extremos para que el puente se meta dentro de ambas piezas
        d = np.array([u1 - u0, z1 - z0], float)
        d /= max(np.linalg.norm(d), 1e-9)
        ext = width
        p0 = (u0 + nu - d[0] * ext, z0 - d[1] * ext)
        p1 = (u1 + nu + d[0] * ext, z1 + d[1] * ext)
        canvas = np.zeros((wall.shape[0], 3 * nu), np.uint8)
        cv2.line(canvas, (int(round(p0[0])), int(round(p0[1]))), (int(round(p1[0])), int(round(p1[1]))), 1, width)
        line = (canvas[:, :nu] | canvas[:, nu:2 * nu] | canvas[:, 2 * nu:]).astype(bool)
        bridges |= line
        work |= line
        count += 1


def repair(mask, P, max_bridges=60, passes=3):
    """Devuelve (máscara reparada, info). No cambia tamaño, LED ni punto focal."""
    out = mask.astype(np.uint8).copy()
    row, col, on = image_to_wall(mask.shape, P)
    total = 0
    pending = True
    for _ in range(passes):
        bridges, erased, n, pending = _bridge_wall(unroll(out, P), max_bridges - total)
        if not n and not erased.any():
            break
        total += n
        add = (bridges[row, col] & on).astype(np.uint8)
        add = cv2.dilate(add, np.ones((3, 3), np.uint8)).astype(bool)        # sobrevive al suavizado del borde
        rem = erased[row, col] & on
        out[add] = 1
        out[rem & ~add] = 0
        if pending:
            break
    after = analyze(out, P)
    added = (out == 1) & (mask == 0)
    removed = (out == 0) & (mask == 1)
    change = float(added.sum() + removed.sum()) / max(int(mask.sum()), 1)
    return out, dict(bridges=total, added=added, removed=removed, change_frac=change,
                     ok=not pending and after["pieces"] == 0 and after["necks"] == 0, pieces_left=after["pieces"])


# ----------------------------------------------------------------------------- clasificación
def classify(mask, P):
    """Clasifica la silueta para un plan `P` (ver pipeline.plan). Devuelve dict con:
    category, label, reasons, mask (la que conviene generar), modified, added/removed (cambios) y métricas."""
    a = analyze(mask, P)
    res = dict(category="directa", reasons=[], mask=mask, modified=False, pieces=a["pieces"], necks=a["necks"],
               fragile=a["fragile"], loose_frac=a["loose_frac"], thin_frac=a["thin_frac"], bridges=0, change_frac=0.0, added=None, removed=None,
               loose_img=a["loose_img"])
    if a["thin_frac"] > MAX_THIN_FRAC:
        res["category"] = "no_apta"
        res["reasons"].append(f"El {100 * a['thin_frac']:.0f} % de la sombra son líneas demasiado finas para imprimirse "
                              "(se desarman): engrosá el dibujo o hacé la sombra más chica.")
        if a["pieces"]:
            res["reasons"].append(f"{a['pieces']} pieza(s) quedarían en el aire.")
    elif a["pieces"] == 0 and a["necks"] == 0:
        res["reasons"].append("No hay piezas sueltas ni uniones débiles.")
    else:
        if a["pieces"]:
            res["reasons"].append(f"{a['pieces']} pieza(s) quedarían en el aire.")
        if a["necks"]:
            res["reasons"].append(f"{a['necks']} parte(s) unidas por menos de {MIN_NECK_MM:g} mm.")
        hopeless = a["loose_frac"] > MAX_LOOSE_FRAC
        fixed = info = None
        if not hopeless:
            fixed, info = repair(mask, P, max_bridges=MAX_BRIDGES)
        if hopeless:
            res["category"] = "no_apta"
            res["reasons"].append(f"El {100 * a['loose_frac']:.0f} % de la sombra no tiene apoyo "
                                  f"(límite {100 * MAX_LOOSE_FRAC:.0f} %).")
        elif not info["ok"]:
            res["category"] = "no_apta"
            res["reasons"].append(f"No alcanza con {MAX_BRIDGES} puentes: el diseño tiene demasiadas islas.")
        elif info["change_frac"] > MAX_CHANGE_FRAC:
            res["category"] = "no_apta"
            res["reasons"].append(f"Habría que cambiar el {100 * info['change_frac']:.1f} % del dibujo "
                                  f"(límite {100 * MAX_CHANGE_FRAC:.0f} %).")
        else:
            res.update(category="reparable", mask=fixed, modified=True, bridges=info["bridges"],
                       change_frac=info["change_frac"], added=info["added"], removed=info["removed"])
            res["reasons"].append(f"LA IMAGEN SE MODIFICÓ: {info['bridges']} puente(s), "
                                  f"{100 * info['change_frac']:.2f} % del dibujo cambiado.")
    if res["category"] == "directa" and a["fragile"]:
        res["reasons"].append(f"Ojo: {a['fragile']} unión(es) de menos de {WARN_NECK_MM:g} mm, imprimí con cuidado.")
    if res["category"] != "no_apta":
        n = corner_pieces(unroll(res["mask"], P), P)
        if n:
            res["reasons"].append(f"Imprimí la caja ensamblada: en las paredes sueltas, {n} parte(s) quedarían sin apoyo "
                                  "(se sostienen solo por la esquina).")
    if P["over"] > 0.001:
        res["reasons"].append(f"El {100 * P['over']:.1f} % de la silueta supera el alto de pared: reducí el tamaño.")
    res["label"] = LABELS[res["category"]]
    return res


# ----------------------------------------------------------------------------- posición del LED
def _covered(mask, P):
    """Dibujo CLARO que la propia lámpara tapa (y vuelve sombra), relativo al área de la silueta."""
    kind, *dims = P["footprint"]
    k = P["L"] / (P["L"] - G.WALL_PLANE_Z) / P["s_floor"]                   # mm de huella -> px
    hx = int(math.ceil(dims[0] * k))
    hy = int(math.ceil(dims[-1] * k))
    xx = np.arange(-hx, hx + 1)
    yy = np.arange(-hy, hy + 1)[:, None]
    inside = (xx ** 2 + yy ** 2 <= hx ** 2) if kind == "circle" else np.ones((len(yy), len(xx)), bool)
    col = np.round(P["fx"]).astype(int) + xx
    row = np.round(P["fy"]).astype(int) + yy[:, 0]
    H, W = mask.shape
    sub = np.zeros(inside.shape, bool)
    okr, okc = (row >= 0) & (row < H), (col >= 0) & (col < W)
    sub[np.ix_(okr, okc)] = mask[np.ix_(row[okr], col[okc])] > 0
    return float((inside & ~sub).sum()) / max(int(mask.sum()), 1)


def _lost_frac(mask, P):
    """Dibujo claro que la base convierte en sombra (fuera de la huella), relativo al área de la silueta."""
    return P["lost_cm2"] * 100 / max(float(mask.sum()) * P["s_wall"] ** 2, 1e-9)


def _led_cost(mask, P, center):
    a = analyze(mask, P, warn=False)
    n = a["pieces"] + a["necks"]
    covered = _covered(mask, P) + _lost_frac(mask, P)
    dist = math.hypot(P["fx"] - center[0], P["fy"] - center[1])
    return (P["over"] > 0.001, covered > MAX_COVERED_FRAC, a["loose_frac"] > MAX_LOOSE_FRAC, n > 0,
            round(a["loose_frac"] + covered, 3), n, dist)


def find_led(mask, make_plan, start):
    """Busca dónde poner el LED para que queden menos piezas sueltas. `make_plan(focal)` devuelve un plan.
    Devuelve el plan elegido (puede ser `start`)."""
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    center = ((x0 + x1) / 2, (y0 + y1) / 2)
    best, best_cost = start, _led_cost(mask, start, center)

    def scan(fxs, fys):
        nonlocal best, best_cost
        for fy in fys:
            for fx in fxs:
                P = make_plan((float(np.clip(fx, x0, x1)), float(np.clip(fy, y0, y1))))
                if P["over"] > 0.001:
                    continue
                c = _led_cost(mask, P, center)
                if c < best_cost:
                    best, best_cost = P, c

    scan(np.linspace(x0, x1, 9)[1:-1], np.linspace(y0, y1, 13)[1:-1])
    dx, dy = (x1 - x0) / 24, (y1 - y0) / 36
    bx, by = best["fx"], best["fy"]
    scan([bx - dx, bx, bx + dx], [by - dy, by, by + dy])
    return best


def _low_loss_focals(mask, P, limit=40):
    """Posiciones del punto focal (dentro de la silueta) en las que la base tapa menos dibujo claro.
    Misma zona que `pipeline.lost_light_cm2`, calculada de una vez para todas las posiciones con una convolución."""
    from .pipeline import LOST_TOL_CM2

    s, t = P["s_wall"], P["thickness"]
    k = P["emitter"] / (P["emitter"] - P["base_height"])
    circle = P["shape"] == "circle"
    a, b = (P["radius"], P["radius"]) if circle else (G.INNER_HALF_X, G.INNER_HALF_Y)
    hx, hy = int(a * k / s), int(b * k / s)
    X, Y = np.meshgrid(np.arange(-hx, hx + 1) * s, np.arange(-hy, hy + 1) * s)
    if circle:
        rho = np.hypot(X, Y)
        zone = (rho <= a * k) & (rho > a + t)
    else:
        zone = (np.abs(X) > a + t) | (np.abs(Y) > b + t)
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    light = np.pad(1.0 - (mask[y0:y1, x0:x1] > 0).astype(np.float32), ((hy, hy), (hx, hx)), constant_values=1.0)
    lost = cv2.filter2D(light, -1, zone.astype(np.float32))[hy:hy + y1 - y0, hx:hx + x1 - x0] * s * s / 100
    step = max(1, int(max(x1 - x0, y1 - y0) / 90))
    inside = mask[y0:y1:step, x0:x1:step] > 0
    if not inside.any():
        return []
    values = lost[::step, ::step]
    best = max(float(values[inside].min()) * 1.15, LOST_TOL_CM2)
    rows, cols = np.nonzero(inside & (values <= best))
    pick = np.unique(np.linspace(0, len(rows) - 1, min(limit, len(rows))).astype(int))
    return [(float(x0 + cols[i] * step), float(y0 + rows[i] * step)) for i in pick]


def _rank(mask, P, res):
    """Orden de preferencia: que sea imprimible; después, que la sombra difiera lo menos posible de la imagen.
    En una "no apta" no se cambia nada del dibujo, así que lo que difiere es lo que queda sin apoyo."""
    bad = res["category"] == "no_apta"
    differs = res["loose_frac"] if bad else res["change_frac"]
    return (bad, differs + _lost_frac(mask, P), res["category"] != "directa", res["loose_frac"])


def _avoid_base(mask, make_plan, P, res):
    """Busca un punto focal que la base afecte menos. Devuelve (P, resultado), los mismos si no mejora."""
    ys, xs = np.nonzero(mask)
    center = ((xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2)
    plans = [make_plan(f) for f in _low_loss_focals(mask, P)]
    plans = sorted((Q for Q in plans if Q["over"] <= 0.001), key=lambda Q: _led_cost(mask, Q, center))
    for Q in plans[:2]:
        other = classify(mask, Q)
        if other["category"] != "no_apta" and _rank(mask, Q, other) < _rank(mask, P, res):
            P, res = Q, other
    return P, res


def evaluate(mask, L, focal=None, **plan_kw):
    """Igual que `_evaluate`, pero con las imágenes grandes trabaja sobre una copia reducida y devuelve
    los cambios llevados a la resolución original."""
    from .pipeline import plan

    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        raise ValueError("la imagen no tiene silueta (probá invertir los colores)")
    k = MAX_SIDE / (max(np.ptp(xs), np.ptp(ys)) + 1)
    if k >= 1:
        return _evaluate(mask, L, focal, **plan_kw)
    small = (cv2.resize(mask.astype(np.float32), None, fx=k, fy=k, interpolation=cv2.INTER_AREA) > 0.5).astype(np.uint8)
    kw = dict(plan_kw)
    if kw.get("mm_per_px_wall"):
        kw["mm_per_px_wall"] /= k
    P, res = _evaluate(small, L, None if focal is None else (focal[0] * k, focal[1] * k), **kw)

    size = (mask.shape[1], mask.shape[0])
    up = lambda a: cv2.resize(a.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST) > 0
    out = mask.astype(np.uint8).copy()
    if res["modified"]:
        res["added"], res["removed"] = up(res["added"]) & (mask == 0), up(res["removed"]) & (mask == 1)
        out[res["added"]] = 1
        out[res["removed"]] = 0
    res["mask"], res["loose_img"] = out, up(res["loose_img"]) & (mask > 0)
    full = focal if focal is not None else (P["fx"] / k, P["fy"] / k)
    return plan(out, L, focal=full, **plan_kw), res


def _evaluate(mask, L, focal=None, **plan_kw):
    """Plan + clasificación. Con el LED automático, si la posición habitual da problemas busca una mejor.
    Devuelve (P, resultado); `resultado["mask"]` es la silueta que hay que generar con el plan `P`."""
    from .pipeline import LOST_TOL_CM2, plan

    P = plan(mask, L, focal=focal, **plan_kw)
    res = classify(mask, P)
    moved = False
    if focal is None and (res["category"] != "directa" or P["over"] > 0.001 or P["lost_cm2"] > LOST_TOL_CM2):
        Q = find_led(mask, lambda f: plan(mask, L, focal=f, **plan_kw), P)
        if Q is not P:
            other = classify(mask, Q)
            if _rank(mask, Q, other) < _rank(mask, P, res) or P["over"] > 0.001:
                P, res, moved = Q, other, True
    if focal is None and P["lost_cm2"] > LOST_TOL_CM2:
        Q, other = _avoid_base(mask, lambda f: plan(mask, L, focal=f, **plan_kw), P, res)
        if Q is not P:
            P, res, moved = Q, other, True
    res["led_moved"] = moved
    if moved:
        res["reasons"].append("El punto focal se movió a una posición con mejor apoyo o menos dibujo tapado.")
    if res["modified"]:                                   # el plan debe describir la silueta que se va a generar
        P = plan(res["mask"], L, focal=(P["fx"], P["fy"]), **plan_kw)
    if P["lost_cm2"] > LOST_TOL_CM2:
        res["reasons"].append(f"La base tapa {P['lost_cm2']:.1f} cm² que el dibujo quiere iluminados: saldrán en sombra.")
    return P, res


def comparison_image(mask, res):
    """BGR: silueta original en gris oscuro; verde = agregado, magenta = borrado, rojo = suelto sin arreglo."""
    img = np.full((*mask.shape, 3), 255, np.uint8)
    img[mask > 0] = (60, 60, 60)
    if res["modified"]:
        k = np.ones((3, 3), np.uint8)
        img[cv2.dilate(res["added"].astype(np.uint8), k) > 0] = (60, 190, 40)
        img[res["removed"]] = (200, 40, 220)
    elif res["category"] == "no_apta":
        img[res["loose_img"]] = (50, 50, 230)
    return img
