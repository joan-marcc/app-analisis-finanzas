import csv
import datetime as dt
import io
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.ejemplo import Ejemplo, anual
from tests.test_yosa import HOY, cargar, fila
from yosa import VERSION, bd, calidad, cierre, copias, extracto, finanzas, gemini, informes, prevision, servidor, viajes
from yosa.clasificar import clave, nombre, persona, poner_al_dia
from yosa.importar import importar

YO = "ANA GARCIA PEREZ"
ENERO = dt.date(2027, 1, 31)


def enero(saldo=100000):
    return Ejemplo("2027-01-01", "2027-01-31", saldo=saldo, titular=YO)


def patrimonio(con, f=ENERO):
    return finanzas.Libro(con, f).balance(f)["patrimonio"]


class DineroPropio(unittest.TestCase):
    """Lo que te envías a ti mismo no puede desaparecer de tu patrimonio."""

    def test_no_desaparece_y_se_pregunta(self):
        con = cargar(enero().mov("2027-01-10", f"Transfer to {YO}", -30000, "Others"))
        m = fila(con, f"Transfer to {YO}")
        self.assertEqual((m["cat"], m["revisar"]), ("tsp.propias", 1))
        self.assertEqual(patrimonio(con), 100000)
        self.assertEqual(len(servidor.Api(con).get_revisar({})["propias"]), 1)

    def test_con_una_sola_cuenta_fuera_se_propone_esa(self):
        con = cargar(enero().mov("2027-01-10", f"Transfer to {YO}", -30000, "Others"))
        servidor.Api(con).post_bien({"nombre": "MyInvestor", "tipo": "cuenta", "rol": "inversion", "cat": "inv.fondos"})
        m = fila(con, f"Transfer to {YO}")
        self.assertEqual((m["cat"], m["revisar"]), ("inv.fondos", 1))
        self.assertIn("MyInvestor", m["motivo"])
        self.assertEqual(patrimonio(con), 100000)

    def test_se_recuerda_solo_en_ese_sentido(self):
        x = enero().mov("2027-01-10", f"Transfer to {YO}", -30000, "Others").mov("2027-01-12", f"Transfer to {YO}", -10000, "Others")
        con = cargar(x.mov("2027-01-20", f"Payment from {YO}", 5000, "Top up"))
        api = servidor.Api(con)
        api.post_movimiento({"ids": [fila(con, f"Transfer to {YO}")["id"]], "cat": "inv.fondos", "siempre": True})
        otro, vuelta = fila(con, f"Transfer to {YO}", 1), fila(con, f"Payment from {YO}")
        self.assertEqual((otro["cat"], otro["revisar"]), ("inv.fondos", 0))
        self.assertNotEqual(vuelta["cat"], "inv.fondos")
        self.assertEqual(vuelta["revisar"], 1)      # puede volver de la inversión: se pregunta
        api.post_movimiento({"ids": [vuelta["id"]], "cat": "inv.fondos"})
        self.assertEqual(patrimonio(con), 100000)

    def test_lo_que_ya_estaba_fuera_no_deja_el_saldo_en_negativo(self):
        x = enero().mov("2027-01-05", f"Payment from {YO}", 60000, "Top up").mov("2027-01-10", f"Transfer to {YO}", -30000, "Others")
        self.assertEqual(patrimonio(cargar(x)), 160000)

    def test_dos_cuentas_con_la_misma_categoria_no_cuentan_doble(self):
        con = cargar(enero().mov("2027-01-10", "Transfer to MyInvestor", -30000, "Others"))
        for n in ("MyInvestor", "Indexa"):
            servidor.Api(con).post_bien({"nombre": n, "tipo": "cuenta", "rol": "inversion", "cat": "inv.fondos"})
        self.assertEqual(patrimonio(con), 100000)

    def test_el_puente_sigue_cuadrando(self):
        x = Ejemplo("2026-01-01", "2026-04-30", titular=YO).mov("2026-01-10", f"Transfer to {YO}", -30000, "Others")
        x.mov("2026-02-10", f"Payment from {YO}", 45000, "Top up").mov("2026-03-10", f"Transfer to {YO}", -20000, "Others")
        L = finanzas.Libro(cargar(x), dt.date(2026, 4, 30))
        for m in range(1, 5):
            p = L.puente(dt.date(2026, m, 1), finanzas.fin_mes(f"2026-{m:02d}"))
            self.assertEqual(p["inicial"] + sum(s["valor"] for s in p["pasos"]), p["final"])
            self.assertEqual([s["valor"] for s in p["pasos"]], [15000] if m == 2 else [])

    def test_bolsillo_se_reconoce_por_su_propio_extracto(self):
        for texto in ("To pocket", "Savings deposit", "To EUR Viajes"):
            x = enero().mov("2027-01-10", texto, -3400, "Others").bolsillo("2027-01-10", "Pocket deposit", 3400)
            con = cargar(x)
            m = fila(con, texto)
            self.assertEqual((m["contra"], m["cat"], m["revisar"]), ("bolsillo:viajes", "tsp.ahorro", 0), texto)
            self.assertEqual(patrimonio(con), 100000)


