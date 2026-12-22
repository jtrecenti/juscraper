# TJRJ: `TJRJScraper`

Referência completa do raspador do TJRJ. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJRJ](../tribunais/tjrj.html.md).

### *class* juscraper.courts.tjrj.client.TJRJScraper

Base: `CjsgDownloadScraper`[[`InputCJSGTJRJ`](#juscraper.courts.tjrj.schemas.InputCJSGTJRJ)]

Raspador do Tribunal de Justiça do Rio de Janeiro.

O formulário de busca do TJRJ mostra um reCAPTCHA, mas o backend não o
valida: o fluxo inteiro funciona sem resolver nada.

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

apelido de [`InputCJSGTJRJ`](#juscraper.courts.tjrj.schemas.InputCJSGTJRJ)

#### \_\_init_\_(sleep_time=1.0, `*`, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da primeira.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP
    (`RequestPolicy`), como
    `{"cjsg": {"timeout": 60, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### cjsg_parse(raw_pages)

Lê as páginas de [`cjsg_download()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg_download).

* **Parâmetros:**
  **raw_pages** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`cjsg_download()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg_download), ou a pasta de `retomada`.
* **Retorna:**
  Uma linha por decisão, como em [`cjsg()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca acórdãos e decisões monocráticas no TJRJ.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre; obrigatório.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjrj) de `InputCJSGTJRJ`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, inclusive `data_julgamento_*` e
        `data_publicacao_*`.
  * **ValidationError** – Filtro inválido, `ano_inicio` depois de
        `ano_fim` (o portal devolveria zero documentos), ou
        `pesquisa` vazia, que o formulário não deixa buscar.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `ano_inicio`, `ano_fim` ou `competencia` que o
        formulário da `origem` não oferece (como `ano_inicio=2020`
        com `origem="2"`), que o portal responderia com HTTP 500.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Formulário sem `__VIEWSTATE`, página sem
        `DocumentosConsulta`, primeira sem `TotalDocs`, ou página
        dentro do total vazia ou repetida.
* **Retorna:**
  Uma linha por decisão; `cod_documento` é a chave do portal, e
  : `numero_antigo`, o número anterior ao CNJ.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjrj = jus.scraper("tjrj")
>>> df = tjrj.cjsg("dano moral", ano_inicio=2024, ano_fim=2024,
...                paginas=range(1, 3))
```

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Diretório de download; sem caminho informado, um temporário criado na primeira leitura.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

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
>>> tjrs = jus.scraper("tjrs")
>>> tjrs.set_download_path("dados/tjrs")
```

#### set_verbose(verbose)

Define o nível de detalhe das mensagens do raspador.

* **Parâmetros:**
  **verbose** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Nível de detalhe; `0` não registra nada.
* **Tipo de retorno:**
  None

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjrs = jus.scraper("tjrs")
>>> tjrs.set_verbose(1)
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjrj.schemas.InputCJSGTJRJ

Base: `SearchBase`, `RetomadaMixin`

Filtros de `TJRJScraper.cjsg()`.

#### *field* ano_inicio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Ano de julgamento, o único filtro de data do portal. Sem valor, o mais recente que o formulário da origem oferece (o corrente, ou 1998 nos Tribunais de Alçada, que vão de 1975 a 1998); só com `ano_fim`, o mais antigo da origem.

#### *field* ano_fim *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Ano de julgamento; sem valor, o mais recente da origem.

#### *field* competencia *: Annotated[Competencia | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_int_vira_texto, json_schema_input_type=Competencia | CompetenciaInt | [None](https://docs.python.org/3/builtins/constants.html#None))]* *= None*

`1` cível, `2` criminal, `3` fazendária (só na Turma Recursal). Sem valor, a primeira do formulário da origem (`2` no Alçada Criminal); o Conselho da Magistratura não tem competência.

* **Constraints:**
  - **func** = <function \_int_vira_texto at 0x7f7835c1dc60>
  - **json_schema_input_type** = typing.Union[typing.Literal[‘1’, ‘2’, ‘3’], typing.Literal[1, 2, 3], NoneType]

#### *field* origem *: Annotated[Origem, BeforeValidator(\_int_vira_texto, json_schema_input_type=Origem | OrigemInt)]* *= '1'*

`1` 2ª instância, `2` Tribunal de Alçada Cível, `3` Tribunal de Alçada Criminal, `4` Turma Recursal, `5` Conselho da Magistratura.

* **Constraints:**
  - **func** = <function \_int_vira_texto at 0x7f7835c1dc60>
  - **json_schema_input_type** = typing.Union[typing.Literal[‘1’, ‘2’, ‘3’, ‘4’, ‘5’], typing.Literal[1, 2, 3, 4, 5]]

#### *field* tipo_acordao *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Inclui os acórdãos.

#### *field* tipo_monocratica *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Inclui as decisões monocráticas.

#### *field* magistrado_codigo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

IDs internos do magistrado no formulário, separados por `;`; com vírgula, levanta `ValidationError`.

#### *field* orgao_codigo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

IDs internos do órgão julgador, separados por `;`, como `magistrado_codigo`.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
