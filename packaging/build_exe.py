"""Compila el ejecutable con PyInstaller (en la plataforma donde se corre: Windows -> .exe, macOS, Linux).

    pip install -r requirements.txt pyinstaller
    python packaging/build_exe.py

Resultado: dist/ShadowLamp/ShadowLamp(.exe)  (carpeta autocontenida; se puede comprimir y compartir).
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sep = ";" if sys.platform.startswith("win") else ":"

cmd = [
    sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--name", "ShadowLamp",
    "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"), "--specpath", str(ROOT / "build"),
    "--add-data", f"{ROOT / 'shadowlamp' / 'app' / 'static'}{sep}shadowlamp/app/static",
    "--add-data", f"{ROOT / 'shadowlamp' / 'assets'}{sep}shadowlamp/assets",
    "--collect-data", "trimesh",
    "--collect-all", "manifold3d",
    "--collect-all", "embreex",
    "--collect-all", "fast_simplification",
    "--hidden-import", "matplotlib.backends.backend_agg",
    "--exclude-module", "tkinter", "--exclude-module", "PyQt5", "--exclude-module", "PyQt6",
    "--exclude-module", "PySide2", "--exclude-module", "PySide6", "--exclude-module", "IPython",
    "--exclude-module", "pytest", "--exclude-module", "sklearn", "--exclude-module", "pandas",
    "--exclude-module", "cryptography", "--exclude-module", "numba", "--exclude-module", "torch",
    "--exclude-module", "sympy", "--exclude-module", "jupyter", "--exclude-module", "notebook",
    str(ROOT / "run_app.py"),
]
print(" ".join(cmd))
sys.exit(subprocess.call(cmd, cwd=ROOT))
