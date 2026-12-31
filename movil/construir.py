"""Monta la versión para el móvil en `movil/web/`: `python movil/construir.py`

Junta la interfaz (`web/`), el motor (`yosa/`) y Python para el navegador (Pyodide), que se
descarga una sola vez y se comprueba con su huella. El resultado son archivos sueltos: sirve
cualquier alojamiento web. No lleva ningún dato tuyo.
"""

import base64
import hashlib
import io
import json
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
AQUI, SALIDA = RAIZ / "movil", RAIZ / "movil" / "web"
PYODIDE = "314.0.8"
HUELLA = "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ=="
MOTOR = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")
CABECERA = """<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; base-uri 'none'; form-action 'none'">
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="iconos/apple.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Yo, S.A.">
<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#15161d" media="(prefers-color-scheme: dark)">
<meta name="robots" content="noindex">
"""
ESPERA = """<main id="principal" tabindex="-1"><div class="arranque"><img src="icono.svg" alt="" width="72" height="72"><h1>Abriendo tus cuentas</h1><p id="nota-arranque" hidden>La primera vez tarda más: se está guardando la aplicación en tu móvil.</p></div></main>"""


def pyodide():
    """Python para el navegador, con la huella comprobada. Se guarda para no bajarlo cada vez."""
    guardado = AQUI / ".pyodide" / f"{PYODIDE}.tgz"
    if not guardado.is_file():
        with urllib.request.urlopen(f"https://registry.npmjs.org/pyodide/-/pyodide-{PYODIDE}.tgz", timeout=120) as r:
            datos = r.read()
        guardado.parent.mkdir(exist_ok=True)
        guardado.write_bytes(datos)
    datos = guardado.read_bytes()
    if base64.b64encode(hashlib.sha512(datos).digest()).decode() != HUELLA:
        guardado.unlink()
        sys.exit("La descarga de Pyodide no es la esperada. No sigo.")
    with tarfile.open(fileobj=io.BytesIO(datos)) as t:
        return {n: t.extractfile(f"package/{n}").read() for n in MOTOR}


def cambiar(texto, viejo, nuevo):
    if texto.count(viejo) != 1:
        sys.exit(f"No encuentro «{viejo}» para montar la versión del móvil.")
    return texto.replace(viejo, nuevo)


def construir():
    if SALIDA.exists():
        shutil.rmtree(SALIDA)
    shutil.copytree(RAIZ / "web", SALIDA)
    for f in ("motor.js", "arranque.js", "manifest.webmanifest"):
        shutil.copy(AQUI / f, SALIDA / f)
    shutil.copytree(AQUI / "iconos", SALIDA / "iconos")

    p = (SALIDA / "index.html").read_text(encoding="utf-8")
    p = cambiar(p, '<html lang="es">', '<html lang="es" data-movil>')
    p = cambiar(p, "<title>", CABECERA + "<title>")
    p = cambiar(p, '<main id="principal" tabindex="-1"></main>', ESPERA)
    p = cambiar(p, 'src="app.js"', 'src="arranque.js"')
    # Android no siempre sabe que un CSV es un CSV: sin filtro se puede elegir cualquier archivo
    p = cambiar(p, ' accept=".csv,.xlsx,.xls,.json"', "")
    (SALIDA / "index.html").write_text(p, encoding="utf-8")

    with zipfile.ZipFile(SALIDA / "yosa.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((RAIZ / "yosa").glob("*.py")):
            z.writestr(zipfile.ZipInfo(f"yosa/{f.name}"), f.read_bytes(), zipfile.ZIP_DEFLATED)

    # La lista de archivos y su huella: al cambiar algo, el móvil sabe que hay versión nueva
    archivos = sorted(f.relative_to(SALIDA).as_posix() for f in SALIDA.rglob("*") if f.is_file())
    huella = hashlib.sha256()
    for a in archivos:
        huella.update(a.encode() + (SALIDA / a).read_bytes())
    (SALIDA / "pyodide").mkdir()
    for nombre, datos in pyodide().items():
        (SALIDA / "pyodide" / nombre).write_bytes(datos)
    sw = (AQUI / "sw.js").read_text(encoding="utf-8")
    sw = cambiar(sw, "__APP__", f"yosa-app-{huella.hexdigest()[:12]}")
    sw = cambiar(sw, "__PYTHON__", f"yosa-python-{PYODIDE}")
    sw = cambiar(sw, "/*__ARCHIVOS__*/", json.dumps(archivos)[1:-1])
    sw = cambiar(sw, "/*__MOTOR__*/", json.dumps([f"pyodide/{n}" for n in MOTOR])[1:-1])
    (SALIDA / "sw.js").write_text(sw, encoding="utf-8")
    peso = sum(f.stat().st_size for f in SALIDA.rglob("*") if f.is_file())
    print(f"Lista en {SALIDA} ({len(archivos) + len(MOTOR) + 1} archivos, {peso / 1e6:.0f} MB)")


if __name__ == "__main__":
    construir()
