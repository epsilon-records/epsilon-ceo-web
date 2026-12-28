from html.parser import HTMLParser
from pathlib import Path
import re
import tempfile
import unittest

from build_eps import SIGN_IN, build


class Reader(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class EpsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = build(Path(cls.tmp.name) / "dist")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def tags(self, name):
        return Reader((self.out / name).read_text()).tags

    def test_one_button_goes_to_the_mail_provider(self):
        links = [a for tag, a in self.tags("index.html") if tag == "a"]
        self.assertEqual([a["href"] for a in links], [SIGN_IN])
        self.assertEqual(links[0]["class"], "button")
        self.assertNotIn("target", links[0])

    def test_no_form_field_or_script(self):
        for name in ("index.html", "404.html"):
            used = {tag for tag, _ in self.tags(name)}
            self.assertFalse(used & {"form", "input", "script", "iframe", "button"}, name)

    def test_every_local_file_exists(self):
        for name in ("index.html", "404.html"):
            for tag, a in self.tags(name):
                ref = a.get("href") if tag in ("a", "link") else a.get("src")
                if ref and ref.startswith("/") and ref != "/":
                    self.assertTrue((self.out / ref[1:]).is_file(), ref)
        for ref in re.findall(r"url\((/[^)]+)\)", (self.out / "style.css").read_text()):
            self.assertTrue((self.out / ref[1:]).is_file(), ref)

    def test_nothing_loads_from_another_site(self):
        for name in ("index.html", "404.html"):
            for tag, a in self.tags(name):
                if tag != "a":
                    for value in (a.get("href"), a.get("src")):
                        self.assertFalse(value and "//" in value, value)
        self.assertNotIn("//", re.sub(r"/\*.*?\*/", "", (self.out / "style.css").read_text()))

    def test_headers_keep_the_page_private_and_locked(self):
        text = (self.out / "_headers").read_text()
        self.assertIn("X-Robots-Tag: noindex", text)
        self.assertIn("form-action 'none'", text)
        self.assertIn("frame-ancestors 'none'", text)
        self.assertNotIn("Basic-Auth", text)

    def test_tokens_carry_no_other_product(self):
        self.assertNotIn("data-product", (self.out / "tokens.css").read_text())

    def test_mobile_viewport(self):
        metas = [a for tag, a in self.tags("index.html") if tag == "meta"]
        self.assertIn({"name": "viewport", "content": "width=device-width, initial-scale=1"}, metas)


if __name__ == "__main__":
    unittest.main()
