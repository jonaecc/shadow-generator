"""Constantes geométricas de la caja de referencia (120 x 150 mm exteriores, láminas de 3 mm).

Sistema de coordenadas del modelo (el mismo del STL original). Es interno: la línea de comandos y la aplicación
piden y muestran todas las alturas desde la pared, y convierten con model_z().
  - El LED está sobre el eje, en (0, 0, L).
  - La caja apoya en la pared a z = WALL_PLANE_Z (10 mm).
  - Las láminas arrancan en z = Z_BASE y suben hasta Z_MAX como máximo.
"""
import numpy as np

WALL_PLANE_Z = 10.0
Z_BASE = 10.0
Z_MAX = 84.0
DEFAULT_LED_HEIGHT = 85.5          # mm desde la pared, calibrado con el modelo de ejemplo (ver docs/METODO.md)

INNER_HALF_X = 57.0                # semiancho interior (caras internas de las láminas izquierda/derecha)
INNER_HALF_Y = 72.0                # semialto interior (caras internas de las láminas superior/inferior)

REFERENCE_THICKNESS = 3.0          # mm, espesor de la caja de referencia (la base original calza con este valor)
DEFAULT_THICKNESS = 2.0            # mm, espesor de pared por defecto
MIN_THICKNESS, MAX_THICKNESS = 0.4, 20.0
DEFAULT_RADIUS = 50.0              # mm, radio INTERIOR por defecto de la lámpara circular
MIN_RADIUS, MAX_RADIUS = 20.0, 150.0
SHAPES = ("box", "circle")


def plates(thickness=DEFAULT_THICKNESS):
    """Las 4 láminas de la caja. La cara interior queda fija (57 / 72 mm del LED) y el material crece hacia afuera,
    así que el espacio libre para el LED y la sombra proyectada no dependen del espesor.
    nombre: (eje de profundidad, signo, d_in, d_out, eje lateral, u0, u1)"""
    a, b, t = INNER_HALF_X, INNER_HALF_Y, float(thickness)
    return {
        "izquierda": (0, -1, a, a + t, 1, -(b + t), b + t),
        "derecha":   (0, +1, a, a + t, 1, -(b + t), b + t),
        "superior":  (1, +1, b, b + t, 0, -a, a),
        "inferior":  (1, -1, b, b + t, 0, -a, a),
    }


PLATES = plates()                  # con el espesor por defecto
BOX_HALF = (INNER_HALF_X + REFERENCE_THICKNESS, INNER_HALF_Y + REFERENCE_THICKNESS)   # (60, 75): huella de referencia


def resolve_lamp(shape="box", radius=None, thickness=None):
    """Valida y completa los parámetros de la lámpara. Devuelve (forma, radio interior o None, espesor)."""
    if shape not in SHAPES:
        raise ValueError(f"forma desconocida '{shape}' (usá 'box' o 'circle')")
    t = DEFAULT_THICKNESS if thickness is None else float(thickness)
    if not MIN_THICKNESS <= t <= MAX_THICKNESS:
        raise ValueError(f"el espesor de pared debe estar entre {MIN_THICKNESS} y {MAX_THICKNESS} mm")
    r = None
    if shape == "circle":
        r = DEFAULT_RADIUS if radius is None else float(radius)
        if not MIN_RADIUS <= r <= MAX_RADIUS:
            raise ValueError(f"el radio interior debe estar entre {MIN_RADIUS} y {MAX_RADIUS} mm")
    return shape, r, t


def model_z(height):
    """Altura medida desde la pared -> z del modelo."""
    return height + WALL_PLANE_Z


def base_scale(L, base_height):
    """Factor por el que se agranda, en el plano z = 0, la zona que tapa una base de `base_height` mm
    (medida desde la pared): el rayo LED -> P cruza la cara interior a esa altura o por debajo."""
    return L / (L - Z_BASE - base_height)


def footprint(shape="box", radius=None, thickness=DEFAULT_THICKNESS):
    """Huella exterior de la lámpara sobre la pared: ('rect', semiancho, semialto) o ('circle', radio)."""
    if shape == "circle":
        return ("circle", float(radius if radius is not None else DEFAULT_RADIUS) + thickness)
    return ("rect", INNER_HALF_X + thickness, INNER_HALF_Y + thickness)


def corner_angle_deg(a=INNER_HALF_X, b=INNER_HALF_Y):
    """Ángulo (desde el eje horizontal) de la diagonal LED -> esquina de la caja.
    Las paredes superior/inferior cubren (180 - 2*phi) grados; las laterales, 2*phi."""
    return float(np.degrees(np.arctan2(b, a)))


def to_floor_scale(s_wall, L, plane=WALL_PLANE_Z):
    """mm/px medidos sobre la pared real (z = plane)  ->  mm/px en el plano z = 0 que usa el cálculo."""
    return s_wall * L / (L - plane)


def to_wall_scale(s_floor, L, plane=WALL_PLANE_Z):
    """Inversa de to_floor_scale."""
    return s_floor * (L - plane) / L
