import { h, anadir, pedir, eur, eur0, pct, mesEje, mesLargo, titulo, segmentado, tabla, td, tdr, fecha, nombreCat } from '../util.js';
import { columnas } from '../graficos.js';
import { cifras, enlaceMov, observaciones } from './comun.js';

let vista = 'caja', elegida = null;

export default async function gastos({ E, periodo, cabecera, titulo: nombre, recargar }) {
  const g = await pedir('gastos', { ...periodo, vista });
  const criterio = segmentado([['caja', 'Según se paga'], ['devengo', 'Repartiendo anuales']], vista, (v) => { vista = v; recargar(); }, 'Criterio');
  if (!g.categorias.length) return [cabecera(nombre, { conPeriodo: true }), h('p.vacio', {}, 'No hay gastos en este periodo.')];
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
    const total = g.meses.map((_, i) => cats.reduce((t, x) => t + x.serie[i], 0));
    const comercios = g.comercios.filter((k) => (!c || k.grupo === c.id) && k.total > 0).slice(0, 10);
    const series = [{ nombre: c ? c.nombre : 'Gasto total', color: 'var(--s1)', valores: c ? c.serie : total }];
    detalle.replaceChildren();
    anadir(detalle, [
      titulo(c ? c.nombre : 'Todos los gastos', null, c && h('button.enlace', { type: 'button', onclick: () => elegir(null) }, 'Ver todos')),
      n > 1 && columnas({ etiquetas: mesEje(g.meses), titulos: g.meses.map(mesLargo), series, modo: 'pila', alto: 220,
        referencia: { nombre: 'Media', valor: Math.round((c ? c.total : g.total) / n) } }),
      c && h('div', { estilo: { marginTop: '20px' } }, tabla(['Subcategoría', { der: 'Total' }, { der: 'Al mes' }], c.hijas.map((x) => h('tr', {}, td(h('a', { href: enlaceMov({ cat: x.id }, periodo) }, x.nombre)), tdr(eur(x.total)), tdr(eur(x.total / n)))))),
      h('div', { estilo: { marginTop: '24px' } }, tabla([c ? 'Dónde' : 'Dónde gastas más', { der: 'Veces' }, { der: 'Media' }, { der: 'Total' }],
        comercios.map((k) => h('tr', {}, td(h('a', { href: enlaceMov({ clave: k.clave }, periodo) }, k.nombre)), tdr(k.veces), tdr(eur(k.comprado / Math.max(1, k.veces))), tdr(eur(k.total))))))]);
  }
  elegir(elegida);

  const activos = g.recurrentes.filter((r) => r.activo);
  const difiere = g.previo ? (g.total - g.previo) / g.previo : null;
  return [
    cabecera(nombre, { conPeriodo: true, dcha: criterio }),
    h('div.pila', {},
      cifras(
        ['Has gastado', eur0(g.total), difiere != null ? `${difiere >= 0 ? '+' : '−'}${pct(Math.abs(difiere))} frente al periodo anterior` : `${eur0(g.total / n)} al mes de media`],
        ['De cada 100 € de sueldo', g.ingreso_mensual ? eur0(100 * 100 * (g.total / n) / g.ingreso_mensual) : '–', g.ingreso_mensual ? `se irían a este ritmo de gasto (sueldo: ${eur0(g.ingreso_mensual)})` : 'indica tu sueldo en Ajustes'],
        ['Imprescindible', pct(g.esencial / g.total), `${eur0(g.esencial)} en gasolina, súper, salud…`],
        ['Comprometido', pct(g.fijo / g.total), `${eur0(g.fijo)} en cuotas y pagos anuales`]),
      h('div.dos.a', {}, h('section', {}, titulo('Por categoría', 'Pulsa una categoría para ver cómo evoluciona y en qué comercios gastas. Las devoluciones y los Bizum que te devuelven un gasto ya están restados.'), lista), h('section', {}, detalle)),
      h('div.dos', {},
        h('section.bloque', {}, titulo('Revisión crítica'), g.revision.length ? observaciones(g.revision, periodo) : h('p.vacio', {}, 'Nada que señalar en este periodo.')),
        h('section.bloque', {}, titulo('Cuotas y suscripciones', 'Pagos que se repiten cada mes por un importe parecido. Se detectan solos a partir del tercer mes.'),
          activos.length ? tabla(['Cuota', { der: 'Al mes' }, { der: 'Al año' }, { der: 'De tu sueldo' }], activos.map((r) => h('tr', {}, td(r.nombre, h('span.suave.peq', { estilo: { display: 'block' } }, `${nombreCat(E, r.cat)}, último cobro el ${fecha(r.ultimo)}`)), tdr(eur(r.importe)), tdr(eur(r.importe * 12)), tdr(g.ingreso_mensual ? pct(r.importe / g.ingreso_mensual, 1) : '–'))))
            : h('p.vacio', {}, 'No hay ninguna cuota mensual activa.'),
          g.etiquetas.length > 0 && h('div', { estilo: { marginTop: '34px' } }, titulo('Viajes y proyectos', 'Suma de los movimientos que has marcado con la misma etiqueta.'),
            tabla(['Etiqueta', { der: 'Movimientos' }, { der: 'Coste' }], g.etiquetas.map((e) => h('tr', {}, td(h('a', { href: enlaceMov({ etiqueta: e.nombre }, periodo) }, e.nombre)), tdr(e.n), tdr(eur(e.total))))))))),
  ];
}
