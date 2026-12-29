import { h, enviar, fecha, intentar, avisar } from '../util.js';

export default function bienvenida({ E, elegir, recargar }) {
  const copia = E.copia.ultima;
  const recuperar = async () => { if (await intentar(() => enviar('copia_restaurar', { archivo: copia.archivo }))) { avisar('Aquí tienes todo como lo dejaste.'); recargar(); } };
  return h('div.inicio', {},
    h('h1', {}, copia ? 'Tus datos siguen aquí' : 'Tus finanzas, con la seriedad de una empresa'),
    copia && h('div.zona-s', {},
      h('h2', {}, `He encontrado una copia del ${fecha(copia.fecha)}, ${copia.hora}`),
      h('p.suave', {}, 'Con tus movimientos, categorías, vehículos y planes.'),
      h('button.boton.pri', { type: 'button', onclick: recuperar }, 'Recuperarla')),
    h('div.zona-s', {},
      h('h2', {}, copia ? 'O empieza con un extracto de Revolut' : 'Arrastra aquí tu extracto de Revolut'),
      h('p.suave', {}, 'CSV o Excel. Se queda en tu ordenador.'),
      h('button.boton', { type: 'button', clase: copia ? '' : 'pri', onclick: elegir }, 'Elegir archivo')),
    h('div', {}, h('h2', { estilo: { marginBottom: '12px' } }, 'Cómo conseguirlo'),
      h('ol.pasos', {},
        h('li', {}, h('span', {}, 'En Revolut, pide el extracto consolidado («Consolidated statement»), con todos los productos y en inglés.')),
        h('li', {}, h('span', {}, 'Elige el periodo. Que empiece siempre antes de donde acaban tus datos: los movimientos repetidos no se duplican.')),
        h('li', {}, h('span', {}, 'Descárgalo en CSV y suéltalo aquí.')))));
}
