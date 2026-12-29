# CNJ: `CNJScraper`

Referência completa do raspador do CNJ. Para uma visão geral, com exemplos e imagens do site, veja a [página do CNJ](../tribunais/cnj.html.md).

### *class* juscraper.aggregators.cnj.client.CNJScraper

Base: `HTTPScraper`

Raspador do que o próprio CNJ publica sobre o Judiciário.

#### INPUT_LISTAR_JUSTICA_EM_NUMEROS

apelido de [`InputListarJusticaEmNumerosCNJ`](#juscraper.aggregators.cnj.schemas.InputListarJusticaEmNumerosCNJ)

#### INPUT_LISTAR_INDICADORES

apelido de [`InputListarIndicadoresCNJ`](#juscraper.aggregators.cnj.schemas.InputListarIndicadoresCNJ)

#### \_\_init_\_(`*`, cache_path=None, sleep_time=1.0, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **cache_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da cópia da base do Justiça em Números. Default
    `~/.cache/juscraper/cnj` (ou em `$XDG_CACHE_HOME`).
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, entre dois pedidos. Default 1.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador (ver
    `RequestPolicy`), por exemplo
    `{"documento": {"timeout": 300}}`.
* **Tipo de retorno:**
  None

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### listar_justica_em_numeros(`*`, ano=None, ramo=None, tribunal=None, indicadores=None, \*\*kwargs)

Lista a base do Justiça em Números, com uma linha por tribunal e ano, desde 2009.

É o arquivo “Base de dados para download” de
[https://www.cnj.jus.br/pesquisas-judiciarias/justica-em-numeros/](https://www.cnj.jus.br/pesquisas-judiciarias/justica-em-numeros/), com casos
novos, pendentes, magistrados, servidores, despesas e mais de mil outros
indicadores. A primeira chamada baixa o arquivo (4 MB) para `cache_path`;
as de outra sessão só leem a página, num pedido, e o baixam de novo quando
ela liga para outro. O CNJ revê a base, também nos anos passados: cite a
`data_versao` e o `arquivo_versao` do resultado.

* **Parâmetros:**
  * **ano** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*int*](https://docs.python.org/3/builtins/functions.html#int) *]*  *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Um ano, uma lista ou um `range`. `None` traz todos.
  * **ramo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* *None*) – Ramo da Justiça, como `"Estadual"` ou `["Federal", "Trabalho"]`.
  * **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* *None*) – Sigla do tribunal, como `"TJSP"`, ou uma lista.
  * **indicadores** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* *None*) – Siglas dos indicadores, como `["ch", "mag"]`; a lista delas, com a
    descrição, está em [`listar_indicadores()`](#juscraper.aggregators.cnj.client.CNJScraper.listar_indicadores). `None` traz todos.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – `totais` e `atualizar`, dos
    [Filtros](../filtros.html.md#inputlistarjusticaemnumeroscnj) de
    `InputListarJusticaEmNumerosCNJ`.
* **Retorna:**
  As colunas `ano`, `ramo`, `tribunal` e `nome_tribunal`, uma por
  : indicador, com o nome da sigla, e as da versão. O `nd` (não
    disponível) e o `n/a` do CNJ saem vazios, e não zero. As linhas
    em que o CNJ soma o ramo inteiro ficam de fora, para a soma da
    coluna não contar tudo duas vezes; `totais=True` as traz.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Parâmetro desconhecido.
  * **ValidationError** – Parâmetro de tipo errado.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Ano, ramo, tribunal ou indicador que não está na base.
  * **BaseForaDoCacheError** – Com `atualizar=False`, a base não está no computador.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – A página do CNJ não tem o link da base, ou o arquivo não é o esperado.
  * **ErroDeGravacaoError** – Falha ao gravar a cópia.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> cnj = jus.scraper("cnj")
>>> df = cnj.listar_justica_em_numeros(ano=range(2020, 2026), ramo="Estadual", indicadores=["ch", "mag"])
```

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

#### listar_indicadores(`*`, atualizar=True)

Lista os indicadores do Justiça em Números: a sigla e a descrição de cada coluna da base.

Vem no mesmo arquivo da base, e não custa outro download.

* **Parâmetros:**
  **atualizar** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – `False` lê a cópia que já está em `cache_path`, sem nenhum pedido.
* **Retorna:**
  Uma linha por indicador, com `indicador`, `descricao` e as colunas da versão.
* **Levanta:**
  * **ValidationError** – Parâmetro de tipo errado.
  * **BaseForaDoCacheError** – Com `atualizar=False`, a base não está no computador.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Como em [`listar_justica_em_numeros()`](#juscraper.aggregators.cnj.client.CNJScraper.listar_justica_em_numeros).
  * **ErroDeGravacaoError** – Falha ao gravar a cópia.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> indicadores = jus.scraper("cnj").listar_indicadores()
>>> indicadores[indicadores["descricao"].str.contains("Magistrados")]
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.aggregators.cnj.schemas.InputListarJusticaEmNumerosCNJ

Base: [`InputListarIndicadoresCNJ`](#juscraper.aggregators.cnj.schemas.InputListarIndicadoresCNJ)

Filtros de `CNJScraper.listar_justica_em_numeros()`.

#### *field* ano *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroPositivo] | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_ano_vira_lista, json_schema_input_type=[int](https://docs.python.org/3/builtins/functions.html#int) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[int](https://docs.python.org/3/builtins/functions.html#int)] | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None)), SemItemVazio]* *= None*

Um ano, uma lista ou um `range`. O que não está na base é erro.

#### *field* ramo *: NomeOuLista* *= None*

Ramo da Justiça, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): `Eleitoral`, `Estadual`, `Federal`, `Militar Estadual`, `Militar da União`, `Superior` ou `Trabalho`.

#### *field* tribunal *: NomeOuLista* *= None*

Sigla do tribunal, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): `"TJSP"`, `"TRT2"`, `"TRE-SP"`.

#### *field* indicadores *: NomeOuLista* *= None*

Siglas dos indicadores, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como as traz `listar_indicadores`.

#### *field* totais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Traz também as linhas em que o CNJ soma o ramo inteiro, com a sigla `TJ`, `TRF`, `TRT`, `TRE`, `TJM` ou `JMU`. Sem `totais`, a pedida em `tribunal` vem assim mesmo.

#### *field* atualizar *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` lê a cópia que já está em `cache_path`, sem nenhum pedido.

### *pydantic model* juscraper.aggregators.cnj.schemas.InputListarIndicadoresCNJ

Base: `EntradaEstrita`

Filtros de `CNJScraper.listar_indicadores()`.

#### *field* atualizar *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` lê a cópia que já está em `cache_path`, sem nenhum pedido.
