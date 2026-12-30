# TJRS: `TJRSScraper`

Referência completa do raspador do TJRS. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJRS](../tribunais/tjrs.html.md).

### *class* juscraper.courts.tjrs.client.TJRSScraper

Base: `ConstrutorMixin`, `CjsgComCatalogos`, `CjsgScraper`

Raspador do Tribunal de Justiça do Rio Grande do Sul.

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

apelido de [`InputCJSGTJRS`](#juscraper.courts.tjrs.schemas.InputCJSGTJRS)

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

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjrs.client.TJRSScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjrs.client.TJRSScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjrs.client.TJRSScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjrs.client.TJRSScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjrs.client.TJRSScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjrs.client.TJRSScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

#### perfis_http *: ClassVar[Mapping[[str](https://docs.python.org/3/builtins/stdtypes.html#str), RequestPolicy]]* *= {'cjsg': RequestPolicy(timeout=(10, 30), max_retries=3, base_backoff=2.0, max_backoff=300.0, max_retry_after=300.0, retryable_statuses=frozenset({403, 500, 502, 503, 504, 429}), retry_on_timeout=True, retry_on_connection_error=True, expect_json=True)}*

nova tentativa em timeout e erro
de conexão, e prazo de conexão curto para o portal fora do ar falhar logo.

* **Type:**
  Perfil HTTP da busca de jurisprudência

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos e decisões monocráticas no TJRS, com as turmas recursais e o antigo Tribunal de Alçada.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre; obrigatório. Palavras soltas trazem
    as decisões com todas elas; aspas buscam a frase exata.
  * **paginas** – Páginas 1-based; `None` busca todas. `paginas=3` baixa
    as páginas 1 a 3.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjrs) de `InputCJSGTJRS`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `pesquisa` ausente, ou só filtros desconhecidos.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data inválida, ou início depois do fim.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Nome de `classe`, `orgao_julgador` ou `relator`
        fora da lista do portal, ou que vale para mais de um código;
        ou `tipo_processo` que só a lista distingue pelo acento e
        não vem escrito como numa das opções.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Lista do portal sem opções, lida antes da
        busca com um desses nomes ou com `tipo_processo`.
  * **ValidationError** – Os demais erros de validação.
  * **TJRSBuscaError** – O portal responde com erro do Solr, como em
        `pesquisa` com aspas sem fechar.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Página que falha depois da primeira;
        `.resultado` traz as anteriores, e a mensagem, as que faltam.
* **Avisos:**
  * **\`\`UserWarning\`\`** – Intervalo de datas só com o início ou só com o fim;
  * **\`\`tipo_processo\`\` fora da lista do portal; \`\`numero_processo\`\`**
  * **com um CNJ que não começa em 5, que pode ser de um processo do**
  * **Themis, guardado só com o número antigo; e filtro por data de**
  * **publicação que alcança o período anterior a março de 2005, em que**
  * **quase nenhuma decisão tem essa data.**
  * **\`\`SemInteiroTeorDoEprocWarning\`\`** – Busca com
  * **\`\`buscar_em=”inteiro_teor”\`\` cujo período chega a março de 2019 ou**
  * **não tem fim** – o portal não procura no texto das decisões do eproc.
  * **Subclasse de \`\`UserWarning\`\`, em \`\`juscraper.courts.tjrs.exceptions\`\`.**
* **Retorna:**
  Uma linha por decisão. `processo` vem no formato CNJ
  : (`5051707-88.2022.8.21.0001`). Na decisão do Themis, o
    sistema anterior ao eproc, o número antigo (`70068814219`)
    vai para `numero_themis`, e `processo` traz o CNJ do
    cabeçalho do texto ou, sem ele, o mesmo número.
    `data_hora_julgamento` é a data do julgamento com a hora de
    Brasília; quase sempre o portal só grava o dia, e ela sai
    vazia (nos exemplos conferidos, só uma monocrática do Themis,
    de 2016, tem a hora). `relator` é o relator do processo;
    quando o redator do acórdão é outra pessoa, o nome dela vem em
    `nome_redator`. `ementa` é a ementa com a referência do
    julgado no fim; `ementa_text`, a mesma ementa sem ela.
    `inteiro_teor` traz o texto da decisão, com um parágrafo por
    linha: no acórdão do eproc, o voto, a ementa com o acórdão e o
    extrato da ata, nessa ordem. `documento_text` é esse texto
    como o portal o manda, em Base64 de um HTML nas decisões do
    eproc e em texto puro nas do Themis, e fica pela
    compatibilidade. O texto veio em todas as 158 decisões do eproc
    vistas em 24/12/2026, de 2021 a 2026; nas de 1998, o portal não
    o traz, e `inteiro_teor` sai vazio. `documento_tiff` é um
    código do portal, preenchido nas decisões de 2005 vistas e
    `0` nas de 2010 em diante. `nome_tribunal` diz de onde vem
    a decisão: `"Tribunal de Justiça do RS"`, `"Turmas
    Recursais"` ou `"Tribunal de Alçada do RS"`; a busca traz as
    três. `instancia` é `"segundo_grau"` na primeira,
    `"turma_recursal"` na segunda e vazia na terceira, o tribunal
    extinto em 1998.
    `tipo_decisao`, tirada de `tipo_documento`, é `"acordao"`,
    `"monocratica"` ou, na decisão que admite ou não o recurso,
    `"admissibilidade"`.

