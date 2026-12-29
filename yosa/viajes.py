"""Viajes: los detecta por fechas y comercios, y calcula lo que costaron de verdad.

Un viaje se reparte por muchas categorías (vuelo, comida, efectivo, taxis). Aquí se
busca cada grupo de días seguidos con gastos propios de estar fuera y se propone
qué movimientos le pertenecen. Nada se cambia hasta que tú lo confirmas: entonces
los movimientos llevan la etiqueta del viaje.
"""

import datetime as dt
import re
from collections import Counter, defaultdict

HUECO = 7            # días sin gastos de viaje que separan dos viajes
ANTICIPO = 90        # días antes en que se suele comprar el vuelo o el hotel

# Comercios que solo se encuentran en un sitio. Sirven para detectar y para proponer el nombre
PISTAS = [(lugar, re.compile(patron)) for lugar, patron in [
    ("Tailandia", r"\bawn\b|eveandboy|lotus s|\bbts\b|central world"),
    ("Italia", r"\batac\b|trenitalia|mercato centrale|\bitalo\b|esselunga|autogrill"),
    ("Francia", r"autoroute|sigean|\bamende|\bsncf\b|\bratp\b|leclerc|intermarche|monoprix|franprix|narbonne"),
    ("Portugal", r"\bcarris\b|pingo doce|metropolitano de lisboa|via verde"),
    ("Reino Unido", r"\btfl\b|\btesco\b|sainsbury|\bpret a manger\b"),
    ("Alemania", r"\bbvg\b|\brewe\b|\bedeka\b|\bdb vertrieb|deutsche bahn"),
    ("Países Bajos", r"\bgvb\b|albert heijn|\bns groep"),
    ("Andorra", r"andorra"),
    ("Marruecos", r"\boncf\b|marrakech|marjane"),
    ("Japón", r"\bsuica\b|\bpasmo\b|familymart|\blawson\b"),
    ("Estados Unidos", r"walgreens|\bcvs\b|\bmta\b"),
    ("", r"\bgrab\b|7 eleven|\b12go\b|1global|airalo|holafly"),
]]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
# Gastos que siguen en casa aunque estés de viaje
DE_CASA = ("edu", "viv", "sus", "imp", "veh.seguro", "veh.taller", "veh.impuestos", "dep.cuotas", "cpr.online",
           "cui.peluqueria", "otr")


def _lugar(m):
    return next((lugar for lugar, p in PISTAS if p.search(m["clave"])), None)


def _de_viaje(L, m):
    return m["cuenta"] in L.corrientes and (L.grupo(m["cat"]) == "via" or _lugar(m) is not None)


def _tramos(L):
    """[(inicio, fin, reservas anticipadas)] de cada estancia fuera."""
    grupos = []
    for m in L.movs:
        if _de_viaje(L, m):
            if grupos and (m["dia"] - grupos[-1][-1]["dia"]).days <= HUECO:
                grupos[-1].append(m)
            else:
                grupos.append([m])
    tramos, sueltos = [], []
    for g in grupos:
        alli = [m for m in g if m["cat"] != "via.trayectos" or _lugar(m) is not None]
        if len({m["dia"] for m in alli}) >= 2 and len(g) >= 3:
            limite = g[0]["dia"] - dt.timedelta(days=ANTICIPO)
            tramos.append((g[0]["dia"], g[-1]["dia"], [m for m in sueltos if m["dia"] >= limite]))
            sueltos = []
        else:
            sueltos += [m for m in g if m["cat"] in ("via.trayectos", "via.alojamiento")]
    return tramos


