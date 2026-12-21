"""Girar / espejar la silueta antes de generar (para probar distintas posiciones del personaje)."""
import cv2
import numpy as np


def transform(mask, angle=0.0, flip=False):
    """Devuelve (máscara, M). `angle` en grados, positivo = antihorario visto en la imagen; `flip` espeja de
    izquierda a derecha (antes de girar). El lienzo se agranda para que no se corte nada.
    M es la matriz afín 2x3 que lleva coordenadas (x, y) de la imagen original a la transformada."""
    h, w = mask.shape
    if not flip and abs(angle) < 1e-9:
        return mask, np.array([[1, 0, 0], [0, 1, 0]], float)
    A = np.eye(3)
    if flip:
        A = np.array([[-1, 0, w - 1], [0, 1, 0], [0, 0, 1]], float)
    c = ((w - 1) / 2, (h - 1) / 2)
    R = cv2.getRotationMatrix2D(c, angle, 1.0)
    cos, sin = abs(R[0, 0]), abs(R[0, 1])
    nw, nh = int(np.ceil(round(w * cos + h * sin, 6))), int(np.ceil(round(w * sin + h * cos, 6)))
    R[0, 2] += (nw - 1) / 2 - c[0]
    R[1, 2] += (nh - 1) / 2 - c[1]
    M = np.vstack([R, [0, 0, 1]]) @ A
    out = cv2.warpAffine(mask.astype(np.float32), M[:2], (nw, nh), flags=cv2.INTER_LINEAR, borderValue=0) > 0.5
    return out.astype(np.uint8), M[:2]


def map_point(M, xy):
    x, y = xy
    return float(M[0, 0] * x + M[0, 1] * y + M[0, 2]), float(M[1, 0] * x + M[1, 1] * y + M[1, 2])


def unmap_point(M, xy):
    inv = cv2.invertAffineTransform(np.asarray(M, np.float64))
    return map_point(inv, xy)
