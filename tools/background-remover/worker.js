'use strict';
importScripts('/tools/background-remover/resources.js', '/tools/background-remover/core.js', '/tools/background-remover/loader.js');
const {RUNTIME_URLS} = BGResources;
const siteFetch = self.fetch;
self.fetch = (input, init) => {
  const address = new URL(input instanceof URL || typeof input === 'string' ? input : input.url, self.location.href);
  if (address.origin !== self.location.origin) return Promise.reject(Error('This page only talks to its own site.'));
  return siteFetch.call(self, input, init);
};
let pixels, width, height, work, segmenter, mask;
function send(id, type, extra = {}) { self.postMessage({id, type, ...extra}); }
async function loadSegmenter(id) {
  const manifest = await BGLoader.metadata(RUNTIME_URLS.manifest);
  const model = manifest.models.find(entry => entry.name === 'people');
  const files = [RUNTIME_URLS.mp, RUNTIME_URLS.mpLoader, RUNTIME_URLS.mpWasm].map(url =>
    manifest.runtimes.people.find(file => file.url === url));
  if (!model || files.some(file => !file)) throw Error('The people model is not ready. Reload the page and try again.');
  const cache = await BGLoader.openCache();
  const total = files.reduce((sum, file) => sum + file.bytes, model.bytes);
  let done = 0, saved = true;
  const progress = received => send(id, 'progress', {done: done + received, total});
  const urls = [];
  try {
    for (const file of files) {
      const runtime = await BGLoader.loadRuntime(file, progress, cache);
      const type = file.url.endsWith('.wasm') ? 'application/wasm' : 'text/javascript';
      urls.push(URL.createObjectURL(new Blob([runtime.bytes], {type})));
      done += file.bytes;
      saved = saved && runtime.saved;
    }
    const asset = await BGLoader.loadModel(model, progress, cache);
    const [moduleURL, wasmLoaderPath, wasmBinaryPath] = urls;
    const mp = await import(moduleURL);
    segmenter = await mp.ImageSegmenter.createFromOptions({wasmLoaderPath, wasmBinaryPath}, {
      baseOptions: {modelAssetBuffer: new Uint8Array(asset.bytes), delegate: 'CPU'}, runningMode: 'IMAGE', outputCategoryMask: false, outputConfidenceMasks: true
    });
    send(id, 'storage', {saved: saved && asset.saved});
  } finally {
    urls.forEach(url => URL.revokeObjectURL(url));
  }
}
async function people(id, soften) {
  mask = null;
  if (!segmenter) await loadSegmenter(id);
  let found = false;
  segmenter.segment(work, result => {
    const person = result.confidenceMasks[result.confidenceMasks.length - 1];
    const data = person.getAsFloat32Array();
    const logits = Float32Array.from(data, p => Math.log(Math.max(p, 1e-7) / Math.max(1 - p, 1e-7)));
    mask = {data: logits, width: person.width, height: person.height};
    found = !BGCore.noPerson(logits);
  });
  send(id, 'backend', {text: 'People: MediaPipe WASM, one thread.'});
  if (!found) { mask = null; send(id, 'no-person'); return; }
  render(id, soften);
}
function render(id, soften) {
  if (!mask) { send(id, 'no-person'); return; }
  const output = new Uint8ClampedArray(pixels.length);
  const halo = 2 * BGCore.GUIDED_RADIUS + 3;
  for (let start = 0; start < height; start += 128) {
    const end = Math.min(height, start + 128), top = Math.max(0, start - halo), bottom = Math.min(height, end + halo);
    const rows = bottom - top, logits = new Float32Array(width * rows);
    for (let y = top; y < bottom; y++) for (let x = 0; x < width; x++) logits[(y - top) * width + x] = BGCore.sample(mask.data, mask.width, mask.height, (x + 0.5) * mask.width / width - 0.5, (y + 0.5) * mask.height / height - 0.5);
    const strip = pixels.subarray(top * width * 4, bottom * width * 4);
    const refined = BGCore.refine(strip, width, rows, logits, width, rows, soften);
    output.set(refined.subarray((start - top) * width * 4, (end - top) * width * 4), start * width * 4);
  }
  self.postMessage({id, type: 'result', pixels: output, width, height}, [output.buffer]);
}
let queue = Promise.resolve();
self.onmessage = event => {
  queue = queue.then(async () => {
    const message = BGCore.validateMessage(event.data), s = message.settings;
    if (s.action === 'photo') {
      mask = null;
      work = null;
      pixels = message.pixels; width = s.width; height = s.height;
      const full = new OffscreenCanvas(width, height);
      full.getContext('2d').putImageData(new ImageData(pixels, width, height), 0, 0);
      const dims = BGCore.cappedSize(width, height, Infinity, 2048);
      const preview = new OffscreenCanvas(dims.width, dims.height);
      preview.getContext('2d').drawImage(full, 0, 0, dims.width, dims.height);
      full.width = full.height = 1;
      work = preview;
    }
    if (!work) throw Error('Choose the photo again.');
    if (s.action === 'refine') render(s.id, s.soften);
    else await people(s.id, s.soften);
  }).catch(error => send(event.data?.settings?.id, 'error', {message: error.message || 'The photo could not be processed. Try a smaller photo.'}));
};
