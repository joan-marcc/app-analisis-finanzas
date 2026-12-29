// Informes: el cierre de cada mes y el archivo de los que has guardado.
import { h, pedir, eur0, dinero, mesLargo, mesEje, titulo, pestanas, tabla, td, tdr, intentar, avisar, plural } from '../util.js';
import { columnas } from '../graficos.js';
import cierre from './cierre.js';
import renta from './renta.js';
import { estadoInforme, guardarInformes, haCambiado, nombrePeriodo } from './informe.js';

export default async function informes(ctx) {
  const { E, sub, cabecera, titulo: nombre, recargar } = ctx, pestana = ['guardados', 'renta'].includes(sub) ? sub : 'cierre';
  const menu = pestanas('informes', [['cierre', 'Cierre mensual'], ['renta', 'Datos para la renta'], ['guardados', 'Informes guardados']], pestana);
  if (pestana === 'cierre') return [cabecera(nombre), menu, await cierre(ctx)];
  if (pestana === 'renta') return [cabecera(nombre), menu, await renta(ctx)];

  const d = await pedir('informes'), meses = d.informes.filter((i) => i.periodo.length === 7).reverse();
  const faltan = d.informes.filter((i) => !i.archivo || haCambiado(i)).map((i) => i.periodo);
  const todos = h('button.boton.pri', { type: 'button', onclick: async () => {
    todos.disabled = true;
    if (await intentar(async () => { await guardarInformes(E, faltan, (k, n) => { todos.textContent = `Guardando ${k} de ${n}…`; }); return true; })) avisar(`${plural(faltan.length, 'informe guardado', 'informes guardados')}.`);
    recargar();
  } }, `Guardar los que faltan (${faltan.length})`);
  const uno = (i) => {
    const b = h('button.enlace', { type: 'button', onclick: async () => {
      b.textContent = 'Guardando…';
      if (await intentar(async () => { await guardarInformes(E, [i.periodo]); return true; })) avisar('Informe guardado.');
      recargar();
    } }, i.archivo ? 'Actualizar' : 'Guardar');
    return b;
  };
  return [cabecera(nombre), menu, h('div.pila', {},
    meses.length > 1 && h('section', {}, titulo('Tu historial, mes a mes'), columnas({ etiquetas: mesEje(meses.map((i) => i.periodo)), titulos: meses.map((i) => mesLargo(i.periodo)),
      series: [{ nombre: 'Ingresos', color: 'var(--s1)', valores: meses.map((i) => i.cifras.ingresos) }, { nombre: 'Gastos', color: 'var(--s2)', valores: meses.map((i) => i.cifras.gastos) }, { nombre: 'Ahorro', color: 'var(--s3)', valores: meses.map((i) => i.cifras.ahorro) }] })),
    h('section', {}, titulo('Archivo', 'Cada informe es una página con todos los análisis y sus gráficas dentro. Se guarda en tu ordenador, se abre sin la aplicación y se puede imprimir en PDF. No cambia aunque después corrijas algo; si las cifras ya no coinciden, te aviso aquí.', faltan.length > 0 && todos),
      tabla(['Periodo', 'Estado', { der: 'Ingresos' }, { der: 'Gastos' }, { der: 'Ahorro' }, { der: 'Patrimonio' }, ''], d.informes.map((i) => h('tr', {},
        td(h('strong', {}, nombrePeriodo(i.periodo)), !i.completo && h('span.suave.peq', {}, '  sin terminar'), i.huecos.length > 0 && h('span.neg.peq', { estilo: { display: 'block' } }, 'Faltan días'), i.pendientes > 0 && h('span.suave.peq', { estilo: { display: 'block' } }, `${i.pendientes} por aclarar`)),
        h('td.peq', { clase: haCambiado(i) ? 'neg' : 'suave' }, estadoInforme(i)), tdr(eur0(i.cifras.ingresos)), tdr(eur0(i.cifras.gastos)), tdr(dinero(i.cifras.ahorro, eur0)), tdr(eur0(i.cifras.patrimonio)),
        tdr(h('div.opc', { estilo: { justifyContent: 'flex-end', gap: '14px', flexWrap: 'nowrap' } }, i.archivo && h('a', { href: `informes/${i.archivo}`, target: '_blank', rel: 'noopener' }, 'Abrir'), uno(i)))))),
      h('p.suave.peq', { estilo: { marginTop: '12px' } }, `Están en «${d.carpeta}» y en tu copia de seguridad.`)))];
}