def propuestos(L):
    """Viajes detectados que aún no has confirmado ni descartado."""
    tramos = _tramos(L)
    if not tramos:
        return []
    un_dia = dt.timedelta(days=1)
    fechas = defaultdict(list)
    for m in L.movs:
        fechas[m["clave"]].append(m["dia"])

    def solo_fuera(clave):
        """Comercio que no aparece nunca cuando estás en casa."""
        return all(any(a - un_dia <= d <= b + un_dia for a, b, _ in tramos) for d in fechas[clave])

    fijos = {r["clave"] for r in L.recurrentes()} | {c["clave"] for c in L.compromisos if c["clave"]}
    out = []
    for a, b, reservas in tramos:
        # Días en los que seguro que estabas allí: hay una compra que solo se puede hacer en ese sitio
        alli = {m["dia"] for m in L.movs if a <= m["dia"] <= b and _lugar(m)}
        filas = []
        for m in [*reservas, *(m for m in L.movs if a - un_dia <= m["dia"] <= b + un_dia)]:
            if L.tipo(m["cat"]) not in ("gasto", "pendiente") or m["clave"] in fijos or m["cuenta"] not in L.corrientes:
                continue
            dentro = a <= m["dia"] <= b
            if _de_viaje(L, m):
                marcado, porque = True, "Reserva previa" if m in reservas else "Gasto de viaje"
            elif m["cat"] == "efe.cajero" and dentro:
                marcado, porque = True, "Efectivo sacado durante el viaje"
            elif m["cat"].startswith(DE_CASA):
                continue
            elif m["cat"].startswith("tpt") and dentro and solo_fuera(m["clave"]):
                marcado, porque = True, "Transporte durante el viaje"
            elif m["cat"] in ("oci.amigos", "pen.entrada"):
                if not dentro:
                    continue
                marcado, porque = False, "Bizum esos días: decide tú"
            elif solo_fuera(m["clave"]):
                # El primer y el último día se mezclan con compras hechas en casa
                marcado = a < m["dia"] < b or m["dia"] in alli
                porque = "Solo compraste ahí esos días" if marcado else "Día de salida o de vuelta: decide tú"
            else:
                continue
            filas.append((m, marcado, porque))
        seguros = [m for m, si, _ in filas if si]
        etiquetas = Counter(m["etiqueta"] for m in seguros)
        if etiquetas[None] <= len(seguros) / 2 or -sum(m["importe"] for m in seguros) < 1000:
            continue        # ya lo tienes etiquetado, o no llega a 10 €
        pid = seguros[0]["id"]
        if pid in L.aj["viajes_ignorados"]:
            continue
        votos = Counter(x for x in (_lugar(m) for m in seguros) if x)
        cuando = f"{MESES[a.month - 1]}" + (f" y {MESES[b.month - 1]}" if b.month != a.month else "")
        lugar = votos.most_common(1)[0][0] if votos else f"Viaje de {cuando}"
        out.append({"id": pid, "nombre": f"{lugar} {b.year}", "desde": a.isoformat(), "hasta": b.isoformat(),
                    "filas": [(m, si, porque) for m, si, porque in filas if not m["etiqueta"]]})
    return out


def etiquetados(L, desde, hasta):
    """Cada viaje o proyecto que has confirmado, con su coste real por categoría."""
    grupos = defaultdict(list)
    for x in L.asientos:
        if x.mov["etiqueta"] and L.tipo(x.cat) in ("gasto", "pendiente") and desde <= x.fecha <= hasta:
            grupos[x.mov["etiqueta"]].append(x)
    out = []
    for nombre, xs in grupos.items():
        por = defaultdict(int)
        for x in xs:
            por[L.grupo(x.cat)] -= x.importe
        # Los días se cuentan sin las reservas hechas semanas antes
        dias = sorted({x.fecha for x in xs})
        alli = [d for i, d in enumerate(dias) if all((b - a).days <= HUECO for a, b in zip(dias[i:], dias[i + 1:]))]
        total = sum(por.values())
        n = (alli[-1] - alli[0]).days + 1
        out.append({"nombre": nombre, "desde": alli[0].isoformat(), "hasta": alli[-1].isoformat(), "dias": n,
                    "total": total, "al_dia": round(total / n), "n": len({x.mov["id"] for x in xs}),
                    "partes": sorted(({"id": g, "nombre": L.cats[g]["nombre"], "valor": v} for g, v in por.items() if v),
                                     key=lambda p: -p["valor"])})
    return sorted(out, key=lambda v: v["desde"], reverse=True)
