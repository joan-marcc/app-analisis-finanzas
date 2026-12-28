# Yo, S.A.

Tus finanzas personales llevadas como las de una empresa. Subes el extracto de Revolut y obtienes tu cuenta de resultados, tu balance, tu flujo de caja y un análisis crítico de tus gastos.

Funciona solo en tu ordenador. No hay servidores, cuentas ni librerías que instalar aparte de Python.

## Ponerla en marcha (Windows)

1. Instala [Python](https://www.python.org/downloads/) 3.10 o posterior. En el instalador, marca **Add python.exe to PATH**.
2. Descarga este repositorio: botón verde **Code**, **Download ZIP**, y descomprímelo. Si usas Git, clónalo.
3. Haz doble clic en **Abrir Yo SA.bat**. Se abrirá en tu navegador.

Deja abierta la ventana negra mientras la uses. En Mac o Linux, ejecuta `./abrir.sh`.

## Uso de cada mes

1. En Revolut, descarga el extracto consolidado («Consolidated statement»): **en inglés**, en CSV o Excel y con todos los productos. Lo más cómodo es siempre del 1 de enero a hoy.
2. Arrástralo a la aplicación. Lo repetido no se duplica y lo que ya clasificaste se conserva.
3. Entra en **Por aclarar** y decide lo dudoso.

## Qué hay en cada pantalla

| Pantalla | Para qué sirve |
| --- | --- |
| Resumen | Patrimonio neto, reparto, ahorro y avisos |
| Estado financiero | Cuenta de resultados, balance y flujo de caja |
| Gastos | Categorías, comercios, cuotas y revisión crítica |
| Inversiones | A dónde va el dinero cada mes, sin rendimientos |
| Planificación | Reparto del sueldo, fondo de gastos anuales, fondo de emergencia y presupuesto |
| Bienes y cuentas | Vehículos y su depreciación, cuentas de fuera de Revolut y deudas |
| Movimientos | Buscar, corregir, dividir, etiquetar y vincular devoluciones |

El botón **?** junto a cada título explica el concepto sin jerga.

## Cómo clasifica

Gana el primero que sepa la respuesta:

1. Lo que has corregido tú.
2. La estructura del extracto: nómina, traspasos, inversiones, cajeros.
3. Los comercios conocidos ([`yosa/categorias.py`](yosa/categorias.py)).
4. Gemini, si lo conectas.
5. «No lo sé»: aparece en **Por aclarar**.

Revolut no dice quién envía cada Bizum. Por eso los recibidos desde 100 € y los enviados desde 50 € se preguntan. Los importes se cambian en Ajustes.

### Conectar Gemini (opcional)

Crea una clave en [Google AI Studio](https://aistudio.google.com/apikey) y pégala en **Ajustes**. Solo se envía el nombre del comercio, el importe habitual, el mes y las veces que has comprado. Nunca nombres de personas, saldos ni tu IBAN.

## Cómo se calculan algunas cosas

- **Cripto.** Revolut no incluye las compras y ventas de cripto en los movimientos de la cuenta. Se deducen del salto que dan los saldos.
- **Valor de las inversiones.** Es exacto en la fecha de cada extracto. Entre dos extractos se estima, repartiendo la ganancia o la pérdida según el dinero invertido cada día.
- **Vehículos.** Pierden cada año un porcentaje de lo que valen en ese momento. El 17 % inicial es la media de la tabla de Hacienda para vehículos usados ([BOE-A-2013-13728](https://www.boe.es/buscar/doc.php?id=BOE-A-2013-13728), anexo IV). Si anotas su valor real, manda ese.
- **Devoluciones.** Un Bizum que te devuelve un gasto resta de ese gasto. No es un ingreso.

## Tus datos

Todo está en la carpeta `datos/`: la base de datos y una copia de cada extracto. Git la ignora, así que nunca se sube a GitHub, y también ignora cualquier `.csv` o `.xlsx`. La clave de Gemini se guarda ahí mismo sin cifrar.

Haz copias desde **Ajustes, Copia de seguridad**. Si actualizas descargando otro ZIP, copia tu carpeta `datos/` a la carpeta nueva.

## Desarrollo

Python sin dependencias (`http.server` y `sqlite3`) y JavaScript sin compilación. Las pruebas usan extractos inventados:

```
python -m unittest
```

| Archivo | Contenido |
| --- | --- |
| `yosa/extracto.py` | Lee el CSV o Excel de Revolut |
| `yosa/importar.py` | Lo guarda sin duplicar |
| `yosa/clasificar.py`, `yosa/gemini.py` | Asignan categorías |
| `yosa/finanzas.py` | Motor contable |
| `yosa/servidor.py` | Servidor local |
| `web/` | Interfaz |
