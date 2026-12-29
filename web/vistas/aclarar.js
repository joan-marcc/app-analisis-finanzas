// Bandeja «Por aclarar»: aquí decides lo que la aplicación no puede saber.
import { h, pedir, enviar, eur, fecha, fechaCorta, titulo, pestanas, segmentado, selectorCategoria, avisar, intentar, plural, apunte, nombreCat, dialogo, tabla, td, tdr } from '../util.js';
import { abrirFicha, cambiar } from './ficha.js';
import calidad from './calidad.js';
import rapido from './rapido.js';

let modo = 'uno';

export default async function aclarar(ctx) {
  const { E, sub, cabecera, titulo: nombre, recargar } = ctx, pestana = sub === 'calidad' ? sub : 'pendientes';
  const menu = pestanas('aclarar', [['pendientes', 'Por aclarar', E.revisar], ['calidad', 'Control de calidad']], pestana);
  if (pestana === 'calidad') return [cabecera(nombre), menu, await calidad(ctx)];
  const d = await pedir('revisar');
  const vacia = !d.entradas.length && !d.personas.length && !d.comercios.length && !d.propias.length;
  if (vacia) return [cabecera(nombre), menu, h('div.vacio', {}, h('h2', {}, 'Todo aclarado'), h('p', {}, 'Cada movimiento tiene su categoría. Cuando subas el próximo extracto, lo dudoso aparecerá aquí.'))];
  const ver = segmentado([['uno', 'De uno en uno'], ['lista', 'Todo en una lista']], modo, (v) => { modo = v; recargar(); }, 'Cómo verlo');
  const propuestas = [...d.entradas, ...d.personas].filter((m) => m.propuesta);
  const barra = h('div.barra-a', {}, ver, propuestas.length > 1 && h('button.boton', { type: 'button', onclick: () => aceptar(E, propuestas, recargar) }, `Aceptar ${propuestas.length} propuestas`));
  if (modo === 'uno') return [cabecera(nombre), menu, barra, rapido(E, d, recargar)];
  return [cabecera(nombre), menu, barra, h('div.pila', {},
    d.propias.length > 0 && h('section', {}, titulo('Dinero entre tus propias cuentas', 'Te lo has enviado a ti mismo, o ha vuelto. No es un gasto ni un ingreso: solo cambia de sitio. Di a qué cuenta va y se recordará para las próximas veces.'),
      h('div.tarjetas', {}, d.propias.map((m) => propia(E, m, recargar)))),
    d.entradas.length > 0 && h('section', {}, titulo('¿De dónde sale este dinero?', 'Un ingreso de verdad aumenta lo que ganas. Si alguien te devuelve su parte de una cena, no has ganado nada: gastaste menos en esa cena. Por eso importa distinguirlos.'),
      h('div.tarjetas', {}, d.entradas.map((m) => entrada(E, m, recargar)))),
    d.personas.length > 0 && h('section', {}, titulo('Dinero que has enviado o sacado', 'Pagos a personas y retiradas de cajero de importe alto. Mientras no digas otra cosa, los Bizum cuentan como «Planes con gente».'),
      h('div', {}, d.personas.map((m) => fila(E, m, recargar, [m.id])))),
    d.comercios.length > 0 && h('section', {}, titulo('Comercios que no conozco', 'Elige una categoría y se aplicará a todas las compras en ese comercio, también a las futuras.', gemini(d, recargar)),
      h('div', {}, d.comercios.map((m) => fila(E, m, recargar, m.ids, true)))))];
}

