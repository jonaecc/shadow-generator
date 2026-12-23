"""Línea de comandos: shadowlamp {generate, classify, simulate, template, calibrate}."""
import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

from . import geometry as G


def _parse_xy(txt):
    x, y = txt.split(",")
    return float(x), float(y)


def _print_check(res):
    print(f"categoría: {res['label']}")
    for r in res["reasons"]:
        print(f"  - {r}")


def _drawer(a):
    from . import drawer
    if a.drawer:                                     # --drawer STL ya implica la base con cajón
        return drawer.load(a.drawer)
    return drawer.load() if a.base_type == "cajon" else None


def cmd_classify(a):
    from . import classify as C
    from .generate import load_mask
    from . import pipeline as PL

    for path in a.images:
        print(f"\n== {path}")
        try:
            mask = load_mask(path, invert=a.invert)
            P, res = C.evaluate(mask, G.model_z(a.led_height), height_cm=a.height_cm, shape=a.shape, radius=a.radius,
                                thickness=a.thickness, base_height=a.base_height, wall_height=a.wall_height,
                                drawer=_drawer(a))
        except (ValueError, FileNotFoundError) as e:
            print(f"error: {e}")
            continue
        _print_check(res)
        print(f"  LED en el píxel ({P['fx']:.0f}, {P['fy']:.0f})")
        if P["recommend"]:                                     # la base tapa luz: qué alturas la liberan
            print("  " + next(t for _, t in PL.warnings(P) if t.startswith(("La base de", "El cajón tapa"))))
        if a.out:
            out = Path(a.out)
            out.mkdir(parents=True, exist_ok=True)
            stem = Path(path).stem
            cv2.imwrite(str(out / f"{stem}_cambios.png"), C.comparison_image(mask, res))
            if res["modified"]:
                cv2.imwrite(str(out / f"{stem}_modificada.png"), (res["mask"] == 0).astype(np.uint8) * 255)


def cmd_generate(a):
    from . import classify as C
    from .generate import load_mask
    from . import pipeline as PL
    from .transform import transform, map_point

    mask = load_mask(a.image, invert=a.invert)
    if not mask.any():
        sys.exit("la imagen no tiene silueta (probá --invert si es blanca sobre negro)")
    mask, M = transform(mask, a.rotate, a.flip)
    focal = map_point(M, _parse_xy(a.focal)) if a.focal else None     # --focal va en píxeles de la imagen original
    kw = dict(height_cm=a.height_cm, width_cm=a.width_cm, mm_per_px_wall=a.mm_per_px_wall,
              shape=a.shape, radius=a.radius, thickness=a.thickness, base_height=a.base_height,
              tower_height=a.tower_height, wall_height=a.wall_height)
    check = None
    try:
        kw["drawer"] = _drawer(a)
        L = G.model_z(a.led_height)
        if a.no_check:
            P = PL.plan(mask, L, focal=focal, **kw)
        else:
            P, check = C.evaluate(mask, L, focal=focal, **kw)
    except (ValueError, FileNotFoundError) as e:
        sys.exit(str(e))
    if check:
        _print_check(check)
        if check["category"] == "no_apta" and not a.force:
            out = Path(a.out)
            out.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(out / "cambios.png"), C.comparison_image(mask, check))
            sys.exit(f"No se generó ningún STL (en {out / 'cambios.png'} está en rojo lo que quedaría en el aire). "
                     "Usá --force para generarlo igual.")
        if check["modified"]:
            out = Path(a.out)
            out.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(out / "silueta_modificada.png"), (check["mask"] == 0).astype(np.uint8) * 255)
            cv2.imwrite(str(out / "cambios.png"), C.comparison_image(mask, check))
            print(f"AVISO: se usa una imagen MODIFICADA: {out / 'silueta_modificada.png'} "
                  f"(cambios marcados en {out / 'cambios.png'}: verde = agregado, magenta = borrado)")
            mask = check["mask"]
    if P["shape"] == "circle":
        print(f"lámpara circular: radio interior {P['radius']:g} mm, espesor de pared {P['thickness']:g} mm")
    else:
        print(f"caja de 4 paredes: espesor de pared {P['thickness']:g} mm")
    print(f"LED emitiendo a {P['emitter']:g} mm de la pared | "
          + (f"cajón {P['drawer'].top:g} mm (paredes macizas hasta {P['base_height']:.1f})" if P["drawer"]
             else f"base {P['base_height']:g} mm")
          + ("" if a.no_base and not P["drawer"] else f" | torre {P['tower_height']:g} mm: el soporte y el LED aportan "
                                  f"{P['emitter'] - P['tower_height']:g} mm"))
    print(f"punto focal en píxel ({P['fx']:.0f}, {P['fy']:.0f}) | "
          f"{100*P['score']:.0f} % de la silueta visible desde el LED")
    print(f"figura: {P['w_cm']:.1f} x {P['h_cm']:.1f} cm sobre la pared | {P['s_wall']:.3f} mm/px")
    print(f"altura de pared requerida: {P['need'] - 10:.1f} mm sobre la pared (tope {P['zmax'] - 10:g} mm) | "
          f"{100*P['over']:.2f} % de la silueta excede el tope")
    for kind, msg in (w for w in PL.warnings(P) if not (check and w[1].startswith("Hasta el"))):
        print(("AVISO: " if kind != "info" else "nota: ") + msg)
    PL.build(mask, P, a.out, resolution=a.resolution, faces=None if a.no_decimate else a.faces,
             box=not a.no_box, keep_floating=a.keep_floating, preview=a.preview, base=not a.no_base)


