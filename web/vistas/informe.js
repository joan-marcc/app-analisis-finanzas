// Informe guardado: compone todos los análisis de un periodo en una página fija, con sus gráficas, y la guarda.
import { h, pedir, enviar, eur, eur0, pct, dinero, signo, fecha, mesCorto, mesLargo, mesEje, titulo, intentar, avisar, mayus, plural, abrirInforme, enlaceInforme, MOVIL } from '../util.js';
import { linea, reparto } from '../graficos.js';
import { cifras, concentrado, porGrupo } from './comun.js';
import { resultados, balance, caja } from './estado.js';
import { fijo as gastosFijo } from './gastos.js';
import { cuerpo as inversiones } from './inversiones.js';
import { confirmados } from './viajes.js';
import { cuerpo as cierre } from './cierre.js';
import { conclusiones, graficas } from './prevision.js';
import { cuerpo as renta } from './renta.js';
import { grafica as llenado, tablaObjetivos } from './objetivos.js';

const finMes = (m) => `${m}-${String(new Date(+m.slice(0, 4), +m.slice(5), 0).getDate()).padStart(2, '0')}`;
export const nombrePeriodo = (p) => (p.length === 7 ? mayus(mesLargo(p)) : `Año ${p}`);

async function componer(E, p) {
  const mensual = p.length === 7;
  const periodo = mensual ? { desde: `${p}-01`, hasta: finMes(p) } : { desde: `${p}-01-01`, hasta: `${p}-12-31`, anual: 1 };
  const [r, e, g, i, v, c, prev, fiscal, metas] = await Promise.all([pedir('resumen', periodo), pedir('estados', { ...periodo, vista: 'caja' }), pedir('gastos', { ...periodo, vista: 'caja' }), pedir('inversiones', periodo), pedir('viajes', periodo),
    mensual ? pedir('cierre', { mes: p }) : null, pedir('prevision'), mensual ? null : pedir('renta', { anio: p }), pedir('objetivos')]);
  const grupos = porGrupo(r.balance), parte = (t, ...x) => h('section.parte', {}, h('h2', {}, t), ...x);
  const faltan = E.huecos.filter(([a, b]) => a <= e.hasta && b >= e.desde);
  const alDia = e.hasta >= E.fin;     // la previsión y los avisos solo tienen sentido si el periodo es el último
  return h('article.informe', {},
    h('header.portada', {}, h('p.suave', {}, E.ajustes.nombre), h('h1', {}, mensual ? `Cierre de ${mesLargo(p)}` : `Cuentas anuales ${p}`),
      h('p.suave', {}, `Del ${fecha(e.desde)} al ${fecha(e.hasta)}. Guardado el ${fecha(E.hoy)}.`),
      faltan.length > 0 && h('p.nota-c', { estilo: { marginTop: '14px' } }, `Sin datos ${faltan.map(([a, b]) => `del ${fecha(a)} al ${fecha(b)}`).join(', ')}: ningún extracto cubría esos días.`),
      r.entradas_pendientes.n > 0 && h('p.nota-c', { estilo: { marginTop: '14px' } }, `Cifras provisionales: ${r.entradas_pendientes.n === 1 ? 'quedaba' : 'quedaban'} ${plural(r.entradas_pendientes.n, 'entrada', 'entradas')} por aclarar, de ${eur(r.entradas_pendientes.importe)}.`)),
    c ? parte('El mes en una página', cierre(E, c)) : parte('El año en una página', h('div.pila', {},
      cifras(['Ingresos', eur0(r.ingresos)], ['Gastos', eur0(r.gastos), `${eur0(r.gastos / r.meses.length)} al mes`], ['Ahorro', dinero(r.ahorro, eur0), r.ahorro < 0 ? 'has gastado más de lo ingresado' : r.ingresos > 0 ? `el ${pct(r.ahorro / r.ingresos)} de lo ingresado` : null], ['Patrimonio', eur0(r.balance.patrimonio), `${signo(r.balance.patrimonio - r.inicial, eur0)} en el periodo`]),
      h('section', {}, titulo('Cómo ha evolucionado tu patrimonio'), linea({ nombre: 'Patrimonio neto', alto: 250, desdeCero: true, puntos: r.evolucion.map((x, k) => ({ etiqueta: k ? mesCorto(x.fecha) : 'Inicio', titulo: fecha(x.fecha), valor: x.patrimonio })) })))),
    parte('Dónde está tu patrimonio', reparto(grupos.map((x) => ({ ...x, nota: x.partidas.filter((y) => y.valor).map((y) => y.nombre).join(', ') })), 'Reparto de tu patrimonio'), r.concentracion?.parte > 0.5 && concentrado(r.concentracion, true)),
    parte('Estado financiero', h('div.pila', {}, resultados(e), balance(e), caja(e))),
    g.categorias.length > 0 && parte('Gastos', gastosFijo(E, g, periodo)),
    v.etiquetados.length > 0 && parte('Viajes y proyectos', confirmados(v, periodo)),
    (i.destinos.length > 0 || i.valor.some((x) => x.valor)) && parte('Inversiones', inversiones(i, E)),
    fiscal && (fiscal.ventas.length > 0 || fiscal.cobros.length > 0) && parte('Datos para la renta', renta(fiscal)),
    alDia && metas.objetivos.length > 0 && parte('Objetivos de ahorro', h('div.pila', {}, tablaObjetivos(metas.objetivos), llenado(metas.objetivos, metas.puntos))),
    alDia && prev && prev.supuestos.sueldo > 0 && parte('Previsión a 12 meses', h('div.pila', {}, conclusiones(prev), graficas(prev, { fijo: true }))));
}

