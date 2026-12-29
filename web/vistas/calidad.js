// Control de calidad: quién ha clasificado cada euro, cuánto acierta y qué conviene comprobar.
import { h, pedir, enviar, eur, pct, fecha, titulo, tabla, td, tdr, selectorCategoria, intentar, avisar, plural, nombreCat } from '../util.js';
import { reparto } from '../graficos.js';
import { cifras } from './comun.js';
import { abrirFicha } from './ficha.js';

const COLOR = { tuyo: 'var(--s3)', comercio: 'var(--s1)', supuesto: 'var(--s2)', sugerida: 'var(--s4)', gemini: 'var(--s5)', nada: 'var(--apagado)', estructura: 'var(--tinta-2)' };
const NOMBRE = { comercio: 'Comercio conocido', gemini: 'Gemini', sugerida: 'Propuesta mía' };
const PAGINA = 12;
let mostrados = PAGINA;

export default async function calidad({ E, recargar }) {
  const d = await pedir('calidad');
  const examen = d.metodos.filter((m) => m.revisados != null), con = (id) => examen.find((m) => m.id === id) || { revisados: 0, aciertos: 0 };
  const total = d.comercios.importe_decidido + d.comercios.importe_por_confirmar;
  const nota = (id) => { const m = con(id); return m.revisados ? [pct(m.aciertos / m.revisados), `${m.aciertos} de ${plural(m.revisados, 'comercio comprobado', 'comercios comprobados')}`] : ['–', 'aún no has comprobado ninguno']; };

  const confirmar = async (comercios, texto) => {
    const r = await intentar(() => enviar('confirmar', { comercios }));
    if (!r) return;
    avisar(texto, { accion: 'Deshacer', alPulsar: async () => { await intentar(() => enviar('deshacer', r)); recargar(); } });
    recargar();
  };
  const visibles = d.revisar.slice(0, mostrados), elegida = new Map();
  const fila = (m) => {
    const s = selectorCategoria(E, m.cat, { 'aria-label': `Categoría de ${m.nombre}` });
    elegida.set(m.clave, s);
    const bien = (cat) => confirmar([{ clave: m.clave, cat }], cat === m.cat ? `«${m.nombre}» confirmado.` : `«${m.nombre}» es ${nombreCat(E, cat)}.`);
    s.addEventListener('change', () => bien(s.value));
    return h('div.fila-q', {},
      h('div', {}, h('button.enlace', { type: 'button', estilo: { color: 'inherit', fontSize: '15px' }, onclick: () => abrirFicha(E, m.id, recargar) }, m.nombre), ' ', h('span.n', {}, eur(m.total)),
        h('div.suave.peq', {}, `${NOMBRE[m.metodo]}. ${plural(m.veces, 'compra', 'compras')}, la última el ${fecha(m.fecha)}${m.coincide ? '. Gemini opina lo mismo' : ''}`),
        m.metodo !== 'comercio' && m.motivo && h('div.suave.peq', {}, m.motivo),
        m.opinion && h('div', { estilo: { marginTop: '5px' } }, h('span.chip.ojo', {}, `Gemini dice: ${nombreCat(E, m.opinion)}`), ' ', h('span.suave.peq', {}, m.opinion_motivo), ' ', h('button.enlace.peq', { type: 'button', onclick: () => bien(m.opinion) }, 'Hacerle caso'))),
      h('div.con-sufijo', {}, s, h('button.boton', { type: 'button', 'aria-label': `Confirmar la categoría de ${m.nombre}`, onclick: () => bien(s.value) }, 'Bien')));
  };

  return h('div.pila', {},
    cifras(['Comprobado por ti', total ? pct(d.comercios.importe_decidido / total) : '–', `del dinero en comercios: ${d.comercios.decididos} de ${d.comercios.decididos + d.comercios.por_confirmar}`],
      ['Aciertan mis reglas', ...nota('comercio')], ['Acierta Gemini', ...nota('gemini')],
      ['En duda', d.gemini.desacuerdos, d.gemini.con_opinion ? 'comercios en los que Gemini no está de acuerdo' : 'pide una segunda opinión para saberlo']),
    h('div.dos', {},
      h('section', {}, titulo('Quién ha decidido cada euro de tu gasto', 'Cuanto mayor sea la parte verde, más puedes fiarte de los análisis. Los supuestos son Bizum y retiradas de cajero: la aplicación les pone la categoría más probable, pero nadie sabe para qué fueron.'),
        reparto(d.metodos.filter((m) => m.importe > 0).map((m) => ({ nombre: m.nombre, valor: m.importe, color: COLOR[m.id], oscuro: ['sugerida', 'nada'].includes(m.id) })), 'Gasto según quién lo ha clasificado')),
      h('section', {}, titulo('El examen', 'Para cada comercio que has comprobado, se mira qué habría dicho cada método por su cuenta. «Casi» es acertar el grupo pero no la subcategoría.'),
        tabla(['Método', { der: 'Comprobados' }, { der: 'Aciertos' }, { der: 'Casi' }], examen.map((m) => h('tr', {}, td(m.nombre), tdr(m.revisados), tdr(m.revisados ? `${m.aciertos} (${pct(m.aciertos / m.revisados)})` : '–'), tdr(m.casi || '–')))),
        examen.some((m) => m.fallos.length) && h('details', { estilo: { marginTop: '10px' } }, h('summary.peq', { estilo: { cursor: 'pointer' } }, 'Ver los fallos'),
          tabla(['Comercio', 'Método', 'Dijo', 'Era'], examen.flatMap((m) => m.fallos.map((f) => h('tr', {}, td(f.nombre), td(NOMBRE[m.id]), td(nombreCat(E, f.dijo)), td(nombreCat(E, f.era))))))),
        opinion(d, recargar))),
    h('section', {}, titulo(`Por comprobar (${d.revisar.length})`, 'Primero los que están en duda y luego los que mueven más dinero. Lo que confirmes se recuerda para siempre y cuenta en el examen.',
      visibles.length > 1 && h('button.boton', { type: 'button', onclick: () => confirmar(visibles.map((m) => ({ clave: m.clave, cat: elegida.get(m.clave).value })), `${visibles.length} comercios confirmados.`) }, `Están bien los ${visibles.length}`)),
      visibles.length ? h('div', {}, visibles.map(fila)) : h('p.vacio', {}, 'Has comprobado todos los comercios.'),
      d.revisar.length > mostrados && h('p', { estilo: { marginTop: '16px' } }, h('button.boton', { type: 'button', onclick: () => { mostrados += PAGINA * 2; recargar(); } }, `Ver más (quedan ${d.revisar.length - mostrados})`))),
    d.raros.length > 0 && h('section', {}, titulo('Importes que no cuadran'),
      d.raros.map((m) => h('div.fila-q', {}, h('div', {}, h('strong', { estilo: { fontWeight: 500 } }, m.nombre), ' ', h('span.n', {}, eur(m.importe)), h('div.suave.peq', {}, `${fecha(m.fecha)}. ${m.porque}`)), h('div', {}, h('button.boton', { type: 'button', onclick: () => abrirFicha(E, m.id, recargar) }, 'Cambiar'))))));
}

function opinion(d, recargar) {
  const marco = (...x) => h('div', { estilo: { marginTop: '18px' } }, ...x);
  if (!d.gemini.activo) return marco(h('a', { href: '#/ajustes/clasificacion' }, 'Conecta Gemini'), ' para tener una segunda opinión de cada comercio.');
  if (!d.sin_opinion) return marco(h('p.suave.peq', {}, 'Gemini ya ha opinado sobre todos tus comercios.'));
  const b = h('button.boton', { type: 'button', onclick: async () => {
    b.disabled = true; b.textContent = 'Preguntando… puede tardar un minuto';
    const r = await intentar(() => enviar('gemini_opinion'));
    if (r) avisar(`Gemini ha opinado sobre ${plural(r.respondidos, 'comercio', 'comercios')}${r.no_sabe ? ` y de ${r.no_sabe} dice que no lo sabe` : ''}.`);
    recargar();
  } }, `Pedir segunda opinión a Gemini (${plural(d.sin_opinion, 'comercio', 'comercios')})`);
  return marco(b, h('p.suave.peq', { estilo: { marginTop: '6px' } }, 'No ve tu categoría ni la cambia. Se envía el nombre del comercio, el importe habitual, el mes y las veces. Nunca personas ni saldos.'));
}
