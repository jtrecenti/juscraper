# Instalação e acesso

Para a maioria dos tribunais, basta instalar o pacote com `pip install juscraper`
(ou `uv add juscraper`, se você usa o gerenciador de projetos uv). Esta página
explica onde rodar o juscraper, o que alguns tribunais pedem além disso (os
extras opcionais e o login no gov.br do JusBR e do PDPJ) e quais portais
bloqueiam o acesso automatizado.

## Onde rodar

Rode o juscraper numa conexão residencial no Brasil, como a internet de casa.
Vários tribunais bloqueiam ou limitam pedidos que vêm de endereços IP de
datacenter (computadores alugados de empresas de hospedagem) e de endereços fora
do Brasil. Isso inclui servidores de nuvem, o Google Colab, os serviços que
rodam testes automáticos (a chamada integração contínua, ou CI, como o GitHub
Actions) e VPNs com saída no exterior. Nesses lugares, o mesmo pedido que
funciona em casa pode:

- receber uma página de bloqueio entregue como se fosse uma resposta normal. O
  raspador reconhece essa página e levanta o erro `BotChallengeBlockedError`.
  Nos métodos em lote (que baixam vários itens numa chamada só), a linha sai com
  `motivo_falha="bloqueio_anti_bot"`, como no caso do STM, mais abaixo;
- receber um CAPTCHA (o teste do tipo “prove que você não é um robô”) ou uma
  recusa que a conexão residencial não recebe;
- ficar parado até o tempo limite do pedido se esgotar.

Uma falha num desses ambientes não quer dizer, sozinha, que o portal mudou ou
que o juscraper quebrou. Antes de relatar o problema, repita a chamada numa
conexão residencial no Brasil.

## Extras opcionais

Alguns portais só respondem a um navegador de verdade, a um programa que se
apresenta na conexão segura (o *handshake* TLS) do mesmo jeito que um navegador,
ou a quem resolve um CAPTCHA de imagem. Os pacotes que fazem isso são grandes,
por isso não vêm na instalação padrão. Eles são *extras*: partes opcionais do
juscraper que você instala só quando precisa.

```bash
pip install 'juscraper[tls]'     # ou: uv add 'juscraper[tls]'
pip install 'juscraper[navegador,captcha]'
```

| Extra       | O que instala   | Quem precisa                                                                                                                                                                                                                                                                                                                            |
|-------------|-----------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `navegador` | Playwright      | STF (todos os métodos, a menos que o raspador receba um `waf_token`) e `cpopg` do TJPE (só quando o portal mostra o desafio do AWS WAF, o filtro de acesso da Amazon). Depois de instalar, rode `playwright install chromium`. Também o `auth_govbr()` do JusBR e do PDPJ (ver abaixo), que usa o navegador já instalado no computador. |
| `tls`       | curl_cffi       | `cpopg` e `cposg` do TRF3 e `cposg` do TRF1. O `cjsg` do TRF3 usa o extra quando ele está instalado; sem ele, os pedidos podem esgotar o tempo limite.                                                                                                                                                                                  |
| `captcha`   | txtcaptcha      | `cjsg` e `cposg` do TJMG (quando o portal pede o CAPTCHA numérico) e `cpopg` do TRF6. Ainda não instala no Python 3.15, porque o txtcaptcha depende do PyTorch.                                                                                                                                                                         |

