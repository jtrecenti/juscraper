# TJPB: `TJPBScraper`

Referência completa do raspador do TJPB. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJPB](../tribunais/tjpb.html.md).

### *class* juscraper.courts.tjpb.client.TJPBScraper

Base: `ConstrutorComPastaMixin`, `CjsgComCatalogos`

Raspador do Tribunal de Justiça da Paraíba (TJPB).

Usa a busca de jurisprudência do PJe em `pje-jurisprudencia.tjpb.jus.br`,
na mesma plataforma desenvolvida pelo TJRN (Laravel e Elasticsearch).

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

apelido de [`InputCJSGTJPB`](#juscraper.courts.tjpb.schemas.InputCJSGTJPB)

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

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjpb.client.TJPBScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjpb.client.TJPBScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjpb.client.TJPBScraper.cjsg_parse) aceita os dois formatos.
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

Busca acórdãos no TJPB; monocráticas, só com `decisoes=True` ou, junto dos acórdãos, `decisoes="todas"`.

Vêm as decisões das câmaras, do Pleno e das turmas recursais, e a tabela
não diz de quem é cada uma. `tipo_decisao` diz se a linha é acórdão ou
monocrática.

* **Parâmetros:**
  * **pesquisa** – Termo livre, buscado na ementa. Palavras soltas trazem as
    decisões com todas elas, em qualquer ordem; as aspas não mudam
    isso, e o portal não busca a frase exata.
  * **paginas** – Páginas 1-based, de 10 resultados; `None` baixa todas. O
    portal entrega só os 10.000 primeiros resultados. Com
    `decisoes="todas"`, valem para cada uma das duas buscas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjpb) de `InputCJSGTJPB`.

O portal aplica `data_julgamento_*` a datas diferentes. Com
`pesquisa`, à da coluna `data_julgamento`, a da ementa, que é a do
acórdão do processo. Sem `pesquisa`, à do próprio documento: vêm
todos os acórdãos (ou, com `decisoes=True`, todas as monocráticas) do
período, com essa data em `data_documento`, e
`data_julgamento` pode ser de outro período ou vazia. Para tê-la, a
busca sem `pesquisa` e com data é feita um dia por vez ou, com menos
decisões que dias no período, com um pedido a mais por decisão. Com
`paginas` explícito, para mais de um dia, ou `auto_chunk=False`, não
há pedido a mais, e `data_documento` sai vazia.

Com `paginas=None` e `auto_chunk`, a busca acima de 10.000 resultados é
dividida pela data que o portal filtra, a partir de 01/01/1990 sem data
inicial; a ordem por relevância vale dentro de cada janela, e o dia que
sozinho passa do teto vem até o teto.

* **Levanta:**
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON depois das tentativas do
        perfil `"cjsg"`, ou JSON que não é objeto.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página além da 1000, antes da requisição; ou, antes da busca,
        nome em `id_orgao_julgador` ou `id_relator` fora da lista do
        portal, com os mais parecidos, ou que vale para mais de um id.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada;
        `resultado` traz o que foi baixado, e a mensagem, as páginas
        ou o intervalo que faltam.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O Cloudflare do portal desafiou o pedido.
* **Avisos:**
  * **\`\`UserWarning\`\`** – `id_classe`, `id_orgao_julgador` ou `id_relator`
  * **fora da lista do portal, que custa um pedido na primeira busca que**
  * **usa o órgão ou o relator; busca acima de 10.000 resultados, na primeira divisão**
  * **por data ou, com \`\`auto_chunk=False\`\`, ao parar no teto; e busca sem**
  * **\`\`pesquisa\`\` e com data que pede mais de 100 requisições para trazer**
  * **\`\`data_documento\`\`.**
* **Retorna:**
  Uma linha por decisão, com `processo`, `ementa`,
  : `data_julgamento`, `data_documento` (só na busca sem
    `pesquisa` e com data), `tipo_decisao` (`"acordao"` ou
    `"monocratica"`, o tipo pedido na busca) e `id_documento`, que
    [`baixar_acordaos()`](#juscraper.courts.tjpb.client.TJPBScraper.baixar_acordaos) recebe para trazer o texto inteiro. O
    portal corta a `ementa` em 500 caracteres, com “…” no fim.
    Nas monocráticas (`decisoes=True`) e em parte dos acórdãos,
    `ementa` e `data_julgamento` são as do acórdão do
    processo, e não as do documento da linha. `instancia`, que
    nos outros tribunais diz se a decisão é do tribunal ou de uma
    turma recursal, sai sempre vazia: a busca traz as duas e não
    diz qual é qual.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpb = jus.scraper("tjpb")
>>> df = tjpb.cjsg("dano moral", paginas=1,
...                data_julgamento_inicio="2024-01-01")
```

#### cjsg_parse(resultados_brutos)

