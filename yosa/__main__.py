"""Arranque: `python -m yosa`"""

import argparse
import json
import sys
import threading
import urllib.request
import webbrowser

from . import VERSION, bd, copias, servidor


def ya_abierta(url):
    try:
        with urllib.request.urlopen(url + "/api/estado", timeout=2) as r:
            return json.load(r).get("version", "")
    except Exception:
        return ""


def main():
    if sys.version_info < (3, 10):
        sys.exit("Necesitas Python 3.10 o posterior. Descárgalo en https://www.python.org/downloads/")
    p = argparse.ArgumentParser(prog="yosa", description="Tus finanzas personales, como una empresa.")
    p.add_argument("--puerto", type=int, default=8420)
    p.add_argument("--sin-navegador", action="store_true")
    a = p.parse_args()
    for flujo in (sys.stdout, sys.stderr):      # la consola de Windows no siempre es UTF-8
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    url = f"http://127.0.0.1:{a.puerto}"
    abierta = ya_abierta(url)
    if abierta and abierta != VERSION:
        sys.exit(f"\n  Tienes abierta otra versión de Yo, S.A. ({abierta}). Cierra su ventana negra y vuelve a abrir esta.\n")
    if abierta:
        print("Yo, S.A. ya estaba abierta. Te llevo a ella.")
        webbrowser.open(url)
        return
    try:
        srv = servidor.crear(a.puerto)
    except OSError:
        srv = servidor.crear(0)     # puerto ocupado por otro programa: se usa uno libre
        url = f"http://127.0.0.1:{srv.server_address[1]}"
    print(f"\n  Yo, S.A. {VERSION}\n\n  Abierta en   {url}\n  Tus datos    {bd.CARPETA}\n  Copias       {copias.carpeta(srv.vigilante.con)}\n\n"
          "  Deja esta ventana abierta mientras la uses. Para cerrarla: Ctrl+C.\n", flush=True)
    if not a.sin_navegador:
        threading.Timer(0.6, webbrowser.open, [url]).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("  Hasta luego.")
    finally:
        srv.vigilante.cerrar()


if __name__ == "__main__":
    main()
