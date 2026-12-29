"""Cierre mensual: qué ha pasado este mes comparado con el anterior y con lo normal."""

import datetime as dt
from collections import Counter, defaultdict

from .finanzas import DIA, MESES, dia, eur, fin_mes, mes, meses_entre, sumar_meses, tramo


def _gasto(L, a, b):
    """Gasto por grupo, por comercio y por día entre dos fechas."""
    grupos, quien, dias = defaultdict(int), defaultdict(int), defaultdict(int)
    for x in L.flujos(a, b):
        if L.tipo(x.cat) == "gasto":
            grupos[L.grupo(x.cat)] -= x.importe
            quien[(L.grupo(x.cat), x.mov["nombre"])] -= x.importe
            dias[x.fecha.day] -= x.importe
    return grupos, quien, dias


def cierre(L, m=None):
    if L.vacio:
        return None
    m = m if m and mes(L.inicio) <= m <= mes(L.fin) else mes(L.fin)
    a, final = dt.date(int(m[:4]), int(m[5:]), 1), fin_mes(m)
    b = min(final, L.fin)
    r = L.resultados(a, b)
    ingresos, gastos = sum(r["total_ingresos"]), -sum(r["total_gastos"])
    ahora, quien, dias = _gasto(L, a, b)

    # Con qué se compara: el mes anterior y la media de los (hasta) 6 anteriores, siempre meses completos
    previos = [x for x in meses_entre(max(L.inicio, sumar_meses(a, -6)), a - DIA) if a > L.inicio] if a > L.inicio else []
    if previos and L.inicio.day > 1 and previos[0] == mes(L.inicio):
        previos = previos[1:]
    # Un mes al que le faltan días no es un mes normal: bajaría la media
    previos = [x for x in previos if not L.huecos_en(dt.date(int(x[:4]), int(x[5:]), 1), fin_mes(x))]
    hay_antes = mes(a - DIA) in previos
    antes, _, dias_antes = _gasto(L, sumar_meses(a, -1), a - DIA) if hay_antes else ({}, {}, {})
    total, quien_total = Counter(), Counter()
    for x in previos:
        g, q, _ = _gasto(L, dt.date(int(x[:4]), int(x[5:]), 1), fin_mes(x))
        total.update(g)
        quien_total.update(q)
    n = len(previos)
    filas = []
    for g in {*ahora, *total}:
        media = round(total.get(g, 0) / n) if n else None
        # El comercio que más explica la diferencia con lo normal
        difs = {k[1]: quien.get(k, 0) - (quien_total.get(k, 0) / n if n else 0) for k in {*quien, *quien_total} if k[0] == g}
        dif = ahora.get(g, 0) - (media or 0)
        causa = max(difs, key=lambda k: difs[k] * (1 if dif >= 0 else -1), default=None) if n else None
        filas.append({"id": g, "nombre": L.cats[g]["nombre"], "gastado": ahora.get(g, 0), "media": media,
                      "anterior": antes.get(g, 0) if hay_antes else None, "limite": L.presupuestos.get(g), "causa": causa,
                      "causa_importe": round(difs[causa]) if causa else 0})
    filas.sort(key=lambda f: -max(f["gastado"], f["media"] or 0))

    def acumulado(por_dia, ultimo):
        out, s = [], 0
        for d in range(1, ultimo + 1):
            s += por_dia.get(d, 0)
            out.append(s)
        return out

    p = L.puente(a, b)
    anuales = [{"nombre": c["nombre"], "importe": -x["importe"]} for x in L.movs if a <= x["dia"] <= b
               for c in [L.compromiso_de(x)] if c and c["meses"] > 1]
    pend = [x for x in L.movs if x["revisar"] and a <= x["dia"] <= b]
    traspaso = lambda *cats: -sum(x.importe for x in L.asientos if x.mov["cuenta"] in L.corrientes and a <= x.fecha <= b
                                  and (x.cat in cats or L.tipo(x.cat) in cats))
    out = {
        "mes": m, "desde": a.isoformat(), "hasta": b.isoformat(), "completo": b == final, "comparados": previos,
        "ingresos": ingresos, "gastos": gastos, "ahorro": ingresos - gastos, "sueldo": L.ingreso_mensual,
        "gastos_anterior": sum(antes.values()) if hay_antes else None, "gastos_media": round(sum(total.values()) / n) if n else None,
        "patrimonio": p["final"], "patrimonio_antes": p["inicial"], "puente": p, "categorias": filas,
        "dias": {"este": acumulado(dias, b.day), "anterior": acumulado(dias_antes, (a - DIA).day) if hay_antes else [],
                 "total": final.day},
        "mayores": [{"id": x["id"], "nombre": x["nombre"], "fecha": x["fecha"], "importe": x["importe"], "cat": x["cat"]}
                    for x in sorted((x for x in L.movs if a <= x["dia"] <= b and x["importe"] < 0 and L.tipo(x["cat"]) == "gasto"),
                                    key=lambda x: x["importe"])[:8]],
        "anuales": anuales, "pendientes": {"n": len(pend), "importe": sum(abs(x["importe"]) for x in pend)},
        "invertido": traspaso("inversion"), "reservado": traspaso("tsp.emergencia", "tsp.anual", "tsp.ahorro"),
        "meses": meses_entre(L.inicio, L.fin), "huecos": [[x.isoformat(), y.isoformat()] for x, y in L.huecos_en(a, b)],
        "falta": " y ".join(tramo(x, y) for x, y in L.huecos_en(a, b)),
        "hace_un_anio": None,
    }
    c = L.comparar(a, b)
    if c:
        out["hace_un_anio"] = {"ingresos": sum(c["antes"]["ingresos"]), "gastos": sum(c["antes"]["gastos"])}
    out["conclusiones"] = _conclusiones(out)
    return out


