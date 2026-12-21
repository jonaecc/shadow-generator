"""Calibración: dado un juego de paredes de referencia (STL) y la silueta con la que se diseñó,
busca la altura del LED (L), la escala (mm/px) y el píxel donde cae el LED que mejor las hacen coincidir."""
import cv2
import numpy as np

from .simulate import shadow
from .geometry import BOX_HALF


def best_match(S, mask, scales, pad=120):
    """Mejor encaje (IoU) de la silueta escalada sobre la sombra simulada S. Devuelve (iou, factor, x0, y0)."""
    Sp = np.pad(S.astype(np.float32), pad)
    sS = float(S.sum())
    best = (0.0, None, None, None)
    for f in scales:
        T = (cv2.resize(mask.astype(np.uint8), None, fx=f, fy=f, interpolation=cv2.INTER_AREA) > 0.5).astype(np.float32)
        if T.shape[0] > Sp.shape[0] or T.shape[1] > Sp.shape[1]:
            continue
        r = cv2.matchTemplate(Sp, T, cv2.TM_CCORR)
        _, _, _, (x0, y0) = cv2.minMaxLoc(r)
        inter = float(r[y0, x0])
        iou = inter / (sS + T.sum() - inter)
        if iou > best[0]:
            best = (iou, float(f), x0 - pad, y0 - pad)
    return best


def fit(ref_mesh, mask, L_values, half=1000.0, N=900, scales=None, rows_up=None):
    """Para cada L: simula la sombra de `ref_mesh` y ajusta la silueta. Devuelve una lista de dicts ordenada por L."""
    px = 2 * half / N
    scales = np.arange(0.40, 1.05, 0.01) if scales is None else scales
    out = []
    for L in L_values:
        S = shadow(ref_mesh, L, half=half, N=N)
        iou, f, x0, y0 = best_match(S, mask, scales)
        if f is None:
            continue
        out.append(dict(L=float(L), iou=iou, mm_per_px_floor=f * px,
                        focal_px=((N / 2 - x0) / f, (N / 2 - y0) / f)))
    return out
