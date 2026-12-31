import { h, pedir, enviar, eur, eur0, pct, num, mesLargo, mesCorto, fecha, titulo, tabla, td, tdr, campo, dialogo, selectorCategoria, segmentado, pestanas, cadaCuanto, aCentimos, aTexto, avisar, intentar, nombreCat } from '../util.js';
import { linea, lineas, pista, tope, tramo } from '../graficos.js';
import { pago } from './comun.js';
import prevision from './prevision.js';
import objetivos from './objetivos.js';

/** Formulario de pago periódico; también lo usa la ficha de movimiento. */
export function editarPago(E, c, alGuardar) {
  dialogo({ titulo: c.id ? 'Editar pago periódico' : 'Nuevo pago periódico' }, (cerrar) => {
    const nombre = h('input', { valor: c.nombre || '', required: true, placeholder: 'Seguro de la moto' });
    const importe = h('input', { valor: aTexto(c.importe), inputmode: 'decimal', required: true, placeholder: '398,02' });
    const meses = h('select', {}, [1, 2, 3, 6, 12, 24].map((m) => h('option', { value: m }, cadaCuanto(m))));
    meses.value = c.meses || 12;
    const proxima = h('input', { type: 'date', valor: c.proxima || '' });
    const cat = selectorCategoria(E, c.cat || 'veh.seguro', { tipos: ['gasto'] });
    const info = h('p.nota-c', { hidden: true });
    const calcular = () => {
      const v = aCentimos(importe.value), m = +meses.value;
      info.hidden = !(v > 0);
      if (v > 0) info.replaceChildren(h('strong', {}, `${eur(v / m)} al mes`), E.ingreso_mensual ? `, el ${pct(v / m / E.ingreso_mensual, 1)} de tu sueldo. Al año son ${eur(v * 12 / m)}.` : `. Al año son ${eur(v * 12 / m)}.`);
    };
    importe.addEventListener('input', calcular); meses.addEventListener('change', calcular); calcular();
    return h('form.form', { onsubmit: async (e) => {
      e.preventDefault();
      const v = aCentimos(importe.value);
      if (!(v > 0)) return avisar('Escribe un importe, por ejemplo 398,02.', { mal: true });
      if (await intentar(() => enviar('compromiso', { id: c.id, nombre: nombre.value, importe: v, meses: +meses.value, proxima: proxima.value, cat: cat.value, clave: c.clave }))) { cerrar(); alGuardar(); }
    } },
    campo('Nombre', nombre), h('div.par', {}, campo('Importe de cada pago (€)', importe), campo('Se paga', meses)),
    h('div.par', {}, campo('Próximo pago', proxima, c.clave ? 'Se actualiza solo cuando aparece en tu extracto.' : null), campo('Categoría', cat)), info,
    h('div.d-pie', {}, c.id && h('button.boton.peli', { type: 'button', onclick: async () => { if (await intentar(() => enviar('compromiso_borrar', { id: c.id }))) { cerrar(); alGuardar(); } } }, 'Eliminar'),
      h('button.boton.pri', {}, 'Guardar')));
  });
}

const PESTANAS = [['sueldo', 'Reparto del sueldo'], ['fondos', 'Fondos'], ['presupuesto', 'Presupuesto'], ['objetivos', 'Objetivos'], ['prevision', 'Previsión']];

export default async function plan(ctx) {
  const { E, sub, cabecera, titulo: nombre, recargar } = ctx;
  const pestana = PESTANAS.some(([k]) => k === sub) ? sub : 'sueldo', menu = pestanas('plan', PESTANAS, pestana);
  if (pestana === 'objetivos') return [cabecera(nombre), menu, await objetivos(ctx)];
  if (pestana === 'prevision') return [cabecera(nombre), menu, await prevision(ctx)];
  const p = await pedir('plan');
  const ing = p.ingreso_mensual;
  const cuerpo = { sueldo: () => (ing ? reparto(p, recargar) : h('p.nota-c', {}, 'Para calcular porcentajes necesito tu sueldo mensual. ', h('a', { href: '#/ajustes' }, 'Indícalo en Ajustes'))),
    fondos: async () => [anuales(E, p, recargar), emergencia(p, recargar, await pedir('prevision'))], presupuesto: () => presupuesto(p, recargar) }[pestana];
  return [cabecera(nombre), menu, h('div.pila', {}, await cuerpo())];
}

