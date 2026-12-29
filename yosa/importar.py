"""Vuelca un extracto en la base de datos sin duplicar nada.

Regla: el extracto más reciente manda en el periodo que cubre. Puedes subir
siempre «de enero a hoy» o mes a mes, con solapes: tus categorías, notas y
etiquetas se conservan.

El extracto normal de la cuenta («Account statement») no añade movimientos: solo
completa los que ya hay con lo que el consolidado calla, como quién envía un Bizum.

Los archivos de MyInvestor van a sus propias cuentas y no cambian el periodo que cubren
tus datos: ese lo marca Revolut.

Lo que decides se guarda aparte (`memoria`) cuando un movimiento desaparece, para
devolvérselo si vuelve: así vaciar los movimientos no te hace empezar de cero.
"""

import datetime as dt
import hashlib
import json

from . import bd, myinvestor
from .clasificar import clasificar, clave, con_sentido, persona
from .extracto import ExtractoNoValido, es_extracto_normal, leer, leer_normal, normalizar

ANOTACIONES = ("cat", "origen", "confianza", "revisar", "motivo", "sugerencia", "contra", "nota", "etiqueta",
               "enlace", "partes", "detalle")
_NOTABLE = "(origen='usuario' OR nota IS NOT NULL OR etiqueta IS NOT NULL OR detalle IS NOT NULL)"


def _id_cuenta(c):
    return c.tipo if c.tipo != "bolsillo" else "bolsillo:" + normalizar(c.nombre)


def _rol_inicial(c):
    if c.tipo == "fondo":
        return "emergencia"
    if c.tipo == "bolsillo":
        n = normalizar(c.nombre)
        return "anual" if "anual" in n or "seguro" in n else "emergencia" if "emergenc" in n else "ahorro"
    return {"principal": "principal"}.get(c.tipo, "inversion")


def importar(con, datos, archivo, fecha=None, banco=None):
    """`fecha`: cuándo se descargó el archivo. `banco`: «myinvestor» si lo has confirmado tú."""
    if es_extracto_normal(datos):
        return completar(con, datos)
    mi = myinvestor.leer(datos, archivo)
    if mi:
        return _myinvestor(con, mi, datos, archivo, fecha or dt.date.today(), banco == "myinvestor")
    ext = leer(datos, archivo)
    desde, hasta = ext.desde.isoformat(), ext.hasta.isoformat()
    huella = hashlib.sha256(datos).hexdigest()
    con.execute("DELETE FROM extractos WHERE huella=? OR (desde=? AND hasta=? AND banco IS NULL)", (huella, desde, hasta))
    n_ext = con.execute(
        "INSERT INTO extractos (archivo, huella, desde, hasta, posiciones, avisos) VALUES (?,?,?,?,?,?)",
        (archivo, huella, desde, hasta, json.dumps(ext.posiciones), json.dumps(ext.avisos))).lastrowid
    if ext.titular and not bd.ajustes(con)["titular"]:
        bd.guardar_ajuste(con, "titular", ext.titular)

    nuevos = total = 0
    vispera = (ext.desde - dt.timedelta(days=1)).isoformat()
    for c in ext.cuentas:
        cid = _id_cuenta(c)
        con.execute("INSERT OR IGNORE INTO cuentas (id, nombre, tipo, rol) VALUES (?,?,?,?)", (cid, c.nombre, c.tipo, _rol_inicial(c)))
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
    guardar_fiscal(con, ext)
    clasificar(con)
    return {"desde": desde, "hasta": hasta, "movimientos": total, "nuevos": nuevos, "avisos": ext.avisos}


def guardar_fiscal(con, ext):
    """El detalle de ventas, dividendos e intereses que pide la declaración de la renta."""
    con.execute("DELETE FROM fiscal WHERE fecha BETWEEN ? AND ?", (ext.desde.isoformat(), ext.hasta.isoformat()))
    con.executemany(
        "INSERT INTO fiscal (fecha, producto, clase, simbolo, compra_fecha, unidades, venta, compra, comision, bruto, retencion) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [(x["fecha"].isoformat(), x["producto"], x["clase"], x["simbolo"],
          x["compra_fecha"].isoformat() if x.get("compra_fecha") else None, x.get("unidades"), x.get("venta"), x.get("compra"),
          x.get("comision", 0), x.get("bruto"), x.get("retencion", 0)) for x in ext.fiscal])


