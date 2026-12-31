// Arranque, navegación, periodo e importación.
import { h, pedir, enviar, subir, avisar, intentar, segmentado, dialogo, eur, fecha, mesLargo, plural, MESES, MOVIL } from './util.js';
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
import { asegurar } from './vistas/movil.js';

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
let olvidado = null;        // copia con decisiones tuyas que aquí no están: se ofrece al terminar de pintar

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
    return { desde: `${m}-01`, hasta: E.fin, texto: 'Últimos 12 meses', anual: 1 };
  }
  const a = per.anio >= +primero.slice(0, 4) && per.anio <= +ultimo.slice(0, 4) ? per.anio : +ultimo.slice(0, 4);
  return { desde: `${a}-01-01`, hasta: `${a}-12-31`, texto: String(a), anual: 1, previo: a > +primero.slice(0, 4) ? { tipo: 'anio', anio: a - 1 } : null, siguiente: a < +ultimo.slice(0, 4) ? { tipo: 'anio', anio: a + 1 } : null };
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
  // En pantallas estrechas, lo de cada día abajo, al alcance del pulgar, y el resto en «Más»
  const dia = ['resumen', 'gastos', 'movimientos', 'aclarar'], otras = Object.keys(VISTAS).filter((id) => !dia.includes(id));
  const boton = (id, texto) => h('a', { href: `#/${id}`, 'aria-current': id === activa ? 'page' : null }, icono(id), h('span', {}, texto), id === 'aclarar' && E.revisar > 0 && h('span.cuenta', {}, E.revisar));
  const mas = () => dialogo({ titulo: E.ajustes.nombre || 'Yo, S.A.' }, (cerrar) => [
    !E.vacio && h('p.suave.peq', {}, `Datos hasta el ${fecha(E.fin)}`),
    h('div.hoja-l', {}, otras.map((id) => h('a', { href: `#/${id}`, 'aria-current': id === activa ? 'page' : null, onclick: () => id === activa && cerrar() }, VISTAS[id][0]))),
    h('button.boton.pri', { type: 'button', onclick: () => { cerrar(); elegir(); } }, 'Subir extracto')]).classList.add('hoja');
  const abajo = document.getElementById('abajo');
  abajo.hidden = E.vacio;
  abajo.replaceChildren(...dia.map((id) => boton(id, id === 'aclarar' ? 'Aclarar' : VISTAS[id][0])),
    h('button', { type: 'button', 'aria-haspopup': 'dialog', 'aria-current': otras.includes(activa) ? 'page' : null, onclick: mas }, icono('mas'), h('span', {}, 'Más')));
}
const TRAZOS = {
  resumen: 'M4 11.5 12 5l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5h-5v5H5a1 1 0 0 1-1-1z', gastos: 'M5 20V11M12 20V4M19 20v-6',
  movimientos: 'M4 8h14M14.5 4.5 18 8l-3.500 3.500M20 16H6M9.500 12.500 6 16l3.500 3.500', aclarar: 'M12 20.500a8.500 8.500 0 1 1 0-17 8.500 8.500 0 0 1 0 17zM9.700 9.700c0-1.400 1-2.200 2.300-2.200s2.300.8 2.300 2c0 1.700-2.300 1.900-2.300 3.700M12 16.300v.1',
  mas: 'M4 7h16M4 12h16M4 17h16',
};
function icono(id) {
  const NS = 'http://www.w3.org/2000/svg', e = document.createElementNS(NS, 'svg'), p = document.createElementNS(NS, 'path');
  e.setAttribute('viewBox', '0 0 24 24'); e.setAttribute('aria-hidden', 'true'); p.setAttribute('d', TRAZOS[id]);
  e.append(p);
  return e;
}
const cabecera = (texto, { conPeriodo = false, dcha } = {}) => h('div.cabecera', {}, h('h1', {}, texto), !E.vacio && h('button.boton.estrecho', { type: 'button', onclick: elegir }, 'Subir'), (dcha || conPeriodo) && h('div.dcha', {}, dcha, conPeriodo && controlPeriodo()));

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
    const fila = principal.querySelector('.pestanas'), actual = fila?.querySelector('[aria-current]');
    if (actual) fila.scrollLeft = actual.offsetLeft - (fila.clientWidth - actual.offsetWidth) / 2;      // en el móvil las pestañas se deslizan
    if (olvidado) { recuperar(olvidado); olvidado = null; }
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
  if (MOVIL) asegurar();
  let extracto = null, mi = false;
  // Revolut primero: MyInvestor necesita sus fechas para emparejar los traspasos
  const orden = [...archivos].sort((a, b) => /consolidated/i.test(b.name) - /consolidated/i.test(a.name));
  for (const a of orden) {
    if (!/\.(csv|xlsx?|json)$/i.test(a.name)) { avisar(`«${a.name}» no es un CSV ni un Excel.`, { mal: true }); continue; }
    let r = await intentar(() => subir(a));
    if (r?.clase === 'dudoso') r = (await esDeMyInvestor(a, r)) && await intentar(() => subir(a, { 'X-Banco': 'myinvestor' }));
    if (!r) continue;
    if (r.olvidado) olvidado = r.olvidado;
    if (r.clase === 'myinvestor') { deMyInvestor(r); mi = true; continue; }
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
    if (extracto.huecos.length) avisar(`Faltan movimientos entre extractos: ${extracto.huecos.map(([a, b]) => `del ${fecha(a)} al ${fecha(b)}`).join(', ')}.`, { mal: true });
    if (location.hash.startsWith('#/resumen')) pintar(); else location.hash = '#/resumen';
  } else if (mi && !location.hash.startsWith('#/inversiones')) location.hash = '#/inversiones';
  else pintar();
}

