# TRF6: `TRF6Scraper`

Referência completa do raspador do TRF6. Para uma visão geral, com exemplos e imagens do site, veja a [página do TRF6](../tribunais/trf6.html.md).

### *class* juscraper.courts.trf6.client.TRF6Scraper

Base: `BaseScraper`

Raspador do TRF6: consulta pública do eproc (1º grau).

#### \_\_init_\_(verbose=0, download_path=None, sleep_time=1.0, max_captcha_attempts=3, max_captcha_esgotado_seguidos=3, timeout=30.0, \*\*kwargs)

Configura a sessão da consulta pública.

* **Parâmetros:**
  * **verbose** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Nível de log.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Diretório de downloads.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa entre CNJs, em segundos.
  * **max_captcha_attempts** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer*) – Captchas tentados por CNJ antes de ele sair
    com `captcha_esgotado`.
  * **max_captcha_esgotado_seguidos** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* *None*) – CNJs seguidos com
    `captcha_esgotado` que encerram o lote; os restantes saem com
    o mesmo motivo, sem consulta. `None` não encerra.
  * **timeout** ([*float*](https://docs.python.org/3/builtins/functions.html#float) *|* [*tuple*](https://docs.python.org/3/builtins/stdtypes.html#tuple) *[*[*float*](https://docs.python.org/3/builtins/functions.html#float) *,* [*float*](https://docs.python.org/3/builtins/functions.html#float) *]*  *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*float*](https://docs.python.org/3/builtins/functions.html#float) *]*) – Prazo, em segundos, de cada requisição: um número ou o par
    `(conexão, leitura)`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Recusados: o raspador não tem outra opção.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Contador que não é `int`, `politica=` ou argumento desconhecido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Contador menor que 1 ou `timeout` que não é número
        positivo e finito nem par deles.
* **Tipo de retorno:**
  None

#### cpopg_download(id_cnj, \*\*kwargs)

Baixa o HTML do detalhe de cada `id_cnj`.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ único ou lista, com ou sem máscara.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Como em [`cpopg()`](#juscraper.courts.trf6.client.TRF6Scraper.cpopg).
* **Retorna:**
  Lista na ordem da entrada, com o HTML do detalhe de cada CNJ ou
  : `None` (processo ausente, sob sigilo ou consulta que falhou);
    com `retomada`, a pasta, que [`cpopg_parse()`](#juscraper.courts.trf6.client.TRF6Scraper.cpopg_parse) lê.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | None] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cpopg_parse(htmls, id_cnj_list=None)

Transforma a saída de [`cpopg_download()`](#juscraper.courts.trf6.client.TRF6Scraper.cpopg_download) num DataFrame, uma linha por CNJ.

O HTML que não é o detalhe do processo (o formulário, o captcha
recusado, o desafio do F5) vira linha só com `id_cnj`, com `UserWarning`.

* **Parâmetros:**
  * **htmls** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None* *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cpopg_download()`](#juscraper.courts.trf6.client.TRF6Scraper.cpopg_download) ou a pasta de `retomada`.
  * **id_cnj_list** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* *None*) – CNJs na mesma ordem de `htmls`; dispensado com a pasta.
* **Retorna:**
  As colunas de [`cpopg()`](#juscraper.courts.trf6.client.TRF6Scraper.cpopg); `motivo_falha` só com a pasta, porque
  : um `None` da lista pode ser processo ausente ou consulta que falhou.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Lista sem `id_cnj_list`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `htmls` e `id_cnj_list` de tamanhos diferentes.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cpopg(id_cnj, \*\*kwargs)

Consulta processos de 1º grau no eproc do TRF6.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ único ou lista, com ou sem máscara.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcpopgtrf6) de `InputCpopgTRF6`.
* **Levanta:**
  * **ValidationError** – `id_cnj` não é texto nem lista de textos.
  * [**TxtcaptchaAusenteError**](excecoes.html.md#juscraper.core.exceptions.TxtcaptchaAusenteError) – O pacote opcional `txtcaptcha`, que
        resolve o captcha, não está instalado.
* **Retorna:**
  Uma linha por processo, com `id_cnj`, `processo`, `classe`,
  : `data_autuacao`, `situacao`, `relator`,
    `orgao_julgador`, `assuntos`, `polo_ativo`,
    `polo_passivo`, `mpf`, `perito`, `movimentacoes` e
    `motivo_falha`. `motivo_falha` é `None` quando a
    consulta respondeu, mesmo para processo ausente ou sob sigilo
    (linha só com `id_cnj`); `captcha_esgotado` quando o
    captcha foi recusado em `max_captcha_attempts` tentativas.
    As falhas saem num `UserWarning` ao fim. O bloqueio
    anti-bot e `max_captcha_esgotado_seguidos` CNJs seguidos com
    o captcha esgotado encerram o lote, sem novas consultas.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf6 = jus.scraper("trf6")
>>> df = trf6.cpopg("0000000-00.0000.0.00.0000")
```

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Diretório de download; sem caminho informado, um temporário criado na primeira leitura.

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

### *pydantic model* juscraper.courts.trf6.schemas.InputCpopgTRF6

Base: `CnjInputBase`, `RetomadaMixin`

Filtros de `TRF6Scraper.cpopg()`.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
