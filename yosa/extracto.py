"""Lector del extracto consolidado de Revolut (CSV o Excel, exportado en inglés).

El archivo no es una tabla: es un informe con muchas secciones una detrás de
otra. Aquí se recorre fila a fila y se devuelve un `Extracto` con cuentas,
movimientos, saldos y operaciones de inversión. No toca la base de datos.

Dos rarezas del formato que este módulo resuelve:

* Los símbolos vienen mal codificados ("â¬" en vez de "€").
* Las compras y ventas de cripto NO salen en los movimientos de la cuenta,
  aunque sí cambian el saldo. Se detectan porque el saldo da un salto, y se
  añade un movimiento "conciliado" por la diferencia exacta.
"""

import csv
import datetime as dt
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree


class ExtractoNoValido(Exception):
    """El archivo no es un extracto consolidado que sepamos leer."""


@dataclass
class Movimiento:
    fecha: dt.date
    descripcion: str
    tipo: str            # Merchant, Others, Top up, Refund, ATM, Exchange, Conciliado
    importe: int         # céntimos, con signo; incluye la comisión
    saldo: int           # céntimos tras el movimiento
    comision: int = 0    # céntimos, positivo = coste
    conciliado: bool = False


@dataclass
class Cuenta:
    nombre: str
    moneda: str
    tipo: str            # principal | bolsillo | fondo | acciones | cripto
    inicial: int = 0
    final: int = 0
    movimientos: list = field(default_factory=list)


@dataclass
class Operacion:
    fecha: dt.date
    producto: str        # fondo | acciones | cripto
    lado: str            # compra | venta | dividendo | interes
    simbolo: str
    unidades: float
    importe: int         # céntimos en EUR
    comision: int = 0


@dataclass
class Extracto:
    desde: dt.date
    hasta: dt.date
    titular: str = ""
    cuentas: list = field(default_factory=list)
    operaciones: list = field(default_factory=list)
    posiciones: list = field(default_factory=list)   # cripto a cierre
    fiscal: list = field(default_factory=list)       # ventas, dividendos e intereses con su detalle para la renta
    avisos: list = field(default_factory=list)

    def cuenta(self, tipo):
        return next((c for c in self.cuentas if c.tipo == tipo), None)


# --------------------------------------------------------------- utilidades

def normalizar(texto):
    """«Café L'Àncora, S.L.» -> «cafe l ancora s l»"""
    sin = unicodedata.normalize("NFKD", texto)
    sin = "".join(c for c in sin if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", sin).strip()


def _reparar(texto):
    """Deshace el UTF-8 leído como Latin-1 que trae el archivo de Revolut."""
    if "â" not in texto and "Ã" not in texto:
        return texto

    def linea(s):
        for cod in ("latin-1", "cp1252"):
            try:
                return s.encode(cod).decode("utf-8")
            except UnicodeError:
                continue
        return s

    # Se corta solo por saltos reales: splitlines() también partiría por \x85,
    # que es un trozo de carácter mal codificado.
    return "\n".join(linea(s) for s in re.split(r"\r\n|\n|\r", texto))


_DINERO = re.compile(r"^[+\-\s]*(US\$|[€$£])?\s*[+\-]?\s*[\d,]*\.?\d+$")


def es_dinero(celda):
    c = celda.strip()
    return bool(c) and ("€" in c or "$" in c or "£" in c) and bool(_DINERO.match(c))


def centimos(celda):
    """'-€1,234.56' -> -123456. Acepta '+ €40.04', '- €8' y números de Excel."""
    c = celda.strip()
    cifras = re.sub(r"[^\d.]", "", c)
    if not cifras:
        return 0
    valor = round(float(cifras) * 100)
    return -valor if "-" in c else valor


_MESES = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def fecha(celda):
    """'Jan 5, 2026', '27.01.26' o '2026-01-05' -> date; None si no es fecha."""
    c = celda.strip()
    m = re.match(r"^([A-Za-z]{3})[a-z]* (\d{1,2}), (\d{4})$", c)
    if m and m[1].lower() in _MESES:
        return dt.date(int(m[3]), _MESES[m[1].lower()], int(m[2]))
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})$", c)
    if m:
        a = int(m[3])
        return dt.date(a + 2000 if a < 100 else a, int(m[2]), int(m[1]))
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", c)
    if m:
        return dt.date(int(m[1]), int(m[2]), int(m[3]))
    return None


