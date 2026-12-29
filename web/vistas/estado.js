import { h, pedir, eur, eur0, pct, signo, dinero, fecha, mesEje, mesLargo, titulo, pestanas, segmentado, tabla, td, tdr, num } from '../util.js';
import { cascada, columnas } from '../graficos.js';
import { cifras, GRUPOS, provisional, sinCubrir } from './comun.js';

let vista = 'caja', porMeses = false;
const abiertos = new Set();
const suma = (s) => s.reduce((a, b) => a + b, 0);

export default async function estado({ E, sub, periodo, cabecera, titulo: nombre, recargar }) {
  const pestana = ['resultados', 'balance', 'caja'].includes(sub) ? sub : 'resultados';
  const d = await pedir('estados', { ...periodo, vista: pestana === 'resultados' ? vista : 'caja' });
  const cuerpo = { resultados, balance, caja }[pestana](d, recargar);
  const pend = d.resultados.pendiente.filter((x) => x > 0);
  return [
    cabecera(nombre, { conPeriodo: true }),
    pestanas('estado', [['resultados', 'Cuenta de resultados'], ['balance', 'Balance'], ['caja', 'Flujo de caja']], pestana),
    sinCubrir(E.huecos, periodo),
    pestana === 'resultados' && pend.length ? provisional2(d) : null,
    cuerpo,
  ];
}
function provisional2(d) {
  const f = d.caja.secciones.find((s) => s.id === 'pendiente')?.filas.find((x) => x.id === 'pen.entrada');
  return f ? provisional('Varias', f.valor) : null;
}

/** De lo que ingresas a lo que te queda, quitando cada categoría de gasto. */
function delIngresoAlAhorro(r) {
  const gastos = r.gastos.filter((g) => g.total < 0), grandes = gastos.slice(0, 6), resto = gastos.slice(6).reduce((t, g) => t + g.total, 0) + r.gastos.filter((g) => g.total > 0).reduce((t, g) => t + g.total, 0);
  return cascada({ inicial: suma(r.total_ingresos), final: suma(r.ahorro), nombres: ['Ingresos', 'Ahorro'], que: 'Total',
    pasos: [...grandes.map((g) => ({ nombre: g.nombre, valor: g.total })), ...(resto ? [{ nombre: 'El resto', valor: resto }] : [])] });
}

