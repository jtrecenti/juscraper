---
title: "TRF4: Cloudflare Turnstile"
type: blocked
---

# Consulta pública de processos do TRF4

A consulta pública de processos do eproc do TRF4
(`eproc.trf4.jus.br/eproc2trf4/...?acao=processo_consulta_publica` e
os equivalentes `eproc.jf{pr,rs,sc}.jus.br/eprocV2/...`) responde "A
consulta pública está desativada." e aponta para a consulta unificada do
portal do TRF4, para os dois graus:
<https://consulta.trf4.jus.br/trf4/controlador.php?acao=consulta_processual_pesquisa>
(também acessível em `www2.trf4.jus.br`). `selOrigem` escolhe `TRF` para o
segundo grau ou `RS`, `SC`, `PR` para o primeiro grau; `selForma`
escolhe a busca por número, nome da parte, CPF/CNPJ, OAB e outras.

O formulário em si não tem captcha. Enviá-lo devolve uma página intermediária
(`frmValidaPesquisa`) com o **Cloudflare Turnstile** (sitekey
`0x4AAAAAAAz9OO6niUx_NsLp`, a mesma para todas as origens), e o backend
**confere o token**: um token falso devolve "Captcha inválido.", e a falta de
token devolve a mesma página intermediária.

## Por que o juscraper não cobre esta consulta

O widget não emite o token sem uma pessoa, nem para um navegador
controlado por automação (ver "Revalidação", abaixo). O juscraper não resolve
captchas interativos (desafios Turnstile, reCAPTCHA v2/v3, hCaptcha)
e não usa serviços pagos de anticaptcha. O `cpopg` e o `cposg` do
TRF4 levantam `NotImplementedError` com esta explicação e um link para esta página.

O captcha é só da consulta de processos. A pesquisa de jurisprudência do TRF4
fica noutro endereço e não o pede (26/12/2026): o `cjsg`, o `cjpg` e o `baixar_acordaos` do juscraper funcionam.

## Reprodução

```python
import requests

URL = "https://consulta.trf4.jus.br/trf4/controlador.php"
s = requests.Session()
s.headers["User-Agent"] = "Mozilla/5.0"
busca = {"selForma": "NU", "txtValor": "50000011220244040000", "selOrigem": "TRF"}
r = s.get(URL, params={"acao": "consulta_processual_valida_pesquisa", **busca}, timeout=60)
# A busca responde com uma página intermediária que traz o widget do Turnstile.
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

## Revalidação (2026-12-10)

Testado a partir de um IP residencial no Brasil.

| Tentativa | Resultado |
| --- | --- |
| Consulta pública do eproc (`processo_consulta_publica`), 2º grau e JFPR/JFRS/JFSC | HTTP 200, "A consulta pública está desativada." |
| Consulta unificada por número ou nome da parte, origens TRF, RS, SC e PR | página intermediária com o widget do Turnstile |
| POST com `hdnInfraCaptcha=0` e sem token | a mesma página intermediária, sem mensagem |
| POST com um `cf-turnstile-response` falso | "Captcha inválido." |
| Chromium controlado pelo Playwright, headless (sem janela) e com janela, 40 s, sem clique | sem token; aparece a caixa "Confirme que é humano" |
| "Consulta por Chave" do eproc | Turnstile com outra sitekey (`0x4AAAAAAA6KrFAAxVGyBERg`) |

Não foi encontrada nenhuma API JSON pública.

## Tentativa de revalidação (2026-12-22)

A consulta unificada (`consulta.trf4.jus.br` e `www2.trf4.jus.br`, inclusive a
página intermediária `consulta_processual_valida_pesquisa`) respondia HTTP 500
a todo pedido, no navegador e por `requests`, e o teste no Chrome comum não
pôde ser feito. A consulta pública do eproc continuava desativada.

## Situação

- **Primeiro registro:** 2026-05-18 ([#266](https://github.com/jtrecenti/juscraper/issues/266))
- **Última verificação:** 2026-12-10
- **Tipo:** Cloudflare Turnstile (interativo, pede o clique de uma pessoa)
- **Backend confere o token:** sim
- **Decisão:** não suportado ([#374](https://github.com/jtrecenti/juscraper/issues/374)).
