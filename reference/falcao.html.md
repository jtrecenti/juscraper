# Falcao: `FalcaoScraper`

Referência completa do raspador do Falcao. Para uma visão geral, com exemplos e imagens do site, veja a [página do Falcao](../tribunais/falcao.html.md).

### *class* juscraper.aggregators.falcao.client.FalcaoScraper

Base: `PastaDeDownloadMixin`, `HTTPScraper`

Raspador da Jurisprudência Nacional da Justiça do Trabalho (CSJT).

#### INPUT_LISTAR_DECISOES

apelido de [`InputListarDecisoesFalcao`](#juscraper.aggregators.falcao.schemas.InputListarDecisoesFalcao)

#### \_\_init_\_(`*`, verbose=1, download_path=None, sleep_time=1.0, politica=None)

Cria o raspador, com um `sessionId` próprio para todas as páginas.

* **Parâmetros:**
  * **verbose** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Com `0`, [`listar_decisoes()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes) e
    [`listar_decisoes_download()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes_download) não mostram a barra de
    progresso das páginas. As mensagens informativas saem pelo
    `logging`, no logger `juscraper`, qualquer que seja o valor.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta dos arquivos baixados; com `None`, uma pasta
    temporária é criada no primeiro uso.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, entre as requisições da busca. Default 1.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador (ver
    `RequestPolicy`), por exemplo
    `{"listagem": {"timeout": 60, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### set_verbose(verbose)

Liga (`1`) ou desliga (`0`) a barra de progresso das páginas.

* **Parâmetros:**
  **verbose** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – O mesmo valor aceito no construtor.
* **Tipo de retorno:**
  None

### Exemplo

```pycon
>>> import juscraper as jus
>>> falcao = jus.scraper("falcao")
>>> falcao.set_verbose(0)
```

#### listar_decisoes(pesquisa=None, paginas=None, \*\*kwargs)

Consulta a jurisprudência da Justiça do Trabalho: acórdãos; os outros tipos, só com `colecao`.

O backend entrega ao usuário não autenticado só os 200 primeiros
documentos de uma busca (20 páginas de 10, ou 40 de 5) e para a
contagem em 10000. Com `paginas=None` e mais de 200 documentos,
`auto_chunk` divide a busca por data de juntada até cada janela
caber nos 200; sem a divisão, `None` baixa os 200 primeiros e emite
`UserWarning`. A coleta dividida de um termo amplo faz milhares de
requisições, e o bloqueio de IP do backend dura horas: use `retomada`.

As páginas vão para um diretório temporário, removido após o parse.
Se a coleta ou o parse falhar, as páginas recebidas ficam lá e o
caminho vem em uma nota da exceção; recupere-as com
[`listar_decisoes_parse()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes_parse). Para guardar também coletas completas,
use [`listar_decisoes_download()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes_download).

A relevância do backend (`mais_relevante`) varia entre chamadas, e
páginas pedidas em momentos diferentes podem repetir ou omitir
documentos. Sem `ordenacao`, a coleta de todas as páginas e a com
`retomada` usam `menos_recente`, em que documento novo entra no
fim; a exceção é `precedentes`, que não tem data de juntada e segue
na relevância. Com `paginas` explícitas e sem `retomada` vale a
relevância. Pedir mais de uma página nela emite `UserWarning`,
assim como `retomada` com `mais_relevante` (ou em `precedentes`).

Com `retomada`, repetir a chamada com a mesma pasta continua uma
coleta interrompida (pela cota diária, por exemplo), requisitando só
as páginas que faltam; o DataFrame traz todas as da pasta. A pasta
guarda a busca inteira, inclusive `paginas` e `auto_chunk`: outra
busca é recusada, e a pasta completa não é reaberta para documentos
novos (use outra pasta com `data_juntada_inicio`). Entre sessões o
índice pode mudar: se o total mudou, as páginas gravadas saem do
resultado e as pedidas são baixadas de novo, com `UserWarning`. Na
busca dividida, a primeira sessão fixa o fim das janelas
(`data_juntada_fim` ou a data de hoje), e o que for juntado depois
fica de fora.

O TRT10, o TRT14 e o TRT16 (este só nos acórdãos) pararam de entrar na base em
2026: a busca que alcança o período emite um `BuscaIncompletaWarning`. Para
conferir os outros, use [`contar_por_tribunal()`](#juscraper.aggregators.falcao.client.FalcaoScraper.contar_por_tribunal).

`relator`, `orgao_julgador`, `classe` e `prioridade` são conferidos
nas listas do site antes da busca, sem diferença de acento e de caixa. As
listas da coleção vêm num pedido só, na primeira busca que filtra por um
deles. A que não tem todos os nomes (a dos relatores, sempre) não os
recusa: o nome fora dela vai como foi escrito, e um `UserWarning` traz os
mais parecidos se a busca não trouxer nada.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre (parâmetro `texto`). Obrigatório.
    Palavras soltas trazem os documentos com qualquer uma delas, e
    `AND`, `E`, `+` e aspas em cada palavra não exigem todas. A
    frase entre aspas (`'"discriminação etária"'`) traz só os
    documentos com ela (medido em `acordaos`, em 29/12/2026). Para
    exigir duas palavras soltas, busque a mais rara, com
    `paginas=None`, e filtre a outra em `inteiro_teor`, que
    `precedentes` não tem.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas. Página além do
    200º documento levanta `ValueError` antes de qualquer
    requisição.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistardecisoesfalcao) de
    `InputListarDecisoesFalcao`. `None` omite o filtro.
* **Retorna:**
  *Uma linha por documento. Colunas garantidas* –

  `processo`,
  : `colecao`, `tribunal`, `relator`, `classe`,
    `classe_sigla`, `orgao_julgador` (a turma, a vara ou o órgão,
    com os campos brutos mantidos) e, quando a coleção os expõe, `ementa`
    (texto sem HTML), `data_julgamento` e `data_juntada` (`date`).
    Nas coleções de decisões (todas, menos `precedentes`),
    `inteiro_teor` traz o texto inteiro da decisão, sem HTML e
    sem as imagens: é a versão em texto do campo bruto em HTML,
    `textoAcordao`, `textoSentenca`, `conteudoDocumento`
    (monocráticas) ou `textoRecursoRevista`, que também fica na
    saída. Os demais campos brutos são preservados, exceto os
    `highlight*` (ver `OutputListarDecisoesFalcao`). Em
    `precedentes`, `processo` é `{tribunal}-{tipo}-{numero}`
    (com o órgão, numa OJ ou OJ transitória do TST, como
    `TST-OJT-SBDI1-50`; OJ de órgão fora do mapa, como as dos
    TRTs, ganha `-id{id}` no fim), ou `{tribunal}-id{id}` na
    falta deles (os temas de recursos repetitivos do TST vêm sem
    `tipo`), ou o `idTema` no BANJUR. Sem nada que o
    identifique, `None`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Argumento desconhecido (`diretorio` só
        [`listar_decisoes_download()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes_download) aceita).
  * **ValidationError** – `pesquisa` ausente, filtro fora do domínio ou que a
        coleção não tem, e que o backend ignoraria.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data inválida, intervalo invertido, página além do
        200º documento ou nome fora de uma lista completa do site. `PastaRecusadaError` (subclasse) quando a
        pasta de `retomada` guarda outra busca, está corrompida, em
        uso ou tem arquivos alheios.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Resposta sem `documentos` ou
        `quantidadeTotal`, página vazia ou repetida. Herda de
        `ValueError`; a página reprovada não é gravada.
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – O backend recusou a busca e disse por quê
        (403 ou 400 com `userMessage`). Subclasse de
        `PaginaInesperadaError`; no 400 sai
        `BuscaRecusadaPeloBackendError`,
        também `requests.HTTPError`.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta 200 sem corpo JSON depois das
        tentativas do perfil `listagem`.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O WAF (CloudFront) bloqueou a requisição.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – A requisição falhou depois de outra página
        baixada; `.resultado` traz o que veio (com `retomada`, o
        que está na pasta) e `causa_original(erro)` chega ao erro de
        origem.
  * **RespostaInesperadaDaDivisaoError** – Documento fora da janela na
        primeira janela da divisão, antes de qualquer outra página.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – IP bloqueado por excesso de requisições (429
        com espera de horas) ou recusa HTTP 400. O 400 passageiro
        `Request execution cancelled` é repetido até 20 vezes por
        página; persistindo, sai `FalhaPassageiraDoBackendError`.
  * [**BaseException**](https://docs.python.org/3/builtins/exceptions.html#BaseException) – Falha de coleta, parse ou interrupção manual, com
        nota sobre as páginas preservadas ou a pasta de `retomada`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> falcao = jus.scraper("falcao")
>>> df = falcao.listar_decisoes("dano moral", paginas=range(1, 3),
...                  tribunais=["TST", "TRT3"],
...                  ordenacao="menos_recente",
...                  data_juntada_fim="2024-12-31")
```

#### contar_por_tribunal(pesquisa=None, \*\*kwargs)

Conta os documentos de cada tribunal numa coleção e num período, num pedido só.

Use antes de coletar: compare o mês com o mesmo mês do ano anterior. O tribunal
que parou de mandar decisões ao site aparece com `0`, e a busca não avisa
disso. São os números que o site mostra ao lado dos filtros, sem o teto de
10.000 da contagem de [`listar_decisoes()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes).

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre. `None` conta tudo o que há na coleção e no
    período. Palavras soltas contam os documentos com qualquer uma delas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcontarportribunalfalcao) de
    `InputContarPorTribunalFalcao`. O período é o da data de juntada,
    e não o do julgamento.
