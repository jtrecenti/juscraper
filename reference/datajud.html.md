# Datajud: `DatajudScraper`

Referência completa do raspador do Datajud. Para uma visão geral, com exemplos e imagens do site, veja a [página do Datajud](../tribunais/datajud.html.md).

### *class* juscraper.aggregators.datajud.client.DatajudScraper

Base: `HTTPScraper`

Raspador da API pública do DataJud (CNJ).

As buscas repetem 429, 502 e 503 com espera; em 504 ou timeout, a busca é
refeita uma vez com `size` menor.

#### INPUT_LISTAR_PROCESSOS

apelido de [`InputListarProcessosDataJud`](#juscraper.aggregators.datajud.schemas.InputListarProcessosDataJud)

#### \_\_init_\_(api_key=None, `*`, sleep_time=0.5, politica=None)

Cria o raspador do DataJud.

* **Parâmetros:**
  * **api_key** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Chave da API pública. Default: `DEFAULT_API_KEY`,
    a chave pública do CNJ. O CNJ troca essa chave de tempos em
    tempos e publica a vigente em `WIKI_DA_CHAVE`; com a
    chave padrão recusada (HTTP 401), passe a vigente aqui.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Intervalo mínimo, em segundos, do fim de uma busca ao
    começo da seguinte: entre as páginas e, em
    [`contar_processos()`](#juscraper.aggregators.datajud.client.DatajudScraper.contar_processos), entre os tribunais.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajuste do perfil HTTP `"busca"`, usado por
    [`listar_processos()`](#juscraper.aggregators.datajud.client.DatajudScraper.listar_processos) e [`contar_processos()`](#juscraper.aggregators.datajud.client.DatajudScraper.contar_processos), como em
    `politica={"busca": {"timeout": 180, "max_retries": 5}}`.
    Aceita cinco campos. `timeout` (default 60 s) é um número
    positivo e finito de segundos ou o par `(conexão, leitura)`;
    `None`, que esperaria indefinidamente, é recusado. Consultas
    grandes podem passar de 60 s já na primeira página.
    `max_retries` (default 3, contando a primeira),
    `base_backoff` (default 2, espera de `base_backoff **
    tentativa` segundos, ou o `Retry-After` numérico),
    `max_backoff` (default 300, teto em segundos dessa espera
    exponencial) e `max_retry_after` (default 300, teto em
    segundos do `Retry-After`) regem as novas tentativas em HTTP
    429, 502 e 503, como o 429 que o DataJud devolve quando a fila
    de busca enche.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `politica` cita perfil desconhecido, campo
      fora dos cinco aceitos ou valor inválido.
* **Tipo de retorno:**
  None

#### contar_processos(\*\*kwargs)

Conta processos no DataJud, por tribunal, sem baixar nenhum.

Útil para medir uma coleta antes de fazê-la. Pede a contagem exata
(`size=0` e `track_total_hits`).

* **Parâmetros:**
  **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcontarprocessosdatajud) de
  `InputContarProcessosDataJud`: os de [`listar_processos()`](#juscraper.aggregators.datajud.client.DatajudScraper.listar_processos),
  sem a paginação. `None` omite o filtro.
* **Retorna:**
  Uma linha por tribunal, com `tribunal`, `alias` (índice),
  : `count` (`Int64`) e `relation` (`"eq"` exato ou `"gte"`
    truncado). Na consulta que falha, `count` sai `<NA>` e `error`
    traz o motivo (`"http_500"`, `"timeout"`, `"json_invalido"`,
    `"retry_esgotado_429"`, `"conexao"`, `"resposta_inesperada"`,
    `"resposta_parcial"`…); o motivo que encerra, como o bloqueio,
    deixa os tribunais seguintes sem pedido. Interrupção manual e
    `ImportError` propagam como vieram.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, combinação recusada
        (`ano_ajuizamento` com `data_ajuizamento_*`, `query` com outro
        filtro) ou busca sem `tribunal` e sem `numero_processo`.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – No 401 (chave recusada), que interrompe a
        contagem; as notas trazem as falhas anteriores e onde está a chave
        vigente, a passar em `api_key=`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> dj = jus.scraper("datajud")
>>> dj.contar_processos(tribunal="TJSP", ano_ajuizamento=2023, classe="436")
  tribunal             alias  count relation error
0     TJSP  api_publica_tjsp  12345       eq   None
```

#### listar_processos(paginas=None, \*\*kwargs)

Lista processos do DataJud via API pública do CNJ.

Os processos vêm na ordem do identificador interno do DataJud, que começa
pelo tribunal, pela classe e pelo grau. As primeiras páginas trazem, em
geral, processos de uma classe só, e `paginas=1` não serve de amostra. Sem
`paginas`, a coleta baixa todos os processos da busca, e o tribunal inteiro
se não houver filtro; acima de 100 pedidos por tribunal, sai um
`UserWarning` com o total e o número de pedidos. [`contar_processos()`](#juscraper.aggregators.datajud.client.DatajudScraper.contar_processos)
dá o total antes.

O índice sai de `tribunal` ou dos dígitos de `numero_processo`, que
pode cruzar tribunais. As datas vão a `dataAjuizamento` nas duas formas
que os tribunais gravam (ISO e `AAAAMMDDhhmmss`).

Com `retomada`, cada busca vai para a pasta com o cursor da seguinte;
repetir a chamada com os mesmos parâmetros e a mesma pasta continua de
onde parou, e o retorno traz a pasta inteira.

* **Parâmetros:**
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based: `int` (`3` são as três primeiras),
    `list`, `range` ou `None` (todas). O cursor `search_after`
    só avança: a coleta percorre da página 1 até a maior pedida e
    descarta as demais.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistarprocessosdatajud) de
    `InputListarProcessosDataJud`. `None` omite o filtro.
* **Retorna:**
  Uma linha por processo, com o `_source` do Elasticsearch em camelCase,
  : menos o número do processo, que sai em `processo`, no formato CNJ,
    e os dicionários `classe` e `orgaoJulgador`, abertos em `classe`
    e `orgao_julgador` (o nome) e `classe_codigo`,
    `orgao_julgador_codigo` e `orgao_julgador_codigo_municipio_ibge`.
    `assuntos` segue a lista da API.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, combinação recusada
        (`ano_ajuizamento` com `data_ajuizamento_*`, `query` com outro
        filtro) ou busca sem `tribunal` e sem `numero_processo`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de começar a coleta: HTTP, timeout,
        JSON inválido, resposta parcial do Elasticsearch ou cursor que não
        avançou. `resultado` traz o que veio (inclusive os `hits` válidos
        de uma resposta parcial), `falhas` as falhas e
        `causa_original(erro)` chega à causa, como `RetryExhaustedError`
        (`.status_code`) ou `InvalidJSONResponseError` (`.url`,
        `.status_code`, `.snippet`).
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – No 401 (chave recusada), que interrompe a coleta
        sem consultar os aliases seguintes; as notas trazem as falhas
        anteriores e onde está a chave vigente, a passar em `api_key=`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> dj = jus.scraper("datajud")
>>> df = dj.listar_processos(
...     tribunal="TRF1",
...     data_ajuizamento_inicio="2024-01-01",
...     data_ajuizamento_fim="2024-03-31",
...     tipos_movimentacao=["decisao", "sentenca"],
...     paginas=range(1, 3),
... )
>>> # query Elasticsearch, para o que os filtros não expressam
>>> df = dj.listar_processos(
...     tribunal="TRF1",
...     query={"bool": {"must_not": [{"exists": {"field": "orgaoJulgador.nome"}}]}},
...     paginas=1,
... )
```

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.aggregators.datajud.schemas.InputListarProcessosDataJud

Base: `_InputFiltrosDataJud`, `PaginasMixin`, `RetomadaMixin`

Filtros de `DatajudScraper.listar_processos()`.

#### *field* mostrar_movs *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Inclui `movimentos` e `movimentacoes` em cada processo; sem eles, a paginação é mais leve. `tipos_movimentacao` e `movimentos_codigo` escolhem os processos, mas não mostram as movimentações: para ver a que casou com o filtro, e a data dela, use `mostrar_movs=True`.

#### *field* tamanho_pagina *: TamanhoPagina* *= 5000*

Processos por requisição (`size`). No `HTTP 504` ou no timeout, o cliente repete o pedido com `size // 4`, com `UserWarning`, e passa a buscar cada página em pedaços desse tamanho; `paginas` continua contando páginas de `tamanho_pagina`. Valores perto do teto da API são instáveis.

* **Constraints:**
  - **ge** = 10
  - **le** = 10000
  - **gt** = 0
  - **func** = <function \_reject_bool at 0x7fea7f23d1c0>
  - **json_schema_input_type** = PydanticUndefined

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* numero_processo *: Annotated[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None), NumeroDeProcessoConferido(na_lista=True), ImpressaoNaIdentidade()]* *= None*

Um número CNJ ou uma lista deles; sem `tribunal`, o índice vem dos dígitos de justiça e tribunal do número.

* **Constraints:**
  - **digitos** = (20,)
  - **na_lista** = True

#### *field* tribunal *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Sigla que escolhe o índice, como `"TJSP"`, `"TRT2"` ou `"TRE-SP"`.

#### *field* ano_ajuizamento *: [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Não combina com `data_ajuizamento_inicio` nem `data_ajuizamento_fim`.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Código da classe processual na TPU do CNJ, como `"436"`.

#### *field* assunto *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_coerce_to_str_list, json_schema_input_type=[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | [int](https://docs.python.org/3/builtins/functions.html#int)] | [None](https://docs.python.org/3/builtins/constants.html#None)), SemItemVazio]* *= None*

Códigos de assunto na TPU do CNJ.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* data_ajuizamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_ajuizamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* tipos_movimentacao *: NomeOuLista* *= None*

Categorias de movimentação, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): `decisao` (o ramo 3, Decisão, da TPU, sem os despachos); `sentenca` (os códigos de `julgamento` que registram sentença, sem recursos nem embargos de declaração); `julgamento` (o ramo 193, Julgamento: sentenças e acórdãos, com e sem resolução do mérito); `tutela` (tutela provisória e liminar, concedidas, negadas, revogadas, ratificadas ou prejudicadas: 332, 889, 785, 347, 339, 892, 792, 348, 12207, 12211, 12209, 12359); `transito_julgado` (848). O processo entra se tiver ao menos um dos códigos, somados aos de `movimentos_codigo`, que aceita qualquer outro, como o despacho (11009) e o mero expediente (11010). Os tribunais usam os códigos de sentença também nas ações originárias, como o habeas corpus; a coluna `grau` de `listar_processos` as separa. A lista inteira, com o nome de cada código na TPU do CNJ, está em `juscraper.aggregators.datajud.movimentos`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* movimentos_codigo *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[int](https://docs.python.org/3/builtins/functions.html#int)] | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_coerce_to_int_list, json_schema_input_type=[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None)), SemItemVazio]* *= None*

Códigos TPU de movimentos.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome do órgão julgador, como `"Vara Civel de Brasilia"`, buscado como expressão: as palavras na ordem dada, sem distinguir maiúsculas, [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome).

#### *field* query *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), Any] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Query Elasticsearch que vai literalmente na chave `query` do payload, no formato de [https://datajud-wiki.cnj.jus.br/api-publica/](https://datajud-wiki.cnj.jus.br/api-publica/): dá o que a requisição direta a `/<alias>/_search` dá (`must_not`, `should` com `minimum_should_match`, `range` em qualquer campo, `wildcard`, `nested`…). Não combina com os demais filtros e exige `tribunal`; a paginação (`size`, `sort`, `_source`, `search_after`) continua com a biblioteca.

### *pydantic model* juscraper.aggregators.datajud.schemas.InputContarProcessosDataJud

Base: `_InputFiltrosDataJud`

Filtros de `DatajudScraper.contar_processos()`, sem a paginação, que não se aplica à contagem.

#### *field* numero_processo *: Annotated[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None), NumeroDeProcessoConferido(na_lista=True), ImpressaoNaIdentidade()]* *= None*

Um número CNJ ou uma lista deles; sem `tribunal`, o índice vem dos dígitos de justiça e tribunal do número.

* **Constraints:**
  - **digitos** = (20,)
  - **na_lista** = True

#### *field* tribunal *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Sigla que escolhe o índice, como `"TJSP"`, `"TRT2"` ou `"TRE-SP"`.

#### *field* ano_ajuizamento *: [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Não combina com `data_ajuizamento_inicio` nem `data_ajuizamento_fim`.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Código da classe processual na TPU do CNJ, como `"436"`.

#### *field* assunto *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_coerce_to_str_list, json_schema_input_type=[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | [int](https://docs.python.org/3/builtins/functions.html#int)] | [None](https://docs.python.org/3/builtins/constants.html#None)), SemItemVazio]* *= None*

Códigos de assunto na TPU do CNJ.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* data_ajuizamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_ajuizamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* tipos_movimentacao *: NomeOuLista* *= None*

Categorias de movimentação, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): `decisao` (o ramo 3, Decisão, da TPU, sem os despachos); `sentenca` (os códigos de `julgamento` que registram sentença, sem recursos nem embargos de declaração); `julgamento` (o ramo 193, Julgamento: sentenças e acórdãos, com e sem resolução do mérito); `tutela` (tutela provisória e liminar, concedidas, negadas, revogadas, ratificadas ou prejudicadas: 332, 889, 785, 347, 339, 892, 792, 348, 12207, 12211, 12209, 12359); `transito_julgado` (848). O processo entra se tiver ao menos um dos códigos, somados aos de `movimentos_codigo`, que aceita qualquer outro, como o despacho (11009) e o mero expediente (11010). Os tribunais usam os códigos de sentença também nas ações originárias, como o habeas corpus; a coluna `grau` de `listar_processos` as separa. A lista inteira, com o nome de cada código na TPU do CNJ, está em `juscraper.aggregators.datajud.movimentos`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* movimentos_codigo *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[int](https://docs.python.org/3/builtins/functions.html#int)] | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_coerce_to_int_list, json_schema_input_type=[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None)), SemItemVazio]* *= None*

Códigos TPU de movimentos.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome do órgão julgador, como `"Vara Civel de Brasilia"`, buscado como expressão: as palavras na ordem dada, sem distinguir maiúsculas, [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome).

#### *field* query *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), Any] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Query Elasticsearch que vai literalmente na chave `query` do payload, no formato de [https://datajud-wiki.cnj.jus.br/api-publica/](https://datajud-wiki.cnj.jus.br/api-publica/): dá o que a requisição direta a `/<alias>/_search` dá (`must_not`, `should` com `minimum_should_match`, `range` em qualquer campo, `wildcard`, `nested`…). Não combina com os demais filtros e exige `tribunal`; a paginação (`size`, `sort`, `_source`, `search_after`) continua com a biblioteca.
