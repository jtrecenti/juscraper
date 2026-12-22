# TJBA: `TJBAScraper`

Referência completa do raspador do TJBA. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJBA](../tribunais/tjba.html.md).

### *class* juscraper.courts.tjba.client.TJBAScraper

Base: `CjsgScraper`[[`InputCJSGTJBA`](#juscraper.courts.tjba.schemas.InputCJSGTJBA)]

Raspador do Tribunal de Justiça do Estado da Bahia.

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

apelido de [`InputCJSGTJBA`](#juscraper.courts.tjba.schemas.InputCJSGTJBA)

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

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg_download) em tabela e avisa da decisão que veio repetida.

A ordem do portal entre decisões da mesma data de publicação muda de um
pedido para outro, e a mesma decisão pode vir em duas páginas, no lugar
de outra, que fica de fora (`docs/condutas-dos-sistemas.md`, “Ordem
que se embaralha entre as páginas”). A tabela fica como o portal
entregou; a repetição sai num `DecisoesRepetidasWarning`.
A coleta completa de [`cjsg_download()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg_download) (`paginas=None`) já a evita (ver [`cjsg()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg)).
Só as linhas com `hash` entram na conta: duas decisões sem `hash` do mesmo processo, dia e órgão
ficam na tabela, porque a coleta completa as distingue pelo texto, e não pelas colunas do aviso.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão entregue, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cpopg(id_cnj)

Consulta processual de primeiro grau: não implementada para o TJBA, porque o portal exige captcha.

A consulta pública do PJe de 1º grau (pje1g-consulta.tjba.jus.br) exige um
Tencent Captcha de arrastar, validado no servidor, que pede uma pessoa
(revalidado em 10/12/2026, issue #370).

* **Levanta:**
  [**NotImplementedError**](https://docs.python.org/3/builtins/exceptions.html#NotImplementedError) – Sempre; a mensagem explica o captcha.
* **Parâmetros:**
  **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
* **Tipo de retorno:**
  [*NoReturn*](https://docs.python.org/3/library/typing.html#typing.NoReturn)

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca jurisprudência no TJBA.

O portal desempata de um jeito diferente a cada pedido as decisões da
mesma data de publicação, e a paginação repete umas e perde outras com o
total certo. Com `paginas=None`, a coleta tira as repetidas e pede as
páginas de cada janela de novo, até 4 vezes, até somarem o total; duas
passadas seguidas sem decisão nova a encerram, com `UserWarning` com o
que o portal não serviu (em 14/03/2024, ele informa 1.020 decisões e serve
1.016). Custa até 4 pedidos a mais por página num dia cheio, e nenhum se a primeira passada já soma o total. Com
`paginas` explícito, a tabela fica como o portal entrega, e a decisão
repetida sai em `DecisoesRepetidasWarning`.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas. O portal entrega só
    os 10.000 primeiros resultados.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjba) de `InputCJSGTJBA`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Com `paginas=None` e `auto_chunk`, a busca acima do teto é dividida
por data de publicação, da mais recente para a mais antiga, a partir de
01/02/1980 sem data inicial; a soma pode diferir do total inicial,
porque o portal segue indexando. O dia que sozinho passa do teto vem até
10.000 resultados, com `UserWarning`.

`relatores` é conferido na lista de relatores do portal, lida na
primeira busca que a usa e guardada na instância do raspador, sem
validade: para a lista nova, crie outro raspador.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página além do teto de 10.000 resultados, antes da
        requisição; nome de `relatores` fora da lista de relatores do
        portal, antes da busca; ou erro na resposta da API GraphQL.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON (corpo vazio ou HTML)
        depois das tentativas do perfil `"cjsg"`, ou JSON que não é objeto.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Lista de relatores do portal que não vem,
        lida antes da busca com `relatores`; primeira página sem
        `itemCount`; ou página dentro do total vazia ou com as
        decisões de outra.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, também na
        divisão por data; `.resultado` traz o que foi baixado, e a
        mensagem, o intervalo ou as páginas que faltam.
* **Avisos:**
  * **\`\`UserWarning\`\`** – Na primeira divisão por data, com o total e o número
  * **aproximado de requisições, e, com \`\`auto_chunk=False\`\`, quando a**
  * **coleta para no teto.**
* **Retorna:**
  Uma linha por decisão. A `ementa` é o campo que a API chama assim,
  : e costuma ser a decisão inteira, com cabeçalho, partes e às vezes
    o relatório (mediana de cerca de 8.300 caracteres em 30/11/2026);
    procure a ementa dentro dele se a análise precisar só dela.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> df = tjba.cjsg("dano moral", paginas=1,
...                data_publicacao_inicio="2024-01-01")
```

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg_parse) aceita os dois formatos.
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

### *pydantic model* juscraper.courts.tjba.schemas.InputCJSGTJBA

Base: `SearchBase`, `DataPublicacaoMixin`, `AutoChunkMixin`, `RetomadaMixin`

Filtros de `TJBAScraper.cjsg()`.

#### BACKEND_DATE_FORMAT *: ClassVar[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= '%Y-%m-%d'*

#### *field* numero_recurso *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número do processo ou do recurso.

#### *field* orgaos *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list) | [None](https://docs.python.org/3/builtins/constants.html#None), SemItemVazio]* *= None*

Ids de órgão julgador, como na coluna `orgao_julgador_id`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7f00ad12a840>
  - **json_schema_input_type** = PydanticUndefined

#### *field* relatores *: NomeOuLista* *= None*

Nome do relator, como na coluna `relator`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao) na lista de relatores do portal, conferida antes da busca; vai à busca como a lista o escreve. O id levanta `ValidationError`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7f00ad12a840>
  - **json_schema_input_type** = PydanticUndefined

#### *field* classe *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list) | [None](https://docs.python.org/3/builtins/constants.html#None), SemItemVazio]* *= None*

Ids de classe, como na coluna `classe_id`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7f00ad12a840>
  - **json_schema_input_type** = PydanticUndefined

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

#### *field* tipo_acordaos *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` traz só as decisões monocráticas, que o portal não mistura aos acórdãos.

#### *field* ordenado_por *: OrdenadoPor* *= 'dataPublicacao'*

#### *field* tamanho_pagina *: TamanhoPagina* *= 10*

* **Constraints:**
  - **gt** = 0
  - **func** = <function \_reject_bool at 0x7f00ad12a980>
  - **json_schema_input_type** = PydanticUndefined

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
