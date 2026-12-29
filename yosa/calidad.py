"""Control de calidad: quién ha clasificado cada euro y cuántas veces acierta.

El acierto se mide contra lo que has decidido tú: para cada comercio que has
confirmado o corregido, se mira qué habría dicho cada método por su cuenta.
"""

from collections import defaultdict

from .clasificar import Clasificador, es_comercio

METODOS = {
    "tuyo": "Lo has decidido tú", "estructura": "Lo dice el extracto", "comercio": "Comercios que conozco",
    "gemini": "Gemini", "sugerida": "Propuestas mías sin confirmar", "supuesto": "Supuestos: Bizum y efectivo",
    "nada": "Sin clasificar",
}
EXAMINADOS = ("comercio", "gemini", "sugerida")     # métodos que pueden equivocarse de comercio
IMPORTES_RAROS = {"veh.gasolina": (500, "Menos de 5 € en una gasolinera suele ser un café, aire o un lavado")}


def _metodo(m):
    return "tuyo" if m["origen"] in ("usuario", "regla") else m["origen"] if m["origen"] in METODOS else "nada"


def verdades(con, movs):
    """{clave: categoría} de los comercios que has decidido tú."""
    out = {r["clave"]: r["cat"] for r in con.execute(
        "SELECT * FROM reglas WHERE origen='usuario' AND importe IS NULL ORDER BY id")}
    por = defaultdict(set)
    for m in movs:
        if m["origen"] == "usuario" and not m["partes"] and not m["enlace"]:
            por[m["clave"]].add(m["cat"])
    for clave, cats in por.items():
        if len(cats) == 1:
            out.setdefault(clave, next(iter(cats)))
    return out


def calidad(L):
    C = Clasificador(L.con)
    comercios, dinero, cuantos = defaultdict(list), defaultdict(int), defaultdict(int)
    for m in L.movs:
        if L.tipo(m["cat"]) == "gasto":
            dinero[_metodo(m)] -= m["importe"]
            cuantos[_metodo(m)] += 1
        if es_comercio(m):
            comercios[m["clave"]].append(m)
    opiniones = {r["clave"]: dict(r) for r in L.con.execute("SELECT * FROM opiniones")}
    decidido = {k: v for k, v in verdades(L.con, L.movs).items() if k in comercios}

    examen = {k: {"revisados": 0, "aciertos": 0, "casi": 0, "fallos": []} for k in EXAMINADOS}

    def examinar(metodo, clave, dijo, motivo):
        e, bien = examen[metodo], decidido[clave]
        if dijo not in L.cats or bien not in L.cats:
            return
        e["revisados"] += 1
        if dijo == bien:
            e["aciertos"] += 1
            return
        e["casi"] += L.grupo(dijo) == L.grupo(bien)
        e["fallos"].append({"clave": clave, "nombre": comercios[clave][-1]["nombre"], "dijo": dijo, "era": bien, "motivo": motivo})

    for clave in decidido:
        cat, origen, _, _, motivo, _ = C.automatica(comercios[clave][-1])
        if origen in ("comercio", "sugerida"):
            examinar(origen, clave, cat, motivo)
        regla = next((r for r in C.sugeridas.get(clave, []) if r["origen"] == "gemini"), None)
        o = opiniones.get(clave)
        if (o and o["cat"]) or regla:       # Gemini se examina aunque otro método decidiera antes
            examinar("gemini", clave, o["cat"] if o and o["cat"] else regla["cat"], (o or regla)["motivo"])

    revisar = []
    for clave, ms in comercios.items():
        m = ms[-1]
        if clave in decidido or m["origen"] not in EXAMINADOS or L.tipo(m["cat"]) != "gasto":
            continue
        o = opiniones.get(clave)
        distinta = o["cat"] if o and o["cat"] and o["cat"] != m["cat"] and o["cat"] in L.cats else None
        revisar.append({"clave": clave, "nombre": m["nombre"], "cat": m["cat"], "metodo": m["origen"], "id": m["id"],
                        "motivo": m["motivo"], "veces": len(ms), "total": -sum(x["importe"] for x in ms), "fecha": m["fecha"],
                        "opinion": distinta, "opinion_motivo": o["motivo"] if distinta else None,
                        "coincide": bool(o and o["cat"] == m["cat"] and m["origen"] != "gemini")})
    revisar.sort(key=lambda x: (x["opinion"] is None, -abs(x["total"])))

    raros = []
    for m in L.movs:
        limite, porque = IMPORTES_RAROS.get(m["cat"], (0, ""))
        if limite and -limite < m["importe"] < 0 and m["origen"] != "usuario":
            raros.append({"id": m["id"], "nombre": m["nombre"], "fecha": m["fecha"], "importe": m["importe"], "cat": m["cat"],
                          "porque": porque})
    con_dinero = lambda claves: sum(abs(sum(m["importe"] for m in comercios[c])) for c in claves)
    return {
        "metodos": [{"id": k, "nombre": n, "importe": max(0, dinero[k]), "n": cuantos[k], **examen.get(k, {})}
                    for k, n in METODOS.items() if dinero[k] > 0 or examen.get(k, {}).get("revisados")],
        "revisar": revisar, "raros": raros[-20:],
        "comercios": {"decididos": len(decidido), "por_confirmar": len(revisar), "importe_decidido": con_dinero(decidido),
                      "importe_por_confirmar": sum(abs(x["total"]) for x in revisar)},
        "gemini": {"activo": bool(L.aj["gemini_clave"]), "con_opinion": sum(1 for c in comercios if c in opiniones),
                   "desacuerdos": sum(1 for x in revisar if x["opinion"])},
    }