# ------------------------------------------------------------ MyInvestor

def _myinvestor(con, a, datos, archivo, fecha, confirmado):
    if not con.execute("SELECT 1 FROM extractos WHERE banco IS NULL LIMIT 1").fetchone():
        raise ExtractoNoValido("Sube primero tu extracto consolidado de Revolut. Después, el de MyInvestor.")
    huella = hashlib.sha256(datos).hexdigest()

    def anotar(desde, hasta, avisos=()):
        con.execute("DELETE FROM extractos WHERE huella=?", (huella,))
        return con.execute("INSERT INTO extractos (archivo, huella, desde, hasta, avisos, banco) VALUES (?,?,?,?,?,'myinvestor')",
                           (archivo, huella, desde, hasta, json.dumps(list(avisos)))).lastrowid

    if a.clase == "plusvalias":
        if not a.isin:
            raise ExtractoNoValido("No sé de qué fondo es este archivo: su ISIN solo aparece en el nombre. "
                                   "Súbelo tal como lo descargaste, sin cambiarle el nombre.")
        dia, valor = fecha.isoformat(), sum(x["valor"] for x in a.lotes)
        previo = con.execute("SELECT valorado FROM fondos WHERE id=?", (a.isin,)).fetchone()
        con.execute("INSERT OR IGNORE INTO fondos (id, nombre) VALUES (?,?)", (a.isin, ""))
        if not previo or not previo["valorado"] or dia >= previo["valorado"]:
            con.execute("UPDATE fondos SET valorado=?, lotes=?, baja=NULL WHERE id=?", (dia, json.dumps(a.lotes), a.isin))
        con.execute("INSERT OR REPLACE INTO saldos VALUES (?,?,?,'valor',?)", (myinvestor.cuenta_fondo(a.isin), dia, valor, anotar(dia, dia)))
        clasificar(con)
        return {"myinvestor": "plusvalias", "isin": a.isin, "valor": valor, "invertido": sum(x["invertido"] for x in a.lotes), "fecha": dia}

    if a.clase == "ordenes":
        if not a.ordenes:
            raise ExtractoNoValido("Este archivo no tiene ninguna orden terminada.")
        vistas, nuevas = {}, 0
        for o in a.ordenes:
            base = f"{o['fuente']}|{o['isin']}|{o['fecha']}|{o['lado']}|{o['importe']}|{o['unidades']}"
            vistas[base] = vistas.get(base, 0) + 1
            oid = hashlib.sha1(f"{base}|{vistas[base]}".encode()).hexdigest()[:16]
            nuevas += con.execute("INSERT OR IGNORE INTO ordenes VALUES (?,?,?,?,?,?,?,?)", (
                oid, o["isin"], o["nombre"], o["fecha"], o["lado"], o["importe"], o["unidades"], o["fuente"])).rowcount
            con.execute("INSERT OR IGNORE INTO fondos (id, nombre) VALUES (?,?)", (o["isin"], ""))
            if o["nombre"]:
                con.execute("UPDATE fondos SET nombre=? WHERE id=? AND COALESCE(nombre,'')=''", (o["nombre"].capitalize(), o["isin"]))
        fechas = [o["fecha"] for o in a.ordenes]
        anotar(min(fechas), max(fechas))
        clasificar(con)
        return {"myinvestor": "ordenes", "ordenes": len(a.ordenes), "nuevas": nuevas, "fondos": len({o["isin"] for o in a.ordenes})}

    if not a.seguro and not confirmado:
        return {"myinvestor": "dudoso", "movimientos": len(a.movimientos)}
    desde, hasta = a.movimientos[0].fecha.isoformat(), a.movimientos[-1].fecha.isoformat()
    cid = _cuenta_myinvestor(con, a.numero)
    n_ext = anotar(desde, hasta)
    nuevos, total = _movimientos(con, cid, a.movimientos, desde, hasta, n_ext, a.originales)
    con.execute("DELETE FROM saldos WHERE cuenta=? AND clase='final' AND fecha BETWEEN ? AND ?", (cid, desde, hasta))
    if a.con_saldo:
        con.execute("INSERT OR REPLACE INTO saldos VALUES (?,?,?,'final',?)", (cid, hasta, a.movimientos[-1].saldo, n_ext))
    cuadrar(con, cid)
    # Si llevabas esta cuenta a mano, el extracto la sustituye: contarla dos veces inflaría tu patrimonio
    manual = [b["id"] for b in con.execute("SELECT id, nombre FROM bienes WHERE tipo='cuenta' AND sustituida IS NULL")
              if "myinvestor" in normalizar(b["nombre"]).replace(" ", "")]
    con.executemany("UPDATE bienes SET sustituida=1 WHERE id=?", [(i,) for i in manual])
    clasificar(con)
    return {"myinvestor": "movimientos", "desde": desde, "hasta": hasta, "movimientos": total, "nuevos": nuevos,
            "con_saldo": a.con_saldo, "sustituida": bool(manual), "avisos": [],
            "traspasos": con.execute("SELECT COUNT(*) FROM movimientos WHERE cuenta=? AND pareja IS NOT NULL", (cid,)).fetchone()[0]}


