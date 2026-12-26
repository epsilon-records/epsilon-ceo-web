// Checks a built site against the Epsilon web standard: node scripts/check-seo.mjs [DIST]
import {existsSync, readdirSync, readFileSync} from 'node:fs';
import {join, resolve} from 'node:path';

const ORIGIN = 'https://epsilon.ceo';
// Pages first published on another site keep their canonical address there and stay out of the sitemap.
const PUBLISHED_ELSEWHERE = {'/story/': 'https://epsilonkit.co/blog/unicorn-business-factory/'};
const AI_CRAWLERS = ['GPTBot', 'ClaudeBot', 'PerplexityBot', 'Google-Extended'];

const dist = resolve(process.argv[2] ?? 'dist');
const problems = [];
const fail = (where, text) => problems.push(`${where}: ${text}`);
const read = name => existsSync(join(dist, name)) ? readFileSync(join(dist, name), 'utf8') : '';
const decode = text => text.replace(/&quot;/g, '"').replace(/&#x27;|&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');

function pngSize(name) {
  const data = readFileSync(join(dist, name));
  return data.toString('latin1', 1, 4) === 'PNG' ? `${data.readUInt32BE(16)}x${data.readUInt32BE(20)}` : 'not a PNG';
}

for (const name of ['og.png', 'sitemap.xml', 'robots.txt', 'llms.txt', 'humans.txt', 'favicon.ico', 'favicon.svg',
  'apple-touch-icon.png', 'icon-192.png', 'icon-512.png', 'site.webmanifest'])
  if (!existsSync(join(dist, name))) fail(name, 'missing');
for (const [name, size] of [['og.png', '1200x630'], ['apple-touch-icon.png', '180x180'], ['icon-192.png', '192x192'], ['icon-512.png', '512x512']])
  if (existsSync(join(dist, name)) && pngSize(name) !== size) fail(name, `is ${pngSize(name)}, not ${size}`);
if (existsSync(join(dist, 'og.png')) && readFileSync(join(dist, 'og.png')).length >= 300 * 1024) fail('og.png', 'is 300 KB or more');

const files = existsSync(dist) ? readdirSync(dist, {recursive: true}).filter(name => name.endsWith('.html')) : [];
if (!files.includes('index.html')) fail('index.html', 'missing');
const listed = [...read('sitemap.xml').matchAll(/<loc>([^<]+)<\/loc>/g)].map(match => decode(match[1]));
const expected = [];
let preview = false;

for (const file of files) {
  const html = readFileSync(join(dist, file), 'utf8');
  const head = html.slice(0, html.indexOf('</head>'));
  const path = `/${file.replace(/(^|\/)index\.html$/, '$1')}`;
  const metas = {}, links = {};
  for (const [, tag, rest] of head.matchAll(/<(meta|link)\b([^>]*)>/g)) {
    const attrs = Object.fromEntries([...rest.matchAll(/([\w-]+)="([^"]*)"/g)].map(match => [match[1], decode(match[2])]));
    const [into, key, value] = tag === 'meta' ? [metas, attrs.property ?? attrs.name, attrs.content] : [links, attrs.rel, attrs.href];
    if (key) (into[key] ??= []).push(value ?? '');
  }
  const one = (from, key) => {
    const values = from[key] ?? [];
    if (values.length !== 1 || !values[0]) fail(file, `needs exactly one ${key}, has ${values.filter(Boolean).length}`);
    return values[0] ?? '';
  };

  const titles = [...head.matchAll(/<title>([^<]*)<\/title>/g)].map(match => decode(match[1]));
  if (titles.length !== 1 || !titles[0]) fail(file, `needs exactly one title, has ${titles.filter(Boolean).length}`);
  else if (titles[0].length >= 60) fail(file, `title is ${titles[0].length} characters, must be under 60`);
  const description = one(metas, 'description');
  if (description.length >= 160) fail(file, `description is ${description.length} characters, must be under 160`);

  for (const key of ['og:title', 'og:description', 'og:type', 'og:site_name', 'og:image:alt',
    'twitter:title', 'twitter:description', 'twitter:image:alt', 'theme-color']) one(metas, key);
  for (const [key, value] of [['og:image:width', '1200'], ['og:image:height', '630'], ['twitter:card', 'summary_large_image']])
    if (one(metas, key) !== value) fail(file, `${key} must be ${value}`);
  for (const key of ['og:image', 'twitter:image']) {
    const image = one(metas, key), name = image.slice(ORIGIN.length + 1);
    if (!image.startsWith(`${ORIGIN}/`)) fail(file, `${key} must be an absolute address on ${ORIGIN}`);
    else if (!existsSync(join(dist, name))) fail(file, `${key} file is absent: ${name}`);
    else if (pngSize(name) !== '1200x630') fail(file, `${key} is ${pngSize(name)}, not 1200x630`);
  }

  // The error page has no address of its own, so it has no canonical link and no og:url.
  if (file !== '404.html') {
    const address = PUBLISHED_ELSEWHERE[path] ?? ORIGIN + path;
    if (one(links, 'canonical') !== address) fail(file, `canonical must be ${address}`);
    if (one(metas, 'og:url') !== address) fail(file, `og:url must be ${address}`);
    if (!PUBLISHED_ELSEWHERE[path]) expected.push(address);
    if (path === '/') preview = (metas.robots ?? []).some(value => value.includes('noindex'));
  }

  for (const [rel, href] of [['icon', '/favicon.ico'], ['icon', '/favicon.svg'], ['apple-touch-icon', '/apple-touch-icon.png'], ['manifest', '/site.webmanifest']])
    if (!links[rel]?.includes(href)) fail(file, `missing ${rel} link to ${href}`);

  const kinds = [];
  for (const [, text] of head.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)) {
    try {
      const data = JSON.parse(text);
      if (data['@context'] !== 'https://schema.org') fail(file, 'JSON-LD needs the schema.org context');
      kinds.push(...(data['@graph'] ?? [data]).map(item => item['@type']));
    } catch (error) {
      fail(file, `JSON-LD does not parse: ${error.message}`);
    }
  }
  for (const kind of ['Organization', 'WebSite']) if (!kinds.includes(kind)) fail(file, `missing ${kind} JSON-LD`);
}

for (const address of expected) if (!listed.includes(address)) fail('sitemap.xml', `omits ${address}`);
for (const address of listed) if (!expected.includes(address)) fail('sitemap.xml', `lists ${address}, which is not an indexable page`);

const groups = [];
let agents = null;
for (const line of read('robots.txt').split('\n')) {
  const [, key, value] = line.match(/^\s*([\w-]+)\s*:\s*(.*?)\s*$/) ?? [];
  if (/^user-agent$/i.test(key ?? '')) {
    if (!agents || agents.rules.length) groups.push(agents = {names: [], rules: []});
    agents.names.push(value.toLowerCase());
  } else if (/^(dis)?allow$/i.test(key ?? '')) agents?.rules.push(`${key.toLowerCase()} ${value}`);
}
for (const name of ['*', ...AI_CRAWLERS]) {
  const group = groups.filter(({names}) => names.includes(name.toLowerCase()));
  if (group.some(({rules}) => rules.includes('disallow /'))) fail('robots.txt', `blocks ${name}`);
}
// A preview build sends noindex and leaves the sitemap out of robots.txt on purpose.
if (!preview && !read('robots.txt').includes(`Sitemap: ${ORIGIN}/sitemap.xml`)) fail('robots.txt', 'does not name the sitemap');

if (existsSync(join(dist, 'llms.txt')) && !/^# .+\n\n> .+/.test(read('llms.txt'))) fail('llms.txt', 'must start with a name and a summary');
if (existsSync(join(dist, 'site.webmanifest'))) {
  try {
    const data = JSON.parse(read('site.webmanifest'));
    for (const key of ['name', 'short_name', 'icons', 'theme_color', 'background_color', 'display'])
      if (!data[key]) fail('site.webmanifest', `missing ${key}`);
    for (const {src} of data.icons ?? []) if (!existsSync(join(dist, src))) fail('site.webmanifest', `icon is absent: ${src}`);
  } catch (error) {
    fail('site.webmanifest', `does not parse: ${error.message}`);
  }
}

console.log(problems.length ? problems.join('\n') : `SEO check passed: ${files.length} pages${preview ? ', preview build with noindex' : ''}.`);
process.exitCode = problems.length ? 1 : 0;
