"""Vuelca un extracto en la base de datos sin duplicar nada.

Regla: el extracto más reciente manda en el periodo que cubre. Puedes subir
siempre «de enero a hoy» o mes a mes, con solapes: tus categorías, notas y
etiquetas se conservan.

El extracto normal de la cuenta («Account statement») no añade movimientos: solo
completa los que ya hay con lo que el consolidado calla, como quién envía un Bizum.
"""

import datetime as dt
import hashlib
import json

from . import bd
from .clasificar import clasificar, clave, con_sentido, persona
from .extracto import ExtractoNoValido, es_extracto_normal, leer, leer_normal, normalizar

ANOTACIONES = ("cat", "origen", "confianza", "revisar", "motivo", "sugerencia", "contra", "nota", "etiqueta",
               "enlace", "partes", "detalle")


def _id_cuenta(c):
    return c.tipo if c.tipo != "bolsillo" else "bolsillo:" + normalizar(c.nombre)


def _rol_inicial(c):
    if c.tipo == "fondo":
        return "emergencia"
    if c.tipo == "bolsillo":
        n = normalizar(c.nombre)
        return "anual" if "anual" in n or "seguro" in n else "emergencia" if "emergenc" in n else "ahorro"
    return {"principal": "principal"}.get(c.tipo, "inversion")


def importar(con, datos, archivo):
    if es_extracto_normal(datos):
        return completar(con, datos)
    ext = leer(datos, archivo)
    desde, hasta = ext.desde.isoformat(), ext.hasta.isoformat()
    huella = hashlib.sha256(datos).hexdigest()
    con.execute("DELETE FROM extractos WHERE huella=? OR (desde=? AND hasta=?)", (huella, desde, hasta))
    n_ext = con.execute(
        "INSERT INTO extractos (archivo, huella, desde, hasta, posiciones, avisos) VALUES (?,?,?,?,?,?)",
        (archivo, huella, desde, hasta, json.dumps(ext.posiciones), json.dumps(ext.avisos))).lastrowid
    if ext.titular and not bd.ajustes(con)["titular"]:
        bd.guardar_ajuste(con, "titular", ext.titular)

    nuevos = total = 0
    vispera = (ext.desde - dt.timedelta(days=1)).isoformat()
    for c in ext.cuentas:
        cid = _id_cuenta(c)
        con.execute("INSERT OR IGNORE INTO cuentas VALUES (?,?,?,?)", (cid, c.nombre, c.tipo, _rol_inicial(c)))
        con.execute("INSERT OR REPLACE INTO saldos VALUES (?,?,?,'inicial',?)", (cid, vispera, c.inicial, n_ext))
        con.execute("INSERT OR REPLACE INTO saldos VALUES (?,?,?,'final',?)", (cid, hasta, c.final, n_ext))
        if c.tipo in ("principal", "bolsillo"):
            n, t = _movimientos(con, cid, c.movimientos, desde, hasta, n_ext)
            nuevos, total = nuevos + n, total + t

    con.execute("DELETE FROM operaciones WHERE fecha BETWEEN ? AND ?", (desde, hasta))
    con.executemany(
        "INSERT INTO operaciones (extracto, fecha, producto, lado, simbolo, unidades, importe, comision) "
        "VALUES (?,?,?,?,?,?,?,?)",
        [(n_ext, o.fecha.isoformat(), o.producto, o.lado, o.simbolo, o.unidades, o.importe, o.comision)
         for o in ext.operaciones])
    clasificar(con)
    return {"desde": desde, "hasta": hasta, "movimientos": total, "nuevos": nuevos, "avisos": ext.avisos}


