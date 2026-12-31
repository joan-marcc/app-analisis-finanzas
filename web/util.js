// Utilidades compartidas: DOM, formatos, fechas y llamadas al servidor local.

/** Crea un elemento. El texto siempre entra como texto, nunca como HTML. */
export function h(etiqueta, props, ...hijos) {
  const [nombre, ...clases] = etiqueta.split('.');
  const e = document.createElement(nombre || 'div');
  if (clases.length) e.className = clases.join(' ');
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'clase') v && e.classList.add(...v.split(' ').filter(Boolean));
    else if (k === 'estilo') Object.assign(e.style, v);
    else if (k === 'valor') e.value = v;
    else if (k === 'marcado') e.checked = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  anadir(e, hijos);
  return e;
}
export function anadir(e, hijos) {
  for (const x of hijos.flat(9)) if (x != null && x !== false) e.append(x.nodeType ? x : String(x));
  return e;
}

const formato = (o) => new Intl.NumberFormat('es-ES', { useGrouping: 'always', ...o });
const F2 = formato({ style: 'currency', currency: 'EUR' });
const F0 = formato({ style: 'currency', currency: 'EUR', maximumFractionDigits: 0 });
const menos = (s) => s.replace('-', '\u2212');
export const eur = (c) => menos(F2.format((c || 0) / 100));
export const eur0 = (c) => menos(F0.format(Math.round((c || 0) / 100) || 0));
export const signo = (c, f = eur) => (c > 0 ? '+' : '') + f(c);
export const pct = (x, d = 0) => (x == null || !isFinite(x) ? '–' : menos(formato({ style: 'percent', maximumFractionDigits: d, minimumFractionDigits: 0 }).format(x)));
export const num = (x, d = 0) => menos(formato({ maximumFractionDigits: d }).format(x));
/** Celda o texto de dinero: los negativos van en números rojos. */
export const dinero = (c, f = eur) => h('span.n', { clase: c < 0 ? 'neg' : '' }, f(c));
/** Importe de un movimiento: las entradas en verde y con signo; las salidas, en tinta normal. */
export const apunte = (c) => h('span.n', { clase: c > 0 ? 'pos' : '' }, signo(c));
/** "1.234,56" o "1234.56" -> céntimos; null si no es un número. */
export function aCentimos(texto) {
  let t = String(texto).replace(/[€\s]/g, '').replace('\u2212', '-');
  if (!t) return null;
  if (t.includes(',')) t = t.replaceAll('.', '').replace(',', '.');
  else if (/^-?\d{1,3}(\.\d{3})+$/.test(t)) t = t.replaceAll('.', '');
  return /^-?\d*\.?\d+$/.test(t) ? Math.round(parseFloat(t) * 100) : null;
}
export const aTexto = (c) => (c == null ? '' : formato({ maximumFractionDigits: 2 }).format(c / 100));

const MES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
export const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
export const fechaCorta = (f) => `${+f.slice(8, 10)} ${MES[+f.slice(5, 7) - 1]}`;
export const fecha = (f) => `${fechaCorta(f)} ${f.slice(0, 4)}`;
export const mesCorto = (m) => MES[+m.slice(5, 7) - 1];
export const mesLargo = (m) => `${MESES[+m.slice(5, 7) - 1]} ${m.slice(0, 4)}`;
export const mesEje = (ms) => ms.map((m, i) => mesCorto(m) + ((i === 0 && ms.length > 1 && ms[0].slice(0, 4) !== ms.at(-1).slice(0, 4)) || (i > 0 && m.endsWith('-01')) ? ` ${m.slice(2, 4)}` : ''));
export const mayus = (t) => t.charAt(0).toUpperCase() + t.slice(1);
export const plural = (n, uno, varios) => `${num(n)} ${n === 1 ? uno : varios}`;
export function cadaCuanto(m) {
  return { 1: 'cada mes', 2: 'cada 2 meses', 3: 'cada 3 meses', 6: 'cada 6 meses', 12: 'cada año', 24: 'cada 2 años' }[m] || `cada ${m} meses`;
}

