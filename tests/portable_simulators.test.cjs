// Browser integration: node tests/portable_simulators.test.cjs (requires Playwright).
const {chromium, webkit} = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const http = require('node:http');
const fs = require('node:fs');
const {once} = require('node:events');

(async () => {
  const root = path.resolve(__dirname, '..');
  let brokenAsset = false, networkUnavailable = false, revision = '';
  const server = http.createServer((req, res) => {
    const pathname = new URL(req.url, 'http://localhost').pathname;
    if (networkUnavailable) { res.writeHead(503); res.end('Origin unavailable'); return; }
    if (!pathname.startsWith('/static/simulators/')) { res.writeHead(404); res.end('Not found'); return; }
    if (brokenAsset && pathname.endsWith('/assets/d_plane_model.js')) { res.writeHead(503); res.end('Simulated interrupted download'); return; }
    const file = path.resolve(root, 'app', '.' + pathname);
    if (!file.startsWith(path.join(root, 'app/static/simulators') + path.sep)) { res.writeHead(403); res.end(); return; }
    try {
      let bytes = fs.readFileSync(file);
      if (pathname.endsWith('/sw.js') && revision) bytes = Buffer.from(bytes.toString().replace(/const VERSION = '([^']+)'/, (_, v) => `const VERSION = '${v}${revision}'`));
      const types = {'.html': 'text/html', '.css': 'text/css', '.js': 'application/javascript', '.png': 'image/png', '.svg': 'image/svg+xml', '.webmanifest': 'application/manifest+json'};
      res.writeHead(200, {'Content-Type': types[path.extname(file)] || 'application/octet-stream', 'Cache-Control': 'no-cache'}); res.end(bytes);
    } catch (_) { res.writeHead(404); res.end(); }
  });
  let browser;
  try {
    server.listen(0, '127.0.0.1');
    await once(server, 'listening');
    const port = server.address().port;
    const base = `http://127.0.0.1:${port}/static/simulators/`;
    const engine = process.env.SIMULATOR_BROWSER === 'webkit' ? webkit : chromium;
    // Playwright WebKit's setOffline can fail cached navigations internally.
    // Exercise its worker with an unavailable origin; Chromium also uses actual
    // browser network emulation, including navigator.onLine=false.
    async function setOffline(context, offline) {
      if (engine === webkit) networkUnavailable = offline;
      else await context.setOffline(offline);
    }
    browser = await engine.launch({headless: true, ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? {executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH} : {})});
    async function visibleTogether(page, canvasSelector, fieldSelector) {
      const canvas=await page.locator(canvasSelector).boundingBox(), field=await page.locator(fieldSelector).boundingBox();
      const height=page.viewportSize().height;
      assert(canvas && canvas.height >= 100 && canvas.y >= -1 && canvas.y+canvas.height <= height+1, `Preview stays visible: ${JSON.stringify(canvas)} in ${height}`);
      assert(field && field.y>=-1 && field.y+field.height<=height+1, `Input stays visible: ${JSON.stringify(field)}`);
    }
    for (const viewport of [{width: 820, height: 1180}, {width: 1180, height: 820}, {width: 393, height: 852}, {width: 844, height: 390}]) {
      networkUnavailable = false;
      const context = await browser.newContext({viewport, hasTouch: true, isMobile: true});
      const page = await context.newPage(), errors = [], external = [];
      page.on('pageerror', e => errors.push(e.message));
      page.on('request', r => { if (!r.url().startsWith(`http://127.0.0.1:${port}/`)) external.push(r.url()); });
      await page.goto(base + 'index.html');
      await page.locator('#offline-status').filter({hasText: 'Available offline'}).waitFor();
      assert.equal(await page.evaluate(() => navigator.serviceWorker.controller.scriptURL.endsWith('/static/simulators/sw.js')), true);
      const cached = await page.evaluate(async () => {
        const keys = await caches.keys();
        return (await Promise.all(keys.map(async name => (await (await caches.open(name)).keys()).map(r => r.url)))).flat();
      });
      assert(cached.length >= 16);
      assert(cached.every(url => url.startsWith(base)), 'No workspace/private URL cached');
      const manifest = await (await page.request.get(base + 'manifest.webmanifest')).json();
      assert.equal(manifest.display, 'standalone');
      assert.equal(manifest.scope, './');
      await page.getByRole('button', {name: 'Install app', exact: true}).click();
      assert(await page.locator('#install-help').isVisible());
      await page.getByRole('button', {name: 'Close instructions'}).click();
      await setOffline(context, true);
      await page.goto(base + 'flight.html');
      await page.locator('#offline-status').filter({hasText: 'Available offline'}).waitFor();
      assert.equal(await page.locator('#start-coaching-analysis').count(), 0);
      await page.locator('#flight-range-club_path').press('ArrowRight');
      assert.equal(await page.locator('[data-readout=facePath]').innerText(), '-0.1°', 'Touch slider changes flight without keyboard or submit');
      const flightBefore=await page.locator('#standalone-flight-canvas').evaluate(el=>el.toDataURL());
      await page.locator('[name=club_face]').fill('-2');
      await page.locator('[name=club_path]').fill('4');
      assert.equal(await page.locator('[data-readout=facePath]').innerText(), '-6.0°', 'Live update without submit');
      assert.notEqual(await page.locator('#standalone-flight-canvas').evaluate(el=>el.toDataURL()),flightBefore);
      await visibleTogether(page,'#standalone-flight-canvas','[name=club_path]');
      await page.locator('[name=carry_distance]').fill('123');
      // Let the linked carry→total update finish before editing total itself.
      await page.locator('[name=carry_distance]').blur();
      await page.locator('[name=total_distance]').fill('145');
      await page.getByRole('button', {name: 'Update Flight', exact: true}).click();
      assert.deepEqual(errors, [], 'Ball-flight script errors');
      assert.deepEqual(await page.locator('#flight-input-form :invalid').evaluateAll(nodes => nodes.map(e => ({name:e.name, value:e.value, message:e.validationMessage}))), []);
      assert.equal(await page.locator('[data-readout=facePath]').innerText(), '-6.0°');
      await visibleTogether(page,'#standalone-flight-canvas','[name=total_distance]');
      await page.screenshot({path: path.join('/tmp', `golf-simulators-flight-live-${viewport.width}.png`)});
      await page.locator('.preset-drawer > summary').click();
      await page.locator('#preset-name').fill('Range draw');
      await page.locator('#save-preset').click();
      await page.locator('[name=club_face]').fill('3');
      await page.locator('#load-preset').click();
      assert.equal(await page.locator('[name=club_face]').inputValue(), '-2');
      assert.equal(await page.locator('[name=carry_distance]').inputValue(), '123');
      await page.locator('#flight-replay').click();
      await page.getByRole('button', {name: 'Side', exact: true}).click();
      await page.locator('.preset-drawer > summary').click();
      await page.locator('details > summary').filter({hasText:'Coaching interpretation'}).click();
      await page.locator('#analyze-laws-principles').click();
      assert((await page.locator('#laws-principles-results').innerText()).includes('The six laws'));
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false, 'No ball-flight horizontal overflow');
      await page.screenshot({path: path.join('/tmp', `golf-simulators-flight-${viewport.width}.png`), fullPage: true});
      await page.reload();
      await page.locator('.preset-drawer > summary').click();
      await page.locator('#saved-presets').selectOption('0');
      await page.locator('#load-preset').click();
      assert.equal(await page.locator('[name=carry_distance]').inputValue(), '123');
      await page.getByRole('link', {name: 'D-plane', exact: true}).click();
      await page.locator("#scene[data-delivered-loft]").waitFor();
      // The preset's +4° is swing direction. With -4° attack on a 60° plane
      // the horizontal path is +6.314°. Zero attack recovers +4°.
      assert.equal(await page.locator('#f2p').innerText(), '−4.3°');
      await page.locator('#attackNumber').fill('0');
      assert.equal(await page.locator('#f2p').innerText(), '−2.0°');
      await page.locator('#attackNumber').fill('-4');
      // The rigid model rotates about an oblique axis, so lean is not
      // subtracted directly from static loft. Check one-decimal readouts.
      const planeBefore=await page.locator('#scene').evaluate(el=>el.toDataURL());
      await page.locator('#leanNumber').click();
      await page.locator('#leanNumber').fill('10');
      assert.equal(await page.locator('#deliveredLoft').innerText(), '+16.4°');
      assert.equal(await page.locator('#faceNumber').inputValue(), '2');
      assert.notEqual(await page.locator('#scene').evaluate(el=>el.toDataURL()),planeBefore);
      await visibleTogether(page,'#scene','#leanNumber');
      await page.screenshot({path:path.join('/tmp',`golf-simulators-lean-live-${viewport.width}.png`)});
      // Click scrolls the lower input into the controls pane, as a user does.
      await page.locator('#loftNumber').click();
      await page.locator('#loftNumber').fill('30');
      assert.equal(await page.locator('#deliveredLoft').innerText(), '+21.4°');
      await visibleTogether(page,'#scene','#loftNumber');
      await page.locator('#reset').click();
      await page.locator('#hand').selectOption('left');
      await page.locator('#club').selectOption('driver');
      await page.locator('#faceNumber').fill('-5');
      await page.locator('#faceNumber').dispatchEvent('input');
      await page.locator('#leanNumber').fill('8');
      await page.locator('.preset-drawer > summary').click();
      await page.locator('#preset-name').fill('Left-handed driver');
      await page.locator('#save-preset').click();
      await page.locator('#reset').click();
      await page.locator('#load-preset').click();
      assert.equal(await page.locator('#hand').inputValue(), 'left');
      assert.equal(await page.locator('#club').inputValue(), 'driver');
      assert.equal(await page.locator('#faceNumber').inputValue(), '-5');
      assert.equal(await page.locator('#leanNumber').inputValue(), '8');
      assert.equal(await page.locator('#deliveredLoft').innerText(), '+7.1°');
      await page.locator('#scene').focus();
      await page.keyboard.press('ArrowRight');
      await page.getByRole('button', {name: 'Top', exact: true}).click();
      await page.locator('#replay').click();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false, 'No horizontal overflow');
      await page.screenshot({path: path.join('/tmp', `golf-simulators-${viewport.width}.png`), fullPage: true});
      await page.locator('#delete-preset').click();
      assert.equal(await page.locator('#saved-presets option').count(), 1);
      await page.goto(base + 'index.html');
      await page.reload();
      assert(await page.getByRole('heading', {name: 'See the flight. Shape the lesson.'}).isVisible());
      assert.deepEqual(errors, []);
      assert.deepEqual(external, []);
      await context.close();
      console.log(`PASS offline navigation, both engines, presets, touch layout ${viewport.width}×${viewport.height}`);
    }
    // Failed initial precache, recovery, cache eviction repair, then explicit update.
    networkUnavailable = false; brokenAsset = true;
    const failure = await browser.newContext();
    const failedPage = await failure.newPage();
    await failedPage.goto(base + 'index.html');
    await failedPage.locator('#retry-offline').waitFor();
    assert(!(await failedPage.locator('#offline-status').innerText()).includes('Available offline'));
    brokenAsset = false;
    await failedPage.locator('#retry-offline').click();
    await failedPage.locator('#offline-status').filter({hasText: 'Available offline'}).waitFor();
    await failedPage.evaluate(async () => {
      for (const name of await caches.keys()) await (await caches.open(name)).delete(new URL('./flight.html', location.href).href);
    });
    await failedPage.reload();
    await failedPage.locator('#retry-offline').waitFor();
    await failedPage.locator('#retry-offline').click();
    await failedPage.locator('#offline-status').filter({hasText: 'Available offline'}).waitFor();
    revision = '-update-test';
    await failedPage.evaluate(async () => (await navigator.serviceWorker.getRegistration()).update());
    await failedPage.locator('#update-app').waitFor();
    await Promise.all([failedPage.waitForEvent('load'), failedPage.locator('#update-app').click()]);
    await failedPage.locator('#offline-status').filter({hasText: 'Available offline'}).waitFor();
    assert.equal(await failedPage.evaluate(async () => (await caches.keys()).filter(k => k.startsWith('wsbco-simulators-')).length), 1);
    await setOffline(failure, true);
    await failedPage.goto(base + 'd-plane.html');
    await failedPage.locator('#scene[data-delivered-loft]').waitFor();
    assert.equal(await failedPage.locator('#f2p').innerText(), '−4.3°');
    await failure.close();
    console.log('PASS interrupted download, retry, eviction repair, explicit update and old-cache cleanup');
    console.log('PASS all requested offline/touch browser checks');
  } finally { if (browser) await browser.close(); server.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
