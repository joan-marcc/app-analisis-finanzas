// Viajes y proyectos: los detectados por la aplicación y los que ya has confirmado.
import { h, pedir, enviar, eur, eur0, pct, fecha, fechaCorta, titulo, intentar, avisar, plural, num, nombreCat } from '../util.js';
import { barras, reparto } from '../graficos.js';
import { COLORES, enlaceMov } from './comun.js';
import { cambiar } from './ficha.js';

export default async function viajes({ E, periodo, recargar }) {
  const d = await pedir('viajes', periodo);
  return h('div.pila', {},
    d.propuestos.length > 0 && h('section', {}, titulo('Viajes que he detectado', 'Un viaje se reparte por muchas categorías: vuelo, comida, taxis, efectivo. Marca lo que sea del viaje y sabrás cuánto costó de verdad. Las categorías no cambian.'),
      h('div.pila', { estilo: { gap: '20px' } }, d.propuestos.map((p) => propuesto(E, p, recargar)))),
    confirmados(d, periodo));
}

function propuesto(E, p, recargar) {
  const nombre = h('input', { valor: p.nombre, 'aria-label': 'Nombre del viaje', estilo: { fontWeight: 600, maxWidth: '280px' } });
  const total = h('strong', { estilo: { fontSize: '26px', letterSpacing: '-.02em' } });
  const elegidos = new Set(p.filas.filter((m) => m.marcado).map((m) => m.id));
  const sumar = () => { total.textContent = eur(-p.filas.filter((m) => elegidos.has(m.id)).reduce((t, m) => t + m.importe, 0)); };
  const fila = (m) => {
    const c = h('input', { type: 'checkbox', marcado: m.marcado, onchange: () => { if (c.checked) elegidos.add(m.id); else elegidos.delete(m.id); sumar(); } });
    return h('label', {}, c, h('span.suave', {}, fechaCorta(m.fecha)), h('span', {}, m.nombre, ' ', h('span.suave.peq', {}, nombreCat(E, m.cat))), h('span.n', {}, eur(m.importe)), !m.marcado && h('small', {}, m.porque));
  };
  sumar();
  return h('article.viaje', {},
    h('div.titulo', { estilo: { margin: 0, alignItems: 'center' } }, nombre, h('div', {}, total, h('span.suave', {}, `  del ${fechaCorta(p.desde)} al ${fecha(p.hasta)}`))),
    h('div.elige', {}, p.filas.map(fila)),
    h('div.opc', {},
      h('button.boton.pri', { type: 'button', onclick: async () => {
        if (!nombre.value.trim() || !elegidos.size) return avisar('Ponle nombre y marca al menos un movimiento.', { mal: true });
        await cambiar({ ids: [...elegidos], etiqueta: nombre.value.trim() }, `«${nombre.value.trim()}» guardado con ${plural(elegidos.size, 'movimiento', 'movimientos')}.`, recargar);
      } }, 'Guardar viaje'),
      h('button.boton', { type: 'button', onclick: async () => { if (await intentar(() => enviar('viaje_ignorar', { id: p.id }))) recargar(); } }, 'No es un viaje')));
}

export function confirmados(d, periodo) {
  const vs = d.etiquetados;
  if (!vs.length) return h('p.vacio', {}, d.propuestos?.length ? 'Cuando guardes un viaje, aquí verás su coste por categoría y por día.' : 'No hay viajes ni proyectos en este periodo. También puedes crear uno a mano: en Movimientos, marca varios y ponles la misma etiqueta.');
  const total = vs.reduce((t, v) => t + v.total, 0);
  // Cada categoría lleva el mismo color en todos los viajes: las cinco que más suman; el resto, «Otros»
  const suma = {};
  vs.forEach((v) => v.partes.forEach((p) => { suma[p.id] = (suma[p.id] || 0) + p.valor; }));
  const orden = Object.keys(suma).sort((a, b) => suma[b] - suma[a]).slice(0, 5);
  const partes = (v) => [...orden.map((id, i) => ({ ...(v.partes.find((p) => p.id === id) || { valor: 0 }), color: COLORES[i], oscuro: i === 3 })),
    { nombre: 'Otros', valor: v.partes.filter((p) => !orden.includes(p.id)).reduce((t, p) => t + p.valor, 0), color: COLORES[5], oscuro: true }];
  return h('section', {}, titulo('Lo que costaron de verdad'),
    d.gastos > 0 && h('p', { estilo: { marginBottom: '18px' } }, `Suman ${eur(total)}, el ${pct(total / d.gastos)} de todo tu gasto en este periodo.`),
    vs.length > 1 && h('div', { estilo: { marginBottom: '30px' } }, barras([...vs].sort((a, b) => b.total - a.total).map((v) => ({ nombre: v.nombre, valor: v.total, nota: `${eur0(v.al_dia)} al día` })), { valor: 'Coste', etiqueta: 'Coste de cada viaje' })),
    h('div.pila', {}, vs.map((v) => h('article', {},
      h('div.titulo', {}, h('h3', { estilo: { fontSize: '17px' } }, v.nombre), h('a.peq', { href: enlaceMov({ etiqueta: v.nombre }, periodo) }, `Ver ${plural(v.n, 'movimiento', 'movimientos')}`)),
      h('p', { estilo: { marginBottom: '12px' } }, h('strong', {}, eur(v.total)), v.dias > 1 ? ` en ${num(v.dias)} días (${fechaCorta(v.desde)} a ${fecha(v.hasta)}), ${eur(v.al_dia)} al día` : ` el ${fecha(v.desde)}`),
      reparto(partes(v), `Reparto de ${v.nombre}`)))));
}
