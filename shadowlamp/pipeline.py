"""Flujo completo silueta -> caja (compartido por la línea de comandos y la aplicación)."""
from pathlib import Path

import numpy as np

from . import geometry as G
from .generate import find_focal, required_heights, generate
from .transform import transform, map_point

DEFAULT_ZMAX = G.Z_MAX
MIN_PRINTABLE = 1.2      # mm: por debajo de esto el aviso de pared frágil


def prepare(mask, angle=0.0, flip=False):
    """Aplica giro/espejo. Devuelve (máscara transformada, matriz M original->transformada)."""
    return transform(mask, angle, flip)


def plan(mask, L, height_cm=None, width_cm=None, mm_per_px_wall=None, focal=None, max_height=None, grid=15,
         shape="box", radius=None, thickness=None):
    """Calcula tamaño, punto focal y verificaciones de viabilidad SIN generar mallas (rápido).
    `focal` en píxeles de `mask` (None = automático). Lanza ValueError si falta algo.
    shape: "box" (4 láminas) o "circle" (anillo de radio interior `radius` mm). thickness: espesor de pared en mm."""
    shape, radius, thickness = G.resolve_lamp(shape, radius, thickness)
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        raise ValueError("la imagen no tiene silueta (probá invertir los colores)")
    bw, bh = int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)
    if focal is not None:
        fx, fy = float(focal[0]), float(focal[1])
        from .generate import focal_score
        score = float(focal_score(mask, fx, fy))
    else:
        fx, fy, score = find_focal(mask, grid=grid)
    if mm_per_px_wall:
        s_wall = float(mm_per_px_wall)
    elif height_cm:
        s_wall = height_cm * 10.0 / bh
    elif width_cm:
        s_wall = width_cm * 10.0 / bw
    else:
        raise ValueError("indicá el tamaño de la sombra (alto o ancho en cm)")
    s_floor = G.to_floor_scale(s_wall, L)
    h, rho = required_heights(mask, L, s_floor, fx, fy, radius=radius)
    ok = np.isfinite(h)
    need = float(h[ok].max()) if ok.any() else 0.0
    if max_height is None:
        zmax = float(max(DEFAULT_ZMAX, np.ceil((need + 0.3) * 2) / 2))   # sube el tope de a 0,5 mm si hace falta
        raised = zmax > DEFAULT_ZMAX
        if zmax > L - 6:
            zmax, raised = DEFAULT_ZMAX, False
    else:
        zmax, raised = float(max_height), False
    over = float((h > zmax).mean())
    return dict(L=L, fx=fx, fy=fy, score=score, s_wall=s_wall, s_floor=s_floor, bw=bw, bh=bh,
                w_cm=bw * s_wall / 10, h_cm=bh * s_wall / 10, need=need, zmax=zmax, raised=raised, over=over,
                h=h, rho=rho, xs=xs, ys=ys, area=int(len(xs)),
                shape=shape, radius=radius, thickness=thickness, footprint=G.footprint(shape, radius, thickness))


def warnings(P):
    w = []
    if P["over"] > 0.001:
        w.append(("err", f"El {100*P['over']:.1f} % de la silueta necesita paredes más altas que {P['zmax']:.1f} mm "
                         f"(máx. necesario {P['need']:.1f} mm): reducí el tamaño o subí el LED."))
    if P["score"] < 0.90:
        w.append(("info", f"Hasta el {100*(1-P['score']):.0f} % de la silueta queda detrás de huecos vistos desde el LED (naranja). "
                          "Es un tope: solo son piezas flotantes si no se conectan con el resto por los costados; "
                          "el número real se cuenta al generar (el modelo original de Zoro tiene 41 % así y 0 piezas flotantes)."))
    if P["thickness"] < MIN_PRINTABLE:
        w.append(("info", f"Espesor de {P['thickness']:g} mm: es menos de 3 perímetros de una boquilla de 0,4 mm, "
                          "la pared quedará frágil (conviene 1,2 mm o más)."))
    if P["raised"]:
        w.append(("info", f"Se sube el tope de las paredes a {P['zmax']:.1f} mm (la figura necesita {P['need']:.1f} mm; "
                          "el modelo de referencia llega a 83)."))
    return w


def at_floor(mesh):
    """Copia de la malla bajada Z_BASE mm: en el modelo la lámpara apoya en z = Z_BASE (plano de proyección de las
    paredes), pero al exportar se coloca sobre z = 0, igual que la base de referencia (z 0 a 45 mm)."""
    m = mesh.copy()
    m.apply_translation([0.0, 0.0, -G.Z_BASE])
    return m