def _conclusiones(c):
    """Lo que diría un director financiero al cerrar el mes. Solo hechos."""
    out, nombre = [], MESES[int(c["mes"][5:]) - 1]
    if c["huecos"]:
        out.append(f"Faltan los movimientos {c['falta']}: las cifras de este mes no están completas.")
    if c["ingresos"] > 0:
        parte = round(100 * c["ahorro"] / c["ingresos"])
        out.append(f"Has ahorrado {eur(c['ahorro'])}, el {parte} % de lo que has ingresado." if c["ahorro"] >= 0 else
                   f"Has gastado {eur(-c['ahorro'])} más de lo que has ingresado.")
    else:
        out.append(f"No consta ningún ingreso en {'los días que sí tengo' if c['huecos'] else nombre}. Has gastado {eur(c['gastos'])}.")
    # Con días sin datos, compararse con otros meses solo diría que has gastado «menos»
    if c["gastos_media"] and not c["huecos"]:
        dif, n = c["gastos"] - c["gastos_media"], len(c["comparados"])
        hasta = "" if c["completo"] else f"Hasta el día {int(c['hasta'][8:])} "
        has = "Has" if c["completo"] else "has"
        # Con uno o dos meses no se puede hablar de «lo normal»
        contra = ("que en un mes normal" if n > 2 else "que la media de dos meses anteriores" if n == 2 else
                  f"que en {MESES[int(c['comparados'][0][5:]) - 1]}")
        if abs(dif) > 0.05 * c["gastos_media"]:
            out.append(f"{hasta}{has} gastado {eur(abs(dif))} {'más' if dif > 0 else 'menos'} {contra} ({eur(c['gastos_media'])}).")
        else:
            out.append(f"{hasta}{has} gastado prácticamente lo mismo {contra} ({eur(c['gastos_media'])}).")
        cambios = sorted((f for f in c["categorias"] if f["media"] is not None), key=lambda f: f["media"] - f["gastado"])
        sube = [f for f in cambios if f["gastado"] - f["media"] > 2000][:2]
        baja = [f for f in reversed(cambios) if f["media"] - f["gastado"] > 2000][:1]
        for f in sube:
            por = f", sobre todo por «{f['causa']}»" if f["causa_importe"] > 0.5 * (f["gastado"] - f["media"]) else ""
            out.append(f"{f['nombre']} sube {eur(f['gastado'] - f['media'])}{por}.")
        for f in baja:
            out.append(f"{f['nombre']} baja {eur(f['media'] - f['gastado'])}.")
    y = c["hace_un_anio"]
    if y and y["gastos"] and not c["huecos"] and abs(c["gastos"] - y["gastos"]) > 1000:
        out.append(f"Hace un año, en {nombre}, gastaste {eur(y['gastos'])}: {eur(abs(c['gastos'] - y['gastos']))} "
                   f"{'menos' if c['gastos'] > y['gastos'] else 'más'} que ahora.")
    pasados = [f for f in c["categorias"] if f["limite"] and f["gastado"] > f["limite"]]
    if pasados:
        out.append("Te has pasado del presupuesto en " + ", ".join(f"{f['nombre']} ({eur(f['gastado'] - f['limite'])})" for f in pasados) + ".")
    if c["anuales"]:
        out.append("Este mes incluye pagos anuales: " + ", ".join(f"{x['nombre']} ({eur(x['importe'])})" for x in c["anuales"]) + ".")
    if c["pendientes"]["n"]:
        n = c["pendientes"]["n"]
        out.append(f"Las cifras son provisionales: {n} {'movimiento' if n == 1 else 'movimientos'} por aclarar, de {eur(c['pendientes']['importe'])}.")
    return out
