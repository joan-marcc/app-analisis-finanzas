// Comprueba la versión ya montada: Python del navegador, motor y un extracto inventado.
// Uso: python movil/construir.py && node movil/prueba.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loadPyodide } from './web/pyodide/pyodide.mjs';

const py = await loadPyodide({ env: { HOME: '/home/pyodide', YOSA_DATOS: '/datos', YOSA_COPIAS: '/datos/copias' } });
py.unpackArchive(new Uint8Array(readFileSync(new URL('./web/yosa.zip', import.meta.url))), 'zip', { extractDir: '/app' });
py.FS.mkdirTree('/app/tests');
py.FS.writeFile('/app/tests/ejemplo.py', readFileSync(new URL('../tests/ejemplo.py', import.meta.url), 'utf8'));
const r = JSON.parse(py.runPython(`
import json, sys
sys.path.insert(0, '/app')
from tests.ejemplo import anual
from yosa import movil
movil.abrir()
x = anual()
pedir = lambda metodo, ruta, consulta='', cuerpo=b'', c={}: (lambda r: (r[0], json.loads(r[1])))(movil.atender(metodo, ruta, consulta, cuerpo, c))
subida = pedir('POST', 'importar', cuerpo=x.csv(), c={'X-Archivo': x.nombre})
pantallas = {p: pedir('GET', p)[0] for p in ('estado', 'resumen', 'estados', 'gastos', 'inversiones', 'plan', 'patrimonio', 'movimientos', 'revisar',
    'reglas', 'calidad', 'prevision', 'cierre', 'informes', 'viajes', 'copias', 'renta', 'objetivos', 'copia')}
json.dumps({'subida': subida, 'pantallas': pantallas, 'mal': pedir('GET', 'nada')[0], 'patrimonio': pedir('GET', 'resumen')[1]['balance']['patrimonio']})`));
assert.equal(r.subida[0], 200);
assert.equal(r.subida[1].clase, 'extracto');
for (const [p, codigo] of Object.entries(r.pantallas)) assert.equal(codigo, 200, p);
assert.equal(r.mal, 404);
assert.ok(r.patrimonio > 0);
console.log(`Correcto: ${r.subida[1].nuevos} movimientos y ${Object.keys(r.pantallas).length} pantallas.`);
