"""Clasificador de movimientos.

Orden de decisión, del más fiable al menos fiable:
  1. Lo que tú has corregido (nunca se vuelve a tocar).
  2. Reglas que has creado al corregir.
  3. Estructura del extracto: nómina, traspasos, inversiones, cajeros.
  4. Comercios conocidos (categorias.py).
  5. Lo que Gemini ya respondió sobre ese comercio.
  6. «No lo sé»: queda en Por aclarar para que decidas.

Un «no lo sé» es una respuesta válida: es mejor preguntarte que inventar.

`origen` guarda quién decidió: usuario, regla, estructura, comercio, gemini, sugerida,
supuesto (lo más probable, sin pruebas) o nada.
"""

import datetime as dt
import json
import re
from collections import defaultdict

from . import bd
from .categorias import categoria_por_nombre
from .extracto import normalizar

_PREFIJOS = re.compile(
    r"^(bizum payment to|bizum purchase at|payment from|transfer to|transfer from|cash withdrawal at)\s*:?\s*", re.I)
_FONDO = re.compile(r"^(from|to) (eur )?(fondos monetarios flexibles|flexible cash funds?)$")
_EMPRESA = re.compile(r"\b(s ?l ?u|s ?a ?u|s ?l|s ?a)$")
# Claves que no identifican a nadie: no se puede crear una regla «siempre» con ellas
GENERICAS = {"money added via bizum", "top up"}


def persona(detalle):
    """Quién envía el dinero, según el extracto normal: «Payment from ANA G.» -> «ANA G.»"""
    m = re.match(r"^.*?\b(?:from|de)\b\s*:?\s*(.+)$", detalle or "", re.I)
    quien = (m[1] if m else re.sub(r"^\s*bizum\b[\s:\-]*", "", detalle or "", flags=re.I)).strip()
    return "" if normalizar(quien) in ("", "bizum", "revolut", *GENERICAS) else quien


def clave(descripcion, detalle=None):
    """Identificador estable del comercio o persona."""
    if detalle and persona(detalle):
        return "bizum " + normalizar(persona(detalle))
    quien = normalizar(_PREFIJOS.sub("", descripcion))
    if descripcion.lower().startswith("bizum payment to"):
        return "bizum " + quien
    return quien


def nombre(descripcion, contra=None, detalle=None):
    """Descripción en español para mostrar en pantalla."""
    d, n = descripcion, normalizar(descripcion)
    if detalle and persona(detalle):
        return ("Bizum de " if "bizum" in n else "Ingreso de ") + persona(detalle)
    if n == "money added via bizum":
        return "Bizum recibido"
    if n == "top up":
        return "Desde la cuenta de inversión" if contra == "acciones" else "Recarga"
    if _FONDO.match(n):
        return "Desde el fondo monetario" if n.startswith("from") else "Al fondo monetario"
    fijos = {"to investment account": "A la cuenta de inversión",
             "from investment account": "Desde la cuenta de inversión",
             "metal plan fee": "Cuota del plan Metal", "plan termination refund": "Devolución del plan"}
    if n in fijos:
        return fijos[n]
    if n.startswith("transfer to revolut digital assets"):
        return "Compra de cripto"
    quien = _PREFIJOS.sub("", d)
    for ini, texto in (("bizum payment to", "Bizum a "), ("bizum purchase at", ""), ("transfer to", "Transferencia a "),
                       ("cash withdrawal at", "Cajero: ")):
        if d.lower().startswith(ini):
            return texto + quien
    return quien


def es_comercio(m):
    """¿Se puede preguntar a Gemini por él? Nunca si puede contener el nombre de una persona."""
    n = m["descripcion"].lower()
    if n.startswith(("bizum payment", "transfer", "payment from", "to ", "from ", "money added", "top up", "cash with")):
        return False
    return m["tipo"] in ("Merchant", "Refund", "Others") and not m["conciliado"]


def con_sentido(m):
    """En pagos a personas, lo que envías y lo que recibes son cosas distintas: cada regla vale para un sentido."""
    n = m["descripcion"].lower()
    return n.startswith(("bizum payment", "transfer", "payment from", "to ", "from ", "money added", "top up"))


