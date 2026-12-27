# ComunicaCNJ: `ComunicaCNJScraper`

Referência completa do raspador do ComunicaCNJ. Para uma visão geral, com exemplos e imagens do site, veja a [página do ComunicaCNJ](../tribunais/comunica_cnj.html.md).

### *class* juscraper.aggregators.comunica_cnj.client.ComunicaCNJScraper

Base: `HTTPScraper`

Raspador da API pública de Comunicações Processuais do CNJ.

#### INPUT_LISTAR_COMUNICACOES

apelido de [`InputListarComunicacoesComunicaCNJ`](#juscraper.aggregators.comunica_cnj.schemas.InputListarComunicacoesComunicaCNJ)

#### \_\_init_\_(`*`, sleep_time=0.5, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira. Default 0,5.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador (ver
    `RequestPolicy`), por exemplo
    `{"listagem": {"timeout": 90, "max_retries": 5}}`.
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

`sigla_tribunal` é conferida na lista de siglas do site, sem diferença de
caixa, num pedido a mais na primeira busca que a usa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo livre buscado no texto da comunicação; dispensável
    com `numero_processo`. Palavras soltas trazem as comunicações
    com todas elas.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based: `int` (`3` são as três primeiras),
    `list`, `range` ou `None` (todas).
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistarcomunicacoescomunicacnj) de
    `InputListarComunicacoesComunicaCNJ`. `None` omite o filtro.
* **Retorna:**
  Uma linha por comunicação, com as chaves do JSON `items` da API
  : (`siglaTribunal`, `texto`, `link`…), menos o número do
    processo, que sai em `processo`, no formato CNJ;
    `data_disponibilizacao` sai em `date`. O mesmo ato pode sair
    em mais de uma, com o mesmo `texto` e outro destinatário: para
    contar atos, junte as de mesmo processo, data e texto.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, ou busca sem `pesquisa` e sem
        `numero_processo`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data ilegível, início depois do fim ou `sigla_tribunal`
        que não está na lista do site.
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

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.aggregators.comunica_cnj.schemas.InputListarComunicacoesComunicaCNJ

Base: `PaginasMixin`, `AutoChunkMixin`, `RetomadaMixin`

Filtros de `ComunicaCNJScraper.listar_comunicacoes()`.

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Com ou sem máscara; vai à API (`numeroProcesso`) só com os dígitos. Para as comunicações de um processo, use este filtro: o termo livre não acha o processo pelo número. Obrigatório sem `pesquisa`; sem dígitos, conta como ausente.

#### *field* sigla_tribunal *: Annotated[[str](https://docs.python.org/3/builtins/stdtypes.html#str), StringConstraints(strip_whitespace=True, min_length=1)] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Sigla do tribunal de origem, como a coluna `siglaTribunal` a traz (`"TRT2"`, `"TJSP"`, `"TRE-SP"`), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao); vai à API como `siglaTribunal`. Restringe a busca e não dispensa `pesquisa` nem `numero_processo`.

#### *field* data_disponibilizacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_disponibilizacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* itens_por_pagina *: TamanhoPagina* *= 1000*

Abaixo de 5, a API serve 5 por página assim mesmo.

* **Constraints:**
  - **ge** = 5
  - **le** = 1000
  - **gt** = 0

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*
