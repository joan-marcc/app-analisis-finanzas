// Arranque, navegación, periodo e importación.
import { h, pedir, enviar, subir, avisar, intentar, segmentado, mesLargo, plural, MESES } from './util.js';
import { ocultarGlobo } from './graficos.js';
import resumen from './vistas/resumen.js';
import aclarar from './vistas/aclarar.js';
import estado from './vistas/estado.js';
import gastos from './vistas/gastos.js';
import inversiones from './vistas/inversiones.js';
import plan from './vistas/plan.js';
import patrimonio from './vistas/patrimonio.js';
import informes from './vistas/informes.js';
import movimientos from './vistas/movimientos.js';
import ajustes from './vistas/ajustes.js';
import bienvenida from './vistas/bienvenida.js';

const VISTAS = {
  resumen: ['Resumen', resumen], estado: ['Estado financiero', estado], gastos: ['Gastos', gastos],
  inversiones: ['Inversiones', inversiones], plan: ['Planificación', plan], patrimonio: ['Bienes y cuentas', patrimonio],
  informes: ['Informes', informes],
  movimientos: ['Movimientos', movimientos], aclarar: ['Clasificación', aclarar], ajustes: ['Ajustes', ajustes],
};
const principal = document.getElementById('principal');
const guardado = (k, v) => { try { return v === undefined ? localStorage.getItem(k) : localStorage.setItem(k, v); } catch { return null; } };

let E = null;               // estado general que devuelve el servidor
let per = { tipo: 'anio' }; // periodo elegido
let turno = 0;

// ------------------------------------------------------------------ periodo
const dos = (n) => String(n).padStart(2, '0');
const finMes = (a, m) => `${a}-${dos(m)}-${dos(new Date(a, m, 0).getDate())}`;
function mover(m, n) {
  const i = +m.slice(0, 4) * 12 + +m.slice(5, 7) - 1 + n;
  return `${Math.floor(i / 12)}-${dos(i % 12 + 1)}`;
}
function periodo() {
  const ultimo = E.fin.slice(0, 7), primero = E.inicio.slice(0, 7);
  if (per.tipo === 'mes') {
    const m = per.mes && per.mes >= primero && per.mes <= ultimo ? per.mes : ultimo;
    return { desde: `${m}-01`, hasta: finMes(+m.slice(0, 4), +m.slice(5)), texto: mesLargo(m), previo: m > primero ? { tipo: 'mes', mes: mover(m, -1) } : null, siguiente: m < ultimo ? { tipo: 'mes', mes: mover(m, 1) } : null };
  }
  if (per.tipo === '12m') {
    const m = mover(ultimo, -11);
    return { desde: `${m}-01`, hasta: E.fin, texto: 'Últimos 12 meses' };
  }
  const a = per.anio >= +primero.slice(0, 4) && per.anio <= +ultimo.slice(0, 4) ? per.anio : +ultimo.slice(0, 4);
  return { desde: `${a}-01-01`, hasta: `${a}-12-31`, texto: String(a), previo: a > +primero.slice(0, 4) ? { tipo: 'anio', anio: a - 1 } : null, siguiente: a < +ultimo.slice(0, 4) ? { tipo: 'anio', anio: a + 1 } : null };
}
function ponerPeriodo(p) {
  per = p;
  guardado('yosa-periodo', JSON.stringify(p));
  pintar();
}
function controlPeriodo() {
  const p = periodo();
  const paso = (destino, texto, etiqueta) => h('button', { type: 'button', 'aria-label': etiqueta, disabled: !destino, onclick: () => ponerPeriodo(destino) }, texto);
  return [
    per.tipo !== '12m' && h('div.paso', {}, paso(p.previo, '‹', 'Anterior'), h('b', {}, p.texto), paso(p.siguiente, '›', 'Siguiente')),
    segmentado([['mes', 'Mes'], ['anio', 'Año'], ['12m', '12 meses']], per.tipo, (t) => ponerPeriodo({ tipo: t }), 'Periodo'),
  ];
}

// --------------------------------------------------------------- navegación
function lateral(activa) {
  const nav = document.getElementById('lateral');
  const enlace = (id) => h('a', { href: `#/${id}`, 'aria-current': id === activa ? 'page' : null }, VISTAS[id][0],
    id === 'aclarar' && E.revisar > 0 && h('span.cuenta', {}, E.revisar));
  nav.replaceChildren(
    h('div.marca', {}, E.ajustes.nombre || 'Yo, S.A.'),
    h('div.ejercicio', {}, E.vacio ? 'Tus cuentas, como una empresa' : `Datos hasta el ${+E.fin.slice(8)} de ${MESES[+E.fin.slice(5, 7) - 1]}`),
    ...(E.vacio ? [enlace('ajustes')] : [
      ...['resumen', 'estado', 'gastos', 'inversiones', 'plan', 'patrimonio', 'informes'].map(enlace), h('hr'),
      ...['movimientos', 'aclarar', 'ajustes'].map(enlace)]),
    h('div.fin', {}, h('button.boton', { type: 'button', onclick: elegir }, 'Subir extracto')));
}
const cabecera = (texto, { conPeriodo = false, dcha } = {}) => h('div.cabecera', {}, h('h1', {}, texto), h('div.dcha', {}, dcha, conPeriodo && controlPeriodo()));