function reparto(p, recargar) {
  const r = p.reparto;
  const partes = [
    ['Pagos anuales', r.anual, 'var(--s1)', 'para el fondo de gastos anuales'],
    ['Cuotas mensuales', r.mensuales, 'var(--s2)', p.recurrentes.map((x) => x.nombre).join(', ') || 'ninguna detectada'],
    ['Fondo de emergencia', r.emergencia, 'var(--s3)', null, 'aporte_emergencia'],
    ['Inversión', r.inversion, 'var(--s4)', null, 'aporte_inversion'],
    ['Para tu día a día', Math.max(0, r.libre), 'var(--s5)', `de media gastas ${eur0(r.gasto_medio)} al mes, todo incluido`],
  ];
  const editable = (clave, valor, texto) => {
    const i = h('input', { valor: aTexto(valor), inputmode: 'decimal', 'aria-label': `${texto}, euros al mes`, estilo: { width: '110px', textAlign: 'right' } });
    i.addEventListener('change', async () => {
      const v = aCentimos(i.value || '0');
      if (v == null || v < 0) return avisar('Escribe un importe válido.', { mal: true });
      if (await intentar(() => enviar('ajustes', { [clave]: v }))) recargar();
    });
    return i;
  };
  return h('section', {}, titulo('Cada mes, al cobrar', 'Una empresa decide a dónde va cada euro antes de gastarlo. Reparte tu sueldo el día que lo cobras: primero lo que ya sabes que vendrá, luego tus metas, y vives con el resto.'),
    tramo(partes.map(([n, v, c], i) => ({ nombre: n, valor: v, color: c, oscuro: i === 3 })), 'Reparto de tu sueldo'),
    h('div', { estilo: { marginTop: '12px' } }, tabla(['Destino', { der: 'Al mes' }, { der: 'Del sueldo' }], [
      ...partes.map(([n, v, c, nota, clave]) => h('tr', {}, td(h('i.mues', { estilo: { background: c, marginRight: '9px' } }), n, nota && h('span.suave.peq', {}, `  ${nota}`)), tdr(clave ? editable(clave, v, n) : eur(v)), tdr(pct(v / r.ingreso, 1)))),
      h('tr.total', {}, td('Sueldo mensual'), tdr(eur(r.ingreso)), tdr('100 %'))])),
    r.libre < 0 && h('p.nota-c.neg', { estilo: { marginTop: '12px' } }, `Has repartido ${eur(-r.libre)} más de lo que cobras. Baja alguna aportación.`));
}

