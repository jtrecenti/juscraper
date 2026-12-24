# TRF1: `TRF1Scraper`

Referência completa do raspador do TRF1. Para uma visão geral, com exemplos e imagens do site, veja a [página do TRF1](../tribunais/trf1.html.md).

### *class* juscraper.courts.trf1.client.TRF1Scraper

Base: `PJeAPIScraper`

Raspador do TRF1: consulta pública do PJe (1º e 2º grau).

Só o `cposg` exige o extra `juscraper[tls]`.

Perfis HTTP ajustáveis com `politica=`: `"api"` (busca e detalhe,
timeout de leitura de 60 s) e `"documento"` (PDF das peças, timeout de
leitura de 120 s), sem nova tentativa em timeout ou erro de conexão.

#### TRIBUNAL_NAME *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'TRF1'*

logger `juscraper.<sigla>`, barra de progresso e mensagens.

* **Type:**
  Sigla do tribunal

#### APLICACAO_1G *: ClassVar[AplicacaoPJe]* *= AplicacaoPJe(tribunal='TRF1', api_url='https://pje1g-consultapublica.trf1.jus.br/consultapublica/api', origem_url=None, tls_navegador=False)*

Instalação consultada pelo `cpopg`.

#### APLICACAO_2G *: ClassVar[AplicacaoPJe]* *= AplicacaoPJe(tribunal='TRF1', api_url='https://pje2g-consultapublica.trf1.jus.br/consultapublica/api', origem_url=None, tls_navegador=True)*

Instalação consultada pelo `cposg`.

#### INPUT_CPOPG

apelido de [`InputCpopgTRF1`](#juscraper.courts.trf1.schemas.InputCpopgTRF1)

#### INPUT_CPOSG

apelido de [`InputCposgTRF1`](#juscraper.courts.trf1.schemas.InputCposgTRF1)

#### PADRAO_DA_CONSULTA *: ClassVar[Mapping[[str](https://docs.python.org/3/builtins/stdtypes.html#str), Padronizar]]* *= {'cpopg': <function padronizar_pje>, 'cposg': <function padronizar_pje>}*

Leva a saída do `cpopg` e do `cposg` ao formato comum de `jus.cpopg` e `jus.cposg`.

#### \_\_init_\_(`*`, download_path=None, sleep_time=1.0, \*\*kwargs)

Cria o raspador; `kwargs` seguem para `HTTPScraper` (`politica=`, por exemplo).

* **Parâmetros:**
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float))
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  None

#### cpopg(id_cnj, `*`, download_pecas=False, diretorio=None, \*\*kwargs)

