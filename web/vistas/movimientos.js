import { h, pedir, eur, fecha, apunte, selectorCategoria, nombreCat, tabla, td, tdr, avisar, plural } from '../util.js';
import { abrirFicha, cambiar } from './ficha.js';

const PAGINA = 150;
let mostradas = PAGINA, ultima = '';

export default async function movimientos({ E, q, periodo, cabecera, titulo, recargar }) {
  const rango = q.desde ? { desde: q.desde, hasta: q.hasta } : { desde: periodo.desde, hasta: periodo.hasta };
  const filtro = { ...q, ...rango };
  if (JSON.stringify(filtro) !== ultima) { mostradas = PAGINA; ultima = JSON.stringify(filtro); }
  const d = await pedir('movimientos', filtro);
  const ir = (cambios) => {
    const p = Object.fromEntries(Object.entries({ ...q, ...cambios }).filter(([, v]) => v));
    location.hash = `#/movimientos?${new URLSearchParams(p)}`;
  };

  const texto = h('input', { type: 'search', placeholder: 'Buscar comercio, nota, categoría o importe', valor: q.q || '', 'aria-label': 'Buscar' });
  texto.addEventListener('change', () => ir({ q: texto.value.trim() }));
  const cat = h('select', { 'aria-label': 'Categoría' }, h('option', { value: '' }, 'Todas las categorías'),
    E.categorias.filter((c) => !c.padre).map((p) => h('optgroup', { label: p.nombre }, h('option', { value: p.id }, `Todo: ${p.nombre}`), E.categorias.filter((c) => c.padre === p.id).map((c) => h('option', { value: c.id }, c.nombre)))));
  cat.value = q.cat || '';
  cat.addEventListener('change', () => ir({ cat: cat.value }));
  const bancos = E.cuentas.filter((c) => ['principal', 'banco'].includes(c.tipo)), banco = h('select', { 'aria-label': 'Cuenta' }, h('option', { value: '' }, 'Todas las cuentas'), bancos.map((c) => h('option', { value: c.id }, c.tipo === 'principal' ? 'Revolut' : c.nombre)));
  banco.value = q.cuenta || '';
  banco.addEventListener('change', () => ir({ cuenta: banco.value }));
  const deQuien = Object.fromEntries(bancos.filter((c) => c.tipo === 'banco').map((c) => [c.id, c.nombre]));
  const chip = (t, k) => h('span.chip', {}, t, h('button', { type: 'button', 'aria-label': 'Quitar filtro', onclick: () => ir(Object.fromEntries(k.map((x) => [x, '']))) }, '×'));

  // Selección múltiple
  const elegidos = new Set();
  const barra = h('div.barra-sel', { hidden: true });
  const catVarios = selectorCategoria(E, '', { vacio: 'Cambiar categoría a…', 'aria-label': 'Nueva categoría' });
  const etiqueta = h('input', { placeholder: 'Etiqueta, p. ej. Tailandia', 'aria-label': 'Etiqueta' });
  const cuantos = h('strong'), siempre = h('input', { type: 'checkbox' });
  const recordar = h('label.marca-c', { hidden: true }, siempre, 'Recordarlo para esos comercios');
  catVarios.addEventListener('change', () => { recordar.hidden = !catVarios.value; });
  barra.append(cuantos, catVarios, recordar, etiqueta, h('button.boton.pri', { type: 'button', onclick: async () => {
    const datos = { ids: [...elegidos] };
    if (catVarios.value) Object.assign(datos, { cat: catVarios.value, siempre: siempre.checked });
    if (etiqueta.value.trim()) datos.etiqueta = etiqueta.value;
    if (!datos.cat && !datos.etiqueta) return avisar('Elige una categoría o escribe una etiqueta.', { mal: true });
    await cambiar(datos, `${plural(elegidos.size, 'movimiento cambiado', 'movimientos cambiados')}.`, recargar);
  } }, 'Aplicar'));
  const contar = () => { barra.hidden = !elegidos.size; cuantos.textContent = plural(elegidos.size, 'seleccionado', 'seleccionados'); };

  // Lo que mueves entre tus cuentas no es ni entrada ni salida: va en gris y sin signo
  const propio = (m) => !m.partes && ['traspaso', 'inversion'].includes(E.categorias.find((c) => c.id === m.cat)?.tipo);
  const visibles = d.movimientos.slice(0, mostradas), casillas = [];
  const todas = h('input', { type: 'checkbox', 'aria-label': 'Seleccionar todos los de la lista', onchange: () => {
    casillas.forEach((c) => { c.checked = todas.checked; });
    d.movimientos.forEach((m) => (todas.checked ? elegidos.add(m.id) : elegidos.delete(m.id)));
    contar();
  } });
  const filas = visibles.map((m) => {
    const c = h('input', { type: 'checkbox', 'aria-label': `Seleccionar ${m.nombre}`, onclick: (e) => e.stopPropagation(), onchange: () => { if (c.checked) elegidos.add(m.id); else elegidos.delete(m.id); contar(); } });
    casillas.push(c);
    return h('tr.pulsa', { onclick: () => abrirFicha(E, m.id, recargar) },
      h('td', { estilo: { width: '34px' }, onclick: (e) => e.stopPropagation() }, c), h('td.suave', { estilo: { whiteSpace: 'nowrap' } }, fecha(m.fecha)),
      td(h('button.enlace', { type: 'button', estilo: { color: 'inherit' }, onclick: (e) => { e.stopPropagation(); abrirFicha(E, m.id, recargar); } }, m.nombre), (m.nota || m.etiqueta || deQuien[m.cuenta]) && h('span.suave.peq', { estilo: { display: 'block' } }, [deQuien[m.cuenta], m.etiqueta && `#${m.etiqueta}`, m.nota].filter(Boolean).join('  '))),
      td(h('span.chip', { clase: m.revisar ? 'ojo' : '' }, m.partes ? `Dividido en ${m.partes.length}` : nombreCat(E, m.cat), m.enlace ? ' (devolución)' : '')), tdr(propio(m) ? h('span.n.suave', {}, eur(q.cuenta ? m.importe : Math.abs(m.importe))) : apunte(m.importe)));
  });

  return [
    cabecera(titulo, { conPeriodo: !q.desde }),
    h('div.filtros', {}, texto, cat, bancos.length > 1 && banco, q.desde && chip(`${fecha(q.desde)} a ${fecha(q.hasta > E.fin ? E.fin : q.hasta)}`, ['desde', 'hasta']), q.clave && chip(d.movimientos[0]?.nombre || q.clave, ['clave']),
      q.etiqueta && chip(`#${q.etiqueta}`, ['etiqueta']), q.max && chip(`Menos de ${eur(+q.max)}`, ['max'])),
    h('p.suave', { estilo: { marginBottom: '10px' } }, `${plural(d.movimientos.length, 'movimiento', 'movimientos')}. Entran ${eur(d.entra)} y salen ${eur(-d.sale)}.${d.propio ? ` Aparte, has movido ${eur(d.propio)} entre tus cuentas e inversiones.` : ''}`),
    d.movimientos.length ? tabla([todas, 'Fecha', 'Movimiento', 'Categoría', { der: 'Importe' }], filas, { class: 'movs' }) : h('p.vacio', {}, 'No hay movimientos con estos filtros.'),
    d.movimientos.length > mostradas && h('p', { estilo: { marginTop: '16px' } }, h('button.boton', { type: 'button', onclick: () => { mostradas += PAGINA * 2; recargar(); } }, `Ver más (quedan ${d.movimientos.length - mostradas})`)),
    barra,
  ];
}
