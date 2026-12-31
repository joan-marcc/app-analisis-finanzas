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

from . import bd, importar

CARPETA = Path(os.environ.get("YOSA_COPIAS") or Path.home() / "Yo SA - copias")
DIARIAS, MENSUALES, ESPECIALES = 30, 24, 10
INFORMES = True         # copiar también los informes guardados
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
        if INFORMES:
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


def _decidido(doc):
    """Cuántas decisiones tuyas hay en una copia."""
    t = doc.get("tablas", {})
    return sum(r.get("origen") == "usuario" for r in t.get("reglas", [])) + sum(r.get("origen") == "usuario" for r in t.get("movimientos", []))


def olvidado(con):
    """La copia más nueva con decisiones tuyas, si aquí no hay ninguna: seguramente borraste y has vuelto a empezar."""
    if con.execute("SELECT 1 FROM movimientos WHERE origen='usuario' UNION SELECT 1 FROM reglas WHERE origen='usuario' LIMIT 1").fetchone():
        return None
    for c in lista(con)[:12]:
        try:
            n = _decidido(leer(con, c["archivo"]))
        except ErrorCopia:
            continue
        if n:
            return {**c, "decisiones": n}
    return None


def aprender(con, doc):
    """Trae de una copia lo que enseñaste (categorías, reglas, vehículos, planes) sin tocar tus movimientos."""
    if doc.get("formato") != "yosa-copia" or not isinstance(doc.get("tablas"), dict):
        raise ErrorCopia("El archivo no es una copia de seguridad de Yo, S.A.")
    t = doc["tablas"]

    def meter(tabla, filas, quitar=()):
        validas = {r["name"] for r in con.execute(f"PRAGMA table_info({tabla})")} - set(quitar)
        for f in filas:
            cols = [c for c in f if c in validas]
            con.execute(f"INSERT OR IGNORE INTO {tabla} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [f[c] for c in cols])

    vacia = lambda tabla: not con.execute(f"SELECT 1 FROM {tabla} LIMIT 1").fetchone()
    meter("categorias", t.get("categorias", []))
    mias = {(r["clave"], r["importe"], r["origen"]) for r in con.execute("SELECT clave, importe, origen FROM reglas")}
    meter("reglas", [r for r in t.get("reglas", []) if (r["clave"], r["importe"], r["origen"]) not in mias], quitar=("id",))
    for tabla in ("compromisos", "presupuestos", "objetivos", "opiniones"):
        if vacia(tabla):
            meter(tabla, t.get(tabla, []))
    if vacia("bienes"):         # van juntas: las valoraciones apuntan a su bien
        con.execute("DELETE FROM valoraciones")
        meter("bienes", t.get("bienes", []))
        meter("valoraciones", t.get("valoraciones", []))
    tengo = {r["clave"] for r in con.execute("SELECT clave FROM ajustes")}
    meter("ajustes", [a for a in t.get("ajustes", []) if a["clave"] not in tengo and a["clave"] not in (*bd.LOCALES, "version")])
    # Lo decidido movimiento a movimiento: se aplica a los que ya están y se guarda para los que vengan
    n = 0
    for m in t.get("movimientos", []):
        if not (m.get("origen") == "usuario" or m.get("nota") or m.get("etiqueta") or m.get("detalle")):
            continue
        datos = {k: m.get(k) for k in importar.ANOTACIONES}
        aqui = con.execute("SELECT origen FROM movimientos WHERE id=?", (m["id"],)).fetchone()
        if not aqui:
            con.execute("INSERT OR IGNORE INTO memoria VALUES (?,?,?,?,?,?)", (
                m["id"], m["cuenta"], m["fecha"], m["descripcion"], m["importe"], json.dumps(datos, ensure_ascii=False)))
        elif aqui["origen"] != "usuario":
            con.execute(f"UPDATE movimientos SET {','.join(k + '=?' for k in datos)} WHERE id=?", [*datos.values(), m["id"]])
            n += m.get("origen") == "usuario"
    meter("memoria", t.get("memoria", []))
    return n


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
