# Datajud: `DatajudScraper`

Referência completa do raspador do Datajud. Para uma visão geral, com exemplos e imagens do site, veja a [página do Datajud](../tribunais/datajud.html.md).

### *class* juscraper.aggregators.datajud.client.DatajudScraper

Base: `HTTPScraper`

Raspador da API pública do DataJud (CNJ).

As buscas repetem 429, 502 e 503 com espera; em 504 ou timeout, a busca é
refeita uma vez com `size` menor.

#### INPUT_LISTAR_PROCESSOS

apelido de [`InputListarProcessosDataJud`](#juscraper.aggregators.datajud.schemas.InputListarProcessosDataJud)

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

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
(`size=0` e `track_total_hits`). O que se conta são registros, um
por grau em que o processo tramitou: o que teve recurso conta mais de
uma vez. A contagem é do que está no índice, e não do que o tribunal
recebeu: em alguns tribunais faltam muitos processos antigos, e uma série
por ano pode crescer só por isso (ver
[O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.html)).

O tempo de uma contagem grande varia com a carga do servidor, e não só com o
período pedido. Se `error` for `"timeout"` ou `"http_504"`, repita a chamada.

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
que os tribunais gravam (ISO e `AAAAMMDDhhmmss`). O número da Justiça
Federal de Minas anterior ao TRF6 (`4.01.38xx`) é procurado no TRF1 e no
TRF6, e o processo que está nos dois sai com os registros de cada um. O DataJud
não tem todos os processos: sem `paginas`, um
`NumerosNaoEncontradosWarning`
diz quantos números não vieram, e quais.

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

#### *static* tabela_movimentos(processos)

Abre os movimentos de `listar_processos(mostrar_movs=True)`: uma linha por movimento, sem pedido novo.

A API não diz quem pratica cada ato. `agente` e `ramo` saem da tabela de
movimentos do CNJ (TPU, versão de 05/11/2026), em que todo código fica abaixo
de `Magistrado` ou de `Serventuário`:

- o agente é o da tabela, e não a pessoa que praticou o ato. A juntada de
  petição sai como `Serventuário`, embora a petição seja do advogado, e o ato
  do assessor não se separa do ato do juiz;
- o movimento sem código, ou com código fora da tabela, sai com `agente` e
  `ramo` vazios;
- o DataJud pode ter menos movimentos que o portal do tribunal, e parte dos
  processos vem sem nenhum: eles não têm linha aqui.

* **Parâmetros:**
  **processos** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – A tabela de [`listar_processos()`](#juscraper.aggregators.datajud.client.DatajudScraper.listar_processos) com `mostrar_movs=True`,
  inteira ou filtrada.
* **Retorna:**
  *Uma linha por movimento, na ordem dos processos e, em cada um, da data* –     `processo`, `tribunal`, `grau` e `id` (o registro do DataJud), `data`
  e `data_hora` (como a API grava: ela diz UTC, mas no TJES é a hora de Brasília), `codigo` e
  `movimento` (o nome que a API traz ou, na falta dele, o da tabela do CNJ),
  `complementos`, em texto, `orgao_julgador` (o do movimento), `agente` e
  `ramo` (o nível abaixo do agente, como `Despacho` ou `Distribuidor`).
* **Levanta:**
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Tabela sem a coluna `movimentos`.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Coluna `movimentos` em texto, como volta de um CSV.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> dj = jus.scraper("datajud")
>>> processos = dj.listar_processos(numero_processo="1000413-22.2017.8.26.0415", mostrar_movs=True)
>>> movimentos = dj.tabela_movimentos(processos)
>>> movimentos.groupby("agente").size()
```

#### *static* tabela_resultados(processos)

Diz o resultado do julgamento de cada processo (procedente, acordo, não provido…), sem pedido novo.

O resultado sai dos movimentos de `listar_processos(mostrar_movs=True)`, pela
tabela de movimentos do CNJ (TPU, versão de 05/11/2026). É o que o tribunal
registrou, e não a leitura da decisão:

- num processo com mais de um julgamento, `resultado` é o do primeiro. Os
  outros ficam em `demais_resultados`, com a data. A sentença pode ter sido
  anulada depois, e a de uma ação pode vir antes da de outra no mesmo processo;
- os julgamentos do mesmo instante, como os dos recursos das duas partes, saem na
  ordem do código: confira `demais_resultados` antes de contar;
- os embargos de declaração, a pronúncia, a homologação da decisão de juiz leigo e o
  habeas corpus de ofício não dizem o resultado do processo e só aparecem em
  `demais_resultados`;
- o processo sem movimento de julgamento sai com `resultado` vazio, o que não
  quer dizer improcedente nem pendente: o DataJud pode não ter o movimento;
- o julgamento sem categoria, como a decretação de falência, sai com `resultado` vazio e com
  `codigo` e `movimento` preenchidos.

`data` e `data_hora` são como em [`tabela_movimentos()`](#juscraper.aggregators.datajud.client.DatajudScraper.tabela_movimentos), sem converter o fuso.
As taxas de acerto medidas estão em
[Resultado do julgamento no DataJud](https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html#resultado-do-julgamento-no-datajud).

* **Parâmetros:**
  **processos** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – A tabela de [`listar_processos()`](#juscraper.aggregators.datajud.client.DatajudScraper.listar_processos) com `mostrar_movs=True`,
  inteira ou filtrada.
* **Retorna:**
  Uma linha por registro do DataJud, na ordem da tabela recebida. O processo que
  : passou por dois graus tem ao menos duas. As colunas são `processo`, `tribunal`,
    `grau`, `id`, `resultado`, `codigo` e `movimento` (os do julgamento
    escolhido), `data`, `data_hora`, `orgao_julgador` e `demais_resultados`, em
    texto. Os valores de `resultado` são:
    - do pedido: `procedente`, `procedente_em_parte`, `improcedente`, `acordo`,
      `renuncia`, `prescricao_ou_decadencia`, `sem_resolucao_do_merito` e
      `extincao_da_execucao`;
    - de mandado de segurança, habeas corpus e semelhantes: `concedido`,
      `concedido_em_parte` e `denegado`;
    - do processo penal: `absolvicao_sumaria` e `extincao_da_punibilidade`. A
      condenação sai como `procedente`;
    - do recurso: `provido`, `provido_em_parte`, `nao_provido`,
      `nao_conhecido`, `seguimento_negado` e `prejudicado`.
* **Levanta:**
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Tabela sem a coluna `movimentos`.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Coluna `movimentos` em texto, como volta de um CSV.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> dj = jus.scraper("datajud")
>>> processos = dj.listar_processos(
...     tribunal="TJES", tipos_movimentacao=["sentenca"], mostrar_movs=True, paginas=1
... )
>>> resultados = dj.tabela_resultados(processos)
>>> resultados.groupby(["grau", "resultado"]).size()
```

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

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* numero_processo *: Annotated[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None), NumeroDeProcessoConferido(na_lista=True), ImpressaoNaIdentidade()]* *= None*

Um número CNJ ou uma lista deles; sem `tribunal`, o índice vem dos dígitos de justiça e tribunal do número (`4.01.38xx`, da Justiça Federal de Minas, vai ao TRF1 e ao TRF6).

#### *field* tribunal *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Sigla que escolhe o índice, como `"TJSP"`, `"TRT2"` ou `"TRE-SP"`.

#### *field* ano_ajuizamento *: [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Não combina com `data_ajuizamento_inicio` nem `data_ajuizamento_fim`.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Código da classe processual na TPU do CNJ, como `"436"`. Só casa o código exato: o de uma classe que tem outras abaixo dela não traz os processos dessas.

#### *field* assunto *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_coerce_to_str_list, json_schema_input_type=[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | [int](https://docs.python.org/3/builtins/functions.html#int)] | [None](https://docs.python.org/3/builtins/constants.html#None)), SemItemVazio]* *= None*

Códigos de assunto na TPU do CNJ, cada um exato, como em `classe`.

#### *field* data_ajuizamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_ajuizamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* tipos_movimentacao *: NomeOuLista* *= None*

Categorias de movimentação, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): `decisao` (o ramo 3, Decisão, da TPU, sem os despachos); `sentenca` (os códigos de `julgamento` que registram sentença, sem recursos nem embargos de declaração); `julgamento` (o ramo 193, Julgamento: sentenças e acórdãos, com e sem resolução do mérito); `tutela` (tutela provisória e liminar, concedidas, negadas, revogadas, ratificadas ou prejudicadas: 332, 889, 785, 347, 339, 892, 792, 348, 12207, 12211, 12209, 12359); `transito_julgado` (848). O processo entra se tiver ao menos um dos códigos, somados aos de `movimentos_codigo`, que aceita qualquer outro, como o despacho (11009) e o mero expediente (11010). Os tribunais usam os códigos de sentença também nas ações originárias, como o habeas corpus; a coluna `grau` de `listar_processos` as separa. A lista inteira, com o nome de cada código na TPU do CNJ, está em `juscraper.aggregators.datajud.movimentos`.