/** Aplica de golpe lo que decidiste en casos iguales, enseñando antes qué va a hacer. */
function aceptar(E, lista, recargar) {
  dialogo({ titulo: 'Propuestas según lo que ya decidiste' }, (cerrar) => {
    const casillas = lista.map((m) => h('input', { type: 'checkbox', marcado: true, 'aria-label': m.nombre }));
    return h('div.form', {}, h('p.suave', {}, 'Son casos iguales a otros que ya aclaraste: la misma persona o el mismo importe. Quita los que no.'),
      tabla(['', 'Movimiento', 'Será', { der: 'Importe' }], lista.map((m, i) => h('tr', {}, td(casillas[i]), td(m.nombre, h('span.suave.peq', { estilo: { display: 'block' } }, fecha(m.fecha))), td(nombreCat(E, m.propuesta.cat)), tdr(apunte(m.importe))))),
      h('div.d-pie', {}, h('button.boton.pri', { type: 'button', onclick: async () => {
        const grupos = {}, total = { antes: [], reglas: [], reglas_previas: [] };
        lista.forEach((m, i) => { if (casillas[i].checked) (grupos[m.propuesta.cat] ??= []).push(m.id); });
        for (const [cat, ids] of Object.entries(grupos)) { const r = await intentar(() => enviar('movimiento', { ids, cat })); if (r) for (const k of Object.keys(total)) total[k].push(...r[k]); }
        cerrar();
        avisar(`${plural(total.antes.length, 'movimiento aclarado', 'movimientos aclarados')}.`, { accion: 'Deshacer', alPulsar: async () => { await intentar(() => enviar('deshacer', total)); recargar(); } });
        recargar();
      } }, 'Aplicar')));
  });
}

const DESTINOS = [['inv.fondos', 'Fondos indexados'], ['inv.otros', 'Otra inversión'], ['tsp.anual', 'Fondo de gastos anuales'], ['tsp.emergencia', 'Fondo de emergencia'], ['tsp.ahorro', 'Otros ahorros'], ['tsp.propias', 'Mi cuenta en otro banco']];
function propia(E, m, recargar) {
  return h('article.aclara', {},
    h('div', {}, h('strong', {}, eur(m.importe)), h('div.suave.peq', {}, `${m.nombre}, ${fecha(m.fecha)}`)),
    h('div', {}, h('p.suave.peq', { estilo: { marginBottom: '6px' } }, m.importe < 0 ? '¿A dónde ha ido?' : '¿De dónde vuelve?'),
      h('div.opc', {}, DESTINOS.map(([cat, t]) => h('button.boton', { type: 'button', clase: cat === m.cat && cat !== 'tsp.propias' ? 'sug' : '', onclick: () => cambiar({ ids: [m.id], cat, siempre: true }, `Apuntado en ${nombreCat(E, cat)}. Lo recordaré.`, recargar) }, t)))));
}

function entrada(E, m, recargar) {
  const ids = [m.id];
  const poner = (datos, texto) => () => cambiar({ ids, ...datos }, texto, recargar);
  // Si el extracto normal dijo quién es, tu familia o quien te paga un trabajo se recuerda
  const quien = m.detalle ? { siempre: true } : {}, fin = m.detalle ? ' Lo recordaré para esta persona.' : '';
  const s = m.sugerido;
  return h('article.aclara', {},
    h('div', {}, h('strong', {}, eur(m.importe)), h('div.suave.peq', {}, `${m.nombre}, ${fecha(m.fecha)}`)),
    h('div.opc', {},
      s && h('button.boton.sug', { type: 'button', onclick: poner({ enlace: s.id }, 'Se resta de ese gasto.') }, `Me devuelven «${s.nombre}» (${eur(-s.importe)}, ${fechaCorta(s.fecha)})`),
      h('button.boton', { type: 'button', onclick: poner({ cat: 'ing.familia', ...quien }, `Apuntado como ayuda familiar.${fin}`) }, 'Mi familia'),
      h('button.boton', { type: 'button', onclick: poner({ cat: 'ing.trabajos', ...quien }, `Apuntado como ingreso.${fin}`) }, 'Un trabajo'),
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
  if (!d.gemini.activo) return h('a.peq', { href: '#/ajustes/clasificacion' }, 'Conectar Gemini para que lo haga solo');
  if (!d.gemini.pendientes) return null;
  const b = h('button.boton', { type: 'button', onclick: async () => {
    b.disabled = true; b.textContent = 'Preguntando…';
    const r = await intentar(() => enviar('gemini', { otra_vez: true }));
    if (r) avisar(r.resueltos ? `Gemini ha reconocido ${r.resueltos} de ${plural(r.preguntados, 'comercio', 'comercios')}.` : 'Gemini no reconoce ninguno de estos comercios.', r.resueltos ? { accion: 'Comprobar', alPulsar: () => { location.hash = '#/aclarar/calidad'; } } : {});
    recargar();
  } }, 'Preguntar a Gemini');
  return b;
}
