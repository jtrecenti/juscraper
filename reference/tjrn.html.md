# TJRN: `TJRNScraper`

Referência completa do raspador do TJRN. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJRN](../tribunais/tjrn.html.md).

### *class* juscraper.courts.tjrn.client.TJRNScraper

Base: `CjsgComDiretorioScraper`[[`InputCJSGTJRN`](#juscraper.courts.tjrn.schemas.InputCJSGTJRN)]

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

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca jurisprudência no TJRN.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo procurado no campo de `buscar_em` (por padrão, a
    ementa). O portal ignora as preposições e as conjunções `e` e
    `ou` em minúsculas: termo só com elas, como `"de"`, conta
    como busca vazia.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjrn) de `InputCJSGTJRN`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

As combinações a que o portal responderia zero resultados sem erro
levantam `ValidationError`: graus diferentes entre `decisoes`,
`jurisdicoes` e `grau` e, com termo na ementa,
`decisoes="Sentença"`, `grau="1"` ou `decisoes="Decisão"` com
`jurisdicoes` ou `sistema="PJE"`; nesses casos, busque o termo com
`buscar_em="inteiro_teor"`. `decisoes="Decisão"` sem esses filtros
passa, mas só algumas monocráticas do SAJ, de 2008, têm ementa.

* **Levanta:**
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON (corpo vazio ou HTML)
        depois das tentativas do perfil `"cjsg"`, ou JSON que não é objeto.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, combinação que o portal não
        atende, ou id no lugar do nome em `classe`,
        `orgao_julgador`, `relator` ou `colegiado`.
* **Retorna:**
  Uma linha por decisão. `relator` é o `magistrado` do portal (o juiz,
  : na sentença), e `tipo_decisao` é `"Acórdão"`, `"Decisão"`
    (monocrática) ou `"Sentença"`.
    As datas saem vazias quando o índice grava 30/12/1899 no lugar da
    que falta, nas decisões do SAJ.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjrn = jus.scraper("tjrn")
>>> df = tjrn.cjsg("dano moral", paginas=1, buscar_em="inteiro_teor")
```

#### \_\_init_\_(verbose=0, download_path=None, sleep_time=1.0, \*\*kwargs)

Cria o raspador.

* **Parâmetros:**
  * **verbose** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Nível de log; `0` silencia as mensagens informativas.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta dos arquivos baixados; com `None`, uma pasta
    temporária é criada no primeiro uso.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira. Default 1.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Demais opções de `HTTPScraper`,
    como `politica`; nome desconhecido levanta `TypeError`.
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

### *pydantic model* juscraper.courts.tjrn.schemas.InputCJSGTJRN

Base: `SearchBase`, `DataJulgamentoMixin`, `RetomadaMixin`

Filtros de `TJRNScraper.cjsg()`.

#### BACKEND_DATE_FORMAT *: ClassVar[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= '%d-%m-%Y'*

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ do processo.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome como o portal o mostra, como `APELAÇÃO CÍVEL`.

#### *field* orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome como o portal o mostra, como `Gabinete 2 da 3ª Turma Recursal`.

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome como o portal o mostra, como `PAULO LUCIANO MAIA MARQUES`.

#### *field* colegiado *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome como o portal o mostra, como `Primeira Câmara Cível`.

#### *field* sistema *: Sistema | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Vazio busca todos.

#### *field* decisoes *: Decisoes | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

`Decisão` são as monocráticas, dos dois graus; `Acórdão`, as colegiadas, do 2º; `Sentença`, as do 1º. Vazio busca todas.

#### *field* jurisdicoes *: Jurisdicoes | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

`TJ` (órgãos do Tribunal) ou `TR` (Turmas Recursais e de Uniformização), só do 2º grau. Vazio busca todas.

#### *field* grau *: Grau | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Vazio busca os dois.

#### *field* buscar_em *: BuscarEm* *= 'ementa'*

`inteiro_teor` busca no texto integral, que acórdãos, monocráticas e sentenças têm; no portal, só os acórdãos têm ementa.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
