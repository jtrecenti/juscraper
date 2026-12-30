# TJRN: `TJRNScraper`

Referência completa do raspador do TJRN. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJRN](../tribunais/tjrn.html.md).

### *class* juscraper.courts.tjrn.client.TJRNScraper

Base: `ConstrutorMixin`, `CjsgComCatalogos`, `CjsgScraper`

Raspador do Tribunal de Justiça do Rio Grande do Norte (TJRN).

Usa a API JSON do TJRN, sobre Elasticsearch, em `jurisprudencia.tjrn.jus.br`.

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

apelido de [`InputCJSGTJRN`](#juscraper.courts.tjrn.schemas.InputCJSGTJRN)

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

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjrn.client.TJRNScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjrn.client.TJRNScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjrn.client.TJRNScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjrn.client.TJRNScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjrn.client.TJRNScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjrn.client.TJRNScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos no TJRN, pela ementa; as monocráticas e as sentenças com o termo, só com `buscar_em`.

Por padrão, o termo é procurado na ementa, e as monocráticas, as sentenças
e os despachos quase nunca têm uma: a busca aceita todos os tipos, mas traz
na prática só acórdãos, do tribunal e das turmas recursais. “dano moral”,
em março de 2025, achava 1.185 decisões na ementa e 6.222 no inteiro
teor, com `buscar_em="inteiro_teor"`. A busca com
termo que os alcança avisa, com
[`TermoSoNaEmentaWarning`](excecoes.html.md#juscraper.common.exceptions.TermoSoNaEmentaWarning), salvo se a
chamada escolhe `buscar_em`.

* **Parâmetros:**
  * **pesquisa** – Termo procurado no campo de `buscar_em` (por padrão, a
    ementa). Palavras soltas trazem as decisões com todas elas;
    aspas buscam a frase exata. O portal ignora as preposições e as
    conjunções `e` e `ou` em minúsculas: termo só com elas,
    como `"de"`, conta como busca vazia.
  * **paginas** – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjrn) de `InputCJSGTJRN`.

As combinações a que o portal responderia zero resultados sem erro
levantam `ValidationError`: graus diferentes entre `decisoes`,
`jurisdicoes` e `grau` e, com termo na ementa,
`decisoes="Sentença"`, `grau="1"` ou `decisoes="Decisão"` com
`jurisdicoes` ou `sistema="PJE"`; nesses casos, busque o termo com
`buscar_em="inteiro_teor"`. `decisoes="Decisão"` sem esses filtros
passa, mas só algumas monocráticas do SAJ, de 2008, têm ementa.

`classe`, `orgao_julgador`, `relator` e `colegiado` são conferidos
nas listas do formulário, um pedido por filtro na primeira busca que o
usa. Elas não têm todos os nomes do SAJ: o nome fora delas vai como foi
escrito, e um `UserWarning` traz os mais parecidos se a busca não
trouxer nada.

* **Levanta:**
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON (corpo vazio ou HTML)
        depois das tentativas do perfil `"cjsg"`, ou JSON que não é objeto.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, combinação que o portal não
        atende, ou id no lugar do nome em `classe`,
        `orgao_julgador`, `relator` ou `colegiado`.
* **Avisos:**
  * **\`\`TermoSoNaEmentaWarning\`\`** – Busca com termo na ementa que alcança
  * **tipos quase sempre sem ementa. Subclasse de \`\`UserWarning\`\`, em**
  * **\`\`juscraper.common.exceptions\`\`.**
* **Retorna:**
  Uma linha por decisão. `instancia` diz de quem ela é
  : (`"segundo_grau"`, `"turma_recursal"` ou, no 1º grau, vazia).
    `relator` é o `magistrado` do portal (o juiz,
    na sentença); no 2º grau do SAJ, em que esse campo quase nunca é o
    relator, é o nome escrito no cabeçalho ou na assinatura da decisão,
    como o texto o traz (`Des. Joao Reboucas`,
    `Desembargador João Rebouças`), ou `None` sem ele. `tipo_decisao`
    é `"acordao"`, `"monocratica"`, `"sentenca"` ou, na
    decisão do 1º grau que não é sentença, `"decisao_primeiro_grau"`, e `tipo_decisao_portal`
    traz o rótulo do portal (`"Acórdão"`, `"Decisão"` ou
    `"Sentença"`). O texto completo sai em
    `inteiro_teor`, com um parágrafo por linha: nas monocráticas e
    nas sentenças, que em geral não têm `ementa`, é o único texto, e
    nos acórdãos do SAJ, cuja `ementa` o portal corta em 2.000
    caracteres, traz a ementa inteira, às vezes sem acentos.
    As datas saem vazias quando o índice grava 30/12/1899 no lugar da
    que falta, nas decisões do SAJ. O índice grava a hora em UTC, e
    `data_publicacao` e, no 2º grau, `data_julgamento` saem no dia
    de Brasília, com a hora em `data_hora_publicacao` e
    `data_hora_julgamento`; a assinatura sem hora (1º grau) é o dia
    em UTC, como o portal a mostra. O filtro de `data_julgamento_*`
    compara o dia em UTC: a decisão assinada das 21:00 às 23:59 de
    Brasília entra na janela do dia seguinte.
    `id_documento` é o número do documento do texto no sistema de
    origem (o `id_documento_teor` do portal); o PJe e o SAJ numeram
    cada um os seus, então ele só identifica a decisão junto de
    `sistema`.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjrn = jus.scraper("tjrn")
>>> df = tjrn.cjsg("dano moral", paginas=1, buscar_em="inteiro_teor")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjrn.schemas.InputCJSGTJRN

Base: `SearchBase`, `DataJulgamentoMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJRNScraper.cjsg()`.

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ do processo.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como `APELAÇÃO CÍVEL`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal não tem todos os nomes do SAJ: o que está fora dela vai como veio, com aviso se a busca não trouxer nada, e o escrito de outro jeito vai junto do que está nela.

#### *field* orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como `Gabinete 2 da 3ª Turma Recursal`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal não tem todos os nomes do SAJ: o que está fora dela vai como veio, com aviso se a busca não trouxer nada, e o escrito de outro jeito vai junto do que está nela.

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como `PAULO LUCIANO MAIA MARQUES`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal não tem todos os nomes do SAJ: o que está fora dela vai como veio, com aviso se a busca não trouxer nada, e o escrito de outro jeito vai junto do que está nela. O portal compara com o `magistrado` do índice, que no 2º grau do SAJ quase nunca é o relator: lá, o nome do relator traz 0 decisões.

#### *field* colegiado *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como `Primeira Câmara Cível`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal não tem todos os nomes do SAJ: o que está fora dela vai como veio, com aviso se a busca não trouxer nada, e o escrito de outro jeito vai junto do que está nela.

#### *field* sistema *: Sistema | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Vazio busca todos.

#### *field* decisoes *: Decisoes | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

`Decisão` são as monocráticas, dos dois graus; `Acórdão`, as colegiadas, do 2º; `Sentença`, as do 1º. Vazio busca todas.

#### *field* jurisdicoes *: Jurisdicoes | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

`TJ` (órgãos do Tribunal) ou `TR` (Turmas Recursais e de Uniformização), só do 2º grau e só do PJe: `TJ` deixa de fora as decisões do Tribunal no SAJ, que o portal não marca. Vazio busca todas; para separar as duas sem perder o SAJ, use a coluna `instancia`.

#### *field* grau *: Grau | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Vazio busca os dois.

#### *field* buscar_em *: BuscarEm* *= 'ementa'*

`inteiro_teor` busca no texto integral, que acórdãos, monocráticas e sentenças têm; no portal, só os acórdãos têm ementa.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*