* **Retorna:**
  Uma linha por tribunal, na ordem do site, com `tribunal` (`TST`, `TRT1`) e
  : `n`. O tribunal sem documento sai com `0`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Coleção fora do domínio, ou período em `precedentes`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data inválida ou intervalo invertido.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Resposta sem a lista de tribunais, ou em que eles não
        somam o total da coleção.
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – O backend recusou a busca e disse por quê.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta 200 sem corpo JSON depois das tentativas
        do perfil `listagem`.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O WAF (CloudFront) bloqueou a requisição.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – IP bloqueado por excesso de requisições (429 com espera de
        horas) ou recusa HTTP 400. O pedido conta para o limite diário do site.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> falcao = jus.scraper("falcao")
>>> novembro = falcao.contar_por_tribunal(
...     data_juntada_inicio="2026-11-01", data_juntada_fim="2026-11-30")
>>> novembro[novembro["n"] == 0]
```

#### listar_decisoes_download(pesquisa=None, paginas=None, diretorio=None, \*\*kwargs)

Baixa as páginas cruas (JSON) da busca de [`listar_decisoes()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes) para um diretório.

Cada chamada cria o subdiretório `falcao_{colecao}_<sufixo aleatório>`, com um arquivo
`{colecao}_{pagina:04d}.json` por página, então buscas no mesmo `diretorio` não se
misturam. Com `retomada`, as páginas vão só para o banco SQLite dessa pasta, sem o JSON bruto.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca; obrigatório.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de `download_path`; criada se não existir.
    Não combina com `retomada`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros e opções de [`listar_decisoes()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes), inclusive `retomada`.
* **Retorna:**
  Caminho do subdiretório criado ou, com `retomada`, da própria pasta.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `diretorio` e `retomada` vêm juntos.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

Os avisos (`UserWarning`) e os demais erros são os de [`listar_decisoes()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes).