/** `recargar` ausente = versión fija para un informe guardado. */
export function resultados(d, recargar) {
  const r = d.resultados, n = r.meses.length, ing = suma(r.total_ingresos);
  const mesA = recargar && porMeses && n > 1;
  const cab = mesA ? ['', ...mesEje(r.meses).map((m) => ({ der: m })), { der: 'Total' }] : ['', { der: 'Total' }, { der: '% de ingresos' }, { der: 'Media al mes' }];
  const f = mesA ? eur0 : eur;
  // Los gastos se escriben en tinta normal: el rojo se reserva para cuando el resultado sale negativo
  const celdas = (serie, esResultado = false) => {
    const t = suma(serie), ver = esResultado ? dinero : (v, g = eur) => g(v), parte = t / ing;
    return mesA ? [...serie.map((v) => tdr(v ? ver(v, f) : h('span.suave', {}, '–'))), tdr(ver(t, f))]
      : [tdr(ver(t)), tdr(ing > 0 ? pct(esResultado ? parte : Math.abs(parte), 1) : '–'), tdr(ver(t / n))];
  };
  const ancho = mesA ? n + 2 : 4;
  const filas = [h('tr.secc', {}, h('th', { colspan: ancho }, 'Ingresos'))];
  for (const g of r.ingresos) for (const x of g.hijas) filas.push(h('tr', {}, td(x.nombre), celdas(x.serie)));
  if (!r.ingresos.length) filas.push(h('tr', {}, h('td.suave', { colspan: ancho }, 'Sin ingresos identificados')));
  filas.push(h('tr.sub', {}, td('Total ingresos'), celdas(r.total_ingresos)), h('tr.secc', {}, h('th', { colspan: ancho }, 'Gastos')));
  for (const g of r.gastos) {
    const hijas = g.hijas.map((x) => h('tr.hija', { hidden: !abiertos.has(g.id) }, td(x.nombre), celdas(x.serie)));
    const b = h('button.abre', { type: 'button', 'aria-expanded': String(abiertos.has(g.id)), onclick: () => {
      const abrir = !abiertos.has(g.id);
      if (abrir) abiertos.add(g.id); else abiertos.delete(g.id);
      b.setAttribute('aria-expanded', String(abrir));
      hijas.forEach((x) => { x.hidden = !abrir; });
    } }, g.nombre);
    filas.push(h('tr', {}, td(b), celdas(g.serie)), ...hijas);
  }
  filas.push(h('tr.sub', {}, td('Total gastos'), celdas(r.total_gastos)),
    h('tr.total', {}, td('Ahorro del periodo'), celdas(r.ahorro, true)));
  if (r.pendiente.some(Boolean)) filas.push(h('tr', {}, td(h('a', { href: '#/aclarar' }, 'Movimientos por aclarar')), celdas(r.pendiente)));
  if (r.depreciacion.some(Boolean)) filas.push(h('tr', {}, td('Depreciación de vehículos'), celdas(r.depreciacion)));
  if (r.pendiente.some(Boolean) || r.depreciacion.some(Boolean)) filas.push(h('tr.total', {}, td('Resultado final'), celdas(r.resultado, true)));

  const mensual = n > 1 && h('section', {}, titulo('Ingresos, gastos y ahorro de cada mes'), columnas({ etiquetas: mesEje(r.meses), titulos: r.meses.map(mesLargo),
      series: [{ nombre: 'Ingresos', color: 'var(--s1)', valores: r.total_ingresos }, { nombre: 'Gastos', color: 'var(--s2)', valores: r.total_gastos.map((x) => -x) }, { nombre: 'Ahorro', color: 'var(--s3)', valores: r.ahorro }] }));
  const escalera = r.gastos.length > 0 && h('section', {}, titulo('Del ingreso al ahorro', 'Empieza en lo que has ingresado y va quitando cada tipo de gasto. La última barra es lo que te ha quedado; si baja de cero, has gastado más de lo que ingresaste.'), delIngresoAlAhorro(r));
  return h('div.pila', {}, mensual, h('section', {},
    titulo('Cuenta de resultados', 'Lo que has ganado menos lo que has gastado. Si el ahorro es positivo, tu «empresa» da beneficios. Los traspasos y las inversiones no salen aquí porque ese dinero sigue siendo tuyo. La depreciación es lo que han perdido de valor tus vehículos: no sale de tu cuenta, pero te hace más pobre.',
      recargar && h('div', { estilo: { display: 'flex', gap: '10px', flexWrap: 'wrap' } },
        n > 1 && segmentado([[false, 'Totales'], [true, 'Mes a mes']], porMeses, (v) => { porMeses = v; recargar(); }, 'Detalle'),
        segmentado([['caja', 'Según se paga'], ['devengo', 'Repartiendo anuales']], vista, (v) => { vista = v; recargar(); }, 'Criterio'))),
    recargar && vista === 'devengo' && h('p.suave.peq', { estilo: { marginBottom: '10px', maxWidth: '72ch' } }, 'Cada pago anual de Planificación se reparte entre los 12 meses que cubre, así un mes con seguro no parece peor de lo que es. Los meses que caen después del periodo no se ven aquí.'),
    tabla(cab, filas, mesA ? { clase: 'meses' } : {})), escalera);
}

