# TJPR: `TJPRScraper`

Referência completa do raspador do TJPR. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJPR](../tribunais/tjpr.html.md).

### *class* juscraper.courts.tjpr.client.TJPRScraper

Base: `CjsgDownloadScraper`[[`InputCJSGTJPR`](#juscraper.courts.tjpr.schemas.InputCJSGTJPR)]

Raspador do Tribunal de Justiça do Paraná.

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

apelido de [`InputCJSGTJPR`](#juscraper.courts.tjpr.schemas.InputCJSGTJPR)

#### \_\_init_\_(`*`, sleep_time=1.0, politica=None)

Cria o raspador do TJPR.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da primeira.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajuste dos perfis HTTP `"cjsg"` (home e busca) e
    `"ementa"` (ementa completa), como `{"cjsg": {"timeout": 120}}`.
* **Tipo de retorno:**
  None

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa o HTML das páginas de [`cjsg()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg), sem `incluir_corte_idh`.

* **Retorna:**
  Um HTML por página, que [`cjsg_parse()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg_parse) lê; com `retomada`, a
  : pasta, gravada sem as linhas da Corte IDH.
* **Levanta:**
  [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Com `incluir_corte_idh`: as páginas sempre trazem a Corte
      IDH; para mantê-la, passe a opção a [`cjsg_parse()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg_parse).
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjsg_parse(resultados_brutos, criterio=None, `*`, incluir_corte_idh=False)

Lê as páginas de [`cjsg_download()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg_download), completando as ementas truncadas.

* **Parâmetros:**
  * **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – HTMLs de [`cjsg_download()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg_download), ou a pasta de
    `retomada`, já com as ementas completas.
  * **criterio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo da busca, repassado ao portal ao buscar a ementa
    completa; só muda o destaque, que o texto descarta.
  * **incluir_corte_idh** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Mantém os precedentes da Corte IDH, como em
    [`cjsg()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg).
* **Retorna:**
  Uma linha por decisão, como em [`cjsg()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `incluir_corte_idh` que não é `bool`.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – HTML que não é página de resultados.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `incluir_corte_idh=True` com uma pasta de `retomada`
        coletada sem a Corte IDH.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Pesquisa jurisprudência do TJPR.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` busca todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjpr) de `InputCJSGTJPR`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

O portal mistura à tabela até 10 precedentes da Corte IDH por página.
Por padrão eles ficam de fora, e a página rende menos de 50 linhas: a
contagem do portal soma as duas fontes. Com `retomada`, cada página
gravada já traz as ementas completas (uma requisição por linha
truncada) e a Corte IDH só se `incluir_corte_idh` estava ligado; a
mesma pasta não serve às duas opções.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, ou `incluir_corte_idh` que não é `bool`.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – A primeira página baixada não permite fixar o total de
        páginas (`juscraper.utils.pagination.resolve_total_pages()`).
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Resposta que não é a página de resultados (a
        da intranet, uma página de erro), ou página dentro do total vazia
        ou repetida.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outras páginas baixadas.
        `resultado` traz as anteriores, com as ementas longas
        truncadas em “Leia mais..” (com `retomada`, completas), e a
        mensagem diz as que faltam. Na primeira requisição, sobe a
        exceção original.
* **Avisos:**
  * **\`\`EmentaPendenteWarning\`\`** – Decisões cuja ementa o portal ainda não
  * **liberou (“Conteúdo pendente de análise e liberação para consulta**
  * **pública.”), com a contagem; é comum (79 das 100 primeiras linhas de**
  * **\`\`cjsg** (‘“apostas online”’)\`\` em 30/11/2026)
  * **\`\`UserWarning\`\`, em \`\`juscraper.courts.tjpr.exceptions\`\`.**
* **Retorna:**
  Uma linha por decisão, sem `data_publicacao`, mais `fonte` e
  : `caso` com `incluir_corte_idh=True`; nas linhas da Corte IDH, `processo`,
    `orgao_julgador` e `relator` vêm vazios. `ementa` é `None`
    na decisão monocrática, que o portal publica sem ementa, e na que
    tem a ementa pendente.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpr = jus.scraper("tjpr")
>>> df = tjpr.cjsg("dano moral", paginas=1, incluir_corte_idh=True)
>>> corte_idh = df[df["fonte"] == "Corte IDH"]
```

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

### *pydantic model* juscraper.courts.tjpr.schemas.InputCJSGTJPR

Base: `SearchBase`, `DataJulgamentoMixin`, `DataPublicacaoMixin`, `RetomadaMixin`

Filtros de `TJPRScraper.cjsg()`.

#### *field* incluir_corte_idh *: StrictBool* *= False*

Mantém os precedentes da Corte IDH que o portal mistura à tabela; neles, os filtros de data não valem. Só no `cjsg`.

* **Constraints:**
  - **strict** = True

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
