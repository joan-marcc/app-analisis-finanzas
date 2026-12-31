import { h, pedir, enviar, eur, fecha, titulo, tabla, td, tdr, campo, intentar, avisar, aCentimos, aTexto, segmentado, pestanas, selectorCategoria, dialogo, pct, plural, MOVIL } from '../util.js';
import { comoSubir } from './fondos.js';
import { copiasMovil } from './movil.js';

const PESTANAS = [['general', 'General'], ['clasificacion', 'Clasificación'], ['datos', 'Datos y copias']];

export default async function ajustes({ E, sub, cabecera, titulo: nombre, recargar, elegir }) {
  const pestana = PESTANAS.some(([k]) => k === sub) ? sub : 'general';
  const [{ reglas }, copia] = await Promise.all([pedir('reglas'), pedir('copias')]);
  const a = E.ajustes;
  const guardar = async (datos, texto = 'Guardado.') => { if (await intentar(() => enviar('ajustes', datos))) { avisar(texto); recargar(); } };
  const cambiaTexto = (i, k) => { i.addEventListener('change', () => guardar({ [k]: i.value })); return i; };
  const cambiaEuros = (i, k) => { i.addEventListener('change', () => { const v = aCentimos(i.value || '0'); if (v == null || v < 0) avisar('Escribe un importe válido.', { mal: true }); else guardar({ [k]: v }); }); return i; };
  const corto = { estilo: { width: '140px' }, inputmode: 'decimal' };

  const tema = document.documentElement.dataset.tema || 'auto';
  const ponerTema = (t) => {
    if (t === 'auto') { delete document.documentElement.dataset.tema; localStorage.removeItem('yosa-tema'); } else { document.documentElement.dataset.tema = t; localStorage.setItem('yosa-tema', t); }
    recargar();
  };
  const cuentas = E.cuentas.filter((c) => ['fondo', 'bolsillo'].includes(c.tipo));

  const general = () => [
    h('section', {}, titulo('Tu empresa'), h('div.form', { estilo: { maxWidth: '560px' } },
      campo('Nombre', cambiaTexto(h('input', { valor: a.nombre }), 'nombre')),
      campo('Sueldo neto al mes (€)', cambiaEuros(h('input', { valor: a.ingreso_mensual ? aTexto(a.ingreso_mensual) : '', placeholder: E.ingreso_mensual ? aTexto(E.ingreso_mensual) : '', ...corto }), 'ingreso_mensual'), 'Si lo dejas vacío se usa tu última nómina. Si cobras 14 pagas, suma el año y divide entre 12.'),
      h('div.campo', {}, h('span', {}, 'Aspecto'), h('div', {}, segmentado([['auto', 'Como el sistema'], ['claro', 'Claro'], ['oscuro', 'Oscuro']], tema, ponerTema, 'Aspecto'))))),
    cuentas.length > 0 && h('section.bloque', {}, titulo('Para qué usas cada fondo', 'Revolut no sabe para qué es cada bolsillo. Indícalo aquí y la planificación mirará el saldo correcto.'),
      h('div.form', { estilo: { maxWidth: '560px' } }, cuentas.map((c) => {
        const s = h('select', {}, [['emergencia', 'Fondo de emergencia'], ['anual', 'Fondo de gastos anuales'], ['ahorro', 'Otros ahorros']].map(([v, t]) => h('option', { value: v }, t)));
        s.value = c.rol;
        s.addEventListener('change', async () => { if (await intentar(() => enviar('cuenta', { id: c.id, rol: s.value }))) { avisar('Guardado.'); recargar(); } });
        return campo(c.tipo === 'fondo' ? 'Fondo monetario (Flexible Cash Funds)' : `Bolsillo «${c.nombre}»`, s);
      })))];
  const clasificacion = () => [gemini(E, recargar, guardar),
    h('section.bloque', {}, titulo('Cuándo preguntarte', 'Por debajo de estos importes, los Bizum se clasifican solos como «Planes con gente». Por encima, aparecen en Por aclarar.'),
      h('div.form', { estilo: { maxWidth: '560px' } }, h('div.par', {},
        campo('Bizum recibidos desde (€)', cambiaEuros(h('input', { valor: aTexto(a.umbral_entrada), ...corto }), 'umbral_entrada')),
        campo('Bizum enviados desde (€)', cambiaEuros(h('input', { valor: aTexto(a.umbral_persona), ...corto }), 'umbral_persona'))))),
    categorias(E, recargar), listaReglas(E, reglas, recargar)];
  const datos = () => [copias(E, copia, recargar, elegir, guardar),
    h('section.bloque', {}, titulo('Extractos subidos', null, h('button.boton', { type: 'button', onclick: elegir }, 'Subir extracto')),
      !E.vacio && h('p', { estilo: { marginBottom: '14px' } }, 'El próximo de Revolut, bájalo desde el ', h('strong', {}, fecha(E.siguiente)), ' o antes. No hace falta borrar nada: los movimientos repetidos no se duplican y conservan lo que hayas decidido.'),
      E.huecos.map(([x, y]) => h('p.nota-c.ojo', { estilo: { marginBottom: '10px' } }, `Faltan los movimientos ${x === y ? `del ${fecha(x)}` : `del ${fecha(x)} al ${fecha(y)}`}. Sube un extracto que cubra esas fechas.`)),
      E.extractos.length ? tabla(['Archivo', 'Banco', 'Periodo', { der: 'Subido' }], E.extractos.map((x) => h('tr', {}, h('td', { estilo: { overflowWrap: 'anywhere' } }, x.archivo), td(x.banco ? 'MyInvestor' : 'Revolut'), td(x.desde === x.hasta ? fecha(x.desde) : `${fecha(x.desde)} a ${fecha(x.hasta)}`), tdr(fecha(x.importado)))), { class: 'fichas' }) : h('p.vacio', {}, 'Todavía no has subido ninguno.'),
      h('details', { estilo: { marginTop: '16px' } }, h('summary', { estilo: { cursor: 'pointer', fontWeight: 600 } }, 'Qué archivos subir de MyInvestor'), h('div', { estilo: { marginTop: '12px' } }, comoSubir()))),
    h('section.bloque', {}, titulo('Quitar datos'), h('div.dos', {},
      h('div.form', {}, h('p', {}, h('strong', {}, 'Vaciar los movimientos. '), 'Quita los extractos y sus movimientos. Se queda todo lo que has enseñado: categorías, Bizum aclarados, vehículos, pagos anuales y objetivos. Si vuelves a subir el extracto, cada cosa vuelve a su sitio.'),
        h('div', {}, h('button.boton', { type: 'button', disabled: E.vacio, onclick: async () => { if (confirm('¿Vaciar los movimientos? Lo que has aclarado se conserva.') && await intentar(() => enviar('vaciar'))) { avisar('Hecho. Sube tu extracto cuando quieras.'); recargar(); } } }, 'Vaciar movimientos'))),
      h('div.form', {}, h('p', {}, h('strong', {}, 'Borrarlo todo. '), 'Empieza de cero de verdad: también se olvida lo que has enseñado. Antes se guarda una copia de seguridad.'),
        h('div', {}, h('button.boton.peli', { type: 'button', onclick: () => borrarTodo(recargar) }, 'Borrar todos los datos')))))];
  return [cabecera(nombre), pestanas('ajustes', PESTANAS, pestana), h('div.pila', {}, { general, clasificacion, datos }[pestana]())];
}

