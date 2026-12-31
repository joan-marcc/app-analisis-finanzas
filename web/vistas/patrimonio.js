import { h, pedir, enviar, eur, eur0, pct, fecha, titulo, tabla, td, tdr, campo, dialogo, intentar, avisar, aCentimos, aTexto, num } from '../util.js';
import { barras, linea } from '../graficos.js';

const TASA = { coche: 0.17, moto: 0.17, otro: 0.1 };
const NOMBRE = { coche: 'Coche', moto: 'Moto', otro: 'Otro bien', cuenta: 'Cuenta en otro sitio', deuda: 'Deuda' };
const ANADIR = { coche: 'Añadir coche', moto: 'Añadir moto', otro: 'Añadir otro bien', cuenta: 'Añadir cuenta', deuda: 'Añadir deuda' };

export default async function patrimonio({ E, cabecera, titulo: nombre, recargar }) {
  const d = await pedir('patrimonio');
  const vehiculos = d.bienes.filter((b) => ['coche', 'moto', 'otro'].includes(b.tipo)), resto = d.bienes.filter((b) => ['cuenta', 'deuda'].includes(b.tipo));
  const anadir = (tipo) => h('button.boton', { type: 'button', onclick: () => (['cuenta', 'deuda'].includes(tipo) ? editarCuenta(E, { tipo }, recargar) : editarBien({ tipo }, d.hoy, recargar)) }, ANADIR[tipo]);
  return [cabecera(nombre), h('div.pila', {},
    h('section', {}, titulo('Vehículos y otros bienes', 'Un vehículo pierde valor cada año aunque no lo uses. Eso es la depreciación: no sale de tu cuenta, pero reduce tu patrimonio. Aquí se aplica un porcentaje sobre lo que vale en cada momento, así que cae más al principio y menos después, como en el mercado real.',
      h('div.opc', {}, anadir('coche'), anadir('moto'), anadir('otro'))),
    !vehiculos.length && h('p.vacio', {}, 'Añade tu coche y tu moto. Te bastan dos datos: cuándo los compraste y cuánto pagaste. Si sabes cuánto valen hoy, mejor.'),
    h('div.dos', {}, vehiculos.map((b) => ficha(b, d.hoy, recargar)))),
    d.vehiculos?.filas.length > 0 && h('section.bloque', {}, titulo('Lo que te cuestan de verdad', 'Suma lo que pagas por tus vehículos y lo que pierden de valor. Es el dato que miraría una empresa antes de decidir si le compensa tener flota.', h('span.suave.peq', {}, `Del ${fecha(d.vehiculos.desde)} al ${fecha(d.vehiculos.hasta)}`)),
      h('div.dos.a', {}, h('div', {}, h('p.grande', {}, eur0(d.vehiculos.mensual)), h('p', {}, 'al mes entre todos', E.ingreso_mensual ? `, el ${pct(d.vehiculos.mensual / E.ingreso_mensual)} de tu sueldo` : '')),
        h('div', {}, barras(d.vehiculos.filas.map((f) => ({ nombre: f.nombre, valor: f.valor, nota: pct(f.valor / d.vehiculos.total) })), { valor: 'Coste', etiqueta: 'Coste de los vehículos' }),
          h('p', { estilo: { marginTop: '14px' } }, 'Total: ', h('strong', {}, eur(d.vehiculos.total)))))),
    d.bancos.length > 0 && h('section.bloque', {}, titulo('Tu cuenta en MyInvestor', 'Sale de los movimientos que subes. Los traspasos con Revolut están emparejados: no cuentan como ingreso ni como gasto.'),
      tabla(['Cuenta', 'Para qué la usas', { der: 'Último movimiento' }, { der: 'Saldo' }, ''], d.bancos.map((b) => h('tr', {}, td(b.nombre, b.numero && h('span.suave.peq', {}, `  acaba en ${b.numero}`)), td(uso(b, recargar)), tdr(b.hasta ? fecha(b.hasta) : '–'), tdr(eur(b.saldo)), tdr(h('button.enlace', { type: 'button', onclick: () => saldoReal(b, d.hoy, recargar) }, 'Corregir saldo')))), { class: 'fichas' }),
      d.bancos.some((b) => !b.seguro) && h('p.nota-c', { estilo: { marginTop: '12px' } }, 'El archivo CSV de MyInvestor no trae el saldo: lo calculo sumando los movimientos. Si no coincide con el que ves allí, corrígelo una vez y ya cuadrará siempre.'),
      d.sustituidas.map((b) => h('p.suave.peq', { estilo: { marginTop: '10px' } }, `«${b.nombre}», que apuntaste a mano, ya no se cuenta porque la sustituye tu extracto. `, h('button.enlace', { type: 'button', onclick: async () => { if (await intentar(() => enviar('bien_contar', { id: b.id }))) recargar(); } }, 'Contarla también'), ' ', h('button.enlace', { type: 'button', onclick: async () => { if (await intentar(() => enviar('bien_borrar', { id: b.id }))) recargar(); } }, 'Eliminarla')))),
    h('section.bloque', {}, titulo('Otras cuentas y deudas', 'Para lo que no sale en ningún extracto. Si vinculas la cuenta a una categoría, cada transferencia se sumará sola y solo tendrás que actualizar el valor de vez en cuando. MyInvestor no hace falta apuntarlo aquí: sube sus archivos.', h('div.opc', {}, anadir('cuenta'), anadir('deuda'))),
      resto.length ? tabla(['Nombre', 'Tipo', { der: 'Actualizado' }, { der: 'Valor' }, ''], resto.map((b) => h('tr', {}, td(h('button.enlace', { type: 'button', onclick: () => editarCuenta(E, b, recargar) }, b.nombre)), td(NOMBRE[b.tipo]), tdr(b.valoraciones.length ? fecha(b.valoraciones.at(-1).fecha) : '–'), tdr(eur(b.tipo === 'deuda' ? -Math.abs(b.valor || 0) : b.valor || 0)), tdr(h('button.enlace', { type: 'button', onclick: () => actualizar(b, d.hoy, recargar) }, 'Actualizar valor')))), { class: 'fichas' })
        : h('p.vacio', {}, 'No tienes cuentas externas ni deudas apuntadas.')))];
}

