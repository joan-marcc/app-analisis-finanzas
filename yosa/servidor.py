"""Servidor local. Solo escucha en tu ordenador (127.0.0.1): nadie más puede entrar."""

import datetime as dt
import json
import mimetypes
import os
import threading
import traceback
from collections import Counter
from contextlib import contextmanager, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import VERSION, bd, copias, gemini, informes, prevision, viajes
from .calidad import calidad
from .cierre import cierre
from .clasificar import GENERICAS, clasificar, con_sentido, es_comercio, poner_al_dia
from .extracto import ExtractoNoValido, normalizar
from .finanzas import Libro, fin_mes, meses_entre
from .importar import ANOTACIONES, cuadrar, importar, recordar
from .myinvestor import cuenta_fondo
from .renta import renta

WEB = Path(__file__).resolve().parent.parent / "web"
LIMITE = 64 * 1024 * 1024
CAMPOS_MOV = ("id", "cuenta", "fecha", "descripcion", "nombre", "tipo", "importe", "saldo", "comision", "conciliado",
              "clave", "cat", "origen", "confianza", "revisar", "motivo", "nota", "etiqueta", "enlace", "detalle", "pareja", "original")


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
    def __init__(self, con, fuera=nullcontext):
        self.con = con
        self.fuera = fuera          # suelta la aplicación mientras se espera a internet
        self.vigilante = None
        self.movil = False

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
        # Meses terminados sin informe: solo los que ya tienen todos sus datos
        cerrados = {r["periodo"] for r in self.con.execute("SELECT periodo FROM informes")}
        completos = [] if L.vacio else [
            m for m in meses_entre(L.inicio, L.fin) if fin_mes(m) <= L.fin and m not in cerrados
            and not L.huecos_en(dt.date(int(m[:4]), int(m[5:]), 1), fin_mes(m))]
        return {"version": VERSION, "vacio": L.vacio, "ajustes": aj, "categorias": list(L.cats.values()),
                "cuentas": list(L.cuentas.values()), "inicio": L.inicio.isoformat(), "fin": L.fin.isoformat(),
                "hoy": L.hoy.isoformat(), "ingreso_mensual": L.ingreso_mensual,
                "revisar": sum(m["revisar"] or 0 for m in L.movs), "sin_cerrar": completos,
                "copia": self._copia(),
                "etiquetas": sorted({m["etiqueta"] for m in L.movs if m["etiqueta"]}),
                "huecos": [[a.isoformat(), b.isoformat()] for a, b in L.huecos],
                # Desde el día 1 del último mes: así los extractos se solapan y no queda ningún día suelto
                "siguiente": L.fin.replace(day=1).isoformat(),
                "sin_enlazar": [f["id"] for f in L.fondos.values() if f["dudoso"]],
                "extractos": [{k: e[k] for k in ("id", "archivo", "desde", "hasta", "importado", "banco")}
                              for e in L.extractos + L.extractos_mi]}

    def _copia(self):
        hechas = copias.lista(self.con)
        return {"ultima": hechas[0] if hechas else None, "error": self.vigilante.error if self.vigilante else ""}

    def get_resumen(self, q):
        L = Libro(self.con)
        c = calidad(L)
        a, b = self._periodo(L, q)
        return {**L.resumen(a, b), "comparado": L.comparar(a, b), "objetivos": prevision.metas(L), "tareas": {
            "viajes": [p["nombre"] for p in viajes.propuestos(L)], "calidad": c["comercios"],
            "desacuerdos": c["gemini"]["desacuerdos"]}}

    def get_calidad(self, q):
        L = Libro(self.con)
        return {**calidad(L), "sin_opinion": len(gemini.sin_opinion(self.con))}

    def get_informe(self, q):
        html = informes.leer(q.get("archivo") or "")
        if html is None:
            raise Aviso("Ese informe ya no está.")
        return {"html": html.decode("utf-8")}

    def get_prevision(self, q):
        return prevision.prevision(Libro(self.con), max(3, min(36, int(q.get("meses") or 12))))

    def get_cierre(self, q):
        L = Libro(self.con)
        r = cierre(L, q.get("mes"))
        if r:
            r["informe"] = next((i for i in informes.lista(L) if i["periodo"] == r["mes"]), None)
        return r

    def get_renta(self, q):
        return renta(Libro(self.con), int(q["anio"]) if str(q.get("anio") or "").isdigit() else None)

    def get_objetivos(self, q):
        L = Libro(self.con)
        partidas = [] if L.vacio else [{k: p[k] for k in ("id", "nombre", "valor", "grupo")} for p in L.balance(L.fin)["partidas"]
                                       if p["grupo"] in ("reservas", "inversiones", "efectivo") and not p["id"].startswith(("aporte:", "camino"))
                                       and p["id"] != "principal"]
        p = prevision.prevision(L, 36) if not L.vacio else None
        return {"objetivos": prevision.metas(L), "partidas": partidas, "antes": L.aj["objetivos_antes"],
                "sobra": p["sobra"] if p else 0, "puntos": p["tuyo"]["puntos"] if p else [], "emergencia": p["tuyo"]["hitos"]["emergencia"] if p else None,
                "meta": p["meta"] if p else 0}

    def get_informes(self, q):
        return {"informes": informes.lista(Libro(self.con)), "carpeta": str(informes.carpeta())}

    def get_viajes(self, q):
        L = Libro(self.con)
        a, b = self._periodo(L, q)
        total = -sum(x.importe for x in L.flujos(a, b) if L.tipo(x.cat) == "gasto")
        return {"propuestos": [{**p, "filas": [{**self._mov(L, m), "marcado": si, "porque": porque} for m, si, porque in p["filas"]]}
                               for p in viajes.propuestos(L)],
                "etiquetados": viajes.etiquetados(L, a, b), "gastos": total}

    def get_copias(self, q):
        return {"carpeta": str(copias.carpeta(self.con)), "copias": copias.lista(self.con),
                "error": self.vigilante.error if self.vigilante else ""}

    def get_estados(self, q):
        L = Libro(self.con)
        a, b = self._periodo(L, q)
        return {"desde": a.isoformat(), "hasta": b.isoformat(), "resultados": L.resultados(a, b, q.get("vista") == "devengo"),
                "balance": L.balance(b), "balance_inicial": L.balance(a - dt.timedelta(days=1)), "puente": L.puente(a, b),
                "caja": L.caja(a, b), "colchon": L.plan()["emergencia"], "evolucion": L.evolucion(a, b)}

    def get_gastos(self, q):
        L = Libro(self.con)
        a, b = self._periodo(L, q)
        g = L.gastos(a, b, q.get("vista") == "devengo", bool(q.get("anual")))
        ingresos = sum(x.importe for x in L.flujos(a, b) if L.tipo(x.cat) == "ingreso")
        return {**g, "ingresos": ingresos,
                "ingreso_mensual": L.ingreso_mensual, "desde": a.isoformat(), "hasta": b.isoformat()}

    def get_inversiones(self, q):
        L = Libro(self.con)
        a, b = self._periodo(L, q)
        return {**L.inversiones(a, b), "balance": L.balance(b), "fondos": self._fondos(L), "desde": a.isoformat(), "hasta": b.isoformat()}

    def _fondos(self, L):
        out = []
        for f in L.fondos.values():
            v, estimado = L.valor_indexado(f, max(L.fin, max((d for d, _ in f["valores"]), default=L.fin)))
            if not f["aportes"] and not f["valores"]:
                continue
            suyas = [o for o in L.ordenes if o["isin"] == f["id"]]
            out.append({"id": f["id"], "nombre": f["nombre"], "valor": v, "estimado": estimado, "puesto": sum(x for _, x in f["aportes"]),
                        "valorado": f["valores"][-1][0].isoformat() if f["valores"] else None, "en_curso": f["en_curso"],
                        "dudoso": f["dudoso"], "baja": f["baja"], "participaciones": self._participaciones(suyas),
                        "aportes": [{"fecha": d.isoformat(), "importe": x} for d, x in f["aportes"]]})
        return sorted(out, key=lambda f: -f["valor"])

    @staticmethod
    def _participaciones(ordenes):
        """Solo si las operaciones dicen si cada una es compra o venta; el listado de órdenes no lo dice."""
        con_lado = [o for o in ordenes if o["lado"]]
        return round(sum(o["unidades"] * (1 if o["lado"] in ("compra", "traspaso_entra") else -1) for o in con_lado), 6) if con_lado else None

    def get_plan(self, q):
        return Libro(self.con).plan()

    def get_patrimonio(self, q):
        L = Libro(self.con)
        return {"balance": L.balance(L.fin), "bienes": [L.ficha_bien(b) for b in L.bienes],
                "vehiculos": L.coste_vehiculos(), "hoy": L.hoy.isoformat(),
                "bancos": [{"id": k, "nombre": c["nombre"], "numero": c["numero"], "rol": c["rol"],
                            "saldo": L._saldo_cuenta(k, dt.date.max), "hasta": max((m["fecha"] for m in L.movs if m["cuenta"] == k), default=None),
                            "seguro": any(k2 in ("final", "manual") for _, _, k2 in L.saldos[k])} for k, c in L.bancos.items()],
                "sustituidas": [dict(r) for r in self.con.execute("SELECT id, nombre FROM bienes WHERE sustituida=1")]}

    def _mov(self, L, m):
        out = {k: m[k] for k in CAMPOS_MOV}
        out["partes"] = json.loads(m["partes"]) if m["partes"] else None
        c = L.compromiso_de(m)
        out["meses"] = c["meses"] if c else None
        return out

    def get_movimientos(self, q):
        L = Libro(self.con)
        ms = L.movs
        if q.get("cuenta"):
            ms = [m for m in ms if m["cuenta"] == q["cuenta"]]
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
        # Un traspaso entre tus bancos son dos apuntes: se enseña uno, y no suma como entrada ni como salida
        if not q.get("cuenta"):
            vistos = {m["id"] for m in ms}
            ms = [m for m in ms if not (m["pareja"] and m["importe"] > 0 and m["pareja"] in vistos)]
        propio = lambda m: L.tipo(m["cat"]) in ("traspaso", "inversion") and not m["partes"]
        return {"movimientos": [self._mov(L, m) for m in reversed(ms)],
                "entra": sum(m["importe"] for m in ms if m["importe"] > 0 and not propio(m)),
                "sale": sum(m["importe"] for m in ms if m["importe"] < 0 and not propio(m)),
                "propio": sum(abs(m["importe"]) for m in ms if propio(m))}

    def get_movimiento(self, q):
        L = Libro(self.con)
        m = L.por_id.get(q.get("id"))
        if not m:
            raise Aviso("Ese movimiento ya no existe.")
        out = {"movimiento": self._mov(L, m), "ingreso_mensual": L.ingreso_mensual,
               "iguales": sum(1 for x in L.movs if x["clave"] == m["clave"]), "generica": m["clave"] in GENERICAS,
               "comercio": es_comercio(m),
               "reembolsos": [self._mov(L, x) for x in L.movs if x["enlace"] == m["id"]],
               "origen_reembolso": self._mov(L, L.por_id[m["enlace"]]) if m["enlace"] in L.por_id else None}
        otro = L.por_id.get(m["pareja"])
        out["pareja"] = otro and {**self._mov(L, otro), "banco": L.bancos[otro["cuenta"]]["nombre"] if otro["cuenta"] in L.bancos else "Revolut"}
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
        entradas, personas, propias, comercios = [], [], [], {}
        decididos = [m for m in L.movs if m["origen"] == "usuario" and not m["partes"] and not m["enlace"]]
        dudosos = [m for m in L.movs if m["revisar"]]
        for m in reversed(dudosos):
            x = self._mov(L, m)
            x["propuesta"] = self._propuesta(m, decididos)
            # Mismo caso exacto: el mismo comercio o persona o, si no se sabe quién es, el mismo importe
            x["iguales"] = [y["id"] for y in dudosos if y is not m and y["clave"] == m["clave"] and (y["importe"] > 0) == (m["importe"] > 0)
                            and (y["importe"] == m["importe"] or m["clave"] not in GENERICAS)]
            # Qué más hiciste esos días: ayuda a acordarse
            x["cerca"] = [{"nombre": g["nombre"], "importe": g["importe"], "fecha": g["fecha"]} for g in sorted(
                (g for g in L.movs if g is not m and g["importe"] <= -500 and abs((g["dia"] - m["dia"]).days) <= 3
                 and L.tipo(g["cat"]) in ("gasto", "pendiente")), key=lambda g: g["importe"])[:4]]
            if L.tipo(m["cat"]) in ("traspaso", "inversion") and not m["conciliado"]:
                propias.append(x)       # dinero entre tú y tú: falta saber de qué cuenta se trata
            elif m["importe"] > 0:
                s = json.loads(m["sugerencia"]) if m["sugerencia"] else None
                x["sugerido"] = self._mov(L, L.por_id[s["enlace"]]) if s and s["enlace"] in L.por_id else None
                entradas.append(x)
            elif m["cat"] in ("oci.amigos", "efe.cajero") or m["conciliado"] or m["tipo"] == "Texto":
                personas.append(x)
            else:
                g = comercios.setdefault(m["clave"], {**x, "ids": [], "total": 0, "veces": 0})
                g["ids"].append(m["id"])
                g["total"] += m["importe"]
                g["veces"] += 1
        return {"entradas": entradas, "personas": personas, "propias": propias,
                "comercios": sorted(comercios.values(), key=lambda g: g["total"]),
                "gemini": {"activo": bool(L.aj["gemini_clave"]), "pendientes": len(gemini.desconocidos(self.con))}}

    @staticmethod
    def _propuesta(m, decididos):
        """Lo que decidiste tú en casos iguales, si casi siempre fue lo mismo. Solo se propone: decides tú."""
        conocido = m["clave"] not in GENERICAS
        iguales = [x["cat"] for x in decididos if (x["importe"] > 0) == (m["importe"] > 0) and x["clave"] == m["clave"]
                   and (conocido or x["importe"] == m["importe"])]
        if not iguales:
            return None
        cat, n = Counter(iguales).most_common(1)[0]
        return {"cat": cat, "veces": n} if n >= (1 if conocido else 2) and n >= 0.75 * len(iguales) else None

    def get_reglas(self, q):
        return {"reglas": [dict(r) for r in self.con.execute(
            "SELECT r.*, (SELECT descripcion FROM movimientos m WHERE m.clave=r.clave LIMIT 1) AS ejemplo "
            "FROM reglas r ORDER BY r.origen DESC, r.id DESC")]}

    def get_copia(self, q):
        return bd.exportar(self.con)

    # -------------------------------------------------------- escritura

    def post_importar(self, datos, nombre, fecha=None, banco=None):
        if datos[:1] in (b"{", b"\xef") and datos.lstrip(b"\xef\xbb\xbf \r\n")[:1] == b"{":
            try:
                doc = json.loads(datos.decode("utf-8-sig"))
            except ValueError:
                raise Aviso("El archivo JSON está dañado.") from None
            if doc.get("formato") == "yosa-copia":
                self._restaurar(doc)
                return {"clase": "copia"}
            if doc.get("formato") == "yosa-config":
                self._configurar(doc)
                return {"clase": "config"}
            raise Aviso("Ese JSON no es de esta aplicación.")
        hoy = dt.date.today()
        try:
            fecha = min(dt.date.fromisoformat(fecha), hoy) if fecha else hoy
        except ValueError:
            fecha = hoy
        r = importar(self.con, datos, nombre, fecha, banco)
        if r.get("detalle"):
            return {"clase": "detalle", **r}
        if r.get("myinvestor") == "dudoso":
            return {"clase": "dudoso", **r}
        carpeta = bd.CARPETA / "extractos"
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / bd.archivo_seguro(nombre)).write_bytes(datos)
        L = Libro(self.con)
        return {"clase": "myinvestor" if r.get("myinvestor") else "extracto", **r, "olvidado": copias.olvidado(self.con),
                "huecos": [[a.isoformat(), b.isoformat()] for a, b in L.huecos]}

    def _restaurar(self, doc):
        copias.hacer(self.con, "antes-de-restaurar")
        bd.restaurar(self.con, doc)
        poner_al_dia(self.con, VERSION)
        copias.recuperar_informes(self.con)

    def post_copia_restaurar(self, d):
        self._restaurar(copias.leer(self.con, d.get("archivo")))

    def post_copia_aprender(self, d):
        """Trae de una copia solo lo que enseñaste, sin cambiar los movimientos que tienes ahora."""
        doc = copias.leer(self.con, d.get("archivo"))
        copias.hacer(self.con, "antes-de-restaurar")
        n = copias.aprender(self.con, doc)
        clasificar(self.con)
        return {"decisiones": n}

    def post_copia_ahora(self, d):
        copias.hacer(self.con)

    def post_copia_fuera(self, d):
        """En el móvil, apunta que acabas de guardar una copia fuera de la aplicación."""
        bd.guardar_ajuste(self.con, "copia_fuera", dt.date.today().isoformat())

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

    def _regla(self, clave, cat, importe=None, sentido=None):
        """Recuerda una decisión tuya. Devuelve (id, reglas que sustituye) para poder deshacer."""
        cuales = "FROM reglas WHERE origen='usuario' AND clave=? AND importe IS ? AND (sentido IS NULL OR ? IS NULL OR sentido=?)"
        datos = (clave, importe, sentido, sentido)
        previas = [dict(r) for r in self.con.execute("SELECT * " + cuales, datos)]
        self.con.execute("DELETE " + cuales, datos)
        nueva = self.con.execute("INSERT INTO reglas (clave, importe, cat, origen, confianza, sentido) VALUES (?,?,?,'usuario',1,?)",
                                 (clave, importe, cat, sentido)).lastrowid
        return nueva, previas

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
        nuevas, previas = [], []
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
        if d.get("siempre") and d.get("cat"):
            # Una regla por comercio; en pagos a personas, solo en ese sentido
            for clave, m in {f["clave"]: f for f in filas if f["clave"] not in GENERICAS}.items():
                nueva, antiguas = self._regla(clave, d["cat"], None, (1 if m["importe"] > 0 else -1) if con_sentido(m) else None)
                nuevas.append(nueva)
                previas += antiguas
        if nuevas or d.get("auto"):
            clasificar(self.con)
        return {"antes": antes, "reglas": nuevas, "reglas_previas": previas}

    def post_deshacer(self, d):
        for i in d.get("reglas") or []:
            self.con.execute("DELETE FROM reglas WHERE id=?", (i,))
        for r in d.get("reglas_previas") or []:
            self._regla(r["clave"], r["cat"], r.get("importe"), r.get("sentido"))
        for f in d.get("antes") or []:
            self.con.execute(f"UPDATE movimientos SET {','.join(k + '=?' for k in ANOTACIONES)} WHERE id=?",
                             [*(f.get(k) for k in ANOTACIONES), f["id"]])
            self.con.execute("UPDATE movimientos SET cat=? WHERE enlace=?", (f.get("cat"), f["id"]))
        clasificar(self.con)

    def post_confirmar(self, d):
        """Da por buenas (o corrige) las categorías de varios comercios a la vez."""
        nuevas, previas = [], []
        for x in d.get("comercios") or []:
            nueva, antiguas = self._regla(str(x["clave"]), self._cat(x["cat"])["id"])
            nuevas.append(nueva)
            previas += antiguas
        clasificar(self.con)
        return {"antes": [], "reglas": nuevas, "reglas_previas": previas}

    def post_viaje_ignorar(self, d):
        ya = bd.ajustes(self.con)["viajes_ignorados"]
        bd.guardar_ajuste(self.con, "viajes_ignorados", [*ya, str(d["id"])][-200:])

    def post_prevision(self, d):
        """Guarda los supuestos que has cambiado; vacío = volver a los de partida."""
        limpio = {}
        for k in ("sueldo", "gasto", "aporte_emergencia", "aporte_inversion"):
            if d.get(k) is not None:
                limpio[k] = entero(d[k])
        if d.get("sobrante") is not None:
            if d["sobrante"] not in prevision.DESTINOS:
                raise Aviso("Opción no válida.")
            limpio["sobrante"] = d["sobrante"]
        if d.get("puntuales"):
            limpio["puntuales"] = [{"nombre": str(p.get("nombre") or "Gasto previsto").strip()[:60],
                                    "importe": entero(p.get("importe"), 1), "mes": fecha_ok(f"{p.get('mes')}-01")[:7]}
                                   for p in d["puntuales"][:40]]
        bd.guardar_ajuste(self.con, "previstos", limpio)

    def post_informe(self, d):
        L = Libro(self.con)
        if not informes.rango(L, str(d.get("periodo"))) or not str(d.get("html", "")).lstrip().lower().startswith("<!doctype html>"):
            raise Aviso("No he podido guardar el informe.")
        return {"archivo": informes.guardar(L, d["periodo"], d.get("titulo", ""), d["html"])}

    def post_gemini(self, d):
        r = gemini.clasificar_desconocidos(self.con, self.fuera, bool(d.get("otra_vez")))
        clasificar(self.con)
        return r

    def post_gemini_opinion(self, d):
        return gemini.segunda_opinion(self.con, self.fuera)

    def post_gemini_probar(self, d):
        clave = (d.get("clave") or "").strip() or bd.ajustes(self.con)["gemini_clave"]
        if not clave:
            raise Aviso("Pega primero tu clave de Gemini.")
        with self.fuera():
            modelos = gemini.modelos(clave)
        bd.guardar_ajuste(self.con, "gemini_clave", clave)
        return {"modelos": modelos}

    def post_ajustes(self, d):
        numeros = {"ingreso_mensual", "aporte_emergencia", "aporte_inversion", "umbral_entrada", "umbral_persona"}
        for k, v in d.items():
            if k == "objetivos_antes":
                v = bool(v)
            if k in ("version", "viajes_ignorados", "previstos"):
                raise Aviso("Ese ajuste no se cambia así.")
            if k == "carpeta_copias":
                v = self._carpeta_copias(str(v).strip())
            elif k in numeros:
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

    @staticmethod
    def _carpeta_copias(ruta):
        if not ruta:
            return ""
        p = Path(ruta.strip('"')).expanduser()
        if not p.is_absolute():
            raise Aviso("Escribe la ruta completa, por ejemplo D:\\Copias.")
        try:
            p.mkdir(parents=True, exist_ok=True)
            (p / ".prueba-yosa").write_text("ok", encoding="utf-8")
            (p / ".prueba-yosa").unlink()
        except OSError:
            raise Aviso("No puedo escribir en esa carpeta. Comprueba que existe y que tienes permiso.") from None
        return str(p)

    def post_cuenta(self, d):
        """Para qué usas una cuenta y, en MyInvestor, cuánto hay en ella de verdad."""
        c = self.con.execute("SELECT * FROM cuentas WHERE id=? AND tipo IN ('fondo','bolsillo','banco')", (d.get("id"),)).fetchone()
        if not c:
            raise Aviso("Esa cuenta no existe.")
        if d.get("rol"):
            if d["rol"] not in ("emergencia", "anual", "ahorro", *(["principal"] if c["tipo"] == "banco" else [])):
                raise Aviso("Opción no válida.")
            self.con.execute("UPDATE cuentas SET rol=? WHERE id=?", (d["rol"], c["id"]))
        if d.get("saldo") is not None and c["tipo"] == "banco":
            f = fecha_ok(d.get("fecha") or dt.date.today().isoformat())
            self.con.execute("DELETE FROM saldos WHERE cuenta=? AND clase='manual'", (c["id"],))
            self.con.execute("INSERT INTO saldos VALUES (?,?,?,'manual',NULL)", (c["id"], f, entero(d["saldo"])))
            cuadrar(self.con, c["id"])
        clasificar(self.con)

    def post_fondo(self, d):
        """Cambia el nombre de un fondo, dice que dos son el mismo o que ya no lo tienes."""
        f = self.con.execute("SELECT * FROM fondos WHERE id=?", (d.get("id"),)).fetchone()
        if not f:
            raise Aviso("Ese fondo no existe.")
        if d.get("nombre"):
            self.con.execute("UPDATE fondos SET nombre=? WHERE id=?", (str(d["nombre"]).strip()[:80], f["id"]))
        if "baja" in d:
            self.con.execute("UPDATE fondos SET baja=? WHERE id=?", (fecha_ok(d["baja"], True), f["id"]))
        if d.get("es"):         # el nombre que sale en la cuenta corresponde a este ISIN
            alias = {*json.loads(f["alias"] or "[]"), str(d["es"])}
            self.con.execute("UPDATE fondos SET alias=? WHERE id=?", (json.dumps(sorted(alias)), f["id"]))
            clasificar(self.con)

    def post_fondo_valor(self, d):
        f = self.con.execute("SELECT * FROM fondos WHERE id=?", (d.get("id"),)).fetchone()
        if not f:
            raise Aviso("Ese fondo no existe.")
        self.con.execute("INSERT OR REPLACE INTO saldos VALUES (?,?,?,'valor',NULL)",
                         (cuenta_fondo(f["id"]), fecha_ok(d.get("fecha") or dt.date.today().isoformat()), entero(d.get("valor"))))

    def post_objetivo(self, d):
        nombre = str(d.get("nombre") or "").strip()[:80]
        if not nombre:
            raise Aviso("Ponle un nombre al objetivo.")
        fecha = fecha_ok(d.get("fecha"))
        if not d.get("id") and fecha <= dt.date.today().isoformat():
            raise Aviso("La fecha tiene que ser futura.")
        self._guardar("objetivos", d.get("id"), {
            "nombre": nombre, "importe": entero(d.get("importe"), 1), "fecha": fecha, "partida": d.get("partida") or None,
            "ahorrado": entero(d.get("ahorrado") or 0), "gastar": int(bool(d.get("gastar", True)))})

    def post_objetivo_fin(self, d):
        """conseguido = se archiva; borrar = desaparece."""
        if d.get("borrar"):
            self.con.execute("DELETE FROM objetivos WHERE id=?", (d.get("id"),))
        else:
            self.con.execute("UPDATE objetivos SET estado='conseguido' WHERE id=?", (d.get("id"),))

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
        if tipo == "cuenta":        # puede explicar traspasos a ti mismo que estaban por aclarar
            clasificar(self.con)

    def post_bien_contar(self, d):
        """Vuelve a contar una cuenta apuntada a mano que el extracto de MyInvestor había sustituido."""
        self.con.execute("UPDATE bienes SET sustituida=NULL WHERE id=?", (d.get("id"),))
        clasificar(self.con)

    def post_bien_valor(self, d):
        f = fecha_ok(d.get("fecha") or dt.date.today().isoformat())
        self.con.execute("DELETE FROM valoraciones WHERE bien=? AND fecha=?", (d["bien"], f))
        self.con.execute("INSERT INTO valoraciones (bien, fecha, valor) VALUES (?,?,?)", (d["bien"], f, entero(d["valor"])))

    def post_valoracion_borrar(self, d):
        self.con.execute("DELETE FROM valoraciones WHERE id=?", (d.get("id"),))

    def post_bien_borrar(self, d):
        self.con.execute("DELETE FROM valoraciones WHERE bien=?", (d.get("id"),))
        self.con.execute("DELETE FROM bienes WHERE id=?", (d.get("id"),))
        clasificar(self.con)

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
        self._regla(d["clave"], d["cat"], d.get("importe"), d.get("sentido"))
        clasificar(self.con)

    def post_regla_borrar(self, d):
        self.con.execute("DELETE FROM reglas WHERE id=?", (d.get("id"),))
        clasificar(self.con)

    def post_vaciar(self, d):
        """Quita los movimientos y los extractos. Se queda todo lo que has enseñado, y vuelve a su sitio al subirlos otra vez."""
        copias.hacer(self.con, "antes-de-borrar")
        recordar(self.con)
        for t in bd.DE_EXTRACTOS:
            if t == "saldos":       # los que has escrito tú no vienen de ningún extracto
                self.con.execute("DELETE FROM saldos WHERE extracto IS NOT NULL OR clase='inicial'")
            elif t != "cuentas":    # guardan para qué usas cada una
                self.con.execute(f"DELETE FROM {t}")
        self.con.execute("UPDATE fondos SET lotes=NULL, valorado=NULL")

    def post_borrar_todo(self, d):
        if d.get("confirmo") != "BORRAR":
            raise Aviso("Escribe BORRAR para confirmar.")
        copias.hacer(self.con, "antes-de-borrar")
        for t in bd.TABLAS:
            if t != "categorias":
                self.con.execute(f"DELETE FROM {t}")


