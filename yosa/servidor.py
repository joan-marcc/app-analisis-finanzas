"""Servidor local. Solo escucha en tu ordenador (127.0.0.1): nadie más puede entrar."""

import datetime as dt
import json
import mimetypes
import os
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import VERSION, bd, gemini
from .clasificar import GENERICAS, clasificar
from .extracto import ExtractoNoValido, normalizar
from .finanzas import Libro
from .importar import ANOTACIONES, importar

WEB = Path(__file__).resolve().parent.parent / "web"
LIMITE = 64 * 1024 * 1024
CAMPOS_MOV = ("id", "cuenta", "fecha", "descripcion", "nombre", "tipo", "importe", "saldo", "comision", "conciliado",
              "clave", "cat", "origen", "confianza", "revisar", "motivo", "nota", "etiqueta", "enlace")


class Aviso(Exception):
    """Error que se enseña tal cual a la persona."""


def fecha_ok(texto, opcional=False):
    if not texto and opcional:
        return None
    try:
        return dt.date.fromisoformat(str(texto)).isoformat()
    except ValueError:
        raise Aviso("La fecha no es válida.") from None


def entero(x, minimo=0):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or x != x or abs(x) > 1e13:
        raise Aviso("El importe no es válido.")
    x = round(x)
    if x < minimo:
        raise Aviso("El importe es demasiado bajo.")
    return x


