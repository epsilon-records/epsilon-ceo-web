// Draws static/og.png from tools/share.html and the app icons from static/mark.svg.
// Needs playwright-core on NODE_PATH, and CHROME set to a Chrome binary.
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {extname, join} from 'node:path';

const {chromium} = createRequire(join(process.env.NODE_PATH, 'x.js'))('playwright-core');
const root = join(import.meta.dirname, '..');
const types = {'.html': 'text/html', '.css': 'text/css', '.svg': 'image/svg+xml', '.woff2': 'font/woff2'};
const browser = await chromium.launch({executablePath: process.env.CHROME});
try {
  const page = await browser.newPage({viewport: {width: 1200, height: 630}});
  await page.route('**/*', route => {
    const {pathname} = new URL(route.request().url());
    if (pathname === '/icon') return route.fulfill({contentType: 'text/html', body: '<style>body{margin:0;background:#c6f432}img{display:block;width:100vw}</style><img src="/mark.svg">'});
    const file = pathname === '/' ? join(root, 'tools/share.html') : join(root, 'static', pathname);
    return route.fulfill({contentType: types[extname(file)], body: readFileSync(file)});
  });
  await page.goto('http://site.test/');
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({path: join(root, 'static/og.png')});
  for (const size of [192, 512]) {
    await page.setViewportSize({width: size, height: size});
    await page.goto('http://site.test/icon');
    await page.screenshot({path: join(root, `static/icon-${size}.png`)});
  }
} finally {
  await browser.close();
}