Consulta processos de 1º grau na consulta pública do PJe.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ único ou lista, com ou sem máscara.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Baixa o PDF de cada documento do processo, logo
    depois dos dados; o PDF que já está em `diretorio` não é
    pedido de novo. Com `retomada`, o processo gravado cujo PDF
    não está mais em `diretorio` é pedido de novo, e só os PDFs
    que faltam são baixados se `diretorio` (ou
    `download_path`) for o da coleta: sem nenhum dos dois, cada
    raspador grava numa pasta temporária nova. A consulta refeita
    que falha ou não acha o processo mantém a linha gravada, com
    um `UserWarning`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Onde gravar as peças, em `<diretorio>/<cnj>/<id>.pdf`;
    omitido, usa `download_path` do construtor.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros de `InputCpopgTRF1`
    ([TRF1](../filtros.html.md#inputcpopgtrf1)) e de
    `InputCpopgTRF3` ([TRF3](../filtros.html.md#inputcpopgtrf3)).
* **Retorna:**
  Uma linha por CNJ, com `id_cnj`, `processo`, `classe`,
  : `assunto`, `data_distribuicao` (`date`),
    `data_hora_distribuicao` (`datetime`), `orgao_julgador`,
    `orgao_julgador_colegiado`, `jurisdicao`, `endereco_orgao`, `polo_ativo`,
    `polo_passivo`, `outros_interessados`, `movimentacoes`,
    `documentos` (nas duas, `data` em `date` e `data_hora`
    em `datetime`) e `motivo_falha`; com `download_pecas=True`,
    também `pecas` (caminhos gravados) e `pecas_falhas`
    (`{"id", "motivo_falha"}` das que faltam).
    `motivo_falha` é `None` quando a consulta respondeu, mesmo
    para o CNJ ausente ou em segredo de justiça (linha só com
    `id_cnj`). As falhas saem num `UserWarning` ao fim. O bloqueio
    anti-bot e o erro ao gravar uma peça encerram o lote, sem novos
    pedidos.
* **Levanta:**
  [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – A instalação exige TLS de navegador e o extra
      `juscraper[tls]` não está instalado.
* **Avisos:**
  **\`\`UserWarning\`\`** – `diretorio` sem `download_pecas=True`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf = jus.scraper("trf1")  # ou "trf3"
>>> df = trf.cpopg("0000000-00.0000.0.00.0000")
```

#### cpopg_download(id_cnj, \*\*kwargs)

Baixa os envelopes JSON de 1º grau de cada CNJ, sem parsear.

Aceita os argumentos de [`cpopg()`](#juscraper.courts.trf1.client.TRF1Scraper.cpopg), menos `download_pecas` e
`diretorio`, que levantam `TypeError`.

* **Retorna:**
  Lista alinhada à entrada, com um dicionário por processo (chaves
  : `busca`, `dados` e uma por recurso paginado) ou `None`
    para o CNJ ausente ou cuja consulta falhou; com `retomada`,
    a pasta.
* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [*Any*](https://docs.python.org/3/library/typing.html#typing.Any)] | None] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cpopg_parse(brutos, id_cnj_list=None)

Transforma a saída de [`cpopg_download()`](#juscraper.courts.trf1.client.TRF1Scraper.cpopg_download) num DataFrame, uma linha por CNJ.

* **Parâmetros:**
  * **brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*dict*](https://docs.python.org/3/builtins/stdtypes.html#dict) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]*  *|* *None* *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cpopg_download()`](#juscraper.courts.trf1.client.TRF1Scraper.cpopg_download) ou a pasta de
    `retomada`.
  * **id_cnj_list** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* *None*) – CNJs na mesma ordem de `brutos`; dispensado com a pasta.
* **Retorna:**
  As colunas de [`cpopg()`](#juscraper.courts.trf1.client.TRF1Scraper.cpopg); `motivo_falha` só com a pasta, porque
  : um `None` da lista pode ser processo ausente ou consulta que falhou.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Item que não é dicionário nem `None`, ou lista sem `id_cnj_list`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `brutos` e `id_cnj_list` de tamanhos diferentes.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cposg(id_cnj, `*`, download_pecas=False, diretorio=None, \*\*kwargs)

Consulta processos de 2º grau na consulta pública do PJe.

O CNJ do recurso costuma ser o do processo de origem. Se a busca
devolver mais de um processo com o número, só o primeiro é consultado,
com aviso no logger `juscraper.<sigla>`.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ único ou lista, com ou sem máscara.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Como em [`cpopg()`](#juscraper.courts.trf1.client.TRF1Scraper.cpopg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Como em [`cpopg()`](#juscraper.courts.trf1.client.TRF1Scraper.cpopg).
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros de `InputCposgTRF1`
    ([TRF1](../filtros.html.md#inputcposgtrf1)) e de
    `InputCposgTRF3` ([TRF3](../filtros.html.md#inputcposgtrf3)).
* **Retorna:**
  As colunas de [`cpopg()`](#juscraper.courts.trf1.client.TRF1Scraper.cpopg), com a turma em
  : `orgao_julgador_colegiado` e o gabinete do relator em
    `orgao_julgador`. O CNJ sem recurso no 2º grau sai
    como linha só com `id_cnj`, com `motivo_falha` `None`.
* **Levanta:**
  [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – A instalação exige TLS de navegador e o extra
      `juscraper[tls]` não está instalado.
* **Avisos:**
  **\`\`UserWarning\`\`** – `diretorio` sem `download_pecas=True`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf = jus.scraper("trf1")  # ou "trf3"
>>> df = trf.cposg("0000000-00.0000.0.00.0000")
```

#### cposg_download(id_cnj, \*\*kwargs)

Baixa os envelopes JSON de 2º grau de cada CNJ, sem parsear.

Como [`cpopg_download()`](#juscraper.courts.trf1.client.TRF1Scraper.cpopg_download), com os argumentos de [`cposg()`](#juscraper.courts.trf1.client.TRF1Scraper.cposg).

* **Retorna:**
  Lista alinhada à entrada, com o dicionário de envelopes JSON de
  : cada processo ou `None`; com `retomada`, a pasta.
* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [*Any*](https://docs.python.org/3/library/typing.html#typing.Any)] | None] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cposg_parse(brutos, id_cnj_list=None)

Transforma a saída de [`cposg_download()`](#juscraper.courts.trf1.client.TRF1Scraper.cposg_download) num DataFrame, como [`cpopg_parse()`](#juscraper.courts.trf1.client.TRF1Scraper.cpopg_parse).

* **Parâmetros:**
  * **brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*dict*](https://docs.python.org/3/builtins/stdtypes.html#dict) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]*  *|* *None* *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cposg_download()`](#juscraper.courts.trf1.client.TRF1Scraper.cposg_download) ou a pasta de
    `retomada`.
  * **id_cnj_list** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* *None*) – CNJs na mesma ordem de `brutos`; dispensado com a pasta.
* **Retorna:**
  As colunas de [`cposg()`](#juscraper.courts.trf1.client.TRF1Scraper.cposg); `motivo_falha` só com a pasta.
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
>>> tse = jus.scraper("tse")
>>> tse.set_download_path("dados/tse")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.trf1.schemas.InputCpopgTRF1

Base: `CnjInputPJe`

Filtros de `TRF1Scraper.cpopg()`.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None

### *pydantic model* juscraper.courts.trf1.schemas.InputCposgTRF1

Base: `CnjInputPJe`

Filtros de `TRF1Scraper.cposg()`.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
