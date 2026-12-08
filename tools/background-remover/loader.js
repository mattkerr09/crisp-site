(function (root) {
  'use strict';
  const resources = typeof module !== 'undefined' ? require('./resources.js') : root.BGResources;
  const {RUNTIME_URLS, CACHE_NAME, localURL} = resources;
  const PEOPLE_MODEL_CACHE_PREFIX = RUNTIME_URLS.models + 'verified-';
  async function digest(bytes) {
    return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), b => b.toString(16).padStart(2, '0')).join('');
  }
  async function request(url, fetcher = fetch) {
    const response = await fetcher(localURL(url), {credentials: 'omit', redirect: 'error', cache: 'no-cache'});
    if (!response.ok) throw Error('A model file could not be loaded. Connect to the internet and try again.');
    return response;
  }
  async function metadata(url) { return (await request(url)).json(); }
  async function openCache() {
    try { return await caches.open(CACHE_NAME); } catch (_) { return null; }
  }
  async function matches(bytes, entry) {
    return bytes.byteLength === entry.bytes && await digest(bytes) === entry.sha256;
  }
  async function readVerified(cache, key, entry) {
    try {
      const hit = await cache?.match(key);
      if (!hit) return null;
      const bytes = await hit.arrayBuffer();
      if (await matches(bytes, entry)) return {bytes, saved: true};
      await cache.delete(key);
    } catch (_) {}
    return null;
  }
  async function save(cache, key, bytes) {
    try {
      if (cache) {
        await cache.put(key, new Response(bytes));
        return {bytes, saved: true};
      }
    } catch (_) {}
    return {bytes, saved: false};
  }
  async function readInto(response, target, label, progress) {
    const sizeError = () => Error('The ' + label + ' file size did not match.');
    let received = 0;
    if (response.body) {
      const reader = response.body.getReader();
      for (;;) {
        const {done, value} = await reader.read();
        if (done) break;
        if (received + value.length > target.length) { await reader.cancel(); throw sizeError(); }
        target.set(value, received); received += value.length;
        progress(received);
      }
    } else {
      const bytes = new Uint8Array(await response.arrayBuffer());
      if (bytes.length !== target.length) throw sizeError();
      target.set(bytes);
      received = bytes.length;
    }
    if (received !== target.length) throw sizeError();
    progress(received);
  }
  function validEntry(entry) {
    return entry && Number.isSafeInteger(entry.bytes) && entry.bytes > 0 && /^[a-f0-9]{64}$/.test(entry.sha256);
  }
  async function loadRuntime(entry, progress, cache, fetcher = fetch) {
    if (!validEntry(entry)) throw Error('The runtime file list is invalid.');
    const key = localURL(entry.url);
    const hit = await readVerified(cache, key, entry);
    if (hit) { progress(entry.bytes); return hit; }
    const data = new Uint8Array(entry.bytes);
    await readInto(await request(entry.url, fetcher), data, 'runtime', progress);
    if (!await matches(data, entry)) throw Error('The runtime check failed. Reload the page and try again.');
    return save(cache, key, data.buffer);
  }
  async function loadModel(entry, progress, cache, fetcher = fetch) {
    if (!validEntry(entry) || !entry.parts?.length) throw Error('The people model is not ready. Reload the page and try again.');
    const filename = entry.sha256 + '.bin';
    const key = PEOPLE_MODEL_CACHE_PREFIX + filename;
    const hit = await readVerified(cache, key, entry);
    if (hit) { progress(entry.bytes); return hit; }
    let oldCopies = [];
    try {
      const prefix = new URL(PEOPLE_MODEL_CACHE_PREFIX, location.origin).href;
      oldCopies = (await cache?.keys() ?? []).filter(({url}) =>
        url.startsWith(prefix) && url !== prefix + filename && /^[a-f0-9]{64}\.bin$/.test(url.slice(prefix.length)));
    } catch (_) {}
    const joined = new Uint8Array(entry.bytes);
    let offset = 0;
    for (const part of entry.parts) {
      if (!/^[a-zA-Z0-9_.-]+\.bin$/.test(part.name) || !Number.isSafeInteger(part.bytes) || part.bytes < 1 || part.bytes > 40000000 || offset + part.bytes > joined.length) throw Error('The model file list is invalid.');
      const response = await request(RUNTIME_URLS.models + part.name, fetcher);
      await readInto(response, joined.subarray(offset, offset + part.bytes), 'model', received => progress(offset + received));
      offset += part.bytes;
    }
    if (offset !== entry.bytes || !await matches(joined, entry)) throw Error('The model check failed. Reload the page and try again.');
    const asset = await save(cache, key, joined.buffer);
    if (asset.saved) {
      try { await Promise.all(oldCopies.map(copy => cache.delete(copy))); } catch (_) {}
    }
    return asset;
  }
  const api = {digest, metadata, openCache, loadModel, loadRuntime};
  root.BGLoader = api;
  if (typeof module !== 'undefined') module.exports = api;
})(globalThis);
