# TRF5: `TRF5Scraper`

Referência completa do raspador do TRF5. Para uma visão geral, com exemplos e imagens do site, veja a [página do TRF5](../tribunais/trf5.html.md).

### *class* juscraper.courts.trf5.client.TRF5Scraper

Base: `TRFConsultaScraper`

Raspador do TRF5: consulta pública do PJe (1º grau).

#### BASE_URL *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'https://pje1g.trf5.jus.br/pjeconsulta/'*

Raiz da instalação, `https://.../consultapublica/` (com a barra final).

#### TRIBUNAL_NAME *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'TRF5'*

log, barra de progresso e mensagens.

* **Type:**
  Sigla (`"TRF5"`)

#### CLASSE_FIELD_NAME *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'classeJudicial'*

Campo de classe do formulário (o autocomplete `classeJudicial`).

#### INPUT_CPOPG

apelido de [`InputCpopgTRF`](tjpe.html.md#juscraper.courts._trf.schemas.InputCpopgTRF)

#### PADRAO_DA_CONSULTA *: ClassVar[Mapping[[str](https://docs.python.org/3/builtins/stdtypes.html#str), Padronizar]]* *= {'cpopg': <function padronizar_pje>}*

Leva a saída do `cpopg` ao formato comum de `jus.cpopg` (`juscraper.utils.consulta_padrao`).

#### \_\_init_\_(`*`, download_path=None, sleep_time=1.0, max_renovacoes_falhas_seguidas=2, \*\*kwargs)

Configura a sessão da consulta pública.

* **Parâmetros:**
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta das peças do [`cpopg()`](#juscraper.courts.trf5.client.TRF5Scraper.cpopg) quando `diretorio`
    é omitido; com `None`, uma pasta temporária é criada no primeiro uso.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Intervalo mínimo, em segundos, entre o fim de um
    pedido e o começo do seguinte.
  * **max_renovacoes_falhas_seguidas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* *None*) – Renovações seguidas da sessão que
    voltam expiradas e encerram o lote; os CNJs restantes saem
    `resposta_inesperada`. `None` não encerra.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – `politica=`, repassado a
    `HTTPScraper`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `max_renovacoes_falhas_seguidas` não é `int` nem `None`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `max_renovacoes_falhas_seguidas` menor que 1.
* **Tipo de retorno:**
  None

#### cpopg(id_cnj, `*`, download_pecas=False, diretorio=None, \*\*kwargs)

Consulta processos de 1º grau na consulta pública do PJe.

As peças são baixadas na mesma chamada porque o token `ca` de cada
uma só vale na sessão que abriu o detalhe.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ único ou lista, com ou sem máscara.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Baixa as peças (o HTML do visualizador do PJe) logo
    depois do detalhe; a peça que já está em `diretorio` não é
    pedida de novo. Com `retomada`, o processo gravado cuja peça
    não está mais em `diretorio` é pedido de novo, e só as
    peças que faltam são baixadas se `diretorio` (ou
    `download_path`) for o da coleta: sem nenhum dos dois, cada
    raspador grava numa pasta temporária nova. A consulta refeita
    que falha ou não acha o processo mantém a linha gravada, com
    um `UserWarning`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Onde gravar as peças, em `<diretorio>/<cnj>/<id>.html`;
    omitido, usa `download_path` do construtor.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcpopgtrf) de `InputCpopgTRF`.
* **Retorna:**
  Uma linha por CNJ, com `id_cnj`, `processo`, `classe`,
  : `assunto`, `data_distribuicao` (`date`), `orgao_julgador`,
    `jurisdicao`, `endereco_orgao`, `polo_ativo`,
    `polo_passivo`, `movimentacoes`, `documentos` (nas duas,
    `data` em `date` e `data_hora` em `datetime`) e
    `motivo_falha`; com `download_pecas=True`, também `pecas`
    (caminhos gravados) e `pecas_falhas` (`{"id", "motivo_falha"}`
    das que faltam). `motivo_falha` é `None` quando a consulta
    respondeu, mesmo para processo ausente ou sob sigilo (linha só
    com `id_cnj`). As falhas saem num `UserWarning` ao fim. O
    bloqueio anti-bot, o erro ao gravar uma peça e
    `max_renovacoes_falhas_seguidas` sessões renovadas que voltam
    expiradas encerram o lote, sem novos pedidos.
* **Avisos:**
  **\`\`UserWarning\`\`** – `diretorio` sem `download_pecas=True`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf5 = jus.scraper("trf5")
>>> df = trf5.cpopg("0000000-00.0000.0.00.0000")
```

#### cpopg_download(id_cnj, \*\*kwargs)

Baixa o HTML do detalhe de cada `id_cnj`, sem as peças.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ único ou lista, com ou sem máscara.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Como em [`cpopg()`](#juscraper.courts.trf5.client.TRF5Scraper.cpopg).
* **Retorna:**
  Lista na ordem da entrada, com o HTML do detalhe de cada CNJ ou
  : `None` (processo ausente, sob sigilo ou consulta que falhou);
    com `retomada`, a pasta, que [`cpopg_parse()`](#juscraper.courts.trf5.client.TRF5Scraper.cpopg_parse) lê.
* **Levanta:**
  [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `download_pecas=True` ou `diretorio`, que só valem no [`cpopg()`](#juscraper.courts.trf5.client.TRF5Scraper.cpopg).
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | None] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cpopg_parse(htmls, id_cnj_list=None)

Transforma a saída de [`cpopg_download()`](#juscraper.courts.trf5.client.TRF5Scraper.cpopg_download) num DataFrame, uma linha por CNJ.

O HTML que não é o detalhe do processo (a página “Acesso negado!”, o
desafio do WAF) vira linha só com `id_cnj`, com `UserWarning`.

* **Parâmetros:**
  * **htmls** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None* *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cpopg_download()`](#juscraper.courts.trf5.client.TRF5Scraper.cpopg_download) ou a pasta de `retomada`.
  * **id_cnj_list** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* *None*) – CNJs na mesma ordem de `htmls`; dispensado com a pasta.
* **Retorna:**
  As colunas de [`cpopg()`](#juscraper.courts.trf5.client.TRF5Scraper.cpopg); `motivo_falha` só com a pasta, porque
  : um `None` da lista pode ser processo ausente ou consulta que falhou.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Lista sem `id_cnj_list`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `htmls` e `id_cnj_list` de tamanhos diferentes.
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

### *pydantic model* juscraper.courts._trf.schemas.InputCpopgTRF

Base: `CnjInputBase`, `DownloadPecasMixin`, `RetomadaMixin`

Filtros de `TRF5Scraper.cpopg()` e `TJPEScraper.cpopg()`.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
