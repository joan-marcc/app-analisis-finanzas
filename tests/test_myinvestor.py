import datetime as dt
import json
import unittest

from tests.ejemplo import Ejemplo
from tests.test_yosa import cargar, fila
from yosa import finanzas, myinvestor, servidor
from yosa.extracto import ExtractoNoValido, NumeroExcel
from yosa.importar import importar

YO = "ANA GARCIA PEREZ"
FIN = dt.date(2027, 3, 31)
FONDO = "ISHARES DEVL WRLD INDX D EUR @"
ISIN = "IE000ZYRH0Q7"


def revolut(*movs, desde="2027-01-01", hasta="2027-03-31", saldo=100000):
    x = Ejemplo(desde, hasta, saldo=saldo, titular=YO)
    for m in movs:
        x.mov(*m)
    return x


def cuenta(*filas):
    """El CSV de movimientos: punto y coma, coma decimal, lo más nuevo primero y sin saldo."""
    t = "Fecha de operación;Fecha de valor;Concepto;Importe;Divisa\n"
    for f, concepto, importe in sorted(filas, key=lambda x: x[0], reverse=True):
        d = dt.date.fromisoformat(f).strftime("%d/%m/%Y")
        t += f"{d};{d};{concepto};{importe / 100:.2f};EUR\n".replace(".", ",")
    return t.encode("cp1252")


def plusvalias(*lotes):
    t = "Fecha fiscal;Inversión;Valor de mercado;Resultado fiscal\n"
    for f, puesto, vale in lotes:
        t += f"{dt.date.fromisoformat(f):%d/%m/%Y};{puesto / 100};{vale / 100};{(vale - puesto) / 100}\n".replace(".", ",")
    return t.encode()


def ordenes(*filas):
    t = "Fecha de la orden;ISIN;Importe estimado;Nº de participaciones;Estado\n"
    for f, isin, importe, n, estado in filas:
        t += f"{dt.date.fromisoformat(f):%d/%m/%Y};{isin};{importe / 100:g} EUR;{str(n).replace('.', ',')};{estado}\n"
    return t.encode()


def subir(con, datos, nombre="movimientos.csv", fecha=dt.date(2027, 3, 31), **k):
    return importar(con, datos, nombre, fecha, **k)


def balance(con, f=FIN):
    b = finanzas.Libro(con, FIN).balance(f)
    return b["patrimonio"], {p["nombre"]: p["valor"] for p in b["partidas"] if p["valor"]}


ENVIO = ("2027-01-25", f"Transfer to {YO}", -30000, "Others")
PLUS = f"Plusvalías y minusvalías fondo {ISIN}.csv"


