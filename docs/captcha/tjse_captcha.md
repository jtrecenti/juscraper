---
title: "TJSE: Cloudflare Turnstile"
type: blocked
---

# Busca de jurisprudência do TJSE

A busca de jurisprudência do TJSE, em
<https://www.tjse.jus.br/Dgorg/paginas/jurisprudencia/consultarJurisprudencia.tjse>,
usa o **Cloudflare Turnstile**, um captcha interativo, e o backend
**confere o token**. O widget (sitekey
`0x4AAAAAABm4wVSbc9uzC01E`) grava o token no campo escondido
`turnstile-hidden` do formulário `frmPrincipal`. Um POST sem token
válido devolve uma página HTTP 200 com a mensagem de erro:

```
<span class="ui-messages-error-summary">Captcha inválido</span>
```

Essa página é uma recusa, e não uma busca sem resultados.

## Por que o juscraper não consegue automatizar este site

O Cloudflare Turnstile é um captcha interativo: para emitir o token, ele
se apoia na impressão digital do navegador (o conjunto de características
que o identifica), na execução de JavaScript e nos desafios da Cloudflare.
Neste portal, ele não emite o token em silêncio, nem para um navegador de
verdade controlado por automação (ver "Revalidação", abaixo): mostra a caixa
"Confirme que é humano" e espera o clique de uma pessoa. O projeto juscraper
só suporta:

1. Sites cujo captcha é decorativo (o backend não confere o
   token). O TJRJ está nesse grupo; o TJGO esteve até começar a conferir
   o token do Turnstile em 2026-11-12, e seu raspador foi retirado
   ([`tjgo_captcha.md`](tjgo_captcha.md)).
2. Sites com captchas de imagem com texto que o
   [`txtcaptcha`](https://github.com/jtrecenti/txtcaptcha) consegue ler.
3. Desafios que um navegador resolve sem uma pessoa, como o desafio do
   AWS WAF do STF e do TJPE (extra `waf`).

Captchas interativos como Turnstile, reCAPTCHA v2/v3 e hCaptcha
ficam fora do escopo. O projeto não usa serviços pagos de anticaptcha.

## Reprodução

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
assert "Captcha inv" in r2.text  # conferência no servidor
```

## Revalidação (2026-12-10)

Testado a partir de um IP residencial no Brasil. O portal responde direto
(`Server: Apache`), sem página intermediária da Cloudflare; o widget do
Turnstile fica embutido no formulário de busca.

| Tentativa | Resultado |
| --- | --- |
| POST com `turnstile-hidden` vazio | HTTP 200, "Captcha inválido" |
| POST sem o campo `turnstile-hidden` | HTTP 200, "Captcha inválido" |
| POST com um token falso em `turnstile-hidden` | HTTP 200, "Captcha inválido" |
| POST com o botão "Pesquisar na ementa + voto" (`btPesquisarVoto`) | HTTP 200, "Captcha inválido" |
| Pedido AJAX do PrimeFaces (`javax.faces.partial.ajax=true`) | resposta parcial HTTP 200, "Captcha inválido" |
| GET de `resultadoJurisprudencia.tjse` depois da busca recusada | HTTP 302 de volta ao formulário de busca |
| Google Chrome controlado pelo Playwright, headless (sem janela), 40 s | sem token; aparece a caixa "Confirme que é humano" |
| Google Chrome controlado pelo Playwright, com janela, 40 s | sem token; aparece a mesma caixa |

O diagnóstico de 2026-04-11 dava ao campo o nome `cf-turnstile-response`; o
formulário agora usa `turnstile-hidden`, preenchido pela função de retorno do widget. A
conferência não mudou. Não foi encontrado nenhum outro caminho público de busca no
site do TJSE.

## Revalidação (2026-12-22): Chrome comum

Testado a partir de um IP residencial no Brasil, num Google Chrome aberto como
processo comum (com janela, perfil temporário e
`--disable-blink-features=AutomationControlled`, como o `abrir_navegador` do
`auth_govbr()`). Numa rodada, o Playwright se ligou ao Chrome pelo protocolo de
depuração (CDP) logo na abertura; na outra, só 75 s depois, quando a pessoa já
tinha clicado.

| Tentativa | Resultado |
| --- | --- |
| Abrir o formulário e esperar 30 s | aparece a caixa "Confirme que é humano"; sem token |
| Uma pessoa clica, com o Playwright ligado desde a abertura | a Cloudflare recusa ("Falha na verificação") |
| Uma pessoa clica, com o Playwright ligado só depois | "Sucesso!"; token no campo `cf-turnstile-response` |
| POST por `requests`, numa sessão nova, com esse token em `turnstile-hidden` | página de resultados (`resultadoLayoutJurisprudencia.tjse`) |
| O mesmo token de novo, em outra sessão | "Captcha inválido" |

O clique de uma pessoa recebe o token quando nenhum programa está ligado ao
Chrome durante a verificação, mas cada busca pede um token novo e, portanto,
um clique novo.

## Situação

- **Primeira verificação:** 2026-04-11
- **Última verificação:** 2026-12-22
- **Tipo:** Cloudflare Turnstile (interativo, pede o clique de uma pessoa)
- **Backend confere o token:** sim
- **Decisão:** não suportado. `jus.scraper("tjse")` levanta `ValueError`
  com esta explicação e um link para esta página.
