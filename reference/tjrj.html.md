# TJRJ: `TJRJScraper`

Referência completa do raspador do TJRJ. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJRJ](../tribunais/tjrj.html.md).

### *class* juscraper.courts.tjrj.client.TJRJScraper

Base: `PastaDeDownloadMixin`, `CjsgComCatalogos`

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
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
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

#### \_\_init_\_(sleep_time=1.0, `*`, download_path=None, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da primeira
    e de cada inteiro teor depois da busca ou de outro.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta de [`baixar_acordaos()`](#juscraper.courts.tjrj.client.TJRJScraper.baixar_acordaos). `None` usa um
    diretório temporário.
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
  Uma linha por processo, como em [`cjsg()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos e decisões monocráticas da 2ª instância e das turmas recursais no TJRJ.

O portal busca uma origem por vez: a pesquisa faz uma busca na 2ª
instância e outra na Turma Recursal, e a tabela traz primeiro as linhas
de uma, e depois as da outra. `turmas_recursais=False` economiza a
segunda. O órgão ou o magistrado que só uma delas tem dá zero na outra.

Sem `competencia`, faz uma busca para cada uma (a cível, a criminal
e, na Turma Recursal, a fazendária), e sem ano, em todos os anos. O
portal só entrega as 1.999 primeiras páginas de uma busca, 10
processos em cada: a que passa disso, sem `paginas`, é dividida por
ano, com um `UserWarning` que diz o tamanho da coleta, e o ano que
sozinho passa disso vem até a página 1.999, com outro aviso. Um termo
amplo em todos os anos leva horas ou dias: restrinja os anos ou use
`retomada`.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre; obrigatório. Palavras soltas trazem
    as decisões com todas elas; aspas buscam a frase exata.
  * **paginas** – Páginas 1-based de cada busca (instância e competência),
    das decisões mais recentes às mais antigas; `None` baixa
    todas. A última que o portal entrega é a 1.999. Elas andam
    pelas decisões encontradas, e não pelos processos: um
    processo pode estar em mais de uma (na tabela, sai uma vez), e a busca pode ter mais
    páginas que o total dividido por 10.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjrj) de `InputCJSGTJRJ`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, inclusive `data_julgamento_*` e
        `data_publicacao_*`.
  * **ValidationError** – Filtro inválido, vírgula em
        `magistrado_codigo` ou `orgao_codigo`, `ano_inicio` depois de
        `ano_fim` (o portal devolveria zero documentos), ou
        `pesquisa` vazia, que o formulário não deixa buscar.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `ano_inicio`, `ano_fim` ou `competencia` que o
        formulário da origem não oferece (como `ano_inicio=2020`
        com `origem="2"`), que o portal responderia com HTTP 500; ou nome
        de magistrado ou de órgão fora do formulário, com os mais parecidos
        (o órgão é procurado nas competências e nas instâncias da busca).
        Sai antes da busca.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Formulário sem `__VIEWSTATE`, página sem
        `DocumentosConsulta` ou `ResultConsulta`, primeira sem
        `TotalDocs`, ou página dentro do total vazia, incompleta ou
        repetida.
* **Retorna:**
  Uma linha por processo, com a primeira decisão dele;
  : `instancia` diz de quem é (`"segundo_grau"` ou
    `"turma_recursal"`), `tipo_decisao`, o que é (`"acordao"` ou
    `"monocratica"`, tirada de `tipo_documento`), `competencia`, a busca que a trouxe
    (`"Cível"`, `"Criminal"` ou `"Fazendária"`; `None` no
    Conselho da Magistratura),
    `cod_documento`, a chave da decisão no portal, e
    `numero_antigo`, o número anterior ao CNJ. `ementa` não é o
    texto inteiro, que [`baixar_acordaos()`](#juscraper.courts.tjrj.client.TJRJScraper.baixar_acordaos) baixa em PDF pela
    coluna `arq_ged`. Ela vem vazia em segredo de justiça
    (`segredo_justica`), em que o portal não oferece o
    documento, e nas decisões de que ele não tem o arquivo, como
    as dos Tribunais de Alçada. `decisoes` lista as decisões do
    mesmo processo, a da linha primeiro e depois, por exemplo, os
    embargos e o agravo interno; cada uma é um dicionário com
    `cod_documento`, `tipo_documento`,
    `data_julgamento`, `data_publicacao`, `ementa` e
    `arq_ged`. A que casou com a busca pode ser outra que não a
    da linha: por isso a busca de 2024 pode trazer um acórdão de
    2022, e a busca só de acórdãos, uma linha com
    `tipo_documento` de monocrática.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjrj = jus.scraper("tjrj")
>>> df = tjrj.cjsg("dano moral", ano_inicio=2024, ano_fim=2024,
...                paginas=range(1, 3))
```

Uma linha por decisão, que o [`baixar_acordaos()`](#juscraper.courts.tjrj.client.TJRJScraper.baixar_acordaos) também aceita.
Ficam de fora as linhas sem `decisoes`, como as gravadas numa
pasta de `retomada` antes de a coluna existir:

```pycon
>>> import pandas as pd
>>> todas = pd.json_normalize(df.to_dict("records"), "decisoes", "processo")
```

#### baixar_acordao(arq_ged, diretorio=None)

Baixa o PDF do inteiro teor de uma decisão da busca, acórdão ou monocrática.

É o documento do link “Íntegra” da página de resultados, num pedido
só, sem login e sem captcha. Na Turma Recursal (`origem="4"`), é o
voto; a súmula do julgamento, de uma página, é outro documento, que
só aparece na lista `Decisoes` do [`cjsg_download()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg_download). Os PDFs
antigos podem ser imagem digitalizada, sem texto: os três de 2003
conferidos em 24/12/2026 eram. O PDF que já está no destino volta sem
pedido.

* **Parâmetros:**
  * **arq_ged** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `arq_ged` do [`cjsg()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg), ou o de uma das `decisoes`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjrj.client.TJRJScraper.download_path). O
    PDF vai para `<diretorio>/acordaos/<arq_ged>.pdf`.
* **Levanta:**
  * **ArqGedInvalidoError** – `arq_ged` fora da forma do portal (48
        dígitos hexadecimais), como a célula vazia do segredo de
        justiça; antes do pedido. Subclasse de `ValueError`.
  * **InteiroTeorIndisponivelError** – O portal respondeu sem PDF; nada é
        gravado. `DocumentoInexistenteError`, a subclasse, quando
        ele diz que não conhece a chave.
* **Retorna:**
  Caminho do PDF gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjrj = jus.scraper("tjrj")
>>> df = tjrj.cjsg("dano moral", ano_inicio=2024, ano_fim=2024, paginas=1)
>>> caminho = tjrj.baixar_acordao(df["arq_ged"].iloc[0])
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o PDF do inteiro teor de cada linha da busca; ver [`baixar_acordao()`](#juscraper.courts.tjrj.client.TJRJScraper.baixar_acordao).

Um pedido por linha, a `sleep_time` ou mais do anterior. A falha de
uma linha não interrompe o lote. A pasta de `retomada` do
[`cjsg()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg) começada antes de a coluna `arq_ged` existir não a traz
nas páginas já gravadas: refaça a busca numa pasta nova.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.tjrj.client.TJRJScraper.cjsg), ou tabela com a coluna `arq_ged`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjrj.client.TJRJScraper.download_path).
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
  : `motivo_falha`: `entrada_invalida` (sem pedido; é o caso do
    `arq_ged` vazio do segredo de justiça), `nao_encontrado`, `nao_pdf` ou um
    motivo de rede de `MOTIVOS_FALHA`,
    num `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` ou
    `erro_de_gravacao` encerra o lote, e as linhas seguintes saem
    com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjrj = jus.scraper("tjrj")
>>> df = tjrj.cjsg("dano moral", ano_inicio=2024, ano_fim=2024, paginas=1)
>>> df = tjrj.baixar_acordaos(df, diretorio="tjrj")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjrj.schemas.InputCJSGTJRJ

Base: `SearchBase`, `InstanciasMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJRJScraper.cjsg()`.

#### *field* ano_inicio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Primeiro ano de julgamento, o único filtro de data do portal. Sem valor, o mais antigo que o formulário da origem oferece (1975): sem `ano_inicio` nem `ano_fim`, a busca é em todos os anos.

#### *field* ano_fim *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Último ano de julgamento. Sem valor, o mais recente da origem (o corrente, ou 1998 nos Tribunais de Alçada).

#### *field* competencia *: Annotated[Competencia | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_int_vira_texto, json_schema_input_type=Competencia | CompetenciaInt | [None](https://docs.python.org/3/builtins/constants.html#None))]* *= None*

`1` cível, `2` criminal, `3` fazendária (só na Turma Recursal, e a busca deixa a 2ª instância de fora, com aviso). Sem valor, todas as da origem, uma busca para cada; o Conselho da Magistratura não tem competência.

#### *field* origem *: Annotated[Origem | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_int_vira_texto, json_schema_input_type=Origem | OrigemInt | [None](https://docs.python.org/3/builtins/constants.html#None))]* *= None*

Uma origem só do formulário, no lugar de `segundo_grau` e `turmas_recursais`: `1` 2ª instância, `2` Tribunal de Alçada Cível, `3` Tribunal de Alçada Criminal, `4` Turma Recursal, `5` Conselho da Magistratura.

#### *field* tipo_acordao *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Inclui os acórdãos. `False` com `tipo_monocratica=False` levanta `ValidationError`.

#### *field* tipo_monocratica *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Inclui as decisões monocráticas. `False` com `tipo_acordao=False` levanta `ValidationError`.

#### *field* magistrado_codigo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome do magistrado, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), com ou sem o título (`Des(a).`, `Juiz(a)`, `JDS. DES.`), ou o código dele: o `value` da opção no combo `cmbMagistrado` do [formulário]([https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx](https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx)). Para mais de um, separe com `;`; a vírgula levanta `ValidationError`. O código que não existe dá zero decisões, com aviso quando a busca inteira vem vazia.

#### *field* orgao_codigo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome do órgão julgador, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), ou o código, separados por `;` como em `magistrado_codigo`: o `value` da opção no combo `cmbOrgaoJulgador`. O nome é procurado nas competências e nas instâncias da busca. O das câmaras criminais e das turmas recursais criminais e fazendárias, que o formulário só mostra com a competência escolhida, custa de um a três pedidos a mais, uma vez por raspador; o código, nenhum.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.courts.tjrj.schemas.InputBaixarAcordaosTJRJ

Base: `InputBaixarDoCjsgBase`

Filtros de `TJRJScraper.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*
