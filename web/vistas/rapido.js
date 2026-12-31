// Aclarar de uno en uno: una pregunta, un número del teclado y a la siguiente.
import { h, eur, fecha, fechaCorta, nombreCat, plural, titulo } from '../util.js';
import { abrirFicha, cambiar } from './ficha.js';

const DESTINOS = [['tsp.propias', 'Mi cuenta en otro banco'], ['inv.fondos', 'Fondos indexados'], ['inv.otros', 'Otra inversión'], ['tsp.emergencia', 'Fondo de emergencia'], ['tsp.anual', 'Fondo de gastos anuales'], ['tsp.ahorro', 'Otros ahorros']];
const ENTRADA = [['ing.familia', 'Mi familia'], ['ing.trabajos', 'Un trabajo'], ['ing.ventas', 'Una venta'], ['oci.amigos', 'Su parte de un plan'], ['tsp.propias', 'Dinero mío']];
const PERSONA = [['oci.amigos', 'Un plan con gente'], ['com.fuera', 'Comida o cena'], ['via.otros', 'Un viaje'], ['otr.regalos', 'Un regalo'], ['cpr.online', 'Una compra'], ['tsp.propias', 'Era dinero mío']];
const CAJERO = [['efe.cajero', 'No me acuerdo'], ['via.otros', 'Un viaje'], ['com.fuera', 'Comida o cena'], ['oci.salidas', 'Salir'], ['cpr.online', 'Una compra']];
const COMERCIO = [['com.fuera', 'Bar o restaurante'], ['com.super', 'Supermercado'], ['com.caprichos', 'Panadería o capricho'], ['cpr.ropa', 'Ropa'], ['cpr.online', 'Compra online'], ['oci.salidas', 'Salir'], ['via.otros', 'Un viaje'], ['veh.parking', 'Parking o peaje']];
const PREGUNTA = { propia: (m) => (m.importe < 0 ? '¿A dónde ha ido este dinero tuyo?' : '¿De dónde vuelve este dinero tuyo?'), entrada: () => '¿De dónde sale este dinero?', persona: () => '¿Para qué era?', cajero: () => '¿En qué se gastó?', comercio: () => '¿Qué es este sitio?' };

const saltados = new Set();
let alTeclear = null, hechos = 0;
addEventListener('keydown', (e) => {
  if (!alTeclear || e.ctrlKey || e.metaKey || e.altKey || document.querySelector('dialog') || /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName)) return;
  alTeclear(e);
});
addEventListener('hashchange', () => { alTeclear = null; });

/** Todo lo pendiente en una sola cola, lo de más dinero primero. */
export function cola(d) {
  const clase = (m) => (m.cat === 'efe.cajero' ? 'cajero' : m.importe > 0 ? 'entrada' : 'persona');
  return [...d.propias.map((m) => ({ ...m, clase: 'propia' })), ...d.entradas.map((m) => ({ ...m, clase: 'entrada' })), ...d.personas.map((m) => ({ ...m, clase: clase(m) })),
    ...d.comercios.map((m) => ({ ...m, clase: 'comercio' }))].sort((a, b) => Math.abs(b.total || b.importe) - Math.abs(a.total || a.importe));
}

