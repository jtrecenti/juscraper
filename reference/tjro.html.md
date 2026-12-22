# TJRO: `TJROScraper`

Referência completa do raspador do TJRO. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJRO](../tribunais/tjro.html.md).

### *class* juscraper.courts.tjro.client.TJROScraper

Base: `CjsgComDiretorioScraper`[[`InputCJSGTJRO`](#juscraper.courts.tjro.schemas.InputCJSGTJRO)]

Raspador do Tribunal de Justiça de Rondônia (TJRO).

Usa o backend do JURIS, sobre Elasticsearch, em `juris-back.tjro.jus.br`.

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

apelido de [`InputCJSGTJRO`](#juscraper.courts.tjro.schemas.InputCJSGTJRO)

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca jurisprudência no TJRO.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based, de 10 decisões; `None` baixa todas. O
    portal entrega só os 10.000 primeiros resultados.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjro) de `InputCJSGTJRO`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Com `paginas=None` e `auto_chunk`, a busca com mais de 10.000
resultados é dividida por data de julgamento, a partir de 01/01/1990 sem
data inicial, com `UserWarning` na primeira divisão; a ordem por
relevância vale dentro de cada janela, e a soma pode diferir do total
inicial, porque o portal segue indexando. O dia que sozinho passa do
teto vem até o teto, também com aviso. Com `auto_chunk=False`, `None`
baixa as 1.000 primeiras páginas, com aviso.

* **Levanta:**
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O firewall serve a “Página Bloqueada” no
        lugar do JSON, sem nova tentativa. Ele também bloqueia por
        alguns minutos o IP que faz muitos pedidos seguidos; a mensagem
        diz o que fazer.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON (corpo vazio ou HTML)
        depois das tentativas do perfil `"cjsg"`, ou JSON que não é objeto.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página além da 1.000, antes da requisição.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, também na
        divisão por data; `.resultado` traz o que foi baixado, e a
        mensagem, o intervalo ou as páginas que faltam.
* **Retorna:**
  Uma linha por documento; `id_documento` é a chave dele no portal.
  : O portal indexa algumas decisões duas vezes, com conteúdo igual:
    as linhas só diferem em `id_documento`, e nenhuma é removida.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjro = jus.scraper("tjro")
>>> df = tjro.cjsg("dano moral", paginas=1,
...                data_julgamento_inicio="2024-01-01")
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

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjro.client.TJROScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjro.client.TJROScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjro.client.TJROScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjro.client.TJROScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjro.client.TJROScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjro.client.TJROScraper.cjsg).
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

### *pydantic model* juscraper.courts.tjro.schemas.InputCJSGTJRO

Base: `SearchBase`, `DataJulgamentoMixin`, `AutoChunkMixin`, `RetomadaMixin`

Filtros de `TJROScraper.cjsg()`.

#### BACKEND_DATE_FORMAT *: ClassVar[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= '%Y-%m-%d'*

#### *field* tipo *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list) | [None](https://docs.python.org/3/builtins/constants.html#None), SemItemVazio]* *= None*

Tipos de documento, em maiúsculas e com acento: `EMENTA` (sem valor), `ACÓRDÃO`, `DECISÃO`, `SENTENÇA` e `VOTO`. `ACORDAO` ou `ementa` devolvem zero resultados.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fb9f97220c0>
  - **json_schema_input_type** = PydanticUndefined

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ, com ou sem a máscara.

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome inteiro, como na coluna `relator`, como `ROBERTO GIL DE OLIVEIRA`; caixa não importa. O índice guarda os nomes medidos sem acento, como `JOSE TORRES FERREIRA`.

#### *field* orgao_julgador *: [int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

ID do órgão julgador.

#### *field* orgao_julgador_colegiado *: [int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

ID do órgão colegiado.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome inteiro e com acento, como na coluna `classe`, como `APELAÇÃO CÍVEL`; caixa não importa.

#### *field* instancia *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list) | [None](https://docs.python.org/3/builtins/constants.html#None), SemItemVazio]* *= None*

Como `[2]` ou `[1, 2]`. Com o `tipo` padrão, só de 2º grau, `[1]` devolve zero resultados sem `SENTENÇA`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fb9f97220c0>
  - **json_schema_input_type** = PydanticUndefined

#### *field* termo_exato *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Põe `pesquisa` entre aspas; termo que já traz aspas vai como veio.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