#### *field* movimentos_codigo *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[int](https://docs.python.org/3/builtins/functions.html#int)] | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_coerce_to_int_list, json_schema_input_type=[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None)), SemItemVazio]* *= None*

Códigos TPU de movimentos.

#### *field* orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome do órgão julgador, como `"Vara Civel de Brasilia"`, buscado como expressão: as palavras na ordem dada, sem distinguir maiúsculas, [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome).

#### *field* query *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), Any] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Query Elasticsearch que vai literalmente na chave `query` do payload, no formato de [https://datajud-wiki.cnj.jus.br/api-publica/](https://datajud-wiki.cnj.jus.br/api-publica/): dá o que a requisição direta a `/<alias>/_search` dá (`must_not`, `should` com `minimum_should_match`, `range` em qualquer campo, `wildcard`, `nested`…). Não combina com os demais filtros e exige `tribunal`; a paginação (`size`, `sort`, `_source`, `search_after`) continua com a biblioteca.

### *pydantic model* juscraper.aggregators.datajud.schemas.InputContarProcessosDataJud

Base: `_InputFiltrosDataJud`

Filtros de `DatajudScraper.contar_processos()`, sem a paginação, que não se aplica à contagem.

#### *field* numero_processo *: Annotated[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None), NumeroDeProcessoConferido(na_lista=True), ImpressaoNaIdentidade()]* *= None*

