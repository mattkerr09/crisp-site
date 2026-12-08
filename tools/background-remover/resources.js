(function (root) {
  'use strict';
  const RUNTIME_URLS = Object.freeze({
    vendor: '/tools/background-remover/vendor/',
    models: '/tools/background-remover/models/',
    manifest: '/tools/background-remover/models/manifest.json',
    mp: '/tools/background-remover/vendor/mediapipe/vision_bundle.mjs',
    mpLoader: '/tools/background-remover/vendor/mediapipe/vision_wasm_internal.mjs',
    mpWasm: '/tools/background-remover/vendor/mediapipe/vision_wasm_internal.wasm'
  });
  const CACHE_NAME = 'crisp-background-verified-v1';
  function localURL(url) {
    if (typeof url !== 'string' || ![RUNTIME_URLS.vendor, RUNTIME_URLS.models].some(p => url.startsWith(p)) || /[?#%\\]/.test(url) || url.split('/').some(p => p === '..' || p === '.')) throw Error('This model address is not allowed.');
    return url;
  }
  const api = {RUNTIME_URLS, CACHE_NAME, localURL};
  root.BGResources = api;
  if (typeof module !== 'undefined') module.exports = api;
})(globalThis);
