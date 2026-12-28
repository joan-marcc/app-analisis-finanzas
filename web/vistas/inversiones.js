import { h, pedir, eur, eur0, pct, mesEje, mesLargo, titulo, tabla, td, tdr, dinero, fecha } from '../util.js';
import { columnas } from '../graficos.js';
import { cifras, concentrado } from './comun.js';

const COLOR = { 'inv.acciones': 'var(--s1)', 'inv.cripto': 'var(--s2)', 'inv.fondos': 'var(--s3)', 'inv.otros': 'var(--s4)' };
const color = (id) => COLOR[id] || 'var(--s5)';

export default async function inversiones({ periodo, cabecera, titulo: nombre }) {
  const d = await pedir('inversiones', periodo);
  const aportado = d.destinos.reduce((t, x) => t + x.aportado, 0), retirado = d.destinos.reduce((t, x) => t + x.retirado, 0);
  const neto = aportado - retirado, valor = d.valor.reduce((t, p) => t + Math.max(0, p.valor), 0);
  const series = d.destinos.map((x) => ({ nombre: x.nombre, color: color(x.id), valores: x.entra.map((v, i) => v - x.sale[i]) }));
  const conMov = d.meses.map((m, i) => i).filter((i) => d.destinos.some((x) => x.entra[i] || x.sale[i]));

  return [
    cabecera(nombre, { conPeriodo: true }),
    h('div.pila', {},
      cifras(
        ['Has puesto', eur0(aportado), 'comprando acciones, cripto o fondos'],
        ['Has sacado', eur0(retirado), 'vendiendo'],
        ['Dinero nuevo invertido', dinero(neto, eur0), neto < 0 ? 'has sacado más de lo que has puesto' : 'lo que de verdad ha salido de tu bolsillo'],
        ['Hoy valen', eur0(valor), `según Revolut, a ${fecha(d.balance.fecha)}`]),
      !d.destinos.length ? h('p.vacio', {}, 'No hay movimientos de inversión en este periodo.') : [
        h('section', {}, titulo('A dónde va cada mes', 'Hacia arriba, dinero que entra en cada inversión. Hacia abajo, dinero que sale al vender. Si vendes cripto y compras acciones el mismo mes, verás una barra en cada sentido: cambias de sitio el dinero, no inviertes más.'),
          columnas({ etiquetas: mesEje(d.meses), titulos: d.meses.map(mesLargo), series, modo: 'pila', alto: 270 })),
        h('section', {}, titulo('Mes a mes'), tabla(['Mes', ...d.destinos.map((x) => ({ der: x.nombre })), { der: 'Dinero nuevo' }],
          [...conMov.map((i) => h('tr', {}, td(mesLargo(d.meses[i])), d.destinos.map((x) => tdr(x.entra[i] || x.sale[i] ? dinero(x.entra[i] - x.sale[i]) : h('span.suave', {}, '–'))), tdr(dinero(d.destinos.reduce((t, x) => t + x.entra[i] - x.sale[i], 0))))),
            h('tr.total', {}, td('Total'), d.destinos.map((x) => tdr(dinero(x.aportado - x.retirado))), tdr(dinero(neto)))]))],
      h('div.dos', {},
        h('section', {}, titulo('Qué has comprado y vendido', 'Importes de compra y de venta según Revolut. No es tu ganancia: solo dónde has metido el dinero.'),
          d.activos.length ? tabla(['Activo', { der: 'Comprado' }, { der: 'Vendido' }], d.activos.map((a) => h('tr', {}, td(a.simbolo, ' ', h('span.suave.peq', {}, a.producto === 'cripto' ? 'cripto' : 'acción')), tdr(eur(a.comprado)), tdr(a.vendido ? eur(a.vendido) : h('span.suave', {}, '–')))))
            : h('p.vacio', {}, 'Sin operaciones en este periodo.'),
          d.dividendos > 0 && h('p.suave.peq', { estilo: { marginTop: '10px' } }, `Además has cobrado ${eur(d.dividendos)} en dividendos, que se quedan en la cuenta de inversión.`)),
        h('section', {}, titulo('Dónde está ahora', 'Valor que informa Revolut en tu último extracto. Las cuentas de fuera, como MyInvestor, se añaden en Bienes y cuentas.'),
          tabla(['Cuenta', { der: 'Valor' }, { der: 'Parte' }], d.valor.map((p) => h('tr', {}, td(p.nombre), tdr(eur(p.valor)), tdr(valor ? pct(p.valor / valor) : '–')))),
          d.concentracion?.parte > 0.5 && concentrado(d.concentracion)))),
  ];
}
