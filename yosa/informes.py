"""Informes guardados: una página por periodo, con sus gráficas dentro, que se abre sin la aplicación.

Son la foto de lo que decían tus cuentas el día que las cerraste. Si después corriges
algo, el informe no cambia, pero la lista avisa de que las cifras ya no son las mismas.
"""

import datetime as dt
import json
import re

from . import bd
from .finanzas import fin_mes, meses_entre

ARCHIVO = re.compile(r"^(mes|anio)-\d{4}(-\d{2})?\.html$")


def carpeta():
    return bd.CARPETA / "informes"


def leer(archivo):
    """El informe guardado, en bytes; None si no está o el nombre no es de un informe."""
    ruta = carpeta() / archivo
    return ruta.read_bytes() if ARCHIVO.match(archivo) and ruta.is_file() else None


def rango(L, periodo):
    """'2026-11' o '2026' -> (desde, hasta) dentro de los datos; None si no hay."""
    if not re.match(r"^\d{4}(-(0[1-9]|1[0-2]))?$", periodo or ""):
        return None
    if len(periodo) == 7:
        a = dt.date(int(periodo[:4]), int(periodo[5:]), 1)
        b = fin_mes(periodo)
    else:
        a, b = dt.date(int(periodo), 1, 1), dt.date(int(periodo), 12, 31)
    a, b = max(a, L.inicio), min(b, L.fin)
    return (a, b) if a <= b else None


def cifras(L, periodo):
    """Los números que resumen un periodo; sirven para saber si algo ha cambiado desde que se guardó."""
    a, b = rango(L, periodo)
    r = L.resultados(a, b)
    ingresos, gastos = sum(r["total_ingresos"]), -sum(r["total_gastos"])
    return {"ingresos": ingresos, "gastos": gastos, "ahorro": ingresos - gastos, "patrimonio": L.balance(b)["patrimonio"]}


def lista(L):
    """Todos los periodos con datos, tengan informe o no."""
    if L.vacio:
        return []
    guardados = {r["periodo"]: dict(r) for r in L.con.execute("SELECT * FROM informes")}
    out = []
    for p in [*sorted({m[:4] for m in meses_entre(L.inicio, L.fin)}), *meses_entre(L.inicio, L.fin)]:
        a, b = rango(L, p)
        g = guardados.get(p)
        ahora = cifras(L, p)
        final = fin_mes(p) if len(p) == 7 else dt.date(int(p), 12, 31)
        out.append({
            "periodo": p, "completo": L.fin >= final, "huecos": [[x.isoformat(), y.isoformat()] for x, y in L.huecos_en(a, b)], "hasta": b.isoformat(), "cifras": ahora,
            "pendientes": sum(1 for m in L.movs if m["revisar"] and a <= m["dia"] <= b),
            "guardado": g["guardado"] if g else None,
            "archivo": g["archivo"] if g and (carpeta() / g["archivo"]).is_file() else None,
            "cambios": [k for k, v in json.loads(g["cifras"]).items() if ahora.get(k) != v] if g else [],
        })
    return sorted(out, key=lambda x: (len(x["periodo"]) == 7, x["periodo"]), reverse=True)


def guardar(L, periodo, titulo, html):
    if not rango(L, periodo):
        raise ValueError("periodo")
    archivo = f"{'mes' if len(periodo) == 7 else 'anio'}-{periodo}.html"
    carpeta().mkdir(parents=True, exist_ok=True)
    (carpeta() / archivo).write_text(html, encoding="utf-8")
    L.con.execute("INSERT OR REPLACE INTO informes (periodo, titulo, archivo, hasta, cifras) VALUES (?,?,?,?,?)",
                  (periodo, str(titulo)[:120], archivo, rango(L, periodo)[1].isoformat(), json.dumps(cifras(L, periodo))))
    return archivo
