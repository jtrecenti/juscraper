# TJPI: `TJPIScraper`

Referência completa do raspador do TJPI. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJPI](../tribunais/tjpi.html.md).

### *class* juscraper.courts.tjpi.client.TJPIScraper

Base: `ConstrutorComPastaMixin`, `CjsgComCatalogos`, `CjsgScraper`

Raspador do Tribunal de Justiça do Piauí (TJPI).

Usa a busca do JusPI em `jurisprudencia.tjpi.jus.br`. Os resultados vêm
em HTML montado no servidor, lido com `lxml.html`.
Os perfis de `politica` são `"cjsg"` e `"acordao"`.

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

apelido de [`InputCJSGTJPI`](#juscraper.courts.tjpi.schemas.InputCJSGTJPI)

#### \_\_init_\_(`*`, sleep_time=1.0, download_path=None, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira, entre uma busca e a seguinte e entre dois inteiros
    teores. Default 1.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta de `baixar_acordaos`. `None` usa um
    diretório temporário.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador, os de
    `perfis_http` (ver `RequestPolicy`),
    por exemplo `{"cjsg": {"timeout": 60, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjpi.client.TJPIScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjpi.client.TJPIScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjpi.client.TJPIScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Diretório de download; sem caminho informado, um temporário criado na primeira leitura.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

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
>>> tse = jus.scraper("tse")
>>> tse.set_download_path("dados/tse")
```

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos, decisões terminativas (monocráticas), súmulas e teses no TJPI, com as turmas recursais.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre; obrigatório. Palavras soltas trazem
    as decisões com todas elas; aspas buscam a frase exata.
  * **paginas** – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjpi) de `InputCJSGTJPI`.

O portal só filtra pela data de publicação. `data_julgamento_*`, o nome
antigo do mesmo filtro, faz a mesma busca que `data_publicacao_*`, com
`DeprecationWarning`, e sai na 0.9.0.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, ou `pesquisa` vazia: sem termo,
        o portal devolve só a moldura da página, também com os filtros.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `relator`, `classe` ou `orgao` fora da lista do
        formulário, com os mais parecidos, antes da busca. A menor página pedida não permite fixar o total de
        páginas (casos em `juscraper.utils.pagination.resolve_total_pages()`),
        ou `data_julgamento_*` junto de `data_publicacao_*`.
