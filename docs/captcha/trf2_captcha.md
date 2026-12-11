---
title: TRF2 — Cloudflare Turnstile
type: blocked
---

# TRF2 eproc public case search

The public case search of the TRF2 eproc, for the second degree and for
the first degree of the two judicial sections, uses **Cloudflare
Turnstile**, an interactive captcha, and the backend **validates the
token**:

| Degree | Form |
| --- | --- |
| 2nd (TRF2) | <https://eproc-consulta.trf2.jus.br/eproc/externo_controlador.php?acao=processo_consulta_publica> |
| 1st (JFRJ) | <https://eproc-consulta.jfrj.jus.br/eproc/externo_controlador.php?acao=processo_consulta_publica> |
| 1st (JFES) | <https://eproc-consulta.jfes.jus.br/eproc/externo_controlador.php?acao=processo_consulta_publica> |

`eproc.trf2.jus.br`, `eproc.jfrj.jus.br` and `eproc.jfes.jus.br` redirect
to these hosts. The three forms embed the widget (sitekey
`0x4AAAAAABgp8GRc7hqQ66pE`) in the page; there is no Cloudflare
interstitial. The names of the form fields change in every session. A
search without a valid token, or with a fake one, returns HTTP 200 with
the form and the message "Código da imagem (captcha) incorreto.".

## Why juscraper does not cover this site

The widget does not issue the token without a person, even to a browser
driven by automation (see "Revalidation" below). juscraper does not solve
interactive captchas (Turnstile, reCAPTCHA v2/v3, hCaptcha challenges)
and does not use paid anti-captcha services. `jus.scraper("trf2")` raises
`ValueError` with this explanation and a link to this page.

## Reproduction

```python
import re

import requests

HOST = "https://eproc-consulta.trf2.jus.br/eproc/"
s = requests.Session()
s.headers["User-Agent"] = "Mozilla/5.0"
form = s.get(HOST + "externo_controlador.php?acao=processo_consulta_publica", timeout=60).text
assert "challenges.cloudflare.com/turnstile" in form
action = re.search(r'<form id="frmProcessoLista"[^>]*action="([^"]+)"', form).group(1).replace("&amp;", "&")
# The name of the process-number field changes in every session.
campo = re.search(r'name="(txtNum[0-9a-f]+)"', form).group(1)
data = {campo: "50000011220244020000", "sbmNovo": "Consultar", "hdnInfraTipoPagina": "1",
        "hdnInfraSelecoes": "Infra", "hdnInfraCaptcha": "1", "cf-turnstile-response": "fake"}
r = s.post(HOST + action, data=data, timeout=60)
assert "(captcha) incorreto" in r.text
```

## Revalidation (2026-12-10)

Tested from a residential IP in Brazil, on the three hosts.

| Attempt | Result |
| --- | --- |
| POST with a process number, without the token | HTTP 200, "Código da imagem (captcha) incorreto." |
| POST with a fake `cf-turnstile-response` and `hdnInfraCaptcha=1` | HTTP 200, the same message |
| Chromium driven by Playwright, headless and with a window, 40 s, no click | no token; the "Confirme que é humano" checkbox is shown |
| "Consulta de Documento por Chave" (`processo_consulta_publica_chave`) | the same Turnstile widget, and it requires the document key |

No other public route without the captcha was found.

## Status

- **First recorded:** 2026-05-18 ([#266](https://github.com/jtrecenti/juscraper/issues/266))
- **Last checked:** 2026-12-10
- **Type:** Cloudflare Turnstile (interactive, asks a person to click)
- **Backend validates token:** yes
- **Decision:** not supported ([#373](https://github.com/jtrecenti/juscraper/issues/373)).
