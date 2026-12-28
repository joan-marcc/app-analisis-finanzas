import { h, pedir, eur, eur0, pct, signo, dinero, fecha, mesCorto, mesEje, mesLargo, titulo, conAyuda, num } from '../util.js';
import { columnas, linea, tramo } from '../graficos.js';
import { cifras, concentrado, enlaceMov, observaciones, pago, porGrupo, provisional } from './comun.js';

export default async function resumen({ E, periodo, cabecera, titulo: nombre }) {
  const r = await pedir('resumen', periodo);
  const b = r.balance, grupos = porGrupo(b), cambio = b.patrimonio - r.inicial;
  const tasa = r.ingresos > 0 ? r.ahorro / r.ingresos : null;
  const pend = r.entradas_pendientes;

  const etiqueta = h('p.suave', {}, `Patrimonio neto a ${fecha(b.fecha)} `);
  const izq = h('div', {}, etiqueta,
    h('p.grande', {}, eur(b.patrimonio)),
    h('p', {}, h('span', { clase: cambio < 0 ? 'neg' : 'pos' }, signo(cambio)), ` desde el ${fecha(r.evolucion[0].fecha)}`));
  conAyuda(etiqueta, izq, 'Es lo que te quedaría si vendieras todo lo que tienes y pagaras todo lo que debes. En una empresa se llama también «fondos propios»: es la cifra que mejor resume cómo vas.', 'patrimonio neto');

  const sinValor = b.partidas.filter((p) => p.grupo === 'vehiculos' && p.nota);
  const sinCoche = !b.partidas.some((p) => p.grupo === 'vehiculos') || sinValor.length > 0;

  return [
    cabecera(nombre, { conPeriodo: true }),
    provisional(pend.n, pend.importe),
    h('div.pila', {},
      h('section.heroe', {},
        h('div', {}, izq, h('div', { estilo: { marginTop: '24px' } }, tramo(grupos, 'Reparto de tu patrimonio')),
          h('ul.lista-l', {}, grupos.map((g) => h('li', {}, h('i.mues', { estilo: { background: g.color } }),
            h('span', {}, g.nombre, h('span.suave.peq', {}, g.partidas.filter((p) => p.valor).length > 1 ? `  ${g.partidas.filter((p) => p.valor).map((p) => p.nombre).join(', ')}` : '')),
            h('span.n', {}, eur(g.valor)), h('span.n.suave.der', { estilo: { width: '44px' } }, pct(g.valor / b.activo))))),
          sinCoche && h('p.peq', { estilo: { marginTop: '12px' } }, 'Tus vehículos todavía no cuentan. ', h('a', { href: '#/patrimonio' }, 'Indica cuánto valen'))),
        h('div', {}, titulo('Cómo ha evolucionado'),
          linea({ nombre: 'Patrimonio neto', alto: 270, desdeCero: true, puntos: r.evolucion.map((p, i) => ({ etiqueta: i === 0 ? 'Inicio' : mesCorto(p.fecha), titulo: fecha(p.fecha), valor: p.patrimonio })),
            nota: r.evolucion.some((p) => p.estimado) && 'Entre extractos, el valor de las inversiones es una estimación.' }),
          r.concentracion?.parte > 0.5 && concentrado(r.concentracion, true))),
      cifras(
        ['Ingresos', eur0(r.ingresos), pend.n ? `y ${eur0(pend.importe)} por aclarar` : `en ${periodo.texto}`],
        ['Gastos', eur0(r.gastos), `${eur0(r.gastos / r.meses.length)} al mes de media`],
        ['Ahorro', dinero(r.ahorro, eur0), tasa == null ? 'sin ingresos en el periodo' : tasa < 0 ? 'gastas más de lo que ingresas' : `guardas el ${pct(tasa)} de lo que ganas`],
        ['Colchón', r.colchon.meses_cubiertos == null ? '–' : `${num(r.colchon.meses_cubiertos, 1)} meses`, 'que podrías vivir solo del fondo de emergencia']),
      h('div.dos', {},
        h('section', {}, titulo('Ingresos y gastos'), columnas({
          etiquetas: mesEje(r.meses), titulos: r.meses.map(mesLargo),
          series: [{ nombre: 'Ingresos', color: 'var(--s1)', valores: r.ingresos_mes }, { nombre: 'Gastos', color: 'var(--s2)', valores: r.gastos_mes }] })),
        h('section', {}, titulo('En qué se va el dinero', null, h('a.peq', { href: '#/gastos' }, 'Analizar gastos')),
          h('div.rank', {}, r.categorias.filter((c) => c.total > 0).map((c) => h('div.fila', {},
            h('a', { href: enlaceMov({ cat: c.id }, periodo), estilo: { color: 'inherit', textDecoration: 'none' } }, c.nombre),
            h('span.n', {}, eur(c.total), ' ', h('span.suave', {}, pct(c.total / r.total_gastos))),
            h('div.barra', { estilo: { width: `${100 * c.total / r.categorias[0].total}%` } })))))),
      h('div.dos', {},
        h('section', {}, titulo('Para ser crítico', null, h('a.peq', { href: '#/gastos' }, 'Ver todo')),
          r.revision.length ? observaciones(r.revision, periodo) : h('p.vacio', {}, 'Nada que señalar en este periodo.')),
        h('section', {}, titulo('Próximos pagos anuales', null, h('a.peq', { href: '#/plan' }, 'Planificar')),
          r.proximos.length ? [h('table', {}, h('tbody', {}, r.proximos.map((c) => h('tr', {}, h('td', {}, c.nombre), h('td.suave', {}, pago(c)), h('td.der', {}, eur(c.importe)))))),
            h('p', { estilo: { marginTop: '12px' } }, 'Aparta ', h('strong', {}, eur(r.cuota)), ' al mes y ninguno te pillará por sorpresa.')]
            : h('p.vacio', {}, 'Añade tus pagos anuales, como el seguro de la moto, y te diré cuánto apartar cada mes.')))),
  ];
}
