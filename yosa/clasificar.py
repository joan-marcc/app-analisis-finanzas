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

from . import bd, myinvestor
from .categorias import categoria_por_nombre
from .extracto import ExtractoNoValido, leer, normalizar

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
        self.pares, self.fondo_de = {}, {}      # se rellenan en todo(): traspasos entre tus bancos y compras de fondos
        self.cobertura = [(r["desde"], r["hasta"], r["banco"]) for r in con.execute("SELECT desde, hasta, banco FROM extractos")]
        self.titular = set(normalizar(self.aj["titular"]).split())
        self.reglas, self.sugeridas = {}, {}
        for r in con.execute("SELECT * FROM reglas ORDER BY id"):
            destino = self.reglas if r["origen"] == "usuario" else self.sugeridas
            destino.setdefault(r["clave"], []).append(dict(r))
        self.cuentas = [dict(c) for c in con.execute("SELECT * FROM cuentas")]
        self.rol = {c["tipo"]: c["rol"] for c in self.cuentas if c["tipo"] != "bolsillo"}
        self.bolsillos = [(normalizar(c["nombre"]), c) for c in self.cuentas if c["tipo"] == "bolsillo"]
        self.id_bolsillos = {c["id"] for _, c in self.bolsillos}
        self.bancos = {c["id"]: c for c in self.cuentas if c["tipo"] == "banco"}
        self.ventas = [r["fecha"] for r in con.execute(
            "SELECT fecha FROM operaciones WHERE producto='acciones' AND lado='venta'")]
        self.tipos = {c["id"]: c["tipo"] for c in con.execute("SELECT id, tipo FROM categorias")}
        # Cuentas tuyas en otros bancos y movimientos de los bolsillos, para saber a dónde va cada traspaso
        self.fuera = [dict(b) for b in con.execute(
            "SELECT nombre, cat FROM bienes WHERE tipo='cuenta' AND cat IS NOT NULL AND baja IS NULL AND sustituida IS NULL")]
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
        # Si se sabe que es un traspaso entre tus dos bancos o la compra de un fondo, eso manda sobre la regla
        if r and m["id"] not in self.pares and m["id"] not in self.fondo_de:
            return r["cat"], "regla", 1.0, 0, "Regla tuya", self._contra(normalizar(m["descripcion"]), m)
        return self.automatica(m)

    def automatica(self, m):
        """Lo que diría la aplicación si no tuviera en cuenta tus correcciones."""
        n = normalizar(m["descripcion"])
        entra = m["importe"] > 0
        contra = self._contra(n, m)

        if m["id"] in self.pares:
            banco = self.bancos.get(contra) or self.bancos.get(m["cuenta"])
            cat = "tsp.propias" if banco["rol"] == "principal" else self._traspaso(banco["rol"])
            return cat, "estructura", 1.0, 0, "Traspaso entre tus cuentas: sale de una y entra en la otra", contra
        if m["cuenta"] in self.bancos:
            r = self._en_myinvestor(m, contra)
            if r:
                return r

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
                    return self._propia("Vuelve dinero tuyo", m)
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
            return self._propia("Te lo envías a ti mismo", m)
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

    def _en_myinvestor(self, m, contra):
        """Movimientos que solo existen en MyInvestor. None = se clasifica como en cualquier banco."""
        fijos = {"Interes": ("ing.intereses", "Intereses de tu cuenta"),
                 "Retencion": ("ing.intereses", "Hacienda se queda una parte de tus intereses: se resta de ellos"),
                 "Comision": ("imp.banco", "Comisión de MyInvestor"), "Promocion": ("ing.otros", "Promoción de MyInvestor"),
                 "Valores": ("inv.otros", "Traspaso a tu cuenta de valores")}
        if m["tipo"] in fijos:
            cat, motivo = fijos[m["tipo"]]
            return cat, "estructura", 0.95, 0, motivo, None
        if contra:
            return "inv.fondos", "estructura", 1.0, 0, ("Compra de un fondo" if m["importe"] < 0 else "Reembolso de un fondo"), contra
        if m["tipo"] == "Texto":
            if not self._cubierto(m["fecha"], None):
                return ("tsp.propias", "supuesto", 0.5, 0,
                        "Se emparejará con Revolut cuando subas su extracto de esas fechas", None)
            return ("pen.entrada" if m["importe"] > 0 else "sin.gasto"), "nada", 0, 1, "MyInvestor no dice con quién es", None
        return None

    def _cubierto(self, fecha, banco):
        """¿Hay un extracto de ese banco con unos días de margen alrededor de la fecha?"""
        d = dt.date.fromisoformat(fecha)
        tope = (d + dt.timedelta(days=5)).isoformat()
        return any(b == banco and desde <= fecha and tope <= hasta for desde, hasta, b in self.cobertura)

    def _propia(self, texto, m=None):
        """Dinero entre tú y tú. Nunca se da por hecho: si no se sabe a qué cuenta va, se pregunta."""
        if m and self.bancos and not self.fuera and not self._cubierto(m["fecha"], "myinvestor"):
            return ("tsp.propias", "supuesto", 0.5, 0,
                    f"{texto}. Se emparejará cuando subas el extracto de MyInvestor de esas fechas", None)
        if len(self.fuera) == 1:
            return (self.fuera[0]["cat"], "supuesto", 0.5, 1,
                    f"{texto}. Tu única cuenta de fuera es «{self.fuera[0]['nombre']}»", None)
        return "tsp.propias", "supuesto", 0.5, 1, f"{texto}: falta saber a qué cuenta o de cuál", None

    def _contra(self, n, m):
        """Con qué cuenta propia es el movimiento, si es con alguna."""
        if m["id"] in self.pares:
            return self.pares[m["id"]][1]
        if m["id"] in self.fondo_de:
            return self.fondo_de[m["id"]]
        if m["cuenta"] in self.id_bolsillos or m["cuenta"] in self.bancos:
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

    # -- Traspasos entre Revolut y MyInvestor

    def emparejar(self, movs):
        """{id: (id del otro lado, su cuenta)}. El mismo dinero sale de un banco y entra en el otro: es un solo
        traspaso, no un gasto y un ingreso. Hace falta el mismo importe, pocos días de diferencia y alguna
        prueba de que los dos lados son tuyos."""
        if not self.bancos:
            return {}
        def libre(m):
            # Si tú has dicho que es un gasto o un ingreso, no se toca
            return not m["conciliado"] and not m["partes"] and not m["enlace"] and (
                m["origen"] != "usuario" or self.tipos.get(m["cat"]) in ("traspaso", "inversion"))
        rev = [m for m in movs if m["cuenta"] == "principal" and m["tipo"] not in ("Merchant", "Refund", "ATM") and libre(m)]
        mis = defaultdict(list)
        for m in movs:
            if m["cuenta"] in self.bancos and m["tipo"] in ("Texto", "Others", "Top up", "Fondo") and libre(m):
                mis[m["importe"]].append(m)
        posibles = []
        for a in rev:
            neto = a["importe"] + a["comision"]     # la comisión no llega al otro lado
            da = dt.date.fromisoformat(a["fecha"])
            for b in mis.get(-neto, []):
                dias = (dt.date.fromisoformat(b["fecha"]) - da).days * (1 if a["importe"] < 0 else -1)
                prueba = max(self._prueba(a), self._prueba(b))
                if -2 <= dias <= 6 and prueba:
                    posibles.append((-prueba, abs(dias), a["fecha"], a["orden"], a, b))
        pares = {}
        for *_, a, b in sorted(posibles, key=lambda x: x[:4]):
            if a["id"] not in pares and b["id"] not in pares:
                pares[a["id"]], pares[b["id"]] = (b["id"], b["cuenta"]), (a["id"], a["cuenta"])
        return pares

    def _prueba(self, m):
        """2: el texto dice que eres tú o nombra al otro banco. 1: lo has clasificado tú como dinero propio. 0: nada."""
        n = normalizar(m["descripcion"] + " " + (m["original"] or ""))
        quien = persona(m["detalle"]) or _PREFIJOS.sub("", m["descripcion"])
        if m["tipo"] != "Fondo" and (self._soy_yo(quien) or ("myinvestor" if m["cuenta"] == "principal" else "revolut") in n):
            return 2
        r = self._regla(self.reglas, m)
        cat = m["cat"] if m["origen"] == "usuario" else r["cat"] if r else None
        return int(self.tipos.get(cat) in ("traspaso", "inversion"))

    def enlazar_fondos(self, movs):
        """{id de movimiento: cuenta del fondo}. MyInvestor escribe el nombre del fondo en la cuenta y su ISIN en
        los demás archivos: se unen por la fecha y el importe de cada compra."""
        if not self.bancos:
            return {}
        fondos = {r["id"]: dict(r) for r in self.con.execute("SELECT * FROM fondos")}
        compras = defaultdict(list)         # importe -> [(fecha, isin)]
        for r in self.con.execute("SELECT isin, fecha, importe FROM ordenes WHERE lado NOT LIKE 'traspaso%'"):
            compras[r["importe"]].append((dt.date.fromisoformat(r["fecha"]), r["isin"]))
        for f in fondos.values():
            for x in json.loads(f["lotes"] or "[]"):
                compras[x["invertido"]].append((dt.date.fromisoformat(x["fecha"]), f["id"]))
        votos, suyos = defaultdict(lambda: defaultdict(int)), []
        for m in movs:
            if m["cuenta"] not in self.bancos or m["id"] in self.pares or m["tipo"] not in ("Fondo", "Texto"):
                continue
            dia = dt.date.fromisoformat(m["fecha"])
            cerca = {i for f, i in compras.get(abs(m["importe"]), []) if abs((f - dia).days) <= 8}
            if m["tipo"] == "Texto" and (m["importe"] > 0 or not cerca):
                continue
            clave = myinvestor.clave_fondo(m["original"] or m["descripcion"])
            suyos.append((m, clave))
            for i in cerca:
                votos[clave][i] += 1
        alias = {a: f["id"] for f in fondos.values() for a in json.loads(f["alias"] or "[]")}
        out = {}
        for clave in {c for _, c in suyos}:
            isin = alias.get(clave) or (max(votos[clave], key=votos[clave].get) if votos[clave] else None)
            quien = isin or clave
            nombre = next(m["original"] or m["descripcion"] for m, c in suyos if c == clave).split("@")[0].strip()
            if quien not in fondos:
                fondos[quien] = {"id": quien}
                self.con.execute("INSERT OR IGNORE INTO fondos (id, nombre) VALUES (?,?)", (quien, nombre))
            elif not fondos[quien]["nombre"]:
                self.con.execute("UPDATE fondos SET nombre=? WHERE id=?", (nombre, quien))
            if isin and clave in fondos:        # antes solo se conocía por el nombre: ahora es el mismo, con ISIN
                viejo, nuevo = myinvestor.cuenta_fondo(clave), myinvestor.cuenta_fondo(isin)
                self.con.execute("UPDATE OR REPLACE saldos SET cuenta=? WHERE cuenta=?", (nuevo, viejo))
                self.con.execute("DELETE FROM fondos WHERE id=?", (clave,))
            out.update({m["id"]: myinvestor.cuenta_fondo(quien) for m, c in suyos if c == clave})
        return out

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
        self.pares = self.emparejar(movs)
        self.fondo_de = self.enlazar_fondos(movs)
        for m in movs:
            if m["origen"] == "usuario" and m["id"] not in self.pares:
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
            " WHERE id=?",
            [(m["cat"], m["origen"], m["confianza"], m["revisar"], m["motivo"], m["contra"], m["sugerencia"],
              m["enlace"], m["id"]) for m in movs if m["origen"] != "usuario"])
        # El vínculo con cuentas propias depende del extracto, no de la categoría elegida
        self.con.execute("UPDATE movimientos SET pareja=NULL WHERE pareja IS NOT NULL")
        self.con.executemany("UPDATE movimientos SET pareja=? WHERE id=?", [(p[0], i) for i, p in self.pares.items()])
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
    if not con.execute("SELECT 1 FROM fiscal LIMIT 1").fetchone():
        _releer_fiscal(con)
    clasificar(con)
    bd.guardar_ajuste(con, "version", version)


def _releer_fiscal(con):
    """Los extractos subidos antes de la 1.2 se releen de la copia guardada para sacar los datos de la renta."""
    from .importar import guardar_fiscal
    for e in con.execute("SELECT archivo FROM extractos WHERE banco IS NULL ORDER BY desde, hasta").fetchall():
        ruta = bd.CARPETA / "extractos" / bd.archivo_seguro(e["archivo"] or "")
        try:
            guardar_fiscal(con, leer(ruta.read_bytes(), e["archivo"]))
        except (OSError, ExtractoNoValido, ValueError):
            continue        # sin el archivo original, la pantalla lo dirá