class Api:
    def __init__(self, con):
        self.con = con

    # ---------------------------------------------------------- lectura

    def _periodo(self, libro, q):
        a = dt.date.fromisoformat(q["desde"]) if q.get("desde") else libro.inicio
        b = dt.date.fromisoformat(q["hasta"]) if q.get("hasta") else libro.fin
        a, b = max(a, libro.inicio), min(b, libro.fin)
        return (a, b) if a <= b else (libro.fin.replace(day=1), libro.fin)

    def get_estado(self, q):
        L = Libro(self.con)
        aj = dict(L.aj)
        aj["tiene_gemini"] = bool(aj.pop("gemini_clave"))
        return {"version": VERSION, "vacio": L.vacio, "ajustes": aj, "categorias": list(L.cats.values()),
                "cuentas": list(L.cuentas.values()), "inicio": L.inicio.isoformat(), "fin": L.fin.isoformat(),
                "hoy": L.hoy.isoformat(), "ingreso_mensual": L.ingreso_mensual,
                "revisar": sum(m["revisar"] or 0 for m in L.movs),
                "etiquetas": sorted({m["etiqueta"] for m in L.movs if m["etiqueta"]}),
                "huecos": [[(a[1] + dt.timedelta(1)).isoformat(), (b[0] - dt.timedelta(1)).isoformat()]
                           for a, b in zip(L.bloques, L.bloques[1:])],
                "extractos": [{k: e[k] for k in ("id", "archivo", "desde", "hasta", "importado")} for e in L.extractos]}

    def get_resumen(self, q):
        L = Libro(self.con)
        return L.resumen(*self._periodo(L, q))

    def get_estados(self, q):
        L = Libro(self.con)
        a, b = self._periodo(L, q)
        return {"desde": a.isoformat(), "hasta": b.isoformat(), "resultados": L.resultados(a, b, q.get("vista") == "devengo"),
                "balance": L.balance(b), "balance_inicial": L.balance(a - dt.timedelta(days=1)), "puente": L.puente(a, b),
                "caja": L.caja(a, b), "colchon": L.plan()["emergencia"]}

    def get_gastos(self, q):
        L = Libro(self.con)
        a, b = self._periodo(L, q)
        g = L.gastos(a, b, q.get("vista") == "devengo")
        etiquetas = {}
        for x in L.asientos:
            if x.mov["etiqueta"] and L.tipo(x.cat) in ("gasto", "pendiente") and a <= x.fecha <= b:
                e = etiquetas.setdefault(x.mov["etiqueta"], {"nombre": x.mov["etiqueta"], "total": 0, "n": 0})
                e["total"] -= x.importe
                e["n"] += 1
        ingresos = sum(x.importe for x in L.flujos(a, b) if L.tipo(x.cat) == "ingreso")
        return {**g, "etiquetas": sorted(etiquetas.values(), key=lambda e: -e["total"]), "ingresos": ingresos,
                "ingreso_mensual": L.ingreso_mensual, "desde": a.isoformat(), "hasta": b.isoformat()}

    def get_inversiones(self, q):
        L = Libro(self.con)
        a, b = self._periodo(L, q)
        return {**L.inversiones(a, b), "balance": L.balance(b), "desde": a.isoformat(), "hasta": b.isoformat()}

    def get_plan(self, q):
        return Libro(self.con).plan()

    def get_patrimonio(self, q):
        L = Libro(self.con)
        return {"balance": L.balance(L.fin), "bienes": [L.ficha_bien(b) for b in L.bienes],
                "vehiculos": L.coste_vehiculos(), "hoy": L.hoy.isoformat()}

    def _mov(self, L, m):
        out = {k: m[k] for k in CAMPOS_MOV}
        out["partes"] = json.loads(m["partes"]) if m["partes"] else None
        c = L.compromiso_de(m)
        out["meses"] = c["meses"] if c else None
        return out

    def get_movimientos(self, q):
        L = Libro(self.con)
        ms = L.movs
        if q.get("desde"):
            ms = [m for m in ms if m["fecha"] >= q["desde"]]
        if q.get("hasta"):
            ms = [m for m in ms if m["fecha"] <= q["hasta"]]
        if q.get("cat"):
            def cats(m):
                return [p["cat"] for p in json.loads(m["partes"])] if m["partes"] else [m["cat"]]
            ms = [m for m in ms if any(c == q["cat"] or L.grupo(c) == q["cat"] for c in cats(m))
                  or (q["cat"] in ("imp", "imp.banco") and m["comision"])]
        if q.get("clave"):
            ms = [m for m in ms if m["clave"] == q["clave"]]
        if q.get("etiqueta"):
            ms = [m for m in ms if m["etiqueta"] == q["etiqueta"]]
        if q.get("max"):
            ms = [m for m in ms if -int(q["max"]) < m["importe"] < 0]
        if q.get("q"):
            t = normalizar(q["q"])
            ms = [m for m in ms if t in normalizar(" ".join((m["nombre"], m["nota"] or "", m["etiqueta"] or "",
                                                             L.cats.get(m["cat"], {}).get("nombre", ""),
                                                             f"{abs(m['importe']) / 100:.2f}")))]
        return {"movimientos": [self._mov(L, m) for m in reversed(ms)],
                "entra": sum(m["importe"] for m in ms if m["importe"] > 0),
                "sale": sum(m["importe"] for m in ms if m["importe"] < 0)}

    def get_movimiento(self, q):
        L = Libro(self.con)
        m = L.por_id.get(q.get("id"))
        if not m:
            raise Aviso("Ese movimiento ya no existe.")
        out = {"movimiento": self._mov(L, m), "ingreso_mensual": L.ingreso_mensual,
               "iguales": sum(1 for x in L.movs if x["clave"] == m["clave"]), "generica": m["clave"] in GENERICAS,
               "reembolsos": [self._mov(L, x) for x in L.movs if x["enlace"] == m["id"]],
               "origen_reembolso": self._mov(L, L.por_id[m["enlace"]]) if m["enlace"] in L.por_id else None}
        if m["importe"] > 0:
            out["candidatos"] = self._candidatos(L, m)
        return out

    def _candidatos(self, L, m):
        """Gastos que este ingreso podría estar devolviendo, los más parecidos primero."""
        def distancia(g):
            dias = abs((m["dia"] - g["dia"]).days)
            sobra = abs(m["importe"] + g["importe"]) / max(1, m["importe"])
            return min(sobra, 1.5) + dias / 20
        gs = [g for g in L.movs if g["importe"] < 0 and L.tipo(g["cat"]) in ("gasto", "pendiente")
              and -2 <= (m["dia"] - g["dia"]).days <= 45 and -g["importe"] >= 500]
        return [self._mov(L, g) for g in sorted(gs, key=distancia)[:12]]

    def get_revisar(self, q):
        """La bandeja «Por aclarar»: entradas una a una; comercios agrupados."""
        L = Libro(self.con)
        entradas, personas, comercios = [], [], {}
        for m in reversed(L.movs):
            if not m["revisar"]:
                continue
            x = self._mov(L, m)
            if m["importe"] > 0:
                s = json.loads(m["sugerencia"]) if m["sugerencia"] else None
                x["sugerido"] = self._mov(L, L.por_id[s["enlace"]]) if s and s["enlace"] in L.por_id else None
                entradas.append(x)
            elif m["cat"] in ("oci.amigos", "efe.cajero") or m["conciliado"]:
                personas.append(x)
            else:
                g = comercios.setdefault(m["clave"], {**x, "ids": [], "total": 0, "veces": 0})
                g["ids"].append(m["id"])
                g["total"] += m["importe"]
                g["veces"] += 1
        return {"entradas": entradas, "personas": personas,
                "comercios": sorted(comercios.values(), key=lambda g: g["total"]),
                "gemini": {"activo": bool(L.aj["gemini_clave"]), "pendientes": len(gemini.desconocidos(self.con))}}

    def get_reglas(self, q):
        return {"reglas": [dict(r) for r in self.con.execute(
            "SELECT r.*, (SELECT descripcion FROM movimientos m WHERE m.clave=r.clave LIMIT 1) AS ejemplo "
            "FROM reglas r ORDER BY r.origen DESC, r.id DESC")]}

    def get_copia(self, q):
        return bd.exportar(self.con)

    # -------------------------------------------------------- escritura

    def post_importar(self, datos, nombre):
        if datos[:1] in (b"{", b"\xef") and datos.lstrip(b"\xef\xbb\xbf \r\n")[:1] == b"{":
            try:
                doc = json.loads(datos.decode("utf-8-sig"))
            except ValueError:
                raise Aviso("El archivo JSON está dañado.") from None
            if doc.get("formato") == "yosa-copia":
                bd.restaurar(self.con, doc)
                return {"clase": "copia"}
            if doc.get("formato") == "yosa-config":
                self._configurar(doc)
                return {"clase": "config"}
            raise Aviso("Ese JSON no es de esta aplicación.")
        r = importar(self.con, datos, nombre)
        carpeta = bd.CARPETA / "extractos"
        carpeta.mkdir(parents=True, exist_ok=True)
        limpio = "".join(c if c.isalnum() or c in "-_." else "_" for c in Path(nombre).name)[-120:] or "extracto.csv"
        (carpeta / limpio).write_bytes(datos)
        return {"clase": "extracto", **r}

    def _configurar(self, doc):
        for k, v in doc.get("ajustes", {}).items():
            if k != "gemini_clave":
                bd.guardar_ajuste(self.con, k, v)
        validas = {r["id"] for r in self.con.execute("SELECT id FROM categorias")}
        for r in doc.get("reglas", []):
            if r["cat"] not in validas:
                continue
            if "confianza" in r:        # propuesta, no decisión tuya: pesa menos que tus reglas
                self.con.execute("DELETE FROM reglas WHERE origen='sugerida' AND clave=?", (r["clave"],))
                self.con.execute("INSERT INTO reglas (clave, cat, origen, confianza, motivo) VALUES (?,?,'sugerida',?,?)",
                                 (r["clave"], r["cat"], r["confianza"], r.get("motivo", "")))
            else:
                self._regla(r["clave"], r["cat"], r.get("importe"))
        for c in doc.get("compromisos", []):
            self.con.execute("DELETE FROM compromisos WHERE clave=?", (c.get("clave"),))
            self.post_compromiso(c)
        ya = {r["nombre"] for r in self.con.execute("SELECT nombre FROM bienes")}
        for b in doc.get("bienes", []):
            if b["nombre"] not in ya:
                self.post_bien(b)
        clasificar(self.con)

    def _regla(self, clave, cat, importe=None):
        self.con.execute("DELETE FROM reglas WHERE origen='usuario' AND clave=? AND importe IS ?", (clave, importe))
        return self.con.execute("INSERT INTO reglas (clave, importe, cat, origen, confianza) VALUES (?,?,?,'usuario',1)",
                                (clave, importe, cat)).lastrowid

    def _cat(self, cat):
        r = self.con.execute("SELECT * FROM categorias WHERE id=?", (cat,)).fetchone()
        if not r:
            raise Aviso("Esa categoría no existe.")
        return r

    def post_movimiento(self, d):
        """Cambia uno o varios movimientos. Devuelve el estado anterior para poder deshacer."""
        ids = d.get("ids") or []
        filas = [dict(r) for i in ids for r in self.con.execute("SELECT * FROM movimientos WHERE id=?", (i,))]
        if not filas:
            raise Aviso("Ese movimiento ya no existe.")
        antes = [{"id": f["id"], **{k: f[k] for k in ANOTACIONES}} for f in filas]
        regla = None
        for f in filas:
            nuevo = {}
            for k in ("nota", "etiqueta"):
                if k in d:
                    nuevo[k] = (str(d[k]).strip()[:300] or None) if d[k] else None
            if d.get("auto"):
                nuevo.update(origen=None, partes=None, enlace=None)
            elif d.get("partes"):
                partes = [{"cat": self._cat(p["cat"])["id"], "importe": entero(p["importe"], -10**13)} for p in d["partes"]]
                if sum(p["importe"] for p in partes) != f["importe"]:
                    raise Aviso("Las partes tienen que sumar el total del movimiento.")
                nuevo.update(partes=json.dumps(partes), cat=partes[0]["cat"], origen="usuario", revisar=0, confianza=1,
                             enlace=None, motivo="Lo has dividido tú", sugerencia=None)
            elif d.get("enlace"):
                g = self.con.execute("SELECT * FROM movimientos WHERE id=?", (d["enlace"],)).fetchone()
                if not g or g["importe"] >= 0 or f["importe"] <= 0:
                    raise Aviso("Solo se puede vincular un ingreso con un gasto.")
                nuevo.update(cat=g["cat"], enlace=g["id"], partes=None, origen="usuario", revisar=0, confianza=1,
                             motivo="Te devuelven un gasto", sugerencia=None)
            elif d.get("cat"):
                self._cat(d["cat"])
                nuevo.update(cat=d["cat"], partes=None, enlace=None, origen="usuario", revisar=0, confianza=1,
                             motivo="Lo has elegido tú", sugerencia=None)
            if nuevo:
                self.con.execute(f"UPDATE movimientos SET {','.join(k + '=?' for k in nuevo)} WHERE id=?",
                                 [*nuevo.values(), f["id"]])
        # Si cambia un gasto, las devoluciones vinculadas a él cambian también
        if d.get("cat"):
            for f in filas:
                self.con.execute("UPDATE movimientos SET cat=? WHERE enlace=?", (d["cat"], f["id"]))
        previa = None
        if d.get("siempre") and d.get("cat") and filas[0]["clave"] not in GENERICAS:
            previa = [dict(r) for r in self.con.execute(
                "SELECT * FROM reglas WHERE origen='usuario' AND clave=? AND importe IS NULL", (filas[0]["clave"],))]
            regla = self._regla(filas[0]["clave"], d["cat"])
        if regla or d.get("auto"):
            clasificar(self.con)
        return {"antes": antes, "regla": regla, "regla_previa": previa}

    def post_deshacer(self, d):
        if d.get("regla"):
            self.con.execute("DELETE FROM reglas WHERE id=?", (d["regla"],))
            for r in d.get("regla_previa") or []:
                self._regla(r["clave"], r["cat"])
        for f in d.get("antes", []):
            self.con.execute(f"UPDATE movimientos SET {','.join(k + '=?' for k in ANOTACIONES)} WHERE id=?",
                             [*(f.get(k) for k in ANOTACIONES), f["id"]])
            self.con.execute("UPDATE movimientos SET cat=? WHERE enlace=?", (f.get("cat"), f["id"]))
        clasificar(self.con)

    def post_gemini(self, d):
        r = gemini.clasificar_desconocidos(self.con)
        clasificar(self.con)
        return r

    def post_gemini_probar(self, d):
        clave = (d.get("clave") or "").strip() or bd.ajustes(self.con)["gemini_clave"]
        if not clave:
            raise Aviso("Pega primero tu clave de Gemini.")
        modelos = gemini.modelos(clave)
        bd.guardar_ajuste(self.con, "gemini_clave", clave)
        return {"modelos": modelos}

    def post_ajustes(self, d):
        numeros = {"ingreso_mensual", "aporte_emergencia", "aporte_inversion", "umbral_entrada", "umbral_persona"}
        for k, v in d.items():
            if k in numeros:
                v = entero(v)
            elif k == "meses_emergencia":
                v = max(1, min(24, entero(v)))
            elif k == "base_emergencia" and v not in ("total", "esencial"):
                raise Aviso("Opción no válida.")
            elif isinstance(v, str):
                v = v.strip()[:200]
            bd.guardar_ajuste(self.con, k, v)
        if {"umbral_entrada", "umbral_persona", "titular"} & set(d):
            clasificar(self.con)

    def post_cuenta(self, d):
        if d.get("rol") not in ("emergencia", "anual", "ahorro"):
            raise Aviso("Opción no válida.")
        self.con.execute("UPDATE cuentas SET rol=? WHERE id=? AND tipo IN ('fondo','bolsillo')", (d["rol"], d.get("id")))
        clasificar(self.con)

    def post_compromiso(self, d):
        nombre = str(d.get("nombre") or "").strip()[:80]
        meses = entero(d.get("meses", 12), 1)
        if not nombre:
            raise Aviso("Ponle un nombre al pago.")
        if meses > 120:
            raise Aviso("El periodo es demasiado largo.")
        datos = {"nombre": nombre, "importe": entero(d.get("importe"), 1), "meses": meses,
                 "proxima": fecha_ok(d.get("proxima"), True), "cat": self._cat(d.get("cat") or "otr.varios")["id"],
                 "clave": d.get("clave") or None, "estado": "activo"}
        self._guardar("compromisos", d.get("id"), datos)

    def post_compromiso_borrar(self, d):
        self.con.execute("DELETE FROM compromisos WHERE id=?", (d.get("id"),))

    def post_sugerencia_ignorar(self, d):
        self.con.execute("INSERT INTO compromisos (nombre, importe, meses, clave, estado) VALUES (?,0,12,?,'ignorado')",
                         (d["clave"], d["clave"]))

    def _guardar(self, tabla, fila, datos):
        if fila:
            self.con.execute(f"UPDATE {tabla} SET {','.join(k + '=?' for k in datos)} WHERE id=?", [*datos.values(), fila])
            return fila
        return self.con.execute(f"INSERT INTO {tabla} ({','.join(datos)}) VALUES ({','.join('?' * len(datos))})",
                                list(datos.values())).lastrowid

    def post_bien(self, d):
        nombre, tipo = str(d.get("nombre") or "").strip()[:80], d.get("tipo")
        if not nombre:
            raise Aviso("Ponle un nombre.")
        if tipo not in ("coche", "moto", "otro", "cuenta", "deuda"):
            raise Aviso("Tipo no válido.")
        tasa = float(d.get("depreciacion") or 0)
        if not 0 <= tasa < 0.95:
            raise Aviso("La depreciación debe estar entre 0 y 95 %.")
        if d.get("cat"):
            self._cat(d["cat"])
        anio = d.get("matriculacion")
        datos = {"nombre": nombre, "tipo": tipo, "fecha": fecha_ok(d.get("fecha"), True),
                 "precio": entero(d["precio"]) if d.get("precio") else None,
                 "matriculacion": entero(anio, 1900) if anio else None, "depreciacion": tasa,
                 "cat": d.get("cat") or None, "rol": d.get("rol") or None, "nota": (d.get("nota") or "")[:300] or None,
                 "baja": fecha_ok(d.get("baja"), True)}
        if datos["precio"] and not datos["fecha"] and tipo in ("coche", "moto", "otro"):
            raise Aviso("Si indicas el precio de compra, indica también la fecha.")
        bid = self._guardar("bienes", d.get("id"), datos)
        if d.get("valor") is not None:
            self.post_bien_valor({"bien": bid, "valor": d["valor"], "fecha": d.get("fecha_valor")})

    def post_bien_valor(self, d):
        f = fecha_ok(d.get("fecha") or dt.date.today().isoformat())
        self.con.execute("DELETE FROM valoraciones WHERE bien=? AND fecha=?", (d["bien"], f))
        self.con.execute("INSERT INTO valoraciones (bien, fecha, valor) VALUES (?,?,?)", (d["bien"], f, entero(d["valor"])))

    def post_valoracion_borrar(self, d):
        self.con.execute("DELETE FROM valoraciones WHERE id=?", (d.get("id"),))

    def post_bien_borrar(self, d):
        self.con.execute("DELETE FROM valoraciones WHERE bien=?", (d.get("id"),))
        self.con.execute("DELETE FROM bienes WHERE id=?", (d.get("id"),))

    def post_presupuesto(self, d):
        self._cat(d.get("cat"))
        if d.get("limite"):
            self.con.execute("INSERT OR REPLACE INTO presupuestos VALUES (?,?)", (d["cat"], entero(d["limite"], 1)))
        else:
            self.con.execute("DELETE FROM presupuestos WHERE cat=?", (d["cat"],))

    def post_categoria(self, d):
        nombre = str(d.get("nombre") or "").strip()[:60]
        if d.get("id"):
            c = self._cat(d["id"])
            esencial = int(bool(d["esencial"])) if "esencial" in d else c["esencial"]
            self.con.execute("UPDATE categorias SET nombre=?, esencial=? WHERE id=?", (nombre or c["nombre"], esencial, c["id"]))
            return {"id": c["id"]}
        if not nombre:
            raise Aviso("Ponle un nombre a la categoría.")
        padre = self._cat(d["padre"]) if d.get("padre") else None
        if padre and (padre["padre"] or padre["id"] in ("pen", "sin")):
            raise Aviso("No se puede crear una categoría ahí.")
        n = self.con.execute("SELECT COALESCE(MAX(orden),0)+1 AS n FROM categorias").fetchone()["n"]
        cid = f"{padre['id']}.x{n}" if padre else f"x{n}"
        orden = self.con.execute("SELECT MAX(orden) AS n FROM categorias WHERE padre=? OR id=?",
                                 (padre["id"], padre["id"])).fetchone()["n"] if padre else n
        self.con.execute("INSERT INTO categorias VALUES (?,?,?,?,?,?)",
                         (cid, padre["id"] if padre else None, nombre, padre["tipo"] if padre else "gasto",
                          int(bool(d.get("esencial"))), orden))
        if not padre:       # una categoría nueva necesita al menos una subcategoría donde apuntar gastos
            self.con.execute("INSERT INTO categorias VALUES (?,?,?,?,?,?)", (cid + ".g", cid, "General", "gasto", 0, n))
        return {"id": cid}

    def post_categoria_borrar(self, d):
        c = self._cat(d.get("id"))
        if ".x" not in c["id"] and not c["id"].startswith("x"):
            raise Aviso("Las categorías de fábrica no se borran, pero puedes cambiarles el nombre.")
        ids = [c["id"], *(r["id"] for r in self.con.execute("SELECT id FROM categorias WHERE padre=?", (c["id"],)))]
        for i in ids:
            self.con.execute("DELETE FROM reglas WHERE cat=?", (i,))
            self.con.execute("DELETE FROM presupuestos WHERE cat=?", (i,))
            self.con.execute("UPDATE compromisos SET cat='otr.varios' WHERE cat=?", (i,))
            self.con.execute("UPDATE movimientos SET origen=NULL, partes=NULL, enlace=NULL WHERE cat=? OR partes LIKE ?",
                             (i, f'%"{i}"%'))
            self.con.execute("DELETE FROM categorias WHERE id=?", (i,))
        clasificar(self.con)

    def post_regla(self, d):
        self._cat(d.get("cat"))
        self._regla(d["clave"], d["cat"], d.get("importe"))
        clasificar(self.con)

    def post_regla_borrar(self, d):
        self.con.execute("DELETE FROM reglas WHERE id=?", (d.get("id"),))
        clasificar(self.con)

    def post_borrar_todo(self, d):
        if d.get("confirmo") != "BORRAR":
            raise Aviso("Escribe BORRAR para confirmar.")
        for t in bd.TABLAS:
            if t != "categorias":
                self.con.execute(f"DELETE FROM {t}")


