# Exceções

Os erros próprios do juscraper. Cada um diz o que aconteceu e, quando dá, o que fazer.

<a id="module-juscraper.core.exceptions"></a>

Exceções compartilhadas pela infraestrutura HTTP/parse de juscraper.

Página de erro não vira busca vazia: vira exceção, ou linha com `motivo_falha` nos lotes.

### juscraper.core.exceptions.TRECHO_DO_CORPO *= 200*

Quantos caracteres do começo do corpo vão na mensagem de erro de uma resposta inválida.

### *exception* juscraper.core.exceptions.RetryExhaustedError

Base: `_RecriaSemInit`

Levantada quando `_request_with_retry` esgota as tentativas em status retryable (429/5xx).

#### \_\_init_\_(status_code, attempts)

Guarda o último status e o número de tentativas.

* **Parâmetros:**
  * **status_code** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *None*) – Status HTTP da última tentativa; `None` sem resposta.
  * **attempts** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Número de tentativas feitas.
* **Tipo de retorno:**
  None

### *exception* juscraper.core.exceptions.HTTPSemanticError

Base: [`Exception`](https://docs.python.org/3/builtins/exceptions.html#Exception)

Base para respostas HTTP-200 semanticamente erradas (página de erro disfarçada).

Subclasses concretas ficam nos parsers que detectam o erro (captcha expirado,
sessão inválida, formulário não submetido).

### *exception* juscraper.core.exceptions.PaginaInesperadaError

Base: `_RecriaSemInit`, [`HTTPSemanticError`](#juscraper.core.exceptions.HTTPSemanticError), [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError), [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

A resposta não é a página que o fluxo espera, ou contradiz a contagem da busca.

Levantada pelos helpers de `juscraper.utils.pagination` que conferem
cada resposta: página de outro tipo (formulário, sessão expirada), página
sem itens dentro do total ou repetida, contagem ausente ou menor que as
linhas. Vira o motivo `juscraper.core.failures.MOTIVO_RESPOSTA_INESPERADA`.
Também é `ValueError` e `RuntimeError`.

* **Variáveis:**
  * **tribunal** – Sigla do tribunal ou nome do agregador.
  * **etapa** – Onde a conferência falhou (`"contagem"`, `"paginação"`, `"cjsg"`).
  * **pagina** – Página da busca, quando a etapa é paginada.
  * **url** – Endereço da resposta, quando conhecido.

#### \_\_init_\_(mensagem, `*`, tribunal, etapa, pagina=None, url=None)

Guarda a mensagem e o contexto descrito em Attributes.

* **Parâmetros:**
  * **mensagem** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **etapa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **pagina** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *None*)
  * **url** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
* **Tipo de retorno:**
  None

### *exception* juscraper.core.exceptions.BuscaRecusadaError

Base: [`PaginaInesperadaError`](#juscraper.core.exceptions.PaginaInesperadaError)

O portal recusou a busca e disse por quê.

O formulário volta com a mensagem de validação do portal no lugar dos
resultados, ou chega o envelope JSON de erro. A mensagem traz o texto do
portal, para saber o que corrigir na busca. Na coleta, segue o caminho de
[`PaginaInesperadaError`](#juscraper.core.exceptions.PaginaInesperadaError).

* **Variáveis:**
  **mensagem_do_portal** – O texto da recusa, como o portal o mostra.

#### \_\_init_\_(mensagem_do_portal, `*`, tribunal, etapa, pagina=None, url=None)

Guarda a mensagem do portal e o contexto (ver [`PaginaInesperadaError`](#juscraper.core.exceptions.PaginaInesperadaError)).

* **Parâmetros:**
  * **mensagem_do_portal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **etapa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **pagina** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *None*)
  * **url** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
* **Tipo de retorno:**
  None

### *exception* juscraper.core.exceptions.HtmlForaDosLimitesError

Base: [`PaginaInesperadaError`](#juscraper.core.exceptions.PaginaInesperadaError)

O HTML passa dos limites que `juscraper.core.html` lê.

Sai quando a resposta passa de `juscraper.core.html.LIMITE_DO_HTML`
ou quando a `libxml2` para de ler antes do fim. Na coleta, segue o
caminho de [`PaginaInesperadaError`](#juscraper.core.exceptions.PaginaInesperadaError); `tribunal` sai vazio da
leitura e é preenchido por `exigir_pagina`.

#### \_\_init_\_(mensagem, `*`, tribunal='', etapa='leitura do HTML', pagina=None, url=None)

Guarda a mensagem e o contexto, quando quem a levanta o conhece.

* **Parâmetros:**
  * **mensagem** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **etapa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **pagina** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *None*)
  * **url** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
* **Tipo de retorno:**
  None

### *exception* juscraper.core.exceptions.CaptchaEsgotadoError

Base: [`HTTPSemanticError`](#juscraper.core.exceptions.HTTPSemanticError), [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

O portal recusou o captcha resolvido em todas as tentativas de uma consulta.

Vira o motivo `juscraper.core.failures.MOTIVO_CAPTCHA_ESGOTADO`.

### *exception* juscraper.core.exceptions.ExtraAusenteError

Base: `_RecriaSemInit`, [`ImportError`](https://docs.python.org/3/builtins/exceptions.html#ImportError)

Falta o pacote de um extra opcional do juscraper (`pip install 'juscraper[<extra>]'`).

Levantada via [`importando_extra()`](#juscraper.core.exceptions.importando_extra). Não vira falha da linha: propaga,
porque nenhuma consulta seguinte passaria. É `ImportError`, com `name`
igual ao pacote que falta.

* **Variáveis:**
  * **pacote** – Módulo que não pôde ser importado (`"playwright"`).
  * **extra** – Extra do juscraper que o traz (`"navegador"`).
  * **tribunal** – Sigla do tribunal que precisou do pacote, ou `None`
    quando o uso não é de um tribunal só (o login pelo gov.br).

#### \_\_init_\_(pacote, extra, `*`, uso, tribunal=None, complemento='')

Monta a mensagem comum com o uso, o pacote e o extra a instalar.

* **Parâmetros:**
  * **pacote** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Módulo que não pôde ser importado.
  * **extra** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Extra do juscraper que o traz.
  * **uso** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – O que precisa do pacote, em minúscula; abre a mensagem.
  * **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Sigla do tribunal, que vai no começo da mensagem.
  * **complemento** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Frase acrescentada ao fim da mensagem.
* **Tipo de retorno:**
  None

### juscraper.core.exceptions.falta_o_pacote(exc, pacote)

Diz se `exc` é a falta de `pacote` (`ModuleNotFoundError` dele ou de um submódulo).

Os demais `ImportError` são do pacote instalado e quebrado.

* **Parâmetros:**
  * **exc** ([*ImportError*](https://docs.python.org/3/builtins/exceptions.html#ImportError))
  * **pacote** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
* **Tipo de retorno:**
  [bool](https://docs.python.org/3/builtins/functions.html#bool)

### juscraper.core.exceptions.importando_extra(erro)

Envolve o import tardio de um extra opcional: falta do pacote vira `erro`, e o resto sobe como veio.

* **Parâmetros:**
  **erro** ([*ExtraAusenteError*](#juscraper.core.exceptions.ExtraAusenteError)) – O erro a levantar quando o pacote falta.
* **Levanta:**
  * [**ExtraAusenteError**](#juscraper.core.exceptions.ExtraAusenteError) – `erro`, quando o pacote falta.
  * [**ImportError**](https://docs.python.org/3/builtins/exceptions.html#ImportError) – O original, quando o pacote está instalado e não carrega.
* **Tipo de retorno:**
  Generator[None, None, None]

### *exception* juscraper.core.exceptions.TxtcaptchaAusenteError

Base: [`ExtraAusenteError`](#juscraper.core.exceptions.ExtraAusenteError), [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

O raspador precisa ler um captcha de imagem, e o `txtcaptcha` (extra `[captcha]`) não está instalado.

Levantada por `juscraper.core.captcha.exigir_txtcaptcha()`. Também é
`RuntimeError`.

* **Variáveis:**
  **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Sigla do tribunal cujo captcha seria lido.

#### \_\_init_\_(tribunal)

Monta a mensagem com o tribunal e o extra a instalar.

* **Parâmetros:**
  **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
* **Tipo de retorno:**
  None

### *exception* juscraper.core.exceptions.NavegadorIndisponivelError

Base: `_RecriaSemInit`, [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

Falta na máquina o navegador de que a coleta precisa, ou uma biblioteca dele; a mensagem diz o que instalar.

É o Chromium do Playwright, que obtém o cookie do AWS WAF (o extra
`juscraper[navegador]` traz só o pacote), ou o Chrome, Chromium ou Edge
da máquina, que gera os tokens de CAPTCHA e faz o login pelo gov.br. O
portal não bloqueou nada; como o [`ExtraAusenteError`](#juscraper.core.exceptions.ExtraAusenteError), propaga,
porque nenhuma consulta seguinte passaria.

* **Variáveis:**
  **tribunal** – Sigla do tribunal que precisou do navegador, ou `None`
  quando o uso não é de um tribunal só (o login pelo gov.br).

#### \_\_init_\_(mensagem, `*`, tribunal=None)

Guarda o `tribunal`; a `mensagem` diz o que falta e como instalar.

* **Parâmetros:**
  * **mensagem** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
* **Tipo de retorno:**
  None

### *exception* juscraper.core.exceptions.BotChallengeBlockedError

Base: `_RecriaSemInit`

Levantada quando um portal bloqueia o request via bot manager (ex.: Akamai, CloudFront).

Quem levanta diz qual bot manager bloqueou (`bot_manager`, obrigatório).
A mensagem padrão, sem status HTTP, serve ao bloqueio do IP (o 403 com
corpo curto `Access Denied` da Akamai, o 403 do CloudFront), em que
retentar com a mesma sessão não adianta: orienta a aguardar alguns minutos
ou trocar de IP. O desafio que pede outra saída (um navegador que executa
JavaScript, por exemplo) passa `mensagem` própria. Os métodos com `motivo_falha`
por linha a registram como
`juscraper.core.failures.MOTIVO_BLOQUEIO_ANTI_BOT`; os demais a propagam.

* **Variáveis:**
  * **tribunal** – Sigla do tribunal ou nome do agregador.
  * **url** – Endereço bloqueado.
  * **reference** – Referência que o bot manager informa no corpo ou nos cabeçalhos, quando há.
  * **bot_manager** – Nome do bloqueador (`"Akamai"`, `"Cloudflare"`, `"CloudFront"`, `"AWS WAF"`,
    `"F5"`, `"WAF"`).

#### \_\_init_\_(tribunal, url, reference=None, `*`, bot_manager, mensagem=None)

Guarda o contexto do bloqueio e monta a mensagem.

* **Parâmetros:**
  * **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Sigla do tribunal ou nome do agregador.
  * **url** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Endereço bloqueado.
  * **reference** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Referência que o bot manager informa no corpo ou nos cabeçalhos, quando há.
  * **bot_manager** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Nome do bloqueador (`"Akamai"`, `"CloudFront"`…), também na mensagem.
  * **mensagem** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Texto que substitui a mensagem padrão do bloqueio do IP.
* **Tipo de retorno:**
  None

### *exception* juscraper.core.exceptions.BloqueioAntiBotWarning

Base: [`UserWarning`](https://docs.python.org/3/builtins/exceptions.html#UserWarning)

Aviso agregado de um lote em que alguma linha saiu com `bloqueio_anti_bot`.

O aviso único do fim do lote (`juscraper.core.failures.avisar_falhas()`)
sai nesta categoria quando alguma falha é um bloqueio anti-bot. Para tratar
só o bloqueio: `warnings.simplefilter("error", BloqueioAntiBotWarning)`.

### *exception* juscraper.core.exceptions.ProcessoEmOutroTribunalWarning

Base: [`UserWarning`](https://docs.python.org/3/builtins/exceptions.html#UserWarning)

Aviso de que o número pedido a um tribunal pode ter o andamento atual em outro.

`jus.cpopg` e `jus.vinculos` o emitem com os números que o primeiro tribunal não mostrou e o segundo recebeu.

### *exception* juscraper.core.exceptions.WafChallengeError

Base: [`BotChallengeBlockedError`](#juscraper.core.exceptions.BotChallengeBlockedError)

Levantada quando o AWS WAF desafia de novo logo depois de o cookie ser renovado.

Também sai quando o cookie `aws-waf-token` (`juscraper.core.waf`)
não pôde ser obtido. Nos dois casos, nenhum item seguinte passaria.

#### \_\_init_\_(tribunal, url, motivo=None)

Monta a mensagem do desafio repetido ou, com `motivo`, do cookie não obtido.

* **Parâmetros:**
  * **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **url** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **motivo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
* **Tipo de retorno:**
  None

### *exception* juscraper.core.exceptions.DesafioF5Error

Base: [`BotChallengeBlockedError`](#juscraper.core.exceptions.BotChallengeBlockedError)

O bot manager F5 (TSPD) serviu, com HTTP 200, um desafio JavaScript no lugar da resposta.

O raspador não resolve o desafio: reconhece a página
(`juscraper.core.anti_bot.conferir_desafio_f5()`) e levanta, sem nova tentativa.

#### \_\_init_\_(tribunal, url, dica)

Monta a mensagem do desafio; `dica` diz o que fazer no tribunal.

* **Parâmetros:**
  * **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **url** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
  * **dica** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str))
* **Tipo de retorno:**
  None

### *exception* juscraper.core.exceptions.FalhaDeAutenticacaoError

Base: [`Exception`](https://docs.python.org/3/builtins/exceptions.html#Exception)

Base da falha de autenticação que vale para todo pedido seguinte: o token ou a sessão de login.

Propaga em todo laço: nenhum item seguinte passaria sem novo token ou novo login.

`passageira` diz se repetir a mesma chamada pode passar sem novo token.
`interrupcao` nomeia o erro na nota das falhas anteriores (“do 401”).

### *exception* juscraper.core.exceptions.PastaRecusadaError

Base: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

A pasta de `retomada=` não serve para esta busca; repetir a chamada não resolve.

Outra busca, arquivos alheios, manifesto corrompido ou outra execução na
pasta. Nunca vira [`ColetaParcialError`](#juscraper.core.exceptions.ColetaParcialError).

### *exception* juscraper.core.exceptions.ColetaParcialError

Base: `_RecriaSemInit`, [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

Levantada quando parte de uma coleta falha e o resultado ficaria incompleto.

Devolver só o que passou faria o parcial se passar por completo; por isso
a falha sobe, e o trabalho já feito vem no próprio erro. Sai do auto-chunk
por data, da paginação que para no meio (`cjsg`/`cjpg`, DataJud,
ComunicaCNJ, PDPJ) e das páginas baixadas que não podem ser lidas. A
mensagem diz o que falta (páginas, intervalo de datas, alias ou arquivo).

O `__cause__` é a primeira falha ou, quando o erro de uma etapa vira o de
outra, o `ColetaParcialError` de dentro; [`causa_original()`](#juscraper.core.exceptions.causa_original) chega à
falha original.

* **Variáveis:**
  * **resultado** – `DataFrame` do que foi coletado e lido antes da falha,
    também quando o erro sobe de um `*_download`. Com `retomada=`,
    as tabelas da pasta são lidas no primeiro acesso. No
    `jus.cpopg` e no `jus.cposg`, é o dicionário de tabelas do
    retorno deles.
  * **falhas** – Lista de `(inicio, fim, excecao)` das partes que falharam;
    `inicio` e `fim` são `None` fora da divisão por data.

#### \_\_init_\_(mensagem, `*`, resultado, falhas)

Guarda o resultado parcial e as falhas.

* **Parâmetros:**
  * **mensagem** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Texto do erro, com o que faltou coletar.
  * **resultado** (*pd.DataFrame* *|* *Callable* *[* *[* *]* *,* *pd.DataFrame* *]*) – DataFrame do que foi coletado, ou a função sem
    argumentos que o lê no primeiro acesso a `resultado`.
  * **falhas** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*tuple*](https://docs.python.org/3/builtins/stdtypes.html#tuple) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None* *,* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None* *,* [*Exception*](https://docs.python.org/3/builtins/exceptions.html#Exception) *]* *]*) – Lista de `(inicio, fim, excecao)` das partes que falharam.
* **Tipo de retorno:**
  None

#### *property* resultado *: pd.DataFrame*

O DataFrame do que foi coletado antes da falha, lido no primeiro acesso quando o erro guarda a leitura.

#### ajustar_resultado(ajuste)

Troca `resultado` por `ajuste(resultado)`; com a leitura ainda por fazer, o ajuste vem depois dela.

* **Parâmetros:**
  **ajuste** (*Callable* *[* *[**pd.DataFrame* *]* *,* *pd.DataFrame* *]*)
* **Tipo de retorno:**
  None

### juscraper.core.exceptions.causa_original(exc)

A falha original de `exc`: a primeira exceção da cadeia de `__cause__` que não é `ColetaParcialError`.

Sem `__cause__`, segue para a primeira entrada de `falhas`; outra
exceção volta como veio. Ex.: `isinstance(causa_original(erro),
requests.HTTPError)` diz se a coleta parou numa falha HTTP.

* **Parâmetros:**
  **exc** ([*BaseException*](https://docs.python.org/3/builtins/exceptions.html#BaseException))
* **Tipo de retorno:**
  [BaseException](https://docs.python.org/3/builtins/exceptions.html#BaseException)

### *exception* juscraper.core.exceptions.InvalidJSONResponseError

Base: `_RecriaSemInit`, [`HTTPSemanticError`](#juscraper.core.exceptions.HTTPSemanticError), [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

Resposta com status < 400 cujo corpo não é o JSON esperado.

Levantada por `_request_with_retry` no perfil com `expect_json=True` e por
`juscraper.core.corpo_json.exigir_json()`. Também cobre o JSON válido
fora da forma do endpoint (`forma_errada` vale `True`), sinal de
mudança de contrato da API. [`da_resposta()`](#juscraper.core.exceptions.InvalidJSONResponseError.da_resposta) monta o primeiro caso e
[`fora_da_forma()`](#juscraper.core.exceptions.InvalidJSONResponseError.fora_da_forma), o segundo. Também é `ValueError`.

#### \_\_init_\_(url, status_code, attempts, content_type=None, snippet=None, `*`, forma_errada=False)

Guarda o contexto da requisição e monta a mensagem.

* **Parâmetros:**
  * **url** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Endereço da requisição.
  * **status_code** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Status HTTP da resposta.
  * **attempts** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Número de tentativas feitas.
  * **content_type** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Cabeçalho `Content-Type` da resposta.
  * **snippet** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Início do corpo da resposta, para a mensagem.
  * **forma_errada** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – `True` quando o corpo é JSON, mas fora da forma do endpoint.
* **Tipo de retorno:**
  None

#### *classmethod* da_resposta(response, `*`, url=None, attempts=1)

O erro do corpo que não é JSON, com status, `Content-Type` e o começo do corpo ([`TRECHO_DO_CORPO`](#juscraper.core.exceptions.TRECHO_DO_CORPO)).

* **Parâmetros:**
  * **response** ([*requests.Response*](https://requests.readthedocs.io/en/latest/api/#requests.Response)) – A resposta cujo corpo não é JSON.
  * **url** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Endereço que vai na mensagem. `None` usa `response.url`.
  * **attempts** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Quantas vezes o corpo foi lido.
* **Tipo de retorno:**
  [InvalidJSONResponseError](#juscraper.core.exceptions.InvalidJSONResponseError)

#### *classmethod* fora_da_forma(response, `*`, url=None)

O erro do corpo JSON que não tem a forma do endpoint, com o mesmo contexto de [`da_resposta()`](#juscraper.core.exceptions.InvalidJSONResponseError.da_resposta).

Para a forma interna conferida depois de `exigir_json` (objeto sem a chave esperada).

* **Parâmetros:**
  * **response** ([*requests.Response*](https://requests.readthedocs.io/en/latest/api/#requests.Response)) – A resposta com o JSON fora da forma.
  * **url** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Endereço que vai na mensagem. `None` usa `response.url`.
* **Tipo de retorno:**
  [InvalidJSONResponseError](#juscraper.core.exceptions.InvalidJSONResponseError)

## Avisos sobre o alcance da busca

Classes dos avisos sobre o escopo e a contagem da busca: em `common`, porque os schemas também os emitem.

### *exception* juscraper.common.exceptions.ContagemInexataWarning

Base: [`UserWarning`](https://docs.python.org/3/builtins/exceptions.html#UserWarning)

Aviso de que o total do `count_only=True` não é o número de linhas que a coleta completa traria.

Diz se ele é um mínimo, um máximo ou uma aproximação, e por quê; o mesmo está em `limite` e `ressalva` do
`TotalDeResultados`. Subclasse de `UserWarning`, para silenciar só
este aviso: `warnings.filterwarnings("ignore", category=ContagemInexataWarning)`.

### *exception* juscraper.common.exceptions.BuscaIncompletaWarning

Base: [`UserWarning`](https://docs.python.org/3/builtins/exceptions.html#UserWarning)

Aviso de que a busca alcança um período em que a busca do portal tinha poucas decisões ou nenhuma.

Sai no `cjsg` dos tribunais com `LACUNAS_CJSG` e do STM, no `cjpg` do TJTO e no `listar_decisoes` do
Falcão, com a data da medição, uma vez por chamada. Subclasse de `UserWarning`, para silenciar só este aviso:
`warnings.filterwarnings("ignore", category=BuscaIncompletaWarning)`.

### *exception* juscraper.common.exceptions.EscoposDiferentesWarning

Base: [`UserWarning`](https://docs.python.org/3/builtins/exceptions.html#UserWarning)

Aviso de que `jus.cjsg` junta tribunais que buscam conjuntos diferentes de decisões.

As contagens por tribunal não são comparáveis (ver `docs/varios-tribunais.md`). Subclasse de `UserWarning`,
para quem já sabe disso silenciar só este aviso:
`warnings.filterwarnings("ignore", category=EscoposDiferentesWarning)`.

### *exception* juscraper.common.exceptions.MonocraticasDeForaWarning

Base: [`UserWarning`](https://docs.python.org/3/builtins/exceptions.html#UserWarning)

Aviso de que a busca do `cjsg`, como pedida, deixa de fora decisões monocráticas que o portal tem.

Sai no TJMT, com a contagem, e no TJBA. Subclasse de `UserWarning`, para silenciar só este aviso:
`warnings.filterwarnings("ignore", category=MonocraticasDeForaWarning)`.

### *exception* juscraper.common.exceptions.TermoSoNaEmentaWarning

Base: [`UserWarning`](https://docs.python.org/3/builtins/exceptions.html#UserWarning)

Aviso de que o termo é procurado na ementa, que monocráticas e sentenças quase nunca têm.

Sai no `cjsg` do TJSC, do TJRN, do TRF2 e do TRF4. Subclasse de `UserWarning`, para silenciar só este aviso:
`warnings.filterwarnings("ignore", category=TermoSoNaEmentaWarning)`.
