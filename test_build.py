from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from build import PRODUCT_LINE, ROOT, build, check_names

CONTENT = json.loads((ROOT / "content/site.json").read_text())
ON = {"SITE_FORM": "1"}
ENDPOINT = {"SITE_FORM": "1", "SITE_FORM_ENDPOINT": "https://forms.example/request"}


class Reader(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags, self.text, self.skip = [], [], False
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text.append(data)

    @property
    def words(self):
        return " ".join("".join(self.text).split())


class SiteTest(unittest.TestCase):
    def make(self, **env):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        site = Path(temp.name) / "dist"
        build(site, {"SITE_LAUNCH": "0", "SITE_FORM": "0", "SITE_FORM_ENDPOINT": "",
                     "SITE_TERMS_URL": "", "SITE_PRIVACY_URL": "", **env})
        return site

    def test_defaults_are_off(self):
        self.assertEqual(json.loads((ROOT / "settings.json").read_text()),
                         {"launch": False, "form": False, "form_endpoint": "", "terms_url": "", "privacy_url": ""})

    def test_one_setting_removes_noindex(self):
        preview, live = self.make(), self.make(SITE_LAUNCH="1")
        for name in ("index.html", "story/index.html", "_headers"):
            self.assertIn("noindex", (preview / name).read_text())
            self.assertNotIn("noindex", (live / name).read_text())
        self.assertIn("noindex", (live / "404.html").read_text())
        self.assertNotIn("Sitemap", (preview / "robots.txt").read_text())
        self.assertIn("Sitemap: https://epsilon.ceo/sitemap.xml", (live / "robots.txt").read_text())

    def test_form_off_ships_nothing(self):
        site = self.make()
        for file in site.rglob("*.html"):
            self.assertNotRegex(file.read_text(), r'<(form|input|button|script(?! type="application/ld\+json"))\b|#request')
        self.assertIn("form-action 'none'", (site / "_headers").read_text())

    def test_form_on(self):
        site = self.make(**ON)
        page = Reader((site / "index.html").read_text())
        self.assertEqual([a["name"] for t, a in page.tags if t == "input"],
                         ["name", "email", "company", "agents"])
        self.assertIn("disabled", next(a for t, a in page.tags if t == "button"))
        self.assertNotIn("action", next(a for t, a in page.tags if t == "form"))
        self.assertIn("form-action 'none'", (site / "_headers").read_text())
        site = self.make(**ENDPOINT)
        page = Reader((site / "index.html").read_text())
        self.assertNotIn("disabled", next(a for t, a in page.tags if t == "button"))
        self.assertIn("form-action https://forms.example;", (site / "_headers").read_text())

    def test_bad_settings_fail(self):
        for env in ({"SITE_LAUNCH": "1", **ON}, {"SITE_LAUNCH": "yes"},
                    {"SITE_FORM_ENDPOINT": "http://forms.example"},
                    {"SITE_TERMS_URL": "/terms/"}, {"SITE_PRIVACY_URL": "javascript:x"},
                    {"SITE_TERMS_URL": "/"}, {"SITE_PRIVACY_URL": "/../README.md"},
                    {"SITE_TERMS_URL": "//example.com/terms"}, {"SITE_PRIVACY_URL": "/fonts/../../README.md"}):
            with self.assertRaises(ValueError):
                self.make(**env)

    def test_document_links(self):
        for file in self.make().rglob("*.html"):
            self.assertNotRegex(file.read_text(), "Beta terms|Privacy notice")
        terms = "https://epsilon.example/terms"
        site = self.make(SITE_TERMS_URL=terms)
        for name, count in (("index.html", 2), ("story/index.html", 1), ("404.html", 1)):
            text = (site / name).read_text()
            self.assertEqual(text.count(f'href="{terms}">Beta terms</a>'), count)
            self.assertNotIn("Privacy notice", text)

    def test_approved_wording(self):
        words = Reader((self.make() / "index.html").read_text()).words
        for text in (
            "Run your company with a team of AI agents, and stay in charge.",
            "Free for life for our first 100 beta testers. You use and pay for your own AI accounts.",
            "Early version, set up with you, on Apple-chip Macs. "
            "First installs from the week of 18 January.",
            "for as long as we offer the product, for up to 40 agents", "We choose who joins.",
            "Apply to be a beta tester", "Planned prices after the beta",
            "Powered by EpsilonKit", "Made by Epsilon",
            "Up to 5 active agents", "$149", "$399", "Over 40 active agents", "Talk to us",
        ):
            self.assertIn(text, words)
        self.assertNotIn("We set it up with you", words)

    def test_limits(self):
        for env in ({}, ON, ENDPOINT):
            site = self.make(**env)
            for name in ("index.html", "story/index.html", "404.html"):
                self.assertNotRegex((site / name).read_text().lower(),
                                    r"uptime|breakthrough|frontier|iphone|download|windows|linux|intel|founding|refund|\btax\b")

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_seo_standard(self):
        def check(site):
            return subprocess.run(["node", ROOT / "scripts/check-seo.mjs", site], capture_output=True, text=True)
        site = self.make(SITE_LAUNCH="1")
        for built in (self.make(), site):
            result = check(built)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name, old, new in (("index.html", b'name="twitter:image"', b'name="x"'),
                               ("story/index.html", b'rel="canonical"', b'rel="x"'),
                               ("404.html", b"application/ld+json", b"text/plain"),
                               ("sitemap.xml", b"https://epsilon.ceo/<", b"https://epsilon.ceo/x<"),
                               ("robots.txt", b"User-agent: *", b"User-agent: GPTBot\nDisallow: /\n\nUser-agent: *"),
                               *((name, None, None) for name in ("og.png", "llms.txt", "humans.txt", "favicon.svg",
                                                                 "icon-512.png", "site.webmanifest"))):
            with self.subTest(name):
                good = (site / name).read_bytes()
                if old:
                    self.assertIn(old, good)
                    (site / name).write_bytes(good.replace(old, new))
                else:
                    (site / name).unlink()
                result = check(site)
                (site / name).write_bytes(good)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(name, result.stdout)

    def test_other_products_are_not_published(self):
        source = (ROOT / "static/tokens.css").read_text()
        site = self.make()
        published = (site / "tokens.css").read_text()
        self.assertNotIn("data-product", published)
        self.assertEqual(published, PRODUCT_LINE.sub("", source))
        for name in (PRODUCT_LINE.findall(source)[0], "Orca"):
            (site / "extra.txt").write_text(f"about {name}")
            with self.assertRaises(ValueError):
                check_names(site)

    def test_story_changes_only_what_is_listed(self):
        source = (ROOT / "content/story-original.html").read_text()
        for change in CONTENT["story"]["changes"]:
            source = source.replace(change["old"], change["new"])
        original = Reader(source).words
        html = (self.make() / "story/index.html").read_text()
        article = html[html.index("<article"):html.index("</article>") + 10]
        self.assertEqual(Reader(article).words, original)
        self.assertIn('<link rel="canonical" href="https://epsilonkit.co/blog/unicorn-business-factory/">', html)

    def test_approved_story_wording(self):
        html = (self.make() / "story/index.html").read_text()
        words = Reader(html).words
        for text in (
            "What we are building EpsilonKit is in development, and the first beta testers get an early version "
            "in January. We set it up with you, on Apple-chip Macs. The core is open source. "
            "The beta is free for our first 100 testers, who use their own AI accounts. What this means for you",
            "You can give agents jobs, approve their work and see what they did.",
            "Work leaves a trail. Tickets, pull requests and messages show who decided what. Secrets",
            "Agents do the work.Written rules and records keep what we learn.",
            "We turn a mistake into a test or a written rule. The next agent reads it before starting, "
            "so the same mistake is less likely to come back.",
            "We write down what we learn as a rule for the next ticket.",
        ):
            self.assertIn(text, words)
        self.assertIn('<a class="primary" href="/#beta">See the beta offer <span', html)
        self.assertNotRegex(words, r"(?i)two apps|macos app|web app|rust|handsomely|monthly price|"
                                   r"development build|own worktree|system remembers|everything leaves|diagram 6")

    def test_links_and_requests_stay_inside(self):
        site = self.make(**ON)
        for file in site.rglob("*.html"):
            for tag, attrs in Reader(file.read_text()).tags:
                url = attrs.get("src") or (attrs.get("href") if tag in ("a", "link") else None)
                if not url or url.startswith("mailto:"):
                    continue
                if url.startswith("https://"):
                    self.assertTrue(tag == "a" or attrs.get("rel") == "canonical", url)
                    continue
                path, _, anchor = url.partition("#")
                target = site / path.lstrip("/") if path else file
                target = target / "index.html" if target.is_dir() else target
                self.assertTrue(target.is_file(), url)
                if anchor:
                    self.assertIn(f'id="{anchor}"', target.read_text(), url)

    def test_brand_tokens(self):
        pin = json.loads((ROOT / "tokens.lock.json").read_text())
        self.assertEqual(hashlib.sha256((ROOT / "static/tokens.css").read_bytes()).hexdigest(), pin["sha256"])
        css = (ROOT / "static/style.css").read_text()
        defined = set(re.findall(r"(--[\w-]+):", (ROOT / "static/tokens.css").read_text()))
        self.assertLessEqual(set(re.findall(r"var\((--[\w-]+)\)", css)), defined)
        self.assertNotRegex(css, r"#[0-9a-fA-F]{3,8}\b|rgba?\(|\d+m?s\b|gradient|font-size:(?!var)|radius:(?!var)")


if __name__ == "__main__":
    unittest.main()
