import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.ejemplo import Ejemplo, anual
from tests.test_yosa import HOY, cargar, fila
from yosa import VERSION, bd, cierre, copias, finanzas, prevision, servidor
from yosa.clasificar import poner_al_dia
from yosa.importar import importar
from yosa.renta import renta

YO = "ANA GARCIA PEREZ"


def subir(con, x):
    return importar(con, x.csv(), x.nombre)


class Temporal(unittest.TestCase):
    """Con carpetas de datos y copias propias de cada prueba."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for donde, ruta in ((copias, "copias"), (bd, "datos")):
            p = mock.patch.object(donde, "CARPETA", Path(self.tmp.name) / ruta)
            p.start()
            self.addCleanup(p.stop)


class BorrarYVolverASubir(Temporal):
    """Borrar para subir el mismo extracto no puede hacerte perder lo que ya habías decidido."""

    def setUp(self):
        super().setUp()
        self.con = cargar(anual())
        self.api = servidor.Api(self.con)
        self.api.post_importar(json.dumps({
            "formato": "yosa-config", "reglas": [{"clave": "bar nou", "cat": "com.fuera", "confianza": 0.7}],
            "compromisos": [{"nombre": "Seguro", "importe": 40000, "meses": 12, "cat": "veh.seguro", "clave": "linea directa"}],
            "bienes": [{"nombre": "Moto", "tipo": "moto", "fecha": "2024-01-01", "precio": 500000}]}).encode(), "configuracion-inicial.json")
        m = lambda t: fila(self.con, t)["id"]
        self.api.post_movimiento({"ids": [fila(self.con, "Money added via BIZUM", 1)["id"]], "cat": "ing.familia", "nota": "cumpleaños"})
        self.api.post_movimiento({"ids": [m("Money added via BIZUM")], "enlace": m("Taller Ruedas SL")})
        self.api.post_movimiento({"ids": [m("Zumbidos Raros 33")], "cat": "cpr.hogar", "siempre": True})
        self.api.post_movimiento({"ids": [m("Mercadona")], "partes": [{"cat": "com.super", "importe": -4000}, {"cat": "cpr.hogar", "importe": -520}]})
        self.api.post_movimiento({"ids": [m("Decathlon")], "etiqueta": "Regalo"})
        self.antes = self.foto()

    def foto(self):
        return [tuple(r) for r in self.con.execute(
            "SELECT id, cat, origen, revisar, nota, etiqueta, enlace, partes FROM movimientos ORDER BY fecha, orden")]

    def test_vaciar_conserva_todo_lo_que_has_ensenado(self):
        patrimonio = finanzas.Libro(self.con, HOY).balance(HOY)
        self.api.post_vaciar({})
        self.assertEqual(self.foto(), [])
        e = self.api.get_estado({})
        self.assertTrue(e["vacio"])
        subir(self.con, anual())
        self.assertEqual(self.foto(), self.antes)
        self.assertEqual(finanzas.Libro(self.con, HOY).balance(HOY), patrimonio)
        self.assertEqual([c["nombre"] for c in self.api.get_plan({})["compromisos"]], ["Seguro"])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM memoria").fetchone()[0], 0)

    def test_vaciar_y_subir_un_extracto_de_otras_fechas_o_por_partes(self):
        self.api.post_vaciar({})
        # El mismo dinero en dos extractos: la primera mitad y luego el año entero
        x = Ejemplo("2026-01-01", "2026-01-31", saldo=50000, fondo=300000).mov("2026-01-05", "Mercadona", -4520)
        subir(self.con, x)
        self.assertIsNotNone(fila(self.con, "Mercadona")["partes"])
        subir(self.con, anual())
        self.assertEqual(self.foto(), self.antes)

    def test_volver_a_subir_encima_sin_borrar_tampoco_pierde_nada(self):
        r = subir(self.con, anual())
        self.assertEqual(r["nuevos"], 0)
        self.assertEqual(self.foto(), self.antes)

    def test_si_lo_borras_todo_te_ofrece_recuperar_lo_que_ensenaste(self):
        self.api.post_borrar_todo({"confirmo": "BORRAR"})
        x = anual()
        r = self.api.post_importar(x.csv(), x.nombre)
        self.assertGreaterEqual(r["olvidado"]["decisiones"], 4)
        self.assertNotEqual(self.foto(), self.antes)
        self.api.post_copia_aprender({"archivo": r["olvidado"]["archivo"]})
        self.assertEqual(self.foto(), self.antes)
        self.assertEqual([b["nombre"] for b in self.api.get_patrimonio({})["bienes"]], ["Moto"])
        self.assertEqual([c["nombre"] for c in self.api.get_plan({})["compromisos"]], ["Seguro"])
        self.assertIsNone(copias.olvidado(self.con))

    def test_recuperar_sirve_aunque_el_extracto_llegue_despues(self):
        copias.hacer(self.con)
        self.api.post_borrar_todo({"confirmo": "BORRAR"})
        self.api.post_copia_aprender({"archivo": copias.lista(self.con)[0]["archivo"]})
        subir(self.con, anual())
        self.assertEqual(self.foto(), self.antes)

    def test_un_movimiento_que_desaparece_y_vuelve(self):
        corto = Ejemplo("2026-09-01", "2026-09-30", saldo=0)      # septiembre sin el Zumbidos
        corto.mov("2026-09-02", "Mercadona", -100)
        con = cargar(anual())
        servidor.Api(con).post_movimiento({"ids": [fila(con, "Zumbidos Raros 33")["id"]], "cat": "cpr.hogar", "nota": "hola"})
        subir(con, corto)
        subir(con, anual())
        self.assertEqual((fila(con, "Zumbidos Raros 33")["cat"], fila(con, "Zumbidos Raros 33")["nota"]), ("cpr.hogar", "hola"))


class DiasSinCubrir(unittest.TestCase):
    def setUp(self):
        a = Ejemplo("2026-10-01", "2026-12-28", titular=YO)
        for m in (10, 11, 12):
            a.mov(f"2026-{m}-05", "Mercadona", -20000)
        b = Ejemplo("2027-01-05", "2027-01-31", saldo=150000).mov("2027-01-10", "Mercadona", -10000)
        self.con = cargar(a, b)
        self.L = finanzas.Libro(self.con, dt.date(2027, 1, 31))

    def test_el_cierre_lo_dice_lo_primero(self):
        c = cierre.cierre(self.L, "2027-01")
        self.assertEqual(c["huecos"], [["2027-01-01", "2027-01-04"]])
        self.assertIn("Faltan los movimientos del 1 al 4 de enero", c["conclusiones"][0])
        self.assertNotIn("No consta ningún ingreso en enero", " ".join(c["conclusiones"]))
        self.assertNotIn("menos", " ".join(c["conclusiones"]), "sin todos los días no se compara")
        self.assertEqual([p["nombre"] for p in c["puente"]["pasos"]], ["Gastos", "Días sin extracto"])
        self.assertEqual(cierre.cierre(self.L, "2026-11")["huecos"], [])

    def test_un_mes_incompleto_no_baja_lo_normal(self):
        importar(self.con, *(lambda x: (x.csv(), x.nombre))(Ejemplo("2027-02-01", "2027-02-28", saldo=140000).mov("2027-02-10", "Mercadona", -20000)))
        c = cierre.cierre(finanzas.Libro(self.con, dt.date(2027, 2, 28)), "2027-02")
        self.assertEqual(c["comparados"], ["2026-10", "2026-11"])      # ni diciembre ni enero están enteros
        self.assertEqual((c["gastos"], c["gastos_media"], c["gastos_anterior"], c["dias"]["anterior"]), (20000, 20000, None, []))
        self.assertIn("prácticamente lo mismo que la media de dos meses anteriores", " ".join(c["conclusiones"]))

    def test_el_flujo_de_caja_cuadra(self):
        c = self.L.caja(dt.date(2026, 12, 1), dt.date(2027, 1, 31))
        self.assertEqual(c["inicial"] + sum(s["total"] for s in c["secciones"]), c["final"])

    def test_la_prevision_no_cuenta_los_dias_sin_datos(self):
        self.assertEqual(self.L.dias_con_datos(self.L.inicio, self.L.fin), 123 - 7)
        self.assertEqual(prevision.prevision(self.L)["huecos"], [["2026-12-29", "2027-01-04"]])

    def test_no_te_pide_cerrar_un_mes_incompleto(self):
        e = servidor.Api(self.con).get_estado({})
        self.assertEqual(e["sin_cerrar"], ["2026-10", "2026-11"])
        self.assertEqual(e["siguiente"], "2027-01-01")

    def test_tramo(self):
        t = lambda a, b: finanzas.tramo(dt.date.fromisoformat(a), dt.date.fromisoformat(b))
        self.assertEqual(t("2026-12-29", "2027-01-04"), "del 29 de diciembre al 4 de enero")
        self.assertEqual(t("2027-01-04", "2027-01-04"), "el 4 de enero")


class UnAnioFrenteAOtro(unittest.TestCase):
    def setUp(self):
        a, b = Ejemplo("2026-01-01", "2026-12-31", saldo=10**7), Ejemplo("2027-01-01", "2027-03-15", saldo=10**7)
        for m in range(1, 13):
            a.mov(f"2026-{m:02d}-10", "Mercadona", -1000 * m)
        a.mov("2026-12-24", "Payment from ACME SPAIN S.L.U.", 180000, "Top up")
        for m in (1, 2, 3):
            b.mov(f"2027-{m:02d}-10", "Mercadona", -5000).mov(f"2027-{m:02d}-12", "Decathlon", -700)
        b.mov("2027-03-14", "Mercadona", -1)
        self.con = cargar(a, b)
        self.api = servidor.Api(self.con)

    def test_compara_con_los_mismos_dias_del_anterior(self):
        g = self.api.get_gastos({"desde": "2027-01-01", "hasta": "2027-12-31", "anual": "1"})
        c = g["comparado"]
        self.assertEqual((c["desde"], c["hasta"]), ("2026-01-01", "2026-03-15"))
        self.assertEqual((c["ahora"]["gastos"], c["antes"]["gastos"]), ([5700, 5700, 5701], [1000, 2000, 3000]))
        self.assertEqual({x["id"]: (x["ahora"], x["antes"]) for x in c["grupos"]}, {"com": (15001, 6000), "dep": (2100, 0)})
        self.assertEqual(g["previo"], 6000)

    def test_sin_anio_anterior(self):
        g = self.api.get_gastos({"desde": "2026-01-01", "hasta": "2026-12-31", "anual": "1"})
        self.assertIsNone(g["comparado"])
        self.assertIsNone(g["previo"])

    def test_el_cierre_recuerda_el_mismo_mes(self):
        c = cierre.cierre(finanzas.Libro(self.con, dt.date(2027, 3, 15)), "2027-02")
        self.assertEqual(c["hace_un_anio"], {"ingresos": 0, "gastos": 2000})
        self.assertTrue(any("Hace un año, en febrero, gastaste 20,00 €: 37,00 € menos que ahora" in t for t in c["conclusiones"]), c["conclusiones"])


def venta(x, dia, compra, simbolo, vende, costo, comision=0):
    d = lambda f: dt.date.fromisoformat(f).strftime("%d.%m.%y")
    e = lambda c: f"€{c / 100:,.2f}"
    x.ventas.append([d(dia), d(compra), simbolo, "1 year", "0.01", "+ €1.00", "- €1.00", "+ " + e(vende), "- " + e(costo), "€0", e(comision)])
    return x


class Renta(unittest.TestCase):
    def libro(self, *xs):
        con = cargar(*xs)
        return finanzas.Libro(con, xs[-1].hasta)

    def test_perdida_que_se_guarda_cuatro_anios(self):
        x = Ejemplo("2026-01-01", "2026-12-31")
        venta(venta(x, "2026-02-10", "2025-12-15", "BTC", 10000, 15000, 50), "2026-03-10", "2025-12-16", "ETH", 9000, 8000)
        x.intereses.append(["Jan 12, 2026", "Interest earned - Flexible Cash Funds", "€8.00", "€0.00", "€0.00", "€0.10", "€7.90"])
        r = renta(self.libro(x), 2026)
        self.assertEqual((r["ganancias"], r["rendimientos"]), (-4050, 800))
        self.assertEqual([(g["simbolo"], g["resultado"]) for g in r["activos"]], [("BTC", -5050), ("ETH", 1000)])
        # Se resta hasta el 25 % de los 8 € de intereses; el resto se guarda
        self.assertEqual(r["guardas"], [{"anio": 2026, "importe": 3850, "hasta": 2030}])
        self.assertEqual(r["tributa"], 600)
        self.assertEqual((r["por_mes"][1], r["por_mes"][2], r["avisos"]), (-5050, 1000, []))

    def test_se_resta_de_las_ganancias_de_despues(self):
        a = venta(Ejemplo("2026-01-01", "2026-12-31"), "2026-02-10", "2025-12-15", "BTC", 10000, 15000)
        b = venta(Ejemplo("2027-01-01", "2027-12-31"), "2027-02-10", "2026-12-15", "BTC", 18000, 15000)
        c = Ejemplo("2028-01-01", "2028-12-31")
        L = self.libro(a, b, c)
        r = renta(L, 2027)
        self.assertEqual((r["ganancias"], r["tributa"], r["traias"]), (3000, 0, [{"anio": 2026, "importe": 5000}]))
        self.assertEqual(r["guardas"], [{"anio": 2026, "importe": 2000, "hasta": 2030}])
        self.assertEqual(renta(L, 2028)["guardas"], [{"anio": 2026, "importe": 2000, "hasta": 2030}])

    def test_caduca_a_los_cuatro_anios(self):
        xs = [venta(Ejemplo("2026-01-01", "2026-12-31"), "2026-02-10", "2025-12-15", "BTC", 10000, 15000)]
        xs += [Ejemplo(f"{a}-01-01", f"{a}-12-31") for a in range(2027, 2031)]
        xs.append(venta(Ejemplo("2031-01-01", "2031-12-31"), "2031-02-10", "2030-12-15", "BTC", 18000, 15000))
        L = self.libro(*xs)
        self.assertEqual(renta(L, 2030)["guardas"][0]["hasta"], 2030)
        self.assertEqual((renta(L, 2031)["tributa"], renta(L, 2031)["traias"]), (3000, []))

    def test_avisos(self):
        x = Ejemplo("2026-01-01", "2026-12-28")
        venta(venta(x, "2026-02-10", "2025-12-20", "BTC", 1, 2), "2026-03-10", "2025-12-15", "BTC", 1, 2)
        self.assertEqual([a["id"] for a in renta(self.libro(x), 2026)["avisos"]], ["incompleto", "orden"])

    def test_intereses_de_myinvestor(self):
        from tests.test_myinvestor import cuenta
        con = cargar(Ejemplo("2027-01-01", "2027-12-31"))
        importar(con, cuenta(("2027-10-04", "Liq. intereses septiembre", 1470), ("2027-10-07", "Ret. IRPF intereses septiembre", -279)), "m.csv")
        r = renta(finanzas.Libro(con, dt.date(2027, 12, 31)), 2027)
        self.assertEqual((r["rendimientos"], r["retenciones"], r["cobros"][0]["nombre"]), (1470, 279, "Intereses de MyInvestor"))


class ActualizarDesde11(Temporal):
    def test_saca_los_datos_de_la_renta_del_extracto_guardado(self):
        con = bd.abrir(":memory:")
        api, x = servidor.Api(con), anual()
        api.post_importar(x.csv(), x.nombre)
        bien = [tuple(r)[1:] for r in con.execute("SELECT * FROM fiscal")]
        self.assertTrue(bien)
        con.execute("DELETE FROM fiscal")
        bd.guardar_ajuste(con, "version", "1.1.0")
        poner_al_dia(con, VERSION)
        self.assertEqual([tuple(r)[1:] for r in con.execute("SELECT * FROM fiscal")], bien)


class Objetivos(unittest.TestCase):
    def setUp(self):
        self.con = cargar(anual())
        self.api = servidor.Api(self.con)
        self.L = lambda: finanzas.Libro(self.con, HOY)

    def test_el_dinero_ni_aparece_ni_desaparece(self):
        self.api.post_objetivo({"nombre": "Moto", "importe": 300000, "fecha": "2027-06-01", "ahorrado": 5000, "gastar": False})
        p = prevision.prevision(self.L())
        s, ps = p["supuestos"], p["tuyo"]["puntos"]
        sale = round(s["gasto"] * 3 / 31) + 12 * s["gasto"]
        self.assertEqual(ps[0]["patrimonio"], self.L().balance(HOY)["patrimonio"])
        self.assertEqual(ps[-1]["patrimonio"], ps[0]["patrimonio"] + 12 * s["sueldo"] - sale)
        for x in ps:
            self.assertEqual(x["patrimonio"], sum(x[k] for k in ("cuenta", "emergencia", "anual", "ahorro", "inversiones", "vehiculos", "deudas", "objetivos")))

    def test_si_se_gasta_sale_del_patrimonio_en_su_fecha(self):
        libre = prevision.prevision(self.L())["tuyo"]["puntos"][-1]["patrimonio"]
        self.api.post_objetivo({"nombre": "Viaje", "importe": 60000, "fecha": "2027-08-15", "gastar": True})
        ps = prevision.prevision(self.L())["tuyo"]["puntos"]
        self.assertEqual(ps[-1]["patrimonio"], libre - 60000)
        self.assertEqual([x["mes"] for x in ps if any(g["nombre"] == "Viaje" for g in x["pagos"])], ["2027-08"])

    def test_dice_si_llegas(self):
        self.api.post_objetivo({"nombre": "Fácil", "importe": 50000, "fecha": "2027-12-01"})
        self.api.post_objetivo({"nombre": "Imposible", "importe": 10**7, "fecha": "2027-03-01"})
        r = {o["nombre"]: o for o in self.api.get_objetivos({})["objetivos"]}
        self.assertFalse(r["Imposible"]["a_tiempo"])
        self.assertLess(r["Imposible"]["tendra"], 10**7)
        self.assertEqual((r["Imposible"]["meses"], r["Imposible"]["al_mes"]), (3, 3333334))
        # El que vence antes se lleva todo: no se promete el mismo dinero a los dos
        self.assertFalse(r["Fácil"]["a_tiempo"])
        self.api.post_objetivo_fin({"id": r["Imposible"]["id"], "borrar": True})
        (o,) = self.api.get_objetivos({})["objetivos"]
        self.assertTrue(o["a_tiempo"])

    def test_primero_el_fondo_de_emergencia_o_los_objetivos(self):
        self.api.post_ajustes({"meses_emergencia": 24})
        self.api.post_cuenta({"id": "fondo", "rol": "ahorro"})
        self.api.post_objetivo({"nombre": "Viaje", "importe": 60000, "fecha": "2027-06-01"})
        tarde = self.api.get_objetivos({})["objetivos"][0]["llega"]
        self.api.post_ajustes({"objetivos_antes": True})
        pronto = self.api.get_objetivos({})["objetivos"][0]["llega"]
        self.assertLess(pronto, tarde or "9999")

    def test_dinero_que_ya_esta_en_una_cuenta(self):
        self.api.post_objetivo({"nombre": "Coche", "importe": 400000, "fecha": "2028-01-01", "partida": "fondo"})
        (o,) = self.api.get_objetivos({})["objetivos"]
        self.assertEqual((o["ahorrado"], o["donde"]), (250100, "Fondo monetario"))
        ps = prevision.prevision(self.L())["tuyo"]["puntos"]
        self.assertEqual(ps[0]["patrimonio"], self.L().balance(HOY)["patrimonio"])

    def test_fecha_pasada(self):
        with self.assertRaises(servidor.Aviso):
            self.api.post_objetivo({"nombre": "X", "importe": 1, "fecha": "2020-01-01"})


if __name__ == "__main__":
    unittest.main()


class Aclarar(unittest.TestCase):
    """Aclarar tiene que ir rápido, pero sin decidir por ti."""

    def setUp(self):
        x = Ejemplo("2026-01-01", "2026-06-30", saldo=500000)
        for mes in range(1, 6):
            x.mov(f"2026-{mes:02d}-05", "Money added via BIZUM", 30000, "Top up")
        x.mov("2026-05-20", "Money added via BIZUM", 45000, "Top up")
        x.mov("2026-05-21", "Restaurante Raro", -9000).mov("2026-06-01", "Zxqv", -2500).mov("2026-06-10", "Zxqv", -2600)
        self.con = cargar(x)
        self.api = servidor.Api(self.con)

    def entradas(self):
        return self.api.get_revisar({})["entradas"]

    def de(self, importe):
        return [m for m in self.entradas() if m["importe"] == importe]

    def test_junta_los_casos_iguales(self):
        self.assertEqual({len(m["iguales"]) for m in self.de(30000)}, {4})
        self.assertEqual(self.de(45000)[0]["iguales"], [])
        self.assertIn("Restaurante Raro", [g["nombre"] for g in self.de(45000)[0]["cerca"]])
        self.assertEqual(self.api.get_revisar({})["comercios"][0]["veces"], 2)

    def test_un_bizum_anonimo_se_propone_a_partir_de_dos_iguales(self):
        a, b, *_ = self.de(30000)
        self.assertIsNone(a["propuesta"])
        self.api.post_movimiento({"ids": [a["id"]], "cat": "ing.familia"})
        self.assertTrue(all(m["propuesta"] is None for m in self.entradas()))
        self.api.post_movimiento({"ids": [b["id"]], "cat": "ing.familia"})
        self.assertEqual([m["propuesta"] for m in self.de(30000)], [{"cat": "ing.familia", "veces": 2}] * 3)
        self.assertIsNone(self.de(45000)[0]["propuesta"])
        self.assertTrue(all(m["cat"] == "pen.entrada" for m in self.de(30000)), "proponer no es decidir")

    def test_no_propone_si_unas_veces_dijiste_una_cosa_y_otras_otra(self):
        a, b, c, *_ = self.de(30000)
        for m, cat in ((a, "ing.familia"), (b, "ing.familia"), (c, "ing.ventas")):
            self.api.post_movimiento({"ids": [m["id"]], "cat": cat})
        self.assertTrue(all(m["propuesta"] is None for m in self.de(30000)))
