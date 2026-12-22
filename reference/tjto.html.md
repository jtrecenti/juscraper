# TJTO: `TJTOScraper`

Referência completa do raspador do TJTO. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJTO](../tribunais/tjto.html.md).

### *class* juscraper.courts.tjto.client.TJTOScraper

Base: `CjsgComDiretorioScraper`[[`InputCJSGTJTO`](#juscraper.courts.tjto.schemas.InputCJSGTJTO)]

Raspador do Tribunal de Justiça do Tocantins.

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

apelido de [`InputCJSGTJTO`](#juscraper.courts.tjto.schemas.InputCJSGTJTO)

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca jurisprudência de 2º grau no TJTO.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas. A menor página
    pedida sai primeiro, e o total dela descarta as páginas além do
    fim da busca, sem pedi-las, com aviso no logger `juscraper.tjto`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjto) de `InputCJSGTJTO`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O AWS WAF desafia ou pede CAPTCHA, o que
        acontece depois de algumas buscas seguidas do mesmo IP, antes de
        qualquer página.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Página que falha (o bloqueio do WAF, por
        exemplo) depois de outra baixada; `.resultado` traz as
        anteriores, e a mensagem, as que faltam.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – A resposta não é a lista de resultados, ou
        uma página dentro do total vem vazia ou repetida.
* **Retorna:**
  Uma linha por decisão, sem a ementa, que [`cjsg_ementa()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg_ementa) busca
  : pelo `uuid`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjto = jus.scraper("tjto")
>>> df = tjto.cjsg("dano moral", paginas=1,
...                data_julgamento_inicio="2024-01-01")
```

#### cjpg_download(pesquisa=None, paginas=None, tipo_documento='acordaos', ordenacao='DESC', numero_processo=None, data_julgamento_inicio=None, data_julgamento_fim=None, `*`, soementa=False, \*\*kwargs)

Baixa as páginas HTML de [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg), com os mesmos argumentos.

* **Retorna:**
  Uma string HTML por página; com `retomada`, a pasta, que
  : [`cjpg_parse()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg_parse) lê.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **tipo_documento** ([*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'acordaos'* *,*  *'decisoes'* *,*  *'sentencas'* *]*)
  * **ordenacao** ([*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'ASC'* *,*  *'DESC'* *,*  *'RELEV'* *]*)
  * **numero_processo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **data_julgamento_inicio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*date*](https://docs.python.org/3/library/datetime.html#datetime.date) *|* *None*)
  * **data_julgamento_fim** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*date*](https://docs.python.org/3/library/datetime.html#datetime.date) *|* *None*)
  * **soementa** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool))
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjpg_parse(resultados_brutos)

Lê as páginas de [`cjpg_download()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg_download).

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`cjpg_download()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg_download), ou a pasta de `retomada`.
* **Retorna:**
  O DataFrame de [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjpg(pesquisa=None, paginas=None, tipo_documento='acordaos', ordenacao='DESC', numero_processo=None, data_julgamento_inicio=None, data_julgamento_fim=None, `*`, soementa=False, \*\*kwargs)

Busca jurisprudência de 1º grau no TJTO, com os filtros e as condutas de [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg).

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **tipo_documento** ([*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'acordaos'* *,*  *'decisoes'* *,*  *'sentencas'* *]*) – Acórdãos, decisões monocráticas ou sentenças.
  * **ordenacao** ([*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'ASC'* *,*  *'DESC'* *,*  *'RELEV'* *]*) – `"DESC"` (mais recentes), `"ASC"` (mais antigos) ou
    `"RELEV"` (mais relevantes).
  * **numero_processo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Número CNJ do processo.
  * **data_julgamento_inicio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*date*](https://docs.python.org/3/library/datetime.html#datetime.date) *|* *None*) – Data inicial de julgamento, como
    `"01/03/2024"` ou `date`.
  * **data_julgamento_fim** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*date*](https://docs.python.org/3/library/datetime.html#datetime.date) *|* *None*) – Data final de julgamento, nos mesmos formatos.
  * **soementa** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Se `True`, busca só no texto da ementa.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjpgtjto) de `InputCJPGTJTO`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O AWS WAF desafia ou pede CAPTCHA antes de
        qualquer página.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Página que falha depois de outra baixada;
        `.resultado` traz as anteriores.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – A resposta não é a lista de resultados, ou
        uma página dentro do total vem vazia ou repetida.
* **Retorna:**
  Uma linha por decisão, com as colunas de [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg); `relator`
  : traz o juiz.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjto = jus.scraper("tjto")
>>> df = tjto.cjpg("dano moral", paginas=1, tipo_documento="sentencas")
```

#### cjsg_ementa(uuid)

Busca a ementa de um documento pelo UUID.

* **Parâmetros:**
  **uuid** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – UUID do documento, da coluna `uuid` do resultado de
  [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg) ou [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg).
* **Retorna:**
  Dicionário com o texto da ementa e o número do processo.
* **Levanta:**
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O AWS WAF desafia ou pede CAPTCHA.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON depois das tentativas
        do perfil `"ementa"`, ou fora da forma
        `{"response": {"docs": [...]}}`.
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjto = jus.scraper("tjto")
>>> df = tjto.cjsg("dano moral", paginas=1)
>>> ementa = tjto.cjsg_ementa(df["uuid"].iloc[0])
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

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg).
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

### *pydantic model* juscraper.courts.tjto.schemas.InputCJSGTJTO

Base: `_InputFiltrosTJTO`

Filtros de `TJTOScraper.cjsg()`.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None

### *pydantic model* juscraper.courts.tjto.schemas.InputCJPGTJTO

Base: `_InputFiltrosTJTO`

Filtros de `TJTOScraper.cjpg()`, os mesmos do `cjsg`.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None

### *pydantic model* juscraper.courts.tjto.schemas.InputCjsgEmentaTJTO

Base: [`BaseModel`](https://pydantic.dev/docs/validation/latest/api/pydantic/base_model/#pydantic.BaseModel)

Filtros de `TJTOScraper.cjsg_ementa()`: o `uuid` de um resultado do `cjsg` ou do `cjpg`.

#### *field* uuid *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*
