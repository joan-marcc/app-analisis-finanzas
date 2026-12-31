// Gráficos sin librerías: columnas, líneas, cascada, tramos y barras. Con globo al pasar y tabla de datos.
import { h, eur, eur0, pct, tabla, td, tdr } from './util.js';

const NS = 'http://www.w3.org/2000/svg';
function s(nombre, attrs, ...hijos) {
  const e = document.createElementNS(NS, nombre);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) e.setAttribute(k, v);
  e.append(...hijos.filter((x) => x != null).map((x) => (x.nodeType ? x : String(x))));
  return e;
}

// --- globo único compartido
let globo;
function mostrarGlobo(x, y, titulo, filas) {
  if (!globo) { globo = h('div.globo', { hidden: true }); document.body.append(globo); }
  globo.replaceChildren(h('b', {}, titulo), ...filas.map((f) => h('div', {}, f.color && h('i', { estilo: { background: f.color } }), h('span', {}, f.nombre), h('strong', {}, f.valor))));
  globo.hidden = false;
  const r = globo.getBoundingClientRect();
  globo.style.left = `${Math.max(8, Math.min(x + 14, innerWidth - r.width - 8))}px`;
  globo.style.top = `${y - r.height - 12 < 8 ? y + 18 : y - r.height - 12}px`;
}
export function ocultarGlobo() { if (globo) globo.hidden = true; }
addEventListener('scroll', ocultarGlobo, { passive: true, capture: true });
function conGlobo(e, titulo, filas) {
  e.setAttribute('tabindex', '0');
  e.setAttribute('role', 'img');
  e.setAttribute('aria-label', `${titulo}: ${filas.map((f) => `${f.nombre} ${f.valor}`).join(', ')}`);
  e.addEventListener('pointermove', (ev) => mostrarGlobo(ev.clientX, ev.clientY, titulo, filas));
  e.addEventListener('pointerleave', ocultarGlobo);
  e.addEventListener('focus', () => { const r = e.getBoundingClientRect(); mostrarGlobo(r.left + r.width / 2, r.top + 10, titulo, filas); });
  e.addEventListener('blur', ocultarGlobo);
}

/** Marcas redondas del eje para un rango en céntimos. */
function marcas(min, max) {
  const rango = (max - min) / 100 || 1;
  const base = 10 ** Math.floor(Math.log10(rango / 4));
  const paso = [1, 2, 2.5, 5, 10].map((k) => k * base).find((p) => rango / p <= 5) * 100;
  const out = [];
  for (let v = Math.floor(min / paso) * paso; v < max + paso * 0.999; v += paso) out.push(Math.round(v));
  return out;
}

/** Redibuja al cambiar de ancho. */
function lienzo(alto, dibujar, leyenda, datos) {
  const svg = s('svg', { height: alto });
  const caja = h('figure.graf', {}, leyenda, svg, datos);
  let ancho = 0;
  new ResizeObserver(() => {
    const w = Math.round(svg.getBoundingClientRect().width);
    if (!w || w === ancho) return;
    ancho = w;
    svg.setAttribute('viewBox', `0 0 ${w} ${alto}`);
    svg.replaceChildren();
    dibujar(svg, w);
  }).observe(svg);
  return caja;
}
export const leyenda = (series) => (series.length > 1 ? h('div.leyenda', {}, series.map((x) => h('span', {}, h('i.mues', { estilo: { background: x.color } }), x.nombre))) : null);
const verDatos = (cab, filas) => h('details.datos', {}, h('summary', {}, 'Ver los datos en tabla'), tabla(cab, filas));

/** Columna con las puntas redondeadas solo por el extremo del dato. */
function columna(x, y0, y1, w, color, redonda = true) {
  const a = Math.min(y0, y1), b = Math.max(y0, y1), r = redonda ? Math.min(4, w / 2, b - a) : 0;
  const arriba = y1 <= y0;
  const d = arriba
    ? `M${x},${b}V${a + r}Q${x},${a} ${x + r},${a}H${x + w - r}Q${x + w},${a} ${x + w},${a + r}V${b}Z`
    : `M${x},${a}V${b - r}Q${x},${b} ${x + r},${b}H${x + w - r}Q${x + w},${b} ${x + w},${b - r}V${a}Z`;
  return s('path', { d, fill: color, class: 'marca-g' });
}

