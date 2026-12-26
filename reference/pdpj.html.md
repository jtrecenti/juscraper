# PDPJ: `PdpjScraper`

Referência completa do raspador do PDPJ. Para uma visão geral, com exemplos e imagens do site, veja a [página do PDPJ](../tribunais/pdpj.html.md).

### *class* juscraper.aggregators.pdpj.client.PdpjScraper

Base: `PdpjSsoMixin`, `HTTPScraper`

Raspador para a API DATALAKE - Processos do PDPJ.

A API consome JWT do SSO PJe (mesmo provedor do JusBR), então o uso
típico é: obter o token via portal do PDPJ logado, chamar
[`auth()`](#juscraper.aggregators.pdpj.client.PdpjScraper.auth) e usar os endpoints de consulta/download.

Os métodos por processo ([`cpopg()`](#juscraper.aggregators.pdpj.client.PdpjScraper.cpopg), [`documentos()`](#juscraper.aggregators.pdpj.client.PdpjScraper.documentos),
[`movimentos()`](#juscraper.aggregators.pdpj.client.PdpjScraper.movimentos), [`partes()`](#juscraper.aggregators.pdpj.client.PdpjScraper.partes) e [`existe()`](#juscraper.aggregators.pdpj.client.PdpjScraper.existe) com lista) e
[`download_documents()`](#juscraper.aggregators.pdpj.client.PdpjScraper.download_documents) devolvem uma linha de falha quando a requisição
de um item falha, com o motivo na coluna `motivo_falha` (vocabulário em
`juscraper.core.failures`) e um `UserWarning` agregado ao fim.

Nos métodos por processo, o processo ausente do data lake sai com o motivo
`nao_encontrado`, e no [`existe()`](#juscraper.aggregators.pdpj.client.PdpjScraper.existe), com `existe=False`. A API diz
isso de duas formas: 404 no endpoint do processo (no [`existe()`](#juscraper.aggregators.pdpj.client.PdpjScraper.existe), só o
404 com “Processo informado não existe”), ou 500 no endpoint com 404 na [`pesquisa()`](#juscraper.aggregators.pdpj.client.PdpjScraper.pesquisa) por
`numeroProcesso`. No primeiro 500 de um processo, o raspador faz essa
pesquisa, numa tentativa só: com 404, para de retentar; com qualquer outra
resposta, segue as tentativas do perfil. Assim o processo ausente custa
duas requisições, e não as seis tentativas do perfil. O 401
e a falha do SSO ao renovar o token (`ErroSsoPdpj`) interrompem a
coleta. Métodos sem linha por item ([`existe()`](#juscraper.aggregators.pdpj.client.PdpjScraper.existe) com `str`, fora o
processo ausente, [`contar()`](#juscraper.aggregators.pdpj.client.PdpjScraper.contar) e [`pesquisa()`](#juscraper.aggregators.pdpj.client.PdpjScraper.pesquisa)) levantam o erro (na [`pesquisa()`](#juscraper.aggregators.pdpj.client.PdpjScraper.pesquisa),
depois de página pedida já lida, no `__cause__` de um `ColetaParcialError`).

As requisições usam os perfis `"listagem"` e `"documento"` de
`RequestPolicy`, ajustáveis no construtor com
`politica=`.

#### INPUT_AUTH

apelido de [`InputAuthPdpj`](#juscraper.aggregators.pdpj.schemas.InputAuthPdpj)

#### INPUT_AUTH_GOVBR

apelido de [`InputAuthGovbrPdpj`](#juscraper.aggregators.pdpj.schemas.InputAuthGovbrPdpj)

#### INPUT_CPOPG

apelido de [`InputCnjPdpj`](#juscraper.aggregators.pdpj.schemas.InputCnjPdpj)

#### INPUT_DOCUMENTOS

apelido de [`InputCnjPdpj`](#juscraper.aggregators.pdpj.schemas.InputCnjPdpj)

#### INPUT_MOVIMENTOS

apelido de [`InputCnjPdpj`](#juscraper.aggregators.pdpj.schemas.InputCnjPdpj)

#### INPUT_PARTES

apelido de [`InputCnjPdpj`](#juscraper.aggregators.pdpj.schemas.InputCnjPdpj)

#### INPUT_EXISTE

apelido de [`InputCnjPdpj`](#juscraper.aggregators.pdpj.schemas.InputCnjPdpj)

#### INPUT_PESQUISA

apelido de [`InputPesquisaPdpj`](#juscraper.aggregators.pdpj.schemas.InputPesquisaPdpj)

#### INPUT_CONTAR

apelido de [`InputContarPdpj`](#juscraper.aggregators.pdpj.schemas.InputContarPdpj)

#### INPUT_DOWNLOAD_DOCUMENTS

apelido de [`InputDownloadDocumentsPdpj`](#juscraper.aggregators.pdpj.schemas.InputDownloadDocumentsPdpj)

#### \_\_init_\_(`*`, sleep_time=0.5, token=None, politica=None)

Cria o raspador; `token` passa por [`auth()`](#juscraper.aggregators.pdpj.client.PdpjScraper.auth).

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Intervalo minimo, em segundos, entre os pedidos de um
    item (pagina da pesquisa, processo, documento) e os do seguinte.
  * **token** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – JWT do SSO da PDPJ, validado por [`auth()`](#juscraper.aggregators.pdpj.client.PdpjScraper.auth). `None`
    carrega a credencial de `PDPJ_JWT` ou do cache de
    [`auth_govbr()`](#juscraper.aggregators.pdpj.client.PdpjScraper.auth_govbr); `""` e sem nenhuma exigem [`auth()`](#juscraper.aggregators.pdpj.client.PdpjScraper.auth)
    antes das consultas.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis `"listagem"` e
    `"documento"`, como `{"documento": {"timeout": 20}}`. O
    que nao for passado fica como o raspador declara.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `politica` cita perfil ou campo desconhecido
      ou traz valor inválido (`max_retries` que não é inteiro >= 1,
      `base_backoff`, `max_backoff` ou `max_retry_after` que
      não é número positivo e finito, `expect_json` que não é
      `bool`, `timeout` que não é `None`, número positivo e
      finito nem o par `(conexão, leitura)`), ou quando `token`
      é inválido ou está expirado.
* **Tipo de retorno:**
  None

#### auth(token)

Define o JWT usado em todas as chamadas autenticadas.

O token passa por `juscraper.core.auth.validar_jwt()`, que, sem
conferir a assinatura, recusa token malformado ou vencido antes do
primeiro uso. O conteúdo do JWT não é logado.

* **Parâmetros:**
  **token** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – JWT da PDPJ, sem o prefixo `Bearer`, como o que
  `auth_govbr()` obtém, o copiado do devtools do PDPJ logado ou o
  de um fluxo OAuth próprio.
* **Retorna:**
  Sempre `True`; token recusado levanta `ValueError`.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando o token e malformado ou já expirou. O token e o
      header anteriores ficam como estavam.
* **Tipo de retorno:**
  [bool](https://docs.python.org/3/builtins/functions.html#bool)

### Exemplo

```pycon
>>> import juscraper as jus
>>> pdpj = jus.scraper("pdpj")
>>> pdpj.auth("eyJhbGciOi...")
```

#### existe(id_cnj, `*`, retomada=None)

Checa presenca de processo(s) no Data Lake.

O processo ausente dá `False`: a API responde 404 com “Processo
informado não existe no ambiente consultado.”, ou 500 com 404 na
[`pesquisa()`](#juscraper.aggregators.pdpj.client.PdpjScraper.pesquisa) pelo número (ver a classe). Qualquer outro 404 é falha.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ único (`str`) ou coleção deles.
    O número solto inválido levanta `ValidationError`; o item
    inválido da coleção sai `entrada_invalida`, sem pedido.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável (só com lista): repetir a chamada
    consulta só os processos que faltam ou que falharam por motivo
    passageiro. Ver `docs/api-conventions.md` > “Coleta retomável”.
* **Retorna:**
  `bool` quando `id_cnj` e `str`; `pd.DataFrame` com
  : colunas `processo`, `existe` e `motivo_falha` quando e
    `list`. Na lista, o processo cuja consulta falhou sai com
    `existe=None` e o motivo.
* **Levanta:**
  * **ValidationError** – Quando `id_cnj` é um número solto inválido; nada é pedido.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – No 401, e com `str` em qualquer erro HTTP que não diga que o processo não existe.
  * **ErroSsoPdpj** – Quando o SSO do PJe recusa ou não consegue renovar o
        token; na lista, com as falhas anteriores numa nota do erro. Com `retomada`, o SSO fora do ar
        (`SsoPdpjIndisponivelError`) depois de um processo gravado sai
        como `ColetaParcialError`, com a pasta em `.resultado`.
  * [**RetryExhaustedError**](excecoes.html.md#juscraper.core.exceptions.RetryExhaustedError) – Com `str`, quando a consulta falha.
  * [**requests.Timeout**](https://requests.readthedocs.io/en/latest/api/#requests.Timeout) – Com `str`, quando a consulta falha.
  * [**requests.ConnectionError**](https://requests.readthedocs.io/en/latest/api/#requests.ConnectionError) – Com `str`, quando a consulta falha.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Com `str`, quando a consulta falha ou a resposta não traz `true`/`false`.
* **Tipo de retorno:**
  [bool](https://docs.python.org/3/builtins/functions.html#bool) | [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> pdpj = jus.scraper("pdpj")
>>> pdpj.auth_govbr()
>>> pdpj.existe("0000000-00.0000.0.00.0000")
```

#### SEE ALSO
`InputCnjPdpj` – schema pydantic.

#### cpopg(id_cnj, `*`, retomada=None)

Recupera os detalhes de processo(s) via API `/processos/{n}`.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles.
    O número solto inválido levanta `ValidationError`; o item
    inválido da coleção sai `entrada_invalida`, sem pedido.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável (só com lista): repetir a chamada
    consulta só os processos que faltam ou que falharam por motivo
    passageiro. Ver `docs/api-conventions.md` > “Coleta retomável”.
* **Retorna:**
  DataFrame com uma linha por tramitação do processo. Colunas
  : principais: `processo` (CNJ pesquisado, no formato CNJ),
    `numero_processo` (formatado pela API), `sigla_tribunal`,
    `segmento_justica`, `data_atualizacao` (`date`),
    `data_hora_atualizacao` (`datetime`, com a hora como a API a
    grava, sem fuso), `detalhes` (dict com a resposta completa) e
    `motivo_falha`. A API que
    responde lista vazia gera uma linha com
    `status_consulta="Nao encontrado"` e o motivo
    `nao_encontrado`; a consulta que falha gera
    uma linha com `status_consulta` igual a
    `juscraper.core.failures.STATUS_CONSULTA_FALHA` e o motivo.
    O processo ausente do data lake (ver a classe) sai nessa linha,
    com o motivo `nao_encontrado`. A lista vazia de CNJs devolve
    DataFrame vazio com as colunas da linha encontrada.
* **Levanta:**
  * **ValidationError** – Quando `id_cnj` é um número solto inválido; nada é pedido.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – No 401 (token ausente, expirado ou inválido),
        com as falhas anteriores numa nota do erro.
  * **ErroSsoPdpj** – Quando o SSO do PJe recusa ou não consegue renovar o
        token no meio do lote. Propaga como o 401, com as falhas
        anteriores numa nota do erro. Com `retomada`, o SSO fora do ar
        (`SsoPdpjIndisponivelError`) depois de um processo gravado sai
        como `ColetaParcialError`, com a pasta em `.resultado`.
* **Avisos:**
  **\`\`UserWarning\`\`** – Quando pelo menos uma consulta falhou.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> pdpj = jus.scraper("pdpj")
>>> pdpj.auth_govbr()
>>> df = pdpj.cpopg(["0000000-00.0000.0.00.0000"])
```

#### SEE ALSO
`InputCnjPdpj` – schema pydantic.

#### documentos(id_cnj, `*`, retomada=None)

Lista documentos do(s) processo(s) (sem baixar conteúdo).

O processo cuja consulta falha sai numa linha só, com `processo` e
`motivo_falha` preenchidos e as demais colunas vazias. O processo
ausente do data lake sai assim, com `nao_encontrado`, e não como lista
sem documentos. O 401 interrompe; ver [`cpopg()`](#juscraper.aggregators.pdpj.client.PdpjScraper.cpopg).

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, com ou sem formatação.
    O número solto inválido levanta `ValidationError`; o item
    inválido da coleção sai `entrada_invalida`, sem pedido.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável (só com lista): repetir a chamada
    consulta só os processos que faltam ou que falharam por motivo
    passageiro. Ver `docs/api-conventions.md` > “Coleta retomável”.
* **Retorna:**
  Uma linha por documento, com `processo` (CNJ pesquisado),
  : `numero_processo`, os metadados do documento (a juntada em
    `data_juntada`, `date`, e em `data_hora_juntada`,
    `datetime`) e `_raw`, com o item completo da resposta. Sem documento, sai vazio com as
    mesmas colunas.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> pdpj = jus.scraper("pdpj")
>>> pdpj.auth_govbr()
>>> docs = pdpj.documentos("0000000-00.0000.0.00.0000")
```

#### movimentos(id_cnj, `*`, retomada=None)

Lista movimentos do(s) processo(s).

Falha por processo como em [`documentos()`](#juscraper.aggregators.pdpj.client.PdpjScraper.documentos).

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, com ou sem formatação.
    O número solto inválido levanta `ValidationError`; o item
    inválido da coleção sai `entrada_invalida`, sem pedido.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável (só com lista): repetir a chamada
    consulta só os processos que faltam ou que falharam por motivo
    passageiro. Ver `docs/api-conventions.md` > “Coleta retomável”.
* **Retorna:**
  Uma linha por movimento, com `processo` (CNJ pesquisado),
  : `numero_processo`, `sequencia`, `data` (`date`),
    `data_hora` (`datetime`), `descricao`, o tipo do movimento e `_raw`, com o item
    completo da resposta. Sem movimento, sai vazio com as mesmas
    colunas.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> pdpj = jus.scraper("pdpj")
>>> pdpj.auth_govbr()
>>> movs = pdpj.movimentos("0000000-00.0000.0.00.0000")
```

#### partes(id_cnj, `*`, retomada=None)

Lista partes do(s) processo(s).

Falha por processo como em [`documentos()`](#juscraper.aggregators.pdpj.client.PdpjScraper.documentos).

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, com ou sem formatação.
    O número solto inválido levanta `ValidationError`; o item
    inválido da coleção sai `entrada_invalida`, sem pedido.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável (só com lista): repetir a chamada
    consulta só os processos que faltam ou que falharam por motivo
    passageiro. Ver `docs/api-conventions.md` > “Coleta retomável”.
* **Retorna:**
  Uma linha por parte, com `processo` (CNJ pesquisado),
  : `numero_processo`, `polo`, `tipo_parte`, `nome`, o
    documento principal da parte e `_raw`, com o item completo da
    resposta. Sem parte, sai vazio com as mesmas colunas.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> pdpj = jus.scraper("pdpj")
>>> pdpj.auth_govbr()
>>> partes = pdpj.partes("0000000-00.0000.0.00.0000")
```

#### pesquisa(paginas=None, \*\*kwargs)

Busca profunda em `GET /api/v1/processos` (com paginação).

* **Parâmetros:**
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Intervalo 1-based. Aceita `int` (`3` -> primeiras
    3 páginas), `list`, `range` ou `None` (todas).
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputpesquisapdpj) de
    `InputPesquisaPdpj`. `None` omite o filtro. Os exemplos de
    valores seguem a especificação pública do PDPJ (Swagger v1.7.36), e o
    cliente não confere se o valor está nela.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

O PDPJ ignora `itens_por_pagina`. Um pedido de 5 itens trouxe 100.
A API só declara `maxElementsSize` na resposta. Como o cursor
`searchAfter` depende da última linha, a biblioteca preserva a página
inteira. Para limitar a coleta, use `paginas`.

Com `retomada`, cada página fica salva com o cursor da próxima.
Repita a chamada com os mesmos parâmetros e pasta para continuar.
Uma busca concluída não gera novos pedidos. Tanto o retorno quanto
`ColetaParcialError.resultado` incluem a pasta inteira.

* **Retorna:**
  Uma linha por processo, com o número em `processo`, no formato
  : CNJ, as datas da API em `data_*`
    (`date`) e em `data_hora_*` (`datetime`) e `_raw`
    guardando o item completo da resposta. O 404 com “Não foram encontrados registros”
    encerra a busca. Sem resultados, o DataFrame mantém as colunas.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido ou tipo inválido de `paginas`.
  * **ValidationError** – Filtro inválido, página abaixo de 1, seleção vazia ou `range` descendente.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha recuperável após obter linhas ou gravar uma página,
        mesmo em sessão anterior ou em página intermediária. Consulte `resultado`,
        `falhas` (um item `(None, None, exc)`) e `__cause__` para a causa,
        inclusive `SsoPdpjIndisponivelError`. A mensagem indica onde retomar.
        Sem dados prévios, o erro original sobe diretamente, assim como o 401
        e a recusa de renovação do token em qualquer página.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – Erro HTTP, salvo o 404 com a mensagem de ausência.
  * [**RetryExhaustedError**](excecoes.html.md#juscraper.core.exceptions.RetryExhaustedError) – Quando a requisição falha depois das tentativas.
  * [**requests.Timeout**](https://requests.readthedocs.io/en/latest/api/#requests.Timeout) – Quando a requisição estoura o prazo.
  * [**requests.ConnectionError**](https://requests.readthedocs.io/en/latest/api/#requests.ConnectionError) – Quando a conexão falha.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Quando uma página vem sem JSON válido.
  * **ErroSsoPdpj** – Quando o SSO recusa ou não renova o token.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Quando uma página devolve o mesmo cursor
        `searchAfter` que recebeu: o cursor não avançou.
        Herda de `ValueError`; depois de linhas lidas, vem no `ColetaParcialError`.
* **Parâmetros:**
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> pdpj = jus.scraper("pdpj")
>>> pdpj.auth_govbr()
>>> df = pdpj.pesquisa(paginas=1, numero_processo="0000000-00.0000.0.00.0000")
```

#### contar(\*\*kwargs)

Total de processos que casam com os filtros (`/processos:contar`).

* **Parâmetros:**
  **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcontarpdpj) de
  `InputContarPdpj`. `None` omite o filtro. Os exemplos de
  valores seguem a especificação pública do PDPJ, e o cliente não
  confere se o valor está nela. Ao contrário de [`pesquisa()`](#juscraper.aggregators.pdpj.client.PdpjScraper.pesquisa), a contagem
  não aceita paginação, ordenação, `fase`, `situacao_atual` nem
  `tipo_operacao`.
* **Retorna:**
  Total informado pela API.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado.
  * **ValidationError** – Quando um filtro é inválido.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – Quando a requisição falha.
  * [**RetryExhaustedError**](excecoes.html.md#juscraper.core.exceptions.RetryExhaustedError) – Quando a requisição falha.
  * [**requests.Timeout**](https://requests.readthedocs.io/en/latest/api/#requests.Timeout) – Quando a requisição falha.
  * [**requests.ConnectionError**](https://requests.readthedocs.io/en/latest/api/#requests.ConnectionError) – Quando a requisição falha.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Quando a resposta não traz um inteiro.
* **Tipo de retorno:**
  [int](https://docs.python.org/3/builtins/functions.html#int)

### Exemplo

```pycon
>>> import juscraper as jus
>>> pdpj = jus.scraper("pdpj")
>>> pdpj.auth_govbr()
>>> pdpj.contar(numero_processo="0000000-00.0000.0.00.0000")
```

#### download_documents(base_df, max_docs_per_process=None, `*`, with_text=True, with_binary=False, retomada=None)

Baixa textos e/ou binários dos documentos listados.

`base_df` pode vir de [`documentos()`](#juscraper.aggregators.pdpj.client.PdpjScraper.documentos) (uma linha por
documento, já com `id_documento` e `numero_processo`) ou de
[`cpopg()`](#juscraper.aggregators.pdpj.client.PdpjScraper.cpopg) (uma linha por processo com `detalhes` – nesse
caso a lista de documentos e extraída de
`detalhes['documentos']` e de `documentos` de cada item de
`detalhes['tramitacoes']`, com as mesmas colunas de
[`documentos()`](#juscraper.aggregators.pdpj.client.PdpjScraper.documentos), inclusive `_raw`).

Um documento cujo download falha não interrompe a coleta: a linha
sai com `texto`/`_raw_texto` e/ou `binario` iguais a `None`
e o método segue para o próximo documento. Conta como falha qualquer
erro HTTP diferente de 401 (inclusive o 403, que a API pode devolver
para um documento isolado, como um sigiloso, e que por isso não é
retentado), o retry de 429/5xx/timeout esgotado e o erro de conexão.
A coluna `motivo_falha` guarda o motivo, no vocabulário de
`juscraper.core.failures`; com texto e binário, guarda o do texto
quando o texto falhou, senão o do binário, e o `None` de cada coluna
diz qual conteúdo faltou. O documento que a API diz não existir (404 com
“Não foram encontrados registros”), ou cujo processo ela diz não existir
(404 com “Processo informado não existe no ambiente consultado.”), sai
`nao_encontrado`, e o de id fora do formato (400 com “Filtro Id do
Documento inválido”), `entrada_invalida`: a `retomada` não pede
nenhum dos dois de novo, salvo se outro conteúdo do processo falhou por motivo passageiro, que
prevalece na coluna. Ao fim, um único `UserWarning` informa
quantos downloads falharam e cita alguns, com processo, documento,
conteúdo e motivo. O 401 propaga, porque token inválido atinge o lote
inteiro.

O documento sem arquivo (`arquivo_id` vazio, na base que traz a
coluna) não tem conteúdo no data lake, e a API responde 404 ao pedido
de texto dele. Ele sai com os conteúdos `None` e `motivo_falha`
`None`, sem requisição e fora do aviso, e ocupa vaga do limite, como
qualquer linha devolvida.

* **Parâmetros:**
  * **base_df** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – DataFrame fonte das chamadas.
  * **max_docs_per_process** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *None*) – Limite de linhas devolvidas por processo,
    na ordem de `base_df`. Linhas sem `id_documento` são
    puladas sem ocupar vaga do limite; um documento cujo
    download falhou ocupa vaga, como no JusBR, porque sua linha
    sai no resultado (com conteúdo `None`) e a requisição já
    foi feita. `None` = sem limite; `0` devolve DataFrame vazio
    sem fazer requisição.
  * **with_text** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Se `True` (default), baixa o texto via
    `/documentos/{id}/texto`.
  * **with_binary** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Se `True`, baixa o binário via
    `/documentos/{id}/binario`. Default `False` para não
    consumir banda quando o usuário só quer texto.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, por processo: repetir a chamada
    com a mesma tabela baixa só os processos que faltam ou que tiveram
    falha passageira; outra tabela levanta `PastaRecusadaError`. Ver
    `docs/api-conventions.md` > “Coleta retomável”.
* **Retorna:**
  DataFrame com uma linha por documento. Inclui `processo`, que
  : liga a linha à tabela de origem, `texto` e `binario`
    (quando solicitados), `None` nos
    documentos cujo download falhou, e `motivo_falha`. Sem
    documento a baixar, sai vazio com as mesmas colunas.
* **Levanta:**
  * **ValidationError** – Quando `base_df` não é um DataFrame ou não tem
        coluna `id_documento` nem `detalhes`, quando
        `max_docs_per_process` é negativo ou quando `with_text` e
        `with_binary` são ambos `False`.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – Quando a API responde 401 (token ausente,
        expirado ou inválido). O erro atinge o lote inteiro, então
        propaga e as linhas já baixadas se perdem; as falhas
        anteriores ao 401 vão numa nota do próprio erro
        (`__notes__`), não no `UserWarning`.
  * **ErroSsoPdpj** – Quando o SSO do PJe recusa ou não consegue renovar o
        token no meio do lote. Propaga como o 401, com as falhas
        anteriores numa nota do erro. Com `retomada`, o SSO fora do ar
        (`SsoPdpjIndisponivelError`) depois de um processo gravado sai
        como `ColetaParcialError`, com a pasta em `.resultado`.
* **Avisos:**
  * **\`\`UserWarning\`\`** – Quando pelo menos um download de documento falhou.
  * **Um aviso por chamada, com a contagem e alguns exemplos,**
  * **emitido só quando a coleta termina. Outro, antes do primeiro**
  * **pedido, quando a tabela do :meth:\`cpopg\` tem linhas sem \`\`detalhes\`\`**
  * **(o processo não encontrado ou que falhou), que são puladas.**
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> pdpj = jus.scraper("pdpj")
>>> pdpj.auth_govbr()
>>> docs = pdpj.documentos("0000000-00.0000.0.00.0000")
>>> textos = pdpj.download_documents(docs, max_docs_per_process=5)
```

#### SEE ALSO
`InputDownloadDocumentsPdpj`: schema pydantic e fonte
da verdade dos parâmetros aceitos.

#### auth_govbr(timeout=300.0, `*`, salvar=True, navegador=None, \*\*kwargs)

Obtém o token do PDPJ pelo login no gov.br, no Chrome da máquina.

Abre o portal de serviços do PDPJ no Chrome, Chromium ou Edge
instalado, com perfil temporário; a pessoa faz o login (CPF, senha,
captcha e segundo fator) e o método captura o token que o portal
recebe. Com refresh token, as requisições seguintes renovam o access
token sozinhas. Exige navegador com janela, então não roda em Colab
nem em CI; nesses ambientes, use `auth(token)` ou a variável
`PDPJ_JWT`.

* **Parâmetros:**
  * **timeout** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Segundos para concluir o login. Default `300`.
  * **salvar** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Grava a credencial em
    `$XDG_CONFIG_HOME/juscraper/pdpj_token.json` (ou
    `~/.config/...`), com permissão `0600`, para as proximas
    instâncias do JusBR e do PDPJ carregarem sem novo login; as
    renovações também são gravadas. Default `True`.
  * **navegador** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Executável do Chrome, Chromium ou Edge.
    `None` procura um instalado. Default `None`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Nenhum parâmetro adicional é aceito.
* **Retorna:**
  `True` quando o token foi aceito.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado.
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – Quando não há navegador, a janela é fechada ou o
        prazo acaba sem token.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando o token capturado é inválido ou já expirou.
* **Tipo de retorno:**
  [bool](https://docs.python.org/3/builtins/functions.html#bool)

### Exemplo

```pycon
>>> import juscraper as jus
>>> jusbr = jus.scraper("jusbr")
>>> jusbr.auth_govbr()
>>> df = jusbr.cpopg("0000000-00.0000.0.00.0000")
```

#### SEE ALSO
`InputAuthGovbrJusBR` e `InputAuthGovbrPdpj`.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.aggregators.pdpj.schemas.InputAuthPdpj

Base: `EntradaEstrita`

Filtros de `PdpjScraper.auth()`.

#### *field* token *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.aggregators.pdpj.schemas.InputAuthGovbrPdpj

Base: `InputAuthGovbrBase`

Filtros de `PdpjScraper.auth_govbr()`; campos em `InputAuthGovbrBase`.

#### *field* timeout *: [float](https://docs.python.org/3/builtins/functions.html#float)* *= 300.0*

* **Constraints:**
  - **gt** = 0

#### *field* salvar *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

#### *field* navegador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

### *pydantic model* juscraper.aggregators.pdpj.schemas.InputCnjPdpj

Base: `RetomadaMixin`

Filtros de `PdpjScraper.existe()`, `cpopg()`, `documentos()`, `movimentos()` e `partes()`.

#### *field* id_cnj *: IdCnjDoLote* *[Required]*

* **Constraints:**
  - **tipo_do_item** = <class ‘str’>
  - **recusa** = Recusa(texto=’id_cnj deve ser um número CNJ ou uma coleção deles’, coluna=’id_cnj’, dica=None)
  - **id_solto** = True
  - **item** = <function \_sem_celula_vazia at 0x7fea7f23fb00>
  - **digitos** = (20,)
  - **na_lista** = False

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

### *pydantic model* juscraper.aggregators.pdpj.schemas.InputPesquisaPdpj

Base: `PaginasMixin`, `RetomadaMixin`, `_InputFiltrosPdpj`

Filtros de `PdpjScraper.pesquisa()`, em `GET /api/v1/processos`, com paginação e ordenação.

#### *field* fase *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um de `CONHECIMENTO`, `EXECUÇÃO`, `INVÁLIDO`, `INVESTIGATÓRIA`, `NÃO INFORMADO`, `OUTRO`, `PRÉ-PROCESSUAL`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* situacao_atual *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um de `Arquivado definitivamente`, `Arquivado provisoriamente`, `Audiência conciliatória designada`, `Audiência não conciliatória designada`, `Baixado definitivamente`, `Concluso`, `Distribuição cancelada`, `Tramitando`, `Recurso interno iniciado`, `Remetido`, `Sessão do juri designada`, `Suspenso/sobrestado por despacho judicial`, `Suspenso/sobrestado por decisão judicial`, `Suspenso/Sobrestado por IRDR`, `Suspenso/sobrestado por Recurso Repetitivo`, `Suspenso/sobrestado por Repercussão Geral`, `Perícia agendada`, `Perícia designada`, `Perícia reagendada`, `Concluso para despacho`, `Concluso para decisão`, `Concluso para julgamento`, `Concluso para admissibilidade recursal`, `Audiência conciliatória redesignada`, `Audiência não conciliatória redesignada`, `Sessão do juri redesignada`, `Pendente`, `Suspenso/sobrestado por Ação de Controle Concentrado de Constitucionalidade`, `Suspenso/sobrestado por Controvérsia`, `Suspenso/sobrestado por Grupo de Representativos`, `Suspenso/sobrestado por IAC`, `Suspenso/sobrestado por Recurso de Revista Repetitiva`, `Supenso/Sobrestado por SIRDR`, `Remetido para outra instância`, `Suspenso/sobrestado por prejudicialidade de RE`, `Sessão Restaurativa designada`, `Sessão Restaurativa redesignada`, `Redistribuído para outro Tribunal`, `Denúncia/queixa recebida`, `Distribuído`, `Execução não criminal iniciada`, `Recebido pelo Tribunal`, `Fase processual iniciada`, `Classe evoluída para ação penal`, `Liquidação iniciada`, `Ato infracional iniciado`, `Classe evoluída para ato infracional`, `Execução não criminal`, `Remetido em grau de recurso`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* tipo_operacao *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um de `Alteração de documentos`, `Alteração de metadados`, `Alteração de movimentos`, `Alteração de partes`, `Exclusão de processo`, `Identificação de petição inicial`, `Inserção de processo`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* campo_ordenacao *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

A data da ordem decrescente; sem ele, `dataHoraUltimoMovimento`. Um de `dataHoraUltimoMovimento`, `dataHoraAtualizacao`, `dataHoraPrimeiroAjuizamento`, `dataHoraUltimoAjuizamento`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* itens_por_pagina *: TamanhoPagina* *= 100*

A API ignora o valor enviado em `maxElementsSize`. Use `paginas` para limitar a coleta.

* **Constraints:**
  - **gt** = 0
  - **func** = <function \_reject_bool at 0x7fea7f23d1c0>
  - **json_schema_input_type** = PydanticUndefined

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* numero_processo_sintetico *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* id *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Identificador interno do processo no Data Lake.

#### *field* id_fonte_dados_codex *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Campo `idFonteDadosCodex` da API.

#### *field* cpf_cnpj_parte *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

CPF ou CNPJ da parte, com ou sem formatação.

#### *field* nome_parte *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* outro_nome_parte *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* polo_parte *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um de `ASSISTENTE_DESINTERESSADO_AMICUS_CURAE`, `ATIVO`, `FISCAL_LEI`, `NAO_VINCULADOS`, `OUTROS_PARTICIPANTES`, `PASSIVO`, `TERCEIRO`, `TESTEMUNHA_JUIZO`, `VITIMA`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* situacao_parte *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Situação da parte, como `ATIVO` ou `BAIXADO`, [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome).

#### *field* nome_representante *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* oab_representante *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

OABs separadas por vírgula, como `GO64656,SP12345`.

#### *field* cpf_representante *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

CPF do representante, com ou sem formatação.

#### *field* href *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Caminho da pessoa, como `/pessoas/1fe353ba-98a2-5ba7-889b-324e2e901d09`.

#### *field* id_assunto_judicial *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Códigos numéricos de assunto separados por vírgula.

#### *field* id_classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Códigos numéricos de classe separados por vírgula.

#### *field* id_orgao_julgador *: IdFiltro* *= None*

O cliente junta a lista por vírgula. Id vazio é recusado; texto em branco não filtra.

* **Constraints:**
  - **func** = <function \_coerce_id_filtro at 0x7fea7f23cf40>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* instancia *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um de `PRIMEIRO_GRAU`, `SEGUNDO_GRAU`, `TERCEIRO_GRAU`, `QUARTO_GRAU`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* segmento_justica *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um de `JUSTICA_MILITAR_UNIAO`, `JUSTICA_MILITAR_ESTADUAL`, `JUSTICA_TRABALHO`, `JUSTICA_ELEITORAL`, `JUSTICA_FEDERAL`, `JUSTICA_ESTADUAL`, `SUPERIOR_TRIBUNAL_JUSTICA`, `SUPREMO_TRIBUNAL_FEDERAL`, `CONSELHO_NACIONAL_JUSTICA`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* tribunal *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Até cinco siglas separadas por vírgula, [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome).

#### *field* numero_historico *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número histórico da tramitação no STF, como `HC-244185`.

#### *field* data_atualizacao_inicio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.

#### *field* data_atualizacao_fim *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.

#### *field* data_primeiro_ajuizamento_inicio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.

#### *field* data_primeiro_ajuizamento_fim *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

### *pydantic model* juscraper.aggregators.pdpj.schemas.InputContarPdpj

Base: `_InputFiltrosPdpj`

Filtros de `PdpjScraper.contar()`, em `/processos:contar`, sem paginação nem ordenação.

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* numero_processo_sintetico *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* id *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Identificador interno do processo no Data Lake.

#### *field* id_fonte_dados_codex *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Campo `idFonteDadosCodex` da API.

#### *field* cpf_cnpj_parte *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

CPF ou CNPJ da parte, com ou sem formatação.

#### *field* nome_parte *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* outro_nome_parte *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* polo_parte *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um de `ASSISTENTE_DESINTERESSADO_AMICUS_CURAE`, `ATIVO`, `FISCAL_LEI`, `NAO_VINCULADOS`, `OUTROS_PARTICIPANTES`, `PASSIVO`, `TERCEIRO`, `TESTEMUNHA_JUIZO`, `VITIMA`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* situacao_parte *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Situação da parte, como `ATIVO` ou `BAIXADO`, [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome).

#### *field* nome_representante *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* oab_representante *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

OABs separadas por vírgula, como `GO64656,SP12345`.

#### *field* cpf_representante *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

CPF do representante, com ou sem formatação.

#### *field* href *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Caminho da pessoa, como `/pessoas/1fe353ba-98a2-5ba7-889b-324e2e901d09`.

#### *field* id_assunto_judicial *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Códigos numéricos de assunto separados por vírgula.

#### *field* id_classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Códigos numéricos de classe separados por vírgula.

#### *field* id_orgao_julgador *: IdFiltro* *= None*

O cliente junta a lista por vírgula. Id vazio é recusado; texto em branco não filtra.

* **Constraints:**
  - **func** = <function \_coerce_id_filtro at 0x7fea7f23cf40>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* instancia *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um de `PRIMEIRO_GRAU`, `SEGUNDO_GRAU`, `TERCEIRO_GRAU`, `QUARTO_GRAU`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* segmento_justica *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um de `JUSTICA_MILITAR_UNIAO`, `JUSTICA_MILITAR_ESTADUAL`, `JUSTICA_TRABALHO`, `JUSTICA_ELEITORAL`, `JUSTICA_FEDERAL`, `JUSTICA_ESTADUAL`, `SUPERIOR_TRIBUNAL_JUSTICA`, `SUPREMO_TRIBUNAL_FEDERAL`, `CONSELHO_NACIONAL_JUSTICA`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* tribunal *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Até cinco siglas separadas por vírgula, [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome).

#### *field* numero_historico *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número histórico da tramitação no STF, como `HC-244185`.

#### *field* data_atualizacao_inicio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.

#### *field* data_atualizacao_fim *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.

#### *field* data_primeiro_ajuizamento_inicio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.

#### *field* data_primeiro_ajuizamento_fim *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Formato `yyyy-MM-dd'T'HH:mm:ss.SSS`.

### *pydantic model* juscraper.aggregators.pdpj.schemas.InputDownloadDocumentsPdpj

Base: `RetomadaMixin`

Filtros de `PdpjScraper.download_documents()`.

#### *field* base_df *: TabelaDeEntrada* *[Required]*

#### *field* max_docs_per_process *: [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

* **Constraints:**
  - **ge** = 0

#### *field* with_text *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

#### *field* with_binary *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
