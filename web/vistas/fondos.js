// Fondos de MyInvestor: cuánto has puesto en cada uno y cuánto vale.
import { h, enviar, eur, eur0, signo, fecha, num, titulo, tabla, td, tdr, campo, dialogo, intentar, avisar, aCentimos, aTexto, plural } from '../util.js';
import { barras, columnas } from '../graficos.js';

const ES_ISIN = /^[A-Z]{2}[A-Z0-9]{9}\d$/;

export const comoSubir = () => h('ol.pasos', {},
  h('li', {}, h('span', {}, h('strong', {}, 'Los movimientos de la cuenta. '), 'En MyInvestor, entra en tu cuenta y descarga los movimientos en CSV, o en «Ver más información», «Documentación», el «Resumen de movimientos» en Excel. Con esto se emparejan los traspasos con Revolut.')),
  h('li', {}, h('span', {}, h('strong', {}, 'El valor de cada fondo. '), 'En cada fondo, descarga «Plusvalías y minusvalías». No le cambies el nombre: lleva el código del fondo.')),
  h('li', {}, h('span', {}, 'Súbelos todos juntos, en cualquier orden. Repítelo cuando quieras actualizar el valor.')));

export function fondos(E, d, recargar) {
  const lista = d.fondos.filter((f) => !f.baja || f.valor);
  if (!lista.length) return h('section', {}, titulo('Fondos indexados en MyInvestor'), h('p', { estilo: { marginBottom: '14px' } }, 'Cuando inviertas allí, sube sus archivos igual que el de Revolut:'), comoSubir());
  const cuentan = lista.filter((f) => !f.dudoso), puesto = cuentan.reduce((t, f) => t + f.puesto, 0), valor = cuentan.reduce((t, f) => t + f.valor, 0);
  const sinIsin = lista.filter((f) => !ES_ISIN.test(f.id));
  const nombre = (f) => f.nombre || f.id;
  return h('section', {}, titulo('Fondos indexados en MyInvestor', 'Lo que has puesto y lo que vale hoy cada fondo. El valor es el del último archivo «Plusvalías y minusvalías» que subiste, más lo que hayas aportado después.',
    recargar && h('span.suave.peq', {}, 'Para actualizar el valor, sube otra vez el archivo de cada fondo')),
  lista.filter((f) => f.dudoso).map((f) => h('div.franja', {}, h('p', {}, h('strong', {}, `¿Qué fondo es ${nombre(f)}? `), `Vale ${eur(f.valor)}. No lo sumo todavía porque puede ser uno de los que ya tienes con otro nombre.`),
    h('div.opc', {}, sinIsin.map((s) => h('button.boton', { type: 'button', onclick: async () => { if (await intentar(() => enviar('fondo', { id: f.id, es: s.id }))) { avisar('Unidos.'); recargar(); } } }, `Es «${nombre(s)}»`))))),
  tabla(['Fondo', { der: 'Has puesto' }, { der: 'Vale' }, { der: 'Diferencia' }, { der: 'Actualizado' }], [
    ...lista.map((f) => h('tr', {}, td(recargar ? h('button.enlace', { type: 'button', onclick: () => editar(E, f, recargar) }, nombre(f)) : nombre(f),
      h('span.suave.peq', { estilo: { display: 'block' } }, [ES_ISIN.test(f.id) && f.nombre && f.id, f.participaciones && `${num(f.participaciones, 4)} participaciones`, f.en_curso > 0 && `${eur(f.en_curso)} en curso`].filter(Boolean).join(', '))),
    tdr(eur(f.puesto)), tdr(eur(f.valor)), tdr(h('span.n', { clase: f.valor < f.puesto ? 'neg' : '' }, f.valorado ? signo(f.valor - f.puesto) : '–')), tdr(f.valorado ? fecha(f.valorado) : h('span.suave', {}, 'sin valor, cuenta lo aportado')))),
    lista.length > 1 && h('tr.total', {}, td('Total'), tdr(eur(puesto)), tdr(eur(valor)), tdr(signo(valor - puesto)), td())], { class: 'fichas par' }),
  h('div.dos', { estilo: { marginTop: '26px' } },
    h('div', {}, h('h3', { estilo: { marginBottom: '8px' } }, 'Lo que vale frente a lo que has puesto'), barras(cuentan.map((f) => ({ nombre: nombre(f), valor: f.valor, marca: f.puesto })), { marca: 'Has puesto', valor: 'Vale', etiqueta: 'Valor de cada fondo' })),
    h('div', {}, h('h3', { estilo: { marginBottom: '8px' } }, 'Tus aportaciones'), aportaciones(cuentan))));
}

function aportaciones(lista) {
  const meses = [...new Set(lista.flatMap((f) => f.aportes.map((a) => a.fecha.slice(0, 7))))].sort().slice(-24);
  if (!meses.length) return h('p.vacio', {}, 'Todavía no hay ninguna.');
  const colores = ['var(--s3)', 'var(--s1)', 'var(--s2)', 'var(--s4)', 'var(--s5)'], primeros = lista.slice(0, 4), resto = lista.slice(4);
  const suma = (fs) => meses.map((m) => fs.reduce((t, f) => t + f.aportes.filter((a) => a.fecha.startsWith(m)).reduce((x, a) => x + a.importe, 0), 0));
  return columnas({ etiquetas: meses.map((m) => `${m.slice(5)}/${m.slice(2, 4)}`), titulos: meses, modo: 'pila', alto: 200,
    series: [...primeros.map((f, i) => ({ nombre: f.nombre || f.id, color: colores[i], valores: suma([f]) })), ...(resto.length ? [{ nombre: 'Otros fondos', color: colores[4], valores: suma(resto) }] : [])] });
}

function editar(E, f, recargar) {
  dialogo({ titulo: f.nombre || f.id }, (cerrar) => {
    const nombre = h('input', { valor: f.nombre || '' }), valor = h('input', { inputmode: 'decimal', placeholder: aTexto(f.valor) }), dia = h('input', { type: 'date', valor: E.hoy, max: E.hoy });
    return h('form.form', { onsubmit: async (e) => {
      e.preventDefault();
      const v = valor.value ? aCentimos(valor.value) : null;
      if (valor.value && (v == null || v < 0)) return avisar('Escribe un importe válido.', { mal: true });
      if (await intentar(async () => { await enviar('fondo', { id: f.id, nombre: nombre.value }); if (v != null) await enviar('fondo_valor', { id: f.id, valor: v, fecha: dia.value }); return true; })) { cerrar(); recargar(); }
    } },
    campo('Nombre', nombre), h('div.par', {}, campo('Cuánto vale (€)', valor, 'Solo si no puedes subir su archivo.'), campo('En qué fecha', dia)),
    h('p.suave.peq', {}, `${plural(f.aportes.length, 'aportación', 'aportaciones')}, ${eur0(f.puesto)} en total.`),
    h('div.d-pie', {}, h('button.boton.peli', { type: 'button', onclick: async () => { if (confirm('¿Ya no tienes este fondo? Dejará de contar desde hoy.') && await intentar(() => enviar('fondo', { id: f.id, baja: E.hoy }))) { cerrar(); recargar(); } } }, 'Ya no lo tengo'), h('button.boton.pri', {}, 'Guardar')));
  });
}