class Clasificador:
    def __init__(self, con):
        self.con = con
        self.aj = bd.ajustes(con)
        self.titular = set(normalizar(self.aj["titular"]).split())
        self.reglas, self.sugeridas = {}, {}
        for r in con.execute("SELECT * FROM reglas ORDER BY id"):
            destino = self.reglas if r["origen"] == "usuario" else self.sugeridas
            destino.setdefault(r["clave"], []).append(dict(r))
        self.cuentas = [dict(c) for c in con.execute("SELECT * FROM cuentas")]
        self.rol = {c["tipo"]: c["rol"] for c in self.cuentas if c["tipo"] != "bolsillo"}
        self.bolsillos = [(normalizar(c["nombre"]), c) for c in self.cuentas if c["tipo"] == "bolsillo"]
        self.id_bolsillos = {c["id"] for _, c in self.bolsillos}
        self.ventas = [r["fecha"] for r in con.execute(
            "SELECT fecha FROM operaciones WHERE producto='acciones' AND lado='venta'")]
        self.tipos = {c["id"]: c["tipo"] for c in con.execute("SELECT id, tipo FROM categorias")}
        # Cuentas tuyas en otros bancos y movimientos de los bolsillos, para saber a dónde va cada traspaso
        self.fuera = [dict(b) for b in con.execute(
            "SELECT nombre, cat FROM bienes WHERE tipo='cuenta' AND cat IS NOT NULL AND baja IS NULL")]
        # Desde cuándo tienes dinero fuera: a partir de ahí, lo que vuelve puede venir de una inversión
        self.sale = min((r["fecha"] for r in con.execute(
            "SELECT fecha, descripcion FROM movimientos WHERE descripcion LIKE 'transfer to %' AND importe < 0")
            if self._soy_yo(_PREFIJOS.sub("", r["descripcion"]))), default=None)
        self.cruces = defaultdict(list)
        for r in con.execute("SELECT cuenta, fecha, importe FROM movimientos WHERE cuenta LIKE 'bolsillo:%'"):
            self.cruces[-r["importe"]].append((dt.date.fromisoformat(r["fecha"]), r["cuenta"]))

    # -- piezas

    def _soy_yo(self, texto):
        partes = set(normalizar(texto).split())
        return len(self.titular) >= 2 and len(partes) >= 2 and (partes <= self.titular or self.titular <= partes)

    @staticmethod
    def _traspaso(rol):
        return {"emergencia": "tsp.emergencia", "anual": "tsp.anual"}.get(rol, "tsp.ahorro")

    def _regla(self, tabla, m):
        candidatas = [r for r in tabla.get(m["clave"], []) if not r["sentido"] or r["sentido"] * m["importe"] > 0]
        exacta = [r for r in candidatas if r["importe"] is not None and r["importe"] == m["importe"]]
        general = [r for r in candidatas if r["importe"] is None]
        return (exacta or general or [None])[-1]

    def uno(self, m):
        """Devuelve (cat, origen, confianza, revisar, motivo, contra)."""
        r = self._regla(self.reglas, m)
        if r:
            return r["cat"], "regla", 1.0, 0, "Regla tuya", self._contra(normalizar(m["descripcion"]), m)
        return self.automatica(m)

    def automatica(self, m):
        """Lo que diría la aplicación si no tuviera en cuenta tus correcciones."""
        n = normalizar(m["descripcion"])
        entra = m["importe"] > 0
        contra = self._contra(n, m)

        # Estructura del extracto
        if m["conciliado"]:
            if "cripto" in n:
                return ("inv.cripto", "estructura", 0.95, 0,
                        "Revolut no detalla esta operación en la cuenta; se deduce del salto en el saldo", "cripto")
            return "pen.entrada" if entra else "sin.gasto", "nada", 0, 1, "El saldo cambia sin explicación", None
        if contra == "fondo":
            return self._traspaso(self.rol.get("fondo")), "estructura", 1.0, 0, "Traspaso a tu propio fondo", contra
        if contra == "acciones":
            return "inv.acciones", "estructura", 1.0, 0, "Movimiento con tu cuenta de inversión", contra
        if contra == "cripto":
            return "inv.cripto", "estructura", 1.0, 0, "Movimiento con tu cuenta de cripto", contra
        if contra or m["cuenta"] in self.id_bolsillos:
            quien = contra or m["cuenta"]
            rol = next((c["rol"] for c in self.cuentas if c["id"] == quien), "")
            return self._traspaso(rol), "estructura", 1.0, 0, "Traspaso entre tus cuentas", contra
        if m["tipo"] == "ATM":
            grande = m["importe"] <= -self.aj["umbral_entrada"]
            return "efe.cajero", "supuesto", 0.6, int(grande), "Efectivo: no se sabe en qué se gastó", None

        quien = _PREFIJOS.sub("", m["descripcion"])
        if n.startswith(("payment from", "transfer from")):
            if self._soy_yo(quien):
                if self.sale and m["fecha"] >= self.sale:
                    return self._propia("Vuelve dinero tuyo")
                return "tsp.propias", "estructura", 0.95, 0, "Lo envías tú desde otra cuenta", None
            if re.search(r"tributari|hacienda", n):
                return "ing.hacienda", "estructura", 0.95, 0, "Pago de la Agencia Tributaria", None
            cat = categoria_por_nombre(m["clave"])
            if cat:
                return cat, "comercio", 0.75, 0, "Devolución de un comercio conocido", None
            if _EMPRESA.search(m["clave"]):
                return "ing.nomina", "estructura", 0.85, int(m["importe"] < 30000), "Transferencia de una empresa", None
            return "pen.entrada", "nada", 0, 1, "Transferencia de alguien que no conozco", None
        if m["detalle"] and self._soy_yo(persona(m["detalle"])):
            return "tsp.propias", "estructura", 0.95, 0, "Lo envías tú desde otra cuenta", None
        if n == "money added via bizum":
            if m["importe"] < self.aj["umbral_entrada"]:
                return "oci.amigos", "supuesto", 0.65, 0, "Bizum pequeño: se resta de tus planes con gente", None
            return "pen.entrada", "nada", 0, 1, ("Falta saber por qué te lo envía" if persona(m["detalle"]) else
                                                 "Revolut no dice quién envía los Bizum"), None
        if n == "top up":
            return "pen.entrada", "nada", 0, 1, "Recarga de origen desconocido", None

        a_persona = n.startswith(("bizum payment to", "transfer to", "to "))
        if n.startswith("transfer to") and self._soy_yo(quien):
            return self._propia("Te lo envías a ti mismo")
        if not n.startswith("bizum payment to"):
            cat = categoria_por_nombre(m["clave"])
            if cat:
                return cat, "comercio", 0.9, 0, "Comercio conocido", None
        if a_persona:
            grande = -m["importe"] >= self.aj["umbral_persona"]
            return ("oci.amigos", "supuesto", 0.4 if grande else 0.65, int(grande),
                    "Pago a una persona: no se sabe para qué era", None)

        r = self._regla(self.sugeridas, m)
        if r and r["cat"] in self.tipos:
            dudosa = (r["confianza"] or 0) < 0.6
            return r["cat"], r["origen"], r["confianza"], int(dudosa), r["motivo"] or "Clasificado por Gemini", None
        return "pen.entrada" if entra else "sin.gasto", "nada", 0, 1, "Comercio nuevo", None

    def _propia(self, texto):
        """Dinero entre tú y tú. Nunca se da por hecho: si no se sabe a qué cuenta va, se pregunta."""
        if len(self.fuera) == 1:
            return (self.fuera[0]["cat"], "supuesto", 0.5, 1,
                    f"{texto}. Tu única cuenta de fuera es «{self.fuera[0]['nombre']}»", None)
        return "tsp.propias", "supuesto", 0.5, 1, f"{texto}: falta saber a qué cuenta o de cuál", None

    def _contra(self, n, m):
        """Con qué cuenta propia es el movimiento, si es con alguna."""
        if m["cuenta"] in self.id_bolsillos:
            return None
        if _FONDO.match(n):
            return "fondo"
        if n in ("to investment account", "from investment account"):
            return "acciones"
        if n == "top up":
            dia = dt.date.fromisoformat(m["fecha"])
            if any(abs((dt.date.fromisoformat(f) - dia).days) <= 3 for f in self.ventas):
                return "acciones"
        if n.startswith(("transfer to revolut digital assets", "transfer from revolut digital assets")):
            return "cripto"
        if m["conciliado"] and "cripto" in n:
            return "cripto"
        if m["tipo"] not in ("Merchant", "Refund") and re.match(r"(to|from|pocket|transfer)\b", n):
            for nom, c in self.bolsillos:
                if nom and re.search(rf"\b{re.escape(nom)}\b", n):
                    return c["id"]
        # Si el texto no nombra el bolsillo, lo delata su propio extracto: mismo día, mismo importe, signo contrario
        if m["tipo"] not in ("Merchant", "Refund", "ATM") and not m["conciliado"] and m["importe"] in self.cruces \
                and not n.startswith(("bizum", "payment from", "money added", "top up")) and not categoria_por_nombre(m["clave"]):
            dia = dt.date.fromisoformat(m["fecha"])
            return next((cid for f, cid in self.cruces[m["importe"]] if abs((f - dia).days) <= 1), None)
        return None

    # -- Bizum que devuelve un gasto

    def sugerir(self, m, movs):
        """Busca un gasto reciente del mismo importe que este Bizum pueda estar devolviendo."""
        dia, mejor = dt.date.fromisoformat(m["fecha"]), None
        for g in movs:
            if g["importe"] >= 0 or self.tipos.get(g["cat"]) != "gasto" or g["tipo"] == "ATM":
                continue
            dias = (dia - dt.date.fromisoformat(g["fecha"])).days
            sobra = m["importe"] + g["importe"]
            if -1 <= dias <= 14 and 0 <= sobra <= 100 and m["importe"] >= 2000:
                if mejor is None or (sobra, abs(dias)) < mejor[0]:
                    mejor = ((sobra, abs(dias)), g)
        return mejor[1] if mejor else None

    def todo(self):
        """Reclasifica todo lo que no has decidido tú."""
        movs = [dict(r) for r in self.con.execute("SELECT * FROM movimientos ORDER BY fecha, orden")]
        for m in movs:
            if m["origen"] == "usuario":
                continue
            m["cat"], m["origen"], m["confianza"], m["revisar"], m["motivo"], m["contra"] = self.uno(m)
            m["sugerencia"] = m["enlace"] = None
        for m in movs:
            if m["origen"] != "usuario" and normalizar(m["descripcion"]) == "money added via bizum":
                g = self.sugerir(m, movs)
                if not g:
                    continue
                if m["revisar"]:
                    m["sugerencia"] = json.dumps({"tipo": "reembolso", "enlace": g["id"]})
                elif m["importe"] == -g["importe"]:
                    m["cat"], m["enlace"], m["motivo"] = g["cat"], g["id"], "Mismo importe que un gasto reciente"
        self.con.executemany(
            "UPDATE movimientos SET cat=?, origen=?, confianza=?, revisar=?, motivo=?, contra=?, sugerencia=?, enlace=?"
            " WHERE id=? AND origen IS NOT 'usuario'",
            [(m["cat"], m["origen"], m["confianza"], m["revisar"], m["motivo"], m["contra"], m["sugerencia"],
              m["enlace"], m["id"]) for m in movs if m["origen"] != "usuario"])
        # El vínculo con cuentas propias depende del extracto, no de la categoría elegida
        self.con.executemany("UPDATE movimientos SET contra=? WHERE id=?",
                             [(self._contra(normalizar(m["descripcion"]), m), m["id"])
                              for m in movs if m["origen"] == "usuario"])


def clasificar(con):
    Clasificador(con).todo()


def poner_al_dia(con, version):
    """Al abrir datos de una versión anterior: aplica las reglas nuevas sin tocar lo que decidiste tú."""
    anterior = bd.ajustes(con)["version"]
    if anterior == version:
        return
    if not anterior:
        # La versión 1.0 no recordaba la corrección de un comercio con una sola compra
        for m in con.execute(
                "SELECT * FROM movimientos m WHERE origen='usuario' AND partes IS NULL AND enlace IS NULL AND "
                "(SELECT COUNT(*) FROM movimientos x WHERE x.clave=m.clave)=1 AND "
                "NOT EXISTS (SELECT 1 FROM reglas r WHERE r.clave=m.clave AND r.origen='usuario')").fetchall():
            if es_comercio(m):
                con.execute("INSERT INTO reglas (clave, cat, origen, confianza) VALUES (?,?,'usuario',1)",
                            (m["clave"], m["cat"]))
    clasificar(con)
    bd.guardar_ajuste(con, "version", version)
