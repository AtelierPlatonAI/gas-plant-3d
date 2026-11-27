// Dev only: desktop and phone captures of docs/ served locally, console errors, load time.
// Usage: node web/dev/shoot.mjs [desktop|phone|all] [--swift]    (run `python3 scripts/build_site.py --stub` first)
import { chromium } from 'playwright-core';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '../..');
const OUT = path.join(ROOT, 'out/web_shots');
const PORT = Number(process.env.PORT || 8791);
const which = process.argv[2] && !process.argv[2].startsWith('--') ? process.argv[2] : 'all';
const SWIFT = process.argv.includes('--swift');
fs.mkdirSync(OUT, { recursive: true });

const server = spawn('python3', ['-m', 'http.server', String(PORT), '--directory', path.join(ROOT, 'docs')], { stdio: 'ignore' });
await new Promise((r) => setTimeout(r, 700));

const browser = await chromium.launch({
  executablePath: '/usr/bin/google-chrome',
  args: (SWIFT ? ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : ['--use-gl=angle', '--use-angle=gl', '--ignore-gpu-blocklist']).concat(['--no-sandbox']),
});

const PROFILES = {
  desktop: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 },
  phone: { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true },
};
const report = {};
let failed = false;

for (const name of Object.keys(PROFILES)) {
  if (which !== 'all' && which !== name) continue;
  const ctx = await browser.newContext(PROFILES[name]);
  const page = await ctx.newPage();
  const logs = [];
  page.on('console', (m) => { if (['error', 'warning'].includes(m.type())) logs.push(`[${m.type()}] ${m.text()}`); });
  page.on('pageerror', (e) => logs.push(`[pageerror] ${e.message}`));
  page.on('requestfailed', (r) => logs.push(`[requestfailed] ${r.url()}`));
  page.on('response', (r) => { if (r.status() >= 400) logs.push(`[http ${r.status()}] ${r.url()}`); });

  const t0 = Date.now();
  await page.goto(`http://localhost:${PORT}/index.html`);
  await page.waitForFunction(() => window.__plant && !document.getElementById('loader'), null, { timeout: 120000 });
  const loadWall = Date.now() - t0;
  const timing = await page.evaluate(() => {
    const nav = performance.getEntriesByType('navigation')[0];
    return { domContentLoaded: Math.round(nav.domContentLoadedEventEnd), loadEvent: Math.round(nav.loadEventEnd), viewerReady: window.__plant.loadMs };
  });
  report[name] = { loadWallMs: loadWall, ...timing };
  const shot = async (file) => { await page.waitForTimeout(500); await page.screenshot({ path: path.join(OUT, `${name}_${file}.png`) }); console.log('shot', name, file); };
  const settle = () => page.waitForFunction(() => !window.__plant.moving, null, { timeout: 30000 }).then(() => page.waitForTimeout(300));

  await page.waitForTimeout(1500);
  await shot('1_open');

  // Scenario: jump to the flare window and let it play a few seconds.
  await page.evaluate(() => { window.__plant.setSpeed(60); window.__plant.setTime(330, true); window.__plant.play(); });
  await page.waitForTimeout(4200); // about t = 330 + 250 s: flare lit, ASU stopped, backup fog
  const mid = await page.evaluate(() => ({ t: window.__plant.t, flames: window.__plant.flames, fog: window.__plant.fogActivity }));
  report[name].mid = mid;
  await shot('2_scenario_flare');
  await page.evaluate(() => window.__plant.pause());

  // Fiche: tap the flare unit on the model.
  await page.evaluate(() => window.__plant.select('H2_FLARE'));
  await settle();
  await page.waitForTimeout(400);
  await shot('3_fiche_flare');
  await page.evaluate(() => window.__plant.closeFiche());
  await settle();

  // Real tap on a unit (projected position), to test picking.
  await page.evaluate(() => window.__plant.flyHome(0));
  await page.waitForTimeout(500);
  const tapNode = name === 'phone' ? 'ASU' : 'REFORMER';
  const pt = await page.evaluate((n) => window.__plant.pointFor(n), tapNode);
  if (name === 'phone') await page.touchscreen.tap(pt.x, pt.y); else await page.mouse.click(pt.x, pt.y);
  await page.waitForTimeout(300);
  report[name].tapSelected = await page.evaluate(() => window.__plant.selected);
  if (report[name].tapSelected !== tapNode) { logs.push(`[test] tap on ${tapNode} selected ${report[name].tapSelected}`); }
  await settle();
  await shot('4_fiche_tap');

  // Close-up on the flare tip (flame look) and on the plume.
  await page.evaluate(() => {
    const P = window.__plant; P.setTime(380, true); P.closeFiche();
    const f = P.meta.flames.H2_FLARE;
    P.controls.target.set(f[0], f[1] - 3, f[2]);
    P.camera.position.set(f[0] - 38, f[1] + 2, f[2] + 45);
    P.controls.update(); P.render();
  });
  await page.waitForTimeout(900);
  await shot('5_flame_close');

  report[name].labels = await page.evaluate(() => window.__plant.visibleLabels());
  report[name].console = logs;
  if (logs.length) failed = true;
  fs.writeFileSync(path.join(OUT, `${name}_console.txt`), logs.join('\n'));
  await ctx.close();
}

// Poster for og:image (1200 x 628), used by build_site.py when no video poster exists.
{
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 628 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  await page.goto(`http://localhost:${PORT}/index.html?t=420`);
  await page.waitForFunction(() => window.__plant && !document.getElementById('loader'), null, { timeout: 120000 });
  await page.evaluate(() => { document.getElementById('hint').style.display = 'none'; });
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(OUT, 'poster_capture.png') });
  console.log('shot poster_capture');
  await ctx.close();
}

await browser.close();
server.kill();
console.log(JSON.stringify(report, null, 1));
if (failed) { console.error('console errors or failed requests, see above'); process.exitCode = 1; }