const MOTIVO = { 'antes-de-actualizar': 'antes de actualizar la aplicación', 'antes-de-restaurar': 'antes de restaurar otra copia', 'antes-de-borrar': 'antes de quitar datos' };
function copias(E, d, recargar, elegir, guardar) {
  const ruta = h('input', { valor: E.ajustes.carpeta_copias, placeholder: d.carpeta });
  const cambiar = h('button.boton', { type: 'button', onclick: () => guardar({ carpeta_copias: ruta.value }, 'Las próximas copias irán a esa carpeta.') }, 'Cambiar');
  const restaurar = async (c) => {
    if (!confirm(`¿Volver a la copia del ${fecha(c.fecha)}? Antes guardaré una copia de lo que tienes ahora.`)) return;
    if (await intentar(() => enviar('copia_restaurar', { archivo: c.archivo }))) { avisar('Copia restaurada.'); recargar(); }
  };
  const aprender = async (c) => {
    if (!confirm(`¿Traer de la copia del ${fecha(c.fecha)} las categorías y decisiones que falten aquí? Tus movimientos y lo que hayas decidido después no cambian.`)) return;
    const r = await intentar(() => enviar('copia_aprender', { archivo: c.archivo }));
    if (r) { avisar(r.decisiones ? `${plural(r.decisiones, 'movimiento aclarado', 'movimientos aclarados')} con lo que ya habías decidido.` : 'Recuperado. No había movimientos nuevos que aclarar.'); recargar(); }
  };
  const ahora = h('button.boton', { type: 'button', onclick: async () => { if (await intentar(() => enviar('copia_ahora'))) { avisar('Copia guardada.'); recargar(); } } }, 'Hacer copia ahora');
  return h('section', {}, titulo('Copia de seguridad', MOVIL ? 'No incluye tu clave de Gemini. Abajo tienes copias internas: sirven para deshacer un borrado, no si pierdes el móvil.' : 'Se hace sola unos segundos después de cada cambio, fuera de la carpeta de la aplicación. Si la borras o descargas otra versión, tu trabajo sigue ahí. Se guardan las últimas 30 y una de cada mes. No incluye tu clave de Gemini.'),
    MOVIL && copiasMovil(E, recargar, elegir),
    d.error && h('p.nota-c.neg', { estilo: { marginBottom: '14px' } }, d.error),
    !MOVIL && h('div.form', { estilo: { maxWidth: '640px', marginBottom: '20px' } },
      campo('Carpeta', h('div.con-sufijo', {}, ruta, cambiar), 'Si pones una carpeta de OneDrive o Google Drive, tus datos saldrán de este ordenador.'),
      h('div.opc', {}, ahora, h('a.boton', { href: '/api/copia', download: true }, 'Descargar copia'), h('button.boton', { type: 'button', onclick: elegir }, 'Restaurar desde un archivo'))),
    d.copias.length ? [tabla(['Copia', { der: '' }], d.copias.slice(0, 6).map((c) => h('tr', {}, td(`${fecha(c.fecha)}, ${c.hora}`, c.motivo && h('span.suave.peq', {}, `  ${MOTIVO[c.motivo] || c.motivo}`)), tdr(h('div.opc', { estilo: { justifyContent: 'flex-end', gap: '16px' } }, h('button.enlace', { type: 'button', onclick: () => aprender(c) }, 'Traer solo lo aclarado'), h('button.enlace', { type: 'button', onclick: () => restaurar(c) }, 'Restaurar'))))), { class: 'fichas' }),
      d.copias.length > 6 && h('p.suave.peq', { estilo: { marginTop: '8px' } }, `Hay ${plural(d.copias.length - 6, 'copia más', 'copias más')} en la carpeta.`)] : h('p.vacio', {}, E.vacio ? 'Aún no hay ninguna: la primera se hará cuando tengas datos.' : 'La primera se hará sola en unos segundos.'));
}

