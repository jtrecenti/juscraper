---
title: "TRF2: Cloudflare Turnstile"
type: blocked
---

# Consulta pública de processos do eproc do TRF2

A consulta pública de processos do eproc do TRF2, para o segundo grau e para
o primeiro grau das duas seções judiciárias, usa o **Cloudflare
Turnstile**, um captcha interativo, e o backend **confere o
token**:

| Grau | Formulário |
| --- | --- |
| 2º (TRF2) | <https://eproc-consulta.trf2.jus.br/eproc/externo_controlador.php?acao=processo_consulta_publica> |
| 1º (JFRJ) | <https://eproc-consulta.jfrj.jus.br/eproc/externo_controlador.php?acao=processo_consulta_publica> |
| 1º (JFES) | <https://eproc-consulta.jfes.jus.br/eproc/externo_controlador.php?acao=processo_consulta_publica> |

`eproc.trf2.jus.br`, `eproc.jfrj.jus.br` e `eproc.jfes.jus.br` redirecionam
para esses endereços. Os três formulários trazem o widget embutido (sitekey
`0x4AAAAAABgp8GRc7hqQ66pE`) na página; não há página intermediária da
Cloudflare. Os nomes dos campos do formulário mudam a cada sessão. Uma
busca sem token válido, ou com um token falso, devolve HTTP 200 com
o formulário e a mensagem "Código da imagem (captcha) incorreto.".

## Por que o juscraper não cobre esta consulta

O widget não emite o token sem uma pessoa, nem para um navegador
controlado por automação (ver "Revalidação", abaixo). O juscraper não resolve
captchas interativos (desafios Turnstile, reCAPTCHA v2/v3, hCaptcha)
e não usa serviços pagos de anticaptcha. O `cpopg` e o `cposg` do
TRF2 levantam `NotImplementedError` com esta explicação e um link para esta página.

O captcha é só da consulta de processos. A pesquisa de jurisprudência do TRF2
fica noutro endereço e não o pede (26/12/2026): o `cjsg` e o `baixar_acordaos` do juscraper funcionam.

## Reprodução

```python
import re

import requests

HOST = "https://eproc-consulta.trf2.jus.br/eproc/"
s = requests.Session()
s.headers["User-Agent"] = "Mozilla/5.0"
form = s.get(HOST + "externo_controlador.php?acao=processo_consulta_publica", timeout=60).text
assert "challenges.cloudflare.com/turnstile" in form
action = re.search(r'<form id="frmProcessoLista"[^>]*action="([^"]+)"', form).group(1).replace("&amp;", "&")
# O nome do campo do número do processo muda a cada sessão.
campo = re.search(r'name="(txtNum[0-9a-f]+)"', form).group(1)
data = {campo: "50000011220244020000", "sbmNovo": "Consultar", "hdnInfraTipoPagina": "1",
        "hdnInfraSelecoes": "Infra", "hdnInfraCaptcha": "1", "cf-turnstile-response": "fake"}
r = s.post(HOST + action, data=data, timeout=60)
assert "(captcha) incorreto" in r.text
```

## Revalidação (2026-12-10)

Testado a partir de um IP residencial no Brasil, nos três endereços.

| Tentativa | Resultado |
| --- | --- |
| POST com um número de processo, sem o token | HTTP 200, "Código da imagem (captcha) incorreto." |
| POST com um `cf-turnstile-response` falso e `hdnInfraCaptcha=1` | HTTP 200, a mesma mensagem |
| Chromium controlado pelo Playwright, headless (sem janela) e com janela, 40 s, sem clique | sem token; aparece a caixa "Confirme que é humano" |
| "Consulta de Documento por Chave" (`processo_consulta_publica_chave`) | o mesmo widget do Turnstile, e exige a chave do documento |

Não foi encontrado nenhum outro caminho público sem o captcha.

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
| POST por `requests`, numa sessão nova, com esse token | a consulta passa, sem "Código da imagem (captcha) incorreto." |
| O mesmo token de novo, em outra sessão | "Código da imagem (captcha) incorreto." |
| `turnstile.reset()`, já com o Playwright ligado, sem clique | sem token em 40 s |

O clique de uma pessoa recebe o token quando nenhum programa está ligado ao
Chrome durante a verificação, mas cada busca pede um token novo e, portanto,
um clique novo.

## Situação

- **Primeiro registro:** 2026-05-18 ([#266](https://github.com/jtrecenti/juscraper/issues/266))
- **Última verificação:** 2026-12-22
- **Tipo:** Cloudflare Turnstile (interativo, pede o clique de uma pessoa)
- **Backend confere o token:** sim
- **Decisão:** não suportado ([#373](https://github.com/jtrecenti/juscraper/issues/373)).