class Lector(unittest.TestCase):
    def test_numeros_como_los_escribe_cada_archivo(self):
        for t, v in {"1.850,00": 1850, "-62.35": -62.35, "14,7": 14.7, "1325 EUR": 1325, "1.850": 1850, "0,01": 0.01,
                     "−3,5 €": -3.5, "1,234.56": 1234.56, "9,139": 9.139, NumeroExcel("9.139"): 9.139}.items():
            self.assertAlmostEqual(myinvestor.numero(t), v, msg=t)
        self.assertIsNone(myinvestor.numero("hola"))

    def test_conceptos(self):
        casos = {
            ("Compra con tarjeta MERCADONA", -100): ("MERCADONA", "Merchant", None),
            ("Transferencia recibida de ACME SL - Nómina", 100): ("Payment from ACME SL", "Others", None),
            ("Transferencia emitida a LUIS - Alquiler", -100): ("Transfer to LUIS", "Others", None),
            ("Transferencia desde MyInvestor", -100): ("Transferencia desde MyInvestor", "Texto", None),
            ("Bizum recibido de LUIS P.", 100): ("Money added via BIZUM", "Top up", "Payment from LUIS P."),
            ("Bizum enviado a LUIS P.", -100): ("Bizum payment to: LUIS P.", "Others", None),
            ("Septiembre", 100): ("Septiembre", "Texto", None), (FONDO, -100): (FONDO, "Fondo", None),
            ("DEMO GLOBAL SMALL CAP INDEX", -100): ("DEMO GLOBAL SMALL CAP INDEX", "Fondo", None),
            ("Ret. IRPF intereses septiembre", -100): ("Ret. IRPF intereses septiembre", "Retencion", None),
            ("Liq. intereses septiembre", 100): ("Liq. intereses septiembre", "Interes", None),
            ("PERIODO 11/08/2025 11/09/2025", 1): ("PERIODO 11/08/2025 11/09/2025", "Interes", None),
        }
        for (concepto, importe), esperado in casos.items():
            self.assertEqual(myinvestor.traducir(concepto, importe), esperado, concepto)

    def test_operaciones_de_inversis(self):
        celdas = ["10/01/2027", "12/01/2027", "150388401", "FONDOS", "SUSCRIPCION", ISIN, "FONDO DEMO", "10,5", "EUR", "100,00", "1.050,00"]
        fila_ = "<tr>" + "".join(f"<td>{c}</td>" for c in celdas) + "</tr>"
        html = "<html><table><tr><td colspan='2'>Fechas</td><td>Nº Orden</td><td>Transacción</td><td>ISIN</td></tr>" + fila_ + "</table></html>"
        (o,) = myinvestor.leer(html.encode(), "salida.xls").ordenes
        self.assertEqual((o["isin"], o["lado"], o["importe"], o["unidades"], o["nombre"]), (ISIN, "compra", 105000, 10.5, "FONDO DEMO"))

    def test_excel_con_saldo_y_titulos(self):
        import io
        import zipfile
        filas = [["", "TITULAR:", "ANA"], ["", "CUENTA:", "0000001234"], [],
                 ["", "Fecha Operación", "Fecha Valor", "Movimiento", "", "Importe", "Saldo"],
                 ["", "25/01/2027", "25/01/2027", "Ahorro", "", 300, 512.5]]
        xml = "".join(f'<row r="{n}">' + "".join(
            f'<c r="{chr(65 + i)}{n}"><v>{c}</v></c>' if isinstance(c, (int, float)) else
            f'<c r="{chr(65 + i)}{n}" t="inlineStr"><is><t>{c}</t></is></c>' for i, c in enumerate(f) if c != "") + "</row>"
            for n, f in enumerate(filas, 1))
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                       f"<sheetData>{xml}</sheetData></worksheet>")
        con = cargar(revolut(ENVIO))
        r = subir(con, b.getvalue(), "Movimientos.xlsx")
        self.assertTrue(r["con_saldo"])
        self.assertEqual(con.execute("SELECT numero FROM cuentas WHERE id='mi'").fetchone()[0], "1234")
        # Había 212,50 € antes del primer movimiento: ese dinero ya era tuyo
        self.assertEqual(balance(con)[1], {"Cuenta Revolut": 70000, "Cuenta MyInvestor": 51250})