Lê as respostas de [`cjsg_download()`](#juscraper.courts.tjpb.client.TJPBScraper.cjsg_download), sem a conferência de datas de [`cjsg()`](#juscraper.courts.tjpb.client.TJPBScraper.cjsg).

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`cjsg_download()`](#juscraper.courts.tjpb.client.TJPBScraper.cjsg_download), ou a pasta de `retomada`.
* **Retorna:**
  Uma linha por decisão, como em [`cjsg()`](#juscraper.courts.tjpb.client.TJPBScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### baixar_acordao(id_documento, diretorio=None)

Baixa o inteiro teor de uma decisão da busca, acórdão ou monocrática, em HTML.

É o texto que o portal mostra em “Inteiro Teor” ao abrir o resultado:
ele o serve em HTML, e não em PDF. O arquivo sai em UTF-8, com o HTML
como o portal o manda; o texto puro sai, por exemplo, com
`juscraper.common.texto.html_para_texto`.

Um pedido por decisão, a `sleep_time` segundos ou mais do anterior.
O arquivo que já está no destino volta sem pedido.

* **Parâmetros:**
  * **id_documento** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `id_documento` do [`cjsg()`](#juscraper.courts.tjpb.client.TJPBScraper.cjsg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjpb.client.TJPBScraper.download_path). O
    HTML vai para `<diretorio>/acordaos/<id_documento>-<crc>.html`;
    o CRC-32 do id separa os que só diferem na caixa das letras.
* **Levanta:**
  * **EntradaInvalidaError** – `id_documento` vazio ou fora da forma do
        portal; antes do pedido. Subclasse de `ValueError`.
  * **DocumentoIndisponivelError** – O portal não conhece o id, ou o
        registro dele vem sem o texto; nada é gravado.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Resposta sem o registro da decisão.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON depois das tentativas do
        perfil `"acordao"`, ou JSON que não é objeto.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O Cloudflare do portal desafiou o pedido.
* **Retorna:**
  Caminho do HTML gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpb = jus.scraper("tjpb")
>>> df = tjpb.cjsg("dano moral", paginas=1)
>>> caminho = tjpb.baixar_acordao(df["id_documento"].iloc[0])
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o inteiro teor de cada linha da busca, em HTML; ver [`baixar_acordao()`](#juscraper.courts.tjpb.client.TJPBScraper.baixar_acordao).

Um pedido por linha, na ordem da tabela. A linha cujo arquivo já está
em `diretorio` não faz pedido, e a falha de uma linha não interrompe
o lote.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.tjpb.client.TJPBScraper.cjsg), ou tabela com a coluna `id_documento`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjpb.client.TJPBScraper.download_path).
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
    rede de `MOTIVOS_FALHA`, num
    `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` ou
    `erro_de_gravacao` encerra o lote, e as linhas seguintes saem
    com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpb = jus.scraper("tjpb")
>>> df = tjpb.cjsg("dano moral", paginas=1)
>>> df = tjpb.baixar_acordaos(df, diretorio="tjpb", retomada="tjpb_acordaos")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjpb.schemas.InputCJSGTJPB

Base: `SearchBase`, `DataJulgamentoMixin`, `AutoChunkMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJPBScraper.cjsg()`.

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ do processo.

#### *field* id_classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Id interno da classe no PJe, o campo `id_classe_judicial` de [https://pje-jurisprudencia.tjpb.jus.br/api/pje/classes/list](https://pje-jurisprudencia.tjpb.jus.br/api/pje/classes/list). Não é o código do CNJ, que a lista traz entre parênteses: a Apelação Cível (198) é `50`. O nome levanta erro, e o id fora da lista, aviso.

#### *field* id_orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome do órgão julgador, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), ou o id interno dele no PJe, o campo `id_orgao_julgador_colegiado` de [https://pje-jurisprudencia.tjpb.jus.br/api/pje/orgaosJulgadores/list](https://pje-jurisprudencia.tjpb.jus.br/api/pje/orgaosJulgadores/list). A lista não traz todos os órgãos: os que faltam (em 26/12/2026, os de id `3`, `4`, `11` e `12`) só vão pelo id. O nome fora dela levanta erro, e o id, aviso.

#### *field* id_relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome do relator, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), ou o id interno dele no PJe, o campo `id_relator` de [https://pje-jurisprudencia.tjpb.jus.br/api/pje/relatores/list](https://pje-jurisprudencia.tjpb.jus.br/api/pje/relatores/list). O nome vale com ou sem o gabinete e o título que a lista põe antes dele. O que tem mais de um id, como `João Batista Barbosa`, levanta erro com eles. O nome fora da lista também levanta erro, e o id, aviso.

#### *field* id_origem *: IdOrigem* *= '8,2'*

`8` turmas recursais, `2` Tribunal Pleno e câmaras, `8,2` as duas. O índice quase não marca a origem das turmas (13 decisões com `8` em 17/12/2026): para elas, use `id_orgao_julgador`.

#### *field* decisoes *: [bool](https://docs.python.org/3/builtins/functions.html#bool) | Literal['todas']* *= False*

`True` traz só as decisões monocráticas, sem os acórdãos (o seletor `Decisões Monocráticas` do portal); `"todas"`, os dois tipos, uma busca para cada, primeiro a dos acórdãos, e `paginas` vale para cada uma.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.courts.tjpb.schemas.InputBaixarAcordaosTJPB

Base: `InputBaixarDoCjsgBase`

Filtros de `TJPBScraper.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*
