// Objetivos de ahorro: cuánto apartar y si llegas a tiempo.
import { h, pedir, enviar, eur, eur0, pct, fecha, mesLargo, mesCorto, titulo, tabla, td, tdr, campo, dialogo, segmentado, intentar, avisar, aCentimos, aTexto, plural } from '../util.js';
import { columnas } from '../graficos.js';
import { cifras, COLORES } from './comun.js';

/** Veredicto en una frase, con la solución cuando no se llega. */
export function veredicto(o) {
  const cuando = mesLargo(o.fecha.slice(0, 7));
  if (!o.falta) return 'Ya tienes el dinero.';
  if (!o.meses) return `La fecha ya ha llegado y te faltan ${eur0(o.falta)}.`;
  if (o.a_tiempo) return `Llegas: lo tendrías en ${mesLargo(o.llega)}.`;
  return `No llegas: en ${cuando} tendrías ${eur0(o.tendra)}. ${o.llega ? `A tu ritmo lo completas en ${mesLargo(o.llega)}.` : 'A tu ritmo te llevaría más de un año extra.'}`;
}
export const barra = (o) => h('div.medidor', { role: 'meter', 'aria-valuenow': Math.round(100 * o.ahorrado / o.importe), 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-label': `${o.nombre}: ahorrado`, clase: o.a_tiempo ? '' : 'justo' }, h('i', { estilo: { width: `${Math.min(100, 100 * o.ahorrado / o.importe)}%` } }));

/** Cómo se va llenando cada objetivo, mes a mes. */
export function grafica(lista, puntos) {
  const ultimo = Math.max(...lista.map((o) => puntos.findIndex((p) => p.mes === o.fecha.slice(0, 7))).map((i) => (i < 0 ? puntos.length - 1 : i))) + 2;
  const ps = puntos.slice(0, Math.max(4, ultimo));
  return columnas({ etiquetas: ps.map((p, i) => (i ? mesCorto(p.mes) + (p.mes.endsWith('-01') ? ` ${p.mes.slice(2, 4)}` : '') : 'Hoy')), titulos: ps.map((p) => (p.mes === 'hoy' ? 'Hoy' : `Fin de ${mesLargo(p.mes)}`)), modo: 'pila', alto: 240,
    series: lista.slice(0, 6).map((o, i) => ({ nombre: o.nombre, color: COLORES[i], valores: ps.map((p) => p.objetivos_de[o.id] || 0) })) });
}

export default async function objetivos({ E, recargar }) {
  const d = await pedir('objetivos'), lista = d.objetivos;
  const nuevo = h('button.boton.pri', { type: 'button', onclick: () => editar(E, d, {}, recargar) }, 'Nuevo objetivo');
  const cab = titulo('Tus objetivos', 'Pon una cantidad y una fecha. El dinero sale de lo que te sobra cada mes en la Previsión y se reparte primero al objetivo que antes vence.', nuevo);
  if (!lista.length) return h('div.pila', {}, h('section', {}, cab, h('p.vacio', {}, 'Un viaje, la entrada de un piso, cambiar de moto… Dime cuánto y para cuándo, y te digo cuánto apartar y si llegas.')));
  const falta = lista.reduce((t, o) => t + o.falta, 0), alMes = lista.reduce((t, o) => t + o.al_mes, 0), tarde = lista.filter((o) => !o.a_tiempo);
  const antes = segmentado([['no', 'El fondo de emergencia'], ['si', 'Los objetivos']], d.antes ? 'si' : 'no', async (v) => { if (await intentar(() => enviar('ajustes', { objetivos_antes: v === 'si' }))) recargar(); }, 'Qué se llena primero');
  return h('div.pila', {},
    h('section', {}, cab, h('div.metas', {}, lista.map((o) => h('article', {},
      h('div.titulo', {}, h('h3', {}, o.nombre), h('button.enlace', { type: 'button', onclick: () => editar(E, d, o, recargar) }, 'Editar')),
      h('p', {}, h('strong.n', {}, eur0(o.ahorrado)), ` de ${eur0(o.importe)}, para el ${fecha(o.fecha)}`), barra(o),
      h('p', { clase: o.a_tiempo ? '' : 'neg' }, veredicto(o)),
      o.falta > 0 && o.meses > 0 && h('p.suave.peq', {}, `Para llegar justo: ${eur0(o.al_mes)} al mes durante ${plural(o.meses, 'mes', 'meses')}.`),
      h('p.suave.peq', {}, o.perdida ? 'La cuenta que elegiste ya no aparece en tus datos: edítalo.' : o.donde ? `Se mide con el saldo de «${o.donde}».` : 'El dinero apartado lo escribes tú.', o.gastar ? ' Al llegar la fecha se gasta.' : ' No se gasta: sigue siendo tuyo.'))))),
    h('section', {}, titulo('Cómo se irán llenando'), grafica(lista, d.puntos)),
    h('section', {}, titulo('¿Te alcanza para todo?'),
      cifras(['Te falta por reunir', eur0(falta), `entre ${plural(lista.length, 'objetivo', 'objetivos')}`], ['Necesitas al mes', eur0(alMes), 'para llegar justo a todos'],
        ['Te sobra al mes', eur0(d.sobra), 'según tu previsión'], ['Llegas a tiempo', `${lista.length - tarde.length} de ${lista.length}`, tarde.length ? `en riesgo: ${tarde.map((o) => o.nombre).join(', ')}` : 'a todos'])),
    h('section', {}, titulo('Qué se llena primero', 'Lo prudente es completar antes el fondo de emergencia: si surge una avería, no tendrás que vaciar el objetivo.'), antes,
      h('p.suave.peq', { estilo: { marginTop: '10px' } }, d.antes ? 'Los objetivos van delante. Mientras se llenan, tu fondo de emergencia espera.' : d.emergencia === 'ya' ? 'Tu fondo de emergencia ya está completo, así que todo lo que sobra va a los objetivos.' : d.emergencia ? `El fondo de emergencia se completa en ${mesLargo(d.emergencia)}; desde entonces, lo que sobra va a los objetivos.` : 'Con lo que te sobra, el fondo de emergencia tarda más de tres años en completarse.')));
}

function editar(E, d, o, recargar) {
  dialogo({ titulo: o.id ? `Editar ${o.nombre}` : 'Nuevo objetivo' }, (cerrar) => {
    const nombre = h('input', { valor: o.nombre || '', required: true, placeholder: 'Viaje a Japón' }), importe = h('input', { valor: aTexto(o.importe), inputmode: 'decimal', required: true, placeholder: '2.500' });
    const cuando = h('input', { type: 'date', valor: o.fecha || '', min: o.id ? null : E.hoy, required: true });
    const donde = h('select', {}, h('option', { value: '' }, 'Lo apunto yo a mano'), d.partidas.map((p) => h('option', { value: p.id }, `${p.nombre} (${eur0(p.valor)})`)));
    donde.value = o.partida || '';
    const llevo = h('input', { valor: aTexto(o.partida ? 0 : o.ahorrado), inputmode: 'decimal', placeholder: '0' }), mano = campo('Ya tengo apartado (€)', llevo);
    donde.addEventListener('change', () => { mano.hidden = !!donde.value; }); mano.hidden = !!donde.value;
    const gastar = h('input', { type: 'checkbox', marcado: o.gastar == null ? true : !!o.gastar });
    const info = h('p.nota-c', { hidden: true });
    const calcular = () => {
      const v = aCentimos(importe.value), ya = donde.value ? d.partidas.find((p) => p.id === donde.value)?.valor || 0 : aCentimos(llevo.value || '0') || 0;
      const meses = cuando.value ? (+cuando.value.slice(0, 4) - +E.fin.slice(0, 4)) * 12 + +cuando.value.slice(5, 7) - +E.fin.slice(5, 7) : 0;
      info.hidden = !(v > 0 && meses > 0);
      if (!info.hidden) info.replaceChildren(h('strong', {}, `${eur(Math.max(0, v - ya) / meses)} al mes`), ` durante ${plural(meses, 'mes', 'meses')}`, E.ingreso_mensual ? `, el ${pct(Math.max(0, v - ya) / meses / E.ingreso_mensual)} de tu sueldo.` : '.');
    };
    [importe, cuando, llevo, donde].forEach((x) => x.addEventListener('input', calcular)); calcular();
    const fin = (datos, texto) => async () => { if (await intentar(() => enviar('objetivo_fin', { id: o.id, ...datos }))) { avisar(texto); cerrar(); recargar(); } };
    return h('form.form', { onsubmit: async (e) => {
      e.preventDefault();
      const v = aCentimos(importe.value), ya = aCentimos(llevo.value || '0');
      if (!(v > 0) || ya == null || ya < 0) return avisar('Revisa los importes.', { mal: true });
      if (await intentar(() => enviar('objetivo', { id: o.id, nombre: nombre.value, importe: v, fecha: cuando.value, partida: donde.value, ahorrado: ya, gastar: gastar.checked }))) { cerrar(); recargar(); }
    } },
    campo('Para qué', nombre), h('div.par', {}, campo('Cuánto necesitas (€)', importe), campo('Para cuándo', cuando)),
    campo('Dónde guardas ese dinero', donde, 'Si eliges una cuenta, el avance se actualiza solo con su saldo.'), mano,
    h('label.marca-c', {}, gastar, h('span', {}, 'Cuando llegue la fecha me lo gasto (un viaje). Si lo desmarcas, sigue siendo ahorro.')), info,
    h('div.d-pie', {}, o.id && h('button.boton.peli', { type: 'button', onclick: fin({ borrar: true }, 'Objetivo eliminado.') }, 'Eliminar'), o.id && h('button.boton', { type: 'button', onclick: fin({}, '¡Conseguido!') }, 'Ya está conseguido'), h('button.boton.pri', {}, 'Guardar')));
  });
}

/** Tabla fija para los informes. */
export const tablaObjetivos = (lista) => tabla(['Objetivo', 'Para', { der: 'Tienes' }, { der: 'Necesitas' }, 'Cómo vas'], lista.map((o) => h('tr', {}, td(o.nombre), td(fecha(o.fecha)), tdr(eur(o.ahorrado)), tdr(eur(o.importe)), td(veredicto(o)))), { class: 'fichas' });