function gemini(E, recargar, guardar) {
  const a = E.ajustes;
  const clave = h('input', { type: 'password', autocomplete: 'off', placeholder: a.tiene_gemini ? 'Guardada. Pega otra para cambiarla' : 'Pega aquí tu clave' });
  const modelo = h('select', {}, h('option', { value: a.gemini_modelo }, a.gemini_modelo));
  modelo.addEventListener('change', () => guardar({ gemini_modelo: modelo.value }));
  const probar = h('button.boton.pri', { type: 'button', onclick: async () => {
    probar.disabled = true;
    const r = await intentar(() => enviar('gemini_probar', { clave: clave.value }));
    probar.disabled = false;
    if (!r) return;
    avisar('Conexión correcta. Preguntando por los comercios que no conozco…');
    modelo.replaceChildren(...[...new Set([a.gemini_modelo, ...r.modelos])].map((m) => h('option', { value: m }, m)));
    modelo.value = a.gemini_modelo;
    clave.value = ''; clave.placeholder = 'Guardada. Pega otra para cambiarla';
    E.ajustes.tiene_gemini = true;
    const g = await intentar(() => enviar('gemini'));
    if (g) avisar(g.preguntados ? `Gemini ha reconocido ${g.resueltos} de ${plural(g.preguntados, 'comercio', 'comercios')}.` : 'No hay comercios nuevos por los que preguntar.', g.resueltos ? { accion: 'Comprobar', alPulsar: () => { location.hash = '#/aclarar/calidad'; } } : {});
  } }, 'Probar y guardar');
  return h('section', {}, titulo('Gemini', 'Se le pregunta por los comercios que la aplicación no conoce y, si pides una segunda opinión, por el resto. Se envía el nombre del comercio, el importe habitual, el mes, cuántas veces has comprado y, como ejemplo, algunos comercios que ya has clasificado con su categoría. Nunca nombres de personas, saldos ni tu IBAN.'),
    h('div.form', { estilo: { maxWidth: '560px' } },
      h('p', {}, 'Crea una clave gratis en ', h('a', { href: 'https://aistudio.google.com/apikey', target: '_blank', rel: 'noreferrer' }, 'Google AI Studio'), ` y pégala aquí. Se guarda en este ${MOVIL ? 'móvil' : 'ordenador'}.`),
      campo('Clave de la API', h('div.con-sufijo', {}, clave, probar)), campo('Modelo', modelo, 'El modelo ligero basta para clasificar comercios.'),
      a.tiene_gemini && h('button.enlace', { type: 'button', onclick: () => guardar({ gemini_clave: '' }, 'Clave eliminada.') }, 'Desconectar Gemini')));
}

