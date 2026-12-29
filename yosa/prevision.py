"""Previsión: cómo irá tu dinero los próximos meses si sigues igual y si cambias algo.

No adivina: aplica mes a mes tu sueldo, tu gasto habitual, tus pagos anuales y lo que
apartas. Las inversiones se mantienen en su valor de hoy más lo que aportes: no se
supone ninguna ganancia. Los vehículos pierden valor al ritmo que tienes puesto.

Tus objetivos de ahorro se llenan con lo que sobra, el que antes vence primero. Si marcas
que el dinero se gasta (un viaje), sale de tu patrimonio en su fecha.
"""

import datetime as dt

from .finanzas import DIA, dia, fin_mes, mes, sumar_meses
from . import objetivos, viajes

DESTINOS = ("emergencia", "cuenta", "inversion")


def base(L):
    """Supuestos de partida, sacados de tus datos de los últimos 12 meses."""
    desde = max(L.inicio, sumar_meses(L.fin, -12) + DIA)
    n = max(1.0, (L.dias_con_datos(desde, L.fin) - 1) / 30.4)
    total = de_viajes = 0
    en_viaje = {m["id"] for p in viajes.propuestos(L) for m, si, _ in p["filas"] if si}
    for a in L.flujos(desde, L.fin):
        if L.tipo(a.cat) != "gasto":
            continue
        origen = L.por_id.get(a.mov["enlace"]) if a.mov["enlace"] else None
        c = L.compromiso_de(origen or a.mov)
        if c and c["meses"] > 1:
            continue        # los pagos anuales van aparte, en su mes
        total -= a.importe
        if a.mov["etiqueta"] or a.mov["id"] in en_viaje:
            de_viajes -= a.importe
    return {"sueldo": L.ingreso_mensual, "gasto": max(0, round(total / n)),
            "aporte_emergencia": L.aj["aporte_emergencia"], "aporte_inversion": L.aj["aporte_inversion"],
            "sobrante": "emergencia", "puntuales": []}, max(0, round(de_viajes / n))


def simular(L, s, meses):
    """Aplica los supuestos mes a mes. Devuelve los puntos y los hitos."""
    plan = L.plan()
    hoy = L.balance(L.fin)["partidas"]
    suma = lambda *roles: sum(p["valor"] for p in hoy if p["rol"] in roles and p["grupo"] in ("efectivo", "reservas"))
    cuenta, emergencia, anual, ahorro = suma("principal"), suma("emergencia"), suma("anual"), suma("ahorro")
    inversion = sum(p["valor"] for p in hoy if p["grupo"] == "inversiones")
    deudas = sum(p["valor"] for p in hoy if p["grupo"] == "deudas")
    meta = plan["emergencia"]["meta"]
    pagos = []
    for c in plan["compromisos"]:
        f = dia(c["proxima"])
        while c["meses"] > 1 and f <= sumar_meses(L.fin, meses + 1):
            if f > L.fin:
                pagos.append((mes(f), c["nombre"], c["importe"]))
            f = sumar_meses(f, c["meses"])
    vehiculos = lambda f: sum(L.valor_bien(b, f) or 0 for b in L.bienes if b["tipo"] in ("coche", "moto", "otro"))
    puntos, hitos = [], {"emergencia": None, "en_rojo": None, "objetivos": {}}

    # Lo que ya tienes para cada objetivo se aparta de donde está, para no contarlo dos veces
    metas = objetivos.activos(L)
    for o in metas:
        if o["grupo"] == "inversiones":
            inversion -= o["ahorrado"]
        elif o["rol"] == "emergencia":
            emergencia -= o["ahorrado"]
        elif o["rol"] == "anual":
            anual -= o["ahorrado"]
        elif o["rol"] == "ahorro":
            ahorro -= o["ahorrado"]
        else:
            o["ahorrado"] = min(o["ahorrado"], max(0, cuenta))
            cuenta -= o["ahorrado"]
        o["hecho"] = o["gastado"] = False
        if o["ahorrado"] >= o["importe"]:
            o["hecho"], hitos["objetivos"][o["id"]] = True, "ya"

    def anotar(f, texto, detalles=()):
        fuera = vehiculos(f)
        apartado = sum(o["ahorrado"] for o in metas)
        puntos.append({"fecha": f.isoformat(), "mes": texto, "cuenta": cuenta, "emergencia": emergencia, "anual": anual,
                       "ahorro": ahorro, "inversiones": inversion, "vehiculos": fuera, "deudas": deudas, "objetivos": apartado,
                       "objetivos_de": {o["id"]: o["ahorrado"] for o in metas},
                       "patrimonio": cuenta + emergencia + anual + ahorro + inversion + fuera + deudas + apartado,
                       "pagos": [{"nombre": n, "importe": x} for n, x in detalles]})

    anotar(L.fin, "hoy")
    if emergencia >= meta > 0:
        hitos["emergencia"] = "ya"
    # Lo que queda del mes en curso: la parte de gasto que falta y el sueldo si aún no ha llegado
    actual, ultimo = mes(L.fin), fin_mes(mes(L.fin))
    parte = (ultimo - L.fin).days / ultimo.day
    cobrado = any(a.cat == "ing.nomina" and mes(a.fecha) == actual for a in L.asientos)
    for i in range(0 if parte else 1, meses + 1):
        f = fin_mes(mes(sumar_meses(L.fin.replace(day=1), i)))
        m, entero = mes(f), i > 0
        suyos = [(n, x) for mm, n, x in pagos if mm == m]
        previstos = [(p["nombre"], p["importe"]) for p in s["puntuales"] if p["mes"] == m]
        entra = s["sueldo"] if entero or not cobrado else 0
        sale = round(s["gasto"] * (1 if entero else parte)) + sum(x for _, x in previstos)
        sobra = entra - sale
        if entero:
            anual += plan["cuota"]
            sobra -= plan["cuota"]
            inversion += s["aporte_inversion"]
            sobra -= s["aporte_inversion"]
        for _, x in suyos:      # sale del fondo anual y, si no llega, de la cuenta
            del_fondo = min(max(0, anual), x)
            anual -= del_fondo
            sobra -= x - del_fondo
        if entero:
            fijo = min(s["aporte_emergencia"], max(0, meta - emergencia))
            emergencia += fijo
            sobra -= fijo
        if sobra > 0 and entero:
            def al_fondo(sobra, emergencia):
                aparta = min(sobra, max(0, meta - emergencia)) if s["sobrante"] in ("emergencia", "inversion") else 0
                return sobra - aparta, emergencia + aparta
            if not L.aj["objetivos_antes"]:
                sobra, emergencia = al_fondo(sobra, emergencia)
            for o in metas:
                aparta = 0 if o["hecho"] else min(sobra, o["importe"] - o["ahorrado"])
                o["ahorrado"] += aparta
                sobra -= aparta
                if not o["hecho"] and o["ahorrado"] >= o["importe"]:
                    o["hecho"], hitos["objetivos"][o["id"]] = True, m
            sobra, emergencia = al_fondo(sobra, emergencia)
            if s["sobrante"] == "inversion":
                inversion += sobra
                sobra = 0
        cuenta += sobra
        if not hitos["emergencia"] and emergencia >= meta > 0:
            hitos["emergencia"] = m
        if not hitos["en_rojo"] and cuenta < 0:
            hitos["en_rojo"] = m
        compras = []
        for o in metas:         # llegada la fecha se gasta; si no está completo, se espera a que lo esté
            if o["gastar"] and o["hecho"] and not o["gastado"] and m >= mes(dia(o["fecha"])):
                compras.append((o["nombre"], o["ahorrado"]))
                o["ahorrado"], o["gastado"] = 0, True
        anotar(f, m, [*suyos, *previstos, *compras])
    return puntos, hitos