class Recordar(unittest.TestCase):
    def test_un_comercio_con_una_sola_compra(self):
        con = cargar(enero().mov("2027-01-10", "Zumbidos Raros 33", -1234))
        api = servidor.Api(con)
        m = fila(con, "Zumbidos Raros 33")
        self.assertTrue(api.get_movimiento({"id": m["id"]})["comercio"])
        api.post_movimiento({"ids": [m["id"]], "cat": "oci.salidas", "siempre": True})
        x = Ejemplo("2027-02-01", "2027-02-28", saldo=98766, titular=YO).mov("2027-02-03", "Zumbidos Raros 33", -900)
        importar(con, x.csv(), x.nombre)
        self.assertEqual((fila(con, "Zumbidos Raros 33", 1)["cat"], fila(con, "Zumbidos Raros 33", 1)["revisar"]), ("oci.salidas", 0))

    def test_varios_a_la_vez_y_deshacer(self):
        con = cargar(enero().mov("2027-01-10", "Zumbidos Raros 33", -1234).mov("2027-01-11", "Otra Cosa 9", -500))
        api = servidor.Api(con)
        r = api.post_movimiento({"ids": [r["id"] for r in con.execute("SELECT id FROM movimientos").fetchall()], "cat": "cpr.hogar", "siempre": True})
        self.assertEqual({x["clave"] for x in con.execute("SELECT clave FROM reglas")}, {"zumbidos raros 33", "otra cosa 9"})
        api.post_deshacer(r)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM reglas").fetchone()[0], 0)
        self.assertEqual(fila(con, "Otra Cosa 9")["cat"], "sin.gasto")

    def test_una_regla_de_ingreso_no_afecta_a_los_pagos(self):
        x = enero().mov("2027-01-10", "Payment from LUIS PEREZ", 20000, "Top up").mov("2027-01-11", "Transfer to LUIS PEREZ", -7000, "Others")
        con = cargar(x)
        servidor.Api(con).post_movimiento({"ids": [fila(con, "Payment from LUIS PEREZ")["id"]], "cat": "ing.trabajos", "siempre": True})
        self.assertEqual(fila(con, "Transfer to LUIS PEREZ")["cat"], "oci.amigos")

    def test_nombres_que_se_confundian(self):
        from yosa.categorias import categoria_por_nombre as c
        for n, cat in {"Congelats La Sirena": "com.super", "Bon Dia Cafe": "com.fuera", "Club Natacio Sabadell": "dep.cuotas",
                       "Llibreria Universitaria": "edu.cursos", "Bar Club Tennis": "com.fuera", "Dia": "com.super",
                       "EsclatOil": "veh.gasolina", "Esclat": "com.super"}.items():
            self.assertEqual(c(clave(n)), cat, n)


