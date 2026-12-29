"""Datos para la declaración de la renta: qué has vendido y cobrado en un año, y qué pérdidas te guardas.

Reúne cifras; no es la declaración ni sustituye a un asesor. Reglas que aplica (manual
de la Agencia Tributaria, IRPF 2025):
* Ganancia o pérdida = valor de venta − valor de compra − comisiones. Todo va a la base del ahorro.
* Las pérdidas se restan primero de las ganancias. Si queda saldo negativo, se resta de intereses y
  dividendos hasta el 25 % de estos, y lo que sobre se guarda para los cuatro años siguientes.
* En cripto, las unidades que se venden son las que se compraron primero.
"""

import datetime as dt
from collections import defaultdict

from .finanzas import DIA, dia

PRODUCTOS = {"cripto": "Cripto", "acciones": "Acciones"}


def _resultado(v):
    return (v["venta"] or 0) - (v["compra"] or 0) - (v["comision"] or 0)


def _anio(L, filas, a):
    """Todo lo que hay que declarar de un año, antes de compensar."""
    suyas = [f for f in filas if f["fecha"][:4] == str(a)]
    ventas = [{**v, "resultado": _resultado(v)} for v in suyas if v["clase"] == "venta"]
    grupos = {}
    for v in ventas:
        g = grupos.setdefault((v["producto"], v["simbolo"]), {
            "producto": v["producto"], "simbolo": v["simbolo"], "n": 0, "venta": 0, "compra": 0, "comision": 0, "resultado": 0})
        g["n"] += 1
        for k in ("venta", "compra", "comision", "resultado"):
            g[k] += v[k] or 0
    por_mes = [0] * 12
    for v in ventas:
        por_mes[int(v["fecha"][5:7]) - 1] += v["resultado"]

    cobros = defaultdict(lambda: {"bruto": 0, "retencion": 0, "comision": 0})
    for f in suyas:
        if f["clase"] in ("dividendo", "interes"):
            nombre = f"Dividendos de {f['simbolo']}" if f["clase"] == "dividendo" else "Fondo monetario de Revolut"
            for k in ("bruto", "retencion", "comision"):
                cobros[(f["clase"], nombre)][k] += f[k] or 0
    for m in L.movs:
        if m["cuenta"] in L.bancos and m["fecha"][:4] == str(a) and m["tipo"] in ("Interes", "Retencion"):
            c = cobros[("interes", f"Intereses de {L.bancos[m['cuenta']]['nombre']}")]
            c["bruto" if m["tipo"] == "Interes" else "retencion"] += m["importe"] if m["tipo"] == "Interes" else -m["importe"]
    cobros = [{"clase": k[0], "nombre": k[1], **v} for k, v in sorted(cobros.items()) if any(v.values())]
    return {"ventas": ventas, "activos": sorted(grupos.values(), key=lambda g: g["resultado"]), "por_mes": por_mes, "cobros": cobros,
            "ganancias": sum(v["resultado"] for v in ventas), "rendimientos": sum(c["bruto"] for c in cobros),
            "retenciones": sum(c["retencion"] for c in cobros),
            "reembolsos": sum(m["importe"] for m in L.movs if m["importe"] > 0 and (m["contra"] or "").startswith("if:")
                              and m["fecha"][:4] == str(a))}


def _compensar(datos, guardadas, a):
    """Resta pérdidas de ganancias, por orden, y devuelve lo que queda por declarar y por guardar."""
    pasos, g, r = [], datos["ganancias"], datos["rendimientos"]
    guardadas = [dict(x) for x in guardadas if x["anio"] >= a - 4]

    def usar(tope, donde):
        """Gasta pérdidas de años anteriores, las más antiguas primero."""
        total = 0
        for x in guardadas:
            n = min(x["importe"], tope - total)
            if n > 0:
                x["importe"] -= n
                total += n
                pasos.append({"texto": f"Pérdidas de {x['anio']} restadas de {donde}", "importe": n})
        return total

    if g > 0:
        g -= usar(g, "tus ganancias")
    limite = max(0, r) * 25 // 100
    if g < 0:
        n = min(-g, limite)
        if n:
            pasos.append({"texto": "Pérdidas restadas de intereses y dividendos (máximo, el 25 %)", "importe": n})
        r, limite, resto = r - n, limite - n, -g - n
        if resto:
            guardadas.append({"anio": a, "importe": resto})
        g = 0
    r -= usar(limite, "intereses y dividendos (máximo, el 25 %)")
    return {"tributa": g + r, "pasos": pasos}, [x for x in guardadas if x["importe"] > 0]