def atender(api, metodo, ruta, consulta="", cuerpo=b"", cabeceras=None):
    """Una petición a la aplicación, llegue por el servidor o desde dentro del móvil. Devuelve (código, respuesta)."""
    f, con = getattr(api, f"{metodo.lower()}_{ruta.replace('/', '_')}", None), api.con
    if not f:
        return 404, {"error": "No existe."}
    try:
        if metodo == "GET":
            r = f({k: v[0] for k, v in parse_qs(consulta).items()})
        elif ruta == "importar":
            c = cabeceras or {}
            r = f(cuerpo, unquote(c.get("X-Archivo") or "extracto.csv"), c.get("X-Fecha"), c.get("X-Banco"))
        else:
            r = f(json.loads(cuerpo or b"{}"))
        con.commit()
        if metodo == "POST" and api.vigilante:
            api.vigilante.cambio()
        return 200, r if r is not None else {"ok": True}
    except (Aviso, ExtractoNoValido, gemini.ErrorGemini, copias.ErrorCopia) as e:
        con.rollback()
        return 400, {"error": str(e)}
    except (KeyError, TypeError, ValueError) as e:
        con.rollback()
        traceback.print_exc()
        return 400, {"error": f"No he podido procesar los datos ({type(e).__name__})."}
    except Exception:
        con.rollback()
        traceback.print_exc()
        return 500, {"error": "Algo ha fallado. " + ("Cierra la aplicación y vuelve a abrirla." if api.movil else "Mira la ventana negra para ver el detalle.")}


