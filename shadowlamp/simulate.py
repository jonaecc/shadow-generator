"""Simulación por trazado de rayos: fuente puntual en (0, 0, L), paredes opacas, pared de la habitación en z = 0.
Es óptica geométrica pura (sin difracción ni penumbra)."""
import cv2
import numpy as np
import trimesh

from .geometry import BOX_HALF, WALL_PLANE_Z


def combine(meshes):
    """Acepta una malla, una lista de mallas o un dict {nombre: malla} y devuelve una sola malla."""
    if isinstance(meshes, trimesh.Trimesh):
        return meshes
    items = list(meshes.values()) if isinstance(meshes, dict) else list(meshes)
    return trimesh.util.concatenate(items)


def to_model_coords(mesh):
    """Lleva unas paredes a las coordenadas del cálculo (pared en z = WALL_PLANE_Z). Los STL que exporta el programa
    apoyan en z = 0; los del modelo original, en z = 10. Devuelve (malla, True si hubo que subirla)."""
    if mesh.bounds[0][2] >= WALL_PLANE_Z / 2:
        return mesh, False
    mesh = mesh.copy()
    mesh.apply_translation([0.0, 0.0, WALL_PLANE_Z])
    return mesh, True


def box_shadow_mask(X, Y, L, footprint=None):
    """Huella de la lámpara proyectada sobre el plano z = 0 desde el LED: la lámpara apoya en z = WALL_PLANE_Z,
    así que su sombra cubre la huella ampliada por L / (L - WALL_PLANE_Z). Sin esto, la simulación deja pasar
    luz por debajo de las paredes (entre z = 0 y 10), que en la lámpara real no existe.
    `footprint`: ('rect', semiancho, semialto) o ('circle', radio), ver geometry.footprint (por defecto la caja de 120 x 150)."""
    k = L / (L - WALL_PLANE_Z) if L else 1.0
    kind, *dims = footprint if footprint is not None else ("rect", *BOX_HALF)
    if kind == "circle":
        return X ** 2 + Y ** 2 <= (dims[0] * k) ** 2
    return (np.abs(X) <= dims[0] * k) & (np.abs(Y) <= dims[1] * k)


def grid(half=1000.0, N=900):
    xs = np.linspace(-half, half, N)
    return np.meshgrid(xs, xs[::-1])          # +Y hacia arriba


def shadow(meshes, L, half=1000.0, N=900, fill_box=True, led_xy=(0.0, 0.0), chunk=400_000, footprint=None):
    """Devuelve una imagen bool (N x N): True donde hay sombra en el plano z = 0 (ventana de +-half mm).
    `fill_box` marca como sombra la huella de la caja (ver box_shadow_mask)."""
    mesh = combine(meshes)
    X, Y = grid(half, N)
    tgt = np.stack([X.ravel(), Y.ravel(), np.zeros(X.size)], 1)
    o = np.array([led_xy[0], led_xy[1], L], float)
    hit = np.zeros(len(tgt), bool)
    for a in range(0, len(tgt), chunk):
        d = tgt[a:a + chunk] - o
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        hit[a:a + chunk] = mesh.ray.intersects_any(np.tile(o, (len(d), 1)), d)
    img = hit.reshape(N, N)
    if fill_box:
        img |= box_shadow_mask(X, Y, L, footprint)
    return img


def mask_on_grid(mask, s_floor, fx, fy, half=1000.0, N=900, fill_box=True, L=None, footprint=None):
    """Coloca la silueta (en píxeles) sobre la misma grilla en mm que usa `shadow`."""
    X, Y = grid(half, N)
    mx = (fx + X / s_floor).astype(np.float32)
    my = (fy - Y / s_floor).astype(np.float32)
    img = cv2.remap(mask.astype(np.uint8), mx, my, cv2.INTER_NEAREST, borderValue=0).astype(bool)
    if fill_box:
        img |= box_shadow_mask(X, Y, L, footprint)
    return img


def iou(a, b, rows=None):
    if rows is not None:
        a, b = a[:rows], b[:rows]
    return float((a & b).sum() / max((a | b).sum(), 1))


def save_preview(img, path):
    """Guarda la sombra como PNG (negro = sombra)."""
    cv2.imwrite(str(path), (~img * 255).astype(np.uint8))