#### listar_decisoes_parse(diretorio)

Lê as páginas baixadas por [`listar_decisoes_download()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes_download).

Aceita a pasta de `retomada` ou uma pasta de JSON, lida recursivamente: o caminho devolvido
pelo download ou uma pasta-mãe com várias buscas (sem a pasta de `retomada` dentro dela).

* **Parâmetros:**
  **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Pasta com os arquivos JSON, ou a pasta de `retomada`.
* **Retorna:**
  As linhas de todas as páginas, com as colunas de [`listar_decisoes()`](#juscraper.aggregators.falcao.client.FalcaoScraper.listar_decisoes).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Diretório de download; sem caminho informado, um temporário criado na primeira leitura.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

#### set_download_path(path)

Define a pasta dos downloads.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta onde os `*_download` gravam os arquivos; com `None`,
  uma pasta temporária é criada no primeiro uso.
* **Tipo de retorno:**
  None

### Exemplo

```pycon
>>> import juscraper as jus
>>> tse = jus.scraper("tse")
>>> tse.set_download_path("dados/tse")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.aggregators.falcao.schemas.InputListarDecisoesFalcao

Base: `SearchBase`, `AutoChunkMixin`, `RetomadaMixin`

Filtros de `FalcaoScraper.listar_decisoes()`.

#### *field* colecao *: Colecao* *= 'acordaos'*

Uma de `acordaos`, `sentencas`, `decisoesmonocraticas`, `precedentes`, `recursorevista`; `precedentes` traz enunciados (súmulas, OJs), e não decisões, e `recursorevista`, a decisão do TRT que admite ou não o recurso de revista, e não o julgamento dele no TST, que está em `acordaos`.

#### *field* tamanho_pagina *: InteiroSemBool* *= 10*

Só `5` ou `10`, os tamanhos que o backend libera sem login.

#### *field* tribunais *: FiltroCsv* *= None*

Siglas, como `TST` ou `TRT3`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao); `STF` e `STJ` só têm documentos em `precedentes`. Um valor, uma lista ou valores separados por vírgula.

