"""Motor contable: cuenta de resultados, balance, flujo de caja y planificación.

Todo el dinero va en céntimos enteros. Este módulo solo lee: recibe la base de
datos, monta un `Libro` en memoria y responde preguntas sobre él.

Conceptos que usa la aplicación:
* Caja: el gasto cuenta el día que se paga.
* Devengo: un pago anual se reparte entre los 12 meses que cubre.
* Un gasto devuelto (Bizum de un amigo) resta del gasto; no es un ingreso.
* Traspasos e inversiones no son gastos: el dinero sigue siendo tuyo.
* Un traspaso entre Revolut y MyInvestor son dos movimientos y un solo dinero: están
  emparejados y nunca cuentan como ingreso, gasto ni doble volumen.
"""

import datetime as dt
import json
import statistics
from bisect import bisect_right
from collections import defaultdict

from . import bd, myinvestor
from .clasificar import nombre

DIA = dt.timedelta(days=1)
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]

# Porcentaje del precio de nuevo que conserva un vehículo según sus años de uso.
# Fuente: BOE-A-2013-13728, anexo IV (turismos, todoterrenos y motocicletas).
TABLA_BOE = [100, 84, 67, 56, 47, 39, 34, 28, 24, 19, 17, 13, 10]


# ------------------------------------------------------------- fechas

def mes(f):
    return f.isoformat()[:7]