def cmd_simulate(a):
    import trimesh
    from . import simulate as S
    files = []
    for p in a.walls:
        p = Path(p)
        files += sorted(p.glob("*.STL")) + sorted(p.glob("*.stl")) if p.is_dir() else [p]
    mesh, moved = S.to_model_coords(trimesh.util.concatenate([trimesh.load(f) for f in files]))
    L = G.model_z(a.led_height)
    img = S.shadow(mesh, L, half=G.to_floor_scale(a.half, L), N=a.size)
    S.save_preview(img, a.out)
    print(f"LED a {a.led_height:g} mm de la pared | paredes apoyadas en z = {0 if moved else G.WALL_PLANE_Z:g}")
    print(f"{len(files)} archivos -> {a.out}")


def cmd_template(a):
    from .template import make_template
    print(make_template(a.out))


def cmd_calibrate(a):
    import trimesh
    from .generate import load_mask
    from .calibrate import fit
    from .simulate import to_model_coords
    ref, _ = to_model_coords(trimesh.load(a.walls))
    mask = load_mask(a.image)
    heights = np.arange(a.led_min, a.led_max + 1e-9, a.step)
    for r in fit(ref, mask, G.model_z(heights)):
        fx, fy = r["focal_px"]
        print(f"LED a {r['L'] - G.WALL_PLANE_Z:6.2f} mm de la pared  IoU={r['iou']:.3f}  "
              f"escala sobre la pared={G.to_wall_scale(r['mm_per_px_floor'], r['L']):.3f} mm/px  LED en píxel ({fx:.0f}, {fy:.0f})")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "app":
        from .app.server import main as app_main
        return app_main(argv[1:])
    p = argparse.ArgumentParser(prog="shadowlamp", description="Generador de paredes para lámparas de sombra")
    sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("app", help="abrir la interfaz gráfica en el navegador (opciones: --port, --no-browser)")

    g = sp.add_parser("generate", help="silueta (PNG) -> 4 paredes STL")
    g.add_argument("image")
    g.add_argument("--out", default="salida")
    g.add_argument("--led-height", type=float, default=G.DEFAULT_LED_HEIGHT,
                   help="altura del punto luminoso en mm desde la pared (por defecto %(default)s)")
    g.add_argument("--base-height", type=float, default=0.0,
                   help="altura (mm desde la pared) de la base o caja que va dentro de las paredes; hasta ahí quedan macizas")
    g.add_argument("--tower-height", type=float, default=None,
                   help="altura (mm desde la pared) de la torre porta LED de Base.STL (por defecto 45)")
    g.add_argument("--base-type", choices=("placa", "cajon"), default="placa",
                   help="placa = placa de 1 mm con poste (por defecto); cajon = cajón para pilas y electrónica. "
                        "En los dos casos se genera además un STL con las paredes ya unidas")
    g.add_argument("--drawer", metavar="STL", help="usar otro cajón de 120 x 150 en lugar del incluido")
    g.add_argument("--focal", help="píxel del LED en la imagen, 'x,y' (por defecto se busca solo)")
    g.add_argument("--height-cm", type=float, help="alto de la figura sobre la pared real")
    g.add_argument("--width-cm", type=float, help="ancho de la figura sobre la pared real")
    g.add_argument("--mm-per-px-wall", type=float, help="escala sobre la pared real")
    g.add_argument("--invert", action="store_true", help="silueta blanca sobre fondo negro")
    g.add_argument("--wall-height", type=float, default=None,
                   help="altura máxima de las paredes en mm desde la pared (por defecto 74, o más si la figura lo necesita, "
                        "hasta 6 mm por debajo del LED)")
    g.add_argument("--max-height", help=argparse.SUPPRESS)       # opción retirada: solo para explicar el cambio
    g.add_argument("--shape", choices=("box", "circle"), default="box",
                   help="box = caja de 4 paredes (por defecto), circle = lámpara circular de una sola pieza")
    g.add_argument("--radius", type=float, default=None,
                   help="radio INTERIOR de la lámpara circular en mm (por defecto 50; solo con --shape circle)")
    g.add_argument("--thickness", type=float, default=None,
                   help="espesor de las paredes en mm (por defecto 2). La cara interior queda fija; el material crece hacia afuera")
    g.add_argument("--no-base", action="store_true",
                   help="no generar la base (placa de 1 mm + poste roscado para el LED); por defecto se genera y se une a la caja")
    g.add_argument("--rotate", type=float, default=0.0, help="girar la silueta, en grados (positivo = antihorario)")
    g.add_argument("--flip", action="store_true", help="espejar la silueta de izquierda a derecha (antes de girar)")
    g.add_argument("--no-box", action="store_true", help="no armar la caja ensamblada, solo las 4 paredes")
    g.add_argument("--keep-floating", action="store_true", help="no separar las piezas flotantes (por defecto salen aparte en Opcional/)")
    g.add_argument("--resolution", type=float, default=0.25, help="paso de la grilla 3D (mm)")
    g.add_argument("--faces", type=int, default=150000, help="triángulos por pared tras decimar")
    g.add_argument("--no-decimate", action="store_true")
    g.add_argument("--preview", action="store_true", help="simular la sombra de lo generado")
    g.set_defaults(fn=cmd_generate)

    g.add_argument("--force", action="store_true", help="generar aunque la silueta sea 'no apta'")
    g.add_argument("--no-check", action="store_true", help="no clasificar ni reparar la silueta (comportamiento anterior)")

    k = sp.add_parser("classify", help="decir qué siluetas se pueden imprimir (sin generar STL)")
    k.add_argument("images", nargs="+")
    k.add_argument("--led-height", type=float, default=G.DEFAULT_LED_HEIGHT, help="mm desde la pared")
    k.add_argument("--base-height", type=float, default=0.0, help="mm desde la pared")
    k.add_argument("--wall-height", type=float, default=None, help="mm desde la pared")
    k.add_argument("--thickness", type=float, default=None)
    k.add_argument("--radius", type=float, default=None)
    k.add_argument("--base-type", choices=("placa", "cajon"), default="placa")
    k.add_argument("--drawer", metavar="STL", help="usar otro cajón de 120 x 150 en lugar del incluido")
    k.add_argument("--height-cm", type=float, default=77.2)
    k.add_argument("--shape", choices=("box", "circle"), default="box")
    k.add_argument("--invert", action="store_true")
    k.add_argument("--out", help="carpeta donde guardar las imágenes de cambios")
    k.set_defaults(fn=cmd_classify)

    s = sp.add_parser("simulate", help="simular la sombra de paredes STL")
    s.add_argument("walls", nargs="+", help="archivos STL o carpetas")
    s.add_argument("--led-height", type=float, default=G.DEFAULT_LED_HEIGHT, help="mm desde la pared")
    s.add_argument("--half", type=float, default=1000.0, help="semiancho de la ventana sobre la pared (mm)")
    s.add_argument("--size", type=int, default=900, help="píxeles por lado")
    s.add_argument("--out", default="simulacion.png")
    s.set_defaults(fn=cmd_simulate)

    t = sp.add_parser("template", help="plantilla de sectores en blanco")
    t.add_argument("--out", default="plantilla_sectores.png")
    t.set_defaults(fn=cmd_template)

    c = sp.add_parser("calibrate", help="ajustar L y escala contra paredes de referencia")
    c.add_argument("walls", help="STL de referencia (las 4 paredes en un archivo)")
    c.add_argument("image", help="silueta con la que se diseñó")
    c.add_argument("--led-min", type=float, default=83.0, help="mm desde la pared")
    c.add_argument("--led-max", type=float, default=88.0, help="mm desde la pared")
    c.add_argument("--step", type=float, default=0.5)
    c.set_defaults(fn=cmd_calibrate)

    a = p.parse_args(argv)
    if getattr(a, "max_height", None) is not None:
        p.error("--max-height ya no existe: usá --wall-height, en mm desde la pared (el valor anterior menos 10)")
    try:
        a.fn(a)
    except (ValueError, FileNotFoundError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
