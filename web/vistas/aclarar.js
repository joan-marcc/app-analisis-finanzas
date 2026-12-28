// Bandeja «Por aclarar»: aquí decides lo que la aplicación no puede saber.
import { h, pedir, enviar, eur, fecha, fechaCorta, titulo, selectorCategoria, avisar, intentar, plural, apunte, nombreCat } from '../util.js';
import { abrirFicha, cambiar } from './ficha.js';

export default async function aclarar({ E, cabecera, titulo: nombre, recargar }) {
  const d = await pedir('revisar');
  const vacia = !d.entradas.length && !d.personas.length && !d.comercios.length;
  if (vacia) return [cabecera(nombre), h('div.vacio', {}, h('h2', {}, 'Todo aclarado'), h('p', {}, 'Cada movimiento tiene su categoría. Cuando subas el próximo extracto, lo dudoso aparecerá aquí.'))];
  return [cabecera(nombre), h('div.pila', {},
    d.entradas.length > 0 && h('section', {}, titulo('¿De dónde sale este dinero?', 'Un ingreso de verdad aumenta lo que ganas. Si alguien te devuelve su parte de una cena, no has ganado nada: gastaste menos en esa cena. Por eso importa distinguirlos.'),
      h('div.tarjetas', {}, d.entradas.map((m) => entrada(E, m, recargar)))),
    d.personas.length > 0 && h('section', {}, titulo('Dinero que has enviado o sacado', 'Pagos a personas y retiradas de cajero de importe alto. Mientras no digas otra cosa, los Bizum cuentan como «Planes con gente».'),
      h('div', {}, d.personas.map((m) => fila(E, m, recargar, [m.id])))),
    d.comercios.length > 0 && h('section', {}, titulo('Comercios que no conozco', 'Elige una categoría y se aplicará a todas las compras en ese comercio, también a las futuras.', gemini(d, recargar)),
      h('div', {}, d.comercios.map((m) => fila(E, m, recargar, m.ids, true)))))];
}

function entrada(E, m, recargar) {
  const ids = [m.id];
  const poner = (datos, texto) => () => cambiar({ ids, ...datos }, texto, recargar);
  const s = m.sugerido;
  return h('article.aclara', {},
    h('div', {}, h('strong', {}, eur(m.importe)), h('div.suave.peq', {}, `${m.nombre}, ${fecha(m.fecha)}`)),
    h('div.opc', {},
      s && h('button.boton.sug', { type: 'button', onclick: poner({ enlace: s.id }, 'Se resta de ese gasto.') }, `Me devuelven «${s.nombre}» (${eur(-s.importe)}, ${fechaCorta(s.fecha)})`),
      h('button.boton', { type: 'button', onclick: poner({ cat: 'ing.familia' }, 'Apuntado como ayuda familiar.') }, 'Mi familia'),
      h('button.boton', { type: 'button', onclick: poner({ cat: 'ing.trabajos' }, 'Apuntado como ingreso.') }, 'Un trabajo'),
      h('button.boton', { type: 'button', onclick: poner({ cat: 'ing.ventas' }, 'Apuntado como venta.') }, 'Una venta'),
      h('button.boton', { type: 'button', onclick: poner({ cat: 'oci.amigos' }, 'Se resta de tus planes con gente.') }, 'Reparto de gastos'),
      h('button.boton', { type: 'button', onclick: poner({ cat: 'tsp.propias' }, 'No cuenta como ingreso.') }, 'Dinero mío'),
      h('button.boton', { type: 'button', onclick: () => abrirFicha(E, m.id, recargar) }, 'Otra cosa…')));
}

function fila(E, m, recargar, ids, comercio = false) {
  const s = selectorCategoria(E, comercio ? '' : m.cat, { vacio: 'Elige una categoría', 'aria-label': `Categoría de ${m.nombre}` });
  const guardar = () => s.value && cambiar(comercio ? { ids, cat: s.value, siempre: true } : { ids, cat: s.value }, `«${m.nombre}» es ${nombreCat(E, s.value)}.`, recargar);
  s.addEventListener('change', guardar);
  return h('div.fila-c', {},
    h('div', {}, h('button.enlace', { type: 'button', estilo: { color: 'inherit', fontSize: '15px' }, onclick: () => abrirFicha(E, m.id, recargar) }, m.nombre), ' ', apunte(comercio ? m.total : m.importe),
      h('div.suave.peq', {}, comercio && m.veces > 1 ? `${plural(m.veces, 'vez', 'veces')}, la última el ${fecha(m.fecha)}` : fecha(m.fecha))),
    h('div.con-sufijo', {}, s, !comercio && h('button.boton', { type: 'button', onclick: guardar, 'aria-label': `Confirmar la categoría de ${m.nombre}` }, 'Bien')));
}

function gemini(d, recargar) {
  if (!d.gemini.activo) return h('a.peq', { href: '#/ajustes' }, 'Conectar Gemini para que lo haga solo');
  if (!d.gemini.pendientes) return null;
  const b = h('button.boton', { type: 'button', onclick: async () => {
    b.disabled = true; b.textContent = 'Preguntando…';
    const r = await intentar(() => enviar('gemini'));
    if (r) avisar(r.preguntados ? `Gemini ha reconocido ${r.resueltos} de ${plural(r.preguntados, 'comercio', 'comercios')}.` : 'Gemini ya ha visto estos comercios y no está seguro.');
    recargar();
  } }, 'Preguntar a Gemini');
  return b;
}
