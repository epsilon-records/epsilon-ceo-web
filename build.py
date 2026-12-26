"""Build the static site into dist/. Standard library only.

settings.json holds the switches. SITE_LAUNCH, SITE_FORM, SITE_FORM_ENDPOINT,
SITE_TERMS_URL and SITE_PRIVACY_URL override them for one build.
"""
from html import escape
import json
import os
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent


def load_settings(env):
    settings = json.loads((ROOT / "settings.json").read_text())
    for key in ("launch", "form"):
        value = env.get(f"SITE_{key.upper()}")
        if value is not None:
            if value not in ("0", "1"):
                raise ValueError(f"SITE_{key.upper()} must be 0 or 1")
            settings[key] = value == "1"
        if type(settings[key]) is not bool:
            raise ValueError(f"{key} must be true or false")
    settings["form_endpoint"] = env.get("SITE_FORM_ENDPOINT", settings["form_endpoint"])
    endpoint = settings["form_endpoint"]
    if endpoint:
        parts = urlsplit(endpoint)
        if parts.scheme != "https" or not parts.netloc or any(c in endpoint for c in " ;,'\""):
            raise ValueError("form_endpoint must be a plain https address")
    if settings["launch"] and settings["form"] and not endpoint:
        raise ValueError("the form cannot launch without an approved form_endpoint")
    for key in ("terms_url", "privacy_url"):
        url = settings[key] = env.get(f"SITE_{key.upper()}", settings[key])
        if url and not re.fullmatch(r"(https://[\w.-]+)?/[\w./-]*", url):
            raise ValueError(f"{key} must be an https address or a path on this site")
        if url.startswith("/"):
            # A path on this site must be a real file inside static: no "//host", no "..", not the folder itself.
            static = (ROOT / "static").resolve()
            page = (static / url.lstrip("/")).resolve()
            if url.endswith("/"):
                page = page / "index.html"
            if (url.startswith("//") or ".." in url.split("/") or static not in page.parents
                    or not page.is_file()):
                raise ValueError(f"{key} points to a page that does not exist: {url}")
    return settings


def documents(content, settings):
    """Links to the beta terms and privacy notice. Each stays out until its setting has an address."""
    links = " ".join(f'<a class="text-link" href="{escape(settings[key])}">{escape(words)}</a>'
                     for key, words in content["documents"].items() if settings[key])
    return f'<p class="documents">{links}</p>\n' if links else ""


PRODUCT_LINE = re.compile(r"^  :root\[data-product='([\w-]+)'\] \{.*\}\n", re.M)


def check_names(output):
    """Fail if a product name from the brand kit, or the name of our internal tool, is published."""
    names = set(PRODUCT_LINE.findall((ROOT / "static/tokens.css").read_text()))
    if not names:
        raise ValueError("found no product names in tokens.css, so the name check would miss them")
    # EpsilonKit is linked on purpose. "Plugins" is an ordinary word in the story.
    names = names - {"epsilonkit", "plugins"} | {"orca"}
    for file in sorted(output.rglob("*")):
        if not file.is_file():
            continue
        text = f"{file.relative_to(output)}\n".encode() + file.read_bytes()
        # Our own web and email domain is the one allowed use.
        text = text.lower().replace(b"madebyepsilon.com", b"")
        for name in names:
            if name.encode() in text:
                raise ValueError(f"{name} must not be published: {file.relative_to(output)}")
    return len(names)


def story(content):
    """The published post with only the listed changes. Fails if the source text moved."""
    text = (ROOT / "content/story-original.html").read_text()
    for change in content["story"]["changes"]:
        if text.count(change["old"]) != 1:
            raise ValueError(f"expected exactly once in the story: {change['old']}")
        text = text.replace(change["old"], change["new"])
    # Markup only: the signal panel.
    if text.count("<blockquote>") != 1:
        raise ValueError("expected exactly one quote in the story")
    return text.replace("<blockquote>", '<blockquote data-signal="dark">')


# The page background from the brand kit: --bg, as a plain colour for the browser and the manifest.
THEME = "#f5fdda"


def structured_data(content, path):
    """JSON-LD for every page, plus the app on the home page. No prices, because the offer is not final."""
    base, studio = content["url"], "https://madebyepsilon.com"
    organization = {"@id": f"{studio}/#organization"}
    data = {"@context": "https://schema.org", "@graph": [
        {"@type": "Organization", **organization, "name": "Epsilon", "url": studio,
         "logo": f"{base}/icon-512.png", "email": content["email"]},
        {"@type": "WebSite", "@id": f"{base}/#website", "name": content["name"], "url": f"{base}/",
         "inLanguage": "en", "publisher": organization}]}
    if path == "/":
        data["@graph"].append({
            "@type": "SoftwareApplication", "@id": f"{base}/#app", "name": content["name"], "url": f"{base}/",
            "description": content["home"]["description"], "applicationCategory": "BusinessApplication",
            "operatingSystem": "macOS", "image": f"{base}/og.png", "publisher": organization})
    text = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{text}</script>\n'