class ExtractoNormal(unittest.TestCase):
    """El «Account statement» solo completa: pone nombre a los Bizum si los trae."""

    def normal(self, con, nombres=None, cabecera=None, decimal="."):
        s = io.StringIO()
        w = csv.writer(s)
        w.writerow(cabecera or "Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance".split(","))
        n = 0
        for m in con.execute("SELECT * FROM movimientos WHERE cuenta='principal' AND conciliado=0 ORDER BY fecha, orden"):
            texto = m["descripcion"]
            if texto == "Money added via BIZUM" and nombres:
                texto, n = nombres[n % len(nombres)], n + 1
            importe, comision = (m["importe"] + m["comision"]) / 100, m["comision"] / 100
            numeros = [f"{x:.2f}".replace(".", decimal) for x in (importe, comision, m["saldo"] / 100)]
            w.writerow(["TRANSFER", "Current", m["fecha"] + " 09:12:00", m["fecha"] + " 09:12:03", texto, numeros[0], numeros[1], "EUR",
                        "COMPLETED", numeros[2]])
        w.writerow(["TRANSFER", "Current", "2026-05-01 10:00:00", "", "Cancelado", "-5.00", "0.00", "EUR", "REVERTED", ""])
        return s.getvalue().encode()

    def test_pone_nombre_a_los_bizum(self):
        con = cargar(anual())
        n, antes = con.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0], patrimonio(con, HOY)
        r = importar(con, self.normal(con, ["Payment from NORA G.", "Bizum de Marc R.", f"Payment from {YO}"]), "account-statement.csv")
        self.assertEqual((r["bizum"], r["identificados"]), (3, 3))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0], n)
        L = finanzas.Libro(con, HOY)
        suyos = [m for m in L.movs if m["descripcion"] == "Money added via BIZUM"]
        self.assertEqual([m["nombre"] for m in suyos], ["Bizum de NORA G.", "Bizum de Marc R.", f"Bizum de {YO}"])
        self.assertEqual(suyos[2]["cat"], "tsp.propias")
        self.assertEqual(L.balance(HOY)["patrimonio"], antes)
        # Ahora sí se puede recordar quién es, y no se pierde al volver a subir el consolidado
        servidor.Api(con).post_movimiento({"ids": [suyos[1]["id"]], "cat": "ing.familia", "siempre": True})
        x = anual()
        importar(con, x.csv(), x.nombre)
        m = [m for m in finanzas.Libro(con, HOY).movs if m["nombre"] == "Bizum de Marc R."]
        self.assertEqual([x["cat"] for x in m], ["ing.familia"])

    def test_en_espanol_con_comas(self):
        con = cargar(anual())
        cab = "Tipo,Producto,Fecha de inicio,Fecha de finalización,Descripción,Importe,Comisión,Divisa,Estado,Saldo".split(",")
        self.assertEqual(importar(con, self.normal(con, ["Pago de NORA G."], cab, ","), "extracto.csv")["identificados"], 3)

    def test_si_no_trae_nombres_lo_dice_y_no_cambia_nada(self):
        con = cargar(anual())
        antes = [tuple(r) for r in con.execute("SELECT * FROM movimientos")]
        r = importar(con, self.normal(con), "account-statement.csv")
        self.assertEqual((r["identificados"], r["bizum"]), (0, 3))
        self.assertEqual([tuple(r) for r in con.execute("SELECT * FROM movimientos")], antes)

    def test_sin_el_consolidado_lo_explica(self):
        datos = self.normal(cargar(anual()))
        with self.assertRaisesRegex(extracto.ExtractoNoValido, "consolidado"):
            importar(bd.abrir(":memory:"), datos, "x.csv")

    def test_quien_envia(self):
        for t, q in {"Payment from ANA G.": "ANA G.", "Bizum: Luis P.": "Luis P.", "Bizum received from: Ana": "Ana",
                     "Money added via BIZUM": "", "Bizum": "", "Top Up": "", None: ""}.items():
            self.assertEqual(persona(t), q, t)
        self.assertEqual(nombre("Money added via BIZUM", None, "Payment from ANA G."), "Bizum de ANA G.")