function uso(b, recargar) {
  const s = h('select', { estilo: { minWidth: '190px' }, 'aria-label': `Para qué usas ${b.nombre}` }, [['principal', 'Cuenta corriente'], ['ahorro', 'Ahorros'], ['emergencia', 'Fondo de emergencia'], ['anual', 'Fondo de gastos anuales']].map(([v, t]) => h('option', { value: v }, t)));
  s.value = b.rol;
  s.addEventListener('change', async () => { if (await intentar(() => enviar('cuenta', { id: b.id, rol: s.value }))) recargar(); });
  return s;
}

function saldoReal(b, hoy, recargar) {
  dialogo({ titulo: `Saldo de ${b.nombre}` }, (cerrar) => {
    const v = h('input', { inputmode: 'decimal', valor: aTexto(b.saldo), required: true }), f = h('input', { type: 'date', valor: b.hasta || hoy, max: hoy });
    return h('form.form', { onsubmit: async (e) => {
      e.preventDefault();
      const c = aCentimos(v.value);
      if (c == null || c < 0) return avisar('Escribe un importe válido.', { mal: true });
      if (await intentar(() => enviar('cuenta', { id: b.id, saldo: c, fecha: f.value }))) { cerrar(); recargar(); }
    } }, h('p.suave', {}, 'Escribe el dinero que había en la cuenta, sin contar los fondos, al acabar ese día.'),
    h('div.par', {}, campo('Saldo (€)', v), campo('Fecha', f)), h('div.d-pie', {}, h('button.boton.pri', {}, 'Guardar')));
  });
}

