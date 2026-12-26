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

Se a busca devolver mais de um processo com o número pedido, só o
primeiro é consultado, e um `UserWarning` ao fim diz quantos são.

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
    `motivo_falha` é `None` no processo lido; o CNJ ausente ou
    em segredo de justiça sai numa linha só com `id_cnj` e
    `nao_encontrado`. As falhas saem num `UserWarning` ao fim.
    O bloqueio anti-bot e o erro ao gravar uma peça encerram o
    lote, sem novos pedidos.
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
    para o CNJ ausente ou cuja consulta falhou, com o motivo num
    `UserWarning`; com `retomada`, a pasta.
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
com `UserWarning`, como em [`cpopg()`](#juscraper.courts.trf1.client.TRF1Scraper.cpopg).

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
    como linha só com `id_cnj`, com `motivo_falha`
    `nao_encontrado`.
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

#### vinculos(processos, `*`, retomada=None)

Lista os processos ligados a cada número: o recurso com o mesmo número e o processo principal.

Consulta cada número nos dois graus, e `fonte` diz de qual veio a
linha. A busca no 2º grau (`cposg`) traz a apelação e o outro recurso
que mantém o número do 1º grau; o “processo referência” dos dois graus
leva do derivado ao principal (dos embargos à execução fiscal, por
exemplo). O caminho de volta não existe nesta API: o principal não
lista os embargos, os cumprimentos nem os agravos de instrumento, que
têm número próprio. Nada é inferido por partes ou assunto. São dois
pedidos por número em cada grau.

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, com ou sem máscara.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, com uma subpasta por grau,
    `cpopg` e `cposg`: a chamada repetida consulta de novo só
    o que falhou em cada um.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `processos` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * **pydantic.ValidationError** – Quando o número solto é inválido, antes
        de qualquer pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Quando `retomada` guarda outra busca, está
        corrompida, tem arquivos alheios ou é usada por outra
        execução. Subclasse de `ValueError`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, quando o lote de um grau para
        com números sem consulta (o bloqueio anti-bot), depois de
        consultado o outro grau; `.resultado` traz as linhas dos dois.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – Sem o extra `juscraper[tls]`, que o 2º grau do
        TRF1 e os dois do TRF3 exigem.
* **Retorna:**
  Uma linha por vínculo em cada `fonte`, na ordem de `processos`;
  : o grau sem vínculo a mostrar sai numa linha só, e todo número
    pedido aparece nos dois. `situacao` é `vinculado` ou
    `nao_informado`; nunca `sem_vinculo`, porque a API não
    declara que não há. `motivo_falha` fica vazio quando o grau
    tem o processo e não mostra vínculo; sai `nao_encontrado`
    quando ele não tem o número (que não existe, está em segredo de
    justiça ou só corre no outro grau), e o motivo da falha quando
    a consulta não respondeu. `sentido` é o que o outro processo
    é para o pedido: `derivado` (o recurso) ou `principal` (o
    processo referência). `tipo` é `cumprimento`, `recurso`
    ou `outro`, só pelo nome da classe, que a API não dá para o
    principal.
    `processo_vinculado` do recurso é o próprio número pedido.
    `id_vinculado` sai vazio: o código da API muda a cada busca.
    `data` é a da distribuição do recurso. As falhas saem também
    num `UserWarning`, menos o `nao_encontrado` num grau só.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf1 = jus.scraper("trf1")
>>> df = trf1.vinculos(["1008828-35.2021.4.01.3502", "1014683-55.2022.4.01.3600"])
>>> df[["id_cnj", "fonte", "situacao", "sentido", "processo_vinculado", "classe"]]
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
  - **item** = <function \_sem_celula_vazia at 0x7fea7f23fb00>
  - **digitos** = (20,)
  - **na_lista** = False

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

### *pydantic model* juscraper.courts.trf1.schemas.InputCpopgTRF1

Base: `CnjInputPJe`

Filtros de `TRF1Scraper.cpopg()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* download_pecas *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

#### *field* id_cnj *: IdCnjDoLote* *[Required]*

* **Constraints:**
  - **tipo_do_item** = <class ‘str’>
  - **recusa** = Recusa(texto=’id_cnj deve ser um número CNJ ou uma coleção deles’, coluna=’id_cnj’, dica=None)
  - **id_solto** = True
  - **item** = <function \_sem_celula_vazia at 0x7fea7f23fb00>
  - **digitos** = (20,)
  - **na_lista** = False

### *pydantic model* juscraper.courts.trf1.schemas.InputCposgTRF1

Base: `CnjInputPJe`

Filtros de `TRF1Scraper.cposg()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* download_pecas *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

#### *field* id_cnj *: IdCnjDoLote* *[Required]*

* **Constraints:**
  - **tipo_do_item** = <class ‘str’>
  - **recusa** = Recusa(texto=’id_cnj deve ser um número CNJ ou uma coleção deles’, coluna=’id_cnj’, dica=None)
  - **id_solto** = True
  - **item** = <function \_sem_celula_vazia at 0x7fea7f23fb00>
  - **digitos** = (20,)
  - **na_lista** = False
