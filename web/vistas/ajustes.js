import { h, pedir, enviar, eur, fecha, titulo, tabla, td, tdr, campo, intentar, avisar, aCentimos, aTexto, segmentado, selectorCategoria, dialogo, pct } from '../util.js';

export default async function ajustes({ E, cabecera, titulo: nombre, recargar, elegir }) {
  const { reglas } = await pedir('reglas');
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

  return [cabecera(nombre), h('div.pila', {},
    h('section', {}, titulo('Tu empresa'), h('div.form', { estilo: { maxWidth: '560px' } },
      campo('Nombre', cambiaTexto(h('input', { valor: a.nombre }), 'nombre')),
      campo('Sueldo neto al mes (€)', cambiaEuros(h('input', { valor: a.ingreso_mensual ? aTexto(a.ingreso_mensual) : '', placeholder: E.ingreso_mensual ? aTexto(E.ingreso_mensual) : '', ...corto }), 'ingreso_mensual'), 'Si lo dejas vacío se usa tu última nómina. Si cobras 14 pagas, suma el año y divide entre 12.'),
      h('div.campo', {}, h('span', {}, 'Aspecto'), h('div', {}, segmentado([['auto', 'Como el sistema'], ['claro', 'Claro'], ['oscuro', 'Oscuro']], tema, ponerTema, 'Aspecto'))))),
    gemini(E, recargar, guardar),
    cuentas.length > 0 && h('section.bloque', {}, titulo('Para qué usas cada fondo', 'Revolut no sabe para qué es cada bolsillo. Indícalo aquí y la planificación mirará el saldo correcto.'),
      h('div.form', { estilo: { maxWidth: '560px' } }, cuentas.map((c) => {
        const s = h('select', {}, [['emergencia', 'Fondo de emergencia'], ['anual', 'Fondo de gastos anuales'], ['ahorro', 'Otros ahorros']].map(([v, t]) => h('option', { value: v }, t)));
        s.value = c.rol;
        s.addEventListener('change', async () => { if (await intentar(() => enviar('cuenta', { id: c.id, rol: s.value }))) { avisar('Guardado.'); recargar(); } });
        return campo(c.tipo === 'fondo' ? 'Fondo monetario (Flexible Cash Funds)' : `Bolsillo «${c.nombre}»`, s);
      }))),
    h('section.bloque', {}, titulo('Cuándo preguntarte', 'Por debajo de estos importes, los Bizum se clasifican solos como «Planes con gente». Por encima, aparecen en Por aclarar.'),
      h('div.form', { estilo: { maxWidth: '560px' } }, h('div.par', {},
        campo('Bizum recibidos desde (€)', cambiaEuros(h('input', { valor: aTexto(a.umbral_entrada), ...corto }), 'umbral_entrada')),
        campo('Bizum enviados desde (€)', cambiaEuros(h('input', { valor: aTexto(a.umbral_persona), ...corto }), 'umbral_persona'))))),
    categorias(E, recargar), listaReglas(E, reglas, recargar),
    h('section.bloque', {}, titulo('Extractos subidos'),
      E.extractos.length ? tabla(['Archivo', 'Periodo', { der: 'Subido' }], E.extractos.map((x) => h('tr', {}, h('td', { estilo: { overflowWrap: 'anywhere' } }, x.archivo), td(`${fecha(x.desde)} a ${fecha(x.hasta)}`), tdr(fecha(x.importado))))) : h('p.vacio', {}, 'Todavía no has subido ninguno.'),
      E.huecos.map(([x, y]) => h('p.nota-c', { estilo: { marginTop: '10px' } }, `Te faltan los movimientos del ${fecha(x)} al ${fecha(y)}. Sube un extracto que cubra esas fechas.`))),
    h('section.bloque', {}, titulo('Copia de seguridad', 'Tus datos viven solo en la carpeta «datos» de este ordenador. Guarda una copia de vez en cuando en un sitio seguro. No incluye tu clave de Gemini.'),
      h('div.opc', {}, h('a.boton', { href: '/api/copia', download: true }, 'Descargar copia'), h('button.boton', { type: 'button', onclick: elegir }, 'Restaurar una copia'),
        h('button.boton.peli', { type: 'button', onclick: () => borrarTodo(recargar) }, 'Borrar todos los datos'))))];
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
    avisar('Conexión correcta. Los comercios nuevos se clasificarán solos.');
    modelo.replaceChildren(...[...new Set([a.gemini_modelo, ...r.modelos])].map((m) => h('option', { value: m }, m)));
    modelo.value = a.gemini_modelo;
    clave.value = ''; clave.placeholder = 'Guardada. Pega otra para cambiarla';
    E.ajustes.tiene_gemini = true;
  } }, 'Probar y guardar');
  return h('section.bloque', {}, titulo('Gemini', 'Solo se le pregunta por comercios que la aplicación no conoce. Se envía el nombre del comercio, el importe habitual, el mes y cuántas veces has comprado. Nunca nombres de personas, saldos ni tu IBAN.'),
    h('div.form', { estilo: { maxWidth: '560px' } },
      h('p', {}, 'Crea una clave gratis en ', h('a', { href: 'https://aistudio.google.com/apikey', target: '_blank', rel: 'noreferrer' }, 'Google AI Studio'), ' y pégala aquí. Se guarda en este ordenador.'),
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
        h('button.enlace', { type: 'button', onclick: () => editar(null, p) }, 'Añadir')))))));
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
      h('p', {}, 'Se borrarán movimientos, reglas, bienes y ajustes. No se puede deshacer. Los CSV que subiste seguirán en la carpeta «datos/extractos».'),
      campo('Escribe BORRAR para confirmar', i), h('div.d-pie', {}, h('button.boton.peli', {}, 'Borrar todo')));
  });
}