class Peticion(BaseHTTPRequestHandler):
    api = None
    cerrojo = threading.Lock()
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _responder(self, estado, cuerpo, tipo="application/json; charset=utf-8", extra=(), csp=None):
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", csp or
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        for k, v in extra:
            self.send_header(k, v)
        try:
            self.end_headers()
            self.wfile.write(cuerpo)
        except ConnectionError:     # has cerrado o recargado la página antes de que llegara la respuesta
            self.close_connection = True

    def _json(self, estado, datos, extra=()):
        self._responder(estado, json.dumps(datos, ensure_ascii=False).encode(), extra=extra)

    def _local(self):
        """Rechaza peticiones que otra web intente hacer a través de tu navegador."""
        puerto = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{puerto}", f"localhost:{puerto}"):
            return False
        origen = self.headers.get("Origin")
        return not origen or origen in (f"http://127.0.0.1:{puerto}", f"http://localhost:{puerto}")

    def _atender(self, ruta, *args, extra=()):
        with self.cerrojo:
            estado, r = atender(self.api, self.command, ruta, *args)
        self._json(estado, r, extra if estado == 200 else ())

    def do_GET(self):
        url = urlparse(self.path)
        if not self._local():
            return self._json(403, {"error": "Acceso no permitido."})
        if url.path.startswith("/api/"):
            extra = ()
            if url.path == "/api/copia":
                extra = [("Content-Disposition", f'attachment; filename="yosa-copia-{dt.date.today()}.json"')]
            return self._atender(url.path[5:], url.query, extra=extra)
        if url.path.startswith("/informes/"):
            return self._informe(unquote(url.path[10:]))
        ruta = (WEB / (unquote(url.path).lstrip("/") or "index.html")).resolve()
        if not ruta.is_relative_to(WEB) or not ruta.is_file():
            return self._responder(404, b"No encontrado", "text/plain; charset=utf-8")
        tipo = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".woff2": "font/woff2",
                ".svg": "image/svg+xml"}.get(ruta.suffix) or mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        if tipo.startswith("text/"):
            tipo += "; charset=utf-8"
        self._responder(200, ruta.read_bytes(), tipo)

    def _informe(self, archivo):
        """Un informe guardado. Se abre aislado: sin scripts ni acceso a la aplicación."""
        html = informes.leer(archivo)
        if html is None:
            return self._responder(404, "Ese informe ya no está.".encode(), "text/plain; charset=utf-8")
        self._responder(200, html, "text/html; charset=utf-8", csp=(
            "sandbox allow-modals; default-src 'none'; style-src 'unsafe-inline'; font-src data:; img-src data:; frame-ancestors 'none'"))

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
        if not ruta.startswith("/api/"):
            return self._json(404, {"error": "No existe."})
        self._atender(ruta[5:], "", cuerpo, self.headers)


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    # En Windows, reutilizar la dirección permitiría abrir dos veces el mismo puerto
    allow_reuse_address = os.name != "nt"


def crear(puerto, con=None, copiar=True):
    con = con or bd.abrir()
    cerrojo = threading.Lock()

    @contextmanager
    def fuera():
        con.commit()
        cerrojo.release()
        try:
            yield
        finally:
            cerrojo.acquire()

    api = Api(con, fuera)
    srv = Servidor(("127.0.0.1", puerto), type("P", (Peticion,), {"api": api, "cerrojo": cerrojo}))
    srv.vigilante = api.vigilante = copias.Vigilante(con, cerrojo) if copiar else None
    actualizar(con, api.vigilante)
    if copiar:
        api.vigilante.ahora()
    return srv


def actualizar(con, vigilante=None):
    """Al abrir una versión nueva: copia de seguridad y datos puestos al día."""
    if bd.ajustes(con)["version"] == VERSION:
        return
    if vigilante:
        try:
            copias.hacer(con, "antes-de-actualizar")
        except copias.ErrorCopia as e:
            vigilante.error = str(e)
    poner_al_dia(con, VERSION)
    con.commit()
