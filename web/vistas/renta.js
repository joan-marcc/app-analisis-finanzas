// Datos para la declaración de la renta: ventas, dividendos, intereses y pérdidas que te guardas.
import { h, pedir, eur, eur0, fecha, dinero, titulo, tabla, td, tdr, segmentado, plural, num } from '../util.js';
import { cascada, columnas } from '../graficos.js';
import { cifras } from './comun.js';

const MANUAL = 'https://sede.agenciatributaria.gob.es/Sede/ayuda/manuales-videos-folletos/manuales-practicos/irpf-2025/c11-ganancias-perdidas-patrimoniales/monedas-virtuales/compra-venta-monedas-virtuales-tributacion-inversor.html';
const MES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

export default async function renta({ q }) {
  const d = await pedir('renta', { anio: q.anio });
  return h('div.pila', {},
    h('div.barra-a', {}, d.anios.length > 1 ? segmentado(d.anios.map((a) => [a, String(a)]), d.anio, (a) => { location.hash = `#/informes/renta?anio=${a}`; }, 'Año') : h('b', { estilo: { fontSize: '20px' } }, `Año ${d.anio}`),
      d.ventas.length > 0 && h('button.boton', { type: 'button', onclick: () => descargar(d) }, 'Descargar ventas en CSV')),
    d.sin_detalle && h('p.nota-c', {}, 'Vuelve a subir tu extracto de este año: el detalle de las ventas se guarda desde la versión 1.2.'),
    d.avisos.map((a) => h('p.nota-c', { clase: a.id === 'fondos' ? '' : 'ojo' }, a.texto)),
    cuerpo(d),
    h('p.suave.peq', {}, 'Son tus cifras ordenadas, no la declaración. Tu nómina no sale aquí: Hacienda ya la tiene por tu empresa. Compáralas con tu borrador y, si dudas, pregunta a un asesor. ', h('a', { href: MANUAL, target: '_blank', rel: 'noreferrer' }, 'Qué dice Hacienda de las criptomonedas')));
}

