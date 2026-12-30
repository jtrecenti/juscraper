# Instalação e acesso

Recomendamos o [uv](https://docs.astral.sh/uv/). Em um projeto gerenciado pelo uv,
instale a versão publicada com `uv add juscraper`. Se ainda não tem um projeto,
siga os [primeiros passos](primeiros-passos.html.md).

Em um ambiente virtual ativo, use `uv pip install juscraper` ou `pip install juscraper`.
Para testar a versão de desenvolvimento em um projeto uv, instale diretamente do GitHub.

```bash
uv add git+https://github.com/jtrecenti/juscraper.git
```

Com pip, o comando equivalente é `pip install git+https://github.com/jtrecenti/juscraper.git`.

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

As sessões de julgamento e as pautas (`listar_sessoes`, `pautas`) vêm do eproc de
segundo grau, que não fica atrás desse WAF.

## Extras opcionais

Alguns portais só respondem a um navegador de verdade, a um programa que se
apresenta na conexão segura (o *handshake* TLS) do mesmo jeito que um navegador,
ou a quem resolve um CAPTCHA de imagem. Os pacotes que fazem isso são grandes,
por isso não vêm na instalação padrão. Eles são *extras*: partes opcionais do
juscraper que você instala só quando precisa.

```bash
uv add 'juscraper[tls]'     # ou: pip install 'juscraper[tls]'
uv add 'juscraper[navegador,captcha]'
```

| Extra       | O que instala   | Quem precisa                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
|-------------|-----------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `navegador` | Playwright      | STF (`baixar_acordaos`, `listar_pecas`, `baixar_peca` e `baixar_pecas`, sempre; a busca de decisões, só quando o portal mostra o desafio e o raspador não recebeu um `waf_token`) e `cpopg` do TJPE (só quando o portal mostra o desafio do AWS WAF, o filtro de acesso da Amazon). Depois de instalar, rode `uv run playwright install chromium` (ou `playwright install chromium` no ambiente virtual ativo). O `cjsg` do TSE e do TJGO e o `cpopg` do TJMS não precisam do extra: usam o navegador já instalado no computador (ver [TSE](), [TJGO]() e [TJMS]()). |
| `tls`       | curl_cffi       | `cpopg` e `cposg` do TRF3 e `cposg` do TRF1. O `cjsg`, o `baixar_acordao` e o `baixar_acordaos` do TRF3 usam o extra quando ele está instalado; sem ele, os pedidos podem esgotar o tempo limite.                                                                                                                                                                                                                                                                                                                                                                    |
| `captcha`   | txtcaptcha      | `cjsg`, `cjpg` e `cposg` do TJMG (quando o portal pede o CAPTCHA numérico), `cpopg` e `vinculos` do TRF6, e `cpopg` e `vinculos` do TRF5 para os processos que só o PJe 1.x tem.                                                                                                                                                                                                                                                                                                                                                                                     |

Quando um método precisa de um extra que não está instalado, ele levanta
`ExtraAusenteError` (uma subclasse de `ImportError`) com o nome do extra que
falta instalar. Com o Playwright instalado, mas sem o Chromium dele, o STF e o
TJPE levantam `NavegadorIndisponivelError`, que manda rodar `playwright install chromium` (ou, no Linux sem as bibliotecas do sistema, `playwright install --with-deps chromium`); o portal não bloqueou nada. A versão 0.7.0 trocou o nome de alguns extras; veja o
[guia de migração](api-conventions.html.md#extras-opcionais-renomeados-na-0-7-0).

### Extra `captcha` sem os pacotes de placa de vídeo

No Linux, o PyTorch do PyPI traz junto os pacotes da NVIDIA (CUDA), e o extra
`captcha` ocupa cerca de 6 GB instalado, em vez de 1,1 GB. O juscraper lê o CAPTCHA no
processador, então quem não usa a placa de vídeo para outra coisa pode instalar a
versão do PyTorch só para CPU. Declare o índice dela no `pyproject.toml` do seu
projeto:

```toml
[tool.uv.sources]
torch = { index = "pytorch-cpu" }
torchvision = { index = "pytorch-cpu" }

[[tool.uv.index]]
name = "pytorch-cpu"
url = "https://download.pytorch.org/whl/cpu"
explicit = true
```

E instale:

```bash
uv add 'juscraper[captcha]' torch torchvision
```

Num ambiente virtual sem projeto, basta
`uv pip install --torch-backend cpu 'juscraper[captcha]'`.

## Login no JusBR e no PDPJ

O JusBR e o PDPJ usam a mesma chave de acesso: um *token* JWT (uma credencial
temporária, em forma de texto longo) emitido pelo login único do PJe. Sem
precisar de nenhum extra opcional, `auth_govbr()` abre o Google Chrome, o
Chromium ou o Microsoft Edge instalado no computador, com um perfil temporário,
no portal de serviços do PDPJ. Você entra com a sua conta gov.br, o token é
capturado e a janela fecha sozinha:

```python
import juscraper as jus

jusbr = jus.scraper("jusbr")
jusbr.auth_govbr()
```

Se nenhum navegador for encontrado (`NavegadorIndisponivelError`), instale um
deles ou informe o caminho do programa em `auth_govbr(navegador=...)`. O token fica guardado em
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
um tipo de CAPTCHA. Antes de gerar o token (um código de liberação que o
servidor do tribunal confere antes de fazer a busca), ele examina o navegador.
Se confia nele, entrega o token sem pedir nada; se não confia, mostra a caixa
“Confirme que é humano” e espera o clique de uma pessoa. O juscraper não
resolve CAPTCHAs interativos (os que pedem a ação de uma pessoa) nem usa
serviços pagos que resolvem CAPTCHAs.

### CAPTCHAs por fonte

A tabela resume o CAPTCHA de cada fonte, em dezembro de 2026. “Conferido”
quer dizer que o servidor do tribunal recusa a busca sem um token válido; um
CAPTCHA que o servidor não confere é só enfeite, e o juscraper o ignora. A
última coluna traz o teste de 22 de dezembro de 2026 num Chrome comum, que a
seção seguinte explica.

| Fonte                 | Onde                                                   | CAPTCHA                                                              | O que o portal pede                                                                                               | Situação no juscraper                                                                     | Chrome comum (22/12/2026)                                                                   |
|-----------------------|--------------------------------------------------------|----------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------|
| TSE e TREs            | busca de jurisprudência                                | hCaptcha invisível, conferido                                        | um token novo a cada busca                                                                                        | `cjsg` gera o token num Chrome comum; inteiro teor e listas funcionam sem CAPTCHA         | token sem desafio em 0,3 s                                                                  |
| TJGO                  | busca de jurisprudência e inteiro teor                 | Cloudflare Turnstile, conferido                                      | um token a cada termo buscado; as páginas seguintes do mesmo termo e os arquivos que a busca listou vêm sem token | `cjsg` e, quando preciso, `baixar_acordaos` geram o token num Chrome comum, um a cada 3 s | token sem clique em uns 2 s                                                                 |
| TJMA                  | busca de jurisprudência                                | CAPTCHA de texto e Google reCAPTCHA v2 invisível, os dois conferidos | os dois a cada busca                                                                                              | raspador retirado                                                                         | reCAPTCHA sem desafio em 1,1 s; o `txtcaptcha` errou as 9 leituras do de texto              |
| TJMS                  | `cpopg`                                                | Google reCAPTCHA v3 (sem caixa: dá uma nota ao navegador), conferido | um token a cada busca                                                                                             | `cpopg` gera o token num Chrome comum, um a cada 3 s                                      | token sem desafio; 6 de 6 buscas com 8 s entre elas, 0 de 10 em rajada                      |
| TJAP                  | busca de jurisprudência                                | Cloudflare Turnstile, conferido                                      | um token a cada busca                                                                                             | raspador retirado                                                                         | pede o clique de uma pessoa; o clique só passa se o programa se ligar ao Chrome depois dele |
| TJSE                  | busca de jurisprudência                                | Cloudflare Turnstile, conferido                                      | um token a cada busca                                                                                             | raspador retirado                                                                         | como no TJAP                                                                                |
| TRF2                  | consulta processual (eproc)                            | Cloudflare Turnstile, conferido                                      | um token a cada busca                                                                                             | `cpopg` e `cposg` não implementados; a jurisprudência não tem CAPTCHA                     | como no TJAP                                                                                |
| TRF4                  | consulta processual unificada                          | Cloudflare Turnstile, conferido                                      | um token a cada busca                                                                                             | `cpopg` e `cposg` não implementados; a jurisprudência não tem CAPTCHA                     | não testado: o portal respondia erro do servidor (HTTP 500)                                 |
| TJBA                  | `cpopg` (PJe de 1º grau)                               | Tencent Captcha, de arrastar a peça de um quebra-cabeça, conferido   | um arrasto a cada busca                                                                                           | `cpopg` não implementado                                                                  | o quebra-cabeça aparece; o arrasto de uma pessoa passa e vale para aquela busca só          |
| TJAC e TJAM           | acórdão pelo código (`cd_acordao`)                     | Google reCAPTCHA v2 com a caixa “Não sou um robô”                    | uma validação libera 20 documentos no TJAC e 10 no TJAM                                                           | contornado: o acórdão vem pela movimentação do processo                                   | a caixa aparece                                                                             |
| TJMG                  | `cjsg`, `cjpg` e, em parte do dia, `cposg`             | imagem com 5 dígitos                                                 | uma leitura por busca e outra a cada 15 páginas de resultado                                                      | resolvido pelo extra `captcha`                                                            | não se aplica                                                                               |
| TRF6                  | `cpopg` e `vinculos`                                   | imagem com texto                                                     | a cada consulta                                                                                                   | resolvido pelo extra `captcha`                                                            | não se aplica                                                                               |
| TRF5                  | `cpopg` e `vinculos` no PJe 1.x das seções judiciárias | imagem com 6 dígitos                                                 | uma leitura por busca                                                                                             | resolvido pelo extra `captcha`                                                            | não se aplica                                                                               |
| TJRJ e TRF5 (PJe 2.x) | busca                                                  | Google reCAPTCHA que o servidor não confere                          | nada                                                                                                              | funciona                                                                                  | não se aplica                                                                               |
| TJPE                  | `cpopg`                                                | Google reCAPTCHA desligado no servidor                               | nada                                                                                                              | funciona                                                                                  | não se aplica                                                                               |

Alguns portais bloqueiam o acesso automatizado sem CAPTCHA, com filtros que
examinam o pedido. O juscraper passa por eles assim:

- **AWS WAF (STF e TJPE):** o extra `navegador` abre um navegador que resolve o
  desafio em JavaScript sem a ação de uma pessoa. No TJTO, o bloqueio some
  sozinho depois de uns 10 minutos.
- **Akamai (TRF3) e Cloudflare (`cposg` do TRF1):** o extra `tls` faz a conexão
  se apresentar como a de um navegador. Ele não passa pelo sensor de bot da
  Akamai do 1º grau do TRF3: veja [TRF3](), abaixo.
- **F5 (TJRO e TRF6):** passam com os cabeçalhos que um navegador manda.

### CAPTCHA num Chrome comum

Em 10 de dezembro de 2026, todos os CAPTCHAs conferidos da tabela desafiaram um
navegador aberto pelo Playwright (a biblioteca que controla navegadores por
programa). Em 22 de dezembro de 2026, o teste foi repetido num Chrome aberto
como o `auth_govbr()` do JusBR e do PDPJ o abre: o Chrome instalado no
computador, com janela, com um perfil temporário e sem as marcas que denunciam
a automação. O programa só se liga a ele para ler a página. Em todos os casos
abaixo, o token obtido no Chrome funcionou também num pedido feito fora do
navegador, e nenhum token serviu para uma segunda busca.

Quatro CAPTCHAs entregaram o token sem desafio nenhum:

- **TSE:** o token chegou em 0,3 s. Foram 30 buscas seguidas, uma por segundo,
  todas com resultado. A busca nos TREs funcionou do mesmo jeito, também com o
  filtro de um TRE só.
- **TJGO:** o token chegou em uns 2 s, e um novo, em 2,6 s. Cada termo novo
  pede um token novo, mas as páginas seguintes do mesmo termo vêm sem token.
  Foram 10 buscas seguidas, todas com resultado. No dia seguinte, 23 de
  dezembro, 55 de 55 termos seguidos passaram, um token a cada 3 s a 4 s.
- **TJMS:** o reCAPTCHA v3 da consulta de processos de 1º grau entrega o
  token sozinho. Seis buscas com 8 s entre elas deram certo; dez buscas em
  rajada foram todas recusadas, porque a nota que o reCAPTCHA dá ao navegador
  cai com a pressa. No dia seguinte, 23 de dezembro, o token saiu em 0,2 a
  16 s, e o intervalo foi medido de novo: com 2 s entre as buscas, 10 de 10
  deram certo; com 4 s, 40 de 40; em rajada (menos de 1 s), 1 de 10, e 6 de
  10 com uma sessão nova a cada busca. Depois de 4 recusas seguidas, a busca
  feita 4 s depois passou.
- **TJMA:** o reCAPTCHA entregou o token em 1,1 s, sem o desafio de imagens
  que mostrou em 10 de dezembro. Mas o portal também confere um CAPTCHA de
  texto, e o leitor de imagens do extra `captcha` (o `txtcaptcha`) errou as 9
  leituras que fez. Logo depois do primeiro teste, o portal respondeu “Acesso
  Negado” ao endereço IP por menos de uma hora.

Em três portais com o Turnstile (TJAP, TJSE e TRF2), a caixa “Confirme que é
humano” apareceu mesmo nesse Chrome. Quando o programa já estava ligado ao
Chrome, a Cloudflare recusou o clique de uma pessoa (“Falha na verificação”).
Quando o programa só se ligou depois do clique, a verificação passou, e o token
trouxe resultados. Nos três, cada busca nova pediu outro clique. No TJBA, o
quebra-cabeça de arrastar também apareceu, e o arrasto de uma pessoa valeu
para aquela busca só.

Esse caminho permitiu voltar a coletar o TSE, os TREs, o TJGO e o `cpopg` do
TJMS, com o navegador usado só para obter o token que o portal entrega sem
desafio: o `cjsg` do TSE e do TJGO e o `cpopg` do TJMS já o usam (ver
[TSE](), [TJGO]() e [TJMS]()). Nos portais que pedem um clique
ou um arrasto a cada busca, ele serviria só para poucas buscas, com uma pessoa
ao lado.
Antes de contar com ele, considere que:

- **Precisa de janela.** Como o `auth_govbr()`, só funciona num computador
  com o Chrome (ou o Chromium, ou o Edge) instalado e uma tela. Não roda no
  Google Colab nem em CI.
- **Sem navegador, o erro diz o que instalar.** Quando não há Chrome, Chromium
  nem Edge no computador, ou o `navegador=` informado não existe, a coleta
  levanta `NavegadorIndisponivelError`: o portal não bloqueou nada. Instalado o
  navegador, repita a chamada.
- **O CAPTCHA decide a cada vez.** O resultado depende do navegador, do
  endereço IP e do volume de pedidos, e pode mudar sem aviso. O teste foi feito
  numa conexão residencial no Brasil.
- **O juscraper não resolve CAPTCHA interativo.** Quando o portal mostra a
  caixa de clique, o quebra-cabeça ou o desafio de imagens, a coleta para.
  Nenhum serviço pago de resolução de CAPTCHA entra no pacote.
- **Não precisa de extra.** O navegador é o Chrome da máquina, e o juscraper
  fala direto com a porta de depuração dele. Em 26 de dezembro de 2026, sem o
  Playwright instalado, o token gerado assim valeu na busca do TSE, do TJGO e
  do TJMS, também com a janela minimizada.
- **A janela fica aberta entre as chamadas.** O raspador abre o Chrome no
  primeiro token e o usa nas chamadas seguintes, porque abri-lo muitas vezes
  seguidas bloqueia o endereço IP (ver [TJGO]()). A janela fecha com
  `close()`, na saída do `with` ou no fim do programa (no Jupyter, ao
  reiniciar o kernel). Se a janela for fechada à mão entre duas chamadas, a
  seguinte abre outra; se o Chrome falhar ou a coleta for interrompida, a
  chamada seguinte abre outro:
  ```python
  with jus.scraper("tjgo") as tjgo:
      dfs = [tjgo.cjsg(termo, paginas=1) for termo in termos]
  ```

  Cada raspador tem o seu Chrome: `jus.scraper("tjgo").cjsg(...)` numa linha
  só, repetida, abre um Chrome por chamada.

### TJAP

A [busca de jurisprudência do TJAP](https://tucujuris.tjap.jus.br/pages/consultar-jurisprudencia/consultar-jurisprudencia.html)
(plataforma Tucujuris) exige um token do
[Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/),
conferido pelo servidor. Sem ele, a API responde a toda busca com
`"A verificação de segurança falhou"` (HTTP 200, o código de sucesso). O desafio
pede o clique de uma pessoa (“Confirme que é humano”), e um navegador controlado
por programa também não recebeu o token (verificado de novo em 10 de dezembro
de 2026). Num Chrome comum, a caixa também aparece, e cada busca pede um clique
novo (22 de dezembro de 2026; ver
[CAPTCHA num Chrome comum]()). O juscraper não resolve CAPTCHAs interativos nem usa serviços pagos
de resolução de CAPTCHA, por isso o raspador do TJAP foi retirado:
`jus.scraper("tjap")` levanta `ValueError` com esta explicação. O diagnóstico
completo, com um script que reproduz o problema, está em
[`docs/captcha/tjap_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjap_captcha.md);
veja também a [issue #279](https://github.com/jtrecenti/juscraper/issues/279).

### TJGO

Desde 12 de novembro de 2026 (Projudi 3.194.1), a
[busca de jurisprudência do TJGO](https://projudi.tjgo.jus.br/ConsultaJurisprudencia)
exige um token do
[Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/),
conferido pelo servidor, a cada termo buscado. O token vale uma busca só e
autoriza a sessão para as páginas seguintes do mesmo termo, que vêm sem token.
Sem ele, ou com um token já usado, o portal devolve o formulário sem resultados
(HTTP 200), com o aviso “O sistema de proteção identificou um comportamento
incomum”, que a busca vazia de verdade não traz (verificado em 23 de dezembro
de 2026). Num navegador controlado por programa, o desafio pede o clique de uma
pessoa, e a Cloudflare recusa esse clique (verificado de novo em 10 de dezembro
de 2026). Num Chrome comum, o token sai sem clique, e vale também num pedido
feito fora do navegador (ver [CAPTCHA num Chrome comum]()).

Por isso o `cjsg` do TJGO abre o Chrome da máquina (ou o Chromium, ou o Edge)
numa janela com perfil temporário, só para gerar os tokens, e a deixa aberta
para as chamadas seguintes (ver [CAPTCHA num Chrome comum]());
as páginas vêm por pedidos HTTP comuns. Ele precisa de um desses navegadores
instalado e de um computador com tela:

```python
import juscraper as jus

tjgo = jus.scraper("tjgo")  # ou jus.scraper("tjgo", navegador="/caminho/do/chrome")
df = tjgo.cjsg("dano moral", paginas=range(1, 3))
```

O raspador pede um token a cada 3 s no máximo, o ritmo em que 55 de 55 termos
seguidos passaram (23 de dezembro de 2026). A primeira página de cada termo
leva o token e as seguintes vão sem ele, uma por segundo (o `sleep_time`
padrão). Se o portal recusa o token, o raspador tenta com outro, até 3 por
página; se recusa os 3, a coleta para com `TurnstileRecusadoError`. Se o
Chrome não entrega o token (o Turnstile mostrou a caixa de clique, a janela foi
fechada ou a página não carregou), a coleta para com `TokenDoCaptchaError`, um
`BotChallengeBlockedError`. Nos dois casos, as páginas já baixadas vêm no
`ColetaParcialError`; espere alguns minutos e peça de novo as que faltaram.
Com `retomada=`, as páginas já gravadas não são pedidas de novo, e a pasta
completa não abre o Chrome.

Abrir o Chrome muitas vezes seguidas também bloqueia: 14 aberturas em 7
minutos, cada uma baixando a página do formulário, deixaram o endereço IP sem
resposta do Projudi por uns 15 minutos (23 de dezembro de 2026). Por isso o
raspador abre o Chrome uma vez e o usa em todas as chamadas do `cjsg`: para
buscar muitos termos, use o mesmo raspador (`tjgo = jus.scraper("tjgo")`, ou o
`with` acima), e não um raspador novo a cada termo. Sem termo nem número de processo, o
portal recusa a busca (“É necessário informar algum filtro da pesquisa.”), e o
`cjsg` levanta `ValidationError` antes de abrir o Chrome.

O inteiro teor (`baixar_acordaos`) segue outra regra, medida em 24 de dezembro
de 2026: a sessão que fez a busca baixa sem token os arquivos que ela listou, e
qualquer outro arquivo pede um token só para ele. Use o mesmo raspador para
buscar e baixar:

```python
with jus.scraper("tjgo") as tjgo:
    df = tjgo.cjsg("dano moral", paginas=range(1, 3))
    df = tjgo.baixar_acordaos(df, diretorio="tjgo")
```

Assim, cada PDF leva pouco mais de 1 s. Com uma tabela salva de outro dia, cada
arquivo gasta um token e leva de 11 s a 30 s: é mais rápido repetir a busca no
mesmo raspador antes de baixar, sem a pasta de `retomada=`, porque as páginas
lidas dela não são pedidas ao portal.

O diagnóstico
completo está em
[`docs/captcha/tjgo_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/tjgo_captcha.md);
veja também a [issue #436](https://github.com/jtrecenti/juscraper/issues/436).

### TJMS

A [consulta de processos de 1º grau do TJMS](https://esaj.tjms.jus.br/cpopg5/open.do)
exige, a cada busca, um token do Google reCAPTCHA v3, que não mostra caixa e dá
uma nota ao navegador, e um código de controle (`uuidCaptcha`) que o portal
entrega à sessão. O servidor confere os dois: o token vale uma busca só, e o
código, só na sessão que o pediu. Sem eles, ou com um token recusado, o portal
devolve o formulário da busca (HTTP 200), às vezes com o aviso “Esta página é
protegida por reCAPTCHA e ocorreu um problema de validação” (verificado em 23
de dezembro de 2026). Pedidos HTTP simples não geram o token, mas um Chrome
comum o gera sem desafio, e o token vale também num pedido feito fora do
navegador (ver [CAPTCHA num Chrome comum]()).

Por isso o `cpopg` do TJMS abre o Chrome da máquina (ou o Chromium, ou o
Edge) numa janela com perfil temporário, só para gerar os tokens, e a deixa
aberta para as chamadas seguintes (ver [CAPTCHA num Chrome comum]());
os processos e os documentos vêm por pedidos HTTP comuns. Ele
precisa de um desses navegadores instalado e de um computador com tela:

```python
import juscraper as jus

tjms = jus.scraper("tjms")  # ou jus.scraper("tjms", navegador="/caminho/do/chrome")
tabelas = tjms.cpopg(["0823846-34.2022.8.12.0001"])
```

O raspador pede um token a cada 3 s no máximo, porque a nota do reCAPTCHA cai
com a pressa: com 2 s entre as buscas, 10 de 10 deram certo, com 4 s, 40 de
40, e em rajada, 1 de 10 (23 de dezembro de 2026). Cada processo leva assim
pelo menos 3 s, cerca de 1.200 por hora. Se o portal recusa o token, o raspador tenta com outro,
até 3 por processo; se recusa os 3, o processo sai com `captcha_esgotado`, e
dois processos seguidos assim encerram o lote, com o resto marcado com o mesmo
motivo, sem pedido. Se o Chrome não entrega o token (o reCAPTCHA mostrou um
desafio ou a página não carregou), o lote para com `bloqueio_anti_bot`. Nos
dois casos, espere alguns minutos e peça de novo só os processos que
falharam; com `retomada=`, os já lidos não são pedidos de novo, e a pasta
completa não abre o Chrome.

O `cpopg` não roda no Google Colab nem em CI. O `cjsg`, o `cjpg` e os PDFs do
acórdão e da sentença funcionam sem o Chrome. A consulta pública do TJMS não
mostra os advogados das partes.

### TSE

A busca do [portal de jurisprudência do TSE](https://jurisprudencia.tse.jus.br/)
exige um token do hCaptcha (um CAPTCHA invisível) conferido pelo servidor, um
token novo a cada página. Sem ele, ou com um token já usado, a API responde
`"Falha na verificação antirrobô."`, com sinal de sucesso e lista vazia
(verificado em 22 de dezembro de 2026). Pedidos HTTP simples não geram esse
token, mas um Chrome comum o gera sem desafio, e o token vale também num pedido
feito fora do navegador (ver [CAPTCHA num Chrome comum]()).

Por isso o `cjsg` abre o Chrome da máquina (ou o Chromium, ou o Edge) numa
janela com perfil temporário, só para gerar os tokens, e a deixa aberta para as
chamadas seguintes (ver [CAPTCHA num Chrome comum]());
as páginas vêm por pedidos HTTP comuns. Ele precisa de um desses navegadores
instalado e de um computador com tela:

```python
import juscraper as jus

tse = jus.scraper("tse")  # ou jus.scraper("tse", navegador="/caminho/do/chrome")
df = tse.cjsg("propaganda antecipada", paginas=1)
tre_sp = tse.cjsg("abuso de poder", paginas=1, tribunal="tre-sp")
consultas = tse.cjsg(
    "",
    classe="Consulta",
    tipo_decisao=["Acórdão", "Resolução", "Decisão monocrática"],
    data_julgamento_inicio="01/01/2020",
    data_julgamento_fim="31/12/2020",
)
```

`classe` recebe o nome ou a sigla de `listar_classes()`. Com ela ou com uma
data, o termo pode ficar em branco (`""`), e a busca traz tudo o que os filtros
alcançam.

O `cjsg` não roda no Google Colab nem em CI. Se o hCaptcha mostrar um desafio
na janela, a coleta para com `TokenDoCaptchaError`; se a API recusar o token
três vezes na mesma página, com `VerificacaoAntirroboError`. O erro do servidor
(HTTP 429 ou 5xx) é repetido com um token novo a cada tentativa, como manda o
perfil `cjsg` de `politica=` (três tentativas por padrão); se persiste, a coleta
para com `ServidorDaBuscaError`. Nos três casos, espere alguns minutos e tente de novo. A API só entrega os primeiros 10.000
resultados de uma busca; para ir além, divida a busca por data.

Sem `tipo_decisao`, a busca traz os tipos que o formulário marca por padrão:
acórdãos, resoluções e decisões sem resolução. As decisões monocráticas e as
sentenças só vêm quando pedidas (`tipo_decisao="Decisão monocrática"`). O filtro
recebe o nome do portal, que a tabela traz em `tipo_decisao_portal`; a coluna
`tipo_decisao` tem os valores comuns a todos os tribunais (`"monocratica"`). Nesses
dois tipos, a busca já traz o texto inteiro, em `decisao` e em
`inteiro_teor`; nos três tipos do padrão, `decisao` é só o resultado do
julgamento, e o texto inteiro está no PDF.

O portal dos TREs funciona sobre os mesmos serviços, com o mesmo CAPTCHA:
`tribunal="tres"` busca nos 27 TREs juntos, e `tribunal="tre-sp"`, num só.

Sem CAPTCHA, o raspador cobre também:

- `baixar_inteiro_teor(codigo_decisao)`, que baixa o PDF de uma decisão a partir
  do seu código (a coluna `codigo_decisao` do `cjsg`), do TSE ou de um TRE;
- `baixar_inteiros_teores(codigos_decisao)`, que faz o mesmo para o DataFrame
  do `cjsg` ou para uma lista de códigos. No DataFrame, as decisões que a busca
  marca como sem PDF (`temInteiroTeorPDF` falso) saem com `motivo_falha`
  `nao_encontrado`, sem pedido;
- as listas de opções do formulário de busca (`listar_classes`,
  `listar_relatores`, `listar_eleicoes` e `listar_normas`), que aceitam
  `tribunal="tre-sp"` (ou `"tres"`, para os 27 juntos).

Veja a [issue #378](https://github.com/jtrecenti/juscraper/issues/378).

### TJSE

A [busca de jurisprudência do TJSE](https://www.tjse.jus.br/Dgorg/paginas/jurisprudencia/consultarJurisprudencia.tjse)
exige um token do
[Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/),
conferido pelo servidor. Sem ele, o portal responde a toda busca com
`"Captcha inválido"` (HTTP 200), e não há outro caminho público de busca. O
desafio pede o clique de uma pessoa (“Confirme que é humano”) mesmo num Chrome
com janela controlado por programa, então um navegador também não o
resolveria (verificado de novo em 10 de dezembro de 2026). Num Chrome comum, a
caixa também aparece, e cada busca pede um clique novo (22 de dezembro de
2026). O juscraper não usa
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
O reCAPTCHA mostra um desafio de imagens num navegador controlado por
programa (verificado de novo em 10 de dezembro de 2026). Num Chrome comum, ele
entregou o token sem desafio, mas o `txtcaptcha` errou as 9 leituras que fez
do CAPTCHA de texto (22 de dezembro de 2026). `jus.scraper("tjma")`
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
2026) e num Chrome comum, a cada busca (22 de dezembro de 2026).
O `cpopg` e o
`cposg` do TRF2 levantam `NotImplementedError` com esta explicação. A pesquisa de
jurisprudência não tem captcha, e o `cjsg` e o `baixar_acordaos` funcionam. O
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
controlado por programa (verificado de novo em 10 de dezembro de 2026). Em
22 de dezembro de 2026, a consulta unificada respondia erro do servidor
(HTTP 500) em todos os endereços. O `cpopg` e o `cposg` do TRF4
levantam `NotImplementedError` com esta explicação. A pesquisa de jurisprudência não
tem captcha, e o `cjsg`, o `cjpg` e o `baixar_acordaos` funcionam. O diagnóstico
completo está em
[`docs/captcha/trf4_captcha.md`](https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/trf4_captcha.md);
veja também a [issue #374](https://github.com/jtrecenti/juscraper/issues/374).

### TJBA

A consulta pública de processos de primeiro grau do PJe do TJBA
(`pje1g-consulta.tjba.jus.br`) exige um CAPTCHA da Tencent, conferido pelo
servidor, que pede a uma pessoa que arraste uma peça de quebra-cabeça
(verificado de novo em 10 de dezembro de 2026). Num Chrome comum, o
quebra-cabeça também aparece, e o arrasto de uma pessoa vale para uma busca
só (22 de dezembro de 2026). O `cpopg` do TJBA levanta
`NotImplementedError` com esta explicação; o `cjsg` não é afetado. Veja a
[issue #370](https://github.com/jtrecenti/juscraper/issues/370).

### TRF3

A consulta pública do 1º grau do TRF3 (`pje1g-consultapublica.trf3.jus.br`)
responde HTTP 403 com a página do sensor de bot da Akamai, um desafio em
JavaScript, a qualquer cliente: em 15 de novembro de 2026, ao Chrome e ao Safari
de IP residencial; em 23 de dezembro de 2026, ao extra `tls` e a um Chrome
comum que executou o sensor, de IP residencial. No mesmo dia, a consulta do
2º grau respondeu normalmente ao mesmo IP e ao mesmo navegador. O bloqueio não
vem do IP, e aguardar ou trocar de IP não resolve. O `cpopg` do TRF3 sai com
`motivo_falha="bloqueio_anti_bot"`. O `cposg` funcionava em 23 de dezembro, mas
em 27 de dezembro de 2026 a Akamai também o recusou, com HTTP 403, em duas
tentativas com cerca de 20 minutos entre elas, por motivo não determinado. Se o
endereço do 1º grau abrir no seu navegador, o bloqueio acabou, e o `cpopg` volta
a funcionar.