def _avisos(L, datos, a):
    out = []
    ini, fin = max(dt.date(a, 1, 1), L.inicio), min(dt.date(a, 12, 31), L.fin)
    if ini > dt.date(a, 1, 1) or fin < dt.date(a, 12, 31):
        out.append({"id": "incompleto", "texto": f"Tus datos de {a} van del {ini.day}/{ini.month} al {fin.day}/{fin.month}. "
                                                 "Sube un extracto que cubra el año entero antes de usar estas cifras."})
    for x, y in L.huecos_en(ini, fin):
        out.append({"id": "hueco", "texto": f"Faltan los días del {x.day}/{x.month} al {y.day}/{y.month}."})
    # Una pérdida en acciones no se puede restar todavía si se recompra lo mismo en dos meses
    compras = defaultdict(list)
    for o in L.ops:
        if o["producto"] == "acciones" and o["lado"] == "compra":
            compras[o["simbolo"]].append(dia(o["fecha"]))
    raras = sorted({v["simbolo"] for v in datos["ventas"] if v["producto"] == "acciones" and v["resultado"] < 0
                    and any(d.isoformat() != v["compra_fecha"] and abs((d - dia(v["fecha"])).days) <= 61 for d in compras[v["simbolo"]])})
    if raras:
        out.append({"id": "recompra", "texto": f"Vendiste {', '.join(raras)} con pérdida y compraste lo mismo a menos de dos meses. "
                                               "Esa pérdida puede no contar este año: consúltalo."})
    # Lo primero que se compró es lo primero que se vende
    for s in sorted({v["simbolo"] for v in datos["ventas"] if v["producto"] == "cripto"}):
        orden = [v["compra_fecha"] for v in sorted((v for v in datos["ventas"] if v["producto"] == "cripto" and v["simbolo"] == s),
                                                   key=lambda v: (v["fecha"], v["compra_fecha"] or ""))]
        if any(x and y and y < x for x, y in zip(orden, orden[1:])):
            out.append({"id": "orden", "texto": f"En {s}, Revolut no vende siempre primero lo que compraste primero, como pide Hacienda. "
                                                "Revisa el coste antes de declararlo."})
    if datos["reembolsos"]:
        out.append({"id": "fondos", "texto": "Has reembolsado fondos en MyInvestor. Su ganancia y su retención están en el informe fiscal "
                                             "que te da MyInvestor, no aquí."})
    return out


def renta(L, a=None):
    filas = [dict(r) for r in L.con.execute("SELECT * FROM fiscal ORDER BY fecha, id")]
    if L.vacio:
        return None
    anios = list(range(L.inicio.year, L.fin.year + 1))
    a = a if a in anios else anios[-1]
    guardadas, elegido = [], None
    for x in anios:
        datos = _anio(L, filas, x)
        antes = [dict(g) for g in guardadas if g["anio"] >= x - 4]
        final, guardadas = _compensar(datos, guardadas, x)
        if x == a:
            elegido = {**datos, **final, "traias": antes, "guardas": [{**g, "hasta": g["anio"] + 4} for g in guardadas]}
    return {"anio": a, "anios": anios, "nombres": PRODUCTOS, **elegido, "avisos": _avisos(L, elegido, a),
            "sin_detalle": not filas and any(o["lado"] == "venta" for o in L.ops)}