def _cuenta_myinvestor(con, numero):
    """La cuenta a la que va el archivo. Si trae otro número de cuenta, es otra cuenta."""
    mias = [dict(c) for c in con.execute("SELECT * FROM cuentas WHERE tipo='banco' ORDER BY id")]
    suya = next((c for c in mias if numero and c["numero"] == numero), None) or next(
        (c for c in mias if not numero or not c["numero"]), None)
    if suya:
        if numero:
            con.execute("UPDATE cuentas SET numero=? WHERE id=?", (numero, suya["id"]))
        return suya["id"]
    cid = f"mi:{numero}" if mias else "mi"
    con.execute("INSERT INTO cuentas (id, nombre, tipo, rol, numero) VALUES (?,?,'banco','principal',?)",
                (cid, f"MyInvestor ··{numero}" if mias else "MyInvestor", numero or None))
    return cid


def cuadrar(con, cid):
    """Pone el saldo tras cada movimiento. Parte del último saldo conocido; si no hay ninguno (el CSV
    no lo trae), supone que la cuenta empezó en cero o en lo mínimo para no quedarse en negativo."""
    movs = [dict(m) for m in con.execute("SELECT id, fecha, importe FROM movimientos WHERE cuenta=? ORDER BY fecha, orden", (cid,))]
    if not movs:
        return
    suma, acumulado = 0, []
    for m in movs:
        suma += m["importe"]
        acumulado.append(suma)
    # «final» lo dice el extracto con saldo; «manual» lo has escrito tú
    anclas = {}
    for r in con.execute("SELECT fecha, valor FROM saldos WHERE cuenta=? AND clase IN ('final','manual') ORDER BY fecha, clase", (cid,)):
        hasta = [a for m, a in zip(movs, acumulado) if m["fecha"] <= r["fecha"]]
        anclas[r["fecha"]] = r["valor"] - (hasta[-1] if hasta else 0)      # el mismo día manda lo tuyo
    anclas = list(anclas.items())
    base = max(0, -min(acumulado))
    for m, a in zip(movs, acumulado):
        desfase = next((d for f, d in anclas if m["fecha"] <= f), anclas[-1][1] if anclas else base)
        con.execute("UPDATE movimientos SET saldo=? WHERE id=?", (a + desfase, m["id"]))
    inicial = (anclas[0][1] if anclas else base)
    vispera = (dt.date.fromisoformat(movs[0]["fecha"]) - dt.timedelta(days=1)).isoformat()
    con.execute("DELETE FROM saldos WHERE cuenta=? AND clase='inicial'", (cid,))
    con.execute("INSERT INTO saldos VALUES (?,?,?,'inicial',NULL)", (cid, vispera, inicial))


# ------------------------------------------------------------- memoria

