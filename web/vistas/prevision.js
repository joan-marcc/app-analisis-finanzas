// Previsión: cómo irán tus cuentas los próximos meses, y qué pasa si cambias algo.
import { h, pedir, enviar, eur, eur0, signo, mesCorto, mesLargo, mesEje, fecha, titulo, segmentado, campo, intentar, avisar, aCentimos, aTexto, mayus } from '../util.js';
import { columnas, lineas } from '../graficos.js';
import { cifras, GRUPOS, sinCubrir } from './comun.js';

let medida = 'patrimonio';
const MEDIDAS = { patrimonio: ['Patrimonio', (p) => p.patrimonio], cuenta: ['Cuenta corriente', (p) => p.cuenta], emergencia: ['Fondo de emergencia', (p) => p.emergencia] };
const nombreMes = (p) => (p.mes === 'hoy' ? `Hoy (${fecha(p.fecha)})` : `Fin de ${mesLargo(p.mes)}`);
const ejes = (ps) => ps.map((p, i) => (i ? mesCorto(p.mes) + (p.mes.endsWith('-01') ? ` ${p.mes.slice(2, 4)}` : '') : 'Hoy'));
const pagos = (ps) => ps.map((p) => p.pagos.map((x) => ({ nombre: x.nombre, valor: eur(-x.importe) })));

/** Las dos gráficas de la previsión; también salen en los informes. */
export function graficas(d, { fijo = false, alCambiar } = {}) {
  const ps = d.tuyo.puntos, base = d.igual.puntos, m = fijo ? 'patrimonio' : medida, [nombre, leer] = MEDIDAS[m];
  const series = d.cambiado
    ? [{ nombre: 'Si sigues igual', color: 'var(--tinta-2)', valores: base.map(leer), guion: true }, { nombre: 'Con tus cambios', color: 'var(--s1)', valores: ps.map(leer) }]
    : [{ nombre, color: 'var(--s1)', valores: ps.map(leer) }];
  const grupo = { inversiones: (p) => p.inversiones, vehiculos: (p) => p.vehiculos, efectivo: (p) => p.cuenta, reservas: (p) => p.emergencia + p.anual + p.ahorro, otros: (p) => p.objetivos };
  return h('div.pila', {},
    h('section', {}, titulo(fijo ? 'Tu patrimonio los próximos meses' : 'Cómo irá', null, !fijo && segmentado(Object.entries(MEDIDAS).map(([k, [t]]) => [k, t]), medida, (v) => { medida = v; alCambiar(); }, 'Qué ver')),
      lineas({ etiquetas: ejes(ps), titulos: ps.map(nombreMes), series, alto: 270, notas: pagos(ps), referencia: m === 'emergencia' ? { nombre: 'Tu meta', valor: d.meta } : null })),
    h('section', {}, titulo('Dónde estará tu dinero'),
      columnas({ etiquetas: ejes(ps), titulos: ps.map(nombreMes), modo: 'pila', alto: 250,
        series: GRUPOS.filter(([id]) => grupo[id]).map(([id, n, color]) => ({ nombre: id === 'otros' ? 'Objetivos' : n, color, valores: ps.map(grupo[id]) })).filter((s) => s.valores.some(Boolean)) })));
}

export function conclusiones(d) {
  const { puntos: ps, hitos } = d.tuyo, fin = ps.at(-1), hoy = ps[0], base = d.igual.puntos.at(-1);
  const cuando = mesLargo(fin.mes), dif = fin.patrimonio - base.patrimonio;
  return h('ul.dichos', {},
    h('li', {}, `A finales de ${cuando} tendrías ${eur0(fin.patrimonio)}, ${eur0(Math.abs(fin.patrimonio - hoy.patrimonio))} ${fin.patrimonio >= hoy.patrimonio ? 'más' : 'menos'} que hoy.`),
    d.meta > 0 && h('li', {}, hitos.emergencia === 'ya' ? 'Tu fondo de emergencia ya está completo.' : hitos.emergencia ? `Completas el fondo de emergencia (${eur0(d.meta)}) en ${mesLargo(hitos.emergencia)}.` : `En este plazo no llegas a completar el fondo de emergencia (${eur0(d.meta)}).`),
    d.objetivos.map((o) => { const l = hitos.objetivos[o.id]; return h('li', {}, l === 'ya' ? `Ya tienes el dinero para «${o.nombre}».` : l ? `Reúnes ${eur0(o.importe)} para «${o.nombre}» en ${mesLargo(l)}${l > o.fecha.slice(0, 7) ? ', más tarde de lo que querías' : ''}.` : `En este plazo no reúnes ${eur0(o.importe)} para «${o.nombre}».`); }),
    hitos.en_rojo && h('li.neg', {}, `Tu cuenta corriente se quedaría en negativo en ${mesLargo(hitos.en_rojo)}.`),
    d.cambiado && dif !== 0 && h('li', {}, `Tus cambios suponen ${signo(dif, eur0)} frente a seguir igual.`));
}