def _numero(celda):
    cifras = re.sub(r"[^\d.]", "", celda)
    return float(cifras) if cifras else 0.0


def _pares(fila):
    """Etiqueta -> primer importe en euros que la sigue, en una fila resumen."""
    out, etiqueta = {}, None
    for celda in fila:
        c = celda.strip()
        if not c:
            continue
        if es_dinero(c):
            if etiqueta and "€" in c and etiqueta not in out:
                out[etiqueta] = centimos(c)
        else:
            etiqueta = c
    return out


# ------------------------------------------------------------ CSV y Excel

class NumeroExcel(str):
    """Una celda numérica de Excel. Se distingue del texto porque «1.850» como texto son mil ochocientos cincuenta."""


_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _filas_xlsx(datos):
    """Lee todas las hojas de un .xlsx como texto, sin librerías externas."""
    try:
        libro = zipfile.ZipFile(io.BytesIO(datos))
    except zipfile.BadZipFile as e:
        raise ExtractoNoValido("El archivo Excel está dañado.") from e
    nombres = libro.namelist()
    comunes = []
    if "xl/sharedStrings.xml" in nombres:
        for si in ElementTree.fromstring(libro.read("xl/sharedStrings.xml")).iter(_NS + "si"):
            comunes.append("".join(t.text or "" for t in si.iter(_NS + "t")))
    # Formatos: para saber qué números son fechas y cuáles son euros
    formatos, propios = [], {}
    if "xl/styles.xml" in nombres:
        est = ElementTree.fromstring(libro.read("xl/styles.xml"))
        for f in est.iter(_NS + "numFmt"):
            propios[int(f.get("numFmtId"))] = f.get("formatCode", "")
        xfs = est.find(_NS + "cellXfs")
        if xfs is not None:
            formatos = [int(x.get("numFmtId", 0)) for x in xfs]

    def texto(celda):
        clase, v = celda.get("t"), celda.find(_NS + "v")
        if clase == "inlineStr":
            return "".join(t.text or "" for t in celda.iter(_NS + "t"))
        if v is None or v.text is None:
            return ""
        if clase == "s":
            return comunes[int(v.text)]
        if clase in ("str", "b", "e"):
            return v.text
        estilo = int(celda.get("s", 0))
        fid = formatos[estilo] if estilo < len(formatos) else 0
        codigo = re.sub(r'"[^"]*"|\[[^\]]*\]', "", propios.get(fid, "")).lower()
        n = float(v.text)
        if fid in (14, 15, 16, 17, 22) or ("y" in codigo and "d" in codigo):
            return (dt.date(1899, 12, 30) + dt.timedelta(days=int(n))).isoformat()
        if "€" in propios.get(fid, ""):
            return f"{'-' if n < 0 else ''}€{abs(n):.2f}"
        return NumeroExcel(repr(n) if n != int(n) else int(n))

    def columna(ref):
        n = 0
        for ch in re.match(r"[A-Z]+", ref)[0]:
            n = n * 26 + ord(ch) - 64
        return n - 1

    hojas = sorted((n for n in nombres if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
                   key=lambda n: int(re.search(r"(\d+)\.xml$", n)[1]))
    filas = []
    for hoja in hojas:
        for fila in ElementTree.fromstring(libro.read(hoja)).iter(_NS + "row"):
            celdas = []
            for i, c in enumerate(fila.iter(_NS + "c")):
                pos = columna(c.get("r")) if c.get("r") else i
                celdas += [""] * (pos - len(celdas))
                celdas.append(texto(c))
            filas.append(celdas)
    return filas


def _filas(datos):
    if datos[:2] == b"PK":
        return _filas_xlsx(datos)
    if datos[:4] == b"\xd0\xcf\x11\xe0":
        raise ExtractoNoValido("Es un Excel antiguo (.xls). Guárdalo como .xlsx o descarga el CSV.")
    try:
        texto = datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = datos.decode("cp1252", errors="replace")
    return list(csv.reader(io.StringIO(_reparar(texto), newline="")))


# --------------------------------------------------------------- secciones

_SECCIONES = {
    "Current Accounts Summaries": "res_cuentas",
    "Flexible Cash Funds Summaries": "res_fondo",
    "Investment Services Summaries": "res_acciones",
    "Crypto Summaries": "res_cripto",
    "Current Accounts Transaction Statements": "mov_cuentas",
    "Flexible Cash Funds Transaction Statements": "mov_fondo",
    "Investment Services Transaction Statements": "mov_acciones",
    "Crypto Transaction Statements": "mov_cripto",
    "Glossary": "fin",
}
_CUENTA = re.compile(r"^(.+?)\s+\(([A-Z]{3})\)$")


def leer(datos, nombre_archivo=""):
    filas = [[c.strip() for c in f] for f in _filas(datos)]
    if not any(f and f[0] in _SECCIONES for f in filas):
        raise ExtractoNoValido(
            "No reconozco este archivo. Necesito el extracto consolidado de Revolut "
            "(«Consolidated statement») descargado en inglés, en CSV o Excel.")

    ext = Extracto(dt.date.max, dt.date.min)
    por_nombre = {}
    seccion, cuenta, tabla = "", None, ""

    def abrir(nombre, moneda, tipo):
        clave = (nombre, moneda)
        if clave not in por_nombre:
            por_nombre[clave] = Cuenta(nombre, moneda, tipo)
            ext.cuentas.append(por_nombre[clave])
        return por_nombre[clave]

    for fila in filas:
        a = fila[0] if fila else ""
        llenas = [c for c in fila if c]
        if not llenas:
            continue
        if a in _SECCIONES:
            seccion, cuenta, tabla = _SECCIONES[a], None, ""
            if seccion == "res_acciones":
                cuenta = abrir("Acciones", "EUR", "acciones")
            elif seccion == "res_cripto":
                cuenta = abrir("Cripto", "EUR", "cripto")
            continue
        if seccion == "fin":
            break

        m = _CUENTA.match(a) if len(llenas) == 1 else None
        if m and seccion in ("res_cuentas", "mov_cuentas", "res_fondo", "mov_fondo"):
            if "cuentas" in seccion:
                tipo = "principal" if m[1] == "Personal Account" else "bolsillo"
            else:
                tipo = "fondo"
            cuenta, tabla = abrir(m[1].strip(), m[2], tipo), ""
            continue

        if seccion.startswith("res_"):
            if a == "Account name" and len(fila) > 1:
                ext.titular = fila[1]
            if cuenta:
                pares = _pares(fila)
                cuenta.inicial = pares.get("Opening balance", cuenta.inicial)
                cuenta.final = pares.get("Closing balance", cuenta.final)
            if seccion == "res_cripto":
                if a == "Description & symbol":
                    tabla = "posiciones"
                elif a == "Total":
                    tabla = ""
                elif tabla == "posiciones" and len(fila) >= 4 and es_dinero(fila[3]):
                    ext.posiciones.append(
                        {"simbolo": a, "unidades": _numero(fila[1]), "valor": centimos(fila[3])})
            continue

        # Cabeceras de tablas de movimientos
        cab = [re.sub(r"\s+", " ", c).lower() for c in fila[:6]]
        if cab[0].startswith(("date", "purchase date")):
            if seccion == "mov_cuentas":
                tabla = "cuenta"
            elif seccion == "mov_fondo":
                tabla = "interes" if "return" in " ".join(cab) else ""
            elif seccion == "mov_acciones":
                tabla = ("acc_venta" if "purchase" in cab[1] else
                         "dividendo" if "gross dividend" in " ".join(cab) else
                         "acc_compra" if "quantity" in " ".join(cab) else "")
            elif seccion == "mov_cripto":
                tabla = "cri_compra" if cab[0].startswith("purchase") else "cri_venta"
            continue
        dia = fecha(a)
        if a == "Total" or not dia or not tabla:
            continue
        f = fila + [""] * (16 - len(fila))

        if tabla == "cuenta" and cuenta:
            cuenta.movimientos.append(Movimiento(
                dia, f[1], f[2], centimos(f[3]), centimos(f[4]), centimos(f[7])))
        elif tabla == "interes":
            ext.operaciones.append(Operacion(dia, "fondo", "interes", "EUR", 0, centimos(f[6] or f[2])))
            ext.fiscal.append({"fecha": dia, "producto": "fondo", "clase": "interes", "simbolo": cuenta.nombre if cuenta else "Fondo monetario",
                               "bruto": centimos(f[2]), "retencion": centimos(f[3]) + centimos(f[4]), "comision": centimos(f[5])})
        elif tabla == "dividendo":
            euros = [c for c in f if "€" in c]
            ext.operaciones.append(Operacion(
                dia, "acciones", "dividendo", f[1].split()[0], 0, centimos(euros[-1]) if euros else 0))
            if len(euros) >= 5:     # bruto, retención, otros impuestos, comisión, neto
                ext.fiscal.append({"fecha": dia, "producto": "acciones", "clase": "dividendo", "simbolo": f[1].removesuffix(" dividend"),
                                   "bruto": centimos(euros[0]), "retencion": centimos(euros[1]) + centimos(euros[2]),
                                   "comision": centimos(euros[3])})
        elif tabla == "acc_venta":
            euros = [centimos(c) for c in f if "€" in c]      # precio venta, precio compra, valor venta...
            ext.operaciones.append(Operacion(
                dia, "acciones", "venta", f[2].split()[-1], _numero(f[6]), abs(euros[2]) if len(euros) > 2 else 0))
            if len(euros) >= 4:     # precio de venta y compra; valor de venta y compra
                ext.fiscal.append({"fecha": dia, "producto": "acciones", "clase": "venta", "simbolo": f[2].split()[-1],
                                   "compra_fecha": fecha(f[1]), "unidades": _numero(f[6]), "venta": abs(euros[2]), "compra": abs(euros[3]),
                                   "comision": abs(euros[7]) if len(euros) > 7 else 0})
        elif tabla == "acc_compra":
            euros = [centimos(c) for c in f if "€" in c]
            ext.operaciones.append(Operacion(
                dia, "acciones", "compra", f[1].split()[-1], _numero(f[3]),
                euros[0] if euros else 0, euros[3] if len(euros) > 3 else 0))
        elif tabla == "cri_venta":
            ext.operaciones.append(Operacion(
                dia, "cripto", "venta", f[2], _numero(f[4]), abs(centimos(f[7])), centimos(f[10])))
            ext.fiscal.append({"fecha": dia, "producto": "cripto", "clase": "venta", "simbolo": f[2], "compra_fecha": fecha(f[1]),
                               "unidades": _numero(f[4]), "venta": abs(centimos(f[7])), "compra": abs(centimos(f[8])),
                               "comision": centimos(f[10])})
        elif tabla == "cri_compra":
            ext.operaciones.append(Operacion(
                dia, "cripto", "compra", f[1], _numero(f[2]), centimos(f[4]), centimos(f[5])))

    _periodo(ext, nombre_archivo)
    for c in [c for c in ext.cuentas if c.moneda != "EUR"]:
        ext.avisos.append(f"La cuenta «{c.nombre} ({c.moneda})» no está en euros y no se ha importado.")
        ext.cuentas.remove(c)
    if not ext.cuenta("principal"):
        raise ExtractoNoValido("El extracto no incluye tu cuenta personal en euros. "
                               "Al descargarlo de Revolut, marca todos los productos.")
    for c in ext.cuentas:
        if c.tipo in ("principal", "bolsillo"):
            _conciliar(ext, c)
    return ext


# ------------------------------------------- extracto normal de la cuenta

# Cabeceras del «Account statement», en inglés y en español
_NORMAL = {
    "tipo": ("type", "tipo"), "producto": ("product", "producto"),
    "fecha": ("completed date", "fecha de finalizacion", "fecha finalizacion", "date completed"),
    "inicio": ("started date", "fecha de inicio", "fecha inicio"),
    "descripcion": ("description", "descripcion"), "importe": ("amount", "importe", "cantidad"),
    "comision": ("fee", "comision", "tarifa"), "divisa": ("currency", "divisa", "moneda"),
    "estado": ("state", "estado"), "saldo": ("balance", "saldo"),
}


def _cabecera_normal(fila):
    """{campo: columna} si la fila es la cabecera del extracto normal; None si no."""
    columnas = {normalizar(c): i for i, c in enumerate(fila)}
    pos = {k: next((columnas[n] for n in nombres if n in columnas), None) for k, nombres in _NORMAL.items()}
    pos["fecha"] = pos["inicio"] if pos["fecha"] is None else pos["fecha"]
    return pos if all(pos[k] is not None for k in ("fecha", "descripcion", "importe", "saldo", "divisa")) else None


def es_extracto_normal(datos):
    try:
        return any(_cabecera_normal(f) for f in _filas(datos)[:5])
    except (ExtractoNoValido, csv.Error, ElementTree.ParseError):
        return False


def _decimal(celda):
    """'-12.50', '1,234.56', '-12,50' o '1.234,56' -> céntimos."""
    c = re.sub(r"[^\d.,\-]", "", celda.replace("\u2212", "-"))
    if "," in c and c.rfind(",") > c.rfind("."):
        c = c.replace(".", "").replace(",", ".")
    c = c.replace(",", "")
    try:
        return round(float(c) * 100)
    except ValueError:
        return 0


def leer_normal(datos):
    """Movimientos en euros del «Account statement», por fecha. El importe incluye la comisión."""
    filas = _filas(datos)
    n = next(i for i, f in enumerate(filas[:5]) if _cabecera_normal(f))
    pos, salida = _cabecera_normal(filas[n]), []
    for f in filas[n + 1:]:
        f = f + [""] * (len(filas[n]) - len(f))
        dia = fecha(f[pos["fecha"]]) or (fecha(f[pos["inicio"]]) if pos["inicio"] is not None else None)
        if not dia or f[pos["divisa"]].strip() != "EUR":
            continue
        # Los pagos cancelados o devueltos antes de cobrarse no tienen saldo
        if not f[pos["saldo"]].strip():
            continue
        comision = _decimal(f[pos["comision"]]) if pos["comision"] is not None else 0
        salida.append(Movimiento(dia, f[pos["descripcion"]].strip(), f[pos["tipo"]] if pos["tipo"] is not None else "",
                                 _decimal(f[pos["importe"]]) - comision, _decimal(f[pos["saldo"]]), comision))
    if not salida:
        raise ExtractoNoValido("Este extracto no tiene movimientos en euros.")
    return sorted(salida, key=lambda m: m.fecha)


def _periodo(ext, nombre):
    m = re.search(r"(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})", nombre)
    if m:
        ext.desde, ext.hasta = (dt.date.fromisoformat(x) for x in m.groups())
    fechas = [m.fecha for c in ext.cuentas for m in c.movimientos] + [o.fecha for o in ext.operaciones]
    if not fechas and not m:
        raise ExtractoNoValido("El extracto no tiene movimientos.")
    # Si el nombre del archivo se cambió, el periodo es el de los propios datos
    ext.desde = min([ext.desde, *fechas])
    ext.hasta = max([ext.hasta, *fechas])


def _conciliar(ext, cuenta):
    """Añade los movimientos que el extracto omite pero el saldo delata."""
    operaciones = [o for o in ext.operaciones if o.producto == "cripto"]
    salida, saldo, anterior = [], cuenta.inicial, ext.desde

    def hueco(importe, dia, saldo_previo):
        # Una operación de cripto entre el movimiento anterior y este (±1 día) lo explica
        margen = dt.timedelta(days=1)
        cerca = [o for o in operaciones
                 if anterior - margen <= o.fecha <= dia + margen
                 and (o.lado == "venta") == (importe > 0)]
        if cerca:
            verbo = "Venta" if importe > 0 else "Compra"
            simbolos = ", ".join(sorted({o.simbolo for o in cerca}))
            texto, real = f"{verbo} de cripto ({simbolos})", min(max(cerca[-1].fecha, anterior), dia)
        else:
            texto, real = "Descuadre de saldo en el extracto", dia
            ext.avisos.append(
                f"El {dia:%d/%m/%Y} el saldo de «{cuenta.nombre}» cambia {importe / 100:.2f} € "
                "sin un movimiento que lo explique. Lo verás en «Por aclarar».")
        salida.append(Movimiento(real, texto, "Conciliado", importe, saldo_previo + importe, 0, True))

    for m in cuenta.movimientos:
        falta = m.saldo - saldo - m.importe
        if falta:
            hueco(falta, m.fecha, saldo)
        salida.append(m)
        saldo, anterior = m.saldo, m.fecha
    if cuenta.final != saldo:
        hueco(cuenta.final - saldo, ext.hasta, saldo)
    cuenta.movimientos = salida
