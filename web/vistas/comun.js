// Piezas que comparten varias pantallas.
import { h, eur, fechaCorta, pct } from '../util.js';

export const GRUPOS = [
  ['inversiones', 'Inversiones', 'var(--s1)'], ['vehiculos', 'Vehículos', 'var(--s2)'],
  ['efectivo', 'Cuenta corriente', 'var(--s3)'], ['reservas', 'Fondos de reserva', 'var(--s4)', true],
  ['otros', 'Otros bienes', 'var(--s5)'],
];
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
/** Lista de observaciones críticas, con enlace a los movimientos que las explican. */
export function observaciones(lista, periodo) {
  return h('ul.obs', {}, lista.map((o) => h('li', {}, h('h3', {}, o.titulo),
    o.filtro ? h('a.peq', { href: enlaceMov(o.filtro, periodo) }, 'Ver movimientos') : h('span'), h('p', {}, o.texto))));
}
export const enlaceMov = (filtro, periodo) => `#/movimientos?${new URLSearchParams({ ...filtro, desde: periodo.desde, hasta: periodo.hasta })}`;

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
