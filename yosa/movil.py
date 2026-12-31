"""La aplicación dentro del móvil: el mismo motor, sin servidor.

Python corre en el propio navegador del teléfono (Pyodide) y movil/motor.js llama a estas
funciones. Los datos se guardan en el móvil: no pasan por ningún ordenador ni servidor.
"""

import json

from . import bd, copias, gemini, servidor

api = None


def _pedir(url, clave, cuerpo):
    """Internet, a través del navegador."""
    from js import XMLHttpRequest
    from pyodide.ffi import JsException
    x = XMLHttpRequest.new()
    x.open("POST" if cuerpo else "GET", url, False)
    x.timeout = 60000
    x.setRequestHeader("Content-Type", "application/json")
    x.setRequestHeader("x-goog-api-key", clave)
    try:
        x.send(cuerpo.decode() if cuerpo else None)
    except JsException as e:
        raise OSError("sin conexión") from e
    return x.status, x.responseText


def abrir():
    """Abre los datos guardados en el móvil. Se llama una vez, al arrancar."""
    global api
    gemini.pedir = _pedir
    # Estas copias protegen de un borrado, no de perder el móvil: con pocas basta y arranca antes
    copias.DIARIAS, copias.MENSUALES, copias.ESPECIALES, copias.INFORMES = 3, 2, 5, False
    con = bd.abrir()
    api = servidor.Api(con)
    api.movil = True
    if bd.ajustes(con)["version"] != servidor.VERSION:
        copias.hacer(con, "antes-de-actualizar")
        servidor.actualizar(con)
    copias.hacer(con)


def atender(metodo, ruta, consulta, cuerpo, cabeceras):
    """Devuelve (código, respuesta en JSON)."""
    estado, r = servidor.atender(api, metodo, ruta, consulta, cuerpo, cabeceras)
    return estado, json.dumps(r, ensure_ascii=False)
