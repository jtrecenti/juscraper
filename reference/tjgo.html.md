# TJGO: `TJGOScraper`

Referência completa do raspador do TJGO. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJGO](../tribunais/tjgo.html.md).

### *class* juscraper.courts.tjgo.client.TJGOScraper

Base: `TokenNoNavegadorMixin`, `CjsgScraper`[[`InputCJSGTJGO`](#juscraper.courts.tjgo.schemas.InputCJSGTJGO)]

Raspador do Tribunal de Justiça de Goiás.

Cobre a busca de jurisprudência do Projudi ([`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg)), que confere o
token do Cloudflare Turnstile a cada termo buscado. O raspador abre o
Chrome da máquina (ou o Chromium, ou o Edge) só para gerar os tokens, e o
deixa aberto até [`close()`](#juscraper.courts.tjgo.client.TJGOScraper.close) (ou a saída de `with jus.scraper("tjgo") as tjgo:`).

* **Parâmetros:**
  * **sleep_time** – Pausa, em segundos, antes de cada página depois da
    primeira. Default 1.
  * **politica** – Ajustes do perfil HTTP `cjsg`, por campo de
    `RequestPolicy`.
  * **navegador** – Executável do Chrome, Chromium ou Edge que o [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg)
    abre; `None` procura um instalado.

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

apelido de [`InputCJSGTJGO`](#juscraper.courts.tjgo.schemas.InputCJSGTJGO)

#### \_\_init_\_(`*`, sleep_time=1.0, politica=None, navegador=None)

Cria o raspador; os argumentos estão na docstring da classe.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float))
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*)
  * **navegador** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
* **Tipo de retorno:**
  None

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca jurisprudência no TJGO (Projudi).

A busca exige um token do Cloudflare Turnstile a cada termo; as
páginas seguintes do mesmo termo vêm sem token. O raspador abre o
Chrome da máquina numa janela com perfil temporário, só para gerar
os tokens; a janela fica aberta para as chamadas seguintes e fecha
com [`close()`](#juscraper.courts.tjgo.client.TJGOScraper.close), na saída do `with` ou no fim do processo. As
páginas vêm por pedidos HTTP comuns. Precisa do extra `juscraper[navegador]` e de um computador
com tela: não roda no Google Colab nem em CI. Se o Turnstile mostrar
a caixa “Confirme que é humano” na janela, a coleta para.

O formulário filtra só pela data de publicação (`data_publicacao_*`);
a data que a página mostra é a do julgamento.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre; aspas duplas buscam a frase exata.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjgo) de `InputCJSGTJGO`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, inclusive `data_julgamento_*`.
  * **ValidationError** – Filtro inválido, inclusive código que os seletores
        do formulário não oferecem para `id_instancia`, `id_area` e
        `id_serventia_subtipo`, ou combinação deles que o formulário não monta.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – Sem o Playwright (extra `juscraper[navegador]`).
  * **TokenDoCaptchaError** – O Chrome não deu o token (pediu o clique de
        uma pessoa, a janela foi fechada, ou não há navegador
        instalado); fica em `juscraper.core.token_no_navegador`.
  * **TurnstileRecusadoError** – O Projudi recusou o token em todas as
        tentativas de uma página; fica em `juscraper.courts.tjgo.download`.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – A página 1 traz resultados sem o total, uma
        resposta não é a página da busca, ou uma página dentro do total
        vem sem resultados ou repete outra. Com outra página pedida já
        baixada, vem dentro do `ColetaParcialError`. Com o aviso do
        portal no lugar da busca, sai a subclasse `BuscaRecusadaError`.
* **Retorna:**
  Uma linha por decisão. `texto` traz o conteúdo do documento
  : (`ementa` não é preenchida); `data_julgamento` vem do
    “Julgado em” da página; `id_arquivo` é o do inteiro teor.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjgo = jus.scraper("tjgo")
>>> df = tjgo.cjsg("dano moral", paginas=1,
...                data_publicacao_inicio="2024-01-01")
```

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### close()

Fecha o Chrome que o raspador abriu para os tokens; a chamada seguinte abre outro.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjgo = jus.scraper("tjgo")
>>> df = tjgo.cjsg("dano moral", paginas=1)
>>> tjgo.close()
```

Ou, com o mesmo efeito na saída do bloco:

```pycon
>>> with jus.scraper("tjgo") as tjgo:
...     df = tjgo.cjsg("dano moral", paginas=1)
```

* **Tipo de retorno:**
  None

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjgo.schemas.InputCJSGTJGO

Base: `SearchBase`, `DataPublicacaoMixin`, `RetomadaMixin`

Filtros de `TJGOScraper.cjsg()`.

#### *field* id_instancia *: Annotated[Literal['0', '15', '151'], \_CODIGO]* *= '0'*

Opção do seletor “Instância”: `0` todas, `15` Tribunal, `151` Turma de Uniformização e Turmas Recursais. O 1º grau não está no seletor.

* **Constraints:**
  - **func** = <function \_id_como_texto at 0x7f5539bd49a0>
  - **json_schema_input_type** = int | str

#### *field* id_area *: Annotated[Literal['0', '1', '2'], \_CODIGO]* *= '0'*

`0` todas, `1` cível, `2` criminal. Com `id_instancia=151`, só `0`, como no formulário.

* **Constraints:**
  - **func** = <function \_id_como_texto at 0x7f5539bd49a0>
  - **json_schema_input_type** = int | str

#### *field* id_serventia_subtipo *: Annotated[[str](https://docs.python.org/3/builtins/stdtypes.html#str), \_CODIGO]* *= '0'*

Código do seletor “Órgão” (`14` Câmaras Cíveis, `20` Câmaras Criminais, `66` Turmas Recursais); `0`, todos. Só os que o formulário oferece para a instância e a área. O `6` (Turma Recursal Cível e Criminal), que o formulário oferece, voltou vazio com `id_instancia` `0` e `151` (23/12/2026).

* **Constraints:**
  - **func** = <function \_id_como_texto at 0x7f5539bd49a0>
  - **json_schema_input_type** = int | str

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ do processo.

#### *field* tamanho_pagina *: TamanhoPagina* *= 10*

Itens por página (`qtdeItensPagina`).

* **Constraints:**
  - **gt** = 0
  - **func** = <function \_reject_bool at 0x7f5539bd4b80>
  - **json_schema_input_type** = PydanticUndefined

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
