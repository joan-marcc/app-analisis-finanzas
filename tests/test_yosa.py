import datetime as dt
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from tests.ejemplo import Ejemplo, anual
from yosa import bd, extracto, finanzas, gemini, servidor
from yosa.importar import importar

HOY = dt.date(2026, 12, 28)


def cargar(*ejemplos):
    con = bd.abrir(":memory:")
    for x in ejemplos:
        importar(con, x.csv(), x.nombre)
    return con


def fila(con, texto, n=0):
    return con.execute("SELECT * FROM movimientos WHERE descripcion=? ORDER BY fecha, orden", (texto,)).fetchall()[n]


class Lectura(unittest.TestCase):
    def test_importes_y_fechas(self):
        for t, v in {"-€1,234.56": -123456, "+ €40.04": 4004, "- €8": -800, "€0.00": 0, "": 0}.items():
            self.assertEqual(extracto.centimos(t), v)
        self.assertEqual(extracto.fecha("Jan 5, 2026"), dt.date(2026, 1, 5))
        self.assertEqual(extracto.fecha("27.01.26"), dt.date(2026, 1, 27))
        self.assertIsNone(extracto.fecha("Total"))

    def test_extracto_completo(self):
        x = anual()
        r = extracto.leer(x.csv(), x.nombre)
        p = r.cuenta("principal")
        self.assertEqual((r.desde, r.hasta), (x.desde, x.hasta))
        self.assertEqual(p.inicial + sum(m.importe for m in p.movimientos), p.final)
        self.assertEqual([m.importe for m in p.movimientos if m.conciliado], [-30000, 80000])
        self.assertEqual(r.titular, "ANA GARCIA PEREZ")
        self.assertEqual(r.avisos, [])

    def test_excel_da_lo_mismo_que_csv(self):
        x = anual()
        self.assertEqual(extracto.leer(x.xlsx(), x.nombre), extracto.leer(x.csv(), x.nombre))

    def test_salto_de_saldo_sin_explicacion_se_avisa(self):
        x = Ejemplo("2026-01-01", "2026-01-31").mov("2026-01-02", "Mercadona", -100)
        x.saldo -= 777
        x.mov("2026-01-03", "Mercadona", -100)
        r = extracto.leer(x.csv(), x.nombre)
        self.assertEqual(len(r.avisos), 1)
        self.assertEqual(fila(cargar(x), "Descuadre de saldo en el extracto")["revisar"], 1)

    def test_archivos_que_no_son(self):
        for datos in (b"", b"hola,que,tal\n1,2,3", b"PK\x03\x04roto"):
            with self.assertRaises(extracto.ExtractoNoValido):
                extracto.leer(datos)


class Importacion(unittest.TestCase):
    def test_repetir_no_duplica_y_conserva_lo_tuyo(self):
        con, x = cargar(anual()), anual()
        n = con.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0]
        api = servidor.Api(con)
        api.post_movimiento({"ids": [fila(con, "Bar Nou")["id"]], "cat": "oci.salidas", "nota": "cumple", "etiqueta": "Fiesta"})
        self.assertEqual(importar(con, x.csv(), x.nombre)["nuevos"], 0)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0], n)
        m = fila(con, "Bar Nou")
        self.assertEqual((m["cat"], m["nota"], m["etiqueta"]), ("oci.salidas", "cumple", "Fiesta"))

    def test_periodos_solapados(self):
        a = Ejemplo("2026-01-01", "2026-01-31").mov("2026-01-05", "Mercadona", -100).mov("2026-01-30", "Bar Nou", -200)
        b = Ejemplo("2026-01-20", "2026-02-28", saldo=99900).mov("2026-01-30", "Bar Nou", -200).mov("2026-02-05", "Mercadona", -300)
        con = cargar(a, b)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0], 3)
        libro = finanzas.Libro(con, HOY)
        self.assertEqual(len(libro.bloques), 1)
        self.assertEqual(libro._saldo_cuenta("principal", libro.fin), 99400)

    def test_movimiento_que_cambia_de_fecha_conserva_la_categoria(self):
        a = Ejemplo("2026-01-01", "2026-01-31").mov("2026-01-30", "Bar Nou", -200)
        con = cargar(a)
        servidor.Api(con).post_movimiento({"ids": [fila(con, "Bar Nou")["id"]], "cat": "oci.salidas"})
        b = Ejemplo("2026-01-01", "2026-02-28").mov("2026-02-01", "Bar Nou", -200)
        importar(con, b.csv(), b.nombre)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM movimientos").fetchone()[0], 1)
        self.assertEqual(fila(con, "Bar Nou")["cat"], "oci.salidas")


