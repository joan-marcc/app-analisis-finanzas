"""Lector de los archivos de MyInvestor. No toca la base de datos.

MyInvestor da un archivo por cosa. Se reconocen por sus columnas:

* Movimientos de la cuenta (CSV) o «Resumen de movimientos» (Excel): el efectivo.
* «Plusvalías y minusvalías» de un fondo (CSV): lo que pusiste en cada compra y lo que
  vale hoy. El ISIN solo aparece en el nombre del archivo.
* Órdenes (Excel o CSV) y operaciones de Inversis (`salida.xls`): participaciones y nombres.

Los conceptos se traducen al vocabulario de los extractos de Revolut («Transfer to…»,
«Payment from…») para que el clasificador trate igual a los dos bancos.
"""

import csv
import datetime as dt
import io
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .extracto import ExtractoNoValido, Movimiento, NumeroExcel, _filas_xlsx, normalizar

ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}\d")
_FECHAS = ("fecha", "fecha operacion", "fecha de operacion")
_CONCEPTOS = ("concepto", "movimiento", "descripcion")
# Palabras que delatan un fondo cuando el concepto es solo su nombre
_FONDO = re.compile(r"\b(index|indx|indice|indexado|fund|fondo|etf|msci|stoxx|nasdaq|ishares|vanguard|amundi|fidelity|pictet|"
                    r"blackrock|numantia|baelo|s p 500|fi)\b")


@dataclass
class Archivo:
    clase: str                      # movimientos | plusvalias | ordenes
    movimientos: list = field(default_factory=list)
    originales: list = field(default_factory=list)      # (concepto tal cual, quién envía), uno por movimiento
    con_saldo: bool = False
    numero: str = ""                # últimas 4 cifras de la cuenta, si las trae
    seguro: bool = True             # falso: parece un extracto bancario, pero no se sabe de qué banco
    isin: str = ""
    lotes: list = field(default_factory=list)           # {fecha, invertido, valor}
    ordenes: list = field(default_factory=list)


# --------------------------------------------------------------- celdas

class _Tabla(HTMLParser):
    """Los .xls de Inversis son en realidad una página web con una tabla."""

    def __init__(self):
        super().__init__()
        self.filas, self.dentro = [], False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.filas.append([])
        elif tag in ("td", "th"):
            if not self.filas:
                self.filas.append([])
            self.filas[-1].append("")
            self.dentro = True
            ancho = dict(attrs).get("colspan") or ""
            self.extra = int(ancho) - 1 if ancho.isdigit() and int(ancho) < 50 else 0

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.dentro:
            self.filas[-1] += [""] * self.extra
            self.dentro = False

    def handle_data(self, d):
        if self.dentro and self.filas and self.filas[-1]:
            self.filas[-1][-1] += d


def _texto(datos):
    try:
        return datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        return datos.decode("cp1252", errors="replace")


def filas(datos):
    if datos[:2] == b"PK":
        return _filas_xlsx(datos)
    if datos[:4] == b"\xd0\xcf\x11\xe0":
        raise ExtractoNoValido("Es un Excel antiguo (.xls). Ábrelo y guárdalo como .xlsx, o descarga el CSV.")
    t = _texto(datos)
    if re.search(r"<table|<tr[ >]", t[:20000], re.I):
        p = _Tabla()
        p.feed(t)
        return [[re.sub(r"\s+", " ", c).strip() for c in f] for f in p.filas]
    cabeza = t[:2000]
    return list(csv.reader(io.StringIO(t, newline=""), delimiter=max(";\t,", key=cabeza.count)))


def numero(celda):
    """'1.850,00', '-62.35', '14,7', '1325 EUR' o un número de Excel -> float; None si no lo es."""
    if isinstance(celda, NumeroExcel):
        return float(celda)
    c = re.sub(r"(eur|€|\s)", "", str(celda).replace("\u2212", "-"), flags=re.I)
    if not re.fullmatch(r"[+\-]?[\d.,]*\d[\d.,]*", c):
        return None
    if "," in c and "." in c:
        c = c.replace(".", "").replace(",", ".") if c.rfind(",") > c.rfind(".") else c.replace(",", "")
    elif "," in c:
        c = c.replace(",", ".")
    elif re.fullmatch(r"[+\-]?\d{1,3}(\.\d{3})+", c):
        c = c.replace(".", "")
    try:
        return float(c)
    except ValueError:
        return None