function categorias(E, recargar) {
  const editar = (c, padre) => dialogo({ titulo: c ? c.nombre : padre ? `Nueva en ${padre.nombre}` : 'Nueva categoría de gasto' }, (cerrar) => {
    const nombre = h('input', { valor: c?.nombre || '', required: true });
    const esencial = h('input', { type: 'checkbox', marcado: !!c?.esencial });
    const deGasto = (c || padre || { tipo: 'gasto' }).tipo === 'gasto' && (c ? c.padre : padre);
    const propia = c && (c.id.startsWith('x') || c.id.includes('.x'));
    return h('form.form', { onsubmit: async (e) => { e.preventDefault(); if (await intentar(() => enviar('categoria', { id: c?.id, padre: padre?.id, nombre: nombre.value, esencial: esencial.checked }))) { cerrar(); recargar(); } } },
      campo('Nombre', nombre), deGasto && h('label.marca-c', {}, esencial, h('span', {}, 'Es un gasto imprescindible')),
      h('div.d-pie', {}, propia && h('button.boton.peli', { type: 'button', onclick: async () => { if (await intentar(() => enviar('categoria_borrar', { id: c.id }))) { cerrar(); recargar(); } } }, 'Eliminar'), h('button.boton.pri', {}, 'Guardar')));
  });
  const padres = E.categorias.filter((c) => !c.padre && c.id !== 'pen' && c.id !== 'sin');
  return h('section.bloque', {}, titulo('Categorías', 'Cambia nombres, añade subcategorías y decide qué es imprescindible. Las imprescindibles cuentan para el gasto esencial.', h('button.boton', { type: 'button', onclick: () => editar(null, null) }, 'Nueva categoría')),
    tabla(['Categoría', 'Subcategorías'], padres.map((p) => h('tr', {}, h('td', { estilo: { width: '210px', verticalAlign: 'top' } }, h('button.enlace', { type: 'button', onclick: () => editar(p) }, p.nombre)),
      td(h('div.opc', {}, E.categorias.filter((c) => c.padre === p.id).map((c) => h('button.chip', { type: 'button', estilo: { border: 0, cursor: 'pointer' }, onclick: () => editar(c) }, c.nombre, c.esencial ? h('span.suave', {}, '(imprescindible)') : null)),
        h('button.enlace', { type: 'button', onclick: () => editar(null, p) }, 'Añadir'))))), { class: 'fichas' }));
}

function listaReglas(E, reglas, recargar) {
  if (!reglas.length) return null;
  const quitar = (r) => h('button.enlace', { type: 'button', onclick: async () => { if (await intentar(() => enviar('regla_borrar', { id: r.id }))) recargar(); } }, 'Quitar');
  const cambiar = (r) => {
    const s = selectorCategoria(E, r.cat, { 'aria-label': `Categoría de ${r.ejemplo || r.clave}` });
    s.addEventListener('change', async () => {
      if (await intentar(() => enviar('regla', { clave: r.clave, importe: r.importe, cat: s.value }))) recargar();
    });
    return s;
  };
  const fila = (r) => h('tr', {}, td(r.ejemplo || r.clave, r.importe != null && h('span.suave', {}, ` de ${eur(r.importe)}`)), h('td', { estilo: { width: '250px' } }, cambiar(r)), h('td.suave.peq', {}, r.origen === 'usuario' ? 'Regla tuya' : `${r.origen === 'gemini' ? 'Gemini' : 'Propuesta'} (${pct(r.confianza)}): ${r.motivo || ''}`), tdr(quitar(r)));
  return h('section.bloque', {}, titulo(`Reglas aprendidas (${reglas.length})`, 'Lo que la aplicación recuerda de tus correcciones y de las respuestas de Gemini. Si una está mal, cámbiala y se corregirán todos sus movimientos.'),
    h('details', {}, h('summary', { estilo: { cursor: 'pointer', fontWeight: 600 } }, 'Ver las reglas'), tabla(['Comercio', 'Categoría', 'Origen', ''], reglas.map(fila))));
}

function borrarTodo(recargar) {
  dialogo({ titulo: 'Borrar todos los datos' }, (cerrar) => {
    const i = h('input', { autocomplete: 'off' });
    return h('form.form', { onsubmit: async (e) => { e.preventDefault(); if (await intentar(() => enviar('borrar_todo', { confirmo: i.value }))) { cerrar(); recargar(); } } },
      h('p', {}, 'Se borrarán movimientos, categorías aprendidas, vehículos, planes y ajustes. Si solo quieres volver a subir el extracto, usa «Vaciar movimientos». Antes de borrar guardaré una copia, por si te arrepientes.'),
      campo('Escribe BORRAR para confirmar', i), h('div.d-pie', {}, h('button.boton.peli', {}, 'Borrar todo')));
  });
}
