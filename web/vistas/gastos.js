import { h, anadir, pedir, eur, eur0, pct, mesEje, mesLargo, titulo, pestanas, segmentado, tabla, td, tdr, fecha, nombreCat } from '../util.js';
import { barras, columnas } from '../graficos.js';
import { cifras, enlaceMov, observaciones, sinCubrir } from './comun.js';
import viajes from './viajes.js';

let vista = 'caja', elegida = null;

export default async function gastos(ctx) {
  const { E, sub, periodo, cabecera, titulo: nombre, recargar } = ctx;
  const pestana = ['categorias', 'critica', 'viajes'].includes(sub) ? sub : 'categorias';
  const menu = pestanas('gastos', [['categorias', 'Por categoría'], ['critica', 'Revisión y cuotas'], ['viajes', 'Viajes y proyectos']], pestana);
  if (pestana === 'viajes') return [cabecera(nombre, { conPeriodo: true }), menu, await viajes(ctx)];
  const g = await pedir('gastos', { ...periodo, vista });
  const criterio = segmentado([['caja', 'Según se paga'], ['devengo', 'Repartiendo anuales']], vista, (v) => { vista = v; recargar(); }, 'Criterio');
  const cab = cabecera(nombre, { conPeriodo: true, dcha: criterio });
  if (!g.categorias.length) return [cab, menu, h('p.vacio', {}, 'No hay gastos en este periodo.')];
  return [cab, menu, sinCubrir(E.huecos, periodo), h('div.pila', {}, resumenGasto(g), pestana === 'critica' ? critica(E, g, periodo) : [porCategoria(g, periodo), frenteAlAnterior(g.comparado), !g.comparado && periodo.anual && h('p.suave.peq', {}, 'Cuando haya datos de un año antes, aquí verás la comparación mes a mes.')])];
}

export function resumenGasto(g) {
  const n = g.meses.length, difiere = g.previo ? (g.total - g.previo) / g.previo : null;
  return cifras(
    ['Has gastado', eur0(g.total), difiere != null ? `${difiere >= 0 ? '+' : '−'}${pct(Math.abs(difiere))} ${g.comparado ? 'frente a los mismos meses del año anterior' : 'frente al periodo anterior'}` : `${eur0(g.total / n)} al mes de media`],
    ['De cada 100 € de sueldo', g.ingreso_mensual ? eur0(100 * 100 * (g.total / n) / g.ingreso_mensual) : '–', g.ingreso_mensual ? `se irían a este ritmo de gasto (sueldo: ${eur0(g.ingreso_mensual)})` : 'indica tu sueldo en Ajustes'],
    ['Imprescindible', pct(g.esencial / g.total), `${eur0(g.esencial)} en gasolina, súper, salud…`],
    ['Comprometido', pct(g.fijo / g.total), `${eur0(g.fijo)} en cuotas y pagos anuales`]);
}

/** El mismo periodo, un año antes: mes a mes y por categoría. */
export function frenteAlAnterior(c) {
  if (!c) return null;
  const a = c.desde.slice(0, 4), b = c.hasta.slice(0, 4), antes = a === b ? a : `${a}–${b}`, suma = (l) => l.reduce((t, x) => t + x, 0);
  const hoy = suma(c.ahora.gastos), entonces = suma(c.antes.gastos), dif = hoy - entonces;
  const cambios = c.grupos.map((g) => ({ ...g, dif: g.ahora - g.antes })).sort((x, y) => Math.abs(y.dif) - Math.abs(x.dif)).filter((g) => g.dif).slice(0, 8);
  return h('section', {}, titulo('Frente al año anterior', 'Compara los mismos días de los dos años. Si el año no ha terminado, del anterior solo se cuenta hasta la misma fecha.'),
    h('p', { estilo: { marginBottom: '14px' } }, `Has gastado ${eur(hoy)}; en las mismas fechas de ${antes}, ${eur(entonces)}. `, h('strong', {}, dif ? `${eur(Math.abs(dif))} ${dif > 0 ? 'más' : 'menos'}.` : 'Lo mismo.'), c.incompleto ? ' Faltan días en alguno de los dos años, así que es aproximado.' : ''),
    h('div.dos', {}, columnas({ etiquetas: mesEje(c.meses).map((m) => m.slice(0, 3)), titulos: c.meses.map(mesLargo), alto: 240, series: [{ nombre: 'Un año antes', color: 'var(--apagado)', valores: c.antes.gastos }, { nombre: 'Ahora', color: 'var(--s1)', valores: c.ahora.gastos }] }),
      tabla(['Lo que más cambia', { der: antes }, { der: 'Ahora' }, { der: 'Cambio' }], cambios.map((g) => h('tr', {}, td(g.nombre), tdr(eur0(g.antes)), tdr(eur0(g.ahora)), tdr(h('span.n', { clase: g.dif > 0 ? 'neg' : 'pos' }, `${g.dif > 0 ? '+' : ''}${eur0(g.dif)}`)))))));
}

const totalPorMes = (g) => g.meses.map((_, i) => g.categorias.reduce((t, x) => t + x.serie[i], 0));
const grafica = (g, nombre, valores, total) => columnas({ etiquetas: mesEje(g.meses), titulos: g.meses.map(mesLargo), series: [{ nombre, color: 'var(--s1)', valores }], modo: 'pila', alto: 220, referencia: { nombre: 'Media', valor: Math.round(total / g.meses.length) } });
const dondeGastas = (lista, periodo, cab) => tabla([cab, { der: 'Veces' }, { der: 'Media' }, { der: 'Total' }],
  lista.map((k) => h('tr', {}, td(h('a', { href: enlaceMov({ clave: k.clave }, periodo) }, k.nombre)), tdr(k.veces), tdr(eur(k.comprado / Math.max(1, k.veces))), tdr(eur(k.total)))));

