# eps.ceo

The company mail door (EPSILON-1118): one page with one button to the mail provider's own sign-in,
`https://app.fastmail.com/login/`. It has no form, no script and no password gate, and it is not
indexed.

The page is `site/`. The build adds the mark, the fonts and the brand kit from `../static`.

```sh
python3 eps/build_eps.py                     # writes eps/dist
(cd eps && python3 -m unittest)
```

## Deploy

It is its own Netlify site, separate from epsilon.ceo. Nothing is published until `eps.ceo` is
registered and Nate approves.

```sh
netlify deploy --no-build --dir eps/dist --site eps-ceo --alias preview
```

## DNS

`eps.ceo` goes in Netlify DNS like our other zones. Adding the domain to the Netlify site makes
the web records, which Netlify owns. The mail records belong to the mail rollout (EPSILON-1117) and
go in `dnscontrol/zones/eps.ceo.js` in `epsilon-infrastructure`. Never add an A, AAAA or CNAME
record for `eps.ceo` or `www.eps.ceo` there.