function ficha(b, hoy, recargar) {
  const sinValor = b.valor == null;
  return h('article', {},
    h('div.titulo', {}, h('h3', { estilo: { fontSize: '17px' } }, b.nombre), h('div.opc', { estilo: { gap: '16px' } }, !sinValor && h('button.enlace', { type: 'button', onclick: () => actualizar(b, hoy, recargar) }, 'Actualizar valor'), h('button.enlace', { type: 'button', onclick: () => editarBien(b, hoy, recargar) }, 'Editar'))),
    sinValor ? h('div.nota-c', {}, h('p', { estilo: { marginBottom: '10px' } }, 'Todavía no cuenta en tu patrimonio. Dime cuándo lo compraste y cuánto pagaste, o cuánto vale hoy.'), h('button.boton.pri', { type: 'button', onclick: () => editarBien(b, hoy, recargar) }, 'Completar datos')) : [
      h('p.grande', { estilo: { fontSize: '38px' } }, eur0(b.valor)),
      h('p.suave', {}, b.precio ? `Pagaste ${eur0(b.precio)}. Conserva el ${pct(b.valor / b.precio)}. ` : '', b.pierde > 0 ? `En los próximos 12 meses perderá unos ${eur0(b.pierde)} (${eur0(b.pierde / 12)} al mes).` : ''),
      b.serie.length > 1 && linea({ nombre: 'Valor', alto: 190, desdeCero: true, nombreEje: 'Fecha', puntos: b.serie.map((p) => ({ etiqueta: p.marca, titulo: `${p.futuro ? 'Previsión a ' : ''}${fecha(p.fecha)}`, valor: p.valor, futuro: p.futuro })) }),
      b.boe && h('p.suave.peq', {}, `Referencia: las tablas de Hacienda dan a un vehículo de ${num(b.boe.anios)} años el ${b.boe.porcentaje} % de su precio de nuevo.`)]);
}

function actualizar(b, hoy, recargar) {
  dialogo({ titulo: `Valor de ${b.nombre}` }, (cerrar) => {
    const v = h('input', { inputmode: 'decimal', valor: aTexto(Math.abs(b.valor || 0) || null), required: true }), f = h('input', { type: 'date', valor: hoy, max: hoy });
    return h('form.form', { onsubmit: async (e) => {
      e.preventDefault();
      const c = aCentimos(v.value);
      if (c == null || c < 0) return avisar('Escribe un importe válido.', { mal: true });
      if (await intentar(() => enviar('bien_valor', { bien: b.id, valor: c, fecha: f.value }))) { cerrar(); recargar(); }
    } },
    ['coche', 'moto'].includes(b.tipo) && h('p.suave', {}, 'Mira por cuánto se vende uno igual (mismo modelo, año y kilómetros) en Wallapop, coches.net o motos.net y pon un precio algo por debajo del anunciado. Con una vez al año basta.'),
    h('div.par', {}, campo(b.tipo === 'deuda' ? 'Cuánto debes (€)' : 'Cuánto vale (€)', v), campo('Fecha', f)),
    b.valoraciones.length > 0 && h('div', {}, h('p', { estilo: { fontWeight: 600 } }, 'Valores anteriores'), tabla(['Fecha', { der: 'Valor' }, ''], b.valoraciones.map((x) => h('tr', {}, td(fecha(x.fecha)), tdr(eur(x.valor)), tdr(h('button.enlace', { type: 'button', onclick: async () => { if (await intentar(() => enviar('valoracion_borrar', { id: x.id }))) { cerrar(); recargar(); } } }, 'Quitar')))))),
    h('div.d-pie', {}, h('button.boton.pri', {}, 'Guardar')));
  });
}

const borrar = (b, cerrar, recargar) => b.id && h('button.boton.peli', { type: 'button', onclick: async () => {
  if (confirm(`¿Eliminar «${b.nombre}»? Dejará de contar en tu patrimonio, también en el pasado.`) && await intentar(() => enviar('bien_borrar', { id: b.id }))) { cerrar(); recargar(); }
} }, 'Eliminar');