class Clasificacion(unittest.TestCase):
    def setUp(self):
        self.con = cargar(anual())

    def test_estructura(self):
        esperado = {"Mercadona": "com.super", "From Flexible Cash Funds": "tsp.emergencia", "To investment account": "inv.acciones",
                    "Compra de cripto (BTC)": "inv.cripto", "Payment from ANA GARCIA PEREZ": "tsp.propias",
                    "Payment from ACME SPAIN S.L.U.": "ing.nomina", "Linea directa": "veh.seguro",
                    "Bizum payment to: Luis P.M.": "oci.amigos", "Zumbidos Raros 33": "sin.gasto"}
        for texto, cat in esperado.items():
            self.assertEqual(fila(self.con, texto)["cat"], cat, texto)

    def test_bizum_grande_se_pregunta_y_pequeno_no(self):
        grande, normal, chico = (fila(self.con, "Money added via BIZUM", i) for i in range(3))
        self.assertEqual((grande["cat"], grande["revisar"]), ("pen.entrada", 1))
        self.assertEqual(json.loads(grande["sugerencia"])["enlace"], fila(self.con, "Taller Ruedas SL")["id"])
        self.assertIsNone(normal["sugerencia"])
        self.assertEqual((chico["cat"], chico["revisar"]), ("oci.amigos", 0))

    def test_corregir_siempre_y_deshacer(self):
        api, m = servidor.Api(self.con), fila(self.con, "Gimnas Central")
        r = api.post_movimiento({"ids": [m["id"]], "cat": "sal.medico", "siempre": True})
        self.assertEqual({fila(self.con, "Gimnas Central", i)["cat"] for i in range(4)}, {"sal.medico"})
        api.post_deshacer(r)
        self.assertEqual({fila(self.con, "Gimnas Central", i)["cat"] for i in range(4)}, {"dep.cuotas"})

    def test_devolucion_resta_del_gasto(self):
        api = servidor.Api(self.con)
        api.post_movimiento({"ids": [fila(self.con, "Money added via BIZUM")["id"]], "enlace": fila(self.con, "Taller Ruedas SL")["id"]})
        r = finanzas.Libro(self.con, HOY).resultados(dt.date(2026, 5, 1), dt.date(2026, 5, 31))
        self.assertEqual(sum(r["total_ingresos"]), 0)
        self.assertEqual(next(g["total"] for g in r["gastos"] if g["id"] == "veh"), 14)

    def test_dividir_exige_que_cuadre(self):
        api, m = servidor.Api(self.con), fila(self.con, "Decathlon")
        with self.assertRaises(servidor.Aviso):
            api.post_movimiento({"ids": [m["id"]], "partes": [{"cat": "cpr.ropa", "importe": -1}, {"cat": "dep.material", "importe": -2}]})
        api.post_movimiento({"ids": [m["id"]], "partes": [{"cat": "cpr.ropa", "importe": -4000}, {"cat": "dep.material", "importe": -6000}]})
        g = finanzas.Libro(self.con, HOY).gastos(dt.date(2026, 8, 1), dt.date(2026, 8, 31))
        self.assertEqual({c["id"]: c["total"] for c in g["categorias"]}, {"cpr": 4000, "dep": 2000})


class Gemini(unittest.TestCase):
    def setUp(self):
        self.con = cargar(anual())
        bd.guardar_ajuste(self.con, "gemini_clave", "clave-de-prueba")

    def responder(self, *respuestas):
        texto = json.dumps(list(respuestas))
        return mock.patch.object(gemini, "_llamar", return_value={"candidates": [{"content": {"parts": [{"text": texto}]}}]})

    def test_solo_viajan_comercios(self):
        with self.responder() as llamada:
            gemini.clasificar_desconocidos(self.con)
        enviado = json.dumps(llamada.call_args.args[2], ensure_ascii=False)
        self.assertIn("Zumbidos Raros 33", enviado)
        for privado in ("Luis", "GARCIA", "ES0000", "ACME", "BIZUM"):
            self.assertNotIn(privado, enviado)

    def test_respuesta_se_recuerda(self):
        with self.responder({"n": 0, "categoria": "oci.salidas", "confianza": 0.9, "motivo": "Sala de fiestas"}):
            self.assertEqual(servidor.Api(self.con).post_gemini({})["resueltos"], 1)
        m = fila(self.con, "Zumbidos Raros 33")
        self.assertEqual((m["cat"], m["origen"], m["revisar"]), ("oci.salidas", "gemini", 0))

    def test_no_lo_se_y_respuestas_absurdas_quedan_por_aclarar(self):
        with self.responder({"n": 0, "categoria": "no_lo_se", "confianza": 0, "motivo": ""}, {"n": 99, "categoria": "com.super"},
                            {"n": 0, "categoria": "inventada"}, {"n": "0"}):
            self.assertEqual(servidor.Api(self.con).post_gemini({})["resueltos"], 0)
        self.assertEqual(fila(self.con, "Zumbidos Raros 33")["revisar"], 1)

    def test_poca_seguridad_se_revisa(self):
        with self.responder({"n": 0, "categoria": "com.fuera", "confianza": 0.4, "motivo": "Quizá un bar"}):
            servidor.Api(self.con).post_gemini({})
        self.assertEqual(fila(self.con, "Zumbidos Raros 33")["revisar"], 1)


