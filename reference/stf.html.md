# STF: `STFScraper`

Referência completa do raspador do STF. Para uma visão geral, com exemplos e imagens do site, veja a [página do STF](../tribunais/stf.html.md).

### *class* juscraper.courts.stf.client.STFScraper

Base: `HTTPScraper`

Raspador da busca de jurisprudência do STF (acórdãos e decisões monocráticas).

#### \_\_init_\_(waf_token=None, `*`, verbose=0, sleep_time=1.0, \*\*kwargs)

Cria o raspador.

* **Parâmetros:**
  * **waf_token** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Cookie `aws-waf-token` já obtido. Sem ele, as buscas vão
    sem cookie; se o WAF desafiar, o raspador obtém um com o Playwright
    (extra `juscraper[navegador]`) e o renova a cada novo desafio.
  * **verbose** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Nível de log.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Intervalo mínimo, em segundos, entre o fim de uma busca
    e o começo da seguinte.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Repassados a `HTTPScraper`
    (`download_path` e `politica`); nome desconhecido levanta
    `TypeError`.
* **Tipo de retorno:**
  None

#### listar_decisoes(pesquisa=None, paginas=None, \*\*kwargs)

Lista acórdãos ou decisões monocráticas da busca de jurisprudência do STF.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termos na sintaxe do portal: `$` como curinga
    (`terceiriz$`), `ou` como disjunção, `AND`/`NOT` e aspas do
    Elasticsearch. `None` busca tudo o que os filtros selecionam.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas. A página repetida
    sai uma vez só, e a além do total vai para o log, sem requisição.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistardecisoesstf) de `InputListarDecisoesSTF`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Com `paginas=None`, a busca acima do teto de 10.000 é dividida em
janelas de data disjuntas, e o resultado traz todas as linhas ou levanta
erro. A coleta compara contagens e IDs, sem garantir snapshot:
alteração que conserva o total pode passar. A `retomada` grava cada
página e cada janela num banco SQLite; não pede de novo a janela
concluída, e a incompleta é contada de novo e continua de onde parou ou,
se a contagem mudou, recomeça na página 1 com `UserWarning`.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página além do teto, dia acima do teto, contagem inexata
        ou alterada, IDs inválidos.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra busca, com o banco
        corrompido, com outros arquivos ou com IDs repetidos entre
        janelas concluídas; nunca é sobrescrita.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, a coleta que para com alguma
        página gravada; `.resultado` traz o que está na pasta, e o erro
        original fica em `__cause__`.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Corpo da busca sem JSON (manutenção ou
        proxy) depois das tentativas do perfil `cjsg`, ou JSON que não
        é objeto.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Objeto JSON da busca sem `result` (corpo de
        erro).
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – A API recusa a busca (403 com `detail`, como o
        limite de documentos por consulta).
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – Resposta parcial por timeout ou shards falhos.
  * [**WafChallengeError**](excecoes.html.md#juscraper.core.exceptions.WafChallengeError) – O WAF desafia de novo logo depois da renovação do
        cookie `aws-waf-token`, ou o cookie não pôde ser obtido.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O WAF desafia e o Playwright não está instalado.
* **Retorna:**
  Uma linha por documento. A `ementa` só vem nos acórdãos; o texto
  : das monocráticas sai em `decisao_texto`. O restante do
    `_source` da API sai com o nome dela.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> df = stf.listar_decisoes("pejotização", classe="Rcl", paginas=1,
...                          data_publicacao_fim="20/08/2023")
```

#### contar_decisoes(pesquisa=None, \*\*kwargs)

Conta os resultados de uma busca e devolve as facetas do portal, numa requisição só.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termos na sintaxe do portal, como em [`listar_decisoes()`](#juscraper.courts.stf.client.STFScraper.listar_decisoes).
    `None` conta tudo o que os filtros selecionam.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcontardecisoesstf) de `InputContarDecisoesSTF`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Corpo da busca sem JSON (manutenção ou
        proxy) depois das tentativas do perfil `cjsg`, ou JSON que não
        é objeto.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Objeto JSON da busca sem `result` (corpo de
        erro).
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – A API recusa a busca (403 com `detail`).
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – Resposta parcial por timeout ou shards falhos.
  * [**WafChallengeError**](excecoes.html.md#juscraper.core.exceptions.WafChallengeError) – O WAF desafia de novo logo depois da renovação do
        cookie `aws-waf-token`, ou o cookie não pôde ser obtido.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O WAF desafia e o Playwright não está instalado.
* **Retorna:**
  Colunas `faceta`, `valor` e `n`. A primeira linha é
  : `faceta="total"`, com `valor=None`; as demais são os baldes das agregações do portal
    (`base`, `ministro_facet`, classe, UF, órgão julgador e
    indicadores). Com `classe`, a faceta de classe ignora o próprio
    filtro, como no portal. A soma de `ministro_facet` pode passar
    do total: uma decisão pode ter mais de um ministro.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> df = stf.contar_decisoes("pejotização", base="acordaos")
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

### *pydantic model* juscraper.courts.stf.schemas.InputListarDecisoesSTF

Base: `PaginasMixin`, `RetomadaMixin`, `_InputFiltrosSTF`

Filtros de `STFScraper.listar_decisoes()`.

#### *field* tamanho_pagina *: TamanhoPagina* *= 250*

O máximo é o limite da API.

* **Constraints:**
  - **le** = 250
  - **gt** = 0
  - **func** = <function \_reject_bool at 0x7f91a2d26840>
  - **json_schema_input_type** = PydanticUndefined

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None

### *pydantic model* juscraper.courts.stf.schemas.InputContarDecisoesSTF

Base: `_InputFiltrosSTF`

Filtros de `STFScraper.contar_decisoes()`: os da listagem, sem paginação nem `retomada`.