def _centimos(celda):
    x = numero(celda)
    return None if x is None else round(x * 100)


def _fecha(celda):
    c = str(celda).strip()
    m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\b", c)
    try:
        if m:
            return dt.date(int(m[3]), int(m[2]), int(m[1]))
        return dt.date.fromisoformat(c[:10])
    except ValueError:
        return None


# ------------------------------------------------------------- lectura

def _cabecera(fs):
    """(clase, nº de fila, {columna normalizada: posición}) de la primera cabecera conocida."""
    for i, f in enumerate(fs[:60]):
        pos = {}
        for j, c in enumerate(f):
            pos.setdefault(normalizar(str(c)), j)
        if {"fecha fiscal", "inversion", "valor de mercado"} <= pos.keys():
            return "plusvalias", i, pos
        if {"fecha de la orden", "isin"} <= pos.keys():
            return "ordenes", i, pos
        if "isin" in pos and {"transaccion", "n orden", "titulos"} & pos.keys():
            return "operaciones", i, pos
        if any(x in pos for x in _FECHAS) and any(x in pos for x in _CONCEPTOS) and "importe" in pos:
            return "movimientos", i, pos
    return None


def leer(datos, nombre=""):
    """Devuelve un Archivo, o None si no parece de MyInvestor."""
    fs = filas(datos)
    hallada = _cabecera(fs)
    if not hallada:
        return None
    clase, i, pos = hallada
    cuerpo = fs[i + 1:]
    if clase == "movimientos":
        return _movimientos(fs[:i], pos, cuerpo, nombre)
    if clase == "plusvalias":
        return _plusvalias(pos, cuerpo, nombre)
    return _ordenes(pos, cuerpo) if clase == "ordenes" else _operaciones(cuerpo)


def _celda(f, i):
    return f[i] if i is not None and i < len(f) else ""


def _movimientos(titulos, pos, cuerpo, nombre):
    col = lambda nombres: next((pos[n] for n in nombres if n in pos), None)
    c_fecha, c_texto, c_saldo, c_divisa = col(_FECHAS), col(_CONCEPTOS), pos.get("saldo"), pos.get("divisa")
    arriba = [[str(c).strip() for c in f if str(c).strip()] for f in titulos]
    todo = normalizar(" ".join(c for f in arriba for c in f))
    a = Archivo("movimientos", con_saldo=c_saldo is not None)
    # Seguro de MyInvestor: sus columnas exactas en el CSV, o su código de banco (1544) o plantilla en el Excel
    a.seguro = ({"fecha de operacion", "fecha de valor", "concepto", "importe", "divisa"} <= pos.keys()
                or "myinvestor" in todo + normalizar(nombre) or "resumen de movimientos" in todo
                or bool(re.search(r"\bes\d{2} ?1544", todo)) or ("titular" in todo and bool(re.search(r"\bcuenta \d{10}\b", todo))))
    cuenta = next((re.sub(r"\s", "", c) for f in arriba for c in f[1:] if normalizar(f[0]) == "cuenta"
                   and re.fullmatch(r"(ES\d{22}|\d{10})", re.sub(r"\s", "", c), re.I)), "")
    a.numero = cuenta[-4:]
    salida = []
    for f in cuerpo:
        dia, importe = _fecha(_celda(f, c_fecha)), _centimos(_celda(f, pos["importe"]))
        texto = re.sub(r"\s+", " ", str(_celda(f, c_texto))).strip()
        if not dia or importe is None or (c_divisa is not None and str(_celda(f, c_divisa)).strip().upper() not in ("EUR", "")):
            continue
        desc, tipo, quien = traducir(texto, importe)
        salida.append((Movimiento(dia, desc, tipo, importe, _centimos(_celda(f, c_saldo)) if a.con_saldo else None), (texto, quien)))
    if not salida:
        raise ExtractoNoValido("Este archivo de MyInvestor no tiene movimientos en euros.")
    if a.con_saldo and any(m.saldo is None for m, _ in salida):
        a.con_saldo = False
    if _del_reves(salida, a.con_saldo):
        salida.reverse()
    salida.sort(key=lambda x: x[0].fecha)       # estable: conserva el orden dentro de cada día
    a.movimientos, a.originales = [m for m, _ in salida], [t for _, t in salida]
    return a


