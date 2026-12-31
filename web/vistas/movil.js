// Lo que solo hace falta en el móvil: instalarla, no perder los datos y guardar copias fuera.
import { h, pedir, enviar, intentar, avisar, entregar, fecha } from '../util.js';

const APPLE = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const instalada = () => navigator.standalone === true || matchMedia('(display-mode: standalone)').matches;
let ofrecida = null;        // Android deja ofrecer la instalación con un botón
addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); ofrecida = e; document.querySelectorAll('.instalar-b').forEach((b) => { b.hidden = false; }); });

addEventListener('appinstalled', () => { ofrecida = null; document.querySelectorAll('.instalar-b').forEach((b) => { b.hidden = true; }); avisar('Instalada. Cierra esta pestaña y ábrela desde su icono.'); });

/** Pide al navegador que no borre los datos cuando le falte espacio. */
export const asegurar = () => navigator.storage?.persist?.().catch(() => {});

/** Cómo ponerla en la pantalla de inicio. Va antes de subir nada: en iPhone, lo subido en Safari no pasa a la aplicación. */
export function instalar() {
  if (instalada()) return null;
  return h('div.zona-s.izq', {}, h('h2', {}, 'Primero, instálala en tu móvil'),
    h('p', {}, APPLE ? 'Hazlo antes de subir nada. En iPhone, lo que subas aquí no pasa a la aplicación instalada, y Safari puede borrar los datos de las webs que no abres en una semana.'
      : 'Así se abre como cualquier aplicación, también sin conexión, y el navegador no borrará tus datos.'),
    h('button.boton.pri.instalar-b', { type: 'button', hidden: !ofrecida, onclick: async () => { await ofrecida?.prompt(); } }, 'Instalar ahora'),
    h('ol.pasos', {}, (APPLE ? ['Abre esta página en Safari.', 'Pulsa Compartir, el cuadrado con una flecha hacia arriba. Puede estar en el menú de los tres puntos.', 'Elige «Añadir a pantalla de inicio».', 'Ábrela desde el icono y sube allí tu extracto.']
      : ['Abre el menú de Chrome, los tres puntos de arriba.', 'Elige «Añadir a pantalla de inicio» o «Instalar aplicación».', 'Ábrela desde el icono y sube tu extracto.']).map((t) => h('li', {}, h('span', {}, t)))));
}

const HOY = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
export async function copiaFuera(recargar) {
  const d = await intentar(() => pedir('copia'));
  if (!d || !(await entregar(`yosa-copia-${HOY()}.json`, JSON.stringify(d), 'application/json'))) return;
  if (await intentar(() => enviar('copia_fuera'))) { avisar('Copia guardada fuera de la aplicación.'); recargar(); }
}
/** ¿Hace más de un mes que no guardas una copia fuera del móvil? */
export const faltaCopia = (E) => !E.vacio && (!E.ajustes.copia_fuera || (new Date(E.hoy) - new Date(E.ajustes.copia_fuera)) / 864e5 > 30);

export const copiasMovil = (E, recargar, elegir) => h('div', {},
  h('p', { estilo: { marginBottom: '14px' } }, 'Tus datos están solo en este móvil. Si lo pierdes o quitas la aplicación, se van con él. Guarda una copia de vez en cuando en Archivos, en Drive o en tu ordenador.'),
  h('div.opc', { estilo: { marginBottom: '12px' } }, h('button.boton.pri', { type: 'button', disabled: E.vacio, onclick: () => copiaFuera(recargar) }, 'Guardar copia'), h('button.boton', { type: 'button', onclick: elegir }, 'Recuperar una copia')),
  h('p.suave.peq', { estilo: { marginBottom: '20px' } }, `${E.ajustes.copia_fuera ? `La última la guardaste el ${fecha(E.ajustes.copia_fuera)}.` : 'Todavía no has guardado ninguna.'} También sirve una copia hecha en el ordenador: trae todo lo que ya habías aclarado.`));