function anuales(E, p, recargar) {
  const lista = p.compromisos, lejanos = lista.filter((c) => c.meses > 1), ing = p.ingreso_mensual;
  const anual = lista.reduce((t, c) => t + c.anual, 0);
  const sugerencias = p.sugerencias.map((s) => h('div.franja', { estilo: { margin: '0 0 12px' } },
    h('p', {}, h('strong', {}, `¿${s.nombre} es un pago anual? `), `Pagaste ${eur(s.importe)} el ${fecha(s.fecha)}.`),
    h('div.opc', {}, h('button.boton', { type: 'button', onclick: () => editarPago(E, { nombre: s.nombre, importe: s.importe, meses: 12, proxima: s.proxima, cat: s.cat, clave: s.clave }, recargar) }, 'Sí, añadirlo'),
      h('button.boton', { type: 'button', onclick: async () => { if (await intentar(() => enviar('sugerencia_ignorar', { clave: s.clave }))) recargar(); } }, 'No'))));
  const nuevo = h('button.boton.pri', { type: 'button', onclick: () => editarPago(E, {}, recargar) }, 'Añadir pago');
  return h('section', {}, titulo('Fondo de gastos anuales', 'Los pagos anuales no son sorpresas: sabes cuánto y cuándo. Divide cada uno entre 12, aparta esa cantidad todos los meses y, cuando llegue el recibo, el dinero ya estará esperando.', nuevo),
    sugerencias,
    !lista.length ? h('p.vacio', {}, 'Añade tu primer pago anual, como el seguro de la moto.') : [
      tabla(['Pago', { der: 'Próximo' }, { der: 'Importe' }, { der: 'Al mes' }, { der: 'De tu sueldo' }, { der: 'Al año' }], [
        ...lista.map((c) => h('tr', {}, td(h('button.enlace', { type: 'button', onclick: () => editarPago(E, c, recargar) }, c.nombre), h('span.suave.peq', { estilo: { display: 'block' } }, `${nombreCat(E, c.cat)}, ${cadaCuanto(c.meses)}`)), tdr(pago(c)), tdr(eur(c.importe)), tdr(eur(c.mensual)), tdr(ing ? pct(c.mensual / ing, 1) : '–'), tdr(eur(c.anual)))),
        h('tr.total', {}, td('Total'), td(), td(), tdr(eur(anual / 12)), tdr(ing ? pct(anual / 12 / ing, 1) : '–'), tdr(eur(anual)))], { class: 'fichas par' }),
      lejanos.length > 0 && h('div.dos.a', { estilo: { marginTop: '28px' } },
        h('div', {}, h('p.suave', {}, 'Aparta cada mes'), h('p.grande', {}, eur(p.cuota)),
          p.falta_ya > 0 && h('p.neg', {}, `Además te faltan ${eur(p.falta_ya)} para el pago de este mes.`),
          p.cuota > p.cuota_regular + 1 && h('p', {}, `Es más de lo normal porque hay un pago cerca. Cuando pase, bastará con ${eur(p.cuota_regular)}.`),
          h('p.suave', { estilo: { marginTop: '8px' } }, p.fondo_anual_en.length ? `Ahora hay ${eur(p.fondo_anual)} en ${p.fondo_anual_en.join(' y ')}.` : ['Aún no sé dónde guardas este fondo. Si es un bolsillo de Revolut, márcalo en ', h('a', { href: '#/ajustes/general' }, 'Ajustes'), '; si está en otro banco, añádelo en ', h('a', { href: '#/patrimonio' }, 'Bienes y cuentas'), '.'])),
        h('div', {}, h('h3', { estilo: { marginBottom: '6px' } }, 'Cómo irá el fondo si apartas esa cantidad'),
          linea({ nombre: 'Fondo', alto: 200, desdeCero: true, nombreEje: 'Mes', puntos: p.proyeccion.map((x) => ({ etiqueta: mesCorto(x.mes), titulo: `Fin de ${mesLargo(x.mes)}`, valor: x.saldo, filas: x.pagos.map((y) => ({ nombre: y.nombre, valor: eur(-y.importe) })) })) })))]);
}

