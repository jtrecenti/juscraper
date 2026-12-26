# TRF6: `TRF6Scraper`

Referência completa do raspador do TRF6. Para uma visão geral, com exemplos e imagens do site, veja a [página do TRF6](../tribunais/trf6.html.md).

### *class* juscraper.courts.trf6.client.TRF6Scraper

Base: `BaseScraper`

Raspador do TRF6: consulta pública do eproc (1º grau).

#### PADRAO_DA_CONSULTA *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[[Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[Any](https://docs.python.org/3/library/typing.html#typing.Any)], [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)]]]]* *= {'cpopg': <function padronizar_cpopg>}*

Leva a saída do `cpopg` ao formato comum de `jus.cpopg` (`juscraper.utils.consulta_padrao`).

#### \_\_init_\_(`*`, sleep_time=1.0, max_captcha_attempts=3, max_captcha_esgotado_seguidos=3, timeout=30.0, \*\*kwargs)

Configura a sessão da consulta pública.

* **Parâmetros:**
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
  Lista na ordem da entrada, com o HTML do detalhe de cada CNJ, com
  : todos os eventos, ou `None` (processo ausente, sob sigilo ou
    consulta que falhou, com o motivo num `UserWarning`); com
    `retomada`, a pasta, que [`cpopg_parse()`](#juscraper.courts.trf6.client.TRF6Scraper.cpopg_parse) lê.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | None] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cpopg_parse(htmls, id_cnj_list=None)

Transforma a saída de [`cpopg_download()`](#juscraper.courts.trf6.client.TRF6Scraper.cpopg_download) num DataFrame, uma linha por CNJ.

O HTML que não é o detalhe do processo (o formulário, o captcha
recusado, o desafio do F5) vira linha só com `id_cnj`, com
`UserWarning`. O que só tem os 10 últimos eventos, baixado por uma
versão anterior, é lido, também com `UserWarning`.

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

`movimentacoes` traz todos os eventos, e não só os 10 últimos, que
são os que a página do processo mostra ao abrir.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ único ou lista, com ou sem máscara.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcpopgtrf6) de `InputCpopgTRF6`.
* **Levanta:**
  * **ValidationError** – `id_cnj` não é texto nem lista de textos.
  * [**TxtcaptchaAusenteError**](excecoes.html.md#juscraper.core.exceptions.TxtcaptchaAusenteError) – O pacote opcional `txtcaptcha`, que
        resolve o captcha, não está instalado.
* **Retorna:**
  Uma linha por processo, com `id_cnj`, `processo`, `classe`,
  : `data_autuacao` (`date`), `data_hora_autuacao`
    (`datetime`), `situacao`, `relator`,
    `orgao_julgador`, `assuntos`, `polo_ativo`,
    `polo_passivo`, `mpf`, `perito`, `movimentacoes` (com
    `data` em `date` e `data_hora` em `datetime`) e
    `motivo_falha`. `motivo_falha` é `None` no
    processo lido; `nao_encontrado` no ausente ou sob sigilo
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

#### vinculos(processos, `*`, retomada=None)

Lista os processos relacionados a cada número, como a página de 1º grau os traz.

Lê os “Processos relacionados” da capa, com os mesmos pedidos do
[`cpopg()`](#juscraper.courts.trf6.client.TRF6Scraper.cpopg). Nada é inferido por partes ou assunto. Segue um nível só:
para os relacionados do processo encontrado, chame de novo com o número dele.

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, com ou sem máscara. O
    repetido é consultado uma vez.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, como no [`cpopg()`](#juscraper.courts.trf6.client.TRF6Scraper.cpopg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `processos` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * **pydantic.ValidationError** – Quando o número solto é inválido, antes
        de qualquer pedido.
  * [**TxtcaptchaAusenteError**](excecoes.html.md#juscraper.core.exceptions.TxtcaptchaAusenteError) – O pacote opcional `txtcaptcha`, que
        resolve o captcha, não está instalado.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Quando `retomada` guarda outra busca, está
        corrompida, tem arquivos alheios ou é usada por outra
        execução, antes de qualquer pedido. Subclasse de `ValueError`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, quando a coleta para com
        processo gravado; `.resultado` traz a tabela da pasta.
* **Retorna:**
  Uma linha por processo relacionado, com as colunas do `vinculos`
  : dos outros tribunais; o número sem relacionados sai numa linha
    só, e todo número pedido aparece. `situacao` é `vinculado`
    ou `nao_informado`, quando a página não traz relacionados ou
    a consulta falhou (o motivo fica em `motivo_falha`;
    `nao_encontrado`, quando o processo não está na consulta
    pública ou está sob sigilo). Nunca é `sem_vinculo`, porque a
    página omite a seção em vez de dizer que não há relacionados.
    `sentido` é sempre `relacionado`, porque a página não diz
    qual dos dois é o principal, e `relacao` traz o texto dela
    (“Dependente”, “Relacionado no 2o. grau”), separado por “; “ no
    número que ela lista mais de uma vez. Com “Relacionado no
    2o. grau”, `processo_vinculado` pode ser o próprio número
    pedido: é o registro dele no 2º grau. `tipo` é sempre
    `outro`, e `classe` e `data` ficam vazias, porque a página
    não as informa. `id_vinculado` só traz o número que não está
    no formato CNJ. As falhas saem também num `UserWarning`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf6 = jus.scraper("trf6")
>>> df = trf6.vinculos("1005229-55.2023.4.06.3801")
>>> df[["processo_vinculado", "relacao"]]
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.schemas.consulta.InputVinculos

Base: `RetomadaMixin`

Filtros de `vinculos()` e do `vinculos` dos demais.

#### *field* processos *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], replace(IDS_CNJ_DO_LOTE, recusa=Recusa('processos deve ser um número CNJ ou uma coleção deles', coluna='id_cnj')), NumeroDeProcessoConferido(), ImpressaoNaIdentidade()]* *[Required]*

* **Constraints:**
  - **tipo_do_item** = <class ‘str’>
  - **recusa** = Recusa(texto=’processos deve ser um número CNJ ou uma coleção deles’, coluna=’id_cnj’, dica=None)
  - **id_solto** = True
  - **item** = <function \_sem_celula_vazia at 0x7fec665344a0>
  - **digitos** = (20,)
  - **na_lista** = False

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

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