function editarBien(b, hoy, recargar) {
  dialogo({ titulo: b.id ? `Editar ${b.nombre}` : ANADIR[b.tipo] }, (cerrar) => {
    const vehiculo = b.tipo !== 'otro';
    const nombre = h('input', { valor: b.nombre || '', required: true, placeholder: { coche: 'Seat Ibiza', moto: 'Yamaha MT-07', otro: 'Portátil' }[b.tipo] });
    const f = h('input', { type: 'date', valor: b.fecha || '', max: hoy }), precio = h('input', { inputmode: 'decimal', valor: aTexto(b.precio) });
    const anio = h('input', { type: 'number', min: 1950, max: +hoy.slice(0, 4), valor: b.matriculacion || '' }), valor = h('input', { inputmode: 'decimal' });
    const tasa = h('input', { type: 'number', min: 0, max: 94, step: 'any', valor: Math.round((b.depreciacion ?? TASA[b.tipo]) * 1000) / 10, estilo: { width: '90px' } });
    const baja = h('input', { type: 'date', valor: b.baja || '' });
    return h('form.form', { onsubmit: async (e) => {
      e.preventDefault();
      const p = precio.value ? aCentimos(precio.value) : null, v = valor.value ? aCentimos(valor.value) : null;
      if ((precio.value && p == null) || (valor.value && v == null)) return avisar('Revisa los importes.', { mal: true });
      if (await intentar(() => enviar('bien', { id: b.id, tipo: b.tipo, nombre: nombre.value, fecha: f.value, precio: p, matriculacion: +anio.value || null, depreciacion: (+tasa.value || 0) / 100, baja: baja.value, valor: v, fecha_valor: hoy }))) { cerrar(); recargar(); }
    } },
    campo('Nombre', nombre), h('div.par', {}, campo('Cuándo lo compraste', f), campo('Cuánto pagaste (€)', precio)),
    h('div.par', {}, vehiculo && campo('Año de matriculación', anio, 'Opcional. Sirve de referencia.'), b.valor == null && campo('Cuánto vale hoy (€)', valor, 'Opcional. Si no lo sabes, se estima.')),
    h('div.campo', {}, h('span', {}, 'Cada año pierde'), h('div.con-sufijo', {}, tasa, h('span', {}, '% de lo que vale')),
      vehiculo && h('small', {}, 'El 17 % es la media que sale de las tablas de Hacienda para vehículos usados. Si tiene más de 10 años, suele perder menos.')),
    b.id && campo('Si lo has vendido, cuándo', baja),
    h('div.d-pie', {}, borrar(b, cerrar, recargar), h('button.boton.pri', {}, 'Guardar')));
  });
}

function editarCuenta(E, b, recargar) {
  dialogo({ titulo: b.id ? `Editar ${b.nombre}` : ANADIR[b.tipo] }, (cerrar) => {
    const deuda = b.tipo === 'deuda';
    const nombre = h('input', { valor: b.nombre || '', required: true, placeholder: deuda ? 'Préstamo del coche' : 'Trade Republic' }), valor = h('input', { inputmode: 'decimal' });
    const usos = [['inversion|inv.fondos', 'Invertir en fondos indexados'], ['inversion|inv.otros', 'Otras inversiones'], ['anual|tsp.anual', 'Fondo de gastos anuales'], ['emergencia|tsp.emergencia', 'Fondo de emergencia'], ['ahorro|tsp.ahorro', 'Otros ahorros'], ['principal|tsp.propias', 'Cuenta corriente en otro banco']];
    const uso = h('select', {}, usos.map(([v, t]) => h('option', { value: v }, t)));
    if (b.rol) uso.value = `${b.rol}|${b.cat || ''}`;
    return h('form.form', { onsubmit: async (e) => {
      e.preventDefault();
      const v = valor.value ? aCentimos(valor.value) : null, [rol, cat] = deuda ? [null, null] : uso.value.split('|');
      if (valor.value && v == null) return avisar('Revisa el importe.', { mal: true });
      if (await intentar(() => enviar('bien', { id: b.id, tipo: b.tipo, nombre: nombre.value, rol, cat, valor: b.id ? v : v ?? 0 }))) { cerrar(); recargar(); }
    } },
    campo('Nombre', nombre), !deuda && campo('Para qué la usas', uso, 'Las transferencias que clasifiques en esa categoría se sumarán aquí.'),
    !b.id && campo(deuda ? 'Cuánto debes hoy (€)' : 'Cuánto hay hoy (€)', valor),
    h('div.d-pie', {}, borrar(b, cerrar, recargar), h('button.boton.pri', {}, 'Guardar')));
  });
}