def _movimientos(con, cid, movs, desde, hasta, n_ext):
    antes = {r["id"]: dict(r) for r in con.execute(
        "SELECT * FROM movimientos WHERE cuenta=? AND fecha BETWEEN ? AND ?", (cid, desde, hasta))}
    vistos, filas = {}, []
    for i, m in enumerate(movs):
        base = f"{cid}|{m.fecha}|{m.descripcion}|{m.importe}|{m.saldo}"
        vistos[base] = vistos.get(base, 0) + 1
        mid = hashlib.sha1(f"{base}|{vistos[base]}".encode()).hexdigest()[:16]
        filas.append((mid, i, m))
    actuales = {mid for mid, _, _ in filas}
    # Movimientos que han cambiado de fecha o de saldo entre extractos: se les pasa lo que anotaste
    huerfanos = [a for k, a in antes.items() if k not in actuales]
    cambios, nuevos = {}, 0
    for mid, i, m in filas:
        if mid in antes:
            con.execute("UPDATE movimientos SET orden=?, extracto=? WHERE id=?", (i, n_ext, mid))
            continue
        previo = min((a for a in huerfanos if a["descripcion"] == m.descripcion and a["importe"] == m.importe
                      and abs((dt.date.fromisoformat(a["fecha"]) - m.fecha).days) <= 7),
                     key=lambda a: abs((dt.date.fromisoformat(a["fecha"]) - m.fecha).days), default=None)
        nota = {k: previo[k] for k in ANOTACIONES} if previo else {}
        if previo:
            huerfanos.remove(previo)
            cambios[previo["id"]] = mid
        else:
            nuevos += 1
        fila = {"id": mid, "cuenta": cid, "fecha": m.fecha.isoformat(), "orden": i, "descripcion": m.descripcion,
                "tipo": m.tipo, "importe": m.importe, "saldo": m.saldo, "comision": m.comision,
                "conciliado": int(m.conciliado), "clave": clave(m.descripcion, nota.get("detalle")), "extracto": n_ext, **nota}
        con.execute(f"INSERT INTO movimientos ({','.join(fila)}) VALUES ({','.join('?' * len(fila))})",
                    list(fila.values()))
    for viejo in antes:
        if viejo not in actuales:
            con.execute("DELETE FROM movimientos WHERE id=?", (viejo,))
    for viejo, nuevo in cambios.items():
        con.execute("UPDATE movimientos SET enlace=? WHERE enlace=?", (nuevo, viejo))
    return nuevos, len(filas)


def completar(con, datos):
    """Añade a cada movimiento el detalle que trae el extracto normal. No crea ni borra nada."""
    filas = leer_normal(datos)
    mios = [dict(r) for r in con.execute("SELECT * FROM movimientos WHERE cuenta='principal' ORDER BY fecha, orden")]
    if not mios:
        raise ExtractoNoValido("Sube primero el extracto consolidado («Consolidated statement»): es el que trae todas "
                               "tus cuentas. Este solo sirve para completar sus datos.")
    por_importe = {}
    for m in mios:
        por_importe.setdefault(m["importe"], []).append(m)
    encontrados = identificados = 0
    usados, dudosos = set(), [m for m in mios if normalizar(m["descripcion"]) in ("money added via bizum", "top up")]
    dentro = [m for m in dudosos if filas[0].fecha <= dt.date.fromisoformat(m["fecha"]) <= filas[-1].fecha]
    for f in filas:
        def lejos(m):
            # El saldo es casi una huella: si coincide, es ese movimiento
            return (m["saldo"] != f.saldo, abs((dt.date.fromisoformat(m["fecha"]) - f.fecha).days))
        cerca = [m for m in por_importe.get(f.importe, []) if m["id"] not in usados
                 and abs((dt.date.fromisoformat(m["fecha"]) - f.fecha).days) <= 3]
        if not cerca:
            continue
        m = min(cerca, key=lejos)
        usados.add(m["id"])
        encontrados += 1
        if not con_sentido(m) or normalizar(f.descripcion) == normalizar(m["descripcion"]) or not persona(f.descripcion):
            continue
        if m in dudosos:
            identificados += 1
            con.execute("UPDATE movimientos SET detalle=?, clave=? WHERE id=?",
                        (f.descripcion[:200], clave(m["descripcion"], f.descripcion), m["id"]))
    if not encontrados:
        raise ExtractoNoValido("Ningún movimiento de este extracto coincide con los que ya tienes. "
                               "Comprueba que es de tu cuenta en euros y del mismo periodo.")
    clasificar(con)
    return {"detalle": True, "coinciden": encontrados, "bizum": len(dentro), "identificados": identificados}