def recordar(con, donde="1", datos=()):
    """Guarda lo que has decidido o anotado en unos movimientos, por si desaparecen y vuelven."""
    for r in con.execute(f"SELECT * FROM movimientos WHERE {_NOTABLE} AND {donde}", datos).fetchall():
        con.execute("INSERT OR REPLACE INTO memoria VALUES (?,?,?,?,?,?)",
                    (r["id"], r["cuenta"], r["fecha"], r["descripcion"], r["importe"],
                     json.dumps({k: r[k] for k in ANOTACIONES}, ensure_ascii=False)))


def _movimientos(con, cid, movs, desde, hasta, n_ext, originales=None):
    antes = {r["id"]: dict(r) for r in con.execute(
        "SELECT * FROM movimientos WHERE cuenta=? AND fecha BETWEEN ? AND ?", (cid, desde, hasta))}
    vistos, filas = {}, []
    for i, m in enumerate(movs):
        # El saldo de MyInvestor lo calcula la aplicación y puede cambiar: no sirve de huella
        base = f"{cid}|{m.fecha}|{m.descripcion}|{m.importe}|{'' if originales else m.saldo}"
        vistos[base] = vistos.get(base, 0) + 1
        mid = hashlib.sha1(f"{base}|{vistos[base]}".encode()).hexdigest()[:16]
        filas.append((mid, i, m))
    actuales = {mid for mid, _, _ in filas}
    # Movimientos que han cambiado de fecha o de saldo entre extractos: se les pasa lo que anotaste
    huerfanos = [a for k, a in antes.items() if k not in actuales]
    margen = lambda f, n: (dt.date.fromisoformat(f) + dt.timedelta(days=n)).isoformat()
    memoria = [{**json.loads(r["datos"]), **{k: r[k] for k in ("id", "fecha", "descripcion", "importe")}, "de_memoria": True}
               for r in con.execute("SELECT * FROM memoria WHERE cuenta=? AND fecha BETWEEN ? AND ?",
                                    (cid, margen(desde, -7), margen(hasta, 7)))]
    exactos = {a["id"]: a for a in memoria}
    huerfanos += [a for a in memoria if a["id"] not in actuales]
    cambios, nuevos = {}, 0
    for mid, i, m in filas:
        if mid in antes:
            con.execute("UPDATE movimientos SET orden=?, extracto=? WHERE id=?", (i, n_ext, mid))
            continue
        previo = exactos.get(mid) or min((a for a in huerfanos if a["descripcion"] == m.descripcion and a["importe"] == m.importe
                      and abs((dt.date.fromisoformat(a["fecha"]) - m.fecha).days) <= 7),
                     key=lambda a: abs((dt.date.fromisoformat(a["fecha"]) - m.fecha).days), default=None)
        nota = {k: previo[k] for k in ANOTACIONES} if previo else {}
        if previo:
            huerfanos = [a for a in huerfanos if a is not previo]
            cambios[previo["id"]] = mid
            con.execute("DELETE FROM memoria WHERE id=?", (previo["id"],))
        if not previo or previo.get("de_memoria"):
            nuevos += 1
        if originales and originales[i][1] and not nota.get("detalle"):
            nota["detalle"] = originales[i][1]
        fila = {"id": mid, "cuenta": cid, "fecha": m.fecha.isoformat(), "orden": i, "descripcion": m.descripcion,
                "tipo": m.tipo, "importe": m.importe, "saldo": m.saldo, "comision": m.comision,
                "conciliado": int(m.conciliado), "clave": clave(m.descripcion, nota.get("detalle")), "extracto": n_ext, **nota}
        if originales:
            fila["original"] = originales[i][0]
        con.execute(f"INSERT INTO movimientos ({','.join(fila)}) VALUES ({','.join('?' * len(fila))})",
                    list(fila.values()))
    for viejo in antes:
        if viejo not in actuales:
            if viejo not in cambios:
                recordar(con, "id=?", (viejo,))
            con.execute("DELETE FROM movimientos WHERE id=?", (viejo,))
    for viejo, nuevo in cambios.items():
        if viejo != nuevo:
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
