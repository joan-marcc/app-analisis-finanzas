// Arranque en el móvil: enciende el motor, conecta la pantalla con él y permite usarla sin conexión.
import { h, usar, avisar } from './util.js';
import './vistas/movil.js';      // cuanto antes: Android ofrece instalarla nada más abrir la página

const principal = document.getElementById('principal');
const nota = document.getElementById('nota-arranque');
const cartel = (titulo, texto, boton) => principal.replaceChildren(h('div.arranque', {}, h('h1', {}, titulo), h('p', {}, texto), boton));

let motor, n = 0;
const esperan = new Map();
usar(async (ruta, { method = 'GET', headers = {}, body = '' } = {}) => {
  const [camino, consulta = ''] = ruta.replace(/^\/api\//, '').split('?');
  const cuerpo = body.arrayBuffer ? await body.arrayBuffer() : new TextEncoder().encode(body).buffer;
  const { estado, texto } = await new Promise((ok) => {
    esperan.set(++n, ok);
    motor.postMessage({ id: n, metodo: method, ruta: camino, consulta, cuerpo, cabeceras: headers }, [cuerpo]);
  });
  return new Response(texto, { status: estado });
});

function encender() {
  if (!CSS.supports('color', 'light-dark(#fff, #000)') || !window.WebAssembly) {
    return cartel('Hace falta actualizar el móvil', 'Esta aplicación necesita un navegador reciente: iOS 17.5 o posterior en iPhone, o Chrome actualizado en Android.');
  }
  motor = new Worker('motor.js', { type: 'module' });
  motor.addEventListener('message', async ({ data }) => {
    if (data.id) { esperan.get(data.id)(data); esperan.delete(data.id); }
    else if (data.lista) await import('./app.js');
    else if (data.ocupada) cartel('Ya la tienes abierta', 'Está en otra ventana o pestaña. Para no mezclar cambios, solo puede usarse en una.', h('button.boton.pri', { type: 'button', onclick: () => { cartel('Abriendo…', ''); motor.postMessage({ arrancar: true, quitarselo: true }); } }, 'Usarla aquí'));
    else if (data.fallo) cartel('No se ha podido abrir', data.fallo, h('button.boton', { type: 'button', onclick: () => location.reload() }, 'Reintentar'));
  });
  motor.addEventListener('error', () => cartel('No se ha podido abrir', 'Comprueba la conexión: la primera vez hay que descargar la aplicación.', h('button.boton', { type: 'button', onclick: () => location.reload() }, 'Reintentar')));
  motor.postMessage({ arrancar: true });
  setTimeout(() => { if (nota.isConnected) nota.hidden = false; }, 4000);
}

/** Guarda la aplicación en el móvil para abrirla sin conexión, y avisa cuando hay versión nueva. */
async function sinConexion() {
  if (!navigator.serviceWorker) return;
  const reg = await navigator.serviceWorker.register('sw.js');
  let recargando = false;
  const teniaVersion = !!navigator.serviceWorker.controller;
  navigator.serviceWorker.addEventListener('controllerchange', () => { if (teniaVersion && !recargando) { recargando = true; location.reload(); } });
  const ofrecer = () => reg.waiting && teniaVersion && avisar('Hay una versión nueva de la aplicación.', { accion: 'Actualizar', alPulsar: () => reg.waiting.postMessage('ya') });
  ofrecer();
  reg.addEventListener('updatefound', () => reg.installing.addEventListener('statechange', ofrecer));
}

encender();
sinConexion().catch((e) => console.error(e));
