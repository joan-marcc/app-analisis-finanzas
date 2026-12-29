// Piezas que comparten varias pantallas.
import { h, eur, fecha, fechaCorta, mesLargo, pct } from '../util.js';
import { leyenda, mini, tramo } from '../graficos.js';

export const GRUPOS = [
  ['inversiones', 'Inversiones', 'var(--s1)'], ['vehiculos', 'Vehículos', 'var(--s2)'],
  ['efectivo', 'Cuenta corriente', 'var(--s3)'], ['reservas', 'Fondos de reserva', 'var(--s4)', true],
  ['otros', 'Otros bienes', 'var(--s5)'],
];
export const COLORES = ['var(--s1)', 'var(--s2)', 'var(--s3)', 'var(--s4)', 'var(--s5)', 'var(--apagado)'];
/** Suma las partidas del balance por grupo, en el orden y color fijos de cada uno. */
export function porGrupo(balance) {
  return GRUPOS.map(([id, nombre, color, oscuro]) => ({
    id, nombre, color, oscuro, valor: balance.partidas.filter((p) => p.grupo === id).reduce((t, p) => t + p.valor, 0),
    partidas: balance.partidas.filter((p) => p.grupo === id),
  })).filter((g) => g.valor || g.partidas.some((p) => p.valor));
}
export function cifras(...celdas) {
  return h('dl.cifras', {}, celdas.map(([nombre, valor, nota]) => h('div', {}, h('dt', {}, nombre), h('dd', {}, valor), nota && h('dd', { estilo: { fontSize: 'inherit', fontWeight: 400, letterSpacing: 0, whiteSpace: 'normal' } }, h('small', {}, nota)))));
}
/** Reparte colores a una lista de partes: las cinco primeras, el resto se junta en «Otros». */
export function colorear(partes) {
  const cinco = partes.slice(0, 5).map((p, i) => ({ ...p, color: COLORES[i], oscuro: i === 3 }));
  const resto = partes.slice(5).reduce((t, p) => t + p.valor, 0);
  return resto > 0 ? [...cinco, { nombre: 'Otros', valor: resto, color: COLORES[5], oscuro: true }] : cinco;
}
/** Lista de observaciones críticas: cada una con su prueba en gráfica y enlace a los movimientos. */
export function observaciones(lista, periodo, meses = []) {
  return h('ul.obs', {}, lista.map((o) => h('li', {}, h('h3', {}, o.titulo),
    o.filtro ? h('a.peq', { href: enlaceMov(o.filtro, periodo) }, 'Ver movimientos') : h('span'), h('p', {}, o.texto),
    o.serie && meses.length > 1 && mini(o.serie, meses.map(mesLargo)),
    o.partes?.length > 1 && [tramo(colorear(o.partes), o.titulo), leyenda(colorear(o.partes))])));
}
export const enlaceMov = (filtro, periodo) => `#/movimientos?${new URLSearchParams({ ...filtro, desde: periodo.desde, hasta: periodo.hasta })}`;

/** Aviso de días que no cubre ningún extracto. `lista`: [[desde, hasta]] */
export function sinCubrir(lista, periodo) {
  const suyos = periodo ? lista.filter(([a, b]) => a <= periodo.hasta && b >= periodo.desde) : lista;
  if (!suyos.length) return null;
  const dias = suyos.map(([a, b]) => (a === b ? `el ${fecha(a)}` : `del ${fecha(a)} al ${fecha(b)}`)).join(' y ');
  return h('div.franja', {}, h('p', {}, h('strong', {}, `Faltan movimientos ${dias}. `), 'Ningún extracto cubre esos días, así que ingresos, gastos y ahorro no están completos. Sube uno que empiece antes.'),
    h('a.boton', { href: '#/ajustes/datos' }, 'Ver extractos'));
}

/** Aviso de que las cifras son provisionales mientras haya entradas sin explicar. */
export function provisional(n, importe) {
  if (!n) return null;
  return h('div.franja', {}, h('p', {}, h('strong', {}, `${n} ${n === 1 ? 'entrada' : 'entradas'} por aclarar (${eur(importe)}). `),
    'Revolut no dice quién te envía los Bizum. Hasta que indiques cuáles son ingresos, tu ahorro sale más bajo de lo real.'),
  h('a.boton', { href: '#/aclarar' }, 'Aclarar'));
}
/** Aviso de concentración: demasiado dinero dependiendo de una sola cosa. */
export function concentrado(c, dePatrimonio) {
  const donde = c.simbolo ? ` y casi todo en un solo activo, ${c.simbolo}` : '';
  return h('p.nota-c', { estilo: { marginTop: '14px' } }, `El ${pct(c.parte)} de tu dinero, sin contar vehículos, está en «${c.nombre}»${donde}. `,
    dePatrimonio ? 'Si cae, cae casi todo tu patrimonio.' : 'Una empresa lo llamaría riesgo de concentración: repartir en más sitios suaviza las caídas.');
}
export const pago = (c) => `${fechaCorta(c.proxima)} ${c.proxima.slice(0, 4)}`;
