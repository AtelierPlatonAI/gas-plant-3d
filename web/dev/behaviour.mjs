// Dev only: behaviour checks on docs/ served locally. Usage: node web/dev/behaviour.mjs
// Checks: pipe colour fronts, flame and fog follow the scenario, WebGL context loss, reduced motion, CDN failure guard, sources sheet.
import { chromium } from 'playwright-core';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const OUT = path.join(ROOT, 'out/web_shots');
const PORT = Number(process.env.PORT || 8793);
fs.mkdirSync(OUT, { recursive: true });
const server = spawn('python3', ['-m', 'http.server', String(PORT), '--directory', path.join(ROOT, 'docs')], { stdio: 'ignore' });
await new Promise((r) => setTimeout(r, 700));
const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--use-gl=angle', '--use-angle=gl', '--ignore-gpu-blocklist', '--no-sandbox'] });
const URL_ = `http://localhost:${PORT}/index.html`;
const results = {};
const check = (name, ok, detail = '') => { results[name] = ok ? 'ok' : `FAIL ${detail}`; if (!ok) process.exitCode = 1; };

async function open(opts = {}, { block } = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 800 }, ...opts });
  const page = await ctx.newPage();
  const logs = [];
  page.on('console', (m) => { if (['error', 'warning'].includes(m.type())) logs.push(m.text()); });
  page.on('pageerror', (e) => logs.push(`pageerror ${e.message}`));
  if (block) await page.route(block, (r) => r.abort());
  return { ctx, page, logs };
}
const ready = (page) => page.waitForFunction(() => window.__plant && !document.getElementById('loader'), null, { timeout: 60000 });
const pipeState = (page, id) => page.evaluate((i) => { const p = window.__plant.pipes.find((q) => q.id === i); return { A: p.A, B: p.B, ratio: p.ratio, on: p.uniforms[0].uOn.value, int: p.uniforms[0].uInt.value, len: p.length }; }, id);

// 1. Fronts, flame, fog
{
  const { ctx, page, logs } = await open();
  await page.goto(URL_); await ready(page);
  const s0 = await pipeState(page, 'n2_to_syngas_comp');
  check('open: flowing pipe coloured', s0.on === 1 && s0.A === 0 && s0.B === 1 && s0.int > 0.4, JSON.stringify(s0));
  const g0 = await pipeState(page, 'h2_to_flare');
  check('open: pipe without flow is grey', g0.on === 0, JSON.stringify(g0));
  // play from 280 s at x30: the ASU trips at 300 s, N2 drains from the source; the flare line fills.
  await page.evaluate(() => { window.__plant.setSpeed(30); window.__plant.setTime(285, true); window.__plant.play(); });
  const samples = [];
  for (let i = 0; i < 14; i++) { await page.waitForTimeout(500); samples.push({ t: await page.evaluate(() => window.__plant.t), n2: await pipeState(page, 'n2_to_syngas_comp'), flare: await pipeState(page, 'h2_to_flare'), bk: await pipeState(page, 'n2_backup') }); }
  const n2A = samples.map((x) => x.n2.A);
  check('trip: N2 colour drains from the source (A grows, monotone)', n2A[n2A.length - 1] > n2A[0] && n2A.every((v, i) => i === 0 || v >= n2A[i - 1] - 1e-9), JSON.stringify(n2A.map((v) => +v.toFixed(2))));
  check('backup line fills from the source (B grows)', samples.some((x) => x.bk.B > 0 && x.bk.B < 1) || samples.at(-1).bk.B === 1, JSON.stringify(samples.map((x) => +x.bk.B.toFixed(2))));
  check('flare line gets coloured', samples.at(-1).flare.on === 1);
  const fl = await page.evaluate(() => window.__plant.flames);
  check('flame visible while H2 flares', fl.find((f) => f.node === 'H2_FLARE').visible, JSON.stringify(fl));
  check('fog activity follows n2_backup', (await page.evaluate(() => window.__plant.fogActivity)) > 0.5);
  // Front speed: dB/dt (per simulated second) must equal velocity / K / length, with K = 4.
  {
    await page.evaluate(() => { window.__plant.pause(); window.__plant.setSpeed(30); window.__plant.setTime(420, true); });
    await page.waitForTimeout(250);
    await page.evaluate(() => { const p = window.__plant.pipes.find((q) => q.id === 'n2_backup'); p.A = 0; p.B = 0; });
    const r = await page.evaluate(async () => {
      const P = window.__plant; const p = P.pipes.find((q) => q.id === 'n2_backup');
      P.play(); const t0 = P.t; const B0 = p.B;
      await new Promise((res) => setTimeout(res, 1000));
      const dt = P.t - t0, dB = p.B - B0; P.pause();
      const velocity = Math.max(p.lastFlow, 0.05 * p.design) * (1000 / 3600) / (p.density * p.area);
      return { measured: dB / dt, expected: velocity / 4 / p.length, dB, dt, velocity };
    });
    check('front speed = v / K (K = 4)', r.dB > 0 && Math.abs(r.measured / r.expected - 1) < 0.2, JSON.stringify(r));
  }
  // end: flame out
  await page.evaluate(() => { window.__plant.pause(); window.__plant.setTime(2300, true); });
  await page.waitForTimeout(400);
  check('flame out after flare_closed', !(await page.evaluate(() => window.__plant.flames)).find((f) => f.node === 'H2_FLARE').visible);
  // sources sheet
  await page.click('#btn-sources');
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT, 'desktop_6_sources.png') });
  const txt = await page.textContent('#sources');
  check('sources text', txt.includes('Sans lien avec INVISTA ni thyssenkrupp Uhde') && txt.includes('atelier-platon.ai') && txt.includes('Dossier EPA 2013'));
  check('sources links', (await page.$$eval('#sources a', (a) => a.map((x) => x.href))).join(' ').includes('github.com/AtelierPlatonAI/gas-plant-3d'));
  await page.keyboard.press('Escape');
  check('no em dash in page text', !/[\u2014\u2013]/.test(await page.evaluate(() => document.body.innerText + document.title)));
  // WebGL context loss and restore
  const before = await page.evaluate(() => window.__plant.renderCount);
  await page.evaluate(() => { const gl = window.__plant.renderer.getContext(); window.__ext = gl.getExtension('WEBGL_lose_context'); window.__ext.loseContext(); });
  await page.waitForTimeout(400);
  await page.evaluate(() => window.__ext.restoreContext());
  await page.waitForTimeout(800);
  await page.evaluate(() => window.__plant.setTime(600, true));
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT, 'desktop_7_after_context_restore.png') });
  const after = await page.evaluate(() => window.__plant.renderCount);
  check('context restore: rendering continues', after > before, `${before} -> ${after}`);
  check('no console error (desktop)', logs.length === 0, logs.join(' | '));
  await ctx.close();
}