def manifest(content):
    return json.dumps({
        "name": content["name"], "short_name": content["name"], "description": content["home"]["description"],
        "lang": "en", "start_url": "/", "scope": "/", "display": "browser",
        "theme_color": THEME, "background_color": THEME,
        "icons": [{"src": f"/icon-{size}.png", "sizes": f"{size}x{size}", "type": "image/png"}
                  for size in (192, 512)]}, indent=2) + "\n"


def llms(content):
    base, h, a = content["url"], content["home"], content["about"]
    return f"""# {content['name']}

> {h['description']}

{h['intro']}

## Pages

- [Home]({base}/): {h['headline']}
- [{content['prices']['heading']}]({base}/#prices): {content['prices']['intro']}
- [{a['story_heading']}]({base}/story/): {a['story_text']}

## Related

- [EpsilonKit](https://epsilonkit.co/): {a['powered_text']}
- [Epsilon](https://madebyepsilon.com/): The studio that makes {content['name']}.
"""


def page(content, settings, body, *, title, description, canonical, path, kind="website", index=True):
    e = escape
    noindex = "" if settings["launch"] and index else '<meta name="robots" content="noindex">\n'
    canonical_tag = f'<link rel="canonical" href="{e(canonical)}">\n' if canonical else ""
    share = f'{content["url"]}/og.png'
    alt = f"{e(content['name'])}. {e(content['home']['headline'])}"
    og_url = f'<meta property="og:url" content="{e(canonical)}">\n' if canonical else ""
    social = f"""<meta property="og:type" content="{kind}">
<meta property="og:site_name" content="{e(content['name'])}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
{og_url}<meta property="og:image" content="{share}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{alt}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(description)}">
<meta name="twitter:image" content="{share}">
<meta name="twitter:image:alt" content="{alt}">
"""
    current = ' aria-current="page"'
    return f"""<!doctype html>
<html lang="en" data-product="epsilon-ceo" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
{noindex}{canonical_tag}{social}<link rel="icon" href="/favicon.ico" sizes="32x32">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/site.webmanifest">
<meta name="theme-color" content="{THEME}">
<link rel="preload" href="/fonts/space-grotesk-500-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/fonts/space-grotesk-700-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/tokens.css">
<link rel="stylesheet" href="/style.css">
{structured_data(content, path)}</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-head"><div class="wrap">
<a class="brand" href="/"{current if path == "/" else ""}><img src="/mark.svg" width="32" height="32" alt="">{e(content['name'])}</a>
<nav aria-label="Main"><a href="/#prices">Prices</a><a href="/story/"{current if path == "/story/" else ""}>Our story</a></nav>
</div></header>
<main id="main">
{body}
</main>
<footer class="site-foot"><div class="wrap">
<p>© 2026 Epsilon Records</p>
<p><a href="mailto:{e(content['email'])}">{e(content['email'])}</a></p>
{documents(content, settings)}<a class="made" href="https://madebyepsilon.com/"><img src="/mark.svg" width="24" height="24" alt="">Made by Epsilon</a>
</div></footer>
</body>
</html>
"""


def form(content, settings):
    if not settings["form"]:
        return ""
    e, words, endpoint = escape, content["form"], settings["form_endpoint"]
    action = f' action="{e(endpoint)}" method="post"' if endpoint else ""
    fields = "".join(
        f'<p><label for="request-{key}">{e(words[key])}</label>'
        f'<input id="request-{key}" name="{key}" type="{kind}" autocomplete="{auto}"{extra} required></p>\n'
        for key, kind, auto, extra in (
            ("name", "text", "name", ' maxlength="100"'),
            ("email", "email", "email", ' maxlength="254"'),
            ("company", "text", "organization", ' maxlength="100"'),
            ("agents", "number", "off", ' min="1" max="10000" inputmode="numeric"')))
    inactive = "" if endpoint else f'<p id="request-inactive">{e(words["inactive"])}</p>\n'
    submit = (f'<button class="button" type="submit">{e(words["submit"])}</button>' if endpoint else
              f'<button class="button" type="submit" disabled aria-describedby="request-inactive">{e(words["submit"])}</button>')
    return f"""<section class="request" id="request" aria-labelledby="request-heading">
<h2 id="request-heading">{e(words['heading'])}</h2>
<p>{e(words['intro'])}</p>
<form{action}>
{fields}{inactive}{submit}
</form>
</section>
"""