const esDeMyInvestor = (a, r) => new Promise((ok) => {
  dialogo({ titulo: '¿Es de tu cuenta de MyInvestor?' }, (cerrar) => {
    const responder = (v) => () => { ok(v); cerrar(); };
    return h('div.form', {}, h('p', {}, `«${a.name}» parece el extracto de una cuenta, con ${plural(r.movimientos, 'movimiento', 'movimientos')}, pero no dice de qué banco es.`),
      h('div.d-pie', {}, h('button.boton', { type: 'button', onclick: responder(false) }, 'No, no lo subas'), h('button.boton.pri', { type: 'button', onclick: responder(true) }, 'Sí, es de MyInvestor')));
  }).addEventListener('close', () => ok(false));
});

function deMyInvestor(r) {
  if (r.myinvestor === 'plusvalias') return avisar(`Tu fondo ${r.isin} vale ${eur(r.valor)}. Has puesto ${eur(r.invertido)}.`);
  if (r.myinvestor === 'ordenes') return avisar(`${plural(r.nuevas, 'orden nueva', 'órdenes nuevas')} de ${plural(r.fondos, 'fondo', 'fondos')}.`);
  avisar(`MyInvestor: ${plural(r.nuevos, 'movimiento nuevo', 'movimientos nuevos')}${r.traspasos ? ` y ${plural(r.traspasos, 'traspaso emparejado', 'traspasos emparejados')} con Revolut` : ''}.`);
  if (r.sustituida) avisar('El extracto sustituye a la cuenta de MyInvestor que habías apuntado a mano, para no contarla dos veces.');
  if (!r.con_saldo) avisar('Este archivo no trae el saldo. Comprueba que coincide con el de MyInvestor.', { accion: 'Comprobar', alPulsar: () => { location.hash = '#/patrimonio'; } });
}

/** Si borraste todo y vuelves a subir el extracto, tus decisiones siguen en la copia de seguridad. */
function recuperar(c) {
  dialogo({ titulo: '¿Recupero lo que ya habías aclarado?' }, (cerrar) => h('div.form', {},
    h('p', {}, `En tu copia del ${fecha(c.fecha)} hay ${plural(c.decisiones, 'decisión tuya', 'decisiones tuyas')}: categorías de Bizum y comercios, además de vehículos y pagos anuales. Las pongo en su sitio sin tocar los movimientos.`),
    h('div.d-pie', {}, h('button.boton', { type: 'button', onclick: cerrar }, 'No, empiezo de cero'),
      h('button.boton.pri', { type: 'button', onclick: async () => { const r = await intentar(() => enviar('copia_aprender', { archivo: c.archivo })); if (r) { avisar('Recuperado.'); cerrar(); pintar(); } } }, 'Recuperar'))));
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
