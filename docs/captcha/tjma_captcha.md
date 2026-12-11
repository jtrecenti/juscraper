---
title: TJMA — Google reCAPTCHA v2 invisible
type: blocked
---

# TJMA Jurisconsult

The TJMA jurisprudence search at
<https://jurisconsult.tjma.jus.br/#/sg-jurisprudence-form> is an Angular
SPA that talks to `https://apijuris.tjma.jus.br/v1/...`. The search
endpoints (e.g. `/v1/sg/jurisprudencias/processos`) refuse every
request with

```json
{"error": "captcha_not_provided"}
```

unless a valid Google reCAPTCHA v2 invisible token is supplied in the
`tokenG` query parameter.

`/v1/util/site_infos?tipo=<hash>` returns:

```json
{"site_infos": {
    "str_public_key": "6LdM1m8cAAAAAOLISO2M2zo3-pbbImilMQfYwMmH",
    "str_hash_tipo": "cf70bdaf271e5e3c8495a92b8e57ace0",
    "int_habilitado": 1
}}
```

`int_habilitado: 1` signals that Google reCAPTCHA is the active
verification mode. The frontend also asks for a text captcha
(`/v1/util/gera_captcha`: a JWT token and a JPEG with 5 alphanumeric
characters). The 2026-04-11 diagnosis took it for an alternative; the
2026-12-10 revalidation showed that it is a first layer and that the
backend requires both. The text captcha goes in the header
`Authorization: Bearer <tokenCaptcha> <typed text>`: with the wrong text
the API answers `{"error": "incorrect_captcha"}`, and with the right text
but no valid Google token, `{"response": {"validacao": {"captcha_error":
"invalid_captcha_g"}}}` (HTTP 403).

## Why juscraper does not cover this site

Google reCAPTCHA v2 invisible shows an image challenge when it does not
trust the browser, and it shows one to a browser driven by automation
(see "Revalidation" below). juscraper does not solve interactive captchas
and does not use paid anti-captcha services. `jus.scraper("tjma")` raises
`ValueError` with this explanation and a link to this page.

## Reproduction

```python
import requests

r = requests.get(
    "https://apijuris.tjma.jus.br/v1/sg/jurisprudencias/processos",
    params={
        "chave": "dano moral",
        "sistema": "0",
        "tipoPesquisa": "1",
        "relator": "0", "revisor": "0", "camara": "0",
        "condicao": "3", "classe": "0",
        "checkForm": "1",
        "dtaInicio": "2024-01-01",
        "dtaFim": "2024-12-31",
        "inicioPagina": "1", "fimPagina": "20",
        "tokenG": "0",
        "keyId": "cf70bdaf271e5e3c8495a92b8e57ace0",
    },
    headers={
        "User-Agent": "Mozilla/5.0",
        "Origin": "https://jurisconsult.tjma.jus.br",
        "Referer": "https://jurisconsult.tjma.jus.br/",
    },
    timeout=30,
)
assert r.json() == {"error": "captcha_not_provided"}
```

## Revalidation (2026-12-10)

Tested from a residential IP in Brazil.

| Attempt | Result |
| --- | --- |
| Search without any token (the reproduction above, and only `txtTermos=dano`) | HTTP 400, `{"error": "captcha_not_provided"}` |
| Text captcha with the wrong text | HTTP 400, `{"error": "incorrect_captcha"}` |
| Text captcha with the right text, `tokenG` empty or fake | HTTP 403, `invalid_captcha_g` |
| Chromium driven by Playwright, headless and with a window, 40 s | no token in `g-recaptcha-response` |
| `grecaptcha.execute()`, the call the CONSULTAR button makes | image challenge ("Selecione todos os quadrados com..."), no token in 40 s |

The site code also ships a Cloudflare Turnstile component (sitekey
`0x4AAAAAACrrGI-p0Npl1vr2`, `/v1/util/turnstile/check_habilitado` answers
`{"habilitado": 1}`), not used by the jurisprudence page yet.

## Status

- **First checked:** 2026-04-11
- **Last checked:** 2026-12-10
- **Type:** text captcha plus Google reCAPTCHA v2 invisible (image challenge)
- **Backend validates token:** yes, both
- **Decision:** not supported ([#375](https://github.com/jtrecenti/juscraper/issues/375)).
