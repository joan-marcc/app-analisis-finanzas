import { h, pedir, eur, eur0, pct, signo, dinero, fecha, mesCorto, mesEje, mesLargo, titulo, conAyuda, num, plural } from '../util.js';
import { barras, columnas, linea, tramo } from '../graficos.js';
import { cifras, concentrado, enlaceMov, observaciones, pago, porGrupo, provisional } from './comun.js';

/** Lo que queda por hacer para poder fiarse de las cifras. */
function tareas(E, r) {
  const t = r.tareas, lista = [];
  const poner = (texto, detalle, accion, ruta) => lista.push(h('li', {}, h('span', {}, h('strong', {}, texto), detalle && h('span.suave', {}, ` ${detalle}`)), h('a', { href: ruta }, accion)));
  if (E.revisar) poner(plural(E.revisar, 'movimiento por aclarar', 'movimientos por aclarar'), 'Bizum, efectivo y comercios que no conozco.', 'Aclarar', '#/aclarar');
  if (t.viajes.length) poner(`${plural(t.viajes.length, 'viaje detectado', 'viajes detectados')}: ${t.viajes.join(', ')}`, t.viajes.length > 1 ? 'Confírmalos para ver su coste real.' : 'Confírmalo para ver su coste real.', 'Ver', '#/gastos/viajes');
  if (t.desacuerdos) poner(plural(t.desacuerdos, 'comercio en duda', 'comercios en duda'), 'Gemini no está de acuerdo con su categoría.', 'Revisar', '#/aclarar/calidad');
  else if (t.calidad.por_confirmar) poner(plural(t.calidad.por_confirmar, 'comercio clasificado solo', 'comercios clasificados solos'), 'Nadie ha comprobado aún su categoría.', 'Revisar', '#/aclarar/calidad');
  if (E.sin_cerrar.length) poner(plural(E.sin_cerrar.length, 'mes terminado sin informe', 'meses terminados sin informe'), E.sin_cerrar.length === 1 ? mesLargo(E.sin_cerrar[0]) : null, 'Cerrar', '#/informes/guardados');
  if (E.copia.error) poner('La copia de seguridad ha fallado.', E.copia.error, 'Arreglar', '#/ajustes/datos');
  return lista.length ? h('section', {}, titulo('Lo que tienes pendiente'), h('ul.tareas', {}, lista)) : null;
}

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
          barras(r.categorias.filter((c) => c.total > 0).map((c) => ({ nombre: c.nombre, valor: c.total, nota: pct(c.total / r.total_gastos), enlace: enlaceMov({ cat: c.id }, periodo) })), { valor: 'Gasto', etiqueta: 'Gasto por categoría' }))),
      tareas(E, r),
      h('div.dos', {},
        h('section', {}, titulo('Para ser crítico', null, h('a.peq', { href: '#/gastos/critica' }, 'Ver todo')),
          r.revision.length ? observaciones(r.revision, periodo, r.meses) : h('p.vacio', {}, 'Nada que señalar en este periodo.')),
        h('section', {}, titulo('Próximos pagos anuales', null, h('a.peq', { href: '#/plan/fondos' }, 'Planificar')),
          r.proximos.length ? [h('table', {}, h('tbody', {}, r.proximos.map((c) => h('tr', {}, h('td', {}, c.nombre), h('td.suave', {}, pago(c)), h('td.der', {}, eur(c.importe)))))),
            h('p', { estilo: { marginTop: '12px' } }, 'Aparta ', h('strong', {}, eur(r.cuota)), ' al mes y ninguno te pillará por sorpresa.')]
            : h('p.vacio', {}, 'Añade tus pagos anuales, como el seguro de la moto, y te diré cuánto apartar cada mes.')))),
  ];
}