class Contabilidad(unittest.TestCase):
    def setUp(self):
        self.con = cargar(anual())
        api = servidor.Api(self.con)
        api.post_bien({"nombre": "Coche", "tipo": "coche", "fecha": "2024-06-01", "precio": 1000000, "depreciacion": 0.17})
        api.post_compromiso({"nombre": "Seguro", "importe": 40000, "meses": 12, "cat": "veh.seguro", "clave": "linea directa"})
        self.libro = finanzas.Libro(self.con, HOY)

    def test_todo_cuadra_en_cualquier_mes(self):
        L = self.libro
        periodos = [(L.inicio, L.fin)] + [(dt.date(2026, m, 1), min(L.fin, finanzas.fin_mes(f"2026-{m:02d}"))) for m in range(1, 13)]
        for a, b in periodos:
            p, c = L.puente(a, b), L.caja(a, b)
            self.assertEqual(p["inicial"] + sum(x["valor"] for x in p["pasos"]), p["final"])
            self.assertEqual(c["inicial"] + sum(s["total"] for s in c["secciones"]), c["final"])
            otros = sum(x["valor"] for x in p["pasos"] if x["id"] == "otros")
            self.assertEqual(otros, 60000 if a.month <= 4 <= b.month else 0, f"{a}")

    def test_fondo_con_dinero_en_camino(self):
        p = next(p for p in self.libro.balance(self.libro.fin)["partidas"] if p["id"] == "fondo")
        self.assertEqual(p["valor"], 300000 - 100000 + 100 + 50000)
        self.assertIn("500,00 € aún en camino", p["nota"])

    def test_comision_aparte_de_la_inversion(self):
        i = self.libro.inversiones(self.libro.inicio, self.libro.fin)
        acciones = next(d for d in i["destinos"] if d["id"] == "inv.acciones")
        self.assertEqual(acciones["aportado"], 80000)
        g = self.libro.gastos(self.libro.inicio, self.libro.fin)
        self.assertEqual(next(c["total"] for c in g["categorias"] if c["id"] == "imp"), 500)

    def test_devengo_reparte_el_seguro(self):
        L = self.libro
        dic = dt.date(2026, 12, 1), dt.date(2026, 12, 31)
        seguro = lambda a, b, d: -sum(x.importe for x in L.flujos(a, b, d) if x.cat == "veh.seguro")
        self.assertEqual(seguro(*dic, False), 40000)
        self.assertEqual(seguro(*dic, True), 3334)
        self.assertEqual(seguro(dic[0], dt.date(2027, 12, 31), True), 40000)

    def test_cuota_anual_llega_a_todos_los_pagos(self):
        api = servidor.Api(self.con)
        api.post_compromiso({"nombre": "Impuesto", "importe": 30000, "meses": 12, "proxima": "2027-03-10", "cat": "imp.tasas"})
        api.post_compromiso({"nombre": "Dentista", "importe": 6000, "meses": 6, "proxima": "2027-02-01", "cat": "sal.medico"})
        p = finanzas.Libro(self.con, HOY).plan()
        self.assertEqual(p["cuota_regular"], -(-(40000 + 30000 + 12000) // 12))
        self.assertGreater(p["cuota"], p["cuota_regular"])
        self.assertTrue(all(x["saldo"] >= 0 for x in p["proyeccion"]))
        self.assertEqual(p["compromisos"][-1]["proxima"], "2027-12-07")

    def test_depreciacion(self):
        b = self.libro.bienes[0]
        self.assertEqual(self.libro.valor_bien(b, dt.date(2024, 5, 31)), 0)
        self.assertEqual(self.libro.valor_bien(b, dt.date(2024, 6, 1)), 1000000)
        self.assertAlmostEqual(self.libro.valor_bien(b, dt.date(2025, 6, 1)) / 1000000, 0.83, places=3)
        servidor.Api(self.con).post_bien_valor({"bien": b["id"], "valor": 750000, "fecha": "2026-06-01"})
        L = finanzas.Libro(self.con, HOY)
        self.assertEqual(L.valor_bien(L.bienes[0], dt.date(2026, 6, 1)), 750000)

    def test_inversion_fuera_de_revolut_no_desaparece(self):
        x = Ejemplo("2026-01-01", "2026-01-31").mov("2026-01-10", "Transfer to MyInvestor", -20000, "Others")
        con = cargar(x)
        b = finanzas.Libro(con, HOY).balance(dt.date(2026, 1, 31))
        self.assertEqual(b["patrimonio"], 100000)
        servidor.Api(con).post_bien({"nombre": "MyInvestor", "tipo": "cuenta", "rol": "inversion", "cat": "inv.fondos"})
        self.assertEqual(finanzas.Libro(con, HOY).balance(dt.date(2026, 1, 31))["patrimonio"], 100000)

    def test_cuotas_y_subidas(self):
        x = Ejemplo("2026-01-01", "2026-06-30", saldo=1000000)
        for m, v in enumerate((3000, 3000, 3000, 3600, 3600, 3600), 1):
            x.mov(f"2026-{m:02d}-03", "Gimnas Central", -v)
        L = finanzas.Libro(cargar(x), dt.date(2026, 6, 30))
        self.assertEqual([(r["importe"], r["activo"]) for r in L.recurrentes()], [(3600, True)])
        self.assertIn("subida:gimnas central", [o["id"] for o in L.gastos(L.inicio, L.fin)["revision"]])


class Copia(unittest.TestCase):
    def test_ida_y_vuelta_sin_la_clave(self):
        con = cargar(anual())
        bd.guardar_ajuste(con, "gemini_clave", "secreto")
        copia = json.loads(json.dumps(bd.exportar(con)))
        self.assertNotIn("secreto", json.dumps(copia))
        otra = bd.abrir(":memory:")
        bd.restaurar(otra, copia)
        a, b = (finanzas.Libro(c, HOY).resumen(dt.date(2026, 1, 1), HOY) for c in (con, otra))
        self.assertEqual(a, b)


class Servidor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        parche = mock.patch.object(bd, "CARPETA", Path(self.tmp.name))
        parche.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(parche.stop)
        self.srv = servidor.crear(0, bd.abrir(":memory:"))
        self.puerto = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def pedir(self, metodo, ruta, cuerpo=None, **cab):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=5)
        c.request(metodo, ruta, cuerpo, {k.replace("_", "-"): v for k, v in cab.items()})
        r = c.getresponse()
        datos = r.read()
        c.close()
        return r.status, datos

    def test_todas_las_pantallas_con_y_sin_datos(self):
        rutas = ("estado", "resumen", "estados", "gastos", "inversiones", "plan", "patrimonio", "movimientos", "revisar", "reglas", "copia")
        for _ in range(2):
            for ruta in rutas:
                self.assertEqual(self.pedir("GET", "/api/" + ruta)[0], 200, ruta)
            x = anual()
            self.assertEqual(self.pedir("POST", "/api/importar", x.csv(), X_Yosa="1", X_Archivo="..%2F..%2Fmalo.csv")[0], 200)
        self.assertEqual([p.name for p in (Path(self.tmp.name) / "extractos").iterdir()], ["malo.csv"])

    def test_nadie_mas_puede_entrar(self):
        self.assertEqual(self.pedir("GET", "/api/estado", Host="malo.example")[0], 403)
        self.assertEqual(self.pedir("GET", "/api/estado", Origin="https://malo.example")[0], 403)
        self.assertEqual(self.pedir("POST", "/api/ajustes", "{}")[0], 403)
        for ruta in ("/../yosa/bd.py", "/%2e%2e/yosa/bd.py", "/..%2f..%2fetc/passwd"):
            self.assertEqual(self.pedir("GET", ruta)[0], 404, ruta)

    def test_la_clave_no_sale_del_servidor(self):
        self.pedir("POST", "/api/ajustes", json.dumps({"gemini_clave": "secreto"}), X_Yosa="1")
        for ruta in ("estado", "copia"):
            self.assertNotIn(b"secreto", self.pedir("GET", "/api/" + ruta)[1])

    def test_errores_claros(self):
        estado, datos = self.pedir("POST", "/api/importar", b"a,b,c", X_Yosa="1")
        self.assertEqual(estado, 400)
        self.assertIn("No reconozco este archivo", json.loads(datos)["error"])


if __name__ == "__main__":
    unittest.main()
