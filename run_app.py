"""Punto de entrada del ejecutable: sin argumentos abre la interfaz; con argumentos funciona como la línea de comandos."""
import sys

if __name__ == "__main__":
    from shadowlamp.cli import main
    argv = sys.argv[1:]
    if not argv:
        argv = ["app"]
    sys.exit(main(argv) or 0)