def metas(L):
    """Objetivos con su veredicto, mirando hasta la fecha del último."""
    lista = objetivos.activos(L)
    if L.vacio or not lista:
        return []
    ultimo = max(dia(o["fecha"]) for o in lista)
    meses = max(24, min(120, (ultimo.year - L.fin.year) * 12 + ultimo.month - L.fin.month + 12))
    return objetivos.resumen(L, simular(L, _supuestos(L)[1], meses))


def _supuestos(L):
    """(de partida, los tuyos, cuánto del gasto son viajes)"""
    partida, de_viajes = base(L)
    mios = {k: v for k, v in L.aj["previstos"].items() if k in partida}
    mios["puntuales"] = [p for p in mios.get("puntuales", []) if p["mes"] > mes(L.fin)]
    return partida, {**partida, **mios}, de_viajes


def prevision(L, meses=12):
    if L.vacio:
        return None
    partida, supuestos, de_viajes = _supuestos(L)
    igual, hitos_igual = simular(L, partida, meses)
    cambiado = supuestos != partida
    puntos, hitos = simular(L, supuestos, meses) if cambiado else (igual, hitos_igual)
    plan = L.plan()
    desde = max(L.inicio, sumar_meses(L.fin, -12) + DIA)
    return {"huecos": [[a.isoformat(), b.isoformat()] for a, b in L.huecos_en(desde, L.fin)],
            "objetivos": [{"id": o["id"], "nombre": o["nombre"], "fecha": o["fecha"], "importe": o["importe"]} for o in objetivos.activos(L)],
            "base": partida, "supuestos": supuestos, "cambiado": cambiado, "gasto_viajes": de_viajes, "cuota": plan["cuota"],
            "meta": plan["emergencia"]["meta"], "meses_meta": plan["emergencia"]["meses_meta"],
            "igual": {"puntos": igual, "hitos": hitos_igual}, "tuyo": {"puntos": puntos, "hitos": hitos},
            "sobra": supuestos["sueldo"] - supuestos["gasto"] - plan["cuota"], "sobra_igual": partida["sueldo"] - partida["gasto"] - plan["cuota"]}