// ---------------------------------------------------------------- servidor
/** En el ordenador se habla con el servidor local; en el móvil, con el motor que corre en el propio teléfono. */
export const MOVIL = document.documentElement.hasAttribute('data-movil');
let hablar = (ruta, opciones) => fetch(ruta, opciones);
export const usar = (f) => { hablar = f; };
async function leer(r) {
  let d = null;
  try { d = await r.json(); } catch { /* sin cuerpo */ }
  if (!r.ok) throw new Error(d?.error || 'Algo ha fallado.');
  return d;
}
const sinConexion = () => { throw new Error('La aplicación está cerrada. Vuelve a abrirla con el icono y recarga esta página.'); };
export const pedir = (ruta, q = {}) => {
  const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v != null && v !== ''));
  return hablar(`/api/${ruta}?${p}`).catch(sinConexion).then(leer);
};
export const enviar = (ruta, datos = {}) =>
  hablar(`/api/${ruta}`, { method: 'POST', headers: { 'X-Yosa': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(datos) }).catch(sinConexion).then(leer);
const diaLocal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const subir = (archivo, extra = {}) =>       // la fecha del archivo dice de cuándo es el valor de un fondo
  hablar('/api/importar', { method: 'POST', headers: { 'X-Yosa': '1', 'X-Archivo': encodeURIComponent(archivo.name), 'X-Fecha': diaLocal(new Date(archivo.lastModified || Date.now())), ...extra }, body: archivo }).catch(sinConexion).then(leer);

// ---------------------------------------------------------------- piezas
export function avisar(texto, { mal = false, accion, alPulsar } = {}) {
  const e = h('div.aviso', { clase: mal ? 'mal' : '' }, h('span', {}, texto),
    accion && h('button', { onclick: () => { e.remove(); alPulsar(); } }, accion));
  document.getElementById('avisos').append(e);
  setTimeout(() => e.remove(), mal || accion ? 9000 : 4500);
}
/** Ejecuta algo y enseña el error si lo hay. Devuelve undefined al fallar. */
export async function intentar(f) {
  try { return await f(); } catch (e) { avisar(e.message, { mal: true }); }
}

/** Título de bloque con explicación opcional para quien no sabe de finanzas. */
export function titulo(texto, ayuda, dcha) {
  const t = h('header.titulo');
  const h2 = h('h2', {}, texto);
  t.append(h2);
  if (dcha) t.append(dcha);
  if (ayuda) conAyuda(h2, t, ayuda, texto);
  return t;
}
export function conAyuda(donde, contenedor, ayuda, nombre = '') {
  const p = h('p.ayuda-t', { hidden: true }, ayuda);
  const b = h('button.ayuda-b', {
    type: 'button', 'aria-expanded': 'false', 'aria-label': `Qué significa: ${nombre}`,
    onclick: () => { p.hidden = !p.hidden; b.setAttribute('aria-expanded', String(!p.hidden)); },
  }, '?');
  donde.append(b);
  contenedor.append(p);
}
export function segmentado(opciones, actual, alCambiar, etiqueta) {
  const g = h('div.segm', { role: 'group', 'aria-label': etiqueta });
  for (const [v, t] of opciones) {
    g.append(h('button', { type: 'button', 'aria-pressed': String(v === actual), onclick: () => v !== actual && alCambiar(v) }, t));
  }
  return g;
}
/** Pestañas de una pantalla: cada una tiene su propia dirección, así «atrás» funciona. */
export const pestanas = (ruta, opciones, actual) => h('nav.pestanas', { 'aria-label': 'Apartados' },
  opciones.map(([id, texto, n]) => h('a', { href: `#/${ruta}/${id}`, 'aria-current': id === actual ? 'page' : null }, texto, n > 0 && h('span.cuenta', {}, n))));
export function tabla(cabeceras, filas, props = {}) {
  const cuerpo = h('tbody', {}, filas);
  // En el móvil cada fila se lee como una ficha: cada celda necesita el nombre de su columna
  if (props.class?.includes('fichas')) for (const f of cuerpo.rows) [...f.cells].forEach((c, i) => { const t = cabeceras[i]?.der ?? cabeceras[i]; if (typeof t === 'string' && t) c.dataset.t = t; });
  return h('div.tw', {}, h('table', props,
    h('thead', {}, h('tr', {}, cabeceras.map((c) => (c.nodeType ? h('th', { scope: 'col' }, c) : typeof c === 'object' ? h('th.der', { scope: 'col' }, c.der) : h('th', { scope: 'col' }, c))))),
    cuerpo));
}
export const td = (...x) => h('td', {}, ...x);
export const tdr = (...x) => h('td.der', {}, ...x);

/** Diálogo modal. `panel` = se abre a la derecha. */
export function dialogo({ titulo: t, panel = false }, construir) {
  const d = h('dialog', { clase: panel ? 'panel' : 'caja', 'aria-label': t });
  const cerrar = () => d.close();
  const cuerpo = h('div.d-cuerpo', {}, h('div.d-cab', {}, h('h2', {}, t), h('button.cerrar', { type: 'button', 'aria-label': 'Cerrar', onclick: cerrar }, '×')));
  anadir(cuerpo, [construir(cerrar)]);
  d.append(cuerpo);
  d.addEventListener('close', () => d.remove());
  d.addEventListener('mousedown', (e) => { if (e.target === d) cerrar(); });
  document.body.append(d);
  d.showModal();
  return d;
}
/** Entrega un archivo: en el ordenador se descarga; en el móvil se ofrece guardarlo o enviarlo. */
export async function entregar(nombre, texto, tipo) {
  const f = new File([texto], nombre, { type: tipo });
  if (MOVIL && navigator.canShare?.({ files: [f] })) {
    try { await navigator.share({ files: [f] }); return true; } catch (e) {
      if (e.name === 'AbortError') return false;
      if (e.name === 'NotAllowedError') return new Promise((ok) => avisar('El archivo está listo.', { accion: 'Guardar', alPulsar: () => navigator.share({ files: [f] }).then(() => ok(true), () => ok(false)) }));
    }
  }
  const a = h('a', { href: URL.createObjectURL(f), download: nombre });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  return true;
}

/** Un informe guardado, aislado: sin scripts ni acceso a la aplicación. En el móvil se abre encima. */
export async function abrirInforme(archivo) {
  if (!MOVIL) return open(`informes/${archivo}`, '_blank', 'noopener');
  const d = await intentar(() => pedir('informe', { archivo }));
  if (d) dialogo({ titulo: 'Informe', panel: true }, () => [h('iframe.hoja-informe', { sandbox: '', srcdoc: d.html, title: 'Informe' }),
    h('button.boton', { type: 'button', onclick: () => entregar(archivo, d.html, 'text/html') }, 'Guardar o enviar')]).classList.add('entero');
}
export const enlaceInforme = (archivo, clase) => (MOVIL ? h(`button.${clase || 'enlace'}`, { type: 'button', onclick: () => abrirInforme(archivo) }, 'Abrir')
  : h(clase ? `a.${clase}` : 'a', { href: `informes/${archivo}`, target: '_blank', rel: 'noopener' }, 'Abrir'));
export const campo = (texto, control, ayuda) => h('label.campo', {}, h('span', {}, texto), control, ayuda && h('small', {}, ayuda));

/** Desplegable de categorías agrupado. */
export function selectorCategoria(E, actual, { tipos, vacio, ...props } = {}) {
  const s = h('select', props);
  if (vacio) s.append(h('option', { value: '' }, vacio));
  const orden = ['gasto', 'ingreso', 'traspaso', 'inversion'];
  const padres = E.categorias.filter((c) => !c.padre && c.id !== 'pen' && c.id !== 'sin' && (!tipos || tipos.includes(c.tipo)))
    .sort((a, b) => orden.indexOf(a.tipo) - orden.indexOf(b.tipo));
  for (const p of padres) {
    s.append(h('optgroup', { label: p.nombre }, E.categorias.filter((c) => c.padre === p.id).map((c) => h('option', { value: c.id }, c.nombre))));
  }
  s.value = actual && [...s.options].some((o) => o.value === actual) ? actual : '';
  return s;
}
/** ¿Falta decidir la categoría? */
export const pendiente = (cat) => /^(pen|sin)\./.test(cat);
export const nombreCat = (E, id) => {
  const c = E.categorias.find((x) => x.id === id);
  return c ? c.nombre : 'Sin categoría';
};