Quando um método precisa de um extra que não está instalado, ele levanta
`ExtraAusenteError` (uma subclasse de `ImportError`) com o nome do extra que
falta instalar. A versão 0.7.0 trocou o nome de alguns extras; veja o
[guia de migração](api-conventions.html.md#extras-opcionais-renomeados-na-0-7-0).

## Login no JusBR e no PDPJ

O JusBR e o PDPJ usam a mesma chave de acesso: um *token* JWT (uma credencial
temporária, em forma de texto longo) emitido pelo login único do PJe. Com o
extra `navegador`, `auth_govbr()` abre o Google Chrome, o Chromium ou o
Microsoft Edge instalado no computador, com um perfil temporário, no portal de
serviços do PDPJ. Você entra com a sua conta gov.br, o token é capturado e a
janela fecha sozinha:

```bash
pip install 'juscraper[navegador]'
```

```python
import juscraper as jus

jusbr = jus.scraper("jusbr")
jusbr.auth_govbr()
```

Se nenhum navegador for encontrado, informe o caminho do programa em
`auth_govbr(navegador=...)`. O token fica guardado em
`~/.config/juscraper/pdpj_token.json` (ou em `$XDG_CONFIG_HOME/juscraper/`),
num arquivo que só o seu usuário pode ler. Depois disso, novas instâncias do
JusBR e do PDPJ carregam o token sem pedir outro login. Quando o portal fornece
um token de renovação (*refresh token*), o token de acesso é renovado
automaticamente antes de expirar.

O login precisa de um navegador com janela, então não funciona no Google Colab
nem em CI. Nesses ambientes, passe o token para `auth(token)` ou defina a
variável de ambiente `PDPJ_JWT` (o JusBR aceita também `JUSBR_JWT`).

## Portais bloqueados

Os portais abaixo bloqueiam o raspador inteiro ou um dos seus métodos. Cada
item informa a resposta do portal, a exceção (o erro) que o juscraper levanta e
a data da verificação. Os bloqueios entregues como resposta de sucesso, que
parecem uma busca sem resultados, estão explicados para quem não programa em
[O que os sistemas dos tribunais fazem sem avisar](condutas-dos-sistemas.html.md#bloqueio-captcha-e-erro-com-cara-de-nenhum-resultado).

Muitos desses portais usam o [Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/),
um tipo de CAPTCHA. Nesses portais, ele mostra a caixa “Confirme que é humano”
e espera o clique de uma pessoa; só depois gera o token (um código de
liberação) que o servidor do tribunal confere antes de fazer a busca. O
juscraper não resolve CAPTCHAs interativos (os que pedem a ação de uma pessoa)
nem usa serviços pagos que resolvem CAPTCHAs.

### TJAP

A [busca de jurisprudência do TJAP](https://tucujuris.tjap.jus.br/pages/consultar-jurisprudencia/consultar-jurisprudencia.html)
(plataforma Tucujuris) exige um token do
[Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/),
conferido pelo servidor. Sem ele, a API responde a toda busca com
`"A verificação de segurança falhou"` (HTTP 200, o código de sucesso). O desafio
pede o clique de uma pessoa (“Confirme que é humano”), e um navegador controlado
por programa também não recebeu o token (verificado de novo em 10 de dezembro
de 2026). O juscraper não resolve CAPTCHAs interativos nem usa serviços pagos
de resolução de CAPTCHA, por isso o raspador do TJAP foi retirado:
`jus.scraper("tjap")` levanta `ValueError` com esta explicação. O diagnóstico
completo, com um script que reproduz o problema, está em
[`docs/captcha/tjap_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjap_captcha.md);
veja também a [issue #279](https://github.com/jtrecenti/juscraper/issues/279).

### TJGO

Desde 12 de novembro de 2026 (Projudi 3.194.1), a
[busca de jurisprudência do TJGO](https://projudi.tjgo.jus.br/ConsultaJurisprudencia)
só traz resultados numa sessão que passou por um desafio do
[Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/),
conferido pelo servidor. Sem isso, o portal responde a toda busca com uma
página vazia (HTTP 200), idêntica à de uma busca que de fato não encontrou
nada. O desafio pede o clique de uma pessoa, e a Cloudflare recusa o clique
feito num navegador controlado por programa (verificado de novo em 10 de
dezembro de 2026). O juscraper não resolve CAPTCHAs interativos nem usa
serviços pagos de resolução de CAPTCHA, por isso o raspador do TJGO foi
retirado: `jus.scraper("tjgo")` levanta `ValueError` com esta explicação. O
diagnóstico completo está em
[`docs/captcha/tjgo_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjgo_captcha.md);
veja também a [issue #436](https://github.com/jtrecenti/juscraper/issues/436).

### TSE

A busca do [portal de jurisprudência do TSE](https://jurisprudencia.tse.jus.br/)
exige um token de CAPTCHA conferido pelo servidor. O raspador faz pedidos HTTP
simples, sem navegador, e não consegue gerar esse token; sem ele, a API responde
`"Falha na verificação antirrobô."` (verificado em 16 de novembro de 2026).

O raspador cobre o que o portal entrega sem CAPTCHA:

- `baixar_inteiro_teor(codigo_decisao)`, que baixa o PDF de uma decisão a partir
  do seu código;
- `baixar_inteiros_teores(codigos_decisao)`, que faz o mesmo para vários
  códigos;
- as listas de opções do formulário de busca (`listar_classes`,
  `listar_relatores`, `listar_eleicoes` e `listar_normas`).

O portal dos TREs funciona sobre os mesmos serviços, com o mesmo CAPTCHA na
busca. O inteiro teor de uma decisão de TRE também se baixa pelo código, e as
listas de opções aceitam `tribunal="tre-sp"` (ou `"tres"`, para os 27 juntos).
O `cjsg` levanta `NotImplementedError` com esta explicação. Veja a
[issue #378](https://github.com/jtrecenti/juscraper/issues/378).

### TJSE

A [busca de jurisprudência do TJSE](https://www.tjse.jus.br/Dgorg/paginas/jurisprudencia/consultarJurisprudencia.tjse)
exige um token do
[Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/),
conferido pelo servidor. Sem ele, o portal responde a toda busca com
`"Captcha inválido"` (HTTP 200), e não há outro caminho público de busca. O
desafio pede o clique de uma pessoa (“Confirme que é humano”) mesmo num Chrome
com janela controlado por programa, então um navegador também não o
resolveria (verificado de novo em 10 de dezembro de 2026). O juscraper não usa
serviços pagos de resolução de CAPTCHA. `jus.scraper("tjse")` levanta
`ValueError` com esta explicação. O diagnóstico completo, com um script que
reproduz o problema, está em
[`docs/captcha/tjse_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjse_captcha.md);
veja também a [issue #376](https://github.com/jtrecenti/juscraper/issues/376).

### TJMA

A [busca de jurisprudência do TJMA](https://jurisconsult.tjma.jus.br/#/sg-jurisprudence-form)
(Jurisconsult, com a API em `apijuris.tjma.jus.br`) exige dois CAPTCHAs,
ambos conferidos pelo servidor: um CAPTCHA de texto e um token do Google
reCAPTCHA v2. Sem o token, a API responde `{"error": "captcha_not_provided"}`.
O reCAPTCHA mostra um desafio de imagens mesmo num navegador controlado por
programa (verificado de novo em 10 de dezembro de 2026). `jus.scraper("tjma")`
levanta `ValueError` com esta explicação. O diagnóstico completo está em
[`docs/captcha/tjma_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjma_captcha.md);
veja também a [issue #375](https://github.com/jtrecenti/juscraper/issues/375).

### TRF2

A consulta pública de processos do eproc do TRF2 (segundo grau e primeiro grau
da JFRJ e da JFES) exige um token do
[Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/),
conferido pelo servidor. Sem um token válido, o portal responde “Código da
imagem (captcha) incorreto.”. O desafio pede o clique de uma pessoa mesmo num
navegador controlado por programa (verificado de novo em 10 de dezembro de
2026). `jus.scraper("trf2")` levanta `ValueError` com esta explicação. O
diagnóstico completo está em
[`docs/captcha/trf2_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/trf2_captcha.md);
veja também a [issue #373](https://github.com/jtrecenti/juscraper/issues/373).

### TRF4

A consulta pública do eproc do TRF4 está desligada. A consulta processual
unificada do portal do TRF4 (segundo grau e primeiro grau do RS, de SC e do PR)
exige um token do
[Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/),
conferido pelo servidor. Com um token inválido, o portal responde “Captcha
inválido.”. O desafio pede o clique de uma pessoa mesmo num navegador
controlado por programa (verificado de novo em 10 de dezembro de 2026).
`jus.scraper("trf4")` levanta `ValueError` com esta explicação. O diagnóstico
completo está em
[`docs/captcha/trf4_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/trf4_captcha.md);
veja também a [issue #374](https://github.com/jtrecenti/juscraper/issues/374).

### TJBA

A consulta pública de processos de primeiro grau do PJe do TJBA
(`pje1g-consulta.tjba.jus.br`) exige um CAPTCHA da Tencent, conferido pelo
servidor, que pede a uma pessoa que arraste uma peça de quebra-cabeça
(verificado de novo em 10 de dezembro de 2026). O `cpopg` do TJBA levanta
`NotImplementedError` com esta explicação; o `cjsg` não é afetado. Veja a
[issue #370](https://github.com/jtrecenti/juscraper/issues/370).

### STM

O [portal de jurisprudência do STM](https://jurisprudencia.stm.jus.br/) fica
atrás de um WAF (um filtro de acesso que protege o site) que recusou todo
pedido vindo de um endereço IP de datacenter fora do Brasil. A recusa veio numa
página “Request Rejected” entregue como resposta de sucesso, HTTP 200
(verificação de 16 de novembro de 2026). Nesse caso:

- `cjsg`, `listar_processos` e `baixar_inteiro_teor` levantam
  `BotChallengeBlockedError`;
- `baixar_modais`, `movimentacoes` e `baixar_inteiros_teores` interrompem o
  lote com `motivo_falha="bloqueio_anti_bot"` (com `retomada=`, levantam
  `ColetaParcialError`).

Tente outra conexão, como uma conexão residencial no Brasil. As sessões de
julgamento e as suas pautas (`listar_sessoes`, `pautas`) vêm do eproc de
segundo grau, que não fica atrás desse WAF.
