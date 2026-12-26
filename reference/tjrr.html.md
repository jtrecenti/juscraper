# TJRR: `TJRRScraper`

Referência completa do raspador do TJRR. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJRR](../tribunais/tjrr.html.md).

### *class* juscraper.courts.tjrr.client.TJRRScraper

Base: `ConstrutorMixin`, `CjsgScraper`[[`InputCJSGTJRR`](#juscraper.courts.tjrr.schemas.InputCJSGTJRR)]

Raspador do Tribunal de Justiça de Roraima (TJRR).

Usa a busca de jurisprudência em JSF/PrimeFaces de `jurisprudencia.tjrr.jus.br`.
Os perfis de `politica` são `"formulario"` e `"cjsg"`.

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

apelido de [`InputCJSGTJRR`](#juscraper.courts.tjrr.schemas.InputCJSGTJRR)

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca acórdãos e decisões monocráticas no TJRR.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre, procurado na ementa.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas. Acórdãos e
    monocráticas têm paginação própria no portal: a página `n`
    traz a página `n` de cada tabela (até 10 + 10 linhas), e
    `None` vai até o fim da mais longa.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjrr) de `InputCJSGTJRR`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

`relator`, `classe` e `orgao_julgador` seguem a regra dos
[filtros pelo nome da opção](../api-conventions.html#filtros-pelo-nome-da-opcao),
nas opções do formulário; `orgao_julgador` aceita também o código. O
portal tem um intervalo de datas só.

Com `diretorio`, o PDF do inteiro teor de cada decisão monocrática
é baixado durante a busca para `<diretorio>/inteiro_teor/`. O
portal só dá o PDF na sessão da busca, para a linha que está na
página corrente da tabela, e o link expira em menos de uma hora; por
isso não há um `baixar_acordaos(df)` para depois. Custa dois pedidos
por monocrática. O PDF cujo nome não traz o número do processo da
linha é recusado. Com `retomada`, a página gravada com um PDF que
sumiu da pasta ou que falhou é baixada de novo.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `relator`, `classe` ou `orgao_julgador` fora do
        formulário, ou `classe` que casa com mais de uma opção.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O servidor não confirma os relatores, a busca
        não volta a página de resultados, ou, além da página 1, a tabela
        ou o paginador faltam, a sessão JSF expirou ou a página vem
        vazia ou repetida.
  * **ValidationError** – Filtro inválido, `data_julgamento_*` e
        `data_publicacao_*` juntas, ou data anterior a 01/01/2006, que
        o portal recusa. Só com a data final, a inicial vai como
        01/01/2006.
* **Retorna:**
  Acórdãos e monocráticas juntos; `tipo_decisao` diz de que tabela
  : veio a linha (`"acordao"` ou `"monocratica"`). O texto
    inteiro do acórdão, até a assinatura do relator, vem em
    `inteiro_teor`, sem pedido a mais, com as quebras de linha
    que o portal marca: de 2015 a 2025, uma por linha do texto;
    em parte dos de 2026, nenhuma. Ficam sem `inteiro_teor`
    as monocráticas, cujo texto o portal só serve em PDF, e os
    processos em segredo de justiça, que vêm sem o texto. Com
    `diretorio`, saem também `caminho_inteiro_teor`, o PDF
    da monocrática (`None` nos acórdãos, no segredo de justiça
    e na falha), e `motivo_falha`; a falha não interrompe a
    busca e sai num `UserWarning` ao fim. `instancia`, do nome
    do órgão, diz de quem é a decisão: `"segundo_grau"` ou
    `"turma_recursal"`.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjrr = jus.scraper("tjrr")
>>> df = tjrr.cjsg("dano moral", paginas=1,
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

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjrr.client.TJRRScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjrr.client.TJRRScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjrr.client.TJRRScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjrr.client.TJRRScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjrr.client.TJRRScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjrr.client.TJRRScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjrr.schemas.InputCJSGTJRR

Base: `SearchBase`, `UmaDataSoMixin`, `RetomadaMixin`, `DiretorioMixin`

Filtros de `TJRRScraper.cjsg()`; com `diretorio`, a pasta dos PDFs das decisões monocráticas.

#### *field* relator *: NomeOuLista* *= None*

Nome regimental, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como na coluna `relator` (`"ALMIRO PADILHA"`); vale para as listas de 2º grau, da Turma Recursal e dos aposentados e ex-convocados.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* orgao_julgador *: NomeOuLista* *= None*

Nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao) (`"Primeira Turma Cível"`), ou código (`"PRIMEIRA_TURMA_CIVEL"`).

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Espécie de recurso, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `Apelação Cível`, que a coluna `classe` traz como `AC - Apelação Cível`.

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

CNJ (20 dígitos) ou SISCOM (13), com ou sem máscara.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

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

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*
