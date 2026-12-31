// El motor de la aplicación dentro del móvil. Corre aparte de la pantalla para no congelarla.
// Los datos viven en el almacén del navegador (IndexedDB) y solo salen de aquí a la pantalla.
import { loadPyodide } from './pyodide/pyodide.mjs';

const DATOS = '/yosa-datos';     // también es el nombre del almacén
let py, movil, perdida = false;

/** Una sola ventana a la vez: con dos abiertas, la última en guardar borraría lo de la otra. */
function turno(quitarselo) {
  if (!navigator.locks) return Promise.resolve();
  return new Promise((ok, mal) => {
    navigator.locks.request('yosa', quitarselo ? { steal: true } : { signal: AbortSignal.timeout(3000) }, () => { ok(); return new Promise(() => {}); })
      .catch((e) => { perdida = true; mal(e); });
  });
}
const almacen = (leer) => new Promise((ok, mal) => py.FS.syncfs(leer, (e) => (e ? mal(e) : ok())));

async function arrancar(quitarselo) {
  try { perdida = false; await turno(quitarselo); } catch { return postMessage({ ocupada: true }); }
  try {
    const [motor, codigo] = await Promise.all([
      loadPyodide({ env: { HOME: '/home/pyodide', YOSA_DATOS: DATOS, YOSA_COPIAS: `${DATOS}/copias` } }),
      fetch('yosa.zip').then((r) => r.arrayBuffer()),
    ]);
    py = motor;
    py.FS.mkdirTree(DATOS);
    py.FS.mount(py.FS.filesystems.IDBFS, {}, DATOS);
    await almacen(true);
    py.unpackArchive(codigo, 'zip', { extractDir: '/app' });
    movil = py.runPython("import sys\nsys.path.insert(0, '/app')\nfrom yosa import movil\nmovil.abrir()\nmovil");
    await almacen(false);
    postMessage({ lista: true });
  } catch (e) {
    console.error(e);
    postMessage({ fallo: String(e.message || e).trim().split('\n').at(-1) });
  }
}

async function atender({ id, metodo, ruta, consulta, cuerpo, cabeceras }) {
  const responder = (estado, texto) => postMessage({ id, estado, texto });
  const error = (t) => JSON.stringify({ error: t });
  if (perdida) return responder(409, error('La has abierto en otra ventana. Sigue allí, o recarga esta.'));
  let r;
  try {
    const datos = py.toPy(new Uint8Array(cuerpo)), c = py.toPy(cabeceras);
    r = movil.atender(metodo, ruta, consulta, datos.tobytes(), c);
    datos.destroy(); c.destroy();
  } catch (e) {
    console.error(e);
    return responder(500, error('Algo ha fallado. Cierra la aplicación y vuelve a abrirla.'));
  }
  const [estado, texto] = r;
  r.destroy();
  // No se da por hecho hasta que está guardado de verdad
  if (metodo === 'POST' && estado === 200) {
    try { await almacen(false); } catch (e) { console.error(e); return responder(507, error('No he podido guardar en el móvil. Puede que no quede espacio.')); }
  }
  return responder(estado, texto);
}

let cola = Promise.resolve();
addEventListener('message', ({ data }) => { cola = cola.then(() => (data.arrancar ? arrancar(data.quitarselo) : atender(data))); });
