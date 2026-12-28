# epsilon.ceo

Product site for CEO by Epsilon, the organizational management platform. Powered by Epsilon.

This public repository is the marketing website, not the CEO application. The existing Netlify project publishes from `epsilon-records/epsilon-ceo-web` on `main` automatically after `python3 -m unittest && python3 build.py && npm run check:seo`, using `dist` as its publish directory. Preserve the existing launch and form switches.

The private application lives in `epsilon-records/epsilon-ceo`; the restored shared product monorepo is `epsilon-records/epsilon`. Do not send application or shared-monorepo changes to the website repository.

## Change the text

All home page, price, offer and 404 text is in `content/site.json`. The story is the
published EpsilonKit post in `content/story-original.html`. Its wording changes are the
`story.changes` list in `content/site.json`: remove one to reject it, add one to approve
another. The build fails if an old sentence is not found exactly once.

`static/og.png` is a picture of `tools/share.html`, and the `icon-*.png` files are pictures of
`static/mark.svg`. Take them again if the headline or the mark changes:

```sh
NODE_PATH=/path/to/node_modules CHROME=/path/to/chrome node scripts/make-og.mjs
```

Change the date in `static/humans.txt` when the site changes. `llms.txt`, the web manifest and the
structured data are built from `content/site.json`.

## Settings

`settings.json` has every switch. `SITE_LAUNCH`, `SITE_FORM` (`0` or `1`) and
`SITE_FORM_ENDPOINT` override it for one build.

- `launch`: `false` sends noindex on every page. `true` removes it and adds the sitemap to
  `robots.txt`. The 404 page always keeps noindex.
- `form`: `false` ships no form markup, script or address. Leave it off until there is an
  approved privacy notice, a decision on where requests go, spam protection and a time limit
  for keeping them.
- `form_endpoint`: the approved https address for requests. Without it the form can't be sent,
  and a launch build with the form on fails.

## Build and test

```sh
python3 build.py
python3 -m unittest
npm run check:seo
NODE_PATH=/path/to/node_modules CHROME=/path/to/chrome node tools/check.mjs dist
```

The build needs only Python. `check:seo` reads `dist` and needs only Node, and the tests run it on a
preview build and a launch build. The story's canonical address is on epsilonkit.co, so the check
expects it there and not in the sitemap. The browser check needs `playwright-core` and `axe-core`.

## Deploy a draft

```sh
netlify deploy --no-build --dir dist --site epsilon-ceo --alias preview
```

## Brand and fonts

`static/tokens.css` is the brand kit's version 1.0.0, unchanged. `tokens.lock.json` holds its
checksum. The build publishes a copy without the lines for other products, and fails if one of
their names is in the output. Space Grotesk and JetBrains Mono are under the SIL Open Font License, in `static/fonts`.

## Licence

Copyright (c) 2026 Epsilon Records. All rights reserved until a licence is chosen at launch.