export default async function prevision({ E, recargar }) {
  const d = await pedir('prevision');
  if (!d) return h('p.vacio', {}, 'Sube un extracto para poder calcularla.');
  if (!d.supuestos.sueldo) return h('p.nota-c', {}, 'Para hacer una previsión necesito tu sueldo mensual. ', h('a', { href: '#/ajustes' }, 'Indícalo en Ajustes'), '.');
  const s = d.supuestos, b = d.base;
  // Solo se guarda lo que difiere de tus datos: así, si tu sueldo cambia, la previsión también
  const guardar = async (cambio) => {
    const todo = { ...s, ...cambio }, datos = Object.fromEntries(Object.entries(todo).filter(([k, v]) => (k === 'puntuales' ? v.length : v !== b[k])));
    if (await intentar(() => enviar('prevision', datos))) recargar();
  };
  const euros = (k, texto, ayuda) => {
    const i = h('input', { valor: aTexto(s[k]), inputmode: 'decimal' });
    i.addEventListener('change', () => { const v = aCentimos(i.value || '0'); if (v == null || v < 0) avisar('Escribe un importe válido.', { mal: true }); else guardar({ [k]: v }); });
    return campo(texto, h('div.con-sufijo', {}, i, h('span.suave', {}, '€')), s[k] !== b[k] ? h('span', {}, `Ahora: ${eur(b[k])}. `, h('button.enlace.peq', { type: 'button', onclick: () => guardar({ [k]: b[k] }) }, 'Volver')) : ayuda);
  };
  const destino = h('select', {}, [['emergencia', 'Fondo de emergencia y luego la cuenta'], ['inversion', 'Fondo de emergencia y luego invertir'], ['cuenta', 'La cuenta corriente']].map(([v, t]) => h('option', { value: v }, t)));
  destino.value = s.sobrante;
  destino.addEventListener('change', () => guardar({ sobrante: destino.value }));

  const nombre = h('input', { placeholder: 'Viaje de verano', 'aria-label': 'Nombre del gasto' }), importe = h('input', { placeholder: '1.200 €', inputmode: 'decimal', 'aria-label': 'Importe' });
  const mes = h('select', { 'aria-label': 'Mes' }, d.tuyo.puntos.slice(1).filter((p) => p.mes > d.tuyo.puntos[0].fecha.slice(0, 7)).map((p) => h('option', { value: p.mes }, mayus(mesEje([p.mes])[0]) + p.mes.slice(0, 4).replace(/^/, ' '))));
  const anadir = () => {
    const v = aCentimos(importe.value);
    if (!(v > 0)) return avisar('Escribe cuánto costará, por ejemplo 1.200.', { mal: true });
    guardar({ puntuales: [...s.puntuales, { nombre: nombre.value.trim() || 'Gasto previsto', importe: v, mes: mes.value }] });
  };
  return h('div.pila', {},
    sinCubrir(d.huecos),
    conclusiones(d),
    cifras(['Te queda cada mes', eur0(d.sobra), 'sueldo menos gasto habitual y pagos anuales'], ['Gasto habitual', eur0(s.gasto), d.gasto_viajes ? `incluye ${eur0(d.gasto_viajes)} al mes de viajes` : 'media de los últimos 12 meses'],
      ['Pagos anuales', eur0(d.cuota), 'al mes, para que no te pillen por sorpresa'], ['Meta de emergencia', eur0(d.meta), `${d.meses_meta} meses de gasto`]),
    h('div.dos.prev', {},
      graficas(d, { alCambiar: recargar }),
      h('section.supuestos', {}, titulo('Prueba cambios', 'Cambia cualquier dato y mira qué pasa. No toca tus cuentas ni tu planificación: solo esta previsión.', d.cambiado && h('button.enlace', { type: 'button', onclick: async () => { if (await intentar(() => enviar('prevision', {}))) recargar(); } }, 'Quitar cambios')),
        euros('sueldo', 'Sueldo al mes'), euros('gasto', 'Gasto habitual al mes', 'Todo menos los pagos anuales.'),
        euros('aporte_emergencia', 'Aporte fijo al fondo de emergencia', 'Se para al llegar a la meta.'), euros('aporte_inversion', 'Aporte fijo a invertir', 'Se suma por lo que aportas, sin suponer ganancias.'),
        campo('Lo que sobre va a', destino, d.objetivos.length ? 'Antes se llenan tus objetivos.' : 'El fondo se llena hasta tu meta.'),
        h('div.campo', {}, h('span', {}, 'Gastos previstos'), s.puntuales.map((p, i) => h('div.con-sufijo', {}, h('span', { estilo: { flex: 1 } }, `${p.nombre}, ${mesLargo(p.mes)}`), h('span.n', {}, eur(p.importe)), h('button.cerrar', { type: 'button', 'aria-label': `Quitar ${p.nombre}`, estilo: { margin: 0 }, onclick: () => guardar({ puntuales: s.puntuales.filter((_, k) => k !== i) }) }, '×'))),
          h('div.puntual', {}, nombre, importe, mes, h('button.boton', { type: 'button', 'aria-label': 'Añadir gasto previsto', estilo: { padding: 0 }, onclick: anadir }, '+'))))),
    h('p.suave.peq', {}, 'Es una cuenta, no una promesa: aplica cada mes tu sueldo y tu gasto medio. Las inversiones se mantienen en su valor de hoy.'));
}
