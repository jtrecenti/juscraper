---
title: TJGO — Cloudflare Turnstile
type: blocked
---

# TJGO Jurisprudence Search

The TJGO jurisprudence search (Projudi) at
<https://projudi.tjgo.jus.br/ConsultaJurisprudencia> uses **Cloudflare
Turnstile**, an interactive captcha. Since 2026-11-12 (Projudi 3.194.1)
the backend **validates the token**. The widget (sitekey
`0x4AAAAAABeYdOewv6AT0dzB`, rendered with `render=explicit`) writes the
token into the hidden field `g-recaptcha-response` of the search form.

The first POST with a valid token authorizes the HTTP session
(`JSESSIONID` and `WIDPROP` cookies); later searches in that session work
without the token. A search in a session that never received a token
returns HTTP 200 with the search form and no results. That page is
identical to a search that genuinely matches nothing, so the refusal
cannot be told apart from an empty result.

## Why juscraper does not cover this site

The Turnstile widget on this portal does not issue the token without a
person, even to a real browser driven by automation, and Cloudflare
refuses the click of a person in such a browser (see "Revalidation"
below). juscraper does not solve interactive captchas (Turnstile,
reCAPTCHA v2/v3, hCaptcha) and does not use paid anti-captcha services.

A scraper that takes the cookie of a session a person authorized in their
own browser was drafted (PR #1032) and dropped: the library would still
depend on a person solving the captcha before each collection, and the
session expires after an unknown time. The TJGO scraper was removed;
`jus.scraper("tjgo")` raises `ValueError` with this explanation and a link
to this page. See [issue #436](https://github.com/jtrecenti/juscraper/issues/436).

## Reproduction

```python
import re

import requests

URL = "https://projudi.tjgo.jus.br/ConsultaJurisprudencia"
s = requests.Session()
s.headers.update({"User-Agent": "Mozilla/5.0"})
s.get(URL, timeout=60)
data = {
    "PaginaAtual": "2",
    "PosicaoPaginaAtual": "0",
    "Texto": "dano moral",
    "Id_Instancia": "0",
    "Id_Area": "0",
    "Id_ServentiaSubTipo": "0",
    "cf-turnstile-response": "",
    "g-recaptcha-response": "",
    "Localizar": "Consultar",
    "qtdeItensPagina": "10",
}
r = s.post(URL, data=data, timeout=90)
r.encoding = "iso-8859-1"
# "dano moral" has thousands of decisions; without the token there are none.
assert not re.search(r'<div class="search-result[" ]', r.text)
```

## Revalidation (2026-12-10)

Tested from a residential IP in Brazil.

| Attempt | Result |
| --- | --- |
| POST without the token | HTTP 200, search form without results |
| POST with a token solved by a person in a normal browser (2026-11-15) | results; the session stays authorized for later searches without the token |
| The same token in another session (2026-11-15) | no results: the token is single-use |
| Chromium driven by Playwright, headless (new and shell), 40 s | no token; the "Confirme que é humano" checkbox is shown |
| Chromium driven by Playwright, with a window, 40 s | no token; the same checkbox is shown |
| Google Chrome driven by Playwright, headless and with a window, 40 s | no token; the same checkbox is shown |
| A person clicks the checkbox in Chromium or Chrome driven by Playwright | Cloudflare refuses ("Essa verificação pode falhar...") |
| GET of the form with an unknown `JSESSIONID` | the portal opens a new session (`Set-Cookie: JSESSIONID=...`) |

## Status

- **Scraper available:** 2026-04 to 2026-12 (the token was not validated
  until 2026-11-12)
- **Last checked:** 2026-12-10
- **Type:** Cloudflare Turnstile (interactive, asks a person to click)
- **Backend validates token:** yes, since 2026-11-12
- **Decision:** not supported. `jus.scraper("tjgo")` raises `ValueError`
  with this explanation and a link to this page.