async function pintar({ mantener = false } = {}) {
  const mio = ++turno;
  const [ruta, consulta = ''] = location.hash.replace(/^#\/?/, '').split('?');
  const [id, sub] = ruta.split('/');
  principal.classList.add('cargando');
  ocultarGlobo();
  try {
    const nuevo = await pedir('estado');
    if (mio !== turno) return;
    E = nuevo;
    const activa = VISTAS[id] ? id : 'resumen';
    const y = scrollY;
    lateral(activa);
    document.title = `${VISTAS[activa][0]} · ${E.ajustes.nombre}`;
    const [, vista] = E.vacio && activa !== 'ajustes' ? [null, bienvenida] : VISTAS[activa];
    const contenido = await vista({ E, sub, q: Object.fromEntries(new URLSearchParams(consulta)), periodo: periodo(), cabecera, titulo: VISTAS[activa][0], recargar: () => pintar({ mantener: true }), elegir, importar });
    if (mio !== turno) return;
    principal.replaceChildren(...[contenido].flat().filter(Boolean));
    scrollTo(0, mantener ? y : 0);
  } catch (e) {
    if (mio !== turno) return;
    principal.replaceChildren(h('div.vacio', {}, h('h2', {}, 'No se ha podido cargar'), h('p', {}, e.message), h('p', {}, h('button.boton', { onclick: () => pintar() }, 'Reintentar'))));
    console.error(e);
  } finally {
    if (mio === turno) principal.classList.remove('cargando');
  }
}

// --------------------------------------------------------------- importación
const entrada = document.getElementById('archivo');
function elegir() { entrada.value = ''; entrada.click(); }
entrada.addEventListener('change', () => importar([...entrada.files]));

async function importar(archivos) {
  let extracto = null;
  for (const a of archivos) {
    if (!/\.(csv|xlsx|json)$/i.test(a.name)) { avisar(`«${a.name}» no es un CSV ni un Excel.`, { mal: true }); continue; }
    const r = await intentar(() => subir(a));
    if (!r) continue;
    if (r.clase === 'config') avisar('Configuración cargada.');
    else if (r.clase === 'copia') avisar('Copia de seguridad restaurada.');
    else if (r.clase === 'detalle') detalle(r);
    else extracto = r;
  }
  if (extracto) {
    let g = null;
    if (E.ajustes.tiene_gemini) {
      avisar('Preguntando a Gemini por los comercios nuevos…');
      g = await intentar(() => enviar('gemini'));
    }
    const n = (await pedir('estado')).revisar;
    avisar(`${plural(extracto.nuevos, 'movimiento nuevo', 'movimientos nuevos')} de ${extracto.movimientos}. ${n ? `Quedan ${n} por aclarar.` : 'Todo clasificado.'}`,
      n ? { accion: 'Aclarar', alPulsar: () => { location.hash = '#/aclarar'; } } : {});
    if (g?.resueltos) avisar(`Gemini ha clasificado ${plural(g.resueltos, 'comercio', 'comercios')}. Conviene comprobarlo.`, { accion: 'Comprobar', alPulsar: () => { location.hash = '#/aclarar/calidad'; } });
    extracto.avisos.forEach((t) => avisar(t, { mal: true }));
    if (location.hash.startsWith('#/resumen')) pintar(); else location.hash = '#/resumen';
  } else pintar();
}

/** Resultado de subir el extracto normal de la cuenta, que solo completa datos. */
function detalle(r) {
  if (r.identificados) avisar(`He puesto nombre a ${r.identificados} de ${plural(r.bizum, 'entrada sin remitente', 'entradas sin remitente')}.`, { accion: 'Aclarar', alPulsar: () => { location.hash = '#/aclarar'; } });
  else avisar(`Este extracto coincide con ${plural(r.coinciden, 'movimiento', 'movimientos')}, pero tampoco dice quién te envía los Bizum.`, { mal: true });
}

const telon = document.getElementById('soltar');
let dentro = 0;
const conArchivos = (e) => [...(e.dataTransfer?.types || [])].includes('Files');
addEventListener('dragenter', (e) => { if (conArchivos(e)) { dentro++; telon.hidden = false; } });
addEventListener('dragleave', (e) => { if (conArchivos(e) && --dentro <= 0) { dentro = 0; telon.hidden = true; } });
addEventListener('dragover', (e) => { if (conArchivos(e)) e.preventDefault(); });
addEventListener('drop', (e) => {
  if (!conArchivos(e)) return;
  e.preventDefault(); dentro = 0; telon.hidden = true;
  importar([...e.dataTransfer.files]);
});

const tema = guardado('yosa-tema');
if (tema) document.documentElement.dataset.tema = tema;
try { per = JSON.parse(guardado('yosa-periodo')) || per; } catch { /* valor antiguo */ }
addEventListener('hashchange', () => { document.querySelectorAll('dialog').forEach((d) => d.close()); pintar(); });
pintar();