class SegundaOpinion(unittest.TestCase):
    def setUp(self):
        self.con = cargar(anual())
        bd.guardar_ajuste(self.con, "gemini_clave", "clave")
        self.api, self.preguntas = servidor.Api(self.con), []

    def gemini(self, decide):
        def llamar(ruta, clave_api, cuerpo):
            t = cuerpo["contents"][0]["parts"][0]["text"]
            self.preguntas.append(t)
            filas = [json.loads(x) for x in t.split("Comercios:\n")[1].splitlines()]
            r = [{"n": x["n"], "categoria": decide(x["comercio"]), "confianza": 0.9, "motivo": "m"} for x in filas]
            return {"candidates": [{"content": {"parts": [{"text": json.dumps(r)}]}}]}
        return mock.patch.object(gemini, "_llamar", llamar)

    def test_no_lo_se_no_se_pregunta_en_cada_extracto(self):
        with self.gemini(lambda n: "no_lo_se"):
            self.assertEqual(self.api.post_gemini({})["preguntados"], 1)
            self.assertEqual(self.api.post_gemini({})["preguntados"], 0)
            self.assertEqual(self.api.post_gemini({"otra_vez": True})["preguntados"], 1)

    def test_es_a_ciegas_y_no_cambia_nada(self):
        self.api.post_regla({"clave": "bar nou", "cat": "oci.salidas"})
        antes = [(r["id"], r["cat"]) for r in self.con.execute("SELECT id, cat FROM movimientos")]
        with self.gemini(lambda n: "com.fuera"):
            r = self.api.post_gemini_opinion({})
        self.assertGreater(r["preguntados"], 5)
        self.assertEqual([(r["id"], r["cat"]) for r in self.con.execute("SELECT id, cat FROM movimientos")], antes)
        self.assertNotIn('"categoria"', self.preguntas[0].split("Comercios:\n")[1])
        self.assertNotIn("Así ha clasificado", self.preguntas[0])
        for privado in ("Luis", "GARCIA", "ES0000", "ACME", "Money added"):
            self.assertNotIn(privado, self.preguntas[0])

    def test_aprende_de_lo_que_has_decidido(self):
        self.api.post_regla({"clave": "bar nou", "cat": "oci.salidas"})
        with self.gemini(lambda n: "com.fuera"):
            self.api.post_gemini({})
        self.assertIn('{"comercio": "Bar Nou", "categoria": "oci.salidas"}', self.preguntas[0])

    def test_examen(self):
        with self.gemini(lambda n: "com.fuera" if n in ("Bar Nou", "Mercadona") else "cpr.hogar"):
            self.api.post_gemini_opinion({})
        q = calidad.calidad(finanzas.Libro(self.con, HOY))
        self.assertEqual(q["comercios"]["decididos"], 0)
        dudas = {x["clave"]: x["opinion"] for x in q["revisar"] if x["opinion"]}
        self.assertEqual(dudas["mercadona"], "com.fuera")
        self.assertNotIn("bar nou", dudas)
        # Confirmas dos y corriges uno: mis reglas aciertan 2 de 3; Gemini, 1 de 3 (y casi en otro)
        r = self.api.post_confirmar({"comercios": [{"clave": "bar nou", "cat": "com.fuera"}, {"clave": "mercadona", "cat": "com.super"},
                                                   {"clave": "decathlon", "cat": "cpr.ropa"}]})
        m = {x["id"]: x for x in calidad.calidad(finanzas.Libro(self.con, HOY))["metodos"]}
        self.assertEqual((m["comercio"]["revisados"], m["comercio"]["aciertos"]), (3, 2))
        self.assertEqual((m["gemini"]["revisados"], m["gemini"]["aciertos"], m["gemini"]["casi"]), (3, 1, 2))
        self.api.post_deshacer(r)
        self.assertEqual(calidad.calidad(finanzas.Libro(self.con, HOY))["comercios"]["decididos"], 0)

    def test_la_aplicacion_responde_mientras_gemini_piensa(self):
        srv = servidor.crear(0, self.con, copiar=False)
        api, cerrojo = srv.RequestHandlerClass.api, srv.RequestHandlerClass.cerrojo
        self.addCleanup(srv.server_close)
        libre = []

        def lenta(*a):
            libre.append(cerrojo.acquire(timeout=1))
            cerrojo.release()
            return {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}
        with mock.patch.object(gemini, "_llamar", lenta), cerrojo:
            api.post_gemini({})
            self.assertTrue(cerrojo.locked())
        self.assertEqual(libre, [True])


class Prevision(unittest.TestCase):
    def setUp(self):
        self.con = cargar(anual())
        servidor.Api(self.con).post_compromiso({"nombre": "Seguro", "importe": 40000, "meses": 12, "cat": "veh.seguro", "clave": "linea directa"})

    def test_el_dinero_ni_aparece_ni_desaparece(self):
        for cambios in ({}, {"sobrante": "cuenta"}, {"sobrante": "inversion", "aporte_inversion": 20000, "aporte_emergencia": 15000},
                        {"puntuales": [{"nombre": "Viaje", "importe": 120000, "mes": "2027-08"}], "gasto": 50000}):
            servidor.Api(self.con).post_prevision(cambios)
            p = prevision.prevision(finanzas.Libro(self.con, HOY))
            s, ps = p["supuestos"], p["tuyo"]["puntos"]
            resto = round(s["gasto"] * 3 / 31)          # del 29 al 31 de diciembre
            sale = resto + 12 * s["gasto"] + 40000 + sum(x["importe"] for x in s["puntuales"])
            self.assertEqual(ps[-1]["mes"], "2027-12")
            self.assertEqual(ps[-1]["patrimonio"], ps[0]["patrimonio"] + 12 * s["sueldo"] - sale, cambios)
            for x in ps:
                self.assertEqual(x["patrimonio"], sum(x[k] for k in ("cuenta", "emergencia", "anual", "ahorro", "inversiones", "vehiculos", "deudas")))
        self.assertEqual(ps[0]["patrimonio"], patrimonio(self.con, HOY))

    def test_avisa_si_la_cuenta_se_queda_en_rojo_y_vuelve_al_inicio(self):
        api = servidor.Api(self.con)
        api.post_prevision({"gasto": 400000})
        self.assertIsNotNone(api.get_prevision({})["tuyo"]["hitos"]["en_rojo"])
        api.post_prevision({})
        self.assertFalse(api.get_prevision({})["cambiado"])


