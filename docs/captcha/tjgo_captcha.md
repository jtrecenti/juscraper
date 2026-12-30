---
title: "TJGO: Cloudflare Turnstile"
type: navegador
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
autorizada para as buscas seguintes). Uma busca sem token devolve HTTP 200 com
o formulário de busca e nenhum resultado. Até 2026-12-22 essa página era
idêntica à de uma busca que de fato não encontra nada; em 2026-12-23
(Projudi 3.214.0), ela trazia o aviso "O sistema de proteção identificou um
comportamento incomum" na variável `mensagemErro` da página, vazia na busca
sem resultados.

## Como o juscraper cobre este site

Num navegador controlado por automação, o widget do Turnstile não emite o
token sem uma pessoa, e a Cloudflare recusa o clique de uma pessoa nesse
navegador (ver "Revalidação (2026-12-10)", abaixo). O juscraper não resolve
captchas interativos (Turnstile, reCAPTCHA v2/v3, hCaptcha) e não usa
serviços pagos de anticaptcha, e por isso o raspador foi retirado em
2026-12-10.

Num Chrome comum, aberto como o `auth_govbr()` do JusBR e do PDPJ o abre, o
widget emite o token sem clique (ver "Revalidação (2026-12-22)" e "Sondagem
(2026-12-23)", abaixo). Desde 2026-12-23, o `cjsg` do TJGO usa esse caminho,
como o `cjsg` do TSE e o `cpopg` do TJMS: abre o Chrome da máquina numa janela
(`juscraper.core.token_no_navegador`), pede um token por termo, no máximo um a
cada 3 s, e baixa as páginas por `requests`. Desde 2026-12-24, o raspador
guarda o Chrome para as chamadas seguintes e só o fecha com `tjgo.close()`, na
saída do `with`, ou quando um token falha: 14 aberturas em 7 minutos deixaram o
IP sem resposta do Projudi (ver "Sondagem (2026-12-23)", abaixo). Se o
Turnstile voltar a pedir o clique de uma pessoa nesse Chrome, a coleta para com
`TokenDoCaptchaError`; sem navegador na máquina, com `NavegadorIndisponivelError`.

Um raspador que usa o cookie de uma sessão que uma pessoa autorizou no
próprio navegador foi esboçado (PR #1032) e abandonado: a biblioteca
continuaria dependendo de uma pessoa resolver o captcha antes de cada coleta, e a
sessão expira depois de um tempo desconhecido. Ver a
[issue #436](https://github.com/jtrecenti/juscraper/issues/436).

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

## Sondagem (2026-12-23): o que o raspador usa

Testado a partir de um IP residencial no Brasil, no Chrome comum da revalidação
anterior, com o Projudi 3.214.0 (de 2026-12-22).

| Tentativa | Resultado |
| --- | --- |
| POST por `requests`, numa sessão nova, sem cookie nem GET antes, com o token | resultados |
| Token só em `cf-turnstile-response` | recusado: o servidor confere só `g-recaptcha-response` |
| Token só em `g-recaptcha-response` | resultados |
| O mesmo token de novo, na mesma sessão ou em outra | recusado: uso único |
| Token usado 60 s depois de gerado | resultados |
| Página 2 do termo, sem token, na sessão que buscou com token | resultados |
| Página 2 do termo, sem token, numa sessão nova | recusada |
| Página 2 do termo A, sem token, depois de buscar o termo B na mesma sessão | recusada |
| Página 2 do termo A, sem token, depois de uma recusa na mesma sessão | recusada: a recusa desautoriza a sessão |
| Página `n` pedida direto com token, e a `n+1` sem token | resultados nas duas |
| Recusa | HTTP 200, formulário sem resultados, `mensagemErro` "O sistema de proteção identificou um comportamento incomum e bloqueou a solicitação..." |
| Busca sem resultados | HTTP 200, formulário sem resultados, `mensagemErro` vazia |
| Busca sem termo e sem filtro | HTTP 200, `mensagemErro` "É necessário informar algum filtro da pesquisa." |
| Corpo do POST em UTF-8 | o servidor lê em ISO-8859-1: "usucapião" vira "usucapiÃ£o" |
| Token novo depois de `turnstile.reset()` | 1,4 s a 4,7 s; às vezes o widget não responde ao reset, e outro reset 20 s depois dá o token |
| 55 termos seguidos, um token a cada 3 s a 4 s | 55 com resultados |
| 10 termos com 5 páginas cada, 1 s entre as páginas | 50 de 50 páginas |
| Token recusado, e outro 3 s depois | o segundo passou |
| 14 aberturas do Chrome em 7 minutos | o IP ficou sem resposta do Projudi (a conexão expira) por uns 15 minutos; de outro IP, o portal respondia |
| "divórcio", 697 resultados, 10 por página | as páginas 1, 2 e 3 trouxeram 8, 10 e 7 decisões, a 70ª, 6, e a 71ª veio vazia: as páginas vêm com menos itens que o tamanho pedido |
| 3 coletas seguidas no mesmo Chrome | 2 vezes, um token não saiu em 60 s (uma vez a janela fechou no meio); a coleta seguinte, no Chrome novo, deu 8 de 8 tokens |

Nenhuma vez o Turnstile mostrou a caixa "Confirme que é humano" nesse Chrome.

## Medição (2026-12-24): janela minimizada

Testado a partir de um IP residencial no Brasil, num Mac, no Chrome comum da
sondagem anterior, com a janela minimizada logo depois de aberta e um
`turnstile.reset()` por token, sem buscas. Cada sessão abriu um Chrome, com 3
minutos entre as sessões. "Com as flags" é o Chrome aberto também com
`--disable-backgrounding-occluded-windows`, `--disable-renderer-backgrounding` e
`--disable-background-timer-throttling`. "Timers" é quanto levam, na página,
10 esperas seguidas de 100 ms.

| Sessões | Tokens | Tempo do token (mediana) | Timers |
| --- | --- | --- | --- |
| 4 sem as flags, 8 tokens cada, 3 s entre eles | 32 de 32 | 2,4 s | 1,3 s a 2,7 s |
| 5 com as flags, 8 tokens cada, 3 s entre eles | 40 de 40 | 1,4 s | 1,0 s |
| 1 sem as flags, 30 tokens, 30 s entre eles | 30 de 30 | 2,7 s nos 20 primeiros, 5,1 s nos 10 últimos | 1,4 s a 2,8 s, e uma vez 29,8 s, perto dos 10 minutos |
| 1 com as flags, 30 tokens, 30 s entre eles | 30 de 30 | 2,6 s nos 20 primeiros, 1,5 s nos 10 últimos | 1,0 s |

Em 6 dos 132 tokens, com e sem as flags, o widget não respondeu ao reset, e o
outro reset, 20 s depois, deu o token (21 s a 23 s no total). Nenhum token
deixou de sair, e o Turnstile não mostrou a caixa "Confirme que é humano".

Minimizado, o Chrome freia os timers da página, e depois de uns 10 minutos
freia mais: os tokens da sessão longa sem as flags passaram de uns 2,5 s a
4 s a 12 s. As flags deixam os timers como os de uma
janela visível. Elas não foram adotadas: nenhuma das duas configurações perdeu
token, e o raspador espera até 60 s por um. Se uma coleta longa com a janela
minimizada voltar a esgotar essa espera, elas são o primeiro passo, e cabem em
`abrir_navegador` (`juscraper.core.navegador`).

## Inteiro teor (2026-12-24)

Testado a partir de um IP residencial no Brasil, no Chrome comum das sondagens
anteriores. O botão "Baixar Inteiro teor" faz um POST em
`ConsultaJurisprudencia?PaginaAtual=1&Id_Arquivo=<id>&g-recaptcha-response=<token>`,
e a resposta é o PDF.

| Tentativa | Resultado |
| --- | --- |
| Arquivo listado na busca, sem token, na sessão dela | PDF |
| Arquivos das páginas 1, 2 e 3 da busca, sem token, depois de baixar as três | PDF nos três |
| Arquivo de outra busca, sem token, na sessão autorizada | recusado |
| Arquivo listado, sem token, depois dessa recusa | PDF: a recusa não desautoriza a sessão |
| Sessão nova, sem token | recusado |
| Sessão nova, com token | PDF |
| Outros arquivos, sem token, depois desse, na mesma sessão | recusados: o token vale só para o arquivo |
| O mesmo arquivo de novo, sem token, na sessão que o baixou com token | PDF |
| Página 2 da busca, sem token, depois de baixar um arquivo dela | resultados |
| Id inexistente (`1`), com token | HTTP 200, página "Erro, arquivo não disponível ou bloqueado." |
| Recusa | HTTP 200, formulário com `mensagemErro` "Não foi possível confirmar a verificação de segurança. Refaça a consulta e tente baixar o arquivo novamente." |
| 8 arquivos sem token, a 1 s de pausa | 8 PDFs, de 1,2 s a 1,5 s por arquivo |
| 12 arquivos com um token cada (lotes de 8 e de 4) | 12 PDFs, de 11 s a 30 s por arquivo; o token levou de 7 s a 29 s nos 4 medidos |

Por isso `TJGOScraper.baixar_acordaos` pede cada arquivo primeiro sem token e só
gera um na recusa, no mesmo ritmo da busca (um token a cada 3 s, no máximo).

## Situação

- **Raspador disponível:** 2026-04 a 2026-12-10 (o token não era conferido
  até 2026-11-12) e desde 2026-12-23, com o token gerado num Chrome comum
- **Última verificação:** 2026-12-24
- **Tipo:** Cloudflare Turnstile (num navegador controlado por automação,
  pede o clique de uma pessoa; num Chrome comum, emite o token sem clique)
- **Backend confere o token:** sim, desde 2026-11-12
- **Decisão:** suportado com o Chrome instalado, num computador com tela; o
  `baixar_acordaos` só precisa dos dois para o arquivo que a sessão não listou.
  `TJGOScraper.cjsg` levanta `TokenDoCaptchaError` se o Chrome não der o token
  e `TurnstileRecusadoError` se o Projudi recusar 3 tokens seguidos na mesma
  página.