def _del_reves(salida, con_saldo):
    """¿Viene del más nuevo al más antiguo? Las fechas lo dicen; si son iguales, los saldos."""
    if salida[0][0].fecha != salida[-1][0].fecha:
        return salida[0][0].fecha > salida[-1][0].fecha
    if con_saldo and len(salida) > 1:
        ms = [m for m, _ in salida]
        derecho = sum(b.saldo - a.saldo == b.importe for a, b in zip(ms, ms[1:]))
        reves = sum(a.saldo - b.saldo == a.importe for a, b in zip(ms, ms[1:]))
        return reves > derecho
    return False


_TRADUCCION = [     # (patrón sobre el concepto, plantilla, tipo)
    (r"compra (?:con )?tarjeta\s+(.+)", "{}", "Merchant"),
    (r"devoluci[oó]n compra(?: (?:con )?tarjeta)?\s+(.+)", "{}", "Refund"),
    (r"devoluci[oó]n recibo\s+(.+)", "{}", "Refund"),
    (r"(?:recibo|adeudo)\s+(.+)", "{}", "Merchant"),
    (r"retirada (?:de )?(?:efectivo|cajero)\s*(.*)", "Cash withdrawal at {}", "ATM"),
    (r"bizum (?:enviado|a)(?: a)?\s*:?\s*(.*)", "Bizum payment to: {}", "Others"),
    (r"(?:bizum recibido|bizum)(?: de)?\s*:?\s*(.*)", "Money added via BIZUM", "Top up"),
    (r"transferencia (?:recibida )?(?:de|desde)\s+(.+)", "Payment from {}", "Others"),
    (r"transferencia (?:emitida |enviada )?(?:a|hacia)\s+(.+)", "Transfer to {}", "Others"),
]


def traducir(concepto, importe):
    """(descripción, tipo, quién envía). «Compra con tarjeta MERCADONA» -> («MERCADONA», Merchant, None)"""
    n = normalizar(concepto)
    if re.match(r"(ret(encion)?|irpf)\b", n) or "retencion" in n:
        return concepto, "Retencion", None
    if re.match(r"(periodo|liq(uidacion)?|intereses|abono (de )?intereses|remuneracion)\b", n):
        return concepto, "Interes", None
    if re.match(r"(comision|custodia)\b", n):
        return concepto, "Comision", None
    if re.match(r"(promocion|bonificacion|regalo|premio)\b", n):
        return concepto, "Promocion", None
    if "cuenta de valores" in n:
        return concepto, "Valores", None
    if "@" in concepto or re.search(r"\b(suscripcion|reembolso)\b", n):
        return concepto, "Fondo", None
    for patron, plantilla, tipo in _TRADUCCION:
        m = re.fullmatch(patron, concepto, re.I)
        if m:
            # «EMPRESA SL - Nómina»: lo que va tras el guion es el concepto, no quién paga
            quien = re.split(r"\s+-\s+", m[1].strip())[0].strip() if tipo == "Others" else m[1].strip()
            # «Transferencia desde MyInvestor» con signo menos es dinero que sale: no dice a quién
            contrario = importe < 0 if plantilla.startswith(("Payment", "Money")) else importe > 0 and tipo == "Others"
            if contrario or not (quien or tipo in ("ATM", "Top up")):
                break
            return plantilla.format(quien or "MyInvestor"), tipo, f"Payment from {quien}" if tipo == "Top up" and quien else None
    if _FONDO.search(n):
        return concepto, "Fondo", None
    # Solo queda el texto que escribió quien hizo la transferencia: no dice quién es
    return concepto, "Texto", None