#### *field* relator *: FiltroCsv* *= None*

O nome como no site, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). Um valor, uma lista ou valores separados por vírgula.

#### *field* orgao_julgador *: FiltroCsv* *= None*

O nome como no site, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). Um valor, uma lista ou valores separados por vírgula. `5ª Turma` leva também a `05ª Turma` do TRT3, se a lista do site a traz; para a de um tribunal só, some `tribunais`. O tribunal que a escreve por extenso (`Quinta Turma`) fica de fora.

#### *field* classe *: FiltroCsv* *= None*

Siglas da classe, como `ROT` ou `ATOrd`, as da coluna `classe_sigla` ([pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao)), e não o nome por extenso; não vale em `precedentes`. Um valor, uma lista ou valores separados por vírgula.

#### *field* fase_processual *: FiltroCsv* *= None*

Só com `colecao="sentencas"`: `CO` (Conhecimento), `EX` (Execução), `LIQ` (Liquidação), `ARQ` (Arquivado), `FASE PROCESSUAL - SEM INFORMAÇÃO` (Sem informação), pela sigla ou [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). Um valor, uma lista ou valores separados por vírgula.

#### *field* prioridade *: FiltroCsv* *= None*

O nome como no site, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). Um valor, uma lista ou valores separados por vírgula. Não vale em `precedentes`.

#### *field* tem_ementa *: [bool](https://docs.python.org/3/builtins/functions.html#bool) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

`True`, só os documentos com ementa, e só com `colecao="acordaos"`; `False`, só os sem ementa.

#### *field* somente_ementa *: [bool](https://docs.python.org/3/builtins/functions.html#bool) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Busca o termo só nas ementas, e então só nos documentos com ementa; só com `colecao="acordaos"`, e não combina com `tem_ementa=False`.

#### *field* ordenacao *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Uma de `mais_relevante`, `mais_recente`, `menos_recente`. Sem ela, `menos_recente` na coleta de todas as páginas e com `retomada`, salvo em `precedentes`; nos demais casos, a relevância do backend.

#### *field* data_juntada_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_juntada_fim *: DataConvertida* *= None*

Sem o início, a busca envia `dataInicio=1900-01-01`, porque o backend recusa `dataFim` sozinho; fim anterior a essa data é recusado.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.aggregators.falcao.schemas.InputContarPorTribunalFalcao

Base: [`BaseModel`](https://pydantic.dev/docs/validation/latest/api/pydantic/base_model/#pydantic.BaseModel)

Filtros de `FalcaoScraper.contar_por_tribunal()`.

#### *field* pesquisa *: NoneUsaOPadrao[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= ''*

#### *field* colecao *: Colecao* *= 'acordaos'*

Uma de `acordaos`, `sentencas`, `decisoesmonocraticas`, `precedentes`, `recursorevista`.

#### *field* data_juntada_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_juntada_fim *: DataConvertida* *= None*

As duas datas não valem em `precedentes`, que não tem data de juntada.
