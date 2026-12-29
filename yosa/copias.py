"""Copias de seguridad automáticas, fuera de la carpeta de la aplicación.

Si borras la carpeta o descargas otra versión, tu trabajo sigue a salvo. Se guarda en
tu carpeta de usuario y no en Documentos, porque Windows suele subir Documentos a
OneDrive y tus datos no deben salir de tu ordenador sin que tú lo decidas.
"""

import datetime as dt
import json
import os
import re
import shutil
import threading
from pathlib import Path

from . import bd

CARPETA = Path(os.environ.get("YOSA_COPIAS") or Path.home() / "Yo SA - copias")
DIARIAS, MENSUALES, ESPECIALES = 30, 24, 10
_NOMBRE = re.compile(r"^yosa-copia-(\d{4}-\d{2}-\d{2})(?:-([a-z\-]+))?\.json$")


class ErrorCopia(Exception):
    pass


def carpeta(con):
    return Path(bd.ajustes(con)["carpeta_copias"] or CARPETA)


def hacer(con, motivo=None, hoy=None):
    """Guarda la copia de hoy (o una aparte, con motivo). Una base vacía nunca pisa una copia buena."""
    if not con.execute("SELECT 1 FROM movimientos LIMIT 1").fetchone():
        return None
    destino = carpeta(con)
    fecha = (hoy or dt.date.today()).isoformat()
    archivo = destino / f"yosa-copia-{fecha}{'-' + motivo if motivo else ''}.json"
    try:
        destino.mkdir(parents=True, exist_ok=True)
        temporal = archivo.with_suffix(".tmp")
        temporal.write_text(json.dumps(bd.exportar(con), ensure_ascii=False), encoding="utf-8")
        os.replace(temporal, archivo)
        _copiar_nuevos(bd.CARPETA / "informes", destino / "informes")
        _purgar(destino)
    except OSError as e:
        raise ErrorCopia(f"No he podido guardar la copia de seguridad en «{destino}» ({e.strerror or e}).") from e
    return archivo


def _copiar_nuevos(origen, destino):
    if not origen.is_dir():
        return
    destino.mkdir(parents=True, exist_ok=True)
    for f in origen.glob("*.html"):
        copia = destino / f.name
        if not copia.exists() or copia.stat().st_mtime < f.stat().st_mtime:
            shutil.copy2(f, copia)


def lista(con):
    """Copias disponibles, de la más nueva a la más antigua."""
    destino, out = carpeta(con), []
    if destino.is_dir():
        for f in destino.iterdir():
            m = _NOMBRE.match(f.name)
            if m:
                out.append({"archivo": f.name, "fecha": m[1], "motivo": m[2] or "", "tamano": f.stat().st_size,
                            "hora": dt.datetime.fromtimestamp(f.stat().st_mtime).strftime("%H:%M")})
    return sorted(out, key=lambda c: (c["fecha"], c["hora"]), reverse=True)


def _purgar(destino):
    """Conserva las últimas 30 diarias, la última de cada mes y las 10 especiales más recientes."""
    diarias, especiales = [], []
    for f in destino.iterdir():
        m = _NOMBRE.match(f.name)
        if m:
            (especiales if m[2] else diarias).append((m[1], f))
    diarias.sort(key=lambda x: x[0], reverse=True)
    especiales.sort(key=lambda x: (x[0], x[1].stat().st_mtime), reverse=True)
    guardar = {f for _, f in diarias[:DIARIAS]} | {f for _, f in especiales[:ESPECIALES]}
    ultima_del_mes = {}
    for fecha, f in diarias:
        ultima_del_mes.setdefault(fecha[:7], f)
    guardar |= set(list(ultima_del_mes.values())[:MENSUALES])
    for _, f in diarias + especiales:
        if f not in guardar:
            f.unlink()


def leer(con, archivo):
    if not _NOMBRE.match(archivo or ""):
        raise ErrorCopia("Esa copia no existe.")
    ruta = carpeta(con) / archivo
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ErrorCopia("No he podido leer esa copia. Prueba con otra.") from e


def recuperar_informes(con):
    """Tras restaurar, trae también los informes guardados junto a la copia."""
    _copiar_nuevos(carpeta(con) / "informes", bd.CARPETA / "informes")


class Vigilante:
    """Hace la copia unos segundos después de tu último cambio, sin frenar la aplicación."""

    def __init__(self, con, cerrojo, espera=5):
        self.con, self.cerrojo, self.espera = con, cerrojo, espera
        self.reloj, self.error = None, ""

    def cambio(self):
        if self.reloj:
            self.reloj.cancel()
        self.reloj = threading.Timer(self.espera, self.ahora)
        self.reloj.daemon = True
        self.reloj.start()

    def ahora(self):
        self.reloj = None
        with self.cerrojo:
            try:
                hacer(self.con)
                self.error = ""
            except ErrorCopia as e:
                self.error = str(e)

    def cerrar(self):
        """Al cerrar la aplicación no se deja nada a medias."""
        if self.reloj:
            self.reloj.cancel()
            self.ahora()