function ejes(svg, w, m, alto, vs, y) {
  for (const v of vs) {
    svg.append(s('line', { x1: m.i, x2: w, y1: y(v), y2: y(v), stroke: v === 0 ? 'var(--eje)' : 'var(--malla)' }),
      s('text', { x: m.i - 8, y: y(v) + 4, 'text-anchor': 'end' }, eur0(v)));
  }
}
function ejeX(svg, etiquetas, cx, y, hueco) {
  const cada = Math.ceil(30 / hueco);
  etiquetas.forEach((t, i) => { if (i % cada === 0) svg.append(s('text', { x: cx(i), y, 'text-anchor': 'middle' }, t)); });
}

/**
 * Columnas por mes. series: [{nombre, color, valores}]
 * modo: 'grupo' (una al lado de otra) | 'pila' (positivos arriba, negativos abajo)
 */
export function columnas({ etiquetas, titulos, series, modo = 'grupo', alto = 240, referencia, nombreEje = 'Mes' }) {
  const suma = (i, sg) => series.reduce((t, x) => t + (Math.sign(x.valores[i]) === sg ? x.valores[i] : 0), 0);
  const indices = etiquetas.map((_, i) => i);
  const max = Math.max(0, referencia?.valor || 0, ...(modo === 'pila' ? indices.map((i) => suma(i, 1)) : series.flatMap((x) => x.valores)));
  const min = Math.min(0, ...(modo === 'pila' ? indices.map((i) => suma(i, -1)) : series.flatMap((x) => x.valores)));
  const visibles = series.filter((x) => x.valores.some(Boolean));
  const leyendaSeries = visibles.length ? visibles : series;
  const dibujar = (svg, w) => {
    const vs = marcas(min, max || 100), m = { a: 10, b: 24, i: Math.max(...vs.map((v) => eur0(v).length)) * 6.6 + 14 };
    const [lo, hi] = [vs[0], vs.at(-1)];
    const y = (v) => m.a + (hi - v) / (hi - lo) * (alto - m.a - m.b);
    ejes(svg, w, m, alto, vs, y);
    const banda = (w - m.i) / etiquetas.length;
    const n = modo === 'grupo' ? series.length : 1;
    const g = Math.max(3, Math.min(22, (banda * 0.7 - 2 * (n - 1)) / n));
    indices.forEach((i) => {
      const centro = m.i + banda * (i + 0.5);
      const col = s('g', { class: 'col' }, s('rect', { class: 'zona', x: m.i + banda * i, y: m.a, width: banda, height: alto - m.a - m.b }));
      if (modo === 'grupo') {
        const x0 = centro - (g * n + 2 * (n - 1)) / 2;
        series.forEach((x, k) => { if (x.valores[i]) col.append(columna(x0 + k * (g + 2), y(0), y(x.valores[i]), g, x.color)); });
      } else {
        for (const sg of [1, -1]) {
          const capas = series.filter((x) => Math.sign(x.valores[i]) === sg);
          let base = 0;
          capas.forEach((x, k) => {
            const y0 = y(base), y1 = y(base + x.valores[i]), hueco = k && Math.abs(y1 - y0) > 3 ? 2 * sg : 0;
            col.append(columna(centro - g / 2, y0 - hueco, y1, g, x.color, k === capas.length - 1));
            base += x.valores[i];
          });
        }
      }
      conGlobo(col, titulos[i], [...series.map((x) => ({ nombre: x.nombre, valor: eur(x.valores[i]), color: x.color })),
        ...(referencia ? [{ nombre: referencia.nombre, valor: eur(referencia.valor) }] : [])]);
      svg.append(col);
    });
    if (referencia?.valor) {
      svg.append(s('line', { x1: m.i, x2: w, y1: y(referencia.valor), y2: y(referencia.valor), stroke: 'var(--tinta-2)', 'stroke-width': 1.5, 'stroke-dasharray': '6 4' }),
        s('text', { x: w, y: y(referencia.valor) - 6, 'text-anchor': 'end', class: 'fuerte', stroke: 'var(--papel)', 'stroke-width': 4, 'paint-order': 'stroke' }, `${referencia.nombre}: ${eur0(referencia.valor)}`));
    }
    ejeX(svg, etiquetas, (i) => m.i + banda * (i + 0.5), alto - 6, banda);
  };
  return lienzo(alto, dibujar, leyenda(leyendaSeries),
    verDatos([nombreEje, ...series.map((x) => ({ der: x.nombre }))], indices.map((i) => h('tr', {}, td(titulos[i]), series.map((x) => tdr(eur(x.valores[i])))))));
}