function emergencia(p, recargar, prev) {
  const e = p.emergencia, parte = e.meta ? e.actual / e.meta : 0;
  const meses = h('input', { type: 'number', min: 1, max: 24, valor: e.meses_meta, estilo: { width: '76px' }, 'aria-label': 'Meses de gasto que quieres cubrir' });
  meses.addEventListener('change', async () => { if (await intentar(() => enviar('ajustes', { meses_emergencia: +meses.value || 3 }))) recargar(); });
  return h('section.bloque', {}, titulo('Fondo de emergencia', 'Dinero intocable para imprevistos: quedarte sin trabajo, una avería grande, un problema de salud. Lo habitual es cubrir entre 3 y 6 meses de gastos antes de invertir más.'),
    h('div.dos.a', {},
      h('div', {}, h('p.grande', {}, pct(Math.min(1, parte))), h('p', {}, `${eur(e.actual)} de ${eur(e.meta)}`),
        h('div.medidor', { role: 'meter', 'aria-valuenow': Math.round(parte * 100), 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-label': 'Fondo de emergencia', estilo: { margin: '10px 0' } }, h('i', { estilo: { width: `${Math.min(100, parte * 100)}%` } })),
        h('p.suave', {}, e.en.length ? `Está en ${e.en.join(' y ')}.` : 'Aún no hay ninguna cuenta marcada como fondo de emergencia.')),
      h('div.form', {},
        h('div', {}, h('p', { estilo: { fontWeight: 600, marginBottom: '6px' } }, 'Tu meta'), h('div.con-sufijo', {}, meses, h('span', {}, `meses de ${eur(e.base)}`))),
        h('div', {}, h('p', { estilo: { fontWeight: 600, marginBottom: '6px' } }, 'Qué quieres cubrir'),
          segmentado([['total', `Todo tu gasto (${eur0(e.total)})`], ['esencial', `Solo lo esencial (${eur0(e.esencial)})`]], e.base_tipo, async (v) => { if (await intentar(() => enviar('ajustes', { base_emergencia: v }))) recargar(); }, 'Base')),
        h('p', {}, !e.falta ? 'Meta conseguida. A partir de aquí puedes destinar ese dinero a invertir.'
          : e.aporte ? `Apartando ${eur(e.aporte)} al mes llegarás en ${num(e.meses_faltan)} ${e.meses_faltan === 1 ? 'mes' : 'meses'}.`
            : [`Te faltan ${eur(e.falta)}. Si metes aquí todo lo que te sobra cada mes, `, prev?.igual.hitos.emergencia?.includes('-') ? `lo completarás en ${mesLargo(prev.igual.hitos.emergencia)}.` : 'tardarás más de un año.', ' ', h('a', { href: '#/plan/prevision' }, 'Probar otras cantidades')]))),
    prev && e.falta > 0 && h('div', { estilo: { marginTop: '26px' } }, h('h3', { estilo: { marginBottom: '6px' } }, 'Cómo crecerá el fondo'),
      lineas({ etiquetas: prev.igual.puntos.map((x, i) => (i ? mesCorto(x.mes) : 'Hoy')), titulos: prev.igual.puntos.map((x) => (x.mes === 'hoy' ? 'Hoy' : `Fin de ${mesLargo(x.mes)}`)), alto: 200, series: [{ nombre: 'Fondo de emergencia', color: 'var(--s4)', valores: prev.igual.puntos.map((x) => x.emergencia) }], referencia: { nombre: 'Tu meta', valor: e.meta } })));
}

function presupuesto(p, recargar) {
  const b = p.presupuesto, conLimite = b.filas.filter((f) => f.limite);
  const total = b.filas.reduce((t, f) => t + f.gastado, 0), limite = conLimite.reduce((t, f) => t + f.limite, 0);
  const max = tope(b.filas.map((f) => ({ valor: f.gastado, marca: f.media, limite: f.limite })));
  const fila = (f) => {
    const i = h('input', { valor: aTexto(f.limite), inputmode: 'decimal', placeholder: f.media ? aTexto(Math.max(500, Math.round(f.media / 500) * 500)) : 'Sin límite', 'aria-label': `Límite mensual de ${f.nombre}`, estilo: { width: '110px', textAlign: 'right' } });
    i.addEventListener('change', async () => {
      const v = i.value.trim() ? aCentimos(i.value) : 0;
      if (v == null || v < 0) return avisar('Escribe un importe válido.', { mal: true });
      if (await intentar(() => enviar('presupuesto', { cat: f.id, limite: v }))) recargar();
    });
    return h('tr', {}, td(f.nombre), tdr(eur(f.gastado)), h('td', { estilo: { width: '36%' } }, pista({ nombre: f.nombre, valor: f.gastado, marca: f.media == null ? null : Math.max(0, f.media), limite: f.limite }, max, { marca: 'Tu media', valor: 'Gastado' }),
      f.limite && f.gastado > f.limite && h('span.neg.peq', {}, `Te has pasado ${eur(f.gastado - f.limite)}`)), tdr(i), tdr(f.media == null ? '–' : eur(f.media)));
  };
  return h('section', {}, titulo(`Presupuesto de ${mesLargo(b.mes)}`, 'Pon un límite mensual a las categorías que quieras vigilar. En gris tienes una propuesta basada en tu media de los últimos meses. Una categoría sale en negativo cuando te han devuelto más de lo que has gastado este mes.',
    h('span.suave.peq', {}, `Datos hasta el día ${b.dia} de ${b.dias}`)),
  h('div.leyenda', {}, h('span', {}, h('i.mues', { estilo: { background: 'var(--s1)' } }), 'Gastado'), h('span', {}, h('i.rayita'), 'Tu media'), h('span', {}, h('i.rayita.lim'), 'Tu límite')),
  tabla(['Categoría', { der: 'Gastado' }, 'Frente a lo normal', { der: 'Límite al mes' }, { der: 'Tu media' }], [...b.filas.map(fila),
    h('tr.total', {}, td('Total'), tdr(eur(total)), td(), tdr(limite ? eur(limite) : '–'), tdr(eur(b.filas.reduce((t, f) => t + (f.media || 0), 0))))], { class: 'fichas' }));
}
