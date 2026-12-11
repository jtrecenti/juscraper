---
title: TJAP — Cloudflare Turnstile
type: blocked
---

# TJAP Jurisprudence Search

The TJAP jurisprudence search (Tucujuris) at
<https://tucujuris.tjap.jus.br/pages/consultar-jurisprudencia/consultar-jurisprudencia.html>
calls a JSON API, `POST https://tucujuris.tjap.jus.br/api/publico/consultar-jurisprudencia`.
Since 2026-06 at the latest, the search requires a **Cloudflare Turnstile** token,
an interactive captcha, and the backend **validates it**. The widget
(sitekey `0x4AAAAAABxUlvVnxyw9z7Xj`, loaded by
`componentes/captcha/captcha.js`) puts the token in the `captcha` field
of the POST body. `GET /api/publico/requer-validacao-captcha` answers
`{"status":"OK","dados":true}`: the portal itself says the search needs
the captcha.

A POST without a valid token returns HTTP 200 with an error envelope and
no `dados` key:

```json
{
  "ambiente": "producao",
  "status": "ERRO",
  "mensagem": "A verificação de segurança falhou",
  "detalhe": "{função anônima} << call_user_func << ExceptionListenerWrapper.__invoke << ..."
}
```

This envelope is a refusal, not a search without results. At first the
scraper read it as an empty search (issue #279); after the fix, `cjsg`
raised `TJAPSecurityCheckError` with an explanation.

The whole domain also sits behind the Cloudflare managed challenge: `curl`
and some other clients get HTTP 403 with `cf-mitigated: challenge` and the
"Just a moment..." page, even for the static files of the page. The
`requests` client with juscraper's User-Agent reached the backend in
every test below.

## Why juscraper does not cover this site

The Turnstile widget on this portal does not issue the token without a
person, even to a real browser driven by automation (see "Revalidation"
below). juscraper does not solve interactive captchas (Turnstile,
reCAPTCHA v2/v3, hCaptcha), does not use paid captcha-solving services
and does not use techniques to hide automation.

The TJAP scraper was removed; `jus.scraper("tjap")` raises `ValueError`
with this explanation and a link to this page. See
[issue #279](https://github.com/jtrecenti/juscraper/issues/279).

## Reproduction

```python
import requests

SITE = "https://tucujuris.tjap.jus.br"
FRONT = SITE + "/pages/consultar-jurisprudencia/consultar-jurisprudencia.html"

s = requests.Session()
# juscraper's User-Agent. With curl's, Cloudflare answers 403 (managed challenge).
s.headers.update({"User-Agent": "juscraper/0.7.0 (https://github.com/jtrecenti/juscraper)"})
headers = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Referer": FRONT,
    "tucujuris-front-url": FRONT,
}
r = s.get(SITE + "/api/publico/requer-validacao-captcha", headers=headers, timeout=60)
assert r.json()["dados"] is True  # the search requires the captcha

payload = {"orgao": "0", "ementa": "dano moral", "votacao": "0", "tipo_jurisprudencia": None, "captcha": ""}
r = s.post(SITE + "/api/publico/consultar-jurisprudencia", json=payload, headers=headers, timeout=60)
body = r.json()
# "dano moral" has thousands of decisions; without the token there are none.
assert r.status_code == 200
assert body["status"] == "ERRO"
assert body["mensagem"] == "A verificação de segurança falhou"
assert "dados" not in body
```

## Revalidation (2026-12-10)

Tested from a residential IP in Brazil.

| Attempt | Result |
| --- | --- |
| `curl` on the page or the API | HTTP 403, "Just a moment..." (`cf-mitigated: challenge`) |
| `requests` with juscraper's User-Agent, POST without the token (the script above) | HTTP 200, "A verificação de segurança falhou", no `dados` |
| `jus.scraper("tjap").cjsg("dano moral", paginas=1)`, before the removal | `TJAPSecurityCheckError` |
| Chromium driven by Playwright, headless, 40 s | stuck on the Cloudflare interstitial page; no token |
| Chromium driven by Playwright, with a window, 40 s | the interstitial page passes; the widget shows the "Confirme que é humano" checkbox and the token stays empty |
| Click on "Pesquisar" in that browser without the token | "A verificação de segurança falhou" |

## Status

- **Scraper available:** 2026-04 to about 2026-06 (issue #279, opened on
  2026-06-07, reports the refusal)
- **Last checked:** 2026-12-10
- **Type:** Cloudflare Turnstile (interactive, asks a person to click),
  with the Cloudflare managed challenge in front of the domain
- **Backend validates token:** yes
- **Decision:** not supported. `jus.scraper("tjap")` raises `ValueError`
  with this explanation and a link to this page.