def cuenta_fondo(quien):
    """Identificador de la cuenta de un fondo, por su ISIN o por su nombre."""
    return "if:" + quien


def clave_fondo(concepto):
    """Nombre estable de un fondo: «ISHARES DEVL WRLD INDX D EUR @ SUSCRIPCION» -> «ishares devl wrld indx d eur»"""
    n = normalizar(concepto.split("@")[0])
    return re.sub(r"\b(suscripcion|reembolso|compra|venta)\b( (de )?(fondo )?)?", " ", n).strip() or n


def _plusvalias(pos, cuerpo, nombre):
    m = ISIN.search(nombre.upper())
    a = Archivo("plusvalias", isin=m[0] if m else "")
    for f in cuerpo:
        dia = _fecha(_celda(f, pos["fecha fiscal"]))
        puesto, vale = _centimos(_celda(f, pos["inversion"])), _centimos(_celda(f, pos["valor de mercado"]))
        if not dia:
            continue
        if puesto is None or vale is None:
            raise ExtractoNoValido("Una de las compras de este fondo no tiene importe. Descarga el archivo otra vez.")
        a.lotes.append({"fecha": dia.isoformat(), "invertido": puesto, "valor": vale})
    a.lotes.sort(key=lambda x: x["fecha"])
    return a


def _orden(isin, nombre, dia, lado, importe, unidades, fuente):
    return {"isin": isin, "nombre": nombre, "fecha": dia.isoformat(), "lado": lado, "importe": importe,
            "unidades": abs(unidades or 0), "fuente": fuente}


def _ordenes(pos, cuerpo):
    a = Archivo("ordenes")
    c_unidades = next((i for n, i in pos.items() if "participaciones" in n or "titulos" in n), None)
    c_importe = next((i for n, i in pos.items() if n.startswith("importe")), None)
    for f in cuerpo:
        dia, isin = _fecha(_celda(f, pos["fecha de la orden"])), str(_celda(f, pos["isin"])).strip().upper()
        importe, estado = _centimos(_celda(f, c_importe)), normalizar(str(_celda(f, pos.get("estado"))))
        # Las canceladas y las que aún no se han ejecutado no cuentan
        if dia and ISIN.fullmatch(isin) and importe and not re.search(r"cancel|rechaz|anulad|pendiente|curso", estado):
            # Este listado no dice si es compra o reembolso; lo dirá el movimiento de la cuenta
            a.ordenes.append(_orden(isin, "", dia, "", abs(importe), numero(_celda(f, c_unidades)), "ordenes"))
    return a


def _operaciones(cuerpo):
    """La cabecera de Inversis no cuadra con sus datos: todo se cuenta desde la celda del ISIN."""
    a = Archivo("ordenes")
    for f in cuerpo:
        i = next((j for j, c in enumerate(f) if j >= 5 and ISIN.fullmatch(str(c).strip().upper())), None)
        if i is None:
            continue
        dia, tipo, importe = _fecha(f[i - 5]), normalizar(str(f[i - 1])), _centimos(_celda(f, i + 5))
        lado = ("traspaso_sale" if re.search(r"reemb.*trasp|baja.*switch", tipo) else
                "traspaso_entra" if re.search(r"suscr.*trasp|alta.*switch", tipo) else
                "compra" if re.search(r"suscrip|compra|aportacion", tipo) else
                "venta" if re.search(r"reembolso|venta", tipo) else "")
        if dia and lado and importe:
            a.ordenes.append(_orden(str(f[i]).strip().upper(), str(_celda(f, i + 1)).strip(), dia, lado, abs(importe),
                                    numero(_celda(f, i + 2)), "operaciones"))
    return a
