---
title: "TJMA: Google reCAPTCHA v2 invisível"
type: blocked
---

# Jurisconsult do TJMA

A busca de jurisprudência do TJMA, em
<https://jurisconsult.tjma.jus.br/#/sg-jurisprudence-form>, é uma SPA
(aplicação de página única) em Angular que conversa com `https://apijuris.tjma.jus.br/v1/...`. Os
endpoints de busca (por exemplo, `/v1/sg/jurisprudencias/processos`) recusam todo
pedido com

```json
{"error": "captcha_not_provided"}
```

a menos que um token válido do Google reCAPTCHA v2 invisível venha no
parâmetro de consulta `tokenG`.

`/v1/util/site_infos?tipo=<hash>` devolve:

```json
{"site_infos": {
    "str_public_key": "6LdM1m8cAAAAAOLISO2M2zo3-pbbImilMQfYwMmH",
    "str_hash_tipo": "cf70bdaf271e5e3c8495a92b8e57ace0",
    "int_habilitado": 1
}}
```

`int_habilitado: 1` indica que o Google reCAPTCHA é o modo de verificação
ativo. O frontend também pede um captcha de texto
(`/v1/util/gera_captcha`: um token JWT e um JPEG com 5 caracteres
alfanuméricos). O diagnóstico de 2026-04-11 o tomou por uma alternativa; a
revalidação de 2026-12-10 mostrou que ele é uma primeira camada e que o
backend exige os dois. O captcha de texto vai no cabeçalho
`Authorization: Bearer <tokenCaptcha> <texto digitado>`: com o texto errado,
a API responde `{"error": "incorrect_captcha"}`, e com o texto certo
mas sem token válido do Google, `{"response": {"validacao": {"captcha_error":
"invalid_captcha_g"}}}` (HTTP 403).

## Por que o juscraper não cobre este site

O Google reCAPTCHA v2 invisível mostra um desafio de imagens quando não
confia no navegador, e mostra um a um navegador controlado por automação
(ver "Revalidação", abaixo). O juscraper não resolve captchas interativos
e não usa serviços pagos de anticaptcha. `jus.scraper("tjma")` levanta
`ValueError` com esta explicação e um link para esta página.

## Reprodução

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

## Revalidação (2026-12-10)

Testado a partir de um IP residencial no Brasil.

| Tentativa | Resultado |
| --- | --- |
| Busca sem nenhum token (a reprodução acima, e só `txtTermos=dano`) | HTTP 400, `{"error": "captcha_not_provided"}` |
| Captcha de texto com o texto errado | HTTP 400, `{"error": "incorrect_captcha"}` |
| Captcha de texto com o texto certo, `tokenG` vazio ou falso | HTTP 403, `invalid_captcha_g` |
| Chromium controlado pelo Playwright, headless (sem janela) e com janela, 40 s | sem token em `g-recaptcha-response` |
| `grecaptcha.execute()`, a chamada que o botão CONSULTAR faz | desafio de imagens ("Selecione todos os quadrados com..."), sem token em 40 s |

O código do site também traz um componente do Cloudflare Turnstile (sitekey
`0x4AAAAAACrrGI-p0Npl1vr2`; `/v1/util/turnstile/check_habilitado` responde
`{"habilitado": 1}`), que a página de jurisprudência ainda não usa.

## Situação

- **Primeira verificação:** 2026-04-11
- **Última verificação:** 2026-12-10
- **Tipo:** captcha de texto mais Google reCAPTCHA v2 invisível (desafio de imagens)
- **Backend confere o token:** sim, os dois
- **Decisão:** não suportado ([#375](https://github.com/jtrecenti/juscraper/issues/375)).