class Cierre(unittest.TestCase):
    def test_compara_con_lo_normal_y_explica(self):
        con = cargar(anual())
        servidor.Api(con).post_presupuesto({"cat": "veh", "limite": 10000})
        L = finanzas.Libro(con, HOY)
        c = cierre.cierre(L, "2026-05")
        self.assertEqual(c["comparados"], ["2026-01", "2026-02", "2026-03", "2026-04"])
        veh = next(f for f in c["categorias"] if f["id"] == "veh")
        self.assertEqual((veh["gastado"], veh["media"], veh["causa"]), (32686, 0, "Taller Ruedas SL"))
        self.assertTrue(any("presupuesto en Vehículos (226,86 €)" in t for t in c["conclusiones"]))
        self.assertEqual(c["dias"]["este"][-1], c["gastos"])
        for m in c["meses"]:
            x = cierre.cierre(L, m)
            self.assertEqual(sum(f["gastado"] for f in x["categorias"]), x["gastos"], m)
            self.assertEqual(x["dias"]["este"][-1], x["gastos"])

    def test_no_habla_de_lo_normal_con_un_solo_mes(self):
        textos = " ".join(cierre.cierre(finanzas.Libro(cargar(anual()), HOY), "2026-02")["conclusiones"])
        self.assertNotIn("mes normal", textos)
        self.assertIn("que en enero", textos)


class Viajes(unittest.TestCase):
    def setUp(self):
        x = Ejemplo("2026-01-01", "2026-06-30", saldo=500000)
        x.mov("2026-02-01", "Ryanair", -8000).mov("2026-02-02", "Mercadona", -2000).mov("2026-03-10", "Mercadona", -2100)
        x.mov("2026-03-20", "Panaderia Pilar", -300).mov("2026-03-20", "Agoda", -9000).mov("2026-03-21", "Atac", -300)
        x.mov("2026-03-21", "Cash withdrawal at Roma Termini", -10000, "ATM").mov("2026-03-22", "Trattoria Luigi", -2500)
        x.mov("2026-03-22", "Bizum payment to: Luis P.M.", -1500, "Others").mov("2026-03-23", "Atac", -300).mov("2026-05-01", "Mercadona", -1900)
        self.con = cargar(x)

    def test_detecta_propone_y_suma(self):
        L = finanzas.Libro(self.con, HOY)
        (p,) = viajes.propuestos(L)
        self.assertEqual((p["nombre"], p["desde"], p["hasta"]), ("Italia 2026", "2026-03-20", "2026-03-23"))
        si = {m["descripcion"] for m, marcado, _ in p["filas"] if marcado}
        self.assertEqual(si, {"Ryanair", "Agoda", "Atac", "Cash withdrawal at Roma Termini", "Trattoria Luigi"})
        self.assertEqual({m["descripcion"] for m, marcado, _ in p["filas"] if not marcado}, {"Panaderia Pilar", "Bizum payment to: Luis P.M."})
        api = servidor.Api(self.con)
        api.post_movimiento({"ids": [m["id"] for m, marcado, _ in p["filas"] if marcado], "etiqueta": "Roma"})
        v = api.get_viajes({"desde": "2026-01-01", "hasta": "2026-12-31"})
        self.assertEqual(v["propuestos"], [])
        (r,) = v["etiquetados"]
        self.assertEqual((r["nombre"], r["total"], r["dias"], r["n"]), ("Roma", 8000 + 9000 + 600 + 10000 + 2500, 3 + 1, 6))
        self.assertEqual(sum(x["valor"] for x in r["partes"]), r["total"])

    def test_descartar(self):
        api = servidor.Api(self.con)
        api.post_viaje_ignorar({"id": api.get_viajes({})["propuestos"][0]["id"]})
        self.assertEqual(api.get_viajes({})["propuestos"], [])