def build(mask, P, out, resolution=0.25, faces=150000, box=True, keep_floating=False, preview=True,
          log=print, progress=None, base=True):
    """Genera las paredes, ensambla la caja y escribe los archivos en `out`. Devuelve un dict con el resumen.
    base=True añade la base (placa + poste roscado del LED): `Base.STL` y la caja/anillo ya unido a ella."""
    from . import simulate as S
    from .assemble import assemble, attach_base
    from .base import build_base
    from .render import render_box

    def step(p, msg):
        if progress:
            progress(p, msg)
        log(msg)

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    L = P["L"]
    circle = P["shape"] == "circle"
    label = "Lampara circular" if circle else "Caja ensamblada"
    step(0.02, ("Generando la lámpara circular" if circle else "Generando las 4 paredes") + " (puede tardar uno o dos minutos)...")
    W = generate(mask, L, P["s_floor"], P["fx"], P["fy"], h=resolution, zmax=P["zmax"],
                 target_faces=None if faces is None else faces,
                 shape=P["shape"], radius=P["radius"], thickness=P["thickness"])
    res = dict(files=[], floating=0, iou=None, box=None, empty=[], ungrounded=False)
    for name, (mesh, info) in W.items():
        if mesh is None:
            res["empty"].append(name)
            log(f"  {name:10s} SIN MATERIAL: no hay silueta que proyectar en esta pared, así que no se genera")
            continue
        fl = f" | PIEZAS FLOTANTES: {info['floating']} ({info['floating_volumes_mm3']} mm³)" if info["floating"] else ""
        log(f"  {name:10s} {info['faces']:7d} caras | aristas abiertas {info['open_edges']} | no-manifold {info['non_manifold']}{fl}")
    meshes = {n: m for n, (m, _) in W.items() if m is not None}
    if not meshes:
        raise ValueError("la silueta no genera ninguna pared: el punto focal (LED) está demasiado lejos de la figura "
                         "o la figura quedó fuera de las paredes. Probá mover el punto focal hacia el cuerpo.")
    sim = list(meshes.values())
    step(0.60, "Ensamblando la lámpara..." if circle else "Ensamblando la caja...")
    if box:
        R = assemble(meshes, prune=not keep_floating)
        meshes, bx = R["walls"], R["box"]
        sim = [bx]
        at_floor(bx).export(out / f"{label}.STL")
        res["files"].append(f"{label}.STL")
        shown = bx
        if base:
            bs, binfo = build_base(P["shape"], P["radius"], P["thickness"])
            at_floor(bs).export(out / "Base.STL")
            res["files"].append("Base.STL")
            shown, how = attach_base(bx, bs)
            at_floor(shown).export(out / f"{label} con base.STL")
            res["files"].append(f"{label} con base.STL")
            nb = len(shown.split(only_watertight=False))
            res["base"] = dict(watertight=bool(bs.is_watertight), cable_slot=binfo["cable_slot"], post_top_z=binfo["post_top"] - G.Z_BASE,
                               with_base_bodies=nb, with_base_watertight=bool(shown.is_watertight))
            log(f"base: placa de {binfo['plate']:g} mm + poste roscado hasta z = {binfo['post_top'] - G.Z_BASE:.0f} mm | "
                f"unida a la {'lámpara' if circle else 'caja'}: {nb} cuerpo(s), cerrada={shown.is_watertight}")
            if not binfo["cable_slot"]:
                log("AVISO: el radio es muy chico para el agujero del cable de la base: se omite.")
        b = shown.bounds
        what = (f"Lámpara circular: Ø {b[1][0]-b[0][0]:.0f} mm exterior, pared de {P['thickness']:g} mm"
                if circle else f"Caja ensamblada: {b[1][0]-b[0][0]:.0f} x {b[1][1]-b[0][1]:.0f} mm de base, pared de {P['thickness']:g} mm")
        render_box(at_floor(shown), out / f"{label} vista.png", title=f"{what}{', con base' if base else ''}, hasta z = {b[1][2] - G.Z_BASE:.0f} mm")
        res["files"].append(f"{label} vista.png")
        res["ungrounded"] = bool(R["ungrounded"])
        if R["ungrounded"]:
            log("AVISO: ninguna pieza apoya en la base de la caja: casi seguro el LED quedó fuera de la figura. "
                "Movelo hacia el cuerpo (punto focal manual) antes de imprimir.")
        res["box"] = dict(bodies=R["bodies"], watertight=bool(bx.is_watertight), volume_cm3=R["volume"] / 1000, method=R["method"])
        log(f"{'lámpara' if circle else 'caja'} ensamblada: {R['bodies']} cuerpo(s), cerrada={bx.is_watertight}, {R['volume']/1000:.1f} cm³ ({R['method']})")
        if R["floating"]:
            (out / "Opcional").mkdir(exist_ok=True)
            for i, f in enumerate(R["floating"], 1):
                nm = f"Pieza flotante {i} ({abs(f.volume):.0f} mm3, z {f.bounds[0][2] - G.Z_BASE:.0f}-{f.bounds[1][2] - G.Z_BASE:.0f}).STL"
                at_floor(f).export(out / "Opcional" / nm)
                res["files"].append("Opcional/" + nm)
            res["floating"] = len(R["floating"])
            log(f"AVISO: {len(R['floating'])} pieza(s) flotante(s) quedaron fuera de la caja (no se imprimen en el aire); "
                "están en Opcional/ en su posición, por si querés pegarlas a mano.")
    if base and not box:
        bs, _ = build_base(P["shape"], P["radius"], P["thickness"])
        at_floor(bs).export(out / "Base.STL")
        res["files"].append("Base.STL")
    for name, mesh in meshes.items():
        if circle and box:
            continue                                  # la lámpara circular es una sola pieza: ya está exportada arriba
        fn = f"{label}.STL" if circle else f"Pared {name}.STL"
        at_floor(mesh).export(out / fn)
        res["files"].append(fn)
    if preview:
        step(0.80, "Simulando la sombra...")
        half = float(np.ceil(max(300.0, min(1500.0, 1.2 * float(np.nanmax(P["rho"])))) / 50) * 50)
        sh = S.shadow(sim, L, half=half, N=900, footprint=P["footprint"])
        tg = S.mask_on_grid(mask, P["s_floor"], P["fx"], P["fy"], half=half, N=900, L=L, footprint=P["footprint"])
        S.save_preview(sh, out / "simulacion.png")
        res["files"].append("simulacion.png")
        res["iou"] = S.iou(sh, tg)
        log(f"coincidencia de la sombra simulada con la silueta (IoU): {res['iou']:.3f}")
    step(1.0, "Listo.")
    return res
