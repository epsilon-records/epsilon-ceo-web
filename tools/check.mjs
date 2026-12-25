// Browser checks for a built site: node tools/check.mjs DIST [SCREENSHOT_DIR]
// Needs playwright-core and axe-core on NODE_PATH, and CHROME set to a Chrome binary.
import {createServer} from 'node:http';
import {existsSync, readFileSync, statSync} from 'node:fs';
import {createRequire} from 'node:module';
import {extname, join, resolve} from 'node:path';

const load = createRequire(join(process.env.NODE_PATH, 'x.js'));
const {chromium} = load('playwright-core');
const axe = readFileSync(load.resolve('axe-core/axe.min.js'), 'utf8');
const [dist, shots] = [resolve(process.argv[2]), process.argv[3]];
const types = {'.html': 'text/html', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon', '.woff2': 'font/woff2'};
const headers = {};
for (const line of readFileSync(join(dist, '_headers'), 'utf8').split('\n').slice(1)) {
  if (!line.startsWith('  ')) break;
  const at = line.indexOf(':');
  headers[line.slice(2, at)] = line.slice(at + 1).trim();
}
delete headers['Strict-Transport-Security'];
const server = createServer((request, response) => {
  let file = join(dist, decodeURIComponent(new URL(request.url, 'http://x').pathname));
  if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html');
  const found = existsSync(file);
  if (!found) file = join(dist, '404.html');
  response.writeHead(found ? 200 : 404, {...headers, 'Content-Type': types[extname(file)] ?? 'text/plain'});
  response.end(readFileSync(file));
});
await new Promise(done => server.listen(0, '127.0.0.1', done));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({executablePath: process.env.CHROME});
const problems = [];

async function check(width, name, path, reducedMotion) {
  const where = `${name} ${width}`;
  const context = await browser.newContext({viewport: {width, height: 900}, reducedMotion});
  const page = await context.newPage();
  const fail = text => problems.push(`${where}: ${text}`);
  page.on('console', m => { if (m.type() === 'error' && name !== '404') fail(`console: ${m.text()}`); });
  page.on('request', r => { if (!r.url().startsWith(base)) fail(`outside request ${r.url()}`); });
  await page.goto(base + path);
  await page.evaluate(() => document.fonts.ready);
  if (shots) await page.screenshot({path: join(shots, `${name}-${width}.png`), fullPage: true});
  const layout = await page.evaluate(() => ({
    wide: document.documentElement.scrollWidth - innerWidth,
    small: [...document.querySelectorAll('a,button,input')].filter(e => !e.matches('.skip') && !e.closest('p:not(.actions)') && e.getBoundingClientRect().height < 44).map(e => e.textContent),
    signals: document.querySelectorAll('[data-signal]').length,
    fonts: [...document.fonts].filter(f => f.status === 'error').length,
    cookies: document.cookie.length + localStorage.length,
    motion: getComputedStyle(document.querySelector('.button, .primary')).transitionDuration,
  }));
  if (layout.wide > 0) fail(`scrolls sideways by ${layout.wide}px`);
  if (layout.small.length) fail(`small targets ${layout.small}`);
  if (layout.signals > 1) fail('more than one signal panel');
  if (layout.fonts || layout.cookies) fail('font error or stored data');
  if (reducedMotion === 'reduce' && !/^0s(, 0s)*$/.test(layout.motion)) fail(`motion ${layout.motion}`);
  // Runs in an isolated world, so the page's own content policy stays in force.
  const session = await context.newCDPSession(page);
  const {frameTree} = await session.send('Page.getFrameTree');
  const {executionContextId: contextId} = await session.send('Page.createIsolatedWorld', {frameId: frameTree.frame.id});
  const run = async expression => {
    const {result, exceptionDetails} = await session.send('Runtime.evaluate', {contextId, expression, awaitPromise: true, returnByValue: true});
    if (exceptionDetails) throw new Error(JSON.stringify(exceptionDetails));
    return result.value;
  };
  await run(axe + ';0');
  const found = await run(`axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice']}).then(r=>({v:r.violations.map(v=>v.id+' '+v.nodes.map(n=>n.target)),i:r.incomplete.map(v=>v.id+' '+v.nodes.map(n=>n.target)),n:r.passes.length}))`);
  found.v.forEach(v => fail(`axe ${v}`));
  if (found.i.length) console.log(`${where}: axe asks for a manual look: ${found.i.join('; ')}`);
  const count = await page.evaluate(() => document.querySelectorAll('a[href],button:not(:disabled),input').length);
  const seen = new Set();
  await page.evaluate(() => { document.querySelectorAll('a,button,input').forEach((e, i) => { e.dataset.i = i; }); scrollTo(0, 0); });
  for (let i = 0; i < count; i++) {
    await page.keyboard.press('Tab');
    const focus = await page.evaluate(() => { const e = document.activeElement, s = getComputedStyle(e), r = e.getBoundingClientRect(); return {i: e.dataset.i, text: e.textContent, ring: s.outlineStyle === 'solid' && parseFloat(s.outlineWidth) >= 2, seen: r.bottom > 0 && r.top < innerHeight}; });
    seen.add(focus.i);
    if (!focus.ring || !focus.seen) fail(`focus not visible on ${focus.text}`);
  }
  if (seen.size !== count) fail(`keyboard reached ${seen.size} of ${count}`);
  console.log(`${where}: ${found.n} axe rules passed, ${count} controls by keyboard`);
  await context.close();
}

try {
  await Promise.all([320, 393, 768, 1440].map(async width => {
    for (const [name, path] of [['home', '/'], ['story', '/story/'], ['404', '/missing-page']])
      await check(width, name, path, width === 393 ? 'reduce' : 'no-preference');
  }));
} finally {
  await browser.close();
  server.close();
}
console.log(problems.length ? `FAILED\n${problems.join('\n')}` : 'All browser checks passed.');
process.exitCode = problems.length ? 1 : 0;