function porCategoria(g, periodo) {
  const n = g.meses.length, cats = g.categorias, max = Math.max(...cats.map((c) => c.total), 1);
  if (!cats.some((c) => c.id === elegida)) elegida = null;
  const detalle = h('div');
  const botones = new Map();
  const cambio = (c) => {
    if (c.previo == null || !c.previo) return null;
    const x = (c.total - c.previo) / c.previo;
    return Math.abs(x) < 0.05 ? 'igual que antes' : `${x > 0 ? '▲' : '▼'} antes ${eur0(c.previo)}`;
  };
  const elegir = (id) => {
    elegida = id;
    botones.forEach((b, k) => { b.setAttribute('aria-pressed', String(k === id)); b.querySelector('.barra')?.classList.toggle('gris', !!id && k !== id); });
    pintarDetalle();
  };
  const lista = h('div.rank', {}, cats.map((c) => {
    const b = h('button', { type: 'button', onclick: () => elegir(elegida === c.id ? null : c.id) },
      h('span', {}, c.nombre, ' ', h('span.cambio', {}, cambio(c))), h('span.n', {}, eur(c.total), ' ', c.total > 0 && h('span.suave', {}, pct(c.total / g.total))),
      c.total > 0 && h('div.barra', { estilo: { width: `${Math.max(0, 100 * c.total / max)}%` } }));
    botones.set(c.id, b);
    return b;
  }));

  function pintarDetalle() {
    const c = cats.find((x) => x.id === elegida);
    detalle.replaceChildren();
    anadir(detalle, [
      titulo(c ? c.nombre : 'Todos los gastos', null, c && h('button.enlace', { type: 'button', onclick: () => elegir(null) }, 'Ver todos')),
      n > 1 && grafica(g, c ? c.nombre : 'Gasto total', c ? c.serie : totalPorMes(g), c ? c.total : g.total),
      c && h('div', { estilo: { marginTop: '20px' } }, barras(c.hijas.filter((x) => x.total > 0).map((x) => ({ nombre: x.nombre, valor: x.total, nota: n > 1 ? `${eur0(x.total / n)} al mes` : null, enlace: enlaceMov({ cat: x.id }, periodo) })), { valor: 'Gasto', etiqueta: 'Subcategorías' })),
      h('div', { estilo: { marginTop: '24px' } }, dondeGastas(g.comercios.filter((k) => (!c || k.grupo === c.id) && k.total > 0).slice(0, 10), periodo, c ? 'Dónde' : 'Dónde gastas más'))]);
  }
  elegir(elegida);
  return h('div.dos.a', {}, h('section', {}, titulo('Por categoría', 'Pulsa una categoría para ver cómo evoluciona y en qué comercios gastas. Las devoluciones y los Bizum que te devuelven un gasto ya están restados.'), lista), h('section', {}, detalle));
}

export function critica(E, g, periodo) {
  const activos = g.recurrentes.filter((r) => r.activo), anual = activos.reduce((t, r) => t + r.importe * 12, 0);
  return h('div.dos', {},
    h('section', {}, titulo('Revisión crítica', 'Lo que señalaría un director financiero exigente. Cada frase lleva su gráfica: una barra por mes del periodo.'),
      g.revision.length ? observaciones(g.revision, periodo, g.meses) : h('p.vacio', {}, 'Nada que señalar en este periodo.')),
    h('section', {}, titulo('Cuotas y suscripciones', 'Pagos que se repiten cada mes por un importe parecido. Se detectan solos a partir del tercer mes.'),
      activos.length ? [
        barras(activos.map((r) => ({ nombre: r.nombre, valor: r.importe * 12, nota: 'al año' })), { valor: 'Al año', etiqueta: 'Coste anual de cada cuota' }),
        h('div', { estilo: { marginTop: '22px' } }, tabla(['Cuota', { der: 'Al mes' }, { der: 'De tu sueldo' }], [...activos.map((r) => h('tr', {}, td(r.nombre, h('span.suave.peq', { estilo: { display: 'block' } }, `${nombreCat(E, r.cat)}, último cobro el ${fecha(r.ultimo)}`)), tdr(eur(r.importe)), tdr(g.ingreso_mensual ? pct(r.importe / g.ingreso_mensual, 1) : '–'))),
          h('tr.total', {}, td('Total'), tdr(eur(anual / 12)), tdr(g.ingreso_mensual ? pct(anual / 12 / g.ingreso_mensual, 1) : '–'))]))]
        : h('p.vacio', {}, 'No hay ninguna cuota mensual activa.')));
}

/** Versión fija para un informe guardado: todo a la vista, sin nada que pulsar. */
export function fijo(E, g, periodo) {
  const n = g.meses.length;
  return h('div.pila', {}, resumenGasto(g),
    h('section', {}, titulo('Por categoría'), barras(g.categorias.filter((c) => c.total > 0).map((c) => ({ nombre: c.nombre, valor: c.total, nota: pct(c.total / g.total) })), { valor: 'Gasto', etiqueta: 'Gasto por categoría' })),
    n > 1 && h('section', {}, titulo('Gasto de cada mes'), grafica(g, 'Gasto total', totalPorMes(g), g.total)),
    frenteAlAnterior(g.comparado),
    h('section', {}, titulo('Dónde gastas más'), dondeGastas(g.comercios.filter((k) => k.total > 0).slice(0, 15), periodo, 'Comercio o persona')),
    critica(E, g, periodo));
}
