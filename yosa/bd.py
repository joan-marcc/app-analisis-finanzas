"""Base de datos local (SQLite). Todo vive en la carpeta `datos/` de tu ordenador."""

import json
import os
import sqlite3
from pathlib import Path

from .categorias import CATEGORIAS

CARPETA = Path(os.environ.get("YOSA_DATOS") or Path(__file__).resolve().parent.parent / "datos")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ajustes (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS extractos (
  id INTEGER PRIMARY KEY, archivo TEXT, huella TEXT, desde TEXT, hasta TEXT,
  importado TEXT DEFAULT (datetime('now','localtime')), posiciones TEXT, avisos TEXT);
CREATE TABLE IF NOT EXISTS cuentas (
  id TEXT PRIMARY KEY, nombre TEXT, tipo TEXT, rol TEXT);
CREATE TABLE IF NOT EXISTS saldos (
  cuenta TEXT, fecha TEXT, valor INTEGER, clase TEXT, extracto INTEGER,
  PRIMARY KEY (cuenta, fecha, clase));
CREATE TABLE IF NOT EXISTS movimientos (
  id TEXT PRIMARY KEY, cuenta TEXT, fecha TEXT, orden INTEGER, descripcion TEXT, tipo TEXT,
  importe INTEGER, saldo INTEGER, comision INTEGER, conciliado INTEGER, clave TEXT, extracto INTEGER,
  cat TEXT, origen TEXT, confianza REAL, revisar INTEGER DEFAULT 0, motivo TEXT, sugerencia TEXT,
  contra TEXT, nota TEXT, etiqueta TEXT, enlace TEXT, partes TEXT);
CREATE INDEX IF NOT EXISTS mov_fecha ON movimientos (cuenta, fecha, orden);
CREATE INDEX IF NOT EXISTS mov_clave ON movimientos (clave);
CREATE TABLE IF NOT EXISTS operaciones (
  id INTEGER PRIMARY KEY, extracto INTEGER, fecha TEXT, producto TEXT, lado TEXT, simbolo TEXT,
  unidades REAL, importe INTEGER, comision INTEGER);
CREATE TABLE IF NOT EXISTS reglas (
  id INTEGER PRIMARY KEY, clave TEXT, importe INTEGER, cat TEXT, origen TEXT,
  confianza REAL, motivo TEXT, creado TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS categorias (
  id TEXT PRIMARY KEY, padre TEXT, nombre TEXT, tipo TEXT, esencial INTEGER, orden INTEGER);
CREATE TABLE IF NOT EXISTS compromisos (
  id INTEGER PRIMARY KEY, nombre TEXT, importe INTEGER, meses INTEGER, proxima TEXT, cat TEXT,
  clave TEXT, estado TEXT DEFAULT 'activo');
CREATE TABLE IF NOT EXISTS bienes (
  id INTEGER PRIMARY KEY, nombre TEXT, tipo TEXT, fecha TEXT, precio INTEGER, matriculacion INTEGER,
  depreciacion REAL, cat TEXT, rol TEXT, nota TEXT, baja TEXT);
CREATE TABLE IF NOT EXISTS valoraciones (
  id INTEGER PRIMARY KEY, bien INTEGER, fecha TEXT, valor INTEGER);
CREATE TABLE IF NOT EXISTS presupuestos (cat TEXT PRIMARY KEY, limite INTEGER);
CREATE TABLE IF NOT EXISTS opiniones (
  clave TEXT PRIMARY KEY, cat TEXT, confianza REAL, motivo TEXT, modelo TEXT,
  creado TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS informes (
  periodo TEXT PRIMARY KEY, titulo TEXT, archivo TEXT, hasta TEXT, cifras TEXT,
  guardado TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS memoria (
  id TEXT PRIMARY KEY, cuenta TEXT, fecha TEXT, descripcion TEXT, importe INTEGER, datos TEXT);
CREATE TABLE IF NOT EXISTS fondos (
  id TEXT PRIMARY KEY, nombre TEXT, alias TEXT, valorado TEXT, lotes TEXT, baja TEXT);
CREATE TABLE IF NOT EXISTS ordenes (
  id TEXT PRIMARY KEY, isin TEXT, nombre TEXT, fecha TEXT, lado TEXT, importe INTEGER, unidades REAL, fuente TEXT);
CREATE TABLE IF NOT EXISTS fiscal (
  id INTEGER PRIMARY KEY, fecha TEXT, producto TEXT, clase TEXT, simbolo TEXT, compra_fecha TEXT, unidades REAL,
  venta INTEGER, compra INTEGER, comision INTEGER, bruto INTEGER, retencion INTEGER);
CREATE TABLE IF NOT EXISTS objetivos (
  id INTEGER PRIMARY KEY, nombre TEXT, importe INTEGER, fecha TEXT, partida TEXT, ahorrado INTEGER,
  gastar INTEGER DEFAULT 1, estado TEXT DEFAULT 'activo', creado TEXT DEFAULT (date('now','localtime')));
"""

# Columnas añadidas en versiones posteriores: se crean al abrir una base de datos antigua
COLUMNAS = [("movimientos", "detalle", "TEXT"), ("reglas", "sentido", "INTEGER"),
            ("movimientos", "pareja", "TEXT"), ("movimientos", "original", "TEXT"), ("extractos", "banco", "TEXT"),
            ("cuentas", "numero", "TEXT"), ("bienes", "sustituida", "INTEGER")]

TABLAS = ("ajustes", "extractos", "cuentas", "saldos", "movimientos", "operaciones", "reglas",
          "categorias", "compromisos", "bienes", "valoraciones", "presupuestos", "opiniones", "informes",
          "memoria", "fondos", "ordenes", "fiscal", "objetivos")
# Lo que sale de tus extractos: se puede volver a crear subiéndolos otra vez
DE_EXTRACTOS = ("extractos", "cuentas", "saldos", "movimientos", "operaciones", "ordenes", "fiscal")

AJUSTES = {
    "nombre": "Yo, S.A.",
    "titular": "",
    "ingreso_mensual": 0,          # céntimos; 0 = usar la última nómina
    "meses_emergencia": 3,
    "base_emergencia": "total",    # total | esencial
    "aporte_emergencia": 0,
    "aporte_inversion": 0,
    "umbral_entrada": 10000,       # Bizum recibido desde este importe -> preguntar
    "umbral_persona": 5000,        # Bizum enviado desde este importe -> preguntar
    "gemini_clave": "",
    "gemini_modelo": "gemini-flash-lite-latest",
    "previstos": {},               # supuestos que has cambiado en Previsión
    "viajes_ignorados": [],
    "objetivos_antes": False,      # llenar los objetivos antes que el fondo de emergencia
    "carpeta_copias": "",          # vacío = la carpeta por defecto (copias.py)
    "copia_fuera": "",             # móvil: último día que guardaste una copia fuera de la aplicación
    "version": "",                 # última versión que ha abierto estos datos
}


# Ajustes de este ordenador: ni salen en la copia ni los cambia una restauración
LOCALES = ("gemini_clave", "carpeta_copias", "copia_fuera")


def abrir(ruta=None):
    if ruta is None:
        CARPETA.mkdir(parents=True, exist_ok=True)
        ruta = CARPETA / "yosa.db"
    con = sqlite3.connect(ruta, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(ESQUEMA)
    for tabla, columna, tipo in COLUMNAS:
        if columna not in {r["name"] for r in con.execute(f"PRAGMA table_info({tabla})")}:
            con.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {tipo}")
    if not con.execute("SELECT 1 FROM categorias LIMIT 1").fetchone():
        con.executemany("INSERT INTO categorias VALUES (?,?,?,?,?,?)",
                        [(*c, i) for i, c in enumerate(CATEGORIAS)])
    con.commit()
    return con


def archivo_seguro(nombre):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in Path(nombre).name)[-120:] or "extracto.csv"


def ajustes(con):
    guardados = {r["clave"]: json.loads(r["valor"]) for r in con.execute("SELECT * FROM ajustes")}
    return {**AJUSTES, **guardados}


def guardar_ajuste(con, clave, valor):
    if clave not in AJUSTES:
        raise ValueError(f"Ajuste desconocido: {clave}")
    con.execute("INSERT OR REPLACE INTO ajustes VALUES (?,?)", (clave, json.dumps(valor, ensure_ascii=False)))


def exportar(con):
    """Copia de seguridad completa. La clave de Gemini se deja fuera a propósito."""
    datos = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t}")] for t in TABLAS}
    datos["ajustes"] = [r for r in datos["ajustes"] if r["clave"] not in LOCALES]
    return {"formato": "yosa-copia", "version": 1, "tablas": datos}


def restaurar(con, copia):
    if copia.get("formato") != "yosa-copia" or not isinstance(copia.get("tablas"), dict):
        raise ValueError("El archivo no es una copia de seguridad de Yo, S.A.")
    aqui = ajustes(con)
    for tabla in TABLAS:
        validas = {r["name"] for r in con.execute(f"PRAGMA table_info({tabla})")}
        con.execute(f"DELETE FROM {tabla}")
        for fila in copia["tablas"].get(tabla, []):
            cols = [c for c in fila if c in validas]
            con.execute(f"INSERT INTO {tabla} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                        [fila[c] for c in cols])
    for k in LOCALES:
        if aqui[k]:
            guardar_ajuste(con, k, aqui[k])
