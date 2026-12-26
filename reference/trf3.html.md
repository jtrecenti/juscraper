# TRF3: `TRF3Scraper`

Referência completa do raspador do TRF3. Para uma visão geral, com exemplos e imagens do site, veja a [página do TRF3](../tribunais/trf3.html.md).

### *class* juscraper.courts.trf3.client.TRF3Scraper

Base: `PJeAPIScraper`

Raspador do TRF3: consulta pública do PJe (1º e 2º grau) e jurisprudência.

`cpopg` e `cposg` exigem o extra `juscraper[tls]`: o Akamai só
responde a TLS de navegador. Em 15/11 e 23/12/2026, a API do 1º grau
respondia o 403 do sensor de bot a qualquer cliente, inclusive a um Chrome
comum, e o `cpopg` saía `bloqueio_anti_bot`.

Perfis HTTP ajustáveis com `politica=`: `"api"` (busca e detalhe,
timeout de leitura de 20 s, 4 tentativas), `"documento"` (PDF das
peças, timeout de leitura de 60 s, 3 tentativas), `"cjsg"` (busca de
jurisprudência) e `"acordao"` (inteiro teor dos acórdãos), os dois com
timeout de leitura de 60 s e 4 tentativas.

#### BASE_URL *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'https://pje1g-consultapublica.trf3.jus.br'*

