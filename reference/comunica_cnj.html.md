# ComunicaCNJ: `ComunicaCNJScraper`

Referência completa do raspador do ComunicaCNJ. Para uma visão geral, com exemplos e imagens do site, veja a [página do ComunicaCNJ](../tribunais/comunica_cnj.html.md).

### *class* juscraper.aggregators.comunica_cnj.client.ComunicaCNJScraper

Base: `HTTPScraper`

Raspador da API pública de Comunicações Processuais do CNJ.

#### INPUT_LISTAR_COMUNICACOES

apelido de [`InputListarComunicacoesComunicaCNJ`](#juscraper.aggregators.comunica_cnj.schemas.InputListarComunicacoesComunicaCNJ)

#### \_\_init_\_(verbose=1, sleep_time=0.5, `*`, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **verbose** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Nível de log; `0` silencia as mensagens informativas.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira. Default 0,5.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador (ver
    `RequestPolicy`), por exemplo
    `{"listagem": {"timeout": 60, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### listar_comunicacoes(pesquisa=None, paginas=None, \*\*kwargs)

Lista comunicações processuais publicadas pelos tribunais via PJe.

A API para a contagem em 10000. Com `paginas=None` e
`auto_chunk=True` (o padrão), a busca que chega lá é dividida ao meio
por data de disponibilização até cada janela ficar abaixo do teto, da
mais recente para a mais antiga; sem data inicial, começa em 01/01/2000.
A primeira divisão emite `UserWarning` com o mínimo de requisições, e
a comunicação repetida entre janelas sai uma vez só. Com
`auto_chunk=False` ou `paginas` explícitas, a coleta vai até a
página dos 10000, com `UserWarning`.

Com `retomada`, cada página vai para a pasta, e repetir a chamada com
os mesmos parâmetros e a mesma pasta baixa só as que faltam.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo livre buscado no texto da comunicação; dispensável
    com `numero_processo`.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based: `int` (`3` são as três primeiras),
    `list`, `range` ou `None` (todas).
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistarcomunicacoescomunicacnj) de
    `InputListarComunicacoesComunicaCNJ`. `None` omite o filtro.
* **Retorna:**
  Uma linha por comunicação, com as chaves do JSON `items` da API
  : (`numero_processo`, `siglaTribunal`, `texto`, `link`…).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, ou busca sem `pesquisa` e sem
        `numero_processo`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data ilegível ou início depois do fim.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Resposta sem a lista `items` ou sem a
        contagem, ou página dentro do total vazia ou repetida. Herda de
        `ValueError`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página lida;
        `.resultado` traz o que veio, e a mensagem, o que falta.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> s = jus.scraper("comunica_cnj")
>>> df = s.listar_comunicacoes(
...     pesquisa="resolucao",
...     data_disponibilizacao_inicio="2024-01-01",
...     data_disponibilizacao_fim="2024-01-31",
...     paginas=range(1, 4),
... )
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

### *pydantic model* juscraper.aggregators.comunica_cnj.schemas.InputListarComunicacoesComunicaCNJ

Base: `PaginasMixin`, `AutoChunkMixin`, `RetomadaMixin`

Filtros de `ComunicaCNJScraper.listar_comunicacoes()`.

#### BACKEND_DATE_FORMAT *: ClassVar[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= '%Y-%m-%d'*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Com ou sem máscara; vai à API (`numeroProcesso`) só com os dígitos. Para as comunicações de um processo, use este filtro: o termo livre não acha o processo pelo número. Obrigatório sem `pesquisa`; sem dígitos, conta como ausente.

#### *field* data_disponibilizacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7f7836302480>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_disponibilizacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7f7836302480>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* itens_por_pagina *: TamanhoPagina* *= 100*

Abaixo de 5, a API serve 5 por página assim mesmo.

* **Constraints:**
  - **ge** = 5
  - **le** = 100
  - **gt** = 0
  - **func** = <function \_reject_bool at 0x7f7836302200>
  - **json_schema_input_type** = PydanticUndefined

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