def home(content, settings):
    e = escape
    h, f, o, p, a = (content[k] for k in ("home", "features", "beta", "prices", "about"))
    mail = f'mailto:{content["email"]}'
    talk = "#request" if settings["form"] else mail
    items = "\n".join(f'<li><h3>{e(i["title"])}</h3><p>{e(i["text"])}</p></li>' for i in f["items"])
    plans = "\n".join(
        f'<li><h3>{e(i["name"])}</h3><p class="price">' + (
            f'<strong>{e(i["price"])}</strong> {e(i["unit"])}' if "price" in i
            else f'<a href="{e(talk)}">{e(i["contact"])}</a>') + f'</p><p>{e(i["size"])}</p></li>'
        for i in p["plans"])
    details = "\n".join(f'<li><h3>{e(i["title"])}</h3><p>{e(i["text"])}</p></li>' for i in o["details"])
    return f"""<section class="hero wrap">
<div class="hero-text">
<h1>{e(h['headline'])}</h1>
<p class="early"><strong>{e(h['early']).replace('Apple-chip', '<span>Apple-chip</span>')}</strong></p>
<p class="lede">{e(h['intro'])}</p>
<p class="actions"><a class="button" href="#beta">{e(h['hero_link'])}</a> <a class="text-link" href="#prices">{e(h['prices_link'])}</a></p>
</div>
<div class="signal" data-signal="dark">
<h2>{e(f['heading'])}</h2>
<ol>
{items}
</ol>
</div>
</section>
<div class="wrap">
<section class="beta" id="beta" aria-labelledby="beta-heading">
<div>
<p class="kicker">{e(o['kicker'])}</p>
<h2 id="beta-heading">{e(o['heading'])}</h2>
<p class="offer">{e(o['offer'])}</p>
</div>
<div class="ask">
<a class="button" href="{e(mail)}">{e(o['button'])}</a>
<p>{e(o['address'])} {e(content['email'])}.</p>
{documents(content, settings)}</div>
<ul class="details">
{details}
</ul>
</section>
{form(content, settings)}<section class="prices" id="prices" aria-labelledby="prices-heading">
<h2 id="prices-heading">{e(p['heading'])}</h2>
<p>{e(p['intro'])}</p>
<ul>
{plans}
</ul>
<p class="accounts"><strong>{e(p['accounts'])}</strong></p>
</section>
<section class="about">
<div><h2>{e(a['story_heading'])}</h2>
<p>{e(a['story_text'])}</p>
<p><a class="text-link" href="/story/">{e(a['story_link'])}</a></p></div>
<div><h2><a href="https://epsilonkit.co/">{e(a['powered'])}</a></h2>
<p>{e(a['powered_text'])}</p></div>
</section>
</div>"""


def headers(settings):
    endpoint = settings["form_endpoint"]
    target = "'none'"
    if settings["form"] and endpoint:
        parts = urlsplit(endpoint)
        target = f"{parts.scheme}://{parts.netloc}"
    robots = "" if settings["launch"] else "  X-Robots-Tag: noindex\n"
    return f"""/*
{robots}  Content-Security-Policy: default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action {target}; frame-ancestors 'none'
  Strict-Transport-Security: max-age=31536000
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: no-referrer
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()
  Cross-Origin-Opener-Policy: same-origin
/fonts/*
  Cache-Control: public, max-age=31536000, immutable
/site.webmanifest
  Content-Type: application/manifest+json
"""


def build(output, env):
    settings = load_settings(env)
    content = json.loads((ROOT / "content/site.json").read_text())
    base = content["url"]
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(ROOT / "static", output)
    # The committed kit file stays unchanged. The published copy leaves out other products.
    tokens = output / "tokens.css"
    tokens.write_text(PRODUCT_LINE.sub("", tokens.read_text()))
    s, m, h = content["story"], content["missing"], content["home"]
    origin = f'<p class="wrap origin"><a href="{escape(s["canonical"])}">{escape(s["origin"])}</a></p>'
    pages = {
        "index.html": page(content, settings, home(content, settings), title=h["title"],
                           description=h["description"], canonical=f"{base}/", path="/"),
        "story/index.html": page(content, settings, story(content) + origin, title=s["title"],
                                 description=s["description"], canonical=s["canonical"],
                                 path="/story/", kind="article"),
        "404.html": page(content, settings, f"""<section class="missing wrap">
<p class="kicker">404</p>
<h1>{escape(m['heading'])}</h1>
<p>{escape(m['text'])}</p>
<p><a class="button" href="/">{escape(m['link'])}</a></p>
</section>""", title=m["title"], description=m["description"], canonical=None, path=None, index=False),
    }
    for name, text in pages.items():
        (output / name).parent.mkdir(exist_ok=True)
        (output / name).write_text(text)
    (output / "_headers").write_text(headers(settings))
    (output / "site.webmanifest").write_text(manifest(content))
    (output / "llms.txt").write_text(llms(content))
    shutil.copy(output / "mark.svg", output / "favicon.svg")
    # Crawling stays allowed in the preview, because a crawler must read a page to see noindex.
    sitemap = f"\nSitemap: {base}/sitemap.xml" if settings["launch"] else ""
    (output / "robots.txt").write_text(f"User-agent: *\nAllow: /\n{sitemap}\n".replace("\n\n\n", "\n"))
    # The story's canonical address is on epsilonkit.co, so only the home page is listed.
    (output / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"<url><loc>{base}/</loc></url>\n</urlset>\n")
    print(f"Name check passed: none of {check_names(output)} names found.")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist", os.environ)
