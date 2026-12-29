"""Objetivos de ahorro: cuánto apartar cada mes y si llegas a tiempo.

El dinero no se inventa: sale de lo que te sobra en la Previsión. Se reparte primero al
objetivo que antes vence; así, si uno no llega, es que de verdad no llega.
"""

from .finanzas import dia, mes


def activos(L):
    """Objetivos en marcha con lo que ya tienen, por fecha."""
    partidas = {p["id"]: p for p in L.balance(L.fin)["partidas"]} if not L.vacio else {}
    out = []
    for o in L.con.execute("SELECT * FROM objetivos WHERE estado='activo' ORDER BY fecha, id"):
        p = partidas.get(o["partida"]) if o["partida"] else None
        out.append({**dict(o), "ahorrado": max(0, p["valor"]) if p else 0 if o["partida"] else o["ahorrado"] or 0,
                    "donde": p["nombre"] if p else None, "grupo": p["grupo"] if p else None, "rol": p["rol"] if p else None,
                    "perdida": bool(o["partida"] and not p)})
    return out


def resumen(L, previsto):
    """Cada objetivo con su veredicto. `previsto` es el resultado de prevision.simular."""
    puntos, hitos = previsto
    out = []
    for o in activos(L):
        falta = max(0, o["importe"] - o["ahorrado"])
        quedan = max(0, (dia(o["fecha"]).year - L.fin.year) * 12 + dia(o["fecha"]).month - L.fin.month)
        llega = hitos["objetivos"].get(o["id"])
        fecha = mes(dia(o["fecha"]))
        out.append({**o, "falta": falta, "meses": quedan, "al_mes": -(-falta // quedan) if quedan else falta, "llega": llega,
                    "a_tiempo": not falta or bool(llega and llega <= fecha),
                    "tendra": next((x["objetivos_de"].get(o["id"], 0) for x in reversed(puntos) if x["mes"] <= fecha or x["mes"] == "hoy"), 0)
                    if falta else o["importe"]})
    return out