/** Línea con área. puntos: [{etiqueta, titulo, valor, futuro, filas}] */
export function linea({ puntos, nombre, alto = 220, color = 'var(--s1)', desdeCero = false, nota, nombreEje = 'Fecha' }) {
  const vs0 = puntos.map((p) => p.valor);
  const lo0 = Math.min(...vs0), hi0 = Math.max(...vs0);
  const aire = (hi0 - lo0) * 0.12 || Math.abs(hi0) * 0.05 || 100;
  const min = desdeCero ? Math.min(0, lo0) : lo0 - aire, max = hi0 + (desdeCero ? 0 : aire);
  const dibujar = (svg, w) => {
    const vs = marcas(desdeCero ? min : Math.max(min, lo0 >= 0 ? 0 : -Infinity), max);
    const m = { a: 22, b: 24, i: Math.max(...vs.map((v) => eur0(v).length)) * 6.6 + 14, d: 10 };
    const [lo, hi] = [vs[0], vs.at(-1)];
    const y = (v) => m.a + (hi - v) / (hi - lo) * (alto - m.a - m.b);
    const x = (i) => (puntos.length === 1 ? (m.i + w) / 2 : m.i + 14 + i * (w - m.i - 14 - m.d) / (puntos.length - 1));
    ejes(svg, w, m, alto, vs, y);
    const tr = (ps) => ps.map(([a, b], i) => `${i ? 'L' : 'M'}${a},${b}`).join('');
    const xy = puntos.map((p, i) => [x(i), y(p.valor)]);
    const corte = puntos.findIndex((p) => p.futuro);
    const real = corte < 0 ? xy : xy.slice(0, corte), luego = corte < 0 ? [] : xy.slice(Math.max(0, corte - 1));
    if (xy.length > 1) svg.append(s('path', { d: `${tr(xy)}L${xy.at(-1)[0]},${y(lo)}L${xy[0][0]},${y(lo)}Z`, fill: color, 'fill-opacity': 0.1 }));
    for (const [ps, guion] of [[real, null], [luego, '2 5']]) {
      if (ps.length > 1) svg.append(s('path', { d: tr(ps), fill: 'none', stroke: color, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', 'stroke-dasharray': guion }));
    }
    const k = corte < 0 ? puntos.length - 1 : Math.max(0, corte - 1);
    const [cx, cy] = xy[k];
    const ancla = cx > w - 60 ? 'end' : cx < m.i + 60 ? 'start' : 'middle';
    svg.append(s('circle', { cx, cy, r: 5, fill: color, stroke: 'var(--papel)', 'stroke-width': 2 }),
      s('text', { x: ancla === 'end' ? w : cx, y: cy - 12, 'text-anchor': ancla, class: 'fuerte', stroke: 'var(--papel)', 'stroke-width': 4, 'paint-order': 'stroke' }, eur0(puntos[k].valor)));
    const guia = s('line', { y1: m.a, y2: alto - m.b, stroke: 'var(--eje)', visibility: 'hidden' });
    const dot = s('circle', { r: 5, fill: color, stroke: 'var(--papel)', 'stroke-width': 2, visibility: 'hidden' });
    svg.append(guia, dot);
    const paso = puntos.length > 1 ? x(1) - x(0) : w - m.i;
    puntos.forEach((p, i) => {
      const z = s('g', { class: 'col' }, s('rect', { x: x(i) - paso / 2, y: m.a, width: paso, height: alto - m.a - m.b, fill: 'transparent' }));
      const ver = (v) => () => {
        for (const e of [guia, dot]) e.setAttribute('visibility', v);
        guia.setAttribute('x1', x(i)); guia.setAttribute('x2', x(i)); dot.setAttribute('cx', x(i)); dot.setAttribute('cy', y(p.valor));
      };
      z.addEventListener('pointerenter', ver('visible')); z.addEventListener('pointerleave', ver('hidden'));
      z.addEventListener('focus', ver('visible')); z.addEventListener('blur', ver('hidden'));
      conGlobo(z, p.titulo, [{ nombre, valor: eur(p.valor), color }, ...(p.filas || [])]);
      svg.append(z);
    });
    ejeX(svg, puntos.map((p) => p.etiqueta), x, alto - 6, paso);
  };
  return lienzo(alto, dibujar, null, h('div', {}, nota && h('p.suave.peq', {}, nota),
    verDatos([nombreEje, { der: nombre }], puntos.map((p) => h('tr', {}, td(p.titulo), tdr(eur(p.valor)))))));
}

/** Cascada: de un total inicial a uno final pasando por cada causa. */
export function cascada({ inicial, final, pasos, nombres, alto = 290, que = 'Patrimonio' }) {
  let ac = inicial;
  const barras = [{ nombre: nombres[0], de: 0, a: inicial, total: true },
    ...pasos.map((p) => { const b = { nombre: p.nombre, de: ac, a: ac + p.valor, valor: p.valor }; ac = b.a; return b; }),
    { nombre: nombres[1], de: 0, a: final, total: true }];
  const todos = barras.flatMap((b) => [b.de, b.a]);
  const dibujar = (svg, w) => {
    const vs = marcas(Math.min(0, ...todos), Math.max(0, ...todos));
    const m = { a: 22, b: 48, i: Math.max(...vs.map((v) => eur0(v).length)) * 6.6 + 14 };
    const [lo, hi] = [vs[0], vs.at(-1)];
    const y = (v) => m.a + (hi - v) / (hi - lo) * (alto - m.a - m.b);
    ejes(svg, w, m, alto, vs, y);
    const banda = (w - m.i) / barras.length, g = Math.min(24, banda * 0.5);
    // En el móvil, con muchas barras, las etiquetas se pisarían: letra menor y sin el símbolo
    const justo = banda < 58, letra = justo ? { style: 'font-size: 10.5px' } : {}, corto = (v) => (justo ? eur0(v).replace(/\s€$/, '') : eur0(v));
    barras.forEach((b, i) => {
      const cx = m.i + banda * (i + 0.5);
      if (i) svg.append(s('line', { x1: cx - banda + g / 2, x2: cx - g / 2, y1: y(b.total ? barras[i - 1].a : b.de), y2: y(b.total ? barras[i - 1].a : b.de), stroke: 'var(--eje)' }));
      const color = b.total ? 'var(--tinta-2)' : b.valor >= 0 ? 'var(--s1)' : 'var(--s2)';
      const v = b.total ? b.a : b.valor;
      const col = s('g', { class: 'col' }, s('rect', { class: 'zona', x: cx - banda / 2, y: m.a - 16, width: banda, height: alto - m.a - m.b + 16 }), columna(cx - g / 2, y(b.de), y(b.a), g, color));
      conGlobo(col, b.nombre, [{ nombre: b.total ? que : 'Cambio', valor: (b.total || v < 0 ? '' : '+') + eur(v), color }]);
      svg.append(col, s('text', { x: cx, y: Math.min(y(b.de), y(b.a)) - 7, 'text-anchor': 'middle', class: 'fuerte', stroke: 'var(--papel)', 'stroke-width': 4, 'paint-order': 'stroke', 'pointer-events': 'none', ...letra }, (b.total || v < 0 ? '' : '+') + corto(v)));
      // Etiqueta en varias líneas según el ancho disponible
      const cabe = Math.max(6, Math.floor(banda / (justo ? 5.5 : 6.3))), lineas = [''];
      for (const p of b.nombre.split(' ')) {
        if (lineas.at(-1) && (lineas.at(-1) + ' ' + p).length > cabe) lineas.push(p); else lineas[lineas.length - 1] = `${lineas.at(-1)} ${p}`.trim();
      }
      lineas.slice(0, 3).forEach((t, k) => svg.append(s('text', { x: cx, y: alto - m.b + 16 + k * 14, 'text-anchor': 'middle', ...letra }, t)));
    });
  };
  return lienzo(alto, dibujar, null, verDatos(['Concepto', { der: 'Importe' }], barras.map((b) => h('tr', {}, td(b.nombre), tdr(eur(b.total ? b.a : b.valor))))));
}

/** Barra de un total dividido en partes, con su porcentaje dentro si cabe. */
export function tramo(partes, etiqueta) {
  const total = partes.reduce((t, p) => t + Math.max(0, p.valor), 0);
  const caja = h('div.tramo', { role: 'group', 'aria-label': etiqueta });
  for (const p of partes.filter((x) => x.valor > 0)) {
    const parte = p.valor / total, texto = `${Math.round(parte * 100)} %`;
    const e = h('div', { estilo: { flex: `${parte} 1 0`, background: p.color, color: p.oscuro ? '#0b0b0b' : '#fff' } });
    conGlobo(e, p.nombre, [{ nombre: 'Importe', valor: eur(p.valor), color: p.color }, { nombre: 'Parte', valor: texto }]);
    new ResizeObserver(() => { e.textContent = e.clientWidth >= 46 ? texto : ''; }).observe(e);
    caja.append(e);
  }
  return caja;
}

/**
 * Varias líneas con la misma escala. series: [{nombre, color, valores, guion}] (null = sin dato)
 * referencia: {nombre, valor} dibuja una meta horizontal.
 */
export function lineas({ etiquetas, titulos, series, alto = 240, referencia, nombreEje = 'Mes', notas = [] }) {
  const todos = [...series.flatMap((x) => x.valores.filter((v) => v != null)), referencia?.valor ?? 0, 0];
  const dibujar = (svg, w) => {
    const vs = marcas(Math.min(...todos), Math.max(...todos, 100)), m = { a: 20, b: 24, i: Math.max(...vs.map((v) => eur0(v).length)) * 6.6 + 14, d: 12 };
    const [lo, hi] = [vs[0], vs.at(-1)];
    const y = (v) => m.a + (hi - v) / (hi - lo) * (alto - m.a - m.b);
    const n = etiquetas.length, x = (i) => m.i + 12 + (n > 1 ? i * (w - m.i - 12 - m.d) / (n - 1) : (w - m.i) / 2);
    ejes(svg, w, m, alto, vs, y);
    if (referencia?.valor) {
      svg.append(s('line', { x1: m.i, x2: w, y1: y(referencia.valor), y2: y(referencia.valor), stroke: 'var(--tinta-2)', 'stroke-width': 1.5, 'stroke-dasharray': '6 4' }),
        s('text', { x: m.i + 6, y: y(referencia.valor) - 6, class: 'fuerte', stroke: 'var(--papel)', 'stroke-width': 4, 'paint-order': 'stroke' }, `${referencia.nombre}: ${eur0(referencia.valor)}`));
    }
    for (const q of series) {
      const ps = q.valores.map((v, i) => (v == null ? null : [x(i), y(v)])).filter(Boolean);
      if (ps.length > 1) svg.append(s('path', { d: ps.map(([a, b], i) => `${i ? 'L' : 'M'}${a},${b}`).join(''), fill: 'none', stroke: q.color, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', 'stroke-dasharray': q.guion ? '2 5' : null }));
      if (ps.length) svg.append(s('circle', { cx: ps.at(-1)[0], cy: ps.at(-1)[1], r: 5, fill: q.color, stroke: 'var(--papel)', 'stroke-width': 2 }));
    }
    const guia = s('line', { y1: m.a, y2: alto - m.b, stroke: 'var(--eje)', visibility: 'hidden' });
    const puntos = series.map((q) => s('circle', { r: 5, fill: q.color, stroke: 'var(--papel)', 'stroke-width': 2, visibility: 'hidden' }));
    svg.append(guia, ...puntos);
    const paso = n > 1 ? x(1) - x(0) : w - m.i;
    etiquetas.forEach((_, i) => {
      const z = s('g', { class: 'col' }, s('rect', { x: x(i) - paso / 2, y: m.a, width: paso, height: alto - m.a - m.b, fill: 'transparent' }));
      const ver = (si) => () => {
        guia.setAttribute('visibility', si ? 'visible' : 'hidden'); guia.setAttribute('x1', x(i)); guia.setAttribute('x2', x(i));
        series.forEach((q, k) => { const v = q.valores[i]; puntos[k].setAttribute('visibility', si && v != null ? 'visible' : 'hidden'); if (v != null) { puntos[k].setAttribute('cx', x(i)); puntos[k].setAttribute('cy', y(v)); } });
      };
      z.addEventListener('pointerenter', ver(true)); z.addEventListener('pointerleave', ver(false)); z.addEventListener('focus', ver(true)); z.addEventListener('blur', ver(false));
      conGlobo(z, titulos[i], [...series.filter((q) => q.valores[i] != null).map((q) => ({ nombre: q.nombre, valor: eur(q.valores[i]), color: q.color })), ...(notas[i] || [])]);
      svg.append(z);
    });
    ejeX(svg, etiquetas, x, alto - 6, paso);
  };
  return lienzo(alto, dibujar, leyenda(series), verDatos([nombreEje, ...series.map((q) => ({ der: q.nombre }))],
    etiquetas.map((_, i) => h('tr', {}, td(titulos[i]), series.map((q) => tdr(q.valores[i] == null ? '–' : eur(q.valores[i])))))));
}

/**
 * Barras horizontales comparadas con una marca de referencia.
 * filas: [{nombre, valor, marca, limite, nota, enlace, color}]
 */
export function barras(filas, { marca = 'Lo normal', valor = 'Este mes', etiqueta = 'Comparación' } = {}) {
  const max = tope(filas), hayMarca = filas.some((f) => f.marca != null), hayLimite = filas.some((f) => f.limite);
  return h('figure.barras', { 'aria-label': etiqueta },
    (hayMarca || hayLimite) && h('div.leyenda', {}, h('span', {}, h('i.mues', { estilo: { background: 'var(--s1)' } }), valor), hayMarca && h('span', {}, h('i.rayita'), marca), hayLimite && h('span', {}, h('i.rayita.lim'), 'Tu límite')),
    filas.map((f) => h('div.f', {}, f.enlace ? h('a', { href: f.enlace }, f.nombre) : h('span', {}, f.nombre), h('span.n', {}, eur(f.valor), f.nota && h('span.suave', {}, ` ${f.nota}`)), pista(f, max, { marca, valor }))));
}
export const tope = (filas) => Math.max(1, ...filas.flatMap((f) => [f.valor, f.marca || 0, f.limite || 0]));
/** Una sola barra con sus marcas, a escala de `max`. Sirve también dentro de una tabla. */
export function pista(f, max, { marca = 'Lo normal', valor = 'Este mes' } = {}) {
  const sitio = (v) => `${Math.max(0, 100 * v / max)}%`, color = f.color || 'var(--s1)';
  const e = h('div.pista', {}, f.valor > 0 && h('i.b', { estilo: { width: sitio(f.valor), background: color } }), f.marca != null && h('i.m', { estilo: { left: sitio(f.marca) } }), f.limite && h('i.m.lim', { estilo: { left: sitio(f.limite) } }));
  conGlobo(e, f.nombre, [{ nombre: valor, valor: eur(f.valor), color }, ...(f.marca != null ? [{ nombre: marca, valor: eur(f.marca) }] : []), ...(f.limite ? [{ nombre: 'Tu límite', valor: eur(f.limite) }] : [])]);
  return e;
}

/** Gráfica diminuta para acompañar a una frase: una barra por mes. */
export function mini(valores, titulos) {
  const max = Math.max(1, ...valores.map(Math.abs));
  return h('div.mini', { role: 'group', 'aria-label': 'Por meses' }, valores.map((v, i) => {
    const e = h('span', {}, h('i', { clase: v < 0 ? 'baja' : '', estilo: { height: `${v ? Math.max(6, 100 * Math.abs(v) / max) : 0}%` } }));
    conGlobo(e, titulos[i], [{ nombre: 'Importe', valor: eur(v), color: 'var(--s1)' }]);
    return e;
  }));
}

/** Reparto con su lista: barra de tramos y, debajo, cada parte con importe y porcentaje. */
export function reparto(partes, etiqueta, { sobre } = {}) {
  const visibles = partes.filter((p) => p.valor > 0), total = sobre || visibles.reduce((t, p) => t + p.valor, 0);
  return h('div', {}, tramo(visibles, etiqueta), h('ul.lista-l', {}, visibles.map((p) => h('li', {}, h('i.mues', { estilo: { background: p.color } }),
    p.enlace ? h('a', { href: p.enlace, estilo: { color: 'inherit' } }, p.nombre) : h('span', {}, p.nombre, p.nota && h('span.suave.peq', {}, `  ${p.nota}`)), h('span.n', {}, eur(p.valor)), h('span.n.suave.der', { estilo: { width: '44px' } }, pct(p.valor / total))))));
}
