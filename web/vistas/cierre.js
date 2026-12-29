// Cierre mensual: el mes en una página, comparado con el anterior y con lo normal.
import { h, pedir, eur, eur0, pct, dinero, signo, fecha, fechaCorta, mesLargo, titulo, tabla, td, tdr, mayus, nombreCat } from '../util.js';
import { barras, cascada, lineas } from '../graficos.js';
import { cifras, enlaceMov, sinCubrir } from './comun.js';
import { botonGuardar } from './informe.js';

export default async function cierre({ E, q, recargar }) {
  const c = await pedir('cierre', { mes: q.mes });
  const i = c.meses.indexOf(c.mes);
  const paso = (m, t, e) => h('button', { type: 'button', 'aria-label': e, disabled: !m, onclick: () => { location.hash = `#/informes/cierre?mes=${m}`; } }, t);
  return h('div.pila', {},
    h('div', { estilo: { display: 'flex', flexWrap: 'wrap', gap: '12px 24px', alignItems: 'center', justifyContent: 'space-between' } },
      h('div.paso', {}, paso(c.meses[i - 1], '‹', 'Mes anterior'), h('b', { estilo: { fontSize: '20px', minWidth: '180px' } }, mayus(mesLargo(c.mes))), paso(c.meses[i + 1], '›', 'Mes siguiente')),
      botonGuardar(E, c.informe, recargar)),
    sinCubrir(c.huecos),
    !c.completo && h('p.nota-c', {}, `Este mes no ha terminado en tus datos: llegan hasta el ${fecha(c.hasta)}.`),
    // La primera conclusión repite el aviso de arriba; en el informe guardado sí hace falta
    cuerpo(E, c.huecos.length ? { ...c, conclusiones: c.conclusiones.slice(1) } : c));
}

export function cuerpo(E, c) {
  const periodo = { desde: c.desde, hasta: c.hasta }, dias = c.dias, n = Math.max(dias.total, dias.anterior.length);
  const hay = c.comparados.length > 0, ref = c.comparados.length > 2 ? 'Lo normal' : 'Meses anteriores';
  const lista = Array.from({ length: n }, (_, k) => k + 1);
  return h('div.pila', {},
    h('ul.dichos', {}, c.conclusiones.map((t) => h('li', {}, t))),
    cifras(['Ingresos', eur0(c.ingresos), c.sueldo ? `tu sueldo es ${eur0(c.sueldo)}` : null],
      ['Gastos', eur0(c.gastos), hay ? `${ref.toLowerCase()}: ${eur0(c.gastos_media)}` : 'primer mes con datos'],
      ['Ahorro', dinero(c.ahorro, eur0), c.ingresos <= 0 ? 'sin ingresos este mes' : c.ahorro < 0 ? 'has gastado más de lo ingresado' : `el ${pct(c.ahorro / c.ingresos)} de lo ingresado`],
      ['Patrimonio', eur0(c.patrimonio), `${signo(c.patrimonio - c.patrimonio_antes, eur0)} este mes`]),
    h('div.dos', {},
      h('section', {}, titulo('Cada categoría frente a lo normal', 'La barra es lo gastado este mes. La raya negra es la media de los meses anteriores (hasta seis). Si pusiste un límite en Presupuesto, es la raya roja.'),
        barras(c.categorias.filter((f) => f.gastado > 0 || f.media > 0).map((f) => ({ nombre: f.nombre, valor: f.gastado, marca: f.media == null ? null : Math.max(0, f.media), limite: f.limite, enlace: enlaceMov({ cat: f.id }, periodo) })), { marca: ref })),
      h('section', {}, titulo('Ritmo de gasto', 'Lo que llevabas gastado cada día del mes. Si la línea va por encima de la del mes anterior, ibas más rápido.'),
        lineas({ etiquetas: lista.map(String), titulos: lista.map((x) => `Día ${x}`), nombreEje: 'Día', alto: 260,
          series: [...(dias.anterior.length ? [{ nombre: 'Mes anterior', color: 'var(--tinta-2)', guion: true, valores: lista.map((x) => dias.anterior[x - 1] ?? null) }] : []), { nombre: mayus(mesLargo(c.mes)), color: 'var(--s2)', valores: lista.map((x) => dias.este[x - 1] ?? null) }] }))),
    h('section', {}, titulo('Por qué ha cambiado tu patrimonio'), cascada({ inicial: c.puente.inicial, final: c.puente.final, pasos: c.puente.pasos, nombres: ['Al empezar', 'Al terminar'] })),
    h('div.dos', {},
      h('section', {}, titulo('Los gastos más grandes'), tabla(['Día', 'Dónde', { der: 'Importe' }], c.mayores.map((m) => h('tr', {}, h('td.suave', {}, fechaCorta(m.fecha)), td(m.nombre, h('span.suave.peq', { estilo: { display: 'block' } }, nombreCat(E, m.cat))), tdr(eur(m.importe)))))),
      h('section', {}, titulo('Lo que has apartado'), tabla(['Destino', { der: 'Importe' }], [
        ['Fondos de reserva', c.reservado], ['Inversiones', c.invertido]].map(([t, v]) => h('tr', {}, td(t), tdr(v ? eur(v) : h('span.suave', {}, 'nada'))))),
      h('p.suave.peq', { estilo: { marginTop: '10px' } }, 'En negativo, dinero que has sacado de ahí para usarlo.'))));
}