// 2. Reduced motion: no autonomous animation while idle
{
  const { ctx, page, logs } = await open({ reducedMotion: 'reduce' });
  await page.goto(URL_); await ready(page);
  await page.waitForTimeout(800);
  const a = await page.evaluate(() => window.__plant.renderCount);
  await page.waitForTimeout(1500);
  const b = await page.evaluate(() => window.__plant.renderCount);
  check('reduced motion: idle page does not re-render', b === a, `${a} -> ${b}`);
  check('reduced motion: no console error', logs.length === 0, logs.join(' | '));
  await ctx.close();
}

// 3. Normal motion idle: bounded render rate (about 20 fps for the plume)
{
  const { ctx, page } = await open();
  await page.goto(URL_); await ready(page);
  await page.waitForTimeout(500);
  const a = await page.evaluate(() => window.__plant.renderCount);
  await page.waitForTimeout(2000);
  const b = await page.evaluate(() => window.__plant.renderCount);
  results['idle render rate (fps, plume only)'] = ((b - a) / 2).toFixed(1);
  await ctx.close();
}

// 4. CDN failure: the guard says so instead of loading forever
{
  const { ctx, page } = await open({}, { block: /cdn\.jsdelivr\.net/ });
  await page.goto(URL_);
  await page.waitForFunction(() => /Impossible de charger/.test(document.getElementById('loader-text').textContent), null, { timeout: 40000 });
  check('CDN blocked: guard message shown', true);
  await page.screenshot({ path: path.join(OUT, 'desktop_8_cdn_blocked.png') });
  await ctx.close();
}

// 5. Phone landscape
{
  const { ctx, page, logs } = await open({ viewport: { width: 844, height: 390 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  await page.goto(URL_); await ready(page);
  await page.waitForTimeout(1200);
  await page.evaluate(() => { window.__plant.setTime(500, true); window.__plant.select('H2_FLARE'); });
  await page.waitForTimeout(1800);
  await page.screenshot({ path: path.join(OUT, 'phone_landscape_fiche.png') });
  check('landscape: no console error', logs.length === 0, logs.join(' | '));
  await ctx.close();
}

await browser.close();
server.kill();
console.log(JSON.stringify(results, null, 1));
