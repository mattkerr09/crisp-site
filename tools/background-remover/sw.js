'use strict';
importScripts('/tools/background-remover/resources.js');
const {CACHE_NAME, RUNTIME_URLS} = BGResources;
const SHELL_CACHE = 'crisp-background-page-v2';
const ROOT = '/tools/background-remover/';
const SHELL = [ROOT, ROOT + 'index.html', ROOT + 'app.js', ROOT + 'core.js', ROOT + 'loader.js', ROOT + 'resources.js', ROOT + 'worker.js', ROOT + 'models/manifest.json', '/style.css'];
const EXTRAS = ['/favicon.ico', '/favicon.svg', '/apple-touch-icon.png', '/fonts/dmsans-latin.woff2', '/fonts/dmsans-var.woff2', '/fonts/dmsans-latin-italic.woff2', '/fonts/dmsans-var-italic.woff2', '/fonts/bricolage-500.woff2', '/fonts/bricolage-700.woff2'];
function shellRequest(path) {
  return new Request(path, {credentials: 'omit', cache: 'no-cache'});
}
async function refreshShell(path, signal) {
  const response = await fetch(shellRequest(path), {signal});
  if (!response.ok) throw Error('The page file could not be loaded.');
  try {
    const cache = await caches.open(SHELL_CACHE);
    if (!signal.aborted) await cache.put(path, response.clone());
  } catch (_) {}
  return response;
}
async function fetchShell(path) {
  const controller = new AbortController();
  let timer;
  try {
    return await Promise.race([
      refreshShell(path, controller.signal),
      new Promise((_, reject) => {
        timer = setTimeout(() => {
          reject(Error('The page file took too long to load.'));
          controller.abort();
        }, 4000);
      })
    ]);
  } finally {
    clearTimeout(timer);
  }
}
self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(SHELL_CACHE);
    await cache.addAll(SHELL.map(shellRequest));
    await self.skipWaiting();
  })());
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(key => key.startsWith('crisp-background-page-') && key !== SHELL_CACHE).map(key => caches.delete(key)));
    if (keys.includes(CACHE_NAME)) {
      try {
        const cache = await caches.open(CACHE_NAME);
        await cache.delete(RUNTIME_URLS.vendor + 'mediapipe/vision_wasm_internal.mjs');
      } catch (_) {}
    }
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin || event.request.method !== 'GET') return;
  const path = url.pathname;
  if (!SHELL.includes(path) && !EXTRAS.includes(path)) return;
  event.respondWith((async () => {
    try {
      return await fetchShell(path);
    } catch (error) {
      const cache = await caches.open(SHELL_CACHE);
      const hit = await cache.match(path);
      if (hit) return hit;
      throw error;
    }
  })());
});
