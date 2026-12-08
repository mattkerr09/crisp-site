(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const file = $('photo'), view = $('view'), result = document.createElement('canvas'), original = document.createElement('canvas');
  const status = $('status'), progress = $('progress'), offline = $('offline');
  let worker, busy = false, photo = false, readyResult = false, requestId = 0, filename = '', scaleNote = '';
  let filesSaved = false, controlled = false;
  function say(text) { status.textContent = text; }
  function setBusy(value) {
    busy = value;
    file.disabled = value || !worker;
    for (const id of ['people', 'reset']) $(id).disabled = value || !photo;
    for (const id of ['soften', 'download']) $(id).disabled = value || !readyResult;
    $('editor').setAttribute('aria-busy', String(value));
    if (!value) progress.hidden = true;
  }
  function failed(text) {
    readyResult = false;
    $('offer').hidden = true;
    setBusy(false);
    draw();
    say(text);
  }
  function send(action, text, image) {
    const settings = {id: ++requestId, action, soften: Number($('soften').value)};
    setBusy(true);
    say(text);
    try {
      if (image) {
        Object.assign(settings, {width: image.width, height: image.height});
        worker.postMessage({pixels: image.data, settings}, [image.data.buffer]);
      } else worker.postMessage({settings});
    } catch (_) {
      if (action === 'photo') {
        photo = false;
        $('editor').hidden = true;
      }
      failed('The photo could not be processed. Try a smaller photo.');
    }
  }
  function draw() {
    if (!photo) return;
    const ctx = view.getContext('2d');
    ctx.clearRect(0, 0, view.width, view.height);
    ctx.drawImage(original, 0, 0);
    const before = Number($('compare').value);
    $('compare').setAttribute('aria-valuetext', before + '% before and ' + (100 - before) + '% after');
    const split = before / 100 * view.width;
    if (readyResult) {
      ctx.save(); ctx.beginPath(); ctx.rect(split, 0, view.width - split, view.height); ctx.clip(); ctx.clearRect(split, 0, view.width - split, view.height); ctx.drawImage(result, 0, 0); ctx.restore();
      ctx.strokeStyle = '#00e4d0'; ctx.lineWidth = Math.max(1, view.width / 600); ctx.beginPath(); ctx.moveTo(split, 0); ctx.lineTo(split, view.height); ctx.stroke();
    }
  }
  async function choose(selected) {
    if (!selected || busy || !worker) return;
    requestId++;
    photo = readyResult = false;
    $('editor').hidden = $('offer').hidden = true;
    $('backend').textContent = '';
    file.value = '';
    if (!/\.(jpe?g|png|webp|hei[cf])$/i.test(selected.name) && !['image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif'].includes(selected.type)) {
      failed('Choose a JPEG, PNG or WebP photo. HEIC works only if your browser can open it.');
      return;
    }
    setBusy(true);
    say('Opening your photo on this device.');
    let bitmap;
    try {
      bitmap = await createImageBitmap(selected, {imageOrientation: 'from-image'});
      const dims = BGCore.cappedSize(bitmap.width, bitmap.height);
      scaleNote = dims.width !== bitmap.width || dims.height !== bitmap.height ? ' This photo is over 24 MP. The download is scaled down to ' + dims.width + ' by ' + dims.height + ' pixels.' : '';
      original.width = view.width = result.width = dims.width;
      original.height = view.height = result.height = dims.height;
      const ctx = original.getContext('2d');
      ctx.drawImage(bitmap, 0, 0, dims.width, dims.height);
      const image = ctx.getImageData(0, 0, dims.width, dims.height);
      filename = selected.name.replace(/\.[^.]+$/, '') || 'photo';
      photo = true;
      $('editor').hidden = false;
      draw();
      send('photo', 'Finding people.' + scaleNote, image);
    } catch (_) {
      photo = false;
      $('editor').hidden = true;
      failed('This browser could not open the photo. For HEIC, save a copy as JPEG or PNG and try that.');
    } finally {
      bitmap?.close();
    }
  }
  file.addEventListener('change', () => choose(file.files[0]));
  const drop = $('drop');
  drop.addEventListener('dragover', event => { event.preventDefault(); drop.classList.add('dragging'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('dragging'));
  drop.addEventListener('drop', event => {
    event.preventDefault();
    drop.classList.remove('dragging');
    if (busy) return;
    if (event.dataTransfer.files.length > 1) failed('Choose one photo at a time.');
    else choose(event.dataTransfer.files[0]);
  });
  $('people').addEventListener('click', () => send('people', 'Finding people.'));
  $('reset').addEventListener('click', () => {
    $('soften').value = '0';
    $('soften-value').textContent = '0 px';
    send('people', 'Reset. Finding people again.');
  });
  $('compare').addEventListener('input', draw);
  $('soften').addEventListener('input', () => { $('soften-value').textContent = $('soften').value + ' px'; });
  $('soften').addEventListener('change', () => send('refine', 'Updating the edge.'));
  $('background').addEventListener('change', () => { $('colour-box').hidden = $('background').value !== 'colour'; });
  $('download').addEventListener('click', () => {
    if (!readyResult || busy) return;
    const canvas = document.createElement('canvas'); canvas.width = result.width; canvas.height = result.height;
    const ctx = canvas.getContext('2d'), solid = $('background').value !== 'transparent';
    if (solid) { ctx.fillStyle = $('background').value === 'white' ? '#ffffff' : $('colour').value; ctx.fillRect(0, 0, canvas.width, canvas.height); }
    ctx.drawImage(result, 0, 0);
    const id = requestId;
    canvas.toBlob(blob => {
      canvas.width = canvas.height = 1;
      if (id !== requestId || !readyResult || busy) return;
      if (!blob) { say('The download could not be made. Try a smaller photo.'); return; }
      const link = document.createElement('a'), url = URL.createObjectURL(blob);
      link.href = url; link.download = filename + '-no-bg.' + (solid ? 'jpg' : 'png'); document.body.appendChild(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 30000); say('Your download is ready.' + scaleNote);
    }, solid ? 'image/jpeg' : 'image/png', 0.95);
  });
  function showOffline() {
    offline.textContent = filesSaved && controlled
      ? 'Offline use is ready on this device.'
      : 'Offline use is not ready. You can still use this tool online.';
  }
  async function setupOffline() {
    try {
      const serviceWorker = navigator.serviceWorker;
      if (!serviceWorker) return;
      const update = () => { controlled = !!serviceWorker.controller; showOffline(); };
      serviceWorker.addEventListener('controllerchange', update);
      update();
      await serviceWorker.register('/tools/background-remover/sw.js', {scope: '/tools/background-remover/'});
    } catch (_) {}
  }
  function init() {
    try {
      if (!window.Worker || !window.OffscreenCanvas || !window.crypto?.subtle) throw Error('This tool needs a current browser such as Chrome, Edge, Firefox or Safari.');
      worker = new Worker('/tools/background-remover/worker.js');
      worker.onmessage = event => {
        const m = event.data;
        if (m.id !== requestId) return;
        if (m.type === 'progress') { progress.hidden = false; progress.max = m.total; progress.value = m.done; say('Loading the people model and its files. ' + (m.done / 1000000).toFixed(1) + ' MB of ' + (m.total / 1000000).toFixed(1) + ' MB.'); }
        if (m.type === 'storage') { filesSaved = m.saved; showOffline(); }
        if (m.type === 'backend') $('backend').textContent = m.text;
        if (m.type === 'no-person') failed('No person found. This tool cuts out people.' + scaleNote);
        if (m.type === 'result') {
          try {
            result.getContext('2d').putImageData(new ImageData(m.pixels, m.width, m.height), 0, 0);
            readyResult = true;
            setBusy(false);
            draw();
            $('offer').hidden = false;
            say('Your cut-out is ready.' + scaleNote);
          } catch (_) {
            failed('The cut-out could not be shown. Try a smaller photo.');
          }
        }
        if (m.type === 'error') failed(m.message);
      };
      worker.onerror = () => {
        worker.terminate();
        worker = null;
        requestId++;
        failed('The photo worker stopped. Reload the page and try a smaller photo.');
      };
      setBusy(false);
      say('Choose a photo of a person.');
      showOffline();
      setupOffline();
    } catch (error) { failed(error.message); }
  }
  init();
})();