class Traspasos(unittest.TestCase):
    """El mismo dinero no se cuenta dos veces: ni como ingreso, ni como gasto, ni como volumen."""

    def setUp(self):
        self.con = cargar(revolut(("2027-01-05", "Mercadona", -5000), ENVIO))
        self.api = servidor.Api(self.con)

    def test_de_revolut_a_myinvestor(self):
        self.assertEqual(subir(self.con, cuenta(("2027-01-27", "Ahorro enero", 30000)))["traspasos"], 1)
        a, b = fila(self.con, f"Transfer to {YO}"), fila(self.con, "Ahorro enero")
        self.assertEqual((a["cat"], b["cat"], a["revisar"], b["revisar"]), ("tsp.propias", "tsp.propias", 0, 0))
        self.assertEqual((a["pareja"], b["pareja"]), (b["id"], a["id"]))
        L = finanzas.Libro(self.con, FIN)
        d, h = dt.date(2027, 1, 1), FIN
        r = L.resultados(d, h)
        self.assertEqual((sum(r["total_ingresos"]), sum(r["total_gastos"]), sum(r["pendiente"])), (0, -5000, 0))
        self.assertEqual(balance(self.con), (95000, {"Cuenta Revolut": 65000, "Cuenta MyInvestor": 30000}))
        self.assertEqual([p["id"] for p in L.puente(d, h)["pasos"]], ["gastos"])
        c = L.caja(d, h)
        self.assertEqual((c["inicial"], c["final"], [s["id"] for s in c["secciones"]]), (100000, 95000, ["actividad"]))
        m = self.api.get_movimientos({})
        self.assertEqual((m["entra"], m["sale"], m["propio"], len(m["movimientos"])), (0, -5000, 30000, 2))
        self.assertIn("Traspaso a MyInvestor", [x["nombre"] for x in m["movimientos"]])
        self.assertEqual(len(self.api.get_movimientos({"cuenta": "mi"})["movimientos"]), 1)
        self.assertEqual(self.api.get_movimiento({"id": a["id"]})["pareja"]["banco"], "MyInvestor")

    def test_mientras_va_de_camino_sigue_siendo_tuyo(self):
        subir(self.con, cuenta(("2027-02-02", "Ahorro enero", 30000)).replace(b"02/02/2027", b"29/01/2027"))
        for dia in (24, 25, 26, 28, 29, 31):
            self.assertEqual(balance(self.con, dt.date(2027, 1, dia))[0], 95000, dia)
        self.assertEqual(balance(self.con, dt.date(2027, 1, 27))[1]["De camino entre tus bancos"], 30000)

    def test_y_de_vuelta(self):
        x = revolut(ENVIO, ("2027-03-10", f"Payment from {YO}", 12000, "Top up"))
        con = cargar(x)
        subir(con, cuenta(("2027-01-25", "Ahorro", 30000), ("2027-03-09", "Transferencia desde MyInvestor", -12000)))
        self.assertEqual(balance(con), (100000, {"Cuenta Revolut": 82000, "Cuenta MyInvestor": 18000}))
        self.assertEqual(fila(con, f"Payment from {YO}")["cat"], "tsp.propias")

    def test_antes_de_subir_myinvestor_el_dinero_tampoco_falta(self):
        self.assertEqual(balance(self.con)[0], 95000)
        subir(self.con, cuenta(("2027-01-02", "PERIODO 01/12/2026 31/12/2026", 1)))     # aún no cubre el envío
        self.assertEqual(balance(self.con)[0], 95001)
        self.assertEqual(fila(self.con, f"Transfer to {YO}")["revisar"], 0)     # se resolverá solo con el próximo archivo

    def test_la_regla_antigua_no_lo_cuenta_como_inversion_dos_veces(self):
        self.api.post_movimiento({"ids": [fila(self.con, f"Transfer to {YO}")["id"]], "cat": "inv.fondos", "siempre": True})
        subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000), ("2027-01-28", FONDO, -20000)))
        self.assertEqual(balance(self.con)[0], 95000)
        L = finanzas.Libro(self.con, FIN)
        (d,) = L.inversiones(dt.date(2027, 1, 1), FIN)["destinos"]
        self.assertEqual((d["id"], d["aportado"]), ("inv.fondos", 20000))

    def test_no_junta_dinero_de_otras_personas(self):
        con = cargar(revolut(("2027-01-25", "Transfer to LUIS PEREZ", -30000, "Others")))
        subir(con, cuenta(("2027-01-25", "Transferencia recibida de MARTA RUIZ", 30000)))
        self.assertIsNone(fila(con, "Transfer to LUIS PEREZ")["pareja"])
        self.assertEqual(fila(con, "Payment from MARTA RUIZ")["cat"], "pen.entrada")

    def test_dos_envios_iguales_se_emparejan_en_orden(self):
        con = cargar(revolut(ENVIO, ("2027-02-25", f"Transfer to {YO}", -30000, "Others")))
        subir(con, cuenta(("2027-01-26", "Ahorro", 30000), ("2027-02-26", "Ahorro", 30000)))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM movimientos WHERE pareja IS NOT NULL").fetchone()[0], 4)
        self.assertEqual(fila(con, f"Transfer to {YO}")["pareja"], fila(con, "Ahorro")["id"])

    def test_si_dices_que_es_un_gasto_se_respeta(self):
        self.api.post_movimiento({"ids": [fila(self.con, f"Transfer to {YO}")["id"]], "cat": "edu.universidad"})
        subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000)))
        self.assertEqual(fila(self.con, f"Transfer to {YO}")["cat"], "edu.universidad")

    def test_cuenta_de_reserva(self):
        subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000)))
        self.api.post_cuenta({"id": "mi", "rol": "emergencia"})
        L = finanzas.Libro(self.con, FIN)
        self.assertEqual(L.plan()["emergencia"]["actual"], 30000)
        self.assertEqual(fila(self.con, "Ahorro")["cat"], "tsp.emergencia")
        self.assertEqual(L.balance(FIN)["patrimonio"], 95000)

    def test_volver_a_subirlo_no_duplica_y_conserva_lo_tuyo(self):
        datos = cuenta(("2027-01-26", "Ahorro", 30000), ("2027-02-10", "Compra con tarjeta BAR NOU", -900))
        subir(self.con, datos)
        self.api.post_movimiento({"ids": [fila(self.con, "BAR NOU")["id"]], "cat": "oci.salidas", "nota": "cena"})
        r = subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000), ("2027-02-10", "Compra con tarjeta BAR NOU", -900),
                                   ("2027-03-01", "Liq. intereses febrero", 50)))
        self.assertEqual((r["nuevos"], r["movimientos"]), (1, 3))
        self.assertEqual((fila(self.con, "BAR NOU")["cat"], fila(self.con, "BAR NOU")["nota"]), ("oci.salidas", "cena"))
        self.assertEqual(balance(self.con)[0], 95000 - 900 + 50)

    def test_no_cambia_el_periodo_de_tus_datos(self):
        subir(self.con, cuenta(("2026-06-01", "Ahorro viejo", 100), ("2027-04-20", "Ahorro abril", 30000)))
        e = self.api.get_estado({})
        self.assertEqual((e["inicio"], e["fin"], e["huecos"]), ("2027-01-01", "2027-03-31", []))

    def test_saldo_real_escrito_a_mano(self):
        subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000)))
        self.api.post_cuenta({"id": "mi", "saldo": 45000, "fecha": "2027-03-01"})
        self.assertEqual(balance(self.con)[1]["Cuenta MyInvestor"], 45000)

    def test_tu_saldo_manda_sobre_el_del_archivo_el_mismo_dia(self):
        datos = "Fecha;Concepto;Importe;Saldo\n26/01/2027;Recibo gimnasio;-30,00;100,00\n".encode()
        subir(self.con, datos, "extracto.csv", banco="myinvestor")
        self.api.post_cuenta({"id": "mi", "saldo": 25000, "fecha": "2027-01-26"})
        self.assertEqual(self.api.get_patrimonio({})["bancos"][0]["saldo"], 25000)

    def test_nombre_de_los_intereses(self):
        subir(self.con, cuenta(("2027-01-28", "Liq. intereses enero", 42), ("2027-01-28", "Ret. IRPF intereses enero", -8)))
        self.assertEqual({m["nombre"] for m in self.api.get_movimientos({"cuenta": "mi"})["movimientos"]},
                         {"Intereses de MyInvestor", "Retención de los intereses de MyInvestor"})

    def test_sin_saldo_nunca_queda_en_negativo(self):
        subir(self.con, cuenta(("2027-01-10", FONDO, -20000), ("2027-01-26", "Ahorro", 30000)))
        self.assertEqual([m["saldo"] for m in self.con.execute("SELECT saldo FROM movimientos WHERE cuenta='mi' ORDER BY fecha")], [0, 30000])

    def test_la_cuenta_que_llevabas_a_mano_se_sustituye(self):
        self.api.post_bien({"nombre": "My Investor", "tipo": "cuenta", "rol": "inversion", "cat": "inv.fondos", "valor": 30000, "fecha_valor": "2027-02-01"})
        r = subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000)))
        self.assertTrue(r["sustituida"])
        self.assertEqual(balance(self.con)[0], 95000)

    def test_otro_banco_se_pregunta(self):
        datos = "Fecha;Concepto;Importe;Saldo\n26/01/2027;Recibo gimnasio;-30,00;100,00\n".encode()
        self.assertEqual(subir(self.con, datos, "extracto.csv")["myinvestor"], "dudoso")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM cuentas WHERE tipo='banco'").fetchone()[0], 0)
        self.assertEqual(subir(self.con, datos, "extracto.csv", banco="myinvestor")["movimientos"], 1)

    def test_primero_revolut(self):
        from yosa import bd
        with self.assertRaisesRegex(ExtractoNoValido, "primero"):
            subir(bd.abrir(":memory:"), cuenta(("2027-01-26", "Ahorro", 30000)))

    def test_a_gemini_no_va_nada_de_myinvestor_que_no_sea_un_comercio(self):
        from yosa import gemini
        subir(self.con, cuenta(("2027-01-26", "Para Marta Ruiz", 30000), ("2027-02-01", "Transferencia emitida a MARTA RUIZ", -100),
                               ("2027-02-02", FONDO, -100), ("2027-02-03", "Compra con tarjeta ZUMBIDOS", -100), ("2027-02-04", "Cosas de Marta", -100)))
        self.assertEqual({x["clave"] for x in gemini.desconocidos(self.con)}, {"zumbidos"})