export default function rapido(E, d, recargar) {
  const todas = cola(d);
  let quedan = todas.filter((m) => !saltados.has(m.id));
  if (!quedan.length) { saltados.clear(); quedan = todas; }
  const m = quedan[0], comercio = m.clase === 'comercio', valor = m.total || m.importe;
  const otras = h('input', { type: 'checkbox' }), n = m.iguales.length;
  const persona = !comercio && (m.clase === 'propia' || m.detalle || m.clase === 'persona');

  const responder = (datos, texto) => async () => {
    alTeclear = null;
    const ids = comercio ? m.ids : [m.id, ...(otras.checked ? m.iguales : [])];
    hechos += 1;
    if (!(await cambiar({ ids, ...datos }, texto, recargar))) hechos -= 1;
  };
  const una = (cat, texto) => ({ texto, hacer: responder({ cat, siempre: comercio || m.clase === 'propia' || !!(m.detalle && cat.startsWith('ing.')) }, `«${m.nombre}» es ${nombreCat(E, cat)}.`) });
  const base = { propia: DESTINOS, entrada: ENTRADA, persona: PERSONA, cajero: CAJERO, comercio: COMERCIO }[m.clase];
  const p = m.propuesta, opciones = [];
  if (m.sugerido) opciones.push({ texto: `Me devuelven «${m.sugerido.nombre}» (${eur(-m.sugerido.importe)}, ${fechaCorta(m.sugerido.fecha)})`, hacer: responder({ enlace: m.sugerido.id }, 'Se resta de ese gasto.'), sug: true });
  if (p) opciones.push({ ...una(p.cat, `${base.find(([c]) => c === p.cat)?.[1] || nombreCat(E, p.cat)}, como ${p.veces === 1 ? 'la otra vez' : `las otras ${p.veces} veces`}`), sug: true });
  opciones.push(...base.filter(([c]) => c !== p?.cat).map(([c, t]) => una(c, t)));
  opciones.push({ texto: 'Otra cosa…', hacer: () => abrirFicha(E, m.id, recargar) });
  const saltar = () => { saltados.add(m.id); recargar(); };

  alTeclear = (e) => {
    const k = +e.key;
    if (k >= 1 && k <= Math.min(9, opciones.length)) { e.preventDefault(); opciones[k - 1].hacer(); } else if (e.key === 'ArrowRight' || e.key.toLowerCase() === 's') { e.preventDefault(); saltar(); } else if (e.key === '=' && n) otras.checked = !otras.checked;
  };
  const falta = todas.reduce((t, x) => t + Math.abs(x.total || x.importe), 0), total = hechos + todas.length;
  return h('section.rapido', {},
    h('div.avance', {}, h('div.medidor', { role: 'meter', 'aria-valuenow': hechos, 'aria-valuemin': 0, 'aria-valuemax': total, 'aria-label': 'Aclarados' }, h('i', { estilo: { width: `${100 * hechos / total}%` } })),
      h('span.suave.peq', {}, `${plural(todas.length, 'pendiente', 'pendientes')}, ${eur(falta)}. Primero los de más dinero.`)),
    h('article.pregunta', {},
      h('p.grande', {}, eur(valor)), h('p', {}, h('strong', {}, m.nombre), `, ${comercio && m.veces > 1 ? `${m.veces} veces, la última el ` : ''}${fecha(m.fecha)}`),
      m.original && m.original !== m.nombre && h('p.suave.peq', {}, `En el extracto: «${m.original}»`),
      m.cerca.length > 0 && !comercio && h('p.suave.peq', {}, 'Esos días también gastaste en ', m.cerca.map((x) => `${x.nombre} (${eur(-x.importe)}, ${fechaCorta(x.fecha)})`).join('; '), '.'),
      titulo(PREGUNTA[m.clase](m)),
      h('div.respuestas', {}, opciones.map((o, i) => h('button.boton', { type: 'button', clase: o.sug ? 'sug' : '', onclick: o.hacer }, i < 9 && h('kbd', {}, i + 1), h('span', {}, o.texto)))),
      n > 0 && !comercio && h('label.marca-c', {}, otras, h('span', {}, persona && m.clase !== 'propia' ? `Lo mismo para ${n === 1 ? 'el otro pago' : `los otros ${n} pagos`} de «${m.nombre}»` : `Lo mismo para ${n === 1 ? 'la otra' : `las otras ${n}`} de ${eur(m.importe)}`)),
      comercio && h('p.suave.peq', {}, 'Se recordará para todas las compras en este sitio.'),
      h('p', {}, h('button.enlace', { type: 'button', onclick: saltar }, 'Dejar para luego'), h('span.suave.peq.con-teclado', {}, '  También puedes usar los números del teclado, y la flecha → para saltar.'))));
}
