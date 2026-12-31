"""La versión del móvil usa el mismo motor. Aquí se prueba sin navegador; movil/prueba.mjs lo hace con su Python."""

import json
import re
import unittest
from unittest import mock

from tests.ejemplo import anual
from tests.test_version12 import Temporal
from yosa import VERSION, bd, copias, gemini, movil, servidor


class Movil(Temporal):
    def setUp(self):
        super().setUp()
        for donde, que in ((copias, "DIARIAS"), (copias, "MENSUALES"), (copias, "ESPECIALES"), (copias, "INFORMES"), (gemini, "pedir")):
            p = mock.patch.object(donde, que, getattr(donde, que))      # abrir() los cambia: que vuelvan a su sitio
            p.start()
            self.addCleanup(p.stop)
        movil.abrir()
        self.addCleanup(lambda: movil.api.con.close())      # Windows no deja borrar una base abierta

    def pedir(self, metodo, ruta, consulta="", cuerpo=b"", **cabeceras):
        if isinstance(cuerpo, dict):
            cuerpo = json.dumps(cuerpo).encode()
        estado, texto = movil.atender(metodo, ruta, consulta, cuerpo, {k.replace("_", "-"): v for k, v in cabeceras.items()})
        return estado, json.loads(texto)

    def subir(self):
        x = anual()
        return self.pedir("POST", "importar", cuerpo=x.csv(), X_Archivo=x.nombre)

    def test_subir_cerrar_y_volver_a_abrir(self):
        estado, r = self.subir()
        self.assertEqual((estado, r["clase"]), (200, "extracto"))
        antes = self.pedir("GET", "resumen", "desde=2026-01-01&hasta=2026-12-31")[1]["balance"]["patrimonio"]
        movil.api.con.close()
        movil.abrir()
        self.assertEqual(self.pedir("GET", "resumen")[1]["balance"]["patrimonio"], antes)
        self.assertEqual(self.pedir("GET", "estado")[1]["version"], VERSION)

    def test_los_errores_se_explican_y_no_dejan_nada_a_medias(self):
        self.assertEqual(self.pedir("GET", "nada")[0], 404)
        self.assertEqual(self.pedir("POST", "importar", cuerpo=b"hola", X_Archivo="x.csv")[0], 400)
        with mock.patch("traceback.print_exc"):
            self.assertEqual(self.pedir("POST", "objetivo", cuerpo=b"{mal")[0], 400)
            with mock.patch.object(servidor.Api, "get_resumen", side_effect=RuntimeError):
                estado, r = self.pedir("GET", "resumen")
        self.assertEqual(estado, 500)
        self.assertNotIn("ventana negra", r["error"])

    def test_copia_del_ordenador_al_movil_y_al_reves(self):
        self.subir()
        m = self.pedir("GET", "revisar")[1]["entradas"][0]
        self.pedir("POST", "movimiento", cuerpo={"ids": [m["id"]], "cat": "ing.familia"})
        copia = self.pedir("GET", "copia")[1]
        self.pedir("POST", "borrar_todo", cuerpo={"confirmo": "BORRAR"})
        self.assertEqual(self.pedir("POST", "importar", cuerpo=json.dumps(copia).encode(), X_Archivo="yosa-copia.json")[1], {"clase": "copia"})
        self.assertEqual(self.pedir("GET", "movimiento", f"id={m['id']}")[1]["movimiento"]["cat"], "ing.familia")

    def test_recuerda_cuando_guardaste_una_copia_fuera_y_no_viaja_en_ella(self):
        self.subir()
        self.assertEqual(self.pedir("GET", "estado")[1]["ajustes"]["copia_fuera"], "")
        self.pedir("POST", "copia_fuera")
        self.assertRegex(self.pedir("GET", "estado")[1]["ajustes"]["copia_fuera"], r"^\d{4}-\d\d-\d\d$")
        self.assertNotIn("copia_fuera", json.dumps(self.pedir("GET", "copia")[1]))

    def test_informe_guardado(self):
        self.subir()
        self.pedir("POST", "informe", cuerpo={"periodo": "2026", "html": "<!doctype html><p>hola"})
        self.assertIn("hola", self.pedir("GET", "informe", "archivo=anio-2026.html")[1]["html"])
        for malo in ("archivo=../yosa.db", "archivo=otro.html", ""):
            self.assertEqual(self.pedir("GET", "informe", malo)[0], 400)

    def test_no_guarda_copias_de_mas(self):
        self.subir()
        for dia in range(1, 9):
            copias.hacer(movil.api.con, hoy=__import__("datetime").date(2027, 1, dia))
        self.assertLessEqual(len(copias.lista(movil.api.con)), 3)


class Gemini(unittest.TestCase):
    def responder(self, codigo, cuerpo):
        return mock.patch.object(gemini, "pedir", return_value=(codigo, cuerpo))

    def test_errores_de_internet(self):
        for codigo, cuerpo, dice in ((403, b"{}", "rechazado la clave"), (400, b'{"error":{"message":"API key not valid"}}', "rechazado la clave"),
                                     (404, b"", "no existe"), (429, b"{}", "cupo"), (500, b"<html>", "código 500")):
            with self.responder(codigo, cuerpo), self.assertRaisesRegex(gemini.ErrorGemini, dice):
                gemini.modelos("x")
        with mock.patch.object(gemini, "pedir", side_effect=OSError), self.assertRaisesRegex(gemini.ErrorGemini, "conectar"):
            gemini.modelos("x")


class Montaje(unittest.TestCase):
    """Lo que construir.py da por hecho al montar la versión del móvil."""

    def test_la_pagina_tiene_lo_que_se_cambia(self):
        p = (servidor.WEB / "index.html").read_text(encoding="utf-8")
        for trozo in ('<html lang="es">', "<title>", '<main id="principal" tabindex="-1"></main>', 'src="app.js"', ' accept=".csv,.xlsx,.xls,.json"'):
            self.assertEqual(p.count(trozo), 1, trozo)

    def test_ninguna_pantalla_habla_con_el_servidor_por_su_cuenta(self):
        for f in servidor.WEB.rglob("*.js"):
            for linea in f.read_text(encoding="utf-8").splitlines():
                if re.search(r"\bfetch\(", linea):
                    self.assertTrue("fetch(ruta, opciones)" in linea or "estilo.css" in linea, f"{f.name}: {linea.strip()[:80]}")
