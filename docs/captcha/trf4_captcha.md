---
title: TRF4 — Cloudflare Turnstile
type: blocked
---

# TRF4 public case search

The public case search of the TRF4 eproc
(`eproc.trf4.jus.br/eproc2trf4/...?acao=processo_consulta_publica` and
the `eproc.jf{pr,rs,sc}.jus.br/eprocV2/...` equivalents) answers "A
consulta pública está desativada." and points to the unified search of
the TRF4 portal, for both degrees:
<https://consulta.trf4.jus.br/trf4/controlador.php?acao=consulta_processual_pesquisa>
(also reachable at `www2.trf4.jus.br`). `selOrigem` picks `TRF` for the
second degree or `RS`, `SC`, `PR` for the first degree; `selForma`
picks the search by number, party name, CPF/CNPJ, OAB and others.

The form itself has no captcha. Submitting it returns an intermediate page
(`frmValidaPesquisa`) with **Cloudflare Turnstile** (sitekey
`0x4AAAAAAAz9OO6niUx_NsLp`, the same for every origin), and the backend
**validates the token**: a fake token returns "Captcha inválido.", and no
token returns the same intermediate page.

## Why juscraper does not cover this site

The widget does not issue the token without a person, even to a browser
driven by automation (see "Revalidation" below). juscraper does not solve
interactive captchas (Turnstile, reCAPTCHA v2/v3, hCaptcha challenges)
and does not use paid anti-captcha services. `jus.scraper("trf4")` raises
`ValueError` with this explanation and a link to this page.

## Reproduction

```python
import requests

URL = "https://consulta.trf4.jus.br/trf4/controlador.php"
s = requests.Session()
s.headers["User-Agent"] = "Mozilla/5.0"
busca = {"selForma": "NU", "txtValor": "50000011220244040000", "selOrigem": "TRF"}
r = s.get(URL, params={"acao": "consulta_processual_valida_pesquisa", **busca}, timeout=60)
# The search answers with an intermediate page that holds the Turnstile widget.
assert "cf-turnstile" in r.text
r = s.post(
    URL,
    params={"acao": "consulta_processual_valida_pesquisa"},
    data={**busca, "hdnInfraCaptcha": "1", "cf-turnstile-response": "fake", "sbmContinuar": " Continuar "},
    timeout=60,
)
r.encoding = "iso-8859-1"
assert "Captcha inv" in r.text
```

## Revalidation (2026-12-10)

Tested from a residential IP in Brazil.

| Attempt | Result |
| --- | --- |
| eproc public search (`processo_consulta_publica`), 2nd degree and JFPR/JFRS/JFSC | HTTP 200, "A consulta pública está desativada." |
| Unified search by number or party name, origins TRF, RS, SC and PR | intermediate page with the Turnstile widget |
| POST with `hdnInfraCaptcha=0` and no token | the same intermediate page, without a message |
| POST with a fake `cf-turnstile-response` | "Captcha inválido." |
| Chromium driven by Playwright, headless and with a window, 40 s, no click | no token; the "Confirme que é humano" checkbox is shown |
| eproc "Consulta por Chave" | Turnstile with another sitekey (`0x4AAAAAAA6KrFAAxVGyBERg`) |

No public JSON API was found.

## Status

- **First recorded:** 2026-05-18 ([#266](https://github.com/jtrecenti/juscraper/issues/266))
- **Last checked:** 2026-12-10
- **Type:** Cloudflare Turnstile (interactive, asks a person to click)
- **Backend validates token:** yes
- **Decision:** not supported ([#374](https://github.com/jtrecenti/juscraper/issues/374)).
