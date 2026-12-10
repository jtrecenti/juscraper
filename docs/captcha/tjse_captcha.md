---
title: TJSE — Cloudflare Turnstile
type: blocked
---

# TJSE Jurisprudence Search

The TJSE jurisprudence search at
<https://www.tjse.jus.br/Dgorg/paginas/jurisprudencia/consultarJurisprudencia.tjse>
uses **Cloudflare Turnstile**, an interactive captcha, and the backend
**does validate the token**. The widget (sitekey
`0x4AAAAAABm4wVSbc9uzC01E`) writes the token into the hidden field
`turnstile-hidden` of the `frmPrincipal` form. A POST without a valid
token returns an HTTP 200 page with the error message:

```
<span class="ui-messages-error-summary">Captcha inválido</span>
```

This page is a refusal, not a search without results.

## Why juscraper cannot automate this site

Cloudflare Turnstile is an interactive captcha — it relies on browser
fingerprinting, JavaScript execution, and Cloudflare challenge flows
to issue tokens. On this portal it does not issue the token silently,
even to a real browser driven by automation (see "Revalidation" below):
it shows the "Confirme que é humano" checkbox and waits for a person to
click it. The juscraper project only supports:

1. Sites whose captcha is decorative (backend does not validate the
   token). TJRJ is in this group; TJGO was until it started validating
   its Turnstile token on 2026-11-12, and its scraper was removed
   ([`tjgo_captcha.md`](tjgo_captcha.md)).
2. Sites with text-based image captchas that can be decoded by
   [`txtcaptcha`](https://github.com/jtrecenti/txtcaptcha).
3. Challenges a browser solves without a person, such as the AWS WAF
   challenge of STF and TJPE (`waf` extra).

Interactive captchas such as Turnstile, reCAPTCHA v2/v3 and hCaptcha
are out of scope. We do not use paid anti-captcha services.

## Reproduction

```python
import re

import requests

URL = (
    "https://www.tjse.jus.br/Dgorg/paginas/jurisprudencia/"
    "consultarJurisprudencia.tjse"
)
s = requests.Session()
s.headers.update({"User-Agent": "Mozilla/5.0"})
r = s.get(URL, timeout=60)
vs = re.search(
    r'name="javax\.faces\.ViewState"[^>]*value="([^"]+)"', r.text
).group(1)
data = {
    "frmPrincipal": "frmPrincipal",
    "itTermos": "dano moral",
    "sorTipoDocumento": "AC",
    "sorCompetencia": "SG",
    "sorTipoPeriodo": "DI",
    "turnstile-hidden": "",
    "btPesquisar": "",
    "javax.faces.ViewState": vs,
}
r2 = s.post(URL, data=data, timeout=60)
assert "Captcha inv" in r2.text  # server-side validation
```

## Revalidation (2026-12-10)

Tested from a residential IP in Brazil. The portal answers directly
(`Server: Apache`), without a Cloudflare interstitial; the Turnstile
widget is embedded in the search form.

| Attempt | Result |
| --- | --- |
| POST with `turnstile-hidden` empty | HTTP 200, "Captcha inválido" |
| POST without the `turnstile-hidden` field | HTTP 200, "Captcha inválido" |
| POST with a fake token in `turnstile-hidden` | HTTP 200, "Captcha inválido" |
| POST with the "Pesquisar na ementa + voto" button (`btPesquisarVoto`) | HTTP 200, "Captcha inválido" |
| PrimeFaces AJAX request (`javax.faces.partial.ajax=true`) | HTTP 200 partial response, "Captcha inválido" |
| GET `resultadoJurisprudencia.tjse` after the refused search | HTTP 302 back to the search form |
| Google Chrome driven by Playwright, headless, 40 s | no token; the "Confirme que é humano" checkbox is shown |
| Google Chrome driven by Playwright, with a window, 40 s | no token; the same checkbox is shown |

The 2026-04-11 diagnosis named the field `cf-turnstile-response`; the
form now uses `turnstile-hidden`, filled by the widget's callback. The
validation did not change. No other public search route was found on
the TJSE site.

## Status

- **First checked:** 2026-04-11
- **Last checked:** 2026-12-10
- **Type:** Cloudflare Turnstile (interactive, asks a person to click)
- **Backend validates token:** yes
- **Decision:** not supported. `jus.scraper("tjse")` raises `ValueError`
  with this explanation and a link to this page.
