#!/usr/bin/env python3
"""Smoke test the background remover and its real people model in WebKit."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from threading import Thread
from time import monotonic


SITE = Path(__file__).resolve().parents[1]
TOOL = '/tools/background-remover/'
FIXTURES = '/_tools/fixtures/background-remover/'
NO_PERSON = 'No person found. This tool cuts out people.'
DEFAULT_PROBE = '/Users/matthewkerr/ops/bin/webkit-probe'

# The page has third-party site scripts. Keep the browser on loopback even
# when the gate runs outside the sandbox.
LOCAL_ONLY = ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
              "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:")

# The probe runs after navigation settles. Start collecting errors and offline
# registration results before the app scripts load, without changing them.
PAGE_DIAGNOSTICS = b"""<script>
(() => {
  const diagnostics = window.bgTestDiagnostics = {
    pageErrors: [], consoleErrors: [], serviceWorker: 'Unavailable', serviceWorkerControlling: false,
  };
  window.addEventListener('error', event => {
    diagnostics.pageErrors.push(event.message || event.target.src || event.target.href || event.type);
  }, true);
  window.addEventListener('unhandledrejection', event => {
    diagnostics.pageErrors.push(String(event.reason));
  });
  const consoleError = console.error.bind(console);
  console.error = (...args) => {
    diagnostics.consoleErrors.push(args.map(String).join(' '));
    consoleError(...args);
  };
  try {
    const serviceWorker = navigator.serviceWorker;
    if (!serviceWorker) return;
    const updateController = () => { diagnostics.serviceWorkerControlling = !!serviceWorker.controller; };
    updateController();
    serviceWorker.addEventListener('controllerchange', updateController);
    diagnostics.serviceWorker = 'Registration not started';
    const register = serviceWorker.register.bind(serviceWorker);
    serviceWorker.register = (...args) => {
      diagnostics.serviceWorker = 'Registration pending';
      const pending = register(...args);
      pending.then(() => { diagnostics.serviceWorker = 'Registered'; }, error => {
        diagnostics.serviceWorker = 'Registration failed: ' + String(error);
      });
      return pending;
    };
  } catch (error) {
    diagnostics.serviceWorker = 'Registration unavailable: ' + String(error);
  }
})();
</script>"""

PROBE = r"""(async () => {
  const $ = id => document.getElementById(id);
  const status = () => $('status')?.innerText.trim() || '';
  const ms = () => Math.round(performance.now());
  const timings = {probeStartedMs: ms()};
  const result = {timings};
  async function waitFor(ready, timeout, error) {
    const deadline = performance.now() + timeout;
    while (!ready()) {
      if (performance.now() >= deadline) throw Error(error);
      await new Promise(resolve => setTimeout(resolve, 50));
    }
  }
  const downloadReady = () => !$('download').disabled && !$('editor').hidden;
  try {
    const input = $('photo');
    if (!input) throw Error('The page has no photo input.');
    await waitFor(() => !input.disabled, 15000, 'The photo input stayed disabled.');
    timings.inputReadyMs = ms();

    const name = FIXTURE_NAME;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    let bytes;
    try {
      const response = await fetch(FIXTURE_URL, {signal: controller.signal});
      if (!response.ok) throw Error('Fixture HTTP status ' + response.status);
      bytes = await response.arrayBuffer();
    } finally {
      clearTimeout(timer);
    }
    const transfer = new DataTransfer();
    transfer.items.add(new File([bytes], name, {type: 'image/jpeg'}));
    input.files = transfer.files;
    const previous = status();
    timings.photoSubmittedMs = ms();
    input.dispatchEvent(new Event('change', {bubbles: true}));
    await waitFor(() => status() !== previous && $('editor').getAttribute('aria-busy') === 'false',
                  45000, 'The photo did not finish processing.');
    timings.photoFinishedMs = ms();
    result.downloadEnabled = downloadReady();

    if (result.downloadEnabled && name === 'person.jpg') {
      // Show the page's own cut-out across the entire comparison canvas.
      // Sample away from the comparison line drawn at the left edge.
      const compare = $('compare');
      compare.value = '0';
      compare.dispatchEvent(new Event('input', {bubbles: true}));
      const canvas = $('view');
      const ctx = canvas.getContext('2d');
      const sample = (fx, fy) => {
        const x = Math.round(fx * canvas.width);
        const y = Math.round(fy * canvas.height);
        const rgba = ctx.getImageData(x - 1, y - 1, 3, 3).data;
        return {x, y, alpha: Array.from(rgba.filter((_, i) => i % 4 === 3))};
      };
      result.canvasSize = [canvas.width, canvas.height];
      result.head = sample(0.58, 0.42);
      result.corner = sample(0.07, 0.07);
    }
  } catch (error) {
    result.probeError = String(error);
  }
  timings.probeFinishedMs = ms();
  return Object.assign(result, window.bgTestDiagnostics, {
    status: status(), backend: $('backend')?.innerText.trim() || '',
    offline: $('offline')?.innerText.trim() || '',
  });
})()"""


class SiteHandler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      '.wasm': 'application/wasm', '.mjs': 'text/javascript',
                      '.js': 'text/javascript'}

    def translate_path(self, path):
        if path in (FIXTURES + 'person.jpg', FIXTURES + 'noperson.jpg'):
            return str(SITE / path.lstrip('/'))
        return super().translate_path(path)

    def send_head(self):
        if self.path not in (TOOL, TOOL + 'index.html'):
            return super().send_head()
        page = Path(self.directory) / TOOL.lstrip('/') / 'index.html'
        if not page.is_file():
            return super().send_head()
        html = page.read_bytes().replace(b'<head>', b'<head>' + PAGE_DIAGNOSTICS, 1)
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Security-Policy', LOCAL_ONLY)
        self.send_header('Content-Length', str(len(html)))
        self.end_headers()
        return BytesIO(html)

    def log_request(self, code='-', size='-'):
        if isinstance(code, int) and code >= 400:
            super().log_request(code, size)


def run_fixture(origin, name):
    script = PROBE.replace('FIXTURE_NAME', json.dumps(name)).replace('FIXTURE_URL', json.dumps(FIXTURES + name))
    command = [os.environ.get('WEBKIT_PROBE', DEFAULT_PROBE), origin + TOOL,
               '--await', '--probe', script, '--settle', '0', '--timeout', '75']
    started = monotonic()
    try:
        run = subprocess.run(command, capture_output=True, text=True, timeout=80)
        if run.stderr.strip():
            print(run.stderr.strip())
        if run.returncode:
            raise ValueError(f'WebKit probe exited {run.returncode}. {run.stdout.strip()}')
        result = json.loads(run.stdout)
        if not isinstance(result, dict):
            raise ValueError('Expected a JSON object from the WebKit probe.')
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f'FAIL {name} after {monotonic() - started:.2f}s. Page status unavailable. {error}')
        return False

    print(f'{name} after {monotonic() - started:.2f}s. {json.dumps(result, ensure_ascii=False)}')
    if result.get('probeError'):
        print(f'FAIL {name}. {result["probeError"]}')
        return False
    if name == 'person.jpg':
        head = result.get('head', {}).get('alpha', [])
        corner = result.get('corner', {}).get('alpha', [])
        passed = (result.get('downloadEnabled') and len(head) == len(corner) == 9
                  and min(head) >= 224 and max(corner) <= 31)
        expected = 'an enabled Download button, an opaque head and a transparent top corner'
    else:
        passed = result.get('status') == NO_PERSON and result.get('downloadEnabled') is False
        expected = NO_PERSON
    print(f'PASS {name}' if passed else f'FAIL {name}. Expected {expected}')
    return bool(passed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', type=Path, default=SITE, help='site root to serve')
    args = parser.parse_args()
    handler = partial(SiteHandler, directory=str(args.site.resolve()))
    try:
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    except OSError as error:
        print(f'FAIL. Could not start the loopback server. {error}')
        return 1
    with server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            origin = f'http://127.0.0.1:{server.server_port}'
            results = [run_fixture(origin, name) for name in ('person.jpg', 'noperson.jpg')]
        finally:
            server.shutdown()
            thread.join()
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