class Copias(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        for donde, ruta in ((copias, "copias"), (bd, "datos")):
            p = mock.patch.object(donde, "CARPETA", self.dir / ruta)
            p.start()
            self.addCleanup(p.stop)
        self.con = cargar(anual())
        self.api = servidor.Api(self.con)

    def test_guarda_sin_la_clave_y_restaura(self):
        bd.guardar_ajuste(self.con, "gemini_clave", "secreto")
        self.api.post_movimiento({"ids": [fila(self.con, "Bar Nou")["id"]], "cat": "oci.salidas", "nota": "cumple"})
        f = copias.hacer(self.con)
        self.assertNotIn("secreto", f.read_text(encoding="utf-8"))
        nueva = servidor.Api(bd.abrir(":memory:"))
        self.assertTrue(nueva.get_estado({})["vacio"])
        nueva.post_copia_restaurar({"archivo": nueva.get_estado({})["copia"]["ultima"]["archivo"]})
        m = fila(nueva.con, "Bar Nou")
        self.assertEqual((m["cat"], m["nota"]), ("oci.salidas", "cumple"))

    def test_una_base_vacia_no_pisa_una_copia_buena(self):
        f = copias.hacer(self.con)
        antes = f.read_bytes()
        self.assertIsNone(copias.hacer(bd.abrir(":memory:")))
        self.assertEqual(f.read_bytes(), antes)

    def test_borrar_todo_guarda_antes_una_copia(self):
        self.api.post_borrar_todo({"confirmo": "BORRAR"})
        self.assertTrue(self.api.get_estado({})["vacio"])
        self.api.post_copia_restaurar({"archivo": copias.lista(self.con)[0]["archivo"]})
        self.assertFalse(self.api.get_estado({})["vacio"])

    def test_no_crecen_sin_fin(self):
        for i in range(400):
            copias.hacer(self.con, None, dt.date(2026, 1, 1) + dt.timedelta(i)) if i % 7 == 0 or i > 360 else None
        fechas = sorted(c["fecha"] for c in copias.lista(self.con))
        self.assertLessEqual(len(fechas), copias.DIARIAS + 14)
        self.assertEqual({f[:7] for f in fechas}, {f"2026-{m:02d}" for m in range(1, 13)} | {"2027-01", "2027-02"})
        for i in range(14):
            copias.hacer(self.con, "antes-de-borrar", dt.date(2027, 3, 1 + i))
        self.assertEqual(sum(1 for c in copias.lista(self.con) if c["motivo"]), copias.ESPECIALES)

    def test_solo_lee_copias_de_la_carpeta(self):
        for malo in ("../datos/yosa.db", "/etc/passwd", "", None, "yosa-copia-2026-01-01.json/../x"):
            with self.assertRaises(copias.ErrorCopia):
                self.api.post_copia_restaurar({"archivo": malo})

    def test_carpeta_elegida(self):
        self.api.post_ajustes({"carpeta_copias": str(self.dir / "usb")})
        copias.hacer(self.con)
        self.assertEqual(len(list((self.dir / "usb").glob("*.json"))), 1)
        with self.assertRaises(servidor.Aviso):
            self.api.post_ajustes({"carpeta_copias": "relativa/x"})

    def test_automatica_tras_un_cambio(self):
        srv = servidor.crear(0, self.con)
        self.addCleanup(srv.server_close)
        n = len(copias.lista(self.con))
        self.assertEqual(n, 2)      # al arrancar: la de hoy y la de antes de actualizar
        srv.vigilante.espera = 0.05
        for c in copias.lista(self.con):
            (copias.CARPETA / c["archivo"]).unlink()
        srv.vigilante.cambio()
        for _ in range(100):
            if copias.lista(self.con):
                break
            time.sleep(0.03)
        self.assertEqual(len(copias.lista(self.con)), 1)

    def test_informe_se_guarda_avisa_si_cambia_y_va_a_la_copia(self):
        html = "<!doctype html><html><body>Hola</body></html>"
        r = self.api.post_informe({"periodo": "2026-05", "titulo": "Mayo", "html": html})
        self.assertEqual(r["archivo"], "mes-2026-05.html")
        uno = lambda: next(i for i in self.api.get_informes({})["informes"] if i["periodo"] == "2026-05")
        self.assertEqual((uno()["archivo"], uno()["cambios"]), ("mes-2026-05.html", []))
        self.assertNotIn("2026-05", self.api.get_estado({})["sin_cerrar"])
        self.api.post_movimiento({"ids": [fila(self.con, "Taller Ruedas SL")["id"]], "cat": "tsp.ahorro"})
        self.assertIn("gastos", uno()["cambios"])
        copias.hacer(self.con)
        self.assertEqual((copias.CARPETA / "informes" / "mes-2026-05.html").read_text(encoding="utf-8"), html)
        for periodo in ("2020", "../x", "2026-13", None):
            with self.assertRaises(servidor.Aviso):
                self.api.post_informe({"periodo": periodo, "html": html})


class Actualizar(unittest.TestCase):
    """Una base de datos de la versión 1.0 se abre sin perder nada."""

    def test_desde_la_version_1_0(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "yosa.db"
            con = bd.abrir(ruta)
            x = anual()
            importar(con, x.csv(), x.nombre)
            api = servidor.Api(con)
            api.post_movimiento({"ids": [fila(con, "Bar Nou")["id"]], "cat": "oci.salidas", "nota": "cumple"})
            api.post_movimiento({"ids": [fila(con, "Mercadona")["id"]], "cat": "com.fuera"})
            # Se deja como la dejaba la 1.0: sin columnas ni tablas nuevas
            for sql in ("ALTER TABLE movimientos DROP COLUMN detalle", "ALTER TABLE reglas DROP COLUMN sentido", "DROP TABLE opiniones",
                        "DROP TABLE informes", "DELETE FROM ajustes WHERE clave='version'", "UPDATE movimientos SET origen='auto' WHERE origen<>'usuario'"):
                try:
                    con.execute(sql)
                except sqlite3.OperationalError:        # SQLite antiguo sin DROP COLUMN
                    self.skipTest("SQLite sin DROP COLUMN")
            con.commit()
            antes = con.execute("SELECT COUNT(*), SUM(importe) FROM movimientos").fetchone()[:]
            con.close()
            con = bd.abrir(ruta)
            poner_al_dia(con, VERSION)
            self.assertEqual(con.execute("SELECT COUNT(*), SUM(importe) FROM movimientos").fetchone()[:], antes)
            self.assertEqual((fila(con, "Bar Nou")["cat"], fila(con, "Bar Nou")["nota"]), ("oci.salidas", "cumple"))
            # Recupera la corrección de un comercio con una sola compra, que la 1.0 no recordaba
            self.assertIn(("bar nou", "oci.salidas"), [tuple(r) for r in con.execute("SELECT clave, cat FROM reglas")])
            self.assertEqual(bd.ajustes(con)["version"], VERSION)
            con.close()


class Rutas(unittest.TestCase):
    def test_todo_responde_con_y_sin_datos(self):
        for con in (bd.abrir(":memory:"), cargar(anual()), cargar(enero().mov("2027-01-02", "Mercadona", -1))):
            api = servidor.Api(con)
            for r in ("estado", "resumen", "estados", "gastos", "inversiones", "plan", "patrimonio", "movimientos", "revisar", "reglas",
                      "calidad", "prevision", "cierre", "informes", "viajes", "copias", "renta", "objetivos"):
                json.dumps(getattr(api, "get_" + r)({}))

    def test_un_informe_se_abre_aislado(self):
        import http.client
        with tempfile.TemporaryDirectory() as d, mock.patch.object(bd, "CARPETA", Path(d)):
            con = cargar(anual())
            servidor.Api(con).post_informe({"periodo": "2026", "html": "<!doctype html><p>x"})
            srv = servidor.crear(0, con, copiar=False)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                for ruta, esperado in (("/informes/anio-2026.html", 200), ("/informes/..%2f..%2fyosa%2fbd.py", 404), ("/informes/otro.html", 404)):
                    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
                    c.request("GET", ruta)
                    r = c.getresponse()
                    r.read()
                    self.assertEqual(r.status, esperado, ruta)
                    if esperado == 200:
                        self.assertIn("sandbox", r.headers["Content-Security-Policy"])
                        self.assertIn("default-src 'none'", r.headers["Content-Security-Policy"])
                    c.close()
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