class Peticion(BaseHTTPRequestHandler):
    api = None
    cerrojo = threading.Lock()
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _responder(self, estado, cuerpo, tipo="application/json; charset=utf-8", extra=()):
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, estado, datos, extra=()):
        self._responder(estado, json.dumps(datos, ensure_ascii=False).encode(), extra=extra)

    def _local(self):
        """Rechaza peticiones que otra web intente hacer a través de tu navegador."""
        puerto = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{puerto}", f"localhost:{puerto}"):
            return False
        origen = self.headers.get("Origin")
        return not origen or origen in (f"http://127.0.0.1:{puerto}", f"http://localhost:{puerto}")

    def _ejecutar(self, funcion, *args, extra=()):
        with self.cerrojo:
            con = self.api.con
            try:
                r = funcion(*args)
                con.commit()
                self._json(200, r if r is not None else {"ok": True}, extra)
            except (Aviso, ExtractoNoValido, gemini.ErrorGemini) as e:
                con.rollback()
                self._json(400, {"error": str(e)})
            except (KeyError, TypeError, ValueError) as e:
                con.rollback()
                traceback.print_exc()
                self._json(400, {"error": f"No he podido procesar los datos ({type(e).__name__})."})
            except Exception:
                con.rollback()
                traceback.print_exc()
                self._json(500, {"error": "Algo ha fallado. Mira la ventana negra para ver el detalle."})

    def do_GET(self):
        url = urlparse(self.path)
        if not self._local():
            return self._json(403, {"error": "Acceso no permitido."})
        if url.path.startswith("/api/"):
            f = getattr(self.api, "get_" + url.path[5:].replace("/", "_"), None)
            if not f:
                return self._json(404, {"error": "No existe."})
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            extra = ()
            if url.path == "/api/copia":
                extra = [("Content-Disposition", f'attachment; filename="yosa-copia-{dt.date.today()}.json"')]
            return self._ejecutar(f, q, extra=extra)
        ruta = (WEB / (unquote(url.path).lstrip("/") or "index.html")).resolve()
        if not ruta.is_relative_to(WEB) or not ruta.is_file():
            return self._responder(404, b"No encontrado", "text/plain; charset=utf-8")
        tipo = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".woff2": "font/woff2",
                ".svg": "image/svg+xml"}.get(ruta.suffix) or mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        if tipo.startswith("text/"):
            tipo += "; charset=utf-8"
        self._responder(200, ruta.read_bytes(), tipo)

    def do_POST(self):
        largo = int(self.headers.get("Content-Length") or 0)
        if not self._local() or self.headers.get("X-Yosa") != "1":
            self.close_connection = True
            return self._json(403, {"error": "Acceso no permitido."})
        if largo > LIMITE:
            self.close_connection = True
            return self._json(413, {"error": "El archivo es demasiado grande."})
        cuerpo = self.rfile.read(largo)
        ruta = urlparse(self.path).path
        f = getattr(self.api, "post_" + ruta.removeprefix("/api/").replace("/", "_"), None) if ruta.startswith("/api/") else None
        if not f:
            return self._json(404, {"error": "No existe."})
        if ruta == "/api/importar":
            return self._ejecutar(f, cuerpo, unquote(self.headers.get("X-Archivo") or "extracto.csv"))
        try:
            datos = json.loads(cuerpo or b"{}")
        except ValueError:
            return self._json(400, {"error": "Petición mal formada."})
        self._ejecutar(f, datos)


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    # En Windows, reutilizar la dirección permitiría abrir dos veces el mismo puerto
    allow_reuse_address = os.name != "nt"


def crear(puerto, con=None):
    clase = type("P", (Peticion,), {"api": Api(con or bd.abrir()), "cerrojo": threading.Lock()})
    return Servidor(("127.0.0.1", puerto), clase)
