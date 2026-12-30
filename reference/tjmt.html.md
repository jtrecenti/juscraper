# TJMT: `TJMTScraper`

Referência completa do raspador do TJMT. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJMT](../tribunais/tjmt.html.md).

### *class* juscraper.courts.tjmt.client.TJMTScraper

Base: `ConstrutorMixin`, `CjsgDownloadScraper`[[`InputCJSGTJMT`](#juscraper.courts.tjmt.schemas.InputCJSGTJMT)]

Raspador do Tribunal de Justiça do Estado de Mato Grosso (TJMT).

O perfil de `politica` é `"busca"`, como `{"busca": {"timeout": 90, "max_retries": 5}}`.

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

apelido de [`InputCJSGTJMT`](#juscraper.courts.tjmt.schemas.InputCJSGTJMT)

#### cjsg_parse(resultados_brutos, tipo_consulta=None)

Lê as respostas de [`cjsg_download()`](#juscraper.courts.tjmt.client.TJMTScraper.cjsg_download).

* **Parâmetros:**
  * **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Respostas de [`cjsg_download()`](#juscraper.courts.tjmt.client.TJMTScraper.cjsg_download), ou a pasta de `retomada`.
  * **tipo_consulta** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Deprecado e sem efeito, com `DeprecationWarning`:
    a API traz o tipo de cada documento, e a tabela não depende
    dele. Sai na 0.9.0.
* **Retorna:**
  O DataFrame de [`cjsg()`](#juscraper.courts.tjmt.client.TJMTScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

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

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjmt.client.TJMTScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjmt.client.TJMTScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjmt.client.TJMTScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos no TJMT; decisões monocráticas, só com `tipo_consulta`, e sem os acórdãos.

O padrão deixa as monocráticas de fora, e um
[`MonocraticasDeForaWarning`](excecoes.html.md#juscraper.common.exceptions.MonocraticasDeForaWarning) diz quantas
a mesma busca tem, pela contagem que já vem na resposta. Para ter os dois
tipos, busque também com `tipo_consulta="DecisaoMonocratica"` e junte as
tabelas; a coluna `tipo` diz o de cada linha. Os dois trazem as decisões
das turmas recursais.

* **Parâmetros:**
  * **pesquisa** – Termo livre buscado no documento.
  * **paginas** – Páginas 1-based; `None` baixa todas. A API entrega só os
    10.000 primeiros resultados.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjmt) de `InputCJSGTJMT`.

Com só um lado do intervalo de publicação, o outro vira 01/01/1990 ou
hoje. Com `paginas=None` e `auto_chunk`, a busca acima de 10.000 resultados é
dividida por data de publicação, a partir de 01/01/1990 sem data; a
ordem por relevância vale dentro de cada janela, e a decisão
monocrática sem data de publicação fica de fora, contada num aviso ao
fim. O dia que sozinho passa do teto vem até o teto.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido ou `data_julgamento_*`, que a API não filtra.
  * **ValidationError** – Filtro inválido; `relator`, `orgao_julgador` ou
        `classe` só com dígitos ou em texto com vírgula; `tamanho_pagina`
        fora de 1 a 10.000.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data inválida ou início depois do fim; página além do teto
        de 10.000 resultados, antes da requisição.
  * **TJMTResponseError** – Erro no envelope da API, ou resposta sem a lista ou a
        contagem; a mensagem traz a URL, o status e o começo do corpo.
  * **TJMTJSONInvalidoError** – Corpo que não é JSON, ou JSON que não é objeto
        (`json_invalido` em `motivo_falha`).
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada;
        `.resultado` traz o que foi baixado, e a mensagem, o intervalo ou
        as páginas que faltam.
* **Avisos:**
  * **\`\`UserWarning\`\`** – Busca acima de 10.000 resultados, na primeira divisão
  * **por data ou, com \`\`auto_chunk=False\`\`, ao parar no teto; e intervalo de**
  * **publicação com um lado só.**
* **Retorna:**
  Uma linha por documento, com `instancia` (`"segundo_grau"` ou
  : `"turma_recursal"`), `tipo_decisao` (`"acordao"` ou
    `"monocratica"`; `tipo` é o nome da API) e as datas em `datetime.date`, vazias
    quando a API grava 01/01/0001 no lugar da que falta. `id` vem
    `0` nas decisões monocráticas antigas (`origem="Proteus"`); para
    deduplicar, use `uuid`. `inteiro_teor` traz o texto inteiro, sem
    HTML e com um parágrafo por linha: nos acórdãos, com o relatório e o
    voto; nas decisões monocráticas, que a API manda sem o acórdão, o
    mesmo texto de `ementa`, que nelas é a decisão inteira. Parte das
    monocráticas do PJe vem da API sem texto, e o portal não tem outra
    rota para ele: `ementa` sai vazia e `inteiro_teor`, nulo. Em
    24/12/2026, eram assim as 3.451 monocráticas com publicação em
    01/01/0001 e até 980 das 5.802 publicadas em março de 2024 (as que
    a busca por “decisão” não acha).

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjmt = jus.scraper("tjmt")
>>> df = tjmt.cjsg(
...     "dano moral",
...     paginas=1,
...     data_publicacao_inicio="2025-03-10",
...     data_publicacao_fim="2025-03-10",
... )
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjmt.schemas.InputCJSGTJMT

Base: `SearchBase`, `DataPublicacaoMixin`, `AutoChunkMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJMTScraper.cjsg()`.

#### *field* tipo_consulta *: TipoConsulta* *= 'Acordao'*

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome exato, [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome); acento, caixa e espaços repetidos não importam. Sem vírgula, que a API lê como separador.

#### *field* orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome exato, como na coluna `orgao_julgador` (`PRIMEIRA CÂMARA DE DIREITO PRIVADO`), [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome); normalizado como `relator`. Sem vírgula.

#### *field* tipo_processo *: TipoProcesso | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

`Civel` e `Cível` são o mesmo.

#### *field* classe *: Annotated[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [None](https://docs.python.org/3/builtins/constants.html#None), SemItemVazio]* *= None*

Nome exato, como na coluna `classe` (`Apelação` e `Apelação Cível` são classes distintas), [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome): o que não existe devolve zero resultados. A lista soma as classes e ignora, sem aviso, a que não existe. Classe com vírgula no nome vai dentro de uma lista.

#### *field* thesaurus *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Amplia a busca com sinônimos.

#### *field* tamanho_pagina *: TamanhoPagina* *= 10*

* **Constraints:**
  - **le** = 10000
  - **gt** = 0

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*
