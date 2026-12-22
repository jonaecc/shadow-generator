"""Línea de comandos: shadowlamp {generate, simulate, template, calibrate}."""
import argparse
import sys
from pathlib import Path

import numpy as np

from .geometry import Z_MAX as G_ZMAX


def _parse_xy(txt):
    x, y = txt.split(",")
    return float(x), float(y)


def cmd_generate(a):
    from .generate import load_mask
    from . import pipeline as PL
    from .transform import transform, map_point

    mask = load_mask(a.image, invert=a.invert)
    if not mask.any():
        sys.exit("la imagen no tiene silueta (probá --invert si es blanca sobre negro)")
    mask, M = transform(mask, a.rotate, a.flip)
    focal = map_point(M, _parse_xy(a.focal)) if a.focal else None     # --focal va en píxeles de la imagen original
    try:
        P = PL.plan(mask, a.led_height, height_cm=a.height_cm, width_cm=a.width_cm,
                    mm_per_px_wall=a.mm_per_px_wall, focal=focal, max_height=a.max_height,
                    shape=a.shape, radius=a.radius, thickness=a.thickness, base_height=a.base_height,
                    tower_height=a.tower_height, wall_height=a.wall_height)
    except ValueError as e:
        sys.exit(str(e))
    if P["shape"] == "circle":
        print(f"lámpara circular: radio interior {P['radius']:g} mm, espesor de pared {P['thickness']:g} mm")
    else:
        print(f"caja de 4 paredes: espesor de pared {P['thickness']:g} mm")
    print(f"LED emitiendo a {P['emitter']:g} mm de la pared (--led-height {P['L']:g}) | base {P['base_height']:g} mm"
          + ("" if a.no_base else f" | torre {P['tower_height']:g} mm: el soporte y el LED aportan "
                                  f"{P['emitter'] - P['tower_height']:g} mm"))
    print(f"punto focal en píxel ({P['fx']:.0f}, {P['fy']:.0f}) | "
          f"{100*P['score']:.0f} % de la silueta visible desde el LED")
    print(f"figura: {P['w_cm']:.1f} x {P['h_cm']:.1f} cm sobre la pared | {P['s_wall']:.3f} mm/px")
    print(f"altura de pared requerida: {P['need'] - 10:.1f} mm sobre la pared (tope {P['zmax'] - 10:g} mm) | "
          f"{100*P['over']:.2f} % de la silueta excede el tope")
    for kind, msg in PL.warnings(P):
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
    mesh = trimesh.util.concatenate([trimesh.load(f) for f in files])
    img = S.shadow(mesh, a.led_height, half=a.half, N=a.size)
    S.save_preview(img, a.out)
    print(f"{len(files)} archivos -> {a.out}")


def cmd_template(a):
    from .template import make_template
    print(make_template(a.out))


def cmd_calibrate(a):
    import trimesh
    from .generate import load_mask
    from .calibrate import fit
    ref = trimesh.load(a.walls)
    mask = load_mask(a.image)
    Ls = np.arange(a.led_min, a.led_max + 1e-9, a.step)
    for r in fit(ref, mask, Ls):
        fx, fy = r["focal_px"]
        print(f"L={r['L']:6.2f}  IoU={r['iou']:.3f}  escala(z=0)={r['mm_per_px_floor']:.3f} mm/px  LED en píxel ({fx:.0f}, {fy:.0f})")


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
    g.add_argument("--led-height", type=float, default=95.5, help="altura del punto luminoso en coordenadas del modelo (mm): queda a ese valor MENOS 10 de la pared")
    g.add_argument("--base-height", type=float, default=0.0,
                   help="altura (mm desde la pared) de la base o caja que va dentro de las paredes; hasta ahí quedan macizas")
    g.add_argument("--tower-height", type=float, default=None,
                   help="altura (mm desde la pared) de la torre porta LED de Base.STL (por defecto 45)")
    g.add_argument("--focal", help="píxel del LED en la imagen, 'x,y' (por defecto se busca solo)")
    g.add_argument("--height-cm", type=float, help="alto de la figura sobre la pared real")
    g.add_argument("--width-cm", type=float, help="ancho de la figura sobre la pared real")
    g.add_argument("--mm-per-px-wall", type=float, help="escala sobre la pared real")
    g.add_argument("--invert", action="store_true", help="silueta blanca sobre fondo negro")
    tope = g.add_mutually_exclusive_group()
    tope.add_argument("--wall-height", type=float, default=None,
                      help="altura máxima de las paredes, en mm desde la pared (como --max-height, pero en medida real)")
    tope.add_argument("--max-height", type=float, default=None, help="altura máxima de las paredes (mm, z absoluto). Por defecto: 84, o más si la figura lo necesita (máx. LED - 6)")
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

    s = sp.add_parser("simulate", help="simular la sombra de paredes STL")
    s.add_argument("walls", nargs="+", help="archivos STL o carpetas")
    s.add_argument("--led-height", type=float, default=95.5)
    s.add_argument("--half", type=float, default=1000.0, help="semiancho de la ventana (mm)")
    s.add_argument("--size", type=int, default=900, help="píxeles por lado")
    s.add_argument("--out", default="simulacion.png")
    s.set_defaults(fn=cmd_simulate)

    t = sp.add_parser("template", help="plantilla de sectores en blanco")
    t.add_argument("--out", default="plantilla_sectores.png")
    t.set_defaults(fn=cmd_template)

    c = sp.add_parser("calibrate", help="ajustar L y escala contra paredes de referencia")
    c.add_argument("walls", help="STL de referencia (las 4 paredes en un archivo)")
    c.add_argument("image", help="silueta con la que se diseñó")
    c.add_argument("--led-min", type=float, default=93.0)
    c.add_argument("--led-max", type=float, default=98.0)
    c.add_argument("--step", type=float, default=0.5)
    c.set_defaults(fn=cmd_calibrate)

    a = p.parse_args(argv)
    try:
        a.fn(a)
    except (ValueError, FileNotFoundError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
