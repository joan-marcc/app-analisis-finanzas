import { h } from '../util.js';

export default function bienvenida({ elegir }) {
  return h('div.inicio', {},
    h('h1', {}, 'Tus finanzas, con la seriedad de una empresa'),
    h('div.zona-s', {},
      h('h2', {}, 'Arrastra aquí tu extracto de Revolut'),
      h('p.suave', {}, 'CSV o Excel. Se queda en tu ordenador.'),
      h('button.boton.pri', { type: 'button', onclick: elegir }, 'Elegir archivo')),
    h('div', {}, h('h2', { estilo: { marginBottom: '12px' } }, 'Cómo conseguirlo'),
      h('ol.pasos', {},
        h('li', {}, h('span', {}, 'En Revolut, pide el extracto consolidado («Consolidated statement»), con todos los productos y en inglés.')),
        h('li', {}, h('span', {}, 'Elige el periodo. Lo más cómodo es siempre del 1 de enero a hoy: los movimientos repetidos no se duplican.')),
        h('li', {}, h('span', {}, 'Descárgalo en CSV y suéltalo aquí.')))));
}