export function balance(d) {
  const b = d.balance, a = d.balance_inicial;
  const antes = Object.fromEntries(a.partidas.map((p) => [p.id, p.valor]));
  const f0 = fecha(a.fecha), f1 = fecha(b.fecha);
  const fila = (clase, nombre, v0, v1) => h(`tr${clase}`, {}, td(nombre), tdr(dinero(v0)), tdr(dinero(v1)), tdr(h('span.n', { clase: v1 - v0 < 0 ? 'neg' : '' }, signo(v1 - v0))));
  const filas = [h('tr.secc', {}, h('th', { colspan: 4 }, 'Lo que tienes (activo)'))];
  // De lo más disponible a lo menos, como en el balance de una empresa
  for (const [g, nombre] of [['efectivo', 'Disponible'], ['reservas', 'Fondos de reserva'], ['inversiones', 'Inversiones'], ['vehiculos', 'Vehículos'], ['otros', 'Otros bienes']]) {
    const suyas = b.partidas.filter((p) => p.grupo === g && (p.valor || antes[p.id] || p.nota));
    suyas.forEach((p, i) => filas.push(fila('', h('span', {}, p.nombre, i === 0 && suyas.length && h('span.suave.peq', {}, `  ${nombre}`), p.nota && h('span.suave.peq', { estilo: { display: 'block' } }, p.nota)), antes[p.id] || 0, p.valor)));
  }
  filas.push(fila('.sub', 'Total activo', a.activo, b.activo), h('tr.secc', {}, h('th', { colspan: 4 }, 'Lo que debes (pasivo)')));
  const deudas = b.partidas.filter((p) => p.grupo === 'deudas');
  if (deudas.length) filas.push(...deudas.map((p) => fila('', p.nombre, -(antes[p.id] || 0), -p.valor)));
  else filas.push(h('tr', {}, h('td.suave', { colspan: 4 }, 'No tienes deudas')));
  filas.push(fila('.sub', 'Total pasivo', a.pasivo, b.pasivo), fila('.total', 'Patrimonio neto', a.patrimonio, b.patrimonio));
  const valor = (...g) => b.partidas.filter((p) => g.includes(p.grupo)).reduce((t, p) => t + p.valor, 0);
  const c = d.colchon, ev = d.evolucion;
  // Las deudas quedan por debajo de cero; el resto, apilado con el color fijo de cada grupo
  const series = [...GRUPOS.map(([id, nombre, color]) => ({ nombre, color, valores: ev.map((p) => p.grupos[id] || 0) })), { nombre: 'Deudas', color: 'var(--apagado)', valores: ev.map((p) => p.grupos.deudas || 0) }].filter((s) => s.valores.some(Boolean));
  return h('div.pila', {},
    h('section', {}, titulo('Balance', 'Una foto de un día concreto: a un lado lo que tienes (activo), al otro lo que debes (pasivo). La diferencia es tuya: el patrimonio neto.'),
      tabla(['', { der: f0 }, { der: f1 }, { der: 'Cambio' }], filas)),
    ev.length > 2 && h('section', {}, titulo('De qué se compone, mes a mes'), columnas({ modo: 'pila', alto: 270, series,
      etiquetas: ev.map((p, i) => (i ? mesEje([p.fecha.slice(0, 7)])[0] : 'Inicio')), titulos: ev.map((p) => fecha(p.fecha)), nombreEje: 'Fecha' }),
      ev.some((p) => p.estimado) && h('p.suave.peq', {}, 'Entre extractos, el valor de las inversiones es una estimación.')),
    h('section', {}, titulo('Por qué ha cambiado tu patrimonio', 'Parte de lo que tenías al empezar el periodo y suma o resta cada causa hasta llegar a lo que tienes al final.'),
      cascada({ inicial: d.puente.inicial, final: d.puente.final, pasos: d.puente.pasos, nombres: ['Al empezar', 'Al terminar'] })),
    h('section', {}, titulo('Salud del balance'),
      cifras(
        ['Dinero disponible ya', eur0(valor('efectivo', 'reservas')), 'cuenta corriente y fondos de reserva'],
        ['Colchón', c.meses_cubiertos == null ? '–' : `${num(c.meses_cubiertos, 1)} meses`, `tu meta son ${c.meses_meta}`],
        ['Invertido', pct(valor('inversiones') / b.activo), 'de lo que tienes puede crecer (y caer)'],
        ['Pierde valor', pct(valor('vehiculos') / b.activo), 'de lo que tienes son vehículos'])));
}

export function caja(d) {
  const c = d.caja, filas = [h('tr.sub', {}, td(`Saldo al empezar (${fecha(d.desde)})`), tdr(dinero(c.inicial)))];
  for (const s of c.secciones) {
    filas.push(h('tr.secc', {}, h('th', { colspan: 2 }, s.nombre, h('span.suave', { estilo: { fontWeight: 400, fontSize: '13px' } }, `  ${s.ayuda}`))));
    filas.push(...s.filas.map((f) => h('tr', {}, td(f.nombre), tdr(eur(f.valor)))), h('tr.sub', {}, td('Subtotal'), tdr(s.id === 'actividad' ? dinero(s.total) : eur(s.total))));
  }
  filas.push(h('tr.total', {}, td(`Saldo al terminar (${fecha(d.hasta)})`), tdr(dinero(c.final))));
  return h('div.pila', {}, h('section', {}, titulo('Qué ha movido tu cuenta'), cascada({ inicial: c.inicial, final: c.final, pasos: c.secciones.map((s) => ({ nombre: s.nombre, valor: s.total })).filter((s) => s.valor), nombres: ['Saldo al empezar', 'Saldo al terminar'], que: 'Saldo' })),
    h('section', { estilo: { maxWidth: '760px' } },
    titulo('Flujo de caja', 'Todo lo que ha entrado y salido de tus cuentas corrientes, agrupado por motivo. Los traspasos entre ellas no salen. Cuadra al céntimo con los saldos. Sirve para ver de dónde sale el dinero que gastas: de tu sueldo, de tus ahorros o de vender inversiones.'),
    tabla(['', { der: 'Importe' }], filas)));
}