def fin_mes(m):
    a, n = int(m[:4]), int(m[5:7])
    return dt.date(a + n // 12, n % 12 + 1, 1) - DIA


def sumar_meses(f, n):
    i = f.year * 12 + f.month - 1 + n
    a, m = divmod(i, 12)
    return dt.date(a, m + 1, min(f.day, fin_mes(f"{a:04d}-{m + 1:02d}").day))


def meses_entre(desde, hasta):
    out, f = [], desde.replace(day=1)
    while f <= hasta:
        out.append(mes(f))
        f = sumar_meses(f, 1)
    return out


def repartir(total, n):
    """Divide céntimos en n partes que suman exactamente el total."""
    base, resto = divmod(abs(total), n)
    signo = -1 if total < 0 else 1
    return [signo * (base + (1 if i < resto else 0)) for i in range(n)]


def eur(c):
    """123456 -> '1.234,56 €'"""
    return f"{c / 100:,.2f}".replace(",", "·").replace(".", ",").replace("·", ".") + " €"


def tramo(a, b):
    """«el 5 de enero» o «del 29 de diciembre al 4 de enero»"""
    f = lambda x: f"{x.day} de {MESES[x.month - 1]}"
    return f"el {f(a)}" if a == b else f"del {a.day if (a.year, a.month) == (b.year, b.month) else f(a)} al {f(b)}"


def dia(texto):
    return dt.date.fromisoformat(texto)


class Asiento:
    """Un importe en una categoría y una fecha. Un movimiento puede dar varios."""
    __slots__ = ("fecha", "cat", "importe", "mov")

    def __init__(self, fecha, cat, importe, mov):
        self.fecha, self.cat, self.importe, self.mov = fecha, cat, importe, mov


class Libro:
    def __init__(self, con, hoy=None):
        self.con = con
        self.hoy = hoy or dt.date.today()
        self.aj = bd.ajustes(con)
        self.cats = {r["id"]: dict(r) for r in con.execute("SELECT * FROM categorias ORDER BY orden")}
        self.cuentas = {r["id"]: dict(r) for r in con.execute("SELECT * FROM cuentas")}
        self.bancos = {k: c for k, c in self.cuentas.items() if c["tipo"] == "banco"}
        # Tu dinero del día a día, esté en el banco que esté
        self.corrientes = {k for k, c in self.cuentas.items() if c["tipo"] == "principal" or
                           (c["tipo"] == "banco" and c["rol"] == "principal")}
        self.fondos = {r["id"]: {**dict(r), "lotes": json.loads(r["lotes"] or "[]"), "alias": json.loads(r["alias"] or "[]")}
                       for r in con.execute("SELECT * FROM fondos ORDER BY nombre")}
        self.ordenes = [dict(r) for r in con.execute("SELECT * FROM ordenes ORDER BY fecha")]
        self.movs = [dict(r) for r in con.execute("SELECT * FROM movimientos ORDER BY fecha, orden")]
        for m in self.movs:
            m["dia"] = dia(m["fecha"])
            m["nombre"] = self._nombre(m)
        self.por_id = {m["id"]: m for m in self.movs}
        self.ops = [dict(r) for r in con.execute("SELECT * FROM operaciones ORDER BY fecha, id")]
        todos = [dict(r) for r in con.execute("SELECT * FROM extractos ORDER BY desde, hasta")]
        # El periodo de tus datos lo marca Revolut: los archivos de MyInvestor no traen fechas de principio y fin
        self.extractos = [e for e in todos if not e["banco"]]
        self.extractos_mi = [e for e in todos if e["banco"]]
        self.bienes = [dict(r) for r in con.execute("SELECT * FROM bienes WHERE sustituida IS NULL ORDER BY id")]
        for b in self.bienes:
            b["valores"] = [(dia(v["fecha"]), v["valor"], v["id"]) for v in con.execute(
                "SELECT * FROM valoraciones WHERE bien=? ORDER BY fecha, id", (b["id"],))]
        self.compromisos = [dict(r) for r in con.execute("SELECT * FROM compromisos ORDER BY proxima")]
        self.presupuestos = {r["cat"]: r["limite"] for r in con.execute("SELECT * FROM presupuestos")}

        self.vacio = not self.extractos
        self.bloques = self._bloques()
        self.inicio = self.bloques[0][0] if self.bloques else self.hoy
        self.fin = max((dia(e["hasta"]) for e in self.extractos), default=self.hoy)
        self.saldos = defaultdict(list)
        for r in con.execute("SELECT * FROM saldos ORDER BY fecha, clase DESC"):   # inicial antes que final
            self.saldos[r["cuenta"]].append((dia(r["fecha"]), r["valor"], r["clase"]))
        self.asientos = [a for m in self.movs for a in self._asientos(m)]
        self.intereses = [Asiento(dia(o["fecha"]), "ing.intereses", o["importe"], None)
                          for o in self.ops if o["lado"] == "interes"]
        self.huecos = [(a[1] + DIA, b[0] - DIA) for a, b in zip(self.bloques, self.bloques[1:])]
        self._preparar_fondos()

    def _nombre(self, m):
        otro = self.cuentas.get(m["contra"]) if m["pareja"] else None
        if otro:
            quien = "Revolut" if otro["tipo"] == "principal" else otro["nombre"]
            return f"Traspaso {'a' if m['importe'] < 0 else 'desde'} {quien}"
        if m["contra"] and m["contra"].startswith("if:"):
            f = self.fondos.get(m["contra"][3:])
            return f"{'Compra' if m['importe'] < 0 else 'Reembolso'} de {f['nombre'] if f and f['nombre'] else 'un fondo'}"
        if m["tipo"] in ("Interes", "Retencion"):
            return ("Intereses" if m["tipo"] == "Interes" else "Retención de los intereses") + f" de {self.cuentas[m['cuenta']]['nombre']}"
        return nombre(m["descripcion"], m["contra"], m["detalle"])

    # ----------------------------------------------------- básicos

    def _bloques(self):
        """Periodos seguidos cubiertos por los extractos. Más de uno = faltan meses."""
        out = []
        for e in self.extractos:
            a, b = dia(e["desde"]), dia(e["hasta"])
            if out and a <= out[-1][1] + DIA:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        return out

    def _asientos(self, m):
        neto, salida = m["importe"], []
        cat = m["cat"] if m["cat"] in self.cats else ("pen.entrada" if neto > 0 else "sin.gasto")
        # La comisión de Revolut va aparte: si no, se esconde dentro de la inversión o del viaje
        if m["comision"] and cat != "imp.banco" and not m["partes"]:
            salida.append(Asiento(m["dia"], "imp.banco", -m["comision"], m))
            neto += m["comision"]
        if m["partes"]:
            salida += [Asiento(m["dia"], p["cat"], p["importe"], m) for p in json.loads(m["partes"])]
        elif neto:
            salida.append(Asiento(m["dia"], cat, neto, m))
        return salida

    def tipo(self, cat):
        return self.cats[cat]["tipo"] if cat in self.cats else "pendiente"

    def grupo(self, cat):
        return self.cats[cat]["padre"] or cat if cat in self.cats else "pen"

    def esencial(self, cat):
        return bool(self.cats[cat]["esencial"]) if cat in self.cats else False

    @property
    def ingreso_mensual(self):
        """Sueldo de referencia: el que hayas puesto, o tu última nómina."""
        if self.aj["ingreso_mensual"]:
            return self.aj["ingreso_mensual"]
        return next((a.importe for a in reversed(self.asientos) if a.cat == "ing.nomina" and a.importe > 0), 0)

    def compromiso_de(self, m):
        """El gasto periódico al que corresponde este pago, si lo hay."""
        if not m or m["importe"] >= 0:
            return None
        for c in self.compromisos:
            if c["estado"] == "activo" and c["clave"] and c["clave"] == m["clave"] \
                    and 0.5 <= -m["importe"] / max(1, c["importe"]) <= 1.6:
                return c
        return None

    # ----------------------------------------------- cuenta de resultados

    def flujos(self, desde, hasta, devengo=False):
        """Asientos de ingresos, gastos y pendientes en el periodo."""
        todos = self.asientos + self.intereses
        if not devengo:
            return [a for a in todos if desde <= a.fecha <= hasta]
        out = []
        for a in todos:
            origen = self.por_id.get(a.mov["enlace"]) if a.mov and a.mov["enlace"] else None
            base = origen["dia"] if origen else a.fecha
            c = self.compromiso_de(origen or a.mov) if self.tipo(a.cat) == "gasto" else None
            if c and c["meses"] > 1:
                for i, trozo in enumerate(repartir(a.importe, c["meses"])):
                    f = sumar_meses(base.replace(day=1), i)
                    f = base if i == 0 else f
                    if desde <= f <= hasta:
                        out.append(Asiento(f, a.cat, trozo, a.mov))
            elif desde <= base <= hasta:
                out.append(Asiento(base, a.cat, a.importe, a.mov))
        return out

    def resultados(self, desde, hasta, devengo=False):
        meses = meses_entre(desde, hasta)
        pos = {m: i for i, m in enumerate(meses)}
        lineas = defaultdict(lambda: [0] * len(meses))
        for a in self.flujos(desde, hasta, devengo):
            if self.tipo(a.cat) in ("ingreso", "gasto", "pendiente"):
                lineas[a.cat][pos[mes(a.fecha)]] += a.importe
        dep = self._depreciacion(meses, desde, hasta)

        def bloque(tipo):
            grupos = {}
            for cat, serie in lineas.items():
                if self.tipo(cat) != tipo or not any(serie):
                    continue
                g = grupos.setdefault(self.grupo(cat), {"serie": [0] * len(meses), "hijas": []})
                g["serie"] = [x + y for x, y in zip(g["serie"], serie)]
                g["hijas"].append({"id": cat, "nombre": self.cats[cat]["nombre"], "serie": serie, "total": sum(serie),
                                   "esencial": self.esencial(cat)})
            out = [{"id": k, "nombre": self.cats[k]["nombre"], "total": sum(g["serie"]), **g} for k, g in grupos.items()]
            for g in out:
                g["hijas"].sort(key=lambda h: -abs(h["total"]))
            return sorted(out, key=lambda g: -abs(g["total"]))

        def suma(tipo):
            s = [0] * len(meses)
            for cat, serie in lineas.items():
                if self.tipo(cat) == tipo:
                    s = [x + y for x, y in zip(s, serie)]
            return s

        ingresos, gastos, pendiente = suma("ingreso"), suma("gasto"), suma("pendiente")
        ahorro = [i + g for i, g in zip(ingresos, gastos)]
        return {
            "meses": meses, "ingresos": bloque("ingreso"), "gastos": bloque("gasto"), "pendiente": pendiente,
            "total_ingresos": ingresos, "total_gastos": gastos, "ahorro": ahorro, "depreciacion": dep,
            "resultado": [a + d + p for a, d, p in zip(ahorro, dep, pendiente)],
        }

    def _depreciacion(self, meses, desde, hasta):
        out = []
        for m in meses:
            a = max(desde, dt.date(int(m[:4]), int(m[5:]), 1)) - DIA
            b = min(hasta, fin_mes(m))
            total = 0
            for x in self.bienes:
                if x["tipo"] in ("coche", "moto", "otro"):
                    v0, v1 = self.valor_bien(x, a), self.valor_bien(x, b)
                    if v0 is not None and v1 is not None:
                        total += v1 - v0
            out.append(total)
        return out

    # --------------------------------------------------------- balance

    def _saldo_cuenta(self, cid, f):
        ms = [m for m in self.movs if m["cuenta"] == cid and m["dia"] <= f]
        if ms:
            return ms[-1]["saldo"]
        previos = [v for d, v, _ in self.saldos[cid] if d <= f]
        if previos:
            return previos[-1]
        return self.saldos[cid][0][1] if self.saldos[cid] else 0

    def huecos_en(self, desde, hasta):
        """Días del periodo que no cubre ningún extracto."""
        return [(max(a, desde), min(b, hasta)) for a, b in self.huecos if a <= hasta and b >= desde]

    def dias_con_datos(self, desde, hasta):
        return max(1, (hasta - desde).days + 1 - sum((b - a).days + 1 for a, b in self.huecos_en(desde, hasta)))

    def _bloque(self, f):
        """Inicio del bloque de extractos que contiene la fecha (o el anterior)."""
        return next((b for b in reversed(self.bloques) if b[0] - DIA <= f), self.bloques[0] if self.bloques else None)

    def _aportes(self, cid):
        """(fecha, importe) que han entrado en una cuenta desde tus cuentas corrientes."""
        return [(a.fecha, -a.importe) for a in self.asientos
                if a.mov["contra"] == cid and a.cat != "imp.banco"]

    # ------------------------------------------------ fondos de MyInvestor

    def _preparar_fondos(self):
        """Junta, para cada fondo, lo que has pagado desde la cuenta y lo que dicen sus archivos."""
        cubierto = lambda f: any(dia(e["desde"]) <= f <= dia(e["hasta"]) for e in self.extractos_mi
                                 if e["desde"] != e["hasta"]) and bool(self.bancos)
        self.sueltos = []           # compras que solo se conocen por el archivo del fondo
        con_compras = {f["id"] for f in self.fondos.values() if self._aportes(myinvestor.cuenta_fondo(f["id"]))}
        sin_isin = [i for i in con_compras if not myinvestor.ISIN.fullmatch(i)]
        for f in self.fondos.values():
            cid = myinvestor.cuenta_fondo(f["id"])
            f["aportes"] = self._aportes(cid)
            f["valores"] = [(d, v) for d, v, c in self.saldos[cid] if c == "valor"]
            # Hay un fondo que solo conozco por su nombre y otro que solo conozco por su ISIN: pueden ser el
            # mismo. Hasta que lo confirmes solo cuenta el primero, para no sumar tu dinero dos veces
            f["dudoso"] = bool(f["id"] not in con_compras and f["valores"] and sin_isin)
            pagos = [(d, x) for d, x in f["aportes"] if x > 0]
            extra = []
            for x in f["lotes"]:
                d = dia(x["fecha"])
                igual = next((p for p in pagos if p[1] == x["invertido"] and abs((p[0] - d).days) <= 8), None)
                if igual:
                    pagos.remove(igual)
                elif not cubierto(d):
                    extra.append((d, x["invertido"]))
            # Compra ya pagada que el fondo aún no refleja: tarda unos días en ejecutarse
            f["en_curso"] = 0
            if f["valores"]:
                d1, v1 = f["valores"][-1]
                f["en_curso"] = sum(x for d, x in pagos if d1 - 8 * DIA < d <= d1) if f["lotes"] else 0
                f["valores"][-1] = (d1, v1 + f["en_curso"])
            f["aportes"] = sorted(f["aportes"] + extra)
            if not f["dudoso"]:
                self.sueltos += extra
        self.sueltos.sort()

    def valor_indexado(self, f, fecha):
        """Valor de un fondo: exacto el día que subiste su archivo; después, ese valor más lo que aportes."""
        if f["baja"] and fecha >= dia(f["baja"]):
            return 0, False
        if not f["aportes"] and not f["valores"]:
            return 0, False
        primera = min([d for d, _ in f["aportes"]] + [d for d, _ in f["valores"]])
        puntos = [(primera - DIA, 0)] + [p for p in f["valores"] if p[0] >= primera]
        return self._entre_puntos(puntos, f["aportes"], fecha)

    def valor_fondo(self, f):
        b = self._bloque(f)
        if not b:
            return 0
        vispera = b[0] - DIA
        ini = next((v for d, v, c in self.saldos["fondo"] if d == vispera and c == "inicial"), 0)
        return (ini + sum(x for d, x in self._aportes("fondo") if vispera < d <= f)
                + sum(a.importe for a in self.intereses if vispera < a.fecha <= f))

    def valor_inversion(self, cid, f):
        """Valor de acciones o cripto. Exacto en las fechas de extracto; entre medias se
        reparte la ganancia o pérdida según el dinero que había invertido cada día."""
        return self._entre_puntos([(d, v) for d, v, _ in self.saldos[cid]], self._aportes(cid), f)

    @staticmethod
    def _entre_puntos(puntos, aportes, f):
        if not puntos or f < puntos[0][0]:
            return 0, False
        i = bisect_right([d for d, _ in puntos], f) - 1
        d0, v0 = puntos[i]
        aportes = [(d, x) for d, x in aportes if d > d0]
        valor = v0 + sum(x for d, x in aportes if d <= f)
        if f == d0:
            return v0, False
        if i + 1 >= len(puntos):
            return valor, any(d <= f for d, _ in aportes)
        d1, v1 = puntos[i + 1]
        dentro = [(d, x) for d, x in aportes if d <= d1]
        revalorizacion = v1 - v0 - sum(x for _, x in dentro)

        def peso(limite):
            """Euros invertidos × días entre d0 y el límite."""
            total, capital, desde = 0, v0, d0
            for d, x in [*dentro, (limite, 0)]:
                d = min(d, limite)
                total += max(0, capital) * (d - desde).days
                capital, desde = capital + (x if d < limite else 0), d
            return total

        todo = peso(d1)
        # Una inversión no vale menos de cero: con importes pequeños el reparto podría dar −1 €
        return max(0, valor + (round(revalorizacion * peso(f) / todo) if todo else 0)), True

    def valor_bien(self, b, f):
        """Valor de mercado estimado de un bien en una fecha; None si no hay datos."""
        if b["baja"] and f >= dia(b["baja"]):
            return 0
        puntos = [(d, v) for d, v, _ in b["valores"]]
        compra = dia(b["fecha"]) if b["fecha"] else None
        if b["tipo"] in ("cuenta", "deuda"):
            previos = [(d, v) for d, v in puntos if d <= f]
            d0, v0 = previos[-1] if previos else (dt.date.min, 0)
            # Si dos cuentas comparten categoría, las transferencias se apuntan solo a la primera
            if b["tipo"] == "cuenta" and b["cat"] and b["id"] == next(
                    x["id"] for x in self.bienes if x["tipo"] == "cuenta" and x["cat"] == b["cat"]):
                v0 = self._enviado(b["cat"], d0, f, v0)
            return v0
        if compra and b["precio"]:
            puntos = [(compra, b["precio"])] + [p for p in puntos if p[0] > compra]
        if not puntos:
            return None
        if compra and f < compra:
            return 0
        tasa = b["depreciacion"] or 0
        i = bisect_right([d for d, _ in puntos], f) - 1
        if i < 0:       # antes de la primera tasación, se deshace la depreciación
            d0, v0 = puntos[0]
            return round(v0 / (1 - tasa) ** ((d0 - f).days / 365.25))
        d0, v0 = puntos[i]
        if i + 1 < len(puntos):
            d1, v1 = puntos[i + 1]
            t = (f - d0).days / max(1, (d1 - d0).days)
            return round(v0 * (v1 / v0) ** t) if v0 > 0 and v1 > 0 else round(v0 + (v1 - v0) * t)
        return round(v0 * (1 - tasa) ** ((f - d0).days / 365.25))

    def _enviado(self, cat, desde, hasta, saldo=0):
        """Saldo fuera de tus bancos: lo que has mandado menos lo que ha vuelto, sin bajar de cero
        (si vuelve más de lo que se sabía, es que allí había dinero que la aplicación no conocía)."""
        for a in self.asientos:
            if a.cat == cat and a.mov["cuenta"] not in self._bolsillos and not a.mov["contra"] and desde < a.fecha <= hasta:
                saldo = max(0, saldo - a.importe)
        return saldo

    @property
    def _bolsillos(self):
        return {k for k, c in self.cuentas.items() if c["tipo"] == "bolsillo"}

    def de_camino(self, f):
        """Traspasos entre tus bancos que han salido de uno y aún no han llegado al otro ese día."""
        total = 0
        for m in self.movs:
            if m["pareja"] and m["importe"] < 0 and m["pareja"] in self.por_id:
                llega = self.por_id[m["pareja"]]
                total += llega["importe"] * ((m["dia"] <= f) - (llega["dia"] <= f))
        return total

    def balance(self, f):
        """Todo lo que tienes y debes en una fecha."""
        partidas = []

        def poner(pid, nom, grupo, valor, rol="", estimado=False, nota=""):
            partidas.append({"id": pid, "nombre": nom, "grupo": grupo, "valor": valor, "rol": rol,
                             "estimado": estimado, "nota": nota})

        for cid, c in self.cuentas.items():
            if c["tipo"] == "principal":
                poner(cid, "Cuenta Revolut", "efectivo", self._saldo_cuenta(cid, f), "principal")
            elif c["tipo"] == "bolsillo":
                v = self._saldo_cuenta(cid, f)
                if v or c["rol"] == "anual":
                    poner(cid, f"Bolsillo «{c['nombre']}»", "reservas", v, c["rol"])
            elif c["tipo"] == "fondo":
                v = self.valor_fondo(f)
                nota = ""
                if f >= self.fin:
                    dicho = next((x for d, x, k in reversed(self.saldos[cid]) if k == "final"), v)
                    camino = v - dicho
                    if camino:
                        recientes = sum(x for d, x in self._aportes("fondo") if (self.fin - d).days <= 6)
                        nota = (f"{eur(camino)} aún en camino: los has enviado hace días y Revolut todavía no los suma"
                                if camino == recientes else
                                f"Revolut informa de {eur(dicho)}; aquí se calcula con tus movimientos")
                poner(cid, "Fondo monetario", "reservas", v, c["rol"], False, nota)
            elif c["tipo"] == "banco":
                poner(cid, f"Cuenta {c['nombre']}", "efectivo" if c["rol"] == "principal" else "reservas",
                      self._saldo_cuenta(cid, f), c["rol"])
            else:
                v, est = self.valor_inversion(cid, f)
                poner(cid, c["nombre"], "inversiones", v, "inversion", est)
        for x in self.fondos.values():
            v, est = self.valor_indexado(x, f)
            if v and not x["dudoso"]:
                poner(myinvestor.cuenta_fondo(x["id"]), x["nombre"] or x["id"], "inversiones", v, "inversion", est)
        camino = self.de_camino(f)
        if camino:
            poner("camino", "De camino entre tus bancos", "efectivo", camino, "principal", False,
                  "Ha salido de una cuenta y aún no ha entrado en la otra")
        for b in self.bienes:
            v = self.valor_bien(b, f)
            pid = f"bien:{b['id']}"
            if b["tipo"] in ("coche", "moto"):
                poner(pid, b["nombre"], "vehiculos", v or 0, "", True, "" if v is not None else "Falta indicar su valor")
            elif b["tipo"] == "deuda":
                poner(pid, b["nombre"], "deudas", -abs(v or 0))
            elif b["tipo"] == "cuenta":
                grupo = {"emergencia": "reservas", "anual": "reservas", "ahorro": "reservas",
                         "principal": "efectivo"}.get(b["rol"], "inversiones")
                poner(pid, b["nombre"], grupo, v or 0, b["rol"] or "inversion")
            else:
                poner(pid, b["nombre"], "otros", v or 0, "", True, "" if v is not None else "Falta indicar su valor")
        # Dinero enviado a una inversión o un fondo que aún no está dado de alta: se cuenta por lo aportado
        vinculadas = {b["cat"] for b in self.bienes if b["tipo"] == "cuenta"}
        sueltas = {a.cat for a in self.asientos if self.tipo(a.cat) in ("inversion", "traspaso")} - vinculadas
        # Lo que ya se ve dentro de un fondo salió de aquí: no se cuenta en los dos sitios
        comprado = sum(x for d, x in self.sueltos if d <= f)
        for cat in sorted(sueltas, key=lambda c: (c not in ("inv.fondos", "inv.otros"), c != "inv.fondos", c)):
            v = self._enviado(cat, dt.date.min, f)
            if cat in ("inv.fondos", "inv.otros", "tsp.propias"):
                usado = min(v, comprado)
                v, comprado = v - usado, comprado - usado
            if v and cat == "tsp.propias":
                poner("aporte:" + cat, "En tus otros bancos", "efectivo", v, "principal", True,
                      "Dinero que te has enviado a ti mismo. Si es una inversión o un fondo, cambia su categoría")
            elif v:
                inversion = self.tipo(cat) == "inversion"
                rol = "inversion" if inversion else {"tsp.emergencia": "emergencia", "tsp.anual": "anual"}.get(cat, "ahorro")
                poner("aporte:" + cat, f"{self.cats[cat]['nombre']} (en otro sitio)",
                      "inversiones" if inversion else "reservas", v, rol, True,
                      "Contado por lo que has aportado. Da de alta la cuenta en «Bienes y cuentas» para poner su valor real")
        activo = sum(p["valor"] for p in partidas if p["grupo"] != "deudas")
        pasivo = -sum(p["valor"] for p in partidas if p["grupo"] == "deudas")
        return {"fecha": f.isoformat(), "partidas": partidas, "activo": activo, "pasivo": pasivo,
                "patrimonio": activo - pasivo}

    def evolucion(self, desde, hasta):
        puntos = [desde - DIA] + [min(fin_mes(m), hasta) for m in meses_entre(desde, hasta)]
        out = []
        for f in puntos:
            b = self.balance(f)
            grupos = defaultdict(int)
            for p in b["partidas"]:
                grupos[p["grupo"]] += p["valor"]
            out.append({"fecha": f.isoformat(), "patrimonio": b["patrimonio"], "grupos": grupos,
                        "estimado": any(p["estimado"] and p["valor"] and p["grupo"] == "inversiones" for p in b["partidas"])})
        return out

    def puente(self, desde, hasta):
        """Por qué ha cambiado tu patrimonio: de la foto inicial a la final."""
        a, b = desde - DIA, hasta
        ini, fin = self.balance(a), self.balance(b)
        v0 = {p["id"]: p["valor"] for p in ini["partidas"]}
        v1 = {p["id"]: p["valor"] for p in fin["partidas"]}
        s = defaultdict(int)
        for x in self.flujos(desde, hasta):
            s[self.tipo(x.cat)] += x.importe
        inversion = 0
        for cid in ("acciones", "cripto"):
            if cid in self.cuentas:
                inversion += v1.get(cid, 0) - v0.get(cid, 0) - sum(x for d, x in self._aportes(cid) if a < d <= b)
        for x in self.fondos.values():
            cid = myinvestor.cuenta_fondo(x["id"])
            if not x["dudoso"]:
                inversion += v1.get(cid, 0) - v0.get(cid, 0) - sum(y for d, y in x["aportes"] if a < d <= b)
        depreciacion = altas = 0
        for x in self.bienes:
            if x["tipo"] in ("coche", "moto", "otro"):
                p = f"bien:{x['id']}"
                dif = v1.get(p, 0) - v0.get(p, 0)
                if x["fecha"] and a < dia(x["fecha"]) <= b:
                    altas += x["precio"] or 0
                    dif -= x["precio"] or 0
                depreciacion += dif
        pasos = [
            {"id": "ingresos", "nombre": "Ingresos", "valor": s["ingreso"]},
            {"id": "gastos", "nombre": "Gastos", "valor": s["gasto"]},
            {"id": "pendiente", "nombre": "Por aclarar", "valor": s["pendiente"]},
            {"id": "inversion", "nombre": "Cambio de valor de inversiones", "valor": inversion},
            {"id": "depreciacion", "nombre": "Depreciación de vehículos", "valor": depreciacion},
        ]
        if altas:
            pasos.append({"id": "altas", "nombre": "Bienes nuevos", "valor": altas})
        resto = fin["patrimonio"] - ini["patrimonio"] - sum(p["valor"] for p in pasos)
        if resto:
            falta = self.huecos_en(desde, hasta)
            pasos.append({"id": "hueco", "nombre": "Días sin extracto", "valor": resto} if falta else
                         {"id": "otros", "nombre": "Traspasos de otros bancos y ajustes", "valor": resto})
        return {"inicial": ini["patrimonio"], "final": fin["patrimonio"], "pasos": [p for p in pasos if p["valor"]]}

    # ----------------------------------------------------- flujo de caja

    def caja(self, desde, hasta):
        """Qué ha entrado y salido de tus cuentas corrientes, juntas. Cuadra con los bancos al céntimo.
        Un traspaso de una a otra sale y entra: se anula solo."""
        dentro = [a for a in self.asientos if a.mov["cuenta"] in self.corrientes and desde <= a.fecha <= hasta]
        saldo = lambda f: 0 if self.vacio else sum(self._saldo_cuenta(c, f) for c in self.corrientes)
        por = defaultdict(int)
        for a in dentro:
            t = self.tipo(a.cat)
            por[(t, a.cat if t in ("inversion", "traspaso") else self.grupo(a.cat) if t == "gasto" else a.cat)] += a.importe

        def lista(*tipos):
            filas = [{"id": k, "nombre": self.cats[k]["nombre"], "valor": v} for (t, k), v in por.items() if t in tipos and v]
            return sorted(filas, key=lambda x: -abs(x["valor"]))

        secciones = [
            {"id": "actividad", "nombre": "Tu día a día", "ayuda": "Lo que cobras menos lo que gastas.",
             "filas": lista("ingreso") + lista("gasto")},
            {"id": "pendiente", "nombre": "Por aclarar", "ayuda": "Movimientos que aún no has clasificado.",
             "filas": lista("pendiente")},
            {"id": "inversion", "nombre": "Inversión", "ayuda": "En negativo, dinero que has puesto a invertir.",
             "filas": lista("inversion")},
            {"id": "ahorro", "nombre": "Reservas y otros bancos", "ayuda": "En negativo, dinero que has apartado.",
             "filas": lista("traspaso")},
        ]
        for s in secciones:
            s["total"] = sum(f["valor"] for f in s["filas"])
        inicial, final = saldo(desde - DIA), saldo(hasta)
        falta = final - inicial - sum(s["total"] for s in secciones)
        if falta and self.huecos_en(desde, hasta):
            secciones.append({"id": "hueco", "nombre": "Días sin extracto", "ayuda": "Entró o salió en días que no cubre ningún extracto.",
                              "filas": [{"id": "hueco", "nombre": "Diferencia de saldo", "valor": falta}], "total": falta})
        return {"inicial": inicial, "final": final, "cuentas": [self.cuentas[c]["nombre"] for c in sorted(self.corrientes, key=lambda c: c != "principal")],
                "secciones": [s for s in secciones if s["filas"]]}

    # ---------------------------------------------------------- gastos

    def recurrentes(self):
        """Cargos que se repiten cada mes por un importe parecido (cuotas y suscripciones)."""
        grupos = defaultdict(list)
        for m in self.movs:
            if m["importe"] < 0 and self.tipo(m["cat"]) == "gasto" and not m["clave"].startswith("bizum "):
                grupos[m["clave"]].append(m)
        out = []
        for clave, ms in grupos.items():
            meses = sorted({mes(m["dia"]) for m in ms})
            if len(meses) < 3 or len(ms) > len(meses) * 1.2:
                continue
            huecos = [(b["dia"] - a["dia"]).days for a, b in zip(ms, ms[1:])]
            importes = [-m["importe"] for m in ms]
            mediana = statistics.median(importes)
            if not 25 <= statistics.median(huecos) <= 35:
                continue
            if statistics.median(abs(x - mediana) for x in importes) > mediana * 0.15:
                continue
            ultimo = ms[-1]
            out.append({"clave": clave, "nombre": ultimo["nombre"], "cat": ultimo["cat"], "importe": importes[-1],
                        "antes": importes[0], "desde": ms[0]["fecha"], "ultimo": ultimo["fecha"], "veces": len(ms),
                        "activo": (self.fin - ultimo["dia"]).days <= 45})
        return sorted(out, key=lambda r: -r["importe"])

    def comparar(self, desde, hasta, devengo=False):
        """El mismo periodo un año antes. None si no hay datos de entonces."""
        a, b = sumar_meses(desde, -12), sumar_meses(hasta + DIA, -12) - DIA
        if self.vacio or a.replace(day=1) < self.inicio.replace(day=1):
            return None
        a = max(a, self.inicio)

        def sumas(x, y):
            meses, por, grupos = meses_entre(x, y), {"ingreso": defaultdict(int), "gasto": defaultdict(int)}, defaultdict(int)
            for f in self.flujos(x, y, devengo):
                t = self.tipo(f.cat)
                if t in por:
                    por[t][mes(f.fecha)] += f.importe if t == "ingreso" else -f.importe
                if t == "gasto":
                    grupos[self.grupo(f.cat)] -= f.importe
            return {"ingresos": [por["ingreso"][m] for m in meses], "gastos": [por["gasto"][m] for m in meses]}, grupos, meses

        ahora, g1, meses = sumas(desde, hasta)
        antes, g0, meses0 = sumas(a, b)
        grupos = [{"id": g, "nombre": self.cats[g]["nombre"], "ahora": g1[g], "antes": g0[g]} for g in self.cats if g1[g] or g0[g]]
        return {"desde": a.isoformat(), "hasta": b.isoformat(), "meses": meses, "meses_antes": meses0, "ahora": ahora, "antes": antes,
                "grupos": sorted(grupos, key=lambda g: -max(g["ahora"], g["antes"])),
                "incompleto": bool(self.huecos_en(a, b) or self.huecos_en(desde, hasta))}

    def gastos(self, desde, hasta, devengo=False, anual=False):
        meses = meses_entre(desde, hasta)
        pos = {m: i for i, m in enumerate(meses)}
        fijos = {r["clave"] for r in self.recurrentes() if r["activo"]}
        lista = [a for a in self.flujos(desde, hasta, devengo)
                 if self.tipo(a.cat) == "gasto"]
        largo = (hasta - desde).days + 1
        antes_ini = max(desde - dt.timedelta(days=largo), self.inicio)
        if desde.day == 1:      # periodo de meses completos: se compara con los mismos meses anteriores
            antes_ini = max(sumar_meses(desde, -len(meses)), self.inicio)
        previos = defaultdict(int)
        completo = not self.vacio and sumar_meses(desde, -len(meses)) >= self.inicio.replace(day=1)
        comparado = self.comparar(desde, hasta, devengo) if anual else None
        if anual:           # un año se compara con los mismos meses del anterior, no con los justo anteriores
            completo = bool(comparado)
            previos.update({g["id"]: g["antes"] for g in comparado["grupos"]} if comparado else {})
        elif completo:
            for a in self.flujos(antes_ini, desde - DIA, devengo):
                if self.tipo(a.cat) == "gasto":
                    previos[self.grupo(a.cat)] -= a.importe

        grupos, comercios = {}, {}
        esencial = fijo = 0
        for a in lista:
            v = -a.importe
            g = grupos.setdefault(self.grupo(a.cat), {"total": 0, "serie": [0] * len(meses), "hijas": defaultdict(int), "n": 0})
            g["total"] += v
            g["serie"][pos[mes(a.fecha)]] += v
            g["hijas"][a.cat] += v
            g["n"] += v > 0
            if self.esencial(a.cat):
                esencial += v
            c = self.compromiso_de(a.mov)
            if a.mov and (a.mov["clave"] in fijos or c):
                fijo += v
            # Una devolución se apunta al comercio del gasto original
            m = self.por_id.get(a.mov["enlace"], a.mov) if a.mov["enlace"] else a.mov
            if m["clave"] == "money added via bizum":
                continue
            k = comercios.setdefault((m["clave"], self.grupo(a.cat)), {
                "clave": m["clave"], "nombre": m["nombre"], "cat": a.cat, "grupo": self.grupo(a.cat), "total": 0,
                "veces": 0, "comprado": 0, "devuelto": 0})
            k["total"] += v
            if v > 0:
                k["veces"] += 1
                k["comprado"] += v
            else:
                k["devuelto"] -= v
        total = sum(g["total"] for g in grupos.values())
        filas = [{"id": k, "nombre": self.cats[k]["nombre"], "total": g["total"], "serie": g["serie"], "n": g["n"],
                  "previo": previos.get(k, 0) if completo else None,
                  "hijas": sorted(({"id": h, "nombre": self.cats[h]["nombre"], "total": t, "esencial": self.esencial(h)}
                                   for h, t in g["hijas"].items() if t), key=lambda h: -h["total"])}
                 for k, g in grupos.items() if g["total"] or any(g["serie"])]
        return {"meses": meses, "total": total, "previo": sum(previos.values()) if completo else None, "comparado": comparado,
                "categorias": sorted(filas, key=lambda g: -g["total"]), "esencial": esencial, "fijo": fijo,
                "comercios": sorted(comercios.values(), key=lambda k: -k["total"]),
                "recurrentes": self.recurrentes(), "revision": self.revision(desde, hasta, lista, comercios, total)}

    def revision(self, desde, hasta, lista, comercios, total):
        """Observaciones de un director financiero quisquilloso. Solo hechos comprobables."""
        obs = []
        dias = self.dias_con_datos(desde, min(hasta, self.fin))
        al_anio = 365 / dias

        meses = meses_entre(desde, hasta)
        pos = {m: i for i, m in enumerate(meses)}

        def por_mes(asientos):
            """La prueba de cada observación: cuánto suma cada mes."""
            serie = [0] * len(meses)
            for a in asientos:
                serie[pos[mes(a.fecha)]] -= a.importe
            return serie

        def poner(oid, titulo, texto, importe, filtro=None, serie=None, partes=None):
            obs.append({"id": oid, "titulo": titulo, "texto": texto, "importe": importe, "filtro": filtro,
                        "serie": serie, "partes": partes})

        for r in self.recurrentes():
            if r["activo"] and r["importe"] > r["antes"] * 1.04:
                sube = r["importe"] - r["antes"]
                poner("subida:" + r["clave"], f"{r['nombre']} ha subido un {round(100 * sube / r['antes'])} %",
                      f"Pagabas {eur(r['antes'])} al mes y ahora {eur(r['importe'])}. Son {eur(sube * 12)} más al año.",
                      sube * 12, {"clave": r["clave"]}, por_mes(a for a in lista if a.mov["clave"] == r["clave"]))

        for k in comercios.values():
            if k["devuelto"] > 5000 and k["devuelto"] >= 0.4 * k["comprado"] and k["veces"] >= 3:
                poner("devoluciones:" + k["clave"], f"Compras y devuelves mucho en {k['nombre']}",
                      f"Compraste por {eur(k['comprado'])} y devolviste {eur(k['devuelto'])} "
                      f"({round(100 * k['devuelto'] / k['comprado'])} %). El gasto real es {eur(k['total'])}.",
                      k["total"], {"clave": k["clave"]},
                      partes=[{"nombre": "Te lo quedaste", "valor": k["total"]}, {"nombre": "Devuelto", "valor": k["devuelto"]}])

        hormiga = [a for a in lista if -500 < a.importe < 0 and a.mov and a.cat != "imp.banco"
                   and not a.mov["clave"].startswith("bizum ")]
        if len(hormiga) >= 10:
            s = -sum(a.importe for a in hormiga)
            poner("hormiga", f"{len(hormiga)} compras de menos de 5 €",
                  f"Suman {eur(s)}, unos {eur(round(s * al_anio / 12))} al mes.", s, {"max": 500}, por_mes(hormiga))

        comisiones = -sum(a.importe for a in lista if a.cat == "imp.banco")
        if comisiones > 500:
            mayor = max((a for a in lista if a.cat == "imp.banco"), key=lambda a: -a.importe)
            poner("comisiones", f"Has pagado {eur(comisiones)} en comisiones",
                  f"La mayor, {eur(-mayor.importe)}, el {mayor.fecha.day}/{mayor.fecha.month} en «{mayor.mov['nombre']}».",
                  comisiones, {"cat": "imp.banco"}, por_mes(a for a in lista if a.cat == "imp.banco"))

        efectivo = -sum(a.importe for a in lista if a.cat == "efe.cajero")
        if efectivo > 5000:
            poner("efectivo", f"{eur(efectivo)} en efectivo sin rastro",
                  "Es dinero que ha salido del cajero y no se sabe en qué se gastó. Si te acuerdas, cámbiale la categoría.",
                  efectivo, {"cat": "efe.cajero"}, por_mes(a for a in lista if a.cat == "efe.cajero"))

        gasolina = [a for a in lista if a.cat == "veh.gasolina" and a.importe < 0]
        if len(gasolina) >= 8:
            s = -sum(a.importe for a in gasolina)
            poner("gasolina", f"Repostas cada {max(1, round(dias / len(gasolina)))} días",
                  f"{len(gasolina)} repostajes de {eur(round(s / len(gasolina)))} de media: {eur(s)} en total, "
                  f"unos {eur(round(s * al_anio / 12))} al mes.", s, {"cat": "veh.gasolina"}, por_mes(gasolina))

        subs = [r for r in self.recurrentes() if r["activo"] and self.grupo(r["cat"]) in ("sus", "dep")]
        if subs:
            s = sum(r["importe"] for r in subs)
            poner("cuotas", f"{len(subs)} {'cuota fija activa' if len(subs) == 1 else 'cuotas fijas activas'}: {eur(s)} al mes",
                  ", ".join(f"{r['nombre']} ({eur(r['importe'])})" for r in subs) + f". Al año son {eur(s * 12)}.",
                  s * 12, partes=[{"nombre": r["nombre"], "valor": r["importe"]} for r in subs])
        return obs

    # ------------------------------------------------------- inversiones

    def inversiones(self, desde, hasta):
        meses = meses_entre(desde, hasta)
        pos = {m: i for i, m in enumerate(meses)}
        destinos = {}
        for a in self.asientos:
            if self.tipo(a.cat) != "inversion" or not desde <= a.fecha <= hasta:
                continue
            d = destinos.setdefault(a.cat, {"id": a.cat, "nombre": self.cats[a.cat]["nombre"],
                                            "entra": [0] * len(meses), "sale": [0] * len(meses)})
            i = pos[mes(a.fecha)]
            if a.importe < 0:
                d["entra"][i] -= a.importe
            else:
                d["sale"][i] += a.importe
        for d in destinos.values():
            d["aportado"], d["retirado"] = sum(d["entra"]), sum(d["sale"])
        activos = {}
        for o in self.ops:
            if o["lado"] in ("compra", "venta") and desde <= dia(o["fecha"]) <= hasta:
                x = activos.setdefault((o["producto"], o["simbolo"]), {
                    "simbolo": o["simbolo"], "producto": o["producto"], "comprado": 0, "vendido": 0, "comisiones": 0})
                x["comprado" if o["lado"] == "compra" else "vendido"] += o["importe"]
                x["comisiones"] += o["comision"]
        partidas = self.balance(hasta)["partidas"]
        valor = [p for p in partidas if p["grupo"] == "inversiones"]
        ingresos = sum(a.importe for a in self.flujos(desde, hasta) if self.tipo(a.cat) == "ingreso")
        orden = list(self.cats)
        return {"meses": meses, "destinos": sorted(destinos.values(), key=lambda d: orden.index(d["id"])),
                "activos": sorted(activos.values(), key=lambda x: -x["comprado"]), "valor": valor, "ingresos": ingresos,
                "concentracion": self.concentracion(partidas),
                "dividendos": sum(o["importe"] for o in self.ops
                                  if o["lado"] == "dividendo" and desde <= dia(o["fecha"]) <= hasta)}

    # ----------------------------------------------------- planificación

    def _proxima(self, c):
        """Próximo pago: el último pagado más su periodo, o la fecha que indicaste."""
        pagos = [m["dia"] for m in self.movs if c["clave"] and m["clave"] == c["clave"] and self.compromiso_de(m)]
        f = dia(c["proxima"]) if c["proxima"] else None
        if pagos and (not f or f <= pagos[-1]):
            f = sumar_meses(pagos[-1], c["meses"])
        f = f or self.hoy
        while f < self.hoy:
            f = sumar_meses(f, c["meses"])
        return f

    def gasto_mensual(self, solo_esencial):
        """Media mensual de los últimos 12 meses con datos, repartiendo los pagos anuales."""
        if self.vacio:
            return 0
        desde = max(self.inicio, sumar_meses(self.fin, -12) + DIA)
        n = max(1.0, (self.dias_con_datos(desde, self.fin) - 1) / 30.4)
        total = -sum(a.importe for a in self.flujos(desde, self.fin, True)
                     if self.tipo(a.cat) == "gasto" and (self.esencial(a.cat) or not solo_esencial))
        return max(0, round(total / n))

    def plan(self):
        ingreso = self.ingreso_mensual
        filas = []
        for c in self.compromisos:
            if c["estado"] != "activo":
                continue
            anual = round(c["importe"] * 12 / c["meses"])
            filas.append({**c, "proxima": self._proxima(c).isoformat(), "anual": anual, "mensual": round(anual / 12)})
        filas.sort(key=lambda c: c["proxima"])
        lejanos = [c for c in filas if c["meses"] > 1]

        saldos = self.balance(max(self.fin, self.inicio))["partidas"]
        fondo = {r: sum(p["valor"] for p in saldos if p["rol"] == r) for r in ("emergencia", "anual")}
        fondo_en = {r: [p["nombre"] for p in saldos if p["rol"] == r] for r in ("emergencia", "anual")}

        # Pagos de los próximos 12 meses y cuota que los cubre todos a tiempo
        pagos = []
        for c in lejanos:
            f = dia(c["proxima"])
            while f <= sumar_meses(self.hoy, 12):
                pagos.append((f, c["importe"], c["nombre"]))
                f = sumar_meses(f, c["meses"])
        pagos.sort()
        regular = -(-sum(c["anual"] for c in lejanos) // 12)
        cuota, acumulado, falta_ya = regular, 0, 0
        ahora = self.hoy.year * 12 + self.hoy.month
        for f, importe, _ in pagos:
            acumulado += importe
            aportes = f.year * 12 + f.month - ahora      # un ingreso al empezar cada mes
            if aportes <= 0:
                falta_ya = max(falta_ya, acumulado - fondo["anual"])
            else:
                cuota = max(cuota, -(-(acumulado - fondo["anual"] - max(0, falta_ya)) // aportes))
        saldo, proyeccion = fondo["anual"] + falta_ya, []
        for i in range(13):
            m = mes(sumar_meses(self.hoy.replace(day=1), i))
            if i:
                saldo += cuota
            suyos = [(imp, nom) for f, imp, nom in pagos if mes(f) == m]
            saldo -= sum(x for x, _ in suyos)
            proyeccion.append({"mes": m, "saldo": saldo, "pagos": [{"nombre": n, "importe": x} for x, n in suyos]})

        recurrentes = [r for r in self.recurrentes() if r["activo"]]
        mensuales = sum(r["importe"] for r in recurrentes) + sum(c["importe"] for c in filas if c["meses"] == 1)
        esencial, total = self.gasto_mensual(True), self.gasto_mensual(False)
        base = esencial if self.aj["base_emergencia"] == "esencial" else total
        meta = base * self.aj["meses_emergencia"]
        falta = max(0, meta - fondo["emergencia"])
        aporte = self.aj["aporte_emergencia"]
        return {
            "ingreso_mensual": ingreso, "compromisos": filas, "sugerencias": self._sugerencias(),
            "recurrentes": recurrentes, "cuota": cuota, "cuota_regular": regular, "falta_ya": falta_ya,
            "proyeccion": proyeccion, "fondo_anual": fondo["anual"], "fondo_anual_en": fondo_en["anual"],
            "emergencia": {"actual": fondo["emergencia"], "en": fondo_en["emergencia"], "meta": meta, "falta": falta,
                           "meses_meta": self.aj["meses_emergencia"], "base": base,
                           "base_tipo": self.aj["base_emergencia"], "esencial": esencial, "total": total,
                           "meses_cubiertos": fondo["emergencia"] / base if base else None,
                           "aporte": aporte, "meses_faltan": -(-falta // aporte) if aporte else None},
            "reparto": {"ingreso": ingreso, "anual": cuota, "mensuales": mensuales, "emergencia": aporte,
                        "inversion": self.aj["aporte_inversion"],
                        "libre": ingreso - cuota - mensuales - aporte - self.aj["aporte_inversion"],
                        "gasto_medio": total},
            "presupuesto": self._presupuesto(),
        }

    def _sugerencias(self):
        """Pagos sueltos que tienen pinta de ser anuales."""
        conocidos = {c["clave"] for c in self.compromisos}
        grupos = defaultdict(list)
        for m in self.movs:
            if m["cat"] in ("veh.seguro", "veh.impuestos", "imp.tasas", "sal.medico") and m["importe"] <= -3000 \
                    and "amende" not in m["clave"] and "multa" not in m["clave"]:
                grupos[m["clave"]].append(m)
        out = []
        for clave, ms in grupos.items():
            if clave in conocidos or len(ms) > 2 or ms[-1]["dia"] < sumar_meses(self.fin, -14):
                continue
            m = ms[-1]
            out.append({"clave": clave, "nombre": m["nombre"], "importe": -m["importe"], "cat": m["cat"],
                        "fecha": m["fecha"], "proxima": sumar_meses(m["dia"], 12).isoformat()})
        return out

    def _presupuesto(self):
        """Gasto del mes en curso frente al límite y a la media de meses anteriores."""
        if self.vacio:
            return {"mes": mes(self.hoy), "filas": []}
        actual = mes(self.fin)
        ini = dt.date(self.fin.year, self.fin.month, 1)
        previo = max(self.inicio, sumar_meses(ini, -6))
        n = len(meses_entre(previo, ini - DIA)) if previo < ini else 0
        ahora, antes = defaultdict(int), defaultdict(int)
        for a in self.flujos(previo, self.fin):
            if self.tipo(a.cat) == "gasto":
                (ahora if a.fecha >= ini else antes)[self.grupo(a.cat)] -= a.importe
        filas = [{"id": g, "nombre": self.cats[g]["nombre"], "gastado": ahora[g],
                  "media": round(antes[g] / n) if n else None, "limite": self.presupuestos.get(g)}
                 for g in self.cats if self.cats[g]["tipo"] == "gasto" and not self.cats[g]["padre"]
                 and (ahora[g] or antes[g] or g in self.presupuestos)]
        filas.sort(key=lambda f: -(f["media"] or f["gastado"]))
        return {"mes": actual, "filas": filas, "dia": self.fin.day, "dias": fin_mes(actual).day}

    # ------------------------------------------------------------ bienes

    def ficha_bien(self, b):
        v = self.valor_bien(b, self.hoy)
        serie = []
        if b["tipo"] in ("coche", "moto", "otro") and v is not None:
            # Un punto por año contando desde hoy, para que «hoy» sea siempre un punto exacto
            origen = min(self.hoy, dia(b["fecha"]) if b["fecha"] else b["valores"][0][0])
            fechas = [f for f in (sumar_meses(self.hoy, 12 * k) for k in range(-40, 6)) if f > origen + 90 * DIA or f >= self.hoy]
            for f in ([origen] if origen < self.hoy else []) + fechas:
                serie.append({"fecha": f.isoformat(), "valor": self.valor_bien(b, f), "futuro": f > self.hoy,
                              "marca": "Hoy" if f == self.hoy else "Compra" if f == origen and b["fecha"] else str(f.year)})
        estimado = None
        if b["matriculacion"] and b["precio"]:
            edad = max(0, self.hoy.year - b["matriculacion"])
            estimado = {"anios": edad, "porcentaje": TABLA_BOE[min(edad, 12)]}
        en_un_anio = self.valor_bien(b, sumar_meses(self.hoy, 12))
        return {**{k: b[k] for k in ("id", "nombre", "tipo", "fecha", "precio", "matriculacion", "depreciacion", "cat",
                                     "rol", "nota", "baja")},
                "valor": v, "serie": serie, "boe": estimado, "pierde": (v - en_un_anio) if v and en_un_anio is not None else 0,
                "valoraciones": [{"id": i, "fecha": d.isoformat(), "valor": x} for d, x, i in b["valores"]]}

    def coste_vehiculos(self):
        """Lo que cuestan de verdad en los últimos 12 meses: gastos más pérdida de valor."""
        if self.vacio:
            return None
        desde = max(self.inicio, sumar_meses(self.fin, -12) + DIA)
        meses = max(1.0, (self.fin - desde).days / 30.4)
        por = defaultdict(int)
        for a in self.flujos(desde, self.fin):
            if self.grupo(a.cat) == "veh":
                por[a.cat] -= a.importe
        dep = -sum(self._depreciacion(meses_entre(desde, self.fin), desde, self.fin))
        filas = [{"nombre": self.cats[c]["nombre"], "valor": v} for c, v in por.items() if v]
        if dep:
            filas.append({"nombre": "Pérdida de valor", "valor": dep})
        total = sum(f["valor"] for f in filas)
        return {"filas": sorted(filas, key=lambda f: -f["valor"]), "total": total, "mensual": round(total / meses),
                "desde": desde.isoformat(), "hasta": self.fin.isoformat()}

    def concentracion(self, partidas):
        """Qué parte de tu dinero depende de una sola cuenta y, si se sabe, de un solo activo."""
        financiero = sum(p["valor"] for p in partidas if p["grupo"] in ("efectivo", "reservas", "inversiones"))
        mayor = max((p for p in partidas if p["grupo"] == "inversiones"), key=lambda p: p["valor"], default=None)
        if not mayor or financiero <= 0 or mayor["valor"] <= 0:
            return None
        coste = defaultdict(int)
        for o in self.ops:
            if o["producto"] == mayor["id"] and o["lado"] in ("compra", "venta"):
                coste[o["simbolo"]] += o["importe"] if o["lado"] == "compra" else -o["importe"]
        vivos = {s: c for s, c in coste.items() if c > 0}
        simbolo = max(vivos, key=vivos.get, default=None)
        if simbolo and vivos[simbolo] < 0.8 * sum(vivos.values()):
            simbolo = None
        return {"nombre": mayor["nombre"], "parte": mayor["valor"] / financiero, "simbolo": simbolo}

    # ----------------------------------------------------------- resumen

    def resumen(self, desde, hasta):
        r = self.resultados(desde, hasta)
        b = self.balance(hasta)
        ini = self.balance(desde - DIA)
        plan = self.plan()
        ingresos, gastos = sum(r["total_ingresos"]), -sum(r["total_gastos"])
        pend = [m for m in self.movs if m["cat"] == "pen.entrada" and desde <= m["dia"] <= hasta]
        cobros = [c for c in plan["compromisos"] if c["meses"] > 1][:3]
        g = self.gastos(desde, hasta)
        return {
            "balance": b, "inicial": ini["patrimonio"], "evolucion": self.evolucion(desde, hasta), "meses": r["meses"],
            "ingresos_mes": r["total_ingresos"], "gastos_mes": [-x for x in r["total_gastos"]],
            "ingresos": ingresos, "gastos": gastos, "ahorro": ingresos - gastos,
            "entradas_pendientes": {"n": len(pend), "importe": sum(m["importe"] for m in pend)},
            "colchon": plan["emergencia"], "categorias": g["categorias"][:6], "total_gastos": g["total"],
            "revision": g["revision"][:4], "proximos": cobros, "cuota": plan["cuota"],
            "concentracion": self.concentracion(b["partidas"]),
        }
