---
title: "TJGO: Cloudflare Turnstile"
type: blocked
---

# Busca de jurisprudência do TJGO

A busca de jurisprudência do TJGO (Projudi), em
<https://projudi.tjgo.jus.br/ConsultaJurisprudencia>, usa o **Cloudflare
Turnstile**, um captcha interativo. Desde 2026-11-12 (Projudi 3.194.1),
o backend **confere o token**. O widget (sitekey
`0x4AAAAAABeYdOewv6AT0dzB`, desenhado com `render=explicit`) grava o
token no campo escondido `g-recaptcha-response` do formulário de busca.

O primeiro POST com token válido autoriza a sessão HTTP
(cookies `JSESSIONID` e `WIDPROP`); as buscas seguintes nessa sessão funcionam
sem o token. Uma busca numa sessão que nunca recebeu token
devolve HTTP 200 com o formulário de busca e nenhum resultado. Essa página é
idêntica à de uma busca que de fato não encontra nada, então não dá para
distinguir a recusa de um resultado vazio.

## Por que o juscraper não cobre este site

Neste portal, o widget do Turnstile não emite o token sem uma pessoa,
nem para um navegador de verdade controlado por automação, e a Cloudflare
recusa o clique de uma pessoa nesse navegador (ver "Revalidação",
abaixo). O juscraper não resolve captchas interativos (Turnstile,
reCAPTCHA v2/v3, hCaptcha) e não usa serviços pagos de anticaptcha.

Um raspador que usa o cookie de uma sessão que uma pessoa autorizou no
próprio navegador foi esboçado (PR #1032) e abandonado: a biblioteca
continuaria dependendo de uma pessoa resolver o captcha antes de cada coleta, e a
sessão expira depois de um tempo desconhecido. O raspador do TJGO foi retirado;
`jus.scraper("tjgo")` levanta `ValueError` com esta explicação e um link
para esta página. Ver a [issue #436](https://github.com/jtrecenti/juscraper/issues/436).

## Reprodução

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
# "dano moral" tem milhares de decisões; sem o token, não vem nenhuma.
assert not re.search(r'<div class="search-result[" ]', r.text)
```

## Revalidação (2026-12-10)

Testado a partir de um IP residencial no Brasil.

| Tentativa | Resultado |
| --- | --- |
| POST sem o token | HTTP 200, formulário de busca sem resultados |
| POST com um token resolvido por uma pessoa num navegador comum (2026-11-15) | resultados; a sessão continua autorizada para as buscas seguintes, sem o token |
| O mesmo token em outra sessão (2026-11-15) | sem resultados: o token é de uso único |
| Chromium controlado pelo Playwright, headless (new e shell), 40 s | sem token; aparece a caixa "Confirme que é humano" |
| Chromium controlado pelo Playwright, com janela, 40 s | sem token; aparece a mesma caixa |
| Google Chrome controlado pelo Playwright, headless e com janela, 40 s | sem token; aparece a mesma caixa |
| Uma pessoa clica na caixa no Chromium ou no Chrome controlado pelo Playwright | a Cloudflare recusa ("Essa verificação pode falhar...") |
| GET do formulário com um `JSESSIONID` desconhecido | o portal abre uma sessão nova (`Set-Cookie: JSESSIONID=...`) |

## Situação

- **Raspador disponível:** 2026-04 a 2026-12 (o token não era conferido
  até 2026-11-12)
- **Última verificação:** 2026-12-10
- **Tipo:** Cloudflare Turnstile (interativo, pede o clique de uma pessoa)
- **Backend confere o token:** sim, desde 2026-11-12
- **Decisão:** não suportado. `jus.scraper("tjgo")` levanta `ValueError`
  com esta explicação e um link para esta página.