* **Retorna:**
  Uma linha por decisão, com `data_publicacao`; o portal não mostra a
  : data de julgamento. Nos acórdãos, a busca só traz a ementa, que sai inteira
    em `ementa`, e `inteiro_teor` fica vazio: o acórdão com o relatório
    e o voto vem por [`baixar_acordaos()`](#juscraper.courts.tjpi.client.TJPIScraper.baixar_acordaos), pelo `id_documento`. Nos
    demais tipos, `inteiro_teor` é o texto que o portal dá para copiar
    (nas decisões terminativas, a decisão inteira), com a citação no fim.
    `relator` e `orgao_julgador` vêm dessa citação, como a
    `classe`; nas súmulas, saem vazios. `instancia`, do nome do
    órgão, diz de quem é a decisão (`"segundo_grau"` ou
    `"turma_recursal"`) e sai vazia sem ele.
    `tipo` é a etiqueta do portal, e `tipo_decisao`, `"acordao"`,
    `"monocratica"` (a “Decisão Terminativa”), `"sumula"` ou
    `"tese"`.
    Fora dos acórdãos, `ementa` é a da própria decisão, com ou sem o
    rótulo “Ementa”, e sai `None` quando não há uma, como nas súmulas,
    ou quando o texto foge das formas que o parser reconhece.
    `resumo` é o trecho que a página mostra.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpi = jus.scraper("tjpi")
>>> df = tjpi.cjsg("dano moral", paginas=1,
...                data_publicacao_inicio="2024-01-01")
```

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa o HTML das páginas de [`cjsg()`](#juscraper.courts.tjpi.client.TJPIScraper.cjsg).

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjpi.client.TJPIScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre; obrigatório.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjpi.client.TJPIScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, ou `pesquisa` vazia.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `data_julgamento_*`, o nome antigo, junto de `data_publicacao_*`.
* **Retorna:**
  Um HTML por página, que [`cjsg_parse()`](#juscraper.courts.tjpi.client.TJPIScraper.cjsg_parse) lê; com `retomada`, a pasta.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpi = jus.scraper("tjpi")
>>> paginas = tjpi.cjsg_download("dano moral", paginas=1)
```

#### baixar_acordao(id_documento, diretorio=None)

Baixa o inteiro teor de uma decisão da busca, em HTML, da página pública dela no portal.

No acórdão, a página traz a ementa e o acórdão, com o relatório e o
voto. Serve também às decisões terminativas e às teses de
uniformização, cujo texto a busca já traz em `inteiro_teor`. O portal
não abre a página das súmulas, que a busca traz inteiras (erro HTTP 500
em 25/12/2026).

O arquivo é a página inteira, como veio, com o cabeçalho do portal e o
quadro “Detalhes” (órgão, relator, classe e partes); o texto puro sai,
por exemplo, com `juscraper.common.texto.html_para_texto`.

Um pedido por decisão, a `sleep_time` segundos ou mais do anterior.
O arquivo que já está no destino volta sem pedido.

* **Parâmetros:**
  * **id_documento** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `id_documento` do [`cjsg()`](#juscraper.courts.tjpi.client.TJPIScraper.cjsg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjpi.client.TJPIScraper.download_path). O
    HTML vai para `<diretorio>/acordaos/<id_documento>.html`.
* **Levanta:**
  * **EntradaInvalidaError** – `id_documento` vazio ou fora da forma do
        portal; antes do pedido. Subclasse de `ValueError`.
  * **DocumentoIndisponivelError** – O portal não conhece o id, ou a página
        dele vem sem o texto; nada é gravado.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Resposta que não é a página da decisão.
  * [**RetryExhaustedError**](excecoes.html.md#juscraper.core.exceptions.RetryExhaustedError) – Erro do portal depois das tentativas do perfil
        `"acordao"`, como nas súmulas.
* **Retorna:**
  Caminho do HTML gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpi = jus.scraper("tjpi")
>>> df = tjpi.cjsg("dano moral", paginas=1)
>>> caminho = tjpi.baixar_acordao(df["id_documento"].iloc[0])
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o inteiro teor de cada linha da busca, em HTML; ver [`baixar_acordao()`](#juscraper.courts.tjpi.client.TJPIScraper.baixar_acordao).

Um pedido por linha, na ordem da tabela. A linha cujo arquivo já está
em `diretorio` não faz pedido, e a falha de uma linha não interrompe
o lote.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.tjpi.client.TJPIScraper.cjsg), ou tabela com a coluna `id_documento`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjpi.client.TJPIScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: cada linha vai para ela assim
    que baixada, e repetir a chamada pede só as que faltam, que
    falharam por motivo passageiro ou cujo arquivo não está mais no
    caminho gravado.
* **Levanta:**
  * **pydantic.ValidationError** – `cjsg` que não é `DataFrame`, ou
        `diretorio` ou `retomada` de tipo errado; nada é pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra tabela.
* **Retorna:**
  As linhas da entrada com `caminho_acordao` (`None` na falha) e
  : `motivo_falha`: `entrada_invalida`, `nao_encontrado` (o
    portal não tem o texto), `resposta_inesperada` ou um motivo de
    rede de `MOTIVOS_FALHA`, como
    `retry_esgotado_500` nas súmulas, num `UserWarning` ao fim. O primeiro
    `bloqueio_anti_bot` ou `erro_de_gravacao` encerra o lote, e
    as linhas seguintes saem com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpi = jus.scraper("tjpi")
>>> df = tjpi.cjsg("dano moral", paginas=1, tipo="Acórdão")
>>> df = tjpi.baixar_acordaos(df, diretorio="tjpi", retomada="tjpi_acordaos")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjpi.schemas.InputCJSGTJPI

Base: `SearchBase`, `DataPublicacaoMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJPIScraper.cjsg()`.

#### *field* tipo *: TipoTJPI | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Valor do formulário, com acento; vazio ou `None` busca todos.

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao) do formulário.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao) do formulário.

#### *field* orgao *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Órgão julgador, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao) do formulário.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.courts.tjpi.schemas.InputBaixarAcordaosTJPI

Base: `InputBaixarDoCjsgBase`

Filtros de `TJPIScraper.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*