let hoja;       // la hoja de estilos con la letra incluida, para que el informe no dependa de nada
async function estilo() {
  if (hoja) return hoja;
  const css = await (await fetch('estilo.css')).text(), letra = new Uint8Array(await (await fetch('fuentes/instrument-sans.woff2')).arrayBuffer());
  let binario = '';
  for (let k = 0; k < letra.length; k += 8192) binario += String.fromCharCode(...letra.subarray(k, k + 8192));
  hoja = `${css.replace('fuentes/instrument-sans.woff2', `data:font/woff2;base64,${btoa(binario)}`)}\nbody { display: block; padding: clamp(24px, 5vw, 48px) clamp(16px, 3.3vw, 32px) 90px } .informe a { color: inherit; text-decoration: none } @media (max-width: 760px) { .graf svg { height: auto } }`;
  return hoja;
}

/** Dibuja el informe fuera de la vista, espera a las gráficas y devuelve la página completa. */
async function pagina(E, p) {
  const cuerpo = await componer(E, p), molde = h('div.molde', { 'aria-hidden': 'true', estilo: MOVIL ? { width: `${Math.min(innerWidth - 32, 620)}px` } : null }, cuerpo);
  document.body.append(molde);
  try {
    const graficas = () => [...cuerpo.querySelectorAll('svg')];
    for (let k = 0; graficas().some((x) => !x.childNodes.length); k++) {
      if (k > 100) throw new Error('No he podido dibujar las gráficas. Deja esta pestaña a la vista mientras se guarda.');
      await new Promise((ok) => setTimeout(ok, 40));
    }
    await new Promise((ok) => setTimeout(ok, 60));
    // Lo que se pulsa no tiene sentido en una página fija: los desplegables se abren y los botones se quitan
    cuerpo.querySelectorAll('tr.hija').forEach((x) => { x.hidden = false; });
    cuerpo.querySelectorAll('button.abre').forEach((x) => x.replaceWith(x.textContent));
    cuerpo.querySelectorAll('button, .ayuda-t, .zona').forEach((x) => x.remove());
    cuerpo.querySelectorAll('a').forEach((x) => { if (/^Ver /.test(x.textContent)) x.replaceWith(h('span')); else x.replaceWith(...x.childNodes); });
    cuerpo.querySelectorAll('[tabindex]').forEach((x) => x.removeAttribute('tabindex'));
    const doc = document.implementation.createHTMLDocument(`${E.ajustes.nombre} · ${nombrePeriodo(p)}`);
    doc.documentElement.lang = 'es';
    doc.documentElement.dataset.tema = 'claro';
    const utf = doc.createElement('meta'); utf.setAttribute('charset', 'utf-8'); doc.head.prepend(utf);
    const ancho = doc.createElement('meta'); ancho.name = 'viewport'; ancho.content = 'width=device-width, initial-scale=1'; utf.after(ancho);
    const css = doc.createElement('style'); css.textContent = await estilo(); doc.head.append(css);
    doc.body.append(doc.importNode(cuerpo, true));
    return `<!doctype html>\n${doc.documentElement.outerHTML}`;
  } finally { molde.remove(); }
}

/** Guarda el informe de uno o varios periodos, uno detrás de otro. */
export async function guardarInformes(E, periodos, alAvanzar = () => {}) {
  for (const [k, p] of periodos.entries()) {
    alAvanzar(k + 1, periodos.length);
    await enviar('informe', { periodo: p, titulo: nombrePeriodo(p), html: await pagina(E, p) });
  }
}

const QUE = { ingresos: 'ingresos', gastos: 'gastos', ahorro: 'ahorro', patrimonio: 'patrimonio' };
export const haCambiado = (i) => i.archivo && i.cambios.length > 0;
export const estadoInforme = (i) => (!i.archivo ? 'Sin guardar' : haCambiado(i) ? `Han cambiado: ${i.cambios.map((k) => QUE[k]).join(', ')}` : `Guardado el ${fecha(i.guardado)}`);

export function botonGuardar(E, i, recargar) {
  const b = h('button.boton', { type: 'button', clase: i.archivo && !haCambiado(i) ? '' : 'pri', onclick: async () => {
    b.disabled = true; b.textContent = 'Guardando…';
    if (await intentar(async () => { await guardarInformes(E, [i.periodo]); return true; })) avisar(`Informe de ${nombrePeriodo(i.periodo).toLowerCase()} guardado.`, { accion: 'Abrir', alPulsar: () => abrirInforme(`${i.periodo.length === 7 ? 'mes' : 'anio'}-${i.periodo}.html`) });
    recargar();
  } }, i.archivo ? 'Actualizar informe' : 'Guardar informe');
  return h('div.opc', { estilo: { alignItems: 'center' } }, h('span.suave.peq', {}, estadoInforme(i)), i.archivo && enlaceInforme(i.archivo, 'boton'), b);
}