export function cuerpo(d) {
  const suma = (k) => d.activos.reduce((t, a) => t + a[k], 0), guardado = d.guardas.reduce((t, g) => t + g.importe, 0);
  if (!d.ventas.length && !d.cobros.length && !guardado) return h('p.vacio', {}, `En ${d.anio} no has vendido inversiones ni cobrado intereses o dividendos.`);
  const frases = [
    d.ventas.length > 0 && (d.ganancias < 0 ? `Has perdido ${eur(-d.ganancias)} al vender inversiones. No pagas impuestos por ello, y te sirve para pagar menos más adelante.` : `Has ganado ${eur(d.ganancias)} al vender inversiones.`),
    ...d.pasos.map((p) => `${p.texto}: ${eur(p.importe)}.`),
    d.tributa > 0 ? `Tributarías por ${eur(d.tributa)} en la base del ahorro.` : 'No tributarías nada en la base del ahorro.',
    ...d.guardas.map((g) => `Te guardas ${eur(g.importe)} de pérdidas de ${g.anio}: puedes restarlas de ganancias hasta la renta de ${g.hasta}.`)].filter(Boolean);
  return h('div.pila', {},
    h('ul.dichos', {}, frases.map((t) => h('li', {}, t))),
    cifras(['Ganancia o pérdida', dinero(d.ganancias, eur0), `en ${plural(d.ventas.length, 'venta', 'ventas')}`], ['Intereses y dividendos', eur0(d.rendimientos), 'antes de retenciones'],
      ['Ya te han retenido', eur(d.retenciones), 'de intereses y dividendos'], ['Pérdidas guardadas', eur0(guardado), guardado ? 'para restar en los próximos años' : 'ninguna']),
    d.ventas.length > 0 && [
      h('section', {}, titulo('De dónde sale el resultado', 'Lo que cobraste al vender, menos lo que te costó comprar eso mismo, menos las comisiones.'),
        cascada({ inicial: suma('venta'), final: d.ganancias, nombres: ['Vendiste por', 'Resultado'], que: 'Importe', pasos: [{ nombre: 'Te había costado', valor: -suma('compra') }, { nombre: 'Comisiones', valor: -suma('comision') }].filter((p) => p.valor) })),
      h('div.dos', {},
        h('section', {}, titulo('Cuándo ganaste y perdiste'), columnas({ etiquetas: MES, titulos: MES.map((m) => `${m} ${d.anio}`), alto: 230,
          series: [{ nombre: 'Ganancia', color: 'var(--s1)', valores: d.por_mes.map((v) => Math.max(0, v)) }, { nombre: 'Pérdida', color: 'var(--s2)', valores: d.por_mes.map((v) => Math.min(0, v)) }], modo: 'pila' })),
        h('section', {}, titulo('Por cada activo'), tabla(['Activo', { der: 'Vendido' }, { der: 'Costó' }, { der: 'Comisión' }, { der: 'Resultado' }],
          [...d.activos.map((a) => h('tr', {}, td(a.simbolo, h('span.suave.peq', { estilo: { display: 'block' } }, `${d.nombres[a.producto]}, ${plural(a.n, 'venta', 'ventas')}`)), tdr(eur(a.venta)), tdr(eur(a.compra)), tdr(eur(a.comision)), tdr(dinero(a.resultado)))),
            h('tr.total', {}, td('Total'), tdr(eur(suma('venta'))), tdr(eur(suma('compra'))), tdr(eur(suma('comision'))), tdr(dinero(d.ganancias)))])))],
    d.cobros.length > 0 && h('section', {}, titulo('Intereses y dividendos', 'El bruto es lo que se declara. La retención es el impuesto que ya te han quitado: si es de España se descuenta de lo que pagas; si es de otro país, puede recuperarse una parte.'),
      tabla(['Concepto', { der: 'Bruto' }, { der: 'Retención' }], [...d.cobros.map((c) => h('tr', {}, td(c.nombre), tdr(eur(c.bruto)), tdr(eur(c.retencion)))), h('tr.total', {}, td('Total'), tdr(eur(d.rendimientos)), tdr(eur(d.retenciones)))])),
    d.ventas.length > 0 && h('section', {}, h('details', {}, h('summary', { estilo: { cursor: 'pointer', fontWeight: 600 } }, `Ver ${plural(d.ventas.length, 'venta', 'ventas')} una a una`),
      tabla(['Activo', 'Comprado', 'Vendido', { der: 'Unidades' }, { der: 'Venta' }, { der: 'Coste' }, { der: 'Comisión' }, { der: 'Resultado' }], d.ventas.map((v) => h('tr', {}, td(v.simbolo), td(v.compra_fecha ? fecha(v.compra_fecha) : '–'), td(fecha(v.fecha)), tdr(num(v.unidades, 8)), tdr(eur(v.venta)), tdr(eur(v.compra)), tdr(eur(v.comision)), tdr(dinero(v.resultado))))))));
}

function descargar(d) {
  const n = (c) => (c / 100).toFixed(2).replace('.', ',');
  const filas = [['Activo', 'Tipo', 'Fecha de compra', 'Fecha de venta', 'Unidades', 'Valor de venta', 'Valor de compra', 'Comisión', 'Resultado'],
    ...d.ventas.map((v) => [v.simbolo, d.nombres[v.producto], v.compra_fecha || '', v.fecha, String(v.unidades).replace('.', ','), n(v.venta), n(v.compra), n(v.comision), n(v.resultado)])];
  const texto = `\ufeff${filas.map((f) => f.map((c) => `"${String(c).replaceAll('"', '""')}"`).join(';')).join('\r\n')}`;
  const a = h('a', { href: URL.createObjectURL(new Blob([texto], { type: 'text/csv' })), download: `ventas-${d.anio}.csv` });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
