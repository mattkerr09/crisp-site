#!/usr/bin/env python3
"""Exercise Crisp's click tracking in muted Chromium with all requests routed offline."""

from pathlib import Path
import subprocess
import unittest


SITE = Path(__file__).resolve().parents[1]
SCRIPT = r"""
import assert from 'node:assert/strict';
import {existsSync, readFileSync} from 'node:fs';

const quietPath = '../scripts/quiet_playwright.mjs';
const {chromium} = await import(existsSync(quietPath) ? quietPath :
    '/Users/matthewkerr/Projects/Outlier/crisp/scripts/quiet_playwright.mjs');
const origin = 'https://crispvideo.app';
const agent = {
    Mac: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/149.0.0.0 Safari/537.36',
    Windows: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/149.0.0.0 Safari/537.36',
};
const controls = {
    '/': {Buy: '[data-track="hero-buy-btn"]', Send: '.hero .phone-link [data-phone-link]',
        'Download Page': '[data-track="nav-download"]',
        Download: {Mac: '[data-track="hero"]', Windows: '[data-track="hero-windows"]'}},
    '/about/': {Buy: '[data-track="pbox-top-buy"]', Send: '[data-pbox="top"] [data-send-mac-link]',
        'Download Page': '[data-track="nav-download"]',
        Download: {Mac: '[data-track="pbox-top"]', Windows: '[data-track="pbox-top-windows"]'}},
};
const phases = ['window capture', 'document capture', 'target', 'document bubble',
    'earlier window bubble', 'target stop and cancel', 'target stop only'];

function setup() {
    const state = window.clickProof = {
        goals: [], results: [], shares: 0, copies: 0, fallbackTimers: 0, cancellations: 0, native: [],
    };
    window.plausible = (name, options) => {
        state.goals.push(name);
        if (name === 'Send Mac Link Result') state.results.push(options.props.result);
        if (state.releaseBuy) options?.callback?.();
    };
    const nativeSetTimeout = window.setTimeout;
    window.setTimeout = function (handler, delay, ...args) {
        if (delay === 600) state.fallbackTimers++;
        return nativeSetTimeout(handler, delay, ...args);
    };
    Object.defineProperty(navigator, 'canShare', { value: () => true });
    Object.defineProperty(navigator, 'share', { configurable: true, value: () => {
        state.shares++;
        if (state.shareError) return Promise.reject(new DOMException('Test share', state.shareError));
        return Promise.resolve();
    } });
    Object.defineProperty(navigator, 'clipboard', { value: {writeText: async () => state.copies++} });
    document.execCommand = command => {
        if (command === 'copy') state.copies++;
        return true;
    };

    state.cancel = (phase, e) => {
        if (state.phase !== phase || !e.target.closest(state.selector)) return;
        state.cancellations++;
        if (phase !== 'target stop only') e.preventDefault();
        if (phase.startsWith('target stop')) e.stopImmediatePropagation();
    };
    window.addEventListener('click', e => state.cancel('window capture', e), true);
    document.addEventListener('click', e => state.cancel('document capture', e), true);
    window.addEventListener('click', e => state.cancel('earlier window bubble', e));
}

// A plain launch only, as every other browser test does. Chromium's unsupported one-process mode was kept here as a Mac
// fallback until 2026-12-21; it dies with EXC_BREAKPOINT and puts a crash box on the screen of the Mac that runs it.
// The rule makes every host name fail inside the browser: a Buy click that opens a new tab is not held by the page's own
// request handler in time, and 8 of them reached crispvideo.app on every run (2026-12-22), into our own Buy counts.
async function openFixture(browser, platform, path, options = {}) {
    const context = await browser.newContext({
        offline: true, serviceWorkers: 'block',
        viewport: {width: 390, height: 850}, userAgent: agent[platform],
    });
    try {
        const navigations = [];
        await context.route('**/*', async route => {
            const url = new URL(route.request().url());
            if (url.origin !== origin) return route.abort();
            if (url.pathname === path)
                return route.fulfill({contentType: 'text/html', body: readFileSync('.' + path + 'index.html')});
            if (url.pathname === '/track.js') {
                if (options.blockTracker) return route.abort();
                let source = readFileSync('track.js', 'utf8');
                if (options.plantCapture) source += `
                    document.addEventListener('click', function (event) {
                        if (event.target.closest('a[href*="/buy/"]')) window.plausible('Buy');
                    }, true);`;
                return route.fulfill({contentType: 'application/javascript', body: source});
            }
            if (route.request().isNavigationRequest()) {
                navigations.push(url.href);
                return route.fulfill({status: options.commitBuy && url.pathname.startsWith('/buy/') ? 200 : 204,
                    contentType: 'text/html', body: options.commitBuy ? '<title>Offline checkout</title>' : ''});
            }
            const asset = ['sale-bar.js', 'latest.json', 'style.css', 'home/home.css', 'home/home.js']
                .find(name => url.pathname === '/' + name);
            if (asset) return route.fulfill({path: asset});
            return route.abort();
        });
        await context.addInitScript(setup);
        const page = await context.newPage();
        page.setDefaultTimeout(15000);  // a busy Mac, not a slow page
        await page.goto(origin + path);
        await page.evaluate(() => {
            const state = window.clickProof;
            document.addEventListener('click', e => state.cancel('document bubble', e));
            const observe = e => {
                if (state.selector && e.target.closest(state.selector))
                    setTimeout(() => state.clickPrevented.push(e.defaultPrevented), 0);
            };
            window.addEventListener('click', observe);
            window.addEventListener('auxclick', observe);
            window.navigation.addEventListener('navigate', e => {
                state.native.push({url: e.destination.url, fromLink: !!e.sourceElement,
                    held: e.defaultPrevented});
            });
        });
        return {close: () => context.close(), page, navigations};
    } catch (e) {
        await context.close();
        throw e;
    }
}

async function prepare(page, selector, options = {}) {
    return page.evaluate(({selector, options}) => {
        const state = window.clickProof;
        Object.assign(state, {selector, phase: null, shareError: null, releaseBuy: false,
            goals: [], results: [], shares: 0, copies: 0, fallbackTimers: 0, cancellations: 0, native: [], clickPrevented: []}, options);
        const element = document.querySelector(selector);
        if (!element) throw new Error('Missing fixture control ' + selector);
        if (state.phase?.startsWith('target')) {
            const handler = e => state.cancel(state.phase, e);
            element.addEventListener('click', handler, {once: true});
        }
        return element.href;
    }, {selector, options});
}

async function activate(page, selector, action) {
    const control = page.locator(selector).first();
    if (action === 'script') return control.evaluate(element => element.click());
    // macOS turns a physical Control-click into a context menu even with a Windows UA.
    if (action === 'Control') return control.evaluate(element => element.dispatchEvent(
        new MouseEvent('click', {bubbles: true, cancelable: true, ctrlKey: true})));
    if (action === 'Enter' || action === 'Space') return control.press(action);
    return control.click({noWaitAfter: true, ...action});
}

async function inspect(page, delay = 25) {
    return page.evaluate(async delay => {
        await new Promise(resolve => setTimeout(resolve, delay));
        const {goals, results, shares, copies, fallbackTimers, cancellations, native, clickPrevented} = window.clickProof;
        return {goals, results, shares, copies, fallbackTimers, cancellations, native, clickPrevented,
            boxes: document.querySelectorAll('.sendlink, .phone-link-options').length,
            hints: document.querySelectorAll('.crisp-next').length,
            hrefs: Array.from(document.querySelectorAll('a[href]'), a => a.getAttribute('href')),
            storage: [Object.entries(localStorage), Object.entries(sessionStorage), document.cookie]};
    }, delay);
}

async function cancelled(fixture, selector, phase, action) {
    const {page, navigations} = fixture;
    await prepare(page, selector, {phase});
    // A stopped click can still follow its href. Keep that control on the page
    // when it would otherwise open the machine's mail app.
    const mailto = phase === 'target stop only' && await page.locator(selector).evaluate(element => {
        const href = element.getAttribute('href');
        if (!href?.startsWith('mailto:')) return null;
        element.setAttribute('href', '#main');
        return href;
    });
    const before = await inspect(page, 0);
    const requests = navigations.length;
    // A plain stop still permits the browser's native anchor action.
    const nativeAllowed = phase === 'target stop only';
    await activate(page, selector, action);
    const after = await inspect(page);
    if (mailto) await page.locator(selector).evaluate((element, href) => element.setAttribute('href', href), mailto);
    assert.equal(after.cancellations, 1, 'the requested listener ran');
    assert.deepEqual(
        [after.goals, after.shares, after.copies, after.boxes, after.hints, after.fallbackTimers],
        [[], 0, 0, before.boxes, before.hints, 0], 'cancelled click left effects');
    assert.deepEqual(after.hrefs, before.hrefs, 'hrefs changed');
    assert.deepEqual(after.storage, before.storage, 'storage changed');
    assert.deepEqual(after.native.filter(e => !e.fromLink), [], 'script navigation');
    if (!nativeAllowed) assert.equal(navigations.length, requests, 'navigation request');
}

async function ordinary(fixture, selector, goal, action) {
    await prepare(fixture.page, selector, {releaseBuy: true});
    await activate(fixture.page, selector, action);
    const state = await inspect(fixture.page);
    assert.deepEqual(state.goals, [goal], 'one goal per activation');
    return state;
}

async function send(fixture, selector, action) {
    const {page} = fixture;
    await prepare(page, selector);
    await activate(page, selector, action);
    const state = await inspect(page);
    assert.deepEqual([state.goals, state.shares, state.copies, state.boxes], [['Send Mac Link'], 0, 0, 1]);
    assert.deepEqual(await page.locator('.sendlink-ways > :visible').allTextContents(),
        ['Email', 'Text', 'WhatsApp', 'Copy link', 'More'], 'every way to send shows at once');
    assert.equal(await page.locator('.sendlink-url').isVisible(), false);
}

async function more(fixture, error, action) {
    const {page} = fixture;
    await prepare(page, '.sendlink button:last-of-type', {shareError: error});
    await activate(page, '.sendlink button:last-of-type', action);
    const state = await inspect(page);
    assert.deepEqual([state.goals, state.shares, state.copies, state.boxes], [['Send Mac Link Result'], 1, 0, 1]);
    assert.equal(await page.locator('.sendlink-ways').isVisible(), true);
}

async function homeSend(fixture, selector, action, result, shareError = null) {
    const {page} = fixture;
    await prepare(page, selector, {shareError});
    await activate(page, selector, action);
    const state = await inspect(page);
    const panel = page.locator('.phone-link-options');
    assert.deepEqual(state.goals, ['Send Mac Link', 'Send Mac Link Result']);
    assert.deepEqual(state.results, [result]);
    assert.equal(state.shares, result === 'share-unavailable' ? 0 : 1);
    assert.equal(state.copies, 0);
    assert.equal(await panel.isVisible(), result !== 'shared');
    if (result !== 'shared') {
        assert.deepEqual(await panel.locator('button, a').allTextContents(), ['Copy link', 'Email it to me']);
        assert.equal(await panel.locator('[data-email-link]').getAttribute('href'),
            await page.locator(selector).getAttribute('href'));
    }
}

async function legacySendChecks(fixture, Send, label) {
    const {page} = fixture;
    for (const action of [{}, 'Enter', 'Space', 'script']) {
        await label('Send ' + JSON.stringify(action), () => send(fixture, Send, action));
        await label('More, shared ' + JSON.stringify(action), () => more(fixture, null, action));
        await label('More, closed ' + JSON.stringify(action), () => more(fixture, 'AbortError', action));
    }
    await label('share failure', () => more(fixture, 'NotAllowedError', 'Enter'));
    await label('a second press reuses its box', async () => {
        const box = await page.locator('.sendlink').elementHandle();
        await send(fixture, Send, 'Enter');
        assert.equal(await box.evaluate(e => e.isConnected), true);
    });
    for (const [action, selector] of [['copy', '.sendlink button'], ['email', '.sendlink a[href^="mailto:"]'],
        ['text', '.sendlink a[href^="sms:"]'], ['whatsapp', '.sendlink a[href^="https://wa.me/"]']]) {
        await label('cancel fallback ' + action, () => cancelled(fixture, selector, 'earlier window bubble', 'Enter'));
    }
    await label('copy fallback works once', async () => {
        await prepare(page, '.sendlink button');
        await activate(page, '.sendlink button', 'Space');
        const state = await inspect(page);
        assert.deepEqual([state.goals, state.copies], [['Send Mac Link Result'], 1]);
    });
    await label('no share sheet: the same ways without More', async () => {
        await page.evaluate(() => {
            Object.defineProperty(navigator, 'share', {value: undefined});
            document.querySelectorAll('.sendlink').forEach(e => e.remove());
        });
        await prepare(page, Send);
        await activate(page, Send, 'Space');
        const state = await inspect(page);
        assert.deepEqual([state.goals, state.copies, state.boxes], [['Send Mac Link'], 0, 1]);
        assert.deepEqual(await page.locator('.sendlink-ways > :visible').allTextContents(), ['Email', 'Text', 'WhatsApp', 'Copy link']);
    });
}

const failures = [];
async function check(label, test) {
    try { await test(); }
    catch (error) { failures.push(label + ': ' + error.message); }
}

async function scenario(browser, platform, path) {
    const fixture = await openFixture(browser, platform, path);
    const {page, close, navigations} = fixture;
    const at = platform + ' ' + path;
    const {Buy, Send, Download, 'Download Page': downloadPage} = controls[path];
    const targets = {Buy, Send, Download: Download[platform], 'Download Page': downloadPage};
    const label = (name, test) => check(at + ' ' + name, test);
    try {
        for (const [name, selector] of Object.entries(targets)) {
            for (const phase of phases)
                await label(name + ' Enter at ' + phase, () => cancelled(fixture, selector, phase, 'Enter'));
            await label(name + ' script cancelled', () => cancelled(fixture, selector, 'earlier window bubble', 'script'));
        }
        for (const [goal, selector] of Object.entries(targets)) {
            if (goal === 'Send') continue;
            for (const [action, input] of [['mouse', {}], ['Enter', 'Enter'], ['script', 'script']])
                await label(goal + ' ' + action, async () => {
                    const state = await ordinary(fixture, selector, goal, input);
                    if (goal === 'Buy') {
                        assert.equal(state.fallbackTimers, 0, 'Buy must not wait for stats');
                        assert.deepEqual(state.clickPrevented, [true], 'a plain Buy click goes through the price check, once');
                    }
                    if (goal === 'Download') assert.equal(state.hints, 1, 'download should show the next steps');
                });
        }
        for (const [action, input] of [['Meta', {modifiers: ['Meta']}], ['Control', 'Control'],
            ['Shift', {modifiers: ['Shift']}], ['Alt', {modifiers: ['Alt']}], ['middle', {button: 'middle'}],
            ['blank', {}]]) {
            await label('Buy ' + action, async () => {
                if (action === 'blank') await page.locator(Buy).evaluate(a => { a.target = '_blank'; });
                const state = await ordinary(fixture, Buy, 'Buy', input);
                assert.deepEqual(state.clickPrevented, [false], 'native Buy click was cancelled');
                assert.equal(state.fallbackTimers, 0, 'native Buy was held');
                assert.equal(state.native.some(e => !e.fromLink || e.held), false, 'native Buy was replaced');
            });
        }
        if (path === '/') {
            for (const action of [{}, 'Enter', 'script']) {
                await label('native share ' + JSON.stringify(action),
                    () => homeSend(fixture, Send, action, 'shared'));
                await label('close share ' + JSON.stringify(action),
                    () => homeSend(fixture, Send, action, 'cancelled', 'AbortError'));
            }
            await label('share denied', () => homeSend(fixture, Send, 'Enter', 'share-failed', 'NotAllowedError'));
            for (const selector of ['[data-copy-link]', '[data-email-link]']) {
                await label('cancel fallback ' + selector,
                    () => cancelled(fixture, selector, 'earlier window bubble', 'Enter'));
            }
            await label('copy fallback works once', async () => {
                await prepare(page, '[data-copy-link]');
                await activate(page, '[data-copy-link]', 'Space');
                const state = await inspect(page);
                assert.deepEqual([state.results, state.copies], [['copy'], 1]);
                assert.equal(await page.locator('.phone-link-status').textContent(), 'Copied');
            });
            await label('no share sheet', async () => {
                await page.evaluate(() => Object.defineProperty(navigator, 'share', {value: undefined}));
                await homeSend(fixture, Send, 'Enter', 'share-unavailable');
                assert.equal(await page.locator('.phone-link-options').count(), 1);
            });
        } else {
            await legacySendChecks(fixture, Send, label);
        }
        await label('untracked link', async () => {
            const selector = path === '/' ? 'footer a[href="/legal/privacy/"]' : '.crumb a';
            await prepare(page, selector);
            await activate(page, selector, 'Enter');
            assert.deepEqual((await inspect(page)).goals, []);
        });
        assert.ok(navigations.length, 'ordinary anchor navigation was never attempted');
    } finally {
        await close();
    }

    for (const releaseBuy of [true, false]) {
        await label(releaseBuy ? 'Buy navigation' : 'Buy navigation when stats never answer', async () => {
            const {page, close, navigations} = await openFixture(browser, platform, path, {commitBuy: true});
            try {
                // While the page says 27% off, Buy tells checkout so (test_sale_mark_on_buy.py holds that rule). At any other time the address is untouched.
                const plain = new URL(await prepare(page, Buy, {releaseBuy}));
                if (/27% off, only \$/.test(await page.locator('body').innerText())) plain.searchParams.set('sb', '27');
                const href = plain.href;
                await activate(page, Buy, releaseBuy ? 'Enter' : 'script');
                await page.waitForURL(href);
                assert.deepEqual(navigations, [href], 'checkout must navigate once to the same href');
                assert.equal(await page.title(), 'Offline checkout');
            } finally {
                await close();
            }
        });
    }

    await label('tracker unavailable', async () => {
        const {page, close} = await openFixture(browser, platform, path, {blockTracker: true});
        try {
            if (path === '/') {
                await homeSend({page}, Send, 'Enter', 'cancelled', 'AbortError');
                return;
            }
            await prepare(page, Send);
            await activate(page, Send, 'Enter');
            const state = await inspect(page);
            assert.deepEqual([state.goals, state.shares, state.copies, state.boxes], [[], 0, 0, 0]);
        } finally {
            await close();
        }
    });
}

const browser = await chromium.launch({args: ['--host-resolver-rules=MAP * ~NOTFOUND']});
try {
    for (const platform of Object.keys(agent))
        for (const path of Object.keys(controls))
            await scenario(browser, platform, path);

    const planted = await openFixture(browser, 'Mac', '/', {plantCapture: true});
    try {
        await assert.rejects(cancelled(planted, controls['/'].Buy, 'earlier window bubble', 'Enter'),
            /cancelled click left effects/, 'the cancellation check accepted a capture-time Buy goal');
    } finally {
        await planted.close();
    }
} finally {
    await browser.close();
}
assert.equal(failures.length, 0, '\n' + failures.join('\n'));
console.log('Mac and Windows at 390 px: home and about passed; planted capture goal rejected');
"""


class CancelledClicks(unittest.TestCase):
    def test_chromium_never_starts_in_single_process_mode(self):
        self.assertNotIn("single-process", SCRIPT, "this mode crashes on a Mac and puts a crash box on the screen")
        self.assertEqual(SCRIPT.count("chromium.launch("), 1, "one plain launch for every page")

    def test_real_pages_and_capture_control(self):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", SCRIPT], cwd=SITE,
            capture_output=True, text=True, timeout=400,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
