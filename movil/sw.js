// Guarda la aplicación en el móvil para que abra sin conexión. Solo guarda el programa, nunca tus datos.
// construir.py rellena estas tres listas.
const APP = '__APP__', PYTHON = '__PYTHON__', ARCHIVOS = [/*__ARCHIVOS__*/], MOTOR = [/*__MOTOR__*/];

async function llenar(nombre, archivos) {
  const caja = await caches.open(nombre);
  if ((await caja.keys()).length >= archivos.length) return;
  await caja.addAll(archivos.map((a) => new Request(a, { cache: 'no-cache' })));
}
addEventListener('install', (e) => e.waitUntil(Promise.all([llenar(APP, ARCHIVOS), llenar(PYTHON, MOTOR)])));
addEventListener('message', (e) => { if (e.data === 'ya') skipWaiting(); });
addEventListener('activate', (e) => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k.startsWith('yosa-') && k !== APP && k !== PYTHON) await caches.delete(k);
  await clients.claim();
})()));
addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  const que = e.request.mode === 'navigate' ? new URL('index.html', registration.scope).href : e.request;
  e.respondWith((async () => (await (await caches.open(APP)).match(que)) || (await (await caches.open(PYTHON)).match(que)) || fetch(e.request))());
});
