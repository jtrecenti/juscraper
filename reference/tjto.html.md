# TJTO: `TJTOScraper`

Referência completa do raspador do TJTO. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJTO](../tribunais/tjto.html.md).

### *class* juscraper.courts.tjto.client.TJTOScraper

Base: `CjsgScraper`[[`InputCJSGTJTO`](#juscraper.courts.tjto.schemas.InputCJSGTJTO)]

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

#### \_\_init_\_(`*`, sleep_time=1.0, politica=None)

Configura o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira. Default 1.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes dos perfis HTTP `ementa` e `cjsg`.
* **Tipo de retorno:**
  None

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
  Uma linha por decisão, com o texto que a busca já traz, sem pedido
  : a mais. Com `tipo_documento="acordaos"`, a ementa, em
    `ementa`, igual à de [`cjsg_ementa()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg_ementa), sem o rodapé de
    citação; com `"decisoes"` (monocráticas) ou `"sentencas"`,
    a decisão inteira, até a assinatura, em `inteiro_teor`, com um
    parágrafo por linha. A outra coluna fica `None`.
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
  : traz o juiz. Com `tipo_documento="sentencas"` ou
    `"decisoes"`, a decisão inteira vem em `inteiro_teor`; com
    `"acordaos"` (os das turmas recursais), a ementa, em `ementa`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjto = jus.scraper("tjto")
>>> df = tjto.cjpg("dano moral", paginas=1, tipo_documento="sentencas")
```

#### cjsg_ementa(uuid)

Busca a ementa de um documento pelo UUID, num pedido ao `ementa.php`.

O [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg) e o [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg) já trazem o mesmo texto, sem pedido a
mais: a ementa dos acórdãos em `ementa` e a decisão inteira das
monocráticas e das sentenças em `inteiro_teor`. Este método serve
para o documento de que só se tem o `uuid`, e devolve também o
rodapé de citação (`rodape_ementa`). Cada pedido conta para o
bloqueio do AWS WAF, que chega depois de poucas requisições.

* **Parâmetros:**
  **uuid** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – UUID do documento, da coluna `uuid` do resultado de
  [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg) ou [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg).
* **Retorna:**
  Dicionário do `ementa.php` –

  `ementa`, em HTML, `rodape_ementa`
  : e `numero_processo`; vazio quando o documento não é achado.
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

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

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