class Fondos(unittest.TestCase):
    def setUp(self):
        self.con = cargar(revolut(ENVIO))
        self.api = servidor.Api(self.con)
        self.cuenta = cuenta(("2027-01-26", "Ahorro", 30000), ("2027-02-01", FONDO, -20000))

    def fondos(self):
        return self.api.get_inversiones({})["fondos"]

    def test_compra_y_valor(self):
        subir(self.con, self.cuenta)
        self.assertEqual(balance(self.con)[0], 100000)
        self.assertEqual([(f["nombre"], f["valor"], f["puesto"]) for f in self.fondos()], [("ISHARES DEVL WRLD INDX D EUR", 20000, 20000)])
        r = subir(self.con, plusvalias(("2027-02-03", 20000, 21000)), PLUS, dt.date(2027, 3, 1))
        self.assertEqual((r["valor"], r["invertido"]), (21000, 20000))
        (f,) = self.fondos()        # se une solo por fecha e importe, y conserva el nombre
        self.assertEqual((f["id"], f["nombre"], f["valor"], f["puesto"], f["valorado"]), (ISIN, "ISHARES DEVL WRLD INDX D EUR", 21000, 20000, "2027-03-01"))
        self.assertEqual(balance(self.con)[0], 101000)
        p = finanzas.Libro(self.con, FIN).puente(dt.date(2027, 1, 1), FIN)
        self.assertEqual([(s["id"], s["valor"]) for s in p["pasos"]], [("inversion", 1000)])

    def test_da_igual_el_orden_en_que_subes_los_archivos(self):
        subir(self.con, plusvalias(("2027-02-03", 20000, 21000)), PLUS, dt.date(2027, 3, 1))
        self.assertEqual(balance(self.con)[0], 101000)      # los 200 € del fondo salieron de los 300 € enviados
        subir(self.con, self.cuenta)
        self.assertEqual(balance(self.con)[0], 101000)
        self.assertEqual(len(self.fondos()), 1)

    def test_solo_el_archivo_del_fondo_no_duplica_lo_apuntado_como_inversion(self):
        self.api.post_movimiento({"ids": [fila(self.con, f"Transfer to {YO}")["id"]], "cat": "inv.fondos", "siempre": True})
        subir(self.con, plusvalias(("2027-02-03", 20000, 19000)), PLUS)
        self.assertEqual(balance(self.con)[0], 99000)

    def test_despues_de_valorarlo_suma_lo_nuevo(self):
        subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000), ("2027-02-01", FONDO, -20000), ("2027-03-15", FONDO, -5000)))
        subir(self.con, plusvalias(("2027-02-03", 20000, 21000)), PLUS, dt.date(2027, 3, 1))
        self.assertEqual((self.fondos()[0]["valor"], self.fondos()[0]["puesto"]), (26000, 25000))

    def test_compra_pagada_que_el_fondo_aun_no_refleja(self):
        subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000), ("2027-02-01", FONDO, -20000), ("2027-02-27", FONDO, -5000)))
        subir(self.con, plusvalias(("2027-02-03", 20000, 21000)), PLUS, dt.date(2027, 3, 1))
        self.assertEqual((self.fondos()[0]["valor"], self.fondos()[0]["en_curso"]), (26000, 5000))
        self.assertEqual(balance(self.con)[0], 101000)

    def test_reembolso(self):
        subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000), ("2027-02-01", FONDO, -20000), ("2027-03-10", "ISHARES DEVL WRLD INDX D EUR @ REEMBOLSO", 8000)))
        self.assertEqual((self.fondos()[0]["valor"], balance(self.con)[0]), (12000, 100000))

    def test_si_no_sabe_que_son_el_mismo_pregunta_y_no_suma_dos_veces(self):
        subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000), ("2027-02-01", FONDO, -20000)))
        subir(self.con, plusvalias(("2026-05-03", 7000, 9000)), PLUS, dt.date(2027, 3, 1))
        self.assertEqual(self.api.get_estado({})["sin_enlazar"], [ISIN])
        self.assertEqual(balance(self.con)[0], 100000)
        self.api.post_fondo({"id": ISIN, "es": "ishares devl wrld indx d eur"})
        self.assertEqual(self.api.get_estado({})["sin_enlazar"], [])
        self.assertEqual(len(self.fondos()), 1)

    def test_ordenes_ponen_el_isin_y_no_cuentan_las_canceladas(self):
        subir(self.con, self.cuenta)
        r = subir(self.con, ordenes(("2027-01-31", ISIN, 20000, 9.139, "Finalizada"), ("2027-02-10", ISIN, 90000, 40, "Cancelada")), "ordenes.csv")
        self.assertEqual((r["ordenes"], r["fondos"]), (1, 1))
        self.assertEqual([(f["id"], f["valor"]) for f in self.fondos()], [(ISIN, 20000)])

    def test_valor_a_mano_y_fondo_que_ya_no_tienes(self):
        subir(self.con, self.cuenta)
        f = self.fondos()[0]["id"]
        self.api.post_fondo_valor({"id": f, "valor": 20500, "fecha": "2027-03-20"})
        self.assertEqual(balance(self.con)[0], 100500)
        # Al conocerse el ISIN, el valor escrito a mano no se pierde
        subir(self.con, ordenes(("2027-02-01", ISIN, 20000, 9, "Finalizada")), "ordenes.csv")
        self.assertEqual((self.fondos()[0]["id"], self.fondos()[0]["valor"]), (ISIN, 20500))
        self.api.post_fondo({"id": ISIN, "baja": "2027-03-25"})
        self.assertEqual(balance(self.con)[0], 80000)

    def test_el_nombre_del_archivo_hace_falta(self):
        with self.assertRaisesRegex(ExtractoNoValido, "ISIN"):
            subir(self.con, plusvalias(("2027-02-03", 20000, 21000)), "fondo.csv")

    def test_varios_fondos(self):
        otro = "FONDO MSCI EMERGENTES"
        subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000), ("2027-02-01", FONDO, -20000), ("2027-02-01", otro + " @ SUSCRIPCION", -10000)))
        subir(self.con, plusvalias(("2027-02-03", 20000, 21000)), PLUS)
        subir(self.con, plusvalias(("2027-02-03", 10000, 9000)), "Plusvalías y minusvalías fondo LU0000000404 (1).csv")
        self.assertEqual({f["id"]: (f["nombre"], f["valor"]) for f in self.fondos()},
                         {ISIN: ("ISHARES DEVL WRLD INDX D EUR", 21000), "LU0000000404": (otro, 9000)})
        self.assertEqual(balance(self.con)[0], 100000)

    def test_el_patrimonio_solo_cambia_por_lo_que_dicen_los_pasos(self):
        subir(self.con, cuenta(("2027-01-26", "Ahorro", 30000), ("2027-02-01", FONDO, -20000), ("2027-02-28", "Liq. intereses febrero", 100),
                               ("2027-02-28", "Ret. IRPF intereses febrero", -19), ("2027-03-10", FONDO, -5000)))
        subir(self.con, plusvalias(("2027-02-03", 20000, 21000)), PLUS, dt.date(2027, 3, 1))
        L = finanzas.Libro(self.con, FIN)
        for m in (1, 2, 3):
            p = L.puente(dt.date(2027, m, 1), finanzas.fin_mes(f"2027-{m:02d}"))
            self.assertEqual(p["inicial"] + sum(s["valor"] for s in p["pasos"]), p["final"])
            self.assertFalse({s["id"] for s in p["pasos"]} - {"ingresos", "inversion"}, p["pasos"])
            c = L.caja(dt.date(2027, m, 1), finanzas.fin_mes(f"2027-{m:02d}"))
            self.assertEqual(c["inicial"] + sum(s["total"] for s in c["secciones"]), c["final"])
        self.assertEqual(sum(L.resultados(dt.date(2027, 1, 1), FIN)["total_ingresos"]), 81)
        json.dumps([getattr(self.api, "get_" + r)({}) for r in ("estado", "resumen", "estados", "gastos", "inversiones", "plan", "patrimonio",
                                                                "movimientos", "revisar", "calidad", "prevision", "cierre", "informes", "viajes")])


if __name__ == "__main__":
    unittest.main()
