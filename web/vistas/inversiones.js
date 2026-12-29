import { h, pedir, eur, eur0, mesEje, mesLargo, titulo, tabla, td, tdr, dinero, fecha } from '../util.js';
import { barras, columnas, reparto } from '../graficos.js';
import { cifras, concentrado } from './comun.js';
import { fondos } from './fondos.js';

const COLOR = { 'inv.acciones': 'var(--s1)', 'inv.cripto': 'var(--s2)', 'inv.fondos': 'var(--s3)', 'inv.otros': 'var(--s4)' };
const color = (id) => COLOR[id] || 'var(--s5)';

export default async function inversiones({ E, periodo, cabecera, titulo: nombre, recargar }) {
  return [cabecera(nombre, { conPeriodo: true }), cuerpo(await pedir('inversiones', periodo), E, recargar)];
}

export function cuerpo(d, E, recargar) {
  const aportado = d.destinos.reduce((t, x) => t + x.aportado, 0), retirado = d.destinos.reduce((t, x) => t + x.retirado, 0);
  const neto = aportado - retirado, valor = d.valor.reduce((t, p) => t + Math.max(0, p.valor), 0);
  const series = d.destinos.map((x) => ({ nombre: x.nombre, color: color(x.id), valores: x.entra.map((v, i) => v - x.sale[i]) }));
  const conMov = d.meses.map((m, i) => i).filter((i) => d.destinos.some((x) => x.entra[i] || x.sale[i]));

  const partes = d.valor.filter((p) => p.valor > 0).map((p) => ({ nombre: p.nombre, valor: p.valor, color: color({ acciones: 'inv.acciones', cripto: 'inv.cripto' }[p.id] || (p.id.startsWith('if:') ? 'inv.fondos' : p.id.replace('aporte:', ''))) }));
  // Los fondos comparten color: se enseñan juntos para no parecer cinco cosas iguales
  const suyos = partes.filter((p) => p.color === color('inv.fondos')), juntas = suyos.length > 1 ? [...partes.filter((p) => !suyos.includes(p)), { nombre: 'Fondos indexados', valor: suyos.reduce((t, p) => t + p.valor, 0), color: color('inv.fondos'), nota: suyos.map((p) => p.nombre).join(', ') }] : partes;
  return h('div.pila', {},
      cifras(
        ['Has puesto', eur0(aportado), 'comprando acciones, cripto o fondos'],
        ['Has sacado', eur0(retirado), 'vendiendo'],
        ['Dinero nuevo invertido', dinero(neto, eur0), neto < 0 ? 'has sacado más de lo que has puesto' : 'lo que de verdad ha salido de tu bolsillo'],
        ['Hoy valen', eur0(valor), `a ${fecha(d.balance.fecha)}`]),
      !d.destinos.length ? h('p.vacio', {}, 'No hay movimientos de inversión en este periodo.') : [
        h('section', {}, titulo('A dónde va cada mes', 'Hacia arriba, dinero que entra en cada inversión. Hacia abajo, dinero que sale al vender. Si vendes cripto y compras acciones el mismo mes, verás una barra en cada sentido: cambias de sitio el dinero, no inviertes más.'),
          columnas({ etiquetas: mesEje(d.meses), titulos: d.meses.map(mesLargo), series, modo: 'pila', alto: 270 })),
        h('section', {}, titulo('Mes a mes'), tabla(['Mes', ...d.destinos.map((x) => ({ der: x.nombre })), { der: 'Dinero nuevo' }],
          [...conMov.map((i) => h('tr', {}, td(mesLargo(d.meses[i])), d.destinos.map((x) => tdr(x.entra[i] || x.sale[i] ? dinero(x.entra[i] - x.sale[i]) : h('span.suave', {}, '–'))), tdr(dinero(d.destinos.reduce((t, x) => t + x.entra[i] - x.sale[i], 0))))),
            h('tr.total', {}, td('Total'), d.destinos.map((x) => tdr(dinero(x.aportado - x.retirado))), tdr(dinero(neto)))]))],
      (recargar || d.fondos.length > 0) && fondos(E, d, recargar),
      h('div.dos', {},
        h('section', {}, titulo('Qué has comprado y vendido', 'Importes de compra y de venta según Revolut. No es tu ganancia: solo dónde has metido el dinero.'),
          d.activos.length ? [barras(d.activos.filter((a) => a.comprado > 0).map((a) => ({ nombre: `${a.simbolo} (${a.producto === 'cripto' ? 'cripto' : 'acción'})`, valor: a.comprado, color: color(`inv.${a.producto}`), nota: a.vendido ? `y vendido ${eur(a.vendido)}` : null })), { valor: 'Comprado', etiqueta: 'Compras por activo' }),
            d.activos.some((a) => !a.comprado && a.vendido) && h('p.suave.peq', { estilo: { marginTop: '10px' } }, `Solo has vendido: ${d.activos.filter((a) => !a.comprado && a.vendido).map((a) => `${a.simbolo} (${eur(a.vendido)})`).join(', ')}.`)]
            : h('p.vacio', {}, 'Sin operaciones en este periodo.'),
          d.dividendos > 0 && h('p.suave.peq', { estilo: { marginTop: '10px' } }, `Además has cobrado ${eur(d.dividendos)} en dividendos, que se quedan en la cuenta de inversión.`)),
        h('section', {}, titulo('Dónde está ahora', 'Acciones y cripto, según tu último extracto de Revolut. Los fondos, según el último archivo de MyInvestor que subiste.'),
          juntas.length ? reparto(juntas, 'Reparto de tus inversiones') : h('p.vacio', {}, 'No tienes dinero invertido en esta fecha.'),
          d.concentracion?.parte > 0.5 && concentrado(d.concentracion))));
}
