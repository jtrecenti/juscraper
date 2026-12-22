---
title: "TJAP: Cloudflare Turnstile"
type: blocked
---

# Busca de jurisprudência do TJAP

A busca de jurisprudência do TJAP (Tucujuris), em
<https://tucujuris.tjap.jus.br/pages/consultar-jurisprudencia/consultar-jurisprudencia.html>,
chama uma API JSON, `POST https://tucujuris.tjap.jus.br/api/publico/consultar-jurisprudencia`.
Desde 2026-06, no mais tardar, a busca exige um token do **Cloudflare Turnstile**,
um captcha interativo, e o backend **confere o token**. O widget
(sitekey `0x4AAAAAABxUlvVnxyw9z7Xj`, carregado por
`componentes/captcha/captcha.js`) põe o token no campo `captcha`
do corpo do POST. `GET /api/publico/requer-validacao-captcha` responde
`{"status":"OK","dados":true}`: o próprio portal diz que a busca exige
o captcha.

Um POST sem token válido devolve HTTP 200 com um envelope de erro e
sem a chave `dados`:

```json
{
  "ambiente": "producao",
  "status": "ERRO",
  "mensagem": "A verificação de segurança falhou",
  "detalhe": "{função anônima} << call_user_func << ExceptionListenerWrapper.__invoke << ..."
}
```

Esse envelope é uma recusa, e não uma busca sem resultados. No começo, o
raspador o lia como busca vazia (issue #279); depois da correção, o `cjsg`
passou a levantar `TJAPSecurityCheckError` com uma explicação.

O domínio inteiro também fica atrás do desafio gerenciado da Cloudflare: o `curl`
e alguns outros clientes recebem HTTP 403 com `cf-mitigated: challenge` e a
página "Just a moment...", até para os arquivos estáticos da página. O
cliente `requests` com o User-Agent do juscraper chegou ao backend em
todos os testes abaixo.

## Por que o juscraper não cobre este site

Neste portal, o widget do Turnstile não emite o token sem uma pessoa,
nem para um navegador de verdade controlado por automação (ver "Revalidação",
abaixo). O juscraper não resolve captchas interativos (Turnstile,
reCAPTCHA v2/v3, hCaptcha), não usa serviços pagos de resolução de captcha
e não usa técnicas para esconder a automação.

O raspador do TJAP foi retirado; `jus.scraper("tjap")` levanta `ValueError`
com esta explicação e um link para esta página. Ver a
[issue #279](https://github.com/jtrecenti/juscraper/issues/279).

## Reprodução

```python
import requests

SITE = "https://tucujuris.tjap.jus.br"
FRONT = SITE + "/pages/consultar-jurisprudencia/consultar-jurisprudencia.html"

s = requests.Session()
# User-Agent do juscraper. Com o do curl, a Cloudflare responde 403 (desafio gerenciado).
s.headers.update({"User-Agent": "juscraper/0.7.0 (https://github.com/jtrecenti/juscraper)"})
headers = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Referer": FRONT,
    "tucujuris-front-url": FRONT,
}
r = s.get(SITE + "/api/publico/requer-validacao-captcha", headers=headers, timeout=60)
assert r.json()["dados"] is True  # a busca exige o captcha

payload = {"orgao": "0", "ementa": "dano moral", "votacao": "0", "tipo_jurisprudencia": None, "captcha": ""}
r = s.post(SITE + "/api/publico/consultar-jurisprudencia", json=payload, headers=headers, timeout=60)
body = r.json()
# "dano moral" tem milhares de decisões; sem o token, não vem nenhuma.
assert r.status_code == 200
assert body["status"] == "ERRO"
assert body["mensagem"] == "A verificação de segurança falhou"
assert "dados" not in body
```

## Revalidação (2026-12-10)

Testado a partir de um IP residencial no Brasil.

| Tentativa | Resultado |
| --- | --- |
| `curl` na página ou na API | HTTP 403, "Just a moment..." (`cf-mitigated: challenge`) |
| `requests` com o User-Agent do juscraper, POST sem o token (o script acima) | HTTP 200, "A verificação de segurança falhou", sem `dados` |
| `jus.scraper("tjap").cjsg("dano moral", paginas=1)`, antes da retirada | `TJAPSecurityCheckError` |
| Chromium controlado pelo Playwright, headless (sem janela), 40 s | preso na página intermediária da Cloudflare; sem token |
| Chromium controlado pelo Playwright, com janela, 40 s | a página intermediária passa; o widget mostra a caixa "Confirme que é humano" e o token fica vazio |
| Clique em "Pesquisar" nesse navegador, sem o token | "A verificação de segurança falhou" |

## Situação

- **Raspador disponível:** 2026-04 até cerca de 2026-06 (a issue #279, aberta em
  2026-06-07, relata a recusa)
- **Última verificação:** 2026-12-10
- **Tipo:** Cloudflare Turnstile (interativo, pede o clique de uma pessoa),
  com o desafio gerenciado da Cloudflare na frente do domínio
- **Backend confere o token:** sim
- **Decisão:** não suportado. `jus.scraper("tjap")` levanta `ValueError`
  com esta explicação e um link para esta página.
