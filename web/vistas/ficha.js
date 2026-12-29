// Ficha de un movimiento: categoría, devoluciones, división, nota y etiqueta.
import { h, pedir, enviar, eur, pct, fecha, apunte, dialogo, campo, selectorCategoria, intentar, avisar, aCentimos, aTexto, nombreCat, pendiente, plural } from '../util.js';
import { editarPago } from './plan.js';

/** Guarda un cambio y ofrece deshacerlo. */
export async function cambiar(datos, mensaje, recargar) {
  const r = await intentar(() => enviar('movimiento', datos));
  if (!r) return false;
  avisar(mensaje, { accion: 'Deshacer', alPulsar: async () => { await intentar(() => enviar('deshacer', r)); recargar(); } });
  recargar();
  return true;
}

export async function abrirFicha(E, id, recargar) {
  const d = await intentar(() => pedir('movimiento', { id }));
  if (!d) return;
  const m = d.movimiento;
  dialogo({ titulo: m.nombre, panel: true }, (cerrar) => {
    const cat = selectorCategoria(E, m.cat, { vacio: pendiente(m.cat) ? 'Elige una categoría' : null });
    const puedeSiempre = !d.generica;
    // Un comercio se recuerda aunque solo hayas comprado una vez; con personas, solo si lo marcas
    const siempre = h('input', { type: 'checkbox', marcado: puedeSiempre && d.comercio });
    const nota = h('textarea', { rows: 2, valor: m.nota || '' });
    const lista = h('datalist', { id: 'etiquetas' }, E.etiquetas.map((t) => h('option', { value: t })));
    const etiqueta = h('input', { list: 'etiquetas', valor: m.etiqueta || '', placeholder: 'Viaje a Roma' });
    let enlace = m.enlace, partes = m.partes ? m.partes.map((p) => ({ ...p })) : null;
    const zona = h('div.form');

    const pintar = () => {
      const hijos = [];
      if (partes) hijos.push(dividir());
      else {
        hijos.push(campo('Categoría', cat));
        if (puedeSiempre && !enlace) hijos.push(h('label.marca-c', {}, siempre, h('span', {}, `Recordarlo para «${m.nombre}» (${d.iguales > 1 ? `${plural(d.iguales, 'movimiento', 'movimientos')} y los que vengan` : 'también en las próximas compras'})`)));
        if (m.importe > 0 && d.candidatos.length) hijos.push(devolucion());
      }
      zona.replaceChildren(...hijos);
    };
    siempre.addEventListener('change', () => { siempre.dataset.tocado = '1'; });
    cat.addEventListener('change', () => { if (enlace) { enlace = null; pintar(); } });

    const devolucion = () => h('div.campo', {}, h('span', {}, '¿Te devuelven un gasto?'), h('small', {}, 'Elige cuál. El importe se restará de ese gasto en vez de contar como ingreso.'),
      h('div.candid', {}, d.candidatos.map((g) => h('button', { type: 'button', 'aria-pressed': String(enlace === g.id), onclick: () => { enlace = enlace === g.id ? null : g.id; if (enlace) cat.value = g.cat; pintar(); } },
        h('span', {}, g.nombre), h('span.n', {}, eur(g.importe)), h('span.suave.peq', {}, `${fecha(g.fecha)}, ${nombreCat(E, g.cat)}`)))));

    const dividir = () => {
      const resto = h('p.peq');
      const calcular = () => {
        const falta = m.importe - partes.reduce((t, p) => t + p.importe, 0);
        resto.textContent = falta ? `Faltan ${eur(falta)} por repartir` : 'Todo repartido';
        resto.className = falta ? 'peq neg' : 'peq suave';
      };
      const filas = partes.map((p, i) => {
        const s = selectorCategoria(E, p.cat, { vacio: 'Elige una categoría', 'aria-label': `Categoría de la parte ${i + 1}` });
        s.addEventListener('change', () => { p.cat = s.value; });
        const v = h('input', { valor: aTexto(Math.abs(p.importe)), inputmode: 'decimal', 'aria-label': `Importe de la parte ${i + 1}`, estilo: { width: '105px', textAlign: 'right' } });
        v.addEventListener('input', () => { p.importe = Math.sign(m.importe) * (aCentimos(v.value) || 0); calcular(); });
        return h('div.con-sufijo', {}, s, v, partes.length > 2 && h('button.cerrar', { type: 'button', 'aria-label': 'Quitar parte', estilo: { margin: 0 }, onclick: () => { partes.splice(i, 1); pintar(); } }, '×'));
      });
      calcular();
      return h('div.campo', {}, h('span', {}, 'Dividido en partes'), filas, resto,
        h('div.opc', {}, h('button.enlace', { type: 'button', onclick: () => { partes.push({ cat: '', importe: m.importe - partes.reduce((t, p) => t + p.importe, 0) }); pintar(); } }, 'Añadir otra parte'),
          h('button.enlace', { type: 'button', onclick: () => { partes = null; pintar(); } }, 'No dividir')));
    };
    pintar();

    const guardar = async () => {
      const datos = { ids: [m.id], nota: nota.value, etiqueta: etiqueta.value };
      if (partes) {
        if (partes.some((p) => !p.cat)) return avisar('Elige la categoría de cada parte.', { mal: true });
        datos.partes = partes;
      } else if (enlace && enlace !== m.enlace) datos.enlace = enlace;
      else if (!enlace && cat.value && (cat.value !== m.cat || m.enlace || m.partes || m.revisar || (siempre.checked && siempre.dataset.tocado))) Object.assign(datos, { cat: cat.value, siempre: puedeSiempre && siempre.checked });
      if (await cambiar(datos, 'Guardado.', recargar)) cerrar();
    };
    const v = Math.abs(m.importe), ing = d.ingreso_mensual;
    const devuelto = d.reembolsos.reduce((t, r) => t + r.importe, 0);
    return [
      h('div', {}, h('p.grande', { estilo: { fontSize: '40px' } }, apunte(m.importe)), h('p.suave', {}, `${fecha(m.fecha)}. En el extracto: «${m.original || m.detalle || m.descripcion}»`)),
      m.importe < 0 && ing > 0 && v >= 1000 && !['tsp', 'inv'].includes(m.cat.split('.')[0]) && h('div.nota-c', {},
        m.meses ? [`Repartido son `, h('strong', {}, `${eur(v / m.meses)} al mes`), `, el ${pct(v / m.meses / ing, 1)} de tu sueldo. Pagado de golpe es el ${pct(v / ing)} de un mes.`]
          : [`Es el `, h('strong', {}, `${pct(v / ing, 1)} de un sueldo mensual`), '. ', h('button.enlace', { type: 'button', onclick: () => { cerrar(); editarPago(E, { nombre: m.nombre, importe: v, meses: 12, cat: pendiente(m.cat) ? 'otr.varios' : m.cat, clave: d.generica ? null : m.clave }, recargar); } }, 'Se repite cada año')]),
      m.comision > 0 && h('p.suave.peq', {}, `Incluye ${eur(m.comision)} de comisión, que se cuenta aparte.`),
      devuelto > 0 && h('div.nota-c', {}, `Te han devuelto ${eur(devuelto)}. Tu gasto real es ${eur(Math.max(0, v - devuelto))}.`),
      d.origen_reembolso && h('div.nota-c', {}, `Se resta de «${d.origen_reembolso.nombre}» (${eur(d.origen_reembolso.importe)}, ${fecha(d.origen_reembolso.fecha)}).`),
      d.pareja && h('div.nota-c', {}, `Es un traspaso entre tus cuentas: ${m.importe < 0 ? 'llegó a' : 'salió de'} ${d.pareja.banco} el ${fecha(d.pareja.fecha)}. No cuenta como ingreso ni como gasto.`),
      zona,
      !partes && h('button.enlace', { type: 'button', onclick: (e) => { const x = Math.trunc(m.importe / 2); partes = [{ cat: pendiente(m.cat) ? '' : m.cat, importe: m.importe - x }, { cat: '', importe: x }]; e.target.remove(); pintar(); } }, 'Dividir en varias categorías'),
      campo('Etiqueta', h('div', {}, etiqueta, lista), 'Para sumar todo lo de un viaje o proyecto.'),
      campo('Nota', nota),
      h('p.suave.peq', {}, `Clasificado así porque: ${m.motivo || 'sin motivo'}`, m.origen === 'gemini' ? ` (Gemini, seguridad ${pct(m.confianza)})` : '', m.origen === 'usuario' && [' ', h('button.enlace.peq', { type: 'button', onclick: async () => { if (await cambiar({ ids: [m.id], auto: true }, 'Vuelve a clasificarse solo.', recargar)) cerrar(); } }, 'Volver al automático')]),
      h('div.d-pie', {}, h('button.boton', { type: 'button', onclick: cerrar }, 'Cancelar'), h('button.boton.pri', { type: 'button', onclick: guardar }, 'Guardar')),
    ];
  });
}
