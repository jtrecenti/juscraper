# TJDFT: `TJDFTScraper`

Referência completa do raspador do TJDFT. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJDFT](../tribunais/tjdft.html.md).

### *class* juscraper.courts.tjdft.client.TJDFTScraper

Base: `ConstrutorMixin`, `CjsgScraper`

Raspador do Tribunal de Justiça do Distrito Federal e dos Territórios (TJDFT).

#### cpopg(id_cnj)

Consulta processual de primeiro grau não implementada.

* **Levanta:**
  [**NotImplementedError**](https://docs.python.org/3/builtins/exceptions.html#NotImplementedError) – Sempre, pois este raspador não oferece a consulta.
* **Parâmetros:**
  * **self** (*HTTPScraper*)
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
* **Tipo de retorno:**
  [*NoReturn*](https://docs.python.org/3/library/typing.html#typing.NoReturn)

#### cposg(id_cnj)

Consulta processual de segundo grau não implementada.

* **Levanta:**
  [**NotImplementedError**](https://docs.python.org/3/builtins/exceptions.html#NotImplementedError) – Sempre, pois este raspador não oferece a consulta.
* **Parâmetros:**
  * **self** (*HTTPScraper*)
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
* **Tipo de retorno:**
  [*NoReturn*](https://docs.python.org/3/library/typing.html#typing.NoReturn)

#### INPUT_CJSG

apelido de [`InputCJSGTJDFT`](#juscraper.courts.tjdft.schemas.InputCJSGTJDFT)

#### \_\_init_\_(`*`, sleep_time=1.0, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira e entre uma busca e a seguinte. Default 1.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador, os de
    `perfis_http` (ver `RequestPolicy`),
    por exemplo `{"cjsg": {"timeout": 60, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjdft.client.TJDFTScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjdft.client.TJDFTScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjdft.client.TJDFTScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjdft.client.TJDFTScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjdft.client.TJDFTScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjdft.client.TJDFTScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos e decisões monocráticas no TJDFT; com `data_julgamento_*`, só acórdãos.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre. Palavras soltas trazem as decisões
    com todas elas; aspas buscam a frase exata.
  * **paginas** – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjdft) de `InputCJSGTJDFT`.

Cada intervalo de data vai à API só com as duas pontas: a que falta é
preenchida, o fim com a data atual e o início com 01/01/1990. A API
compara a data em UTC do instante que guarda, e as colunas de data saem
no horário de Brasília: a publicação das 21:00 às 23:59 de Brasília entra
na janela do dia seguinte e sai com o dia em que foi publicada.

`data_julgamento_*` traz só acórdãos: a API não preenche a data de
julgamento das decisões monocráticas, e o filtro as deixa de fora. Para
ter os dois tipos num período, use só `data_publicacao_*`.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `pesquisa` ausente, ou filtro desconhecido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data inválida, ou início posterior ao fim.
  * **ValidationError** – Filtro inválido, como `tamanho_pagina` acima de 40.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON (corpo vazio ou HTML)
        depois das tentativas do perfil `"cjsg"`, ou JSON que não é objeto.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Primeira página sem `hits.value`, ou página
        dentro do total sem `registros`, vazia ou com os de outra.
* **Avisos:**
  * **\`\`MonocraticasSemDataDeJulgamentoWarning\`\`** – Busca com
  * **\`\`data_julgamento_\*\`\`, que deixa de fora as monocráticas (subclasse**
  * **de \`\`UserWarning\`\`, em \`\`juscraper.courts.tjdft.exceptions\`\`).**
  * **\`\`UserWarning\`\`** – Intervalo de datas com uma ponta só.
* **Retorna:**
  Uma linha por acórdão ou decisão monocrática; as chaves da API sem
  : nome canônico (`decisao`, `codigoClasseCnj`,
    `turmaRecursal`…) saem com o nome da API, e os códigos
    (`codigoClasseCnj`…) em `Int64`, mesmo quando a API os manda
    em texto. As datas são as do
    instante da API no horário de Brasília (`2026-10-28T03:00:00.000Z`
    vira 28/10/2026, e `2026-11-14T00:56:36.000Z`, 13/11/2026 21:56:36
    em `data_hora_publicacao`); nas monocráticas (`base == "decisoes"`),
    `data_julgamento` fica vazia. `inteiro_teor` traz o texto inteiro
    do acórdão, um parágrafo por linha, ou da monocrática, numa linha só,
    como a API a manda, até a assinatura; fica vazio no acórdão que a API
    marca com `possuiInteiroTeor=False`.
    No acórdão, `ementa` é a ementa, e `decisao`, só a linha do
    resultado (“NEGAR PROVIMENTO. UNÂNIME.”); na monocrática, `ementa`
    repete o texto inteiro, numa linha só. `instancia`, do nome do
    órgão, diz de quem é a decisão: `"segundo_grau"` ou
    `"turma_recursal"`. O `turmaRecursal` da API falta nas
    monocráticas e vem falso nas Turmas Recursais Reunidas.
    `tipo_decisao` é `"acordao"`, `"monocratica"` ou, nas
    decisões da Presidência, `"decisao_presidencia"`, pela base da
    API.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjdft = jus.scraper("tjdft")
>>> df = tjdft.cjsg(
...     "lucros cessantes",
...     paginas=1,
...     data_publicacao_inicio="01/01/2024",
...     data_publicacao_fim="31/03/2024",
... )
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjdft.schemas.InputCJSGTJDFT

Base: `SearchBase`, `DataJulgamentoMixin`, `DataPublicacaoMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJDFTScraper.cjsg()`; as datas viram `termosAcessorios` no corpo enviado à API.

#### *field* sinonimos *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Inclui sinônimos do termo na busca.

#### *field* espelho *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Busca no espelho do acórdão, que traz a ementa.

#### *field* buscar_em *: NoneUsaOPadrao[BuscarEm]* *= 'ementa'*

`inteiro_teor` soma o inteiro teor ao espelho e amplia o resultado; `None` usa o padrão.

#### *field* tamanho_pagina *: NoneUsaOPadrao[TamanhoPagina]* *= 40*

Acima do máximo, a API responde HTTP 400. `None` usa o padrão.

* **Constraints:**
  - **le** = 40
  - **gt** = 0

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*