o `cpopg` consulta [`APLICACAO_1G`](#juscraper.courts.trf3.client.TRF3Scraper.APLICACAO_1G).

* **Type:**
  Raiz da aplicação de 1º grau, só informativa

#### BASE_URL_2G *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'https://pje2g-consultapublica.trf3.jus.br'*

o `cposg` consulta [`APLICACAO_2G`](#juscraper.courts.trf3.client.TRF3Scraper.APLICACAO_2G).

* **Type:**
  Raiz da aplicação de 2º grau, só informativa

#### TRIBUNAL_NAME *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'TRF3'*

logger `juscraper.<sigla>`, barra de progresso e mensagens.

* **Type:**
  Sigla do tribunal

#### APLICACAO_1G *: ClassVar[AplicacaoPJe]* *= AplicacaoPJe(tribunal='TRF3', api_url='https://pje1g-consultapublica.trf3.jus.br', origem_url='https://pje1g-consultapublica.trf3.jus.br', tls_navegador=True)*

Instalação consultada pelo `cpopg`.

#### APLICACAO_2G *: ClassVar[AplicacaoPJe]* *= AplicacaoPJe(tribunal='TRF3', api_url='https://pje2g-consultapublica.trf3.jus.br', origem_url='https://pje2g-consultapublica.trf3.jus.br', tls_navegador=True)*

Instalação consultada pelo `cposg`.

#### INPUT_CPOPG

apelido de [`InputCpopgTRF3`](#juscraper.courts.trf3.schemas.InputCpopgTRF3)

#### INPUT_CPOSG

apelido de [`InputCposgTRF3`](#juscraper.courts.trf3.schemas.InputCposgTRF3)

#### INPUT_CJSG

apelido de [`InputCJSGTRF3`](#juscraper.courts.trf3.cjsg_schemas.InputCJSGTRF3)

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Pesquisa jurisprudência do TRF3 e das Turmas Recursais dos JEFs (`web.trf3.jus.br/jurisprudencia`).

O portal guarda as Turmas Recursais numa aba à parte: a pesquisa faz
uma busca no TRF3 e outra nelas, nessa ordem, e `turmas_recursais=False`
ou `segundo_grau=False` tira uma das duas. A lista resumida já traz a
ementa e o `inteiro_teor`; cada busca custa três requisições e mais
uma por página. Nos acórdãos que não saíram do
PJe (quase todos até 2016 e parte dos de 2017 a 2023), o portal só
manda o parágrafo do resultado (“decide a Egrégia Turma…”), sem o
relatório e o voto: ele sai em `decisao`, e `inteiro_teor` fica
vazio. O documento completo vem por [`baixar_acordaos()`](#juscraper.courts.trf3.client.TRF3Scraper.baixar_acordaos). Instale o extra `juscraper[tls]`:
sem o TLS de navegador, o Akamai do portal costuma deixar a busca sem
resposta até o timeout.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Texto da pesquisa livre, com os operadores do
    portal (operador padrão `e`). Pode ficar vazio quando outro
    critério for informado.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa
    todas. Valem para cada busca: `paginas=1` traz a primeira
    de cada instância. Páginas além do total são ignoradas sem requisição.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtrf3) de
    `InputCJSGTRF3`. Nas monocráticas, `data_julgamento_*`
    é a data da decisão.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando todos os erros são filtros desconhecidos.
  * **ValidationError** – Para os demais erros de validação do schema,
        inclusive datas de julgamento e de publicação juntas, filtro
        que a base não tem e busca sem nenhum critério.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `orgao_julgador` ou `sistema_interamericano` que
        casa com mais de uma opção, ou `paginas=None` sem o total de
        resultados legível.
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – Nome de caso em `sistema_interamericano` e a aba
        sem o dropdown dos casos.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – 403 do Akamai: o `Access Denied` do bloqueio do IP ou a página do sensor de bot.
  * [**requests.Timeout**](https://requests.readthedocs.io/en/latest/api/#requests.Timeout) – O portal não respondeu depois das tentativas.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O portal devolveu a sessão expirada, outra
        página no lugar da lista ou uma página repetida.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de alguma página baixada; traz as
        páginas já lidas.
* **Retorna:**
  Uma linha por documento, com `processo`, `classe`,
  : `orgao_julgador` (vazio nas monocráticas), `relator`, `relator_acordao`,
    `data_julgamento`, `data_publicacao`, `meio_publicacao`,
    `ementa` (nas monocráticas, o texto da decisão), `decisao`
    (o resultado do julgamento, só nos acórdãos sem o texto
    inteiro na busca; nos mais antigos, também pode faltar), `base`
    (a do portal), `instancia` (`"segundo_grau"` ou `"turma_recursal"`),
    `url_inteiro_teor` (vazio nas monocráticas; nos acórdãos, a
    página que lista os acórdãos do processo) e `inteiro_teor`
    (nas monocráticas, a decisão inteira, com o cabeçalho). Parte dos acórdãos antigos das Turmas
    Recursais vem sem ementa, que o portal manda vazia. Busca sem
    resultados devolve DataFrame vazio.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf3 = jus.scraper("trf3")
>>> df = trf3.cjsg(
...     "medicamento", segundo_grau=False, paginas=range(1, 3),
...     data_julgamento_inicio="2026-01-01", data_julgamento_fim="2026-06-30",
... )
```

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa as páginas da lista resumida da busca de jurisprudência do TRF3.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.trf3.client.TRF3Scraper.cjsg).

* **Retorna:**
  HTML de cada página baixada, na ordem pedida; com `retomada`, a
  : pasta, que [`cjsg_parse()`](#juscraper.courts.trf3.client.TRF3Scraper.cjsg_parse) lê.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjsg_parse(resultados_brutos)

Converte as páginas de [`cjsg_download()`](#juscraper.courts.trf3.client.TRF3Scraper.cjsg_download) em DataFrame.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.trf3.client.TRF3Scraper.cjsg_download), ou a
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por documento; colunas descritas em [`cjsg()`](#juscraper.courts.trf3.client.TRF3Scraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### baixar_acordao(processo, data_publicacao, diretorio=None)

Baixa o inteiro teor de um acórdão, pelo processo e pela data de publicação.

Serve sobretudo aos acórdãos que não saíram do PJe, que na busca vêm
com `inteiro_teor` vazio e só o resultado do julgamento, em `decisao`. O arquivo é gravado como o portal o
serve, e o formato depende da data de publicação: PDF digitalizado, sem
texto, até 2002; PDF com texto, de 2003 ao começo de 2010; e HTML
(UTF-8), com a ementa, o relatório e o voto, daí em diante.

São dois pedidos por acórdão, cada um a `sleep_time` segundos ou mais
do anterior. O arquivo que já está no destino volta sem pedido.

* **Parâmetros:**
  * **processo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `processo` do [`cjsg()`](#juscraper.courts.trf3.client.TRF3Scraper.cjsg), com ou sem máscara.
  * **data_publicacao** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*date*](https://docs.python.org/3/library/datetime.html#datetime.date)) – Coluna `data_publicacao` do [`cjsg()`](#juscraper.courts.trf3.client.TRF3Scraper.cjsg), que
    separa os acórdãos do mesmo processo.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.trf3.client.TRF3Scraper.download_path). O
    arquivo vai para
    `<diretorio>/acordaos/<processo>_<AAAA-MM-DD>.html` (ou `.pdf`).
* **Levanta:**
  * **EntradaInvalidaError** – `processo` ou `data_publicacao` vazios ou
        fora do formato; antes do pedido. Subclasse de `ValueError`.
  * **ProcessoSemAcordaoError** – O portal não lista acórdão do processo.
  * **AcordaoDeOutraDataError** – O portal só tem acórdãos do processo
        publicados em outras datas, que a mensagem lista.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O portal respondeu com outra página, ou
        lista mais de um acórdão na data.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – 403 do Akamai.
  * [**requests.Timeout**](https://requests.readthedocs.io/en/latest/api/#requests.Timeout) – O portal não respondeu. Sem o extra
        `juscraper[tls]`, o erro diz como instalá-lo.
* **Retorna:**
  Caminho do arquivo gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf3 = jus.scraper("trf3")
>>> caminho = trf3.baixar_acordao("0000164-41.2007.4.03.6000", "2012-12-19")
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o inteiro teor de cada acórdão da busca, em HTML ou PDF; ver [`baixar_acordao()`](#juscraper.courts.trf3.client.TRF3Scraper.baixar_acordao).

Dois pedidos por linha, na ordem da tabela. A linha cujo arquivo já
está em `diretorio` não faz pedido, e a falha de uma linha não
interrompe o lote. As monocráticas não estão nesse acervo, nem parte
dos acórdãos das Turmas Recursais; o texto dos dois já vem inteiro no
`inteiro_teor` da busca. Sem o extra `juscraper[tls]`, o portal pode
não responder, e cada linha espera o tempo limite.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.trf3.client.TRF3Scraper.cjsg), ou tabela com as colunas `processo`
    e `data_publicacao`. Com a coluna `base`, a linha de
    monocrática sai `sem_acordao`, sem pedido.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.trf3.client.TRF3Scraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: cada linha vai para ela assim
    que baixada, e repetir a chamada pede só as que faltam, que
    falharam por motivo passageiro ou cujo arquivo não está mais no
    caminho gravado.
* **Levanta:**
  * **pydantic.ValidationError** – `cjsg` que não é `DataFrame`, ou
        `diretorio` ou `retomada` de tipo errado; nada é pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra tabela.
* **Retorna:**
  As linhas da entrada com `caminho_acordao` (`None` na falha) e
  : `motivo_falha`: `entrada_invalida`, `nao_encontrado` (o
    portal não lista acórdão do processo), `sem_acordao` (só
    lista os de outras datas, ou a linha é de monocrática), `resposta_inesperada` ou um motivo
    de rede de `MOTIVOS_FALHA`, num
    `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` ou
    `erro_de_gravacao` encerra o lote, e as linhas seguintes saem
    com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf3 = jus.scraper("trf3")
>>> df = trf3.cjsg("medicamento", paginas=1, data_julgamento_inicio="2012-01-01",
...                data_julgamento_fim="2012-12-31")
>>> df = trf3.baixar_acordaos(df, diretorio="trf3", retomada="trf3_acordaos")
```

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

Aceita os argumentos de [`cpopg()`](#juscraper.courts.trf3.client.TRF3Scraper.cpopg), menos `download_pecas` e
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

Transforma a saída de [`cpopg_download()`](#juscraper.courts.trf3.client.TRF3Scraper.cpopg_download) num DataFrame, uma linha por CNJ.

* **Parâmetros:**
  * **brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*dict*](https://docs.python.org/3/builtins/stdtypes.html#dict) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]*  *|* *None* *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cpopg_download()`](#juscraper.courts.trf3.client.TRF3Scraper.cpopg_download) ou a pasta de
    `retomada`.
  * **id_cnj_list** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* *None*) – CNJs na mesma ordem de `brutos`; dispensado com a pasta.
* **Retorna:**
  As colunas de [`cpopg()`](#juscraper.courts.trf3.client.TRF3Scraper.cpopg); `motivo_falha` só com a pasta, porque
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
com `UserWarning`, como em [`cpopg()`](#juscraper.courts.trf3.client.TRF3Scraper.cpopg).

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ único ou lista, com ou sem máscara.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Como em [`cpopg()`](#juscraper.courts.trf3.client.TRF3Scraper.cpopg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Como em [`cpopg()`](#juscraper.courts.trf3.client.TRF3Scraper.cpopg).
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros de `InputCposgTRF1`
    ([TRF1](../filtros.html.md#inputcposgtrf1)) e de
    `InputCposgTRF3` ([TRF3](../filtros.html.md#inputcposgtrf3)).
* **Retorna:**
  As colunas de [`cpopg()`](#juscraper.courts.trf3.client.TRF3Scraper.cpopg), com a turma em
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

Como [`cpopg_download()`](#juscraper.courts.trf3.client.TRF3Scraper.cpopg_download), com os argumentos de [`cposg()`](#juscraper.courts.trf3.client.TRF3Scraper.cposg).

* **Retorna:**
  Lista alinhada à entrada, com o dicionário de envelopes JSON de
  : cada processo ou `None`; com `retomada`, a pasta.
* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [*Any*](https://docs.python.org/3/library/typing.html#typing.Any)] | None] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cposg_parse(brutos, id_cnj_list=None)

Transforma a saída de [`cposg_download()`](#juscraper.courts.trf3.client.TRF3Scraper.cposg_download) num DataFrame, como [`cpopg_parse()`](#juscraper.courts.trf3.client.TRF3Scraper.cpopg_parse).

* **Parâmetros:**
  * **brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*dict*](https://docs.python.org/3/builtins/stdtypes.html#dict) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]*  *|* *None* *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cposg_download()`](#juscraper.courts.trf3.client.TRF3Scraper.cposg_download) ou a pasta de
    `retomada`.
  * **id_cnj_list** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* *None*) – CNJs na mesma ordem de `brutos`; dispensado com a pasta.
* **Retorna:**
  As colunas de [`cposg()`](#juscraper.courts.trf3.client.TRF3Scraper.cposg); `motivo_falha` só com a pasta.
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

### *pydantic model* juscraper.courts.trf3.schemas.InputCpopgTRF3

Base: `CnjInputPJe`

Filtros de `TRF3Scraper.cpopg()`.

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

### *pydantic model* juscraper.courts.trf3.schemas.InputCposgTRF3

Base: `CnjInputPJe`

Filtros de `TRF3Scraper.cposg()`.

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

### *pydantic model* juscraper.courts.trf3.cjsg_schemas.InputCJSGTRF3

Base: `SearchBase`, `InstanciasMixin`, `UmaDataSoMixin`, `RetomadaMixin`

Filtros de `TRF3Scraper.cjsg()`.

#### *field* base *: BaseCJSGTRF3* *= 'acordaos'*

`acordaos` ou `monocraticas`, do TRF3 e das Turmas Recursais dos JEFs. Deprecados, saem na 0.9.0: `turmas_recursais` e `monocraticas_turmas_recursais`, as mesmas duas com `segundo_grau=False`.

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Com ou sem máscara.

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome do relator ou do relator para o acórdão, como no formulário (`NERY JUNIOR`), [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome): o portal casa nomes parciais.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Classe como no formulário, com a sigla (`AI - AGRAVO DE INSTRUMENTO`), [sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome).

#### *field* orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Rótulo da opção (`3ª Turma`) ou nome indexado (`TERCEIRA TURMA`), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao); o valor da coluna `orgao_julgador` do resultado também serve. A busca manda o rótulo e o nome indexado, como o navegador, e traz os documentos gravados com qualquer dos dois. O nome diz a instância, e a busca só vai a ela. Rótulo de mais de uma opção (`5ª Turma` nos acórdãos) levanta `ValueError`; texto que não casa com nenhuma opção vai como está. Não existe nas bases de monocráticas.

#### *field* ementa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Texto pesquisado só na ementa. Não existe nas bases de monocráticas.

#### *field* indexacao *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Texto pesquisado na indexação (“Objeto do Processo” nas Turmas Recursais). Não existe nas bases de monocráticas.

#### *field* numero_classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número do processo dentro da classe (`1708075` em `Ap - APELAÇÃO CÍVEL - 1708075`, nos acórdãos antigos). Só nos acórdãos do TRF3.

#### *field* sistema_interamericano *: Annotated[InteiroPositivo | [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None), BeforeValidator(\_id_numerico_como_int, json_schema_input_type=InteiroPositivo | [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)), AfterValidator(\_caso_com_letra_ou_numero), Field(description='Caso da Corte IDH no campo "Sistema Interamericano": o ID da opção (texto só de dígitos também vale) ou um trecho do nome (\`\`Gomes Lund\`\`), que tem de casar com uma só opção, senão \`\`ValueError\`\` com as opções. Nome sem letra nem dígito levanta \`\`ValidationError\`\` antes de qualquer pedido. Só nos acórdãos do TRF3.')]* *= None*

Caso da Corte IDH no campo “Sistema Interamericano”: o ID da opção (texto só de dígitos também vale) ou um trecho do nome (`Gomes Lund`), que tem de casar com uma só opção, senão `ValueError` com as opções. Nome sem letra nem dígito levanta `ValidationError` antes de qualquer pedido. Só nos acórdãos do TRF3.

* **Constraints:**
  - **func** = <function \_caso_com_letra_ou_numero at 0x7fea7e6d2520>
  - **json_schema_input_type** = typing.Union[typing.Annotated[int, FieldInfo(annotation=NoneType, required=True, metadata=[Gt(gt=0)]), \_ValidadorComum(func=<function \_reject_bool at 0x7fea7f23d1c0>, json_schema_input_type=PydanticUndefined)], str, NoneType]

#### *field* legislacao *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Texto pesquisado nas referências legislativas (`LEI-8080`, `LEI PELÉ FED LEI 9615 1998`). Só nos acórdãos do TRF3.

#### *field* tamanho_pagina *: Literal[10, 30, 50]* *= 50*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.courts.trf3.cjsg_schemas.InputBaixarAcordaosTRF3

Base: `InputBaixarDoCjsgBase`

Filtros de `TRF3Scraper.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*