### Exemplo

```pycon
>>> from datetime import date
>>> import juscraper as jus
>>> tjrs = jus.scraper("tjrs")
>>> df = tjrs.cjsg(
...     "dano moral",
...     paginas=1,
...     data_julgamento_inicio=date(2024, 1, 1),
...     data_julgamento_fim="31/03/2024",
... )
>>> df = tjrs.cjsg("", numero_processo="5009294-05.2019.8.21.0021")
>>> df = tjrs.cjsg(
...     '"voto vencido"',
...     paginas=1,
...     buscar_em="inteiro_teor",
...     data_julgamento_inicio="01/03/2016",
...     data_julgamento_fim="31/03/2016",
... )
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjrs.schemas.InputCJSGTJRS

Base: `SearchBase`, `DataJulgamentoMixin`, `DataPublicacaoMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJRSScraper.cjsg()`.

#### *field* buscar_em *: NoneUsaOPadrao[BuscarEm]* *= 'ementa'*

`inteiro_teor` procura no texto completo, que inclui a ementa, mas o portal não acha assim as decisões do eproc: de 2020 em diante, faltam cada vez mais, e quase todas as de 2024 para cá (ver [Condutas dos sistemas](condutas-dos-sistemas.md)); `None` usa o padrão.

#### *field* classe *: [int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Código do portal, como na coluna `cod_classe_cnj`, ou nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal não traz todas as classes: `Recurso Inominado`, por exemplo, só vai pelo código, `460`. O nome que vale para mais de uma, como `Apelação`, levanta erro com os códigos. O código não é conferido: com um que não existe, a busca volta vazia.

#### *field* assunto *: [int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Código do portal, como na coluna `cod_assunto_cnj`. Um nome levanta erro; com um código que não existe, a busca volta vazia.

#### *field* orgao_julgador *: [int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Código do portal, como na coluna `cod_org_julg`, ou nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). O código não é conferido: com um que não existe, a busca volta vazia.

#### *field* relator *: [int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Código do portal, como na coluna `cod_relator`, ou nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao); casa com o relator ou com o redator do acórdão. O código não é conferido: com um que não existe, a busca volta vazia.

#### *field* tipo_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como na coluna `tipo_processo`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). O que não está na lista do portal vai como veio, com aviso, porque ela não traz todos.

#### *field* secao *: Literal['civel', 'crime'] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Caixa e acento não importam (`Cível` vale); sem valor, as duas.

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número como o portal o guarda, com ou sem a máscara: o CNJ nas decisões do eproc e, nas do sistema anterior, o Themis, o antigo, da coluna `numero_themis` (`70068814219`). O CNJ de um processo do Themis dá zero decisões, com aviso. Vale junto com os outros filtros; só por ele, passe `pesquisa=""`.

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
