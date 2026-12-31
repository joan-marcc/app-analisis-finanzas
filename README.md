# Yo, S.A.

Tus finanzas personales llevadas como las de una empresa. Subes tus extractos de Revolut y MyInvestor y obtienes tu cuenta de resultados, tu balance, tu flujo de caja y un análisis crítico de tus gastos.

Funciona en tu ordenador y, por separado, en tu móvil. Tus datos se quedan en cada aparato: no hay servidores ni cuentas.

## Ponerla en marcha (Windows)

1. Instala [Python](https://www.python.org/downloads/) 3.10 o posterior. En el instalador, marca **Add python.exe to PATH**.
2. Descarga este repositorio: botón verde **Code**, **Download ZIP**, y descomprímelo. Si usas Git, clónalo.
3. Haz doble clic en **Abrir Yo SA.bat**. Se abrirá en tu navegador.

Deja abierta la ventana negra mientras la uses. En Mac o Linux, ejecuta `./abrir.sh`.

## Uso de cada mes

1. En Revolut, descarga el extracto consolidado («Consolidated statement»): **en inglés**, en CSV o Excel y con todos los productos. Que empiece siempre antes de donde acaban tus datos: si te quedaste en el 28 de diciembre, pídelo desde el 1 de diciembre. En **Ajustes, Datos y copias** te digo la fecha exacta, y si queda algún día sin cubrir te aviso.
2. Arrástralo a la aplicación, junto con los archivos de MyInvestor si inviertes allí. No borres nada antes: lo repetido no se duplica y lo que ya clasificaste se conserva.
3. Entra en **Clasificación** y decide lo dudoso, de uno en uno con los números del teclado. Propone lo mismo que decidiste en casos iguales.
4. Cuando el mes esté completo, ve a **Informes** y guarda su cierre.

Si el extracto normal de la cuenta («Account statement», en CSV o Excel) dice quién te envía cada Bizum, súbelo también: pone nombre a los que ya tienes y no añade movimientos.

### Qué subir de MyInvestor

| Archivo | Para qué sirve |
| --- | --- |
| Movimientos de la cuenta en CSV, o «Resumen de movimientos» en Excel (en la cuenta: «Ver más información», «Documentación») | Empareja los traspasos con Revolut y ve lo que inviertes |
| «Plusvalías y minusvalías» de cada fondo. No le cambies el nombre: lleva el código del fondo | Dice cuánto vale cada fondo |
| Órdenes o consulta de operaciones (opcional) | Une el nombre de cada fondo con su código |

El «Extracto de cuenta» es un PDF y no sirve. Estos formatos están comprobados con archivos de ejemplo públicos: si uno tuyo no entra, la aplicación lo dice y no guarda nada.

## En el móvil

Es la misma aplicación, entera dentro del teléfono: no necesita el ordenador encendido y, después de la primera vez, tampoco conexión. Móvil y ordenador no se sincronizan: subes el extracto en cada uno.

### Publicarla (una sola vez)

El móvil tiene que abrirla desde una dirección web. Ahí solo está el programa, nunca tus datos. Hay dos formas:

- **GitHub Pages.** En **Settings, Pages, Source**, elige **GitHub Actions**. Con la cuenta gratuita de GitHub el repositorio tiene que ser público; con GitHub Pro puede ser privado. Después, en **Actions, Versión para el móvil**, pulsa **Run workflow**. La dirección será `https://TU-USUARIO.github.io/NOMBRE-DEL-REPOSITORIO/`.
- **Cloudflare Pages**, si quieres que el repositorio siga siendo privado. Crea una cuenta gratuita, conecta el repositorio y pon `python movil/construir.py` como orden de montaje y `movil/web` como carpeta de salida.

Desde entonces, cada cambio en `main` se publica solo y el móvil ofrece actualizarse.

### Compartirla

Cualquiera con la dirección puede instalarla y usar la suya: cada persona sube su extracto y sus datos se quedan en su móvil. Tú no ves los de nadie y nadie ve los tuyos. Hace falta una cuenta de Revolut.

Quien la usa ejecuta el programa que haya en tu repositorio, así que protege tu cuenta de GitHub con la verificación en dos pasos. No cambies el nombre del repositorio, porque la dirección cambiaría. Si dejas de publicarla, las que ya estén instaladas siguen abriendo, pero no se actualizan.

### Instalarla

Hazlo **antes** de subir nada.

- **iPhone** (iOS 17.5 o posterior): abre la dirección en Safari, pulsa **Compartir** y **Añadir a pantalla de inicio**.
- **Android**: ábrela en Chrome y, en el menú, elige **Añadir a pantalla de inicio**.

Ábrela desde el icono y sube tu extracto. Si ya la usas en el ordenador, sube en su lugar una copia de seguridad (**Ajustes, Datos y copias, Descargar copia**) y tendrás todo lo que ya habías aclarado.

Los datos están solo en el teléfono: si lo pierdes o quitas la aplicación, se van con él. Cada mes te recuerda guardar una copia fuera, en **Ajustes, Datos y copias**.

## Qué hay en cada pantalla

| Pantalla | Para qué sirve |
| --- | --- |
| Resumen | Patrimonio neto, reparto, ahorro y lo que tienes pendiente |
| Estado financiero | Cuenta de resultados, balance y flujo de caja |
| Gastos | Por categoría, frente al año anterior, revisión crítica con cuotas, y viajes con su coste real |
| Inversiones | A dónde va el dinero cada mes, y lo que has puesto y lo que vale cada fondo |
| Planificación | Reparto del sueldo, fondos, presupuesto, objetivos de ahorro y previsión a 12 meses en la que puedes probar cambios |
| Bienes y cuentas | Vehículos y su depreciación, tu cuenta de MyInvestor, otras cuentas y deudas |
| Informes | Cierre de cada mes frente a lo normal, datos para la renta, y archivo de informes guardados con sus gráficas |
| Movimientos | Buscar, corregir, dividir, etiquetar y vincular devoluciones |
| Clasificación | Lo que falta por aclarar y el control de calidad |

El botón **?** junto a cada título explica el concepto sin jerga.

## Cómo clasifica

Gana el primero que sepa la respuesta:

1. Lo que has corregido tú.
2. La estructura del extracto: nómina, traspasos, inversiones, cajeros.
3. Los comercios conocidos ([`yosa/categorias.py`](yosa/categorias.py)).
4. Gemini, si lo conectas.
5. «No lo sé»: aparece en **Por aclarar**.

Revolut no dice quién envía cada Bizum. Por eso los recibidos desde 100 € y los enviados desde 50 € se preguntan. Los importes se cambian en Ajustes.

### Control de calidad

En **Clasificación, Control de calidad** ves quién ha clasificado cada euro y el acierto de cada método, medido contra lo que tú has confirmado. Con Gemini conectado puedes pedir una segunda opinión a ciegas: los comercios en los que no está de acuerdo salen los primeros.

### Conectar Gemini (opcional)

Crea una clave en [Google AI Studio](https://aistudio.google.com/apikey) y pégala en **Ajustes**. Solo se envía el nombre del comercio, el importe habitual, el mes y las veces que has comprado y, como ejemplo, algunos comercios que ya has clasificado con su categoría. Nunca nombres de personas, saldos ni tu IBAN.

## Cómo se calculan algunas cosas

- **Cripto.** Revolut no incluye las compras y ventas de cripto en los movimientos de la cuenta. Se deducen del salto que dan los saldos.
- **Valor de las inversiones.** Es exacto en la fecha de cada extracto. Entre dos extractos se estima, repartiendo la ganancia o la pérdida según el dinero invertido cada día.
- **Vehículos.** Pierden cada año un porcentaje de lo que valen en ese momento. El 17 % inicial es la media de la tabla de Hacienda para vehículos usados ([BOE-A-2013-13728](https://www.boe.es/buscar/doc.php?id=BOE-A-2013-13728), anexo IV). Si anotas su valor real, manda ese.
- **Devoluciones.** Un Bizum que te devuelve un gasto resta de ese gasto. No es un ingreso.
- **Dinero que te envías a ti mismo.** Sigue siendo tuyo: cuenta en tu patrimonio aunque no se sepa a qué cuenta ha ido, y se pregunta.
- **Traspasos entre Revolut y MyInvestor.** Si sale una cantidad de una cuenta y entra la misma en la otra, con días de diferencia, es un solo traspaso: no cuenta como ingreso ni como gasto y no engorda los totales. Si aún no has subido el otro extracto, el dinero aparece «de camino».
- **Valor de los fondos.** El del último archivo que subiste, más lo que hayas aportado después.
- **Lo normal.** La media de los meses anteriores completos, hasta seis. Un mes al que le faltan días no cuenta.
- **Frente al año anterior.** Compara los mismos días de los dos años.
- **Objetivos.** Se llenan con lo que te sobra cada mes, primero el que antes vence y después del fondo de emergencia, salvo que digas lo contrario.
- **Datos para la renta.** Ganancias y pérdidas al vender, intereses, dividendos y retenciones. Las pérdidas restan de las ganancias; si sobran, hasta el 25 % de intereses y dividendos, y el resto se guarda cuatro años ([manual de la Agencia Tributaria](https://sede.agenciatributaria.gob.es/Sede/ayuda/manuales-videos-folletos/manuales-ayuda-presentacion/irpf-2025/8-cumplimentacion-irpf/8_1-base-imponible-general-base-ahorro/8_1_4-compensaciones-partidas-negativas-base-ahorro.html)). Son orientativos: compáralos con tu borrador.
- **Previsión.** Aplica cada mes tu sueldo y tu gasto medio de los últimos 12 meses, y cada pago anual en su fecha. Las inversiones se quedan en su valor de hoy más lo que aportes: no se supone ninguna ganancia.
- **Viajes.** Se detectan por varios días seguidos con gastos propios de estar fuera. Nada se marca hasta que lo confirmas.

## Tus datos

En el ordenador, todo está en la carpeta `datos/`: la base de datos, tus informes y una copia de cada extracto. Git la ignora, así que nunca se sube a GitHub, y también ignora cualquier `.csv`, `.xls` o `.xlsx`. La clave de Gemini se guarda ahí mismo sin cifrar.

En el móvil están en el almacén del navegador, dentro del teléfono. Solo pueden leerlos las páginas de su misma dirección: si usas GitHub Pages, no publiques en tu cuenta páginas de otros.

En el ordenador, la copia de seguridad se hace sola unos segundos después de cada cambio en `Yo SA - copias`, dentro de tu carpeta de usuario. No va a Documentos porque Windows suele subirla a OneDrive. En **Ajustes, Datos y copias** puedes cambiar la carpeta y volver a una copia anterior. Se guardan las 30 últimas y una de cada mes.

### Quitar datos

En **Ajustes, Datos y copias** hay dos opciones:

- **Vaciar movimientos** quita los extractos y conserva todo lo que has enseñado. Al volver a subirlos, cada decisión vuelve a su sitio.
- **Borrar todos los datos** empieza de cero. Antes guarda una copia y, si vuelves a subir el extracto, ofrece recuperar lo que ya habías aclarado.

### Actualizar

Cierra la ventana negra. Después:

- **Con Git:** `git pull`.
- **Con ZIP:** descomprime la versión nueva y copia dentro tu carpeta `datos/`. Desde la 1.1 no hace falta: al abrirla te ofrece recuperar la última copia.

## Desarrollo

Python sin dependencias (`http.server` y `sqlite3`) y JavaScript sin compilación. Las pruebas usan extractos inventados:

```
python -m unittest
```

La versión del móvil se monta y se prueba con:

```
python movil/construir.py
node movil/prueba.mjs
python -m http.server --directory movil/web
```

| Archivo | Contenido |
| --- | --- |
| `yosa/extracto.py`, `yosa/myinvestor.py` | Leen los archivos de Revolut y de MyInvestor |
| `yosa/importar.py` | Lo guarda sin duplicar |
| `yosa/clasificar.py`, `yosa/gemini.py` | Asignan categorías y emparejan traspasos |
| `yosa/calidad.py` | Mide el acierto de cada método |
| `yosa/finanzas.py` | Motor contable |
| `yosa/cierre.py`, `yosa/prevision.py`, `yosa/objetivos.py`, `yosa/renta.py`, `yosa/viajes.py` | Análisis que se apoyan en el motor |
| `yosa/informes.py`, `yosa/copias.py` | Informes guardados y copias de seguridad |
| `yosa/servidor.py` | Servidor local |
| `web/` | Interfaz |
| `movil/`, `yosa/movil.py` | Versión para el móvil: el mismo motor con Python en el navegador ([Pyodide](https://pyodide.org)) |
