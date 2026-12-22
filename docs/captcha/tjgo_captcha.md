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

Um POST com token válido traz os resultados do termo buscado, e as páginas
seguintes desse termo (`PosicaoPaginaAtual`) vêm sem token novo. Um termo novo
pede um token novo (medição de 2026-12-22; em 2026-11-15, a sessão ficava
autorizada para as buscas seguintes). Uma busca sem token
devolve HTTP 200 com o formulário de busca e nenhum resultado. Essa página é
idêntica à de uma busca que de fato não encontra nada, então não dá para
distinguir a recusa de um resultado vazio.

## Por que o juscraper não cobre este site

Num navegador controlado por automação, o widget do Turnstile não emite o
token sem uma pessoa, e a Cloudflare recusa o clique de uma pessoa nesse
navegador (ver "Revalidação (2026-12-10)", abaixo). O juscraper não resolve
captchas interativos (Turnstile, reCAPTCHA v2/v3, hCaptcha) e não usa
serviços pagos de anticaptcha.

Num Chrome comum, aberto como o `auth_govbr()` do JusBR e do PDPJ o abre, o
widget emite o token sem clique (ver "Revalidação (2026-12-22)", abaixo). O
raspador ainda não usa esse caminho.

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

## Revalidação (2026-12-22): Chrome comum

Testado a partir de um IP residencial no Brasil, num Google Chrome aberto como
processo comum (com janela, perfil temporário e
`--disable-blink-features=AutomationControlled`, como o `abrir_navegador` do
`auth_govbr()`), com o Playwright ligado a ele só pelo protocolo de depuração
(CDP).

| Tentativa | Resultado |
| --- | --- |
| Abrir o formulário e esperar | token em uns 2 s, sem a caixa "Confirme que é humano" |
| `turnstile.reset()` | token novo em 2,6 s, sem clique |
| POST por `requests`, numa sessão nova, com o token em `cf-turnstile-response` e `g-recaptcha-response` | resultados ("dano moral": 37.439) |
| Páginas seguintes do mesmo termo (`PosicaoPaginaAtual`), sem token | resultados; `qtdeItensPagina=50` também funciona |
| Termo novo na mesma sessão, sem token | formulário sem resultados: cada termo pede um token |
| 10 termos seguidos, cada um com um token novo | 10 com resultados, em 32 s |

## Situação

- **Raspador disponível:** 2026-04 a 2026-12 (o token não era conferido
  até 2026-11-12)
- **Última verificação:** 2026-12-22
- **Tipo:** Cloudflare Turnstile (num navegador controlado por automação,
  pede o clique de uma pessoa; num Chrome comum, emite o token sem clique)
- **Backend confere o token:** sim, desde 2026-11-12
- **Decisão:** não suportado. `jus.scraper("tjgo")` levanta `ValueError`
  com esta explicação e um link para esta página.