Um número CNJ ou uma lista deles; sem `tribunal`, o índice vem dos dígitos de justiça e tribunal do número (`4.01.38xx`, da Justiça Federal de Minas, vai ao TRF1 e ao TRF6).

#### *field* tribunal *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Sigla que escolhe o índice, como `"TJSP"`, `"TRT2"` ou `"TRE-SP"`.

#### *field* ano_ajuizamento *: [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Não combina com `data_ajuizamento_inicio` nem `data_ajuizamento_fim`.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Código da classe processual na TPU do CNJ, como `"436"`. Só casa o código exato: o de uma classe que tem outras abaixo dela não traz os processos dessas.

#### *field* assunto *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_coerce_to_str_list, json_schema_input_type=[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | [int](https://docs.python.org/3/builtins/functions.html#int)] | [None](https://docs.python.org/3/builtins/constants.html#None)), SemItemVazio]* *= None*

Códigos de assunto na TPU do CNJ, cada um exato, como em `classe`.

#### *field* data_ajuizamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_ajuizamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* tipos_movimentacao *: NomeOuLista* *= None*

Categorias de movimentação, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): `decisao` (o ramo 3, Decisão, da TPU, sem os despachos); `sentenca` (os códigos de `julgamento` que registram sentença, sem recursos nem embargos de declaração); `julgamento` (o ramo 193, Julgamento: sentenças e acórdãos, com e sem resolução do mérito); `tutela` (tutela provisória e liminar, concedidas, negadas, revogadas, ratificadas ou prejudicadas: 332, 889, 785, 347, 339, 892, 792, 348, 12207, 12211, 12209, 12359); `transito_julgado` (848). O processo entra se tiver ao menos um dos códigos, somados aos de `movimentos_codigo`, que aceita qualquer outro, como o despacho (11009) e o mero expediente (11010). Os tribunais usam os códigos de sentença também nas ações originárias, como o habeas corpus; a coluna `grau` de `listar_processos` as separa. A lista inteira, com o nome de cada código na TPU do CNJ, está em `juscraper.aggregators.datajud.movimentos`.

#### *field* movimentos_codigo *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[int](https://docs.python.org/3/builtins/functions.html#int)] | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_coerce_to_int_list, json_schema_input_type=[list](https://docs.python.org/3/builtins/stdtypes.html#list)[[int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None)), SemItemVazio]* *= None*

Códigos TPU de movimentos.

#### *field* orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome do órgão julgador, como `"Vara Civel de Brasilia"`, buscado como expressão: as palavras na ordem dada, sem distinguir maiúsculas, [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome).

#### *field* query *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), Any] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Query Elasticsearch que vai literalmente na chave `query` do payload, no formato de [https://datajud-wiki.cnj.jus.br/api-publica/](https://datajud-wiki.cnj.jus.br/api-publica/): dá o que a requisição direta a `/<alias>/_search` dá (`must_not`, `should` com `minimum_should_match`, `range` em qualquer campo, `wildcard`, `nested`…). Não combina com os demais filtros e exige `tribunal`; a paginação (`size`, `sort`, `_source`, `search_after`) continua com a biblioteca.
