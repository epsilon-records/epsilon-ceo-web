"""Build the eps.ceo company mail page into eps/dist/. Standard library only.

The page is the files in eps/site/ plus the brand files it shares with epsilon.ceo.
"""
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from build import PRODUCT_LINE  # noqa: E402

STATIC = HERE.parent / "static"
SHARED = (
    "mark.svg",
    "favicon.ico",
    "apple-touch-icon.png",
    "fonts/space-grotesk-500-latin.woff2",
    "fonts/space-grotesk-700-latin.woff2",
    "fonts/OFL-SpaceGrotesk.txt",
)
# The only address the page may send anyone to: the mail provider's own sign-in.
SIGN_IN = "https://app.fastmail.com/login/"


def build(output):
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(HERE / "site", output)
    for name in SHARED:
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STATIC / name, target)
    # The brand kit without the lines for other products, as on epsilon.ceo.
    (output / "tokens.css").write_text(PRODUCT_LINE.sub("", (STATIC / "tokens.css").read_text()))
    page = (output / "index.html").read_text()
    if page.count(f'href="{SIGN_IN}"') != 1:
        raise ValueError(f"the page must link exactly once to {SIGN_IN}")
    for banned in ("<form", "<input", "<script"):
        for file in output.glob("*.html"):
            if banned in file.read_text().lower():
                raise ValueError(f"{banned} is not allowed: {file.name}")
    return output


if __name__ == "__main__":
    print(build(HERE / "dist"))
