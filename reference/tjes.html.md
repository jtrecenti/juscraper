# TJES: `TJESScraper`

Referência completa do raspador do TJES. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJES](../tribunais/tjes.html.md).

### *class* juscraper.courts.tjes.client.TJESScraper

Base: `CjsgScraper`[[`InputCJSGTJES`](#juscraper.courts.tjes.schemas.InputCJSGTJES)]

Raspador do Tribunal de Justiça do Espírito Santo.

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

apelido de [`InputCJSGTJES`](#juscraper.courts.tjes.schemas.InputCJSGTJES)

#### \_\_init_\_(`*`, sleep_time=1.0, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira. Default 1.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador (ver
    `RequestPolicy`), por exemplo
    `{"cjsg": {"timeout": 60, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca jurisprudência de 2º grau do TJES.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjes) de `InputCJSGTJES`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

O TJES aplica o intervalo de `data_julgamento_*` a `dt_juntada`. Para
o 1º grau, use [`cjpg()`](#juscraper.courts.tjes.client.TJESScraper.cjpg).

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, inclusive `data_publicacao_*`.
  * **ValidationError** – Filtro inválido, `core` fora dos de 2º grau,
        `ordenacao` de outro core ou filtro que o core não tem, que o
        Solr trataria como busca no texto.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Primeira página sem `total`, ou página
        dentro do total sem `docs`, vazia ou com os de outra.
* **Retorna:**
  Uma linha por decisão. O texto sai em `ementa` e `acordao` no
  : `pje2g` e em `inteiro_teor` no `pje2g_mono`. `dt_juntada`
    é a juntada do documento, distinta de `data_julgamento`; nos
    cores legados, a data vem só em `data_julgamento` (e em
    `data_publicacao`, no `legado`). No `turma_recursal_legado`,
    `processo` sai no formato CNJ, completado com os zeros à
    esquerda que o portal tira, quando o número completado é do TJES
    e o dígito verificador confere. No `legado`, `processo` traz
    só o CNJ, e `numero_antigo`, os outros números que o portal
    junta a ele (o anterior ao CNJ e, em parte das decisões, o do
    inquérito ou o de origem), separados por `" | "`; sem outro
    número, `None`. As colunas de nome saem sem o
    espaço nas pontas que o índice guarda em parte dos nomes.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjes = jus.scraper("tjes")
>>> df = tjes.cjsg("dano moral", paginas=1,
...                data_julgamento_inicio="2024-01-01")
```

#### cjpg_download(pesquisa=None, paginas=None, tamanho_pagina=20, \*\*kwargs)

Baixa as respostas JSON de [`cjpg()`](#juscraper.courts.tjes.client.TJESScraper.cjpg), sem montar a tabela.

* **Retorna:**
  Respostas JSON brutas, uma por página; com `retomada`, a pasta,
  : que [`cjpg_parse()`](#juscraper.courts.tjes.client.TJESScraper.cjpg_parse) lê.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **tamanho_pagina** ([*int*](https://docs.python.org/3/builtins/functions.html#int))
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjpg_parse(resultados_brutos)

Lê as respostas de [`cjpg_download()`](#juscraper.courts.tjes.client.TJESScraper.cjpg_download).

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Respostas de [`cjpg_download()`](#juscraper.courts.tjes.client.TJESScraper.cjpg_download), ou a pasta de
  `retomada`.
* **Retorna:**
  O DataFrame de [`cjpg()`](#juscraper.courts.tjes.client.TJESScraper.cjpg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjpg(pesquisa=None, paginas=None, tamanho_pagina=20, \*\*kwargs)

Busca sentenças de 1º grau do TJES, no core `pje1g`.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **tamanho_pagina** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Resultados por página.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjpgtjes) de `InputCJPGTJES`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

O TJES aplica o intervalo de `data_julgamento_*` a `dt_juntada`.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, inclusive `data_publicacao_*`,
        `core` e `jurisdicao`.
  * **ValidationError** – Filtro inválido.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Primeira página sem `total`, ou página
        dentro do total sem `docs`, vazia ou com os de outra.
* **Retorna:**
  Uma linha por sentença, com o texto em `inteiro_teor`, a comarca
  : em `comarca` e `id_comarca` e as colunas de nome sem o espaço
    nas pontas que o índice guarda em parte dos nomes.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **tamanho_pagina** ([*int*](https://docs.python.org/3/builtins/functions.html#int))
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjes = jus.scraper("tjes")
>>> df = tjes.cjpg("dano moral", paginas=1, busca_exata=True)
```

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjes.client.TJESScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjes.client.TJESScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjes.client.TJESScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjes.client.TJESScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjes.client.TJESScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjes.client.TJESScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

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

### *pydantic model* juscraper.courts.tjes.schemas.InputCJSGTJES

Base: `_InputFiltrosTJES`

Filtros de `TJESScraper.cjsg()`.

#### *field* core *: CoreCJSG* *= 'pje2g'*

`pje2g` traz os acórdãos e `pje2g_mono`, as decisões monocráticas; `legado` e `turma_recursal_legado`, as bases antigas do Tribunal e da Turma Recursal. Filtros de cada core: `relator`, `orgao_julgador`, `classe`, `assunto` e `jurisdicao` no `pje2g` e no `pje2g_mono`; `relator` e `orgao_julgador` no `legado`; `relator`, `orgao_julgador` e `classe` no `turma_recursal_legado`.

#### *field* jurisdicao *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* ordenacao *: OrdenacaoCJSG | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Sem valor, por relevância. Por core, em `asc` ou `desc`: `dt_juntada` e `nr_processo` no `pje2g` e no `pje2g_mono`; `data_julgamento`, `data_publicacao` e `numero_processo_legado` no `legado`; `data_julgamento` e `num_processo` no `turma_recursal_legado`.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None

### *pydantic model* juscraper.courts.tjes.schemas.InputCJPGTJES

Base: `_InputFiltrosTJES`

Filtros de `TJESScraper.cjpg()`.

#### *field* comarca *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Com acento, como na coluna `comarca`: `Vitória`.

#### *field* ordenacao *: OrdenacaoCJPG | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Sem valor, por relevância.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
