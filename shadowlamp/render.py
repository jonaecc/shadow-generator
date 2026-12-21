"""Vista de la caja ensamblada (sin dependencias gráficas: matplotlib + sombreado simple)."""
import numpy as np


def render_box(mesh, path, views=((24, -58), (24, 32)), faces=100000, title=None):
    import fast_simplification as fs
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    v, f = np.asarray(mesh.vertices), np.asarray(mesh.faces)
    if len(f) > faces:
        v, f = fs.simplify(v.astype(np.float32), f.astype(np.int32), target_count=faces)
    tri = v[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    fig = plt.figure(figsize=(6.2 * len(views), 6.2), dpi=100)
    c0, r = v.mean(0), (v.max(0) - v.min(0)).max() / 2
    for i, (el, az) in enumerate(views, 1):
        ax = fig.add_subplot(1, len(views), i, projection="3d")
        a = np.radians(az); e = np.radians(el)
        light = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])
        shade = 0.55 + 0.45 * np.clip(np.abs(n @ light), 0, 1)
        col = np.c_[shade * 0.42, shade * 0.46, shade * 0.55, np.ones(len(shade))]
        ax.add_collection3d(Poly3DCollection(tri, facecolors=col, edgecolors="none"))
        ax.set_xlim(c0[0] - r, c0[0] + r); ax.set_ylim(c0[1] - r, c0[1] + r); ax.set_zlim(c0[2] - r, c0[2] + r)
        ax.set_box_aspect((1, 1, 1)); ax.view_init(el, az); ax.set_axis_off()
    if title:
        fig.suptitle(title, fontweight="bold")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path
