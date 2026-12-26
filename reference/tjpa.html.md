# TJPA: `TJPAScraper`

Referência completa do raspador do TJPA. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJPA](../tribunais/tjpa.html.md).

### *class* juscraper.courts.tjpa.client.TJPAScraper

Base: `ConstrutorMixin`, `CjsgComCatalogos`[[`InputCJSGTJPA`](#juscraper.courts.tjpa.schemas.InputCJSGTJPA)], `CjsgScraper`[[`InputCJSGTJPA`](#juscraper.courts.tjpa.schemas.InputCJSGTJPA)]

Raspador do Tribunal de Justiça do Estado do Pará.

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

apelido de [`InputCJSGTJPA`](#juscraper.courts.tjpa.schemas.InputCJSGTJPA)

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca jurisprudência do 2º grau e das turmas recursais no TJPA.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo livre, procurado na ementa e no inteiro teor; o portal
    não deixa escolher o campo. Palavras soltas trazem as decisões com
    qualquer uma delas; para exigir todas, ligue-as com `E`
    (`"furto E roubo"`).
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based, de 100 decisões; `None` baixa todas. O
    portal entrega só os 10.000 primeiros resultados.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjpa) de `InputCJSGTJPA`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

O índice grava a data que falta como 01/01/1970: quase todas as decisões
monocráticas julgadas desde 2022 estão assim no julgamento, e a maior
parte das decisões, na publicação. O filtro de data as deixa de fora; a
data delas está na coluna `data_documento`, que o portal não filtra.

Acima do teto, o portal informa 10.000 e não o total real. Com
`paginas=None` e `auto_chunk`, a busca que chega a ele é dividida
por data de julgamento a partir do ano 1 (o índice tem datas como 0015);
`sort_by` vale dentro de cada janela. O dia que sozinho fica no teto,
como 01/01/1970, é baixado em pedaços por instância, relator, órgão
colegiado e classe, com as contagens da resposta; o pedaço que nenhum
deles parte vem até 10.000 decisões, e as classes fora das 10 que a
contagem traz ficam de fora. A decisão sem data de julgamento ou datada
depois de hoje fica fora de toda janela, sem aviso.

* **Levanta:**
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON depois das tentativas do
        perfil `"cjsg"`, ou JSON que não é objeto.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, `tipo` fora do
        catálogo do portal, ou só monocráticas com
        `data_julgamento_inicio` de 2023 em diante.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página além da 100, antes da requisição; `relator`,
        `orgao_julgador_colegiado` ou `classe` fora do catálogo de
        filtros do portal, ou que casa com mais de uma opção dele,
        antes da busca.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Resposta sem a contagem ou a lista, teto
        diferente de 10.000, ou catálogo de filtros sem a lista.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada;
        `.resultado` traz o que foi baixado, e a mensagem, o intervalo
        ou as páginas que faltam.
* **Avisos:**
  * **\`\`FiltroDeDataIncompletoWarning\`\`** – Filtro de data que deixa de fora
  * **decisões guardadas sem essa data (subclasse de \`\`UserWarning\`\`, em**
  * **\`\`juscraper.courts.tjpa.exceptions\`\`).**
  * **\`\`UserWarning\`\`** – Primeira divisão por data, com o mínimo de
  * **requisições, ou busca no teto com \`\`auto_chunk=False\`\`; pedaço do dia**
  * **que fica no teto e classes que nenhum pedaço alcança.**
* **Retorna:**
  Uma linha por decisão; `instancia` diz de quem ela é –     `"segundo_grau"` ou `"turma_recursal"`. `ementa` é `None` na decisão monocrática,
  que o portal manda sem ela, e `assunto` junta os assuntos com
  `"; "`. `data_julgamento` e `data_publicacao` vêm vazias
  (`NaT`) quando o índice não tem a data, que ele grava como
  01/01/1970 ou `null`; `data_documento` traz a data dessas
  decisões, como vem.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpa = jus.scraper("tjpa")
>>> df = tjpa.cjsg("dano moral", paginas=1,
...                data_julgamento_inicio="2024-01-01")
```

#### \_\_init_\_(`*`, sleep_time=1.0, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira. Default 1.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador, os de
    `perfis_http` (ver `RequestPolicy`),
    por exemplo `{"cjsg": {"timeout": 60, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjpa.client.TJPAScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjpa.client.TJPAScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjpa.client.TJPAScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjpa.client.TJPAScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjpa.client.TJPAScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjpa.client.TJPAScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjpa.schemas.InputCJSGTJPA

Base: `SearchBase`, `InstanciasMixin`, `DataJulgamentoMixin`, `DataPublicacaoMixin`, `AutoChunkMixin`, `RetomadaMixin`

Filtros de `TJPAScraper.cjsg()`.

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um relator do catálogo de filtros do portal, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* orgao_julgador_colegiado *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um órgão julgador colegiado do catálogo de filtros do portal, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Uma classe do catálogo de filtros do portal, como `apelação cível`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* assunto *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um assunto, com os acentos e os espaços como o portal os escreve; maiúsculas não contam. Vai como foi escrito, [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome): o catálogo do portal traz só os 250 primeiros assuntos em ordem alfabética, e o portal filtra também pelos que ficam fora dele (`indenização por dano moral`).

#### *field* origem *: NomeOuLista* *= None*

Deprecado, sai na 0.9.0: `tribunal de justiça do estado do pará` é `turmas_recursais=False`, e `turmas recursais dos juizados especiais`, `segundo_grau=False`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* tipo *: NomeOuLista* *= None*

`acórdão` ou `decisão monocrática` (sem valor, os dois), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* sort_order *: Literal['asc', 'desc']* *= 'desc'*

#### *field* sort_by *: SortBy* *= 'datajulgamento'*

O índice tem datas de julgamento impossíveis, como o ano 8201, que vêm primeiro em `datajulgamento` decrescente; `data_julgamento_fim` as exclui.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*
