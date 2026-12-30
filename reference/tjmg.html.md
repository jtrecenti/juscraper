# TJMG: `TJMGScraper`

Referência completa do raspador do TJMG. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJMG](../tribunais/tjmg.html.md).

### *class* juscraper.courts.tjmg.client.TJMGScraper

Base: `PastaDeDownloadMixin`, `CjsgDownloadScraper`

Raspador do Tribunal de Justiça de Minas Gerais.

A busca de jurisprudência pede um captcha de 5 dígitos, que o raspador
resolve com o [txtcaptcha](https://github.com/jtrecenti/txtcaptcha)
uma vez por busca; o `cposg` pede o mesmo captcha em parte do dia.
Quando a validação expira (HTTP 401, depois de 15 páginas de resultado), o
raspador resolve de novo e repete o pedido. O `baixar_acordaos` e o
`baixar_sentencas` não pedem captcha. Os perfis HTTP `"cjsg"`,
`"cposg"` e `"acordao"` repetem a requisição em timeout, conexão
derrubada e status 403, 429 e 5xx, que os portais dão de forma
intermitente (#440); ajuste-os com `politica=`.

#### cpopg(id_cnj)

Leva a saída do `cposg` ao formato comum de `jus.cposg` (`juscraper.utils.consulta_padrao`).

* **Parâmetros:**
  * **self** (*HTTPScraper*)
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
* **Tipo de retorno:**
  [*NoReturn*](https://docs.python.org/3/library/typing.html#typing.NoReturn)

#### INPUT_CJSG

apelido de [`InputCJSGTJMG`](#juscraper.courts.tjmg.schemas.InputCJSGTJMG)

#### INPUT_CJPG

apelido de [`InputCJPGTJMG`](#juscraper.courts.tjmg.schemas.InputCJPGTJMG)

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Diretório de download; sem caminho informado, um temporário criado na primeira leitura.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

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

#### perfis_http *: ClassVar[Mapping[[str](https://docs.python.org/3/builtins/stdtypes.html#str), RequestPolicy]]* *= {'acordao': RequestPolicy(timeout=(10, 60), max_retries=3, base_backoff=2.0, max_backoff=300.0, max_retry_after=300.0, retryable_statuses=frozenset({403, 500, 502, 503, 504, 429}), retry_on_timeout=True, retry_on_connection_error=True, expect_json=False), 'cjsg': RequestPolicy(timeout=(10, 120), max_retries=3, base_backoff=2.0, max_backoff=300.0, max_retry_after=300.0, retryable_statuses=frozenset({403, 500, 502, 503, 504, 429}), retry_on_timeout=True, retry_on_connection_error=True, expect_json=False), 'cposg': RequestPolicy(timeout=(10, 30), max_retries=3, base_backoff=2.0, max_backoff=300.0, max_retry_after=300.0, retryable_statuses=frozenset({403, 500, 502, 503, 504, 429}), retry_on_timeout=True, retry_on_connection_error=True, expect_json=False)}*

Prazo de conexao curto para o portal fora do ar falhar logo; leitura
longa porque a busca do cjsg chega a demorar mais de um minuto.

#### \_\_init_\_(sleep_time=1.0, `*`, download_path=None, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, entre páginas do `cjsg` e do
    `cjpg`, entre uma busca e a seguinte, entre requisições do `cposg` e entre dois arquivos.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta de [`baixar_acordaos()`](#juscraper.courts.tjmg.client.TJMGScraper.baixar_acordaos) e de [`baixar_sentencas()`](#juscraper.courts.tjmg.client.TJMGScraper.baixar_sentencas). `None` usa um
    diretório temporário.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP `"cjsg"`, `"cposg"` e `"acordao"`
    (`RequestPolicy`), como
    `{"cjsg": {"timeout": 180, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### cjsg_parse(raw_pages)

Lê as páginas de [`cjsg_download()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg_download).

* **Parâmetros:**
  **raw_pages** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Páginas de [`cjsg_download()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg_download), ou a pasta de `retomada`.
* **Retorna:**
  O DataFrame de [`cjsg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg).
* **Levanta:**
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página “muitos resultados”, ou páginas de acórdãos e de outra base juntas.
  * **TJMGBuscaSemListaError** – Página com erro de busca ou com a busca categorizada.
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – Página com a recusa do formulário (“Informe o(a) …”).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos do 2º grau no TJMG; monocráticas, Vice-Presidência e turmas recursais, só com `base`.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre, procurado na ementa. Palavras
    soltas trazem as decisões com todas elas; aspas buscam a frase
    exata. Fora dos acórdãos, quem escolhe é `modo_busca`.
  * **paginas** – Páginas 1-based; `None` baixa todas. Na busca
    categorizada (acórdãos de repetitivos), uma lista por categoria,
    vale para cada lista.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjmg) de `InputCJSGTJMG`.

`base` escolhe a busca do portal. Fora de `"acordaos"`, o portal
exige `pesquisa`, filtra só a data de publicação e aceita um nome por
filtro; o nome de juiz com mais de um código no formulário levanta
`ValueError` com as opções. Nas turmas recursais, ele repete documentos
entre as páginas e muda o total durante a busca: a coleta vai até a
página vazia, tira os repetidos e avisa que pode faltar decisão. No PJe,
parte dos processos tem o voto ou a ementa também em arquivo separado, com
o texto que já está no acórdão; a página menor traz mais desses arquivos, e
não mais processos. Nenhuma delas tem o teto de 5.000 dos acórdãos, e
`auto_chunk=False` é recusado. A busca das turmas no PJe diferencia o
acento do termo, ao contrário das outras.

O número do processo vai em `numero_processo`, com `pesquisa=""`, e não
no termo, que não o acha. Vêm todos os acórdãos do processo, num pedido. As
decisões das outras bases ficam de fora: a tabela vazia não quer dizer que o
processo não foi decidido, por exemplo, por monocrática.

`orgao_julgador`, `relator`, `classe` e `assunto` seguem a regra
dos [filtros pelo nome da opção](../api-conventions.html#filtros-pelo-nome-da-opcao),
conferida antes do captcha; o último nível de assunto que se repete na
árvore também levanta `ValueError`.

O portal recusa a busca de acórdãos com mais de 5.000 resultados (“muitos
resultados”), salvo a categorizada. Com `paginas=None` e
`auto_chunk`, ela vira janelas de data de julgamento de até 5.000
resultados, da mais recente para a mais antiga (sem data, de 01/01/1990
até hoje), com `UserWarning` na primeira divisão; a ordem de
`order_by` vale dentro de cada janela. O dia que sozinho
passa de 5.000 não é baixado, também com aviso. Cada `retomada` abre
a sessão do captcha e pede a página 1.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, ou `pesquisa` vazia sem
        `orgao_julgador`, `relator` nem `numero_processo`.
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – O formulário volta com a recusa do portal
        (“Informe o(a) …”).
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – “Muitos resultados” com `paginas` explícito ou
        `auto_chunk=False`; nome fora do formulário.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Página que falha depois de outra baixada;
        `.resultado` traz as anteriores, e a mensagem, as páginas ou o
        intervalo que faltam. Sem página antes, sobe o erro original.
  * **TJMGBuscaSemListaError** – A página 1 traz o erro do banco
        (`ORA-20000 ... DRG-10599`), visto sem data e em faixas longas.
  * [**CaptchaEsgotadoError**](excecoes.html.md#juscraper.core.exceptions.CaptchaEsgotadoError) – O portal recusou o captcha em todas as tentativas.
  * [**TxtcaptchaAusenteError**](excecoes.html.md#juscraper.core.exceptions.TxtcaptchaAusenteError) – O pacote opcional `txtcaptcha` não está instalado.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O formulário do captcha não veio, ou uma
        página não é a lista, vem sem total, vazia dentro do total ou
        repetida.
* **Retorna:**
  Uma linha por acórdão. O portal não traz o órgão julgador nem o assunto;
  : `processo_interno`, `proc_ano` e `proc_numero` são números do
    sistema interno do TJMG. `id_acordao` é a chave do acórdão, que
    [`baixar_acordaos()`](#juscraper.courts.tjmg.client.TJMGScraper.baixar_acordaos) recebe para baixar o inteiro teor: a busca só
    traz a `ementa`. Nas outras bases, as colunas são `processo`,
    `processo_interno`, `relator`, `data_julgamento` (só nas
    monocráticas), `data_publicacao`, `ementa` (vazia),
    `inteiro_teor`, `tipo_documento`, `id_acordao` e `base`. `instancia`
    é `"turma_recursal"` nas bases das turmas e `"segundo_grau"` nas
    demais. `tipo_decisao` é `"acordao"` na base dos acórdãos e nos arquivos
    “Acórdão” das turmas, `"monocratica"` na das monocráticas e
    `"decisao_presidencia"` na da Vice-Presidência; nos outros arquivos
    das turmas, é `"voto"`, `"ata"` ou `"ementa"`. As
    monocráticas e a Vice-Presidência trazem a decisão inteira em
    `inteiro_teor`; as turmas recursais só dão o arquivo, que
    [`baixar_acordaos()`](#juscraper.courts.tjmg.client.TJMGScraper.baixar_acordaos) baixa, numa linha por arquivo: até 2018,
    parte dos processos tem o voto e a ata em arquivos separados
    (coluna `tipo_documento`).

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjmg = jus.scraper("tjmg")
>>> df = tjmg.cjsg("dano moral", paginas=1,
...                data_julgamento_inicio="2024-01-01")
>>> mono = tjmg.cjsg("dano moral", paginas=1, base="monocraticas",
...                  data_publicacao_inicio="2024-06-01", data_publicacao_fim="2024-06-30")
>>> processo = tjmg.cjsg("", numero_processo="0002215-93.2017.8.13.0331")
```

#### baixar_acordao(id_acordao, diretorio=None)

Baixa o PDF do inteiro teor de um acórdão da busca.

É o arquivo do botão “Inteiro Teor PDF” da página do acórdão, com a
ementa, o relatório, os votos e a súmula, num pedido só e sem captcha. Nas
turmas recursais, é o arquivo da decisão, em PDF ou em HTML, conforme o
sistema de origem. O que já está no destino volta sem pedido.

* **Parâmetros:**
  * **id_acordao** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `id_acordao` do [`cjsg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg). O número do
    processo não serve: um recurso pode ter mais de um acórdão.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjmg.client.TJMGScraper.download_path). O
    arquivo vai para `<diretorio>/acordaos/<id_acordao>.pdf` (ou
    `.html`).
* **Levanta:**
  * **EntradaInvalidaError** – `id_acordao` vazio ou fora da forma da
        coluna; antes do pedido. Subclasse de `ValueError`.
  * **InteiroTeorIndisponivelError** – O portal respondeu sem PDF; nada é
        gravado. `AcordaoNaoEncontradoError`, a subclasse, quando ele
        responde “Acórdão não encontrado.”.
  * **ArquivoIndisponivelError** – O mesmo, para o arquivo das turmas recursais.
* **Retorna:**
  Caminho do arquivo gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjmg = jus.scraper("tjmg")
>>> df = tjmg.cjsg("dano moral", paginas=1, data_julgamento_inicio="2025-01-01",
...                data_julgamento_fim="2025-01-31")
>>> caminho = tjmg.baixar_acordao(df["id_acordao"].iloc[0])
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o inteiro teor de cada linha da busca; ver [`baixar_acordao()`](#juscraper.courts.tjmg.client.TJMGScraper.baixar_acordao).

Um pedido por linha, a `sleep_time` segundos ou mais do anterior. A
falha de uma linha não interrompe o lote. A pasta de `retomada` do
[`cjsg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg) começada antes de a coluna `id_acordao` existir não a
traz nas páginas já gravadas: refaça a busca numa pasta nova.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg), ou tabela com a coluna `id_acordao`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjmg.client.TJMGScraper.download_path).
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
  : `motivo_falha`: `entrada_invalida` (sem pedido),
    `nao_encontrado`, `nao_pdf`, `sem_acordao` (linha das
    monocráticas ou da Vice-Presidência, sem pedido: o texto já está em
    `inteiro_teor`) ou um motivo de rede de
    `MOTIVOS_FALHA`, num
    `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` ou
    `erro_de_gravacao` encerra o lote, e as linhas seguintes saem
    com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjmg = jus.scraper("tjmg")
>>> df = tjmg.cjsg("dano moral", paginas=1, data_julgamento_inicio="2025-01-01",
...                data_julgamento_fim="2025-01-31")
>>> df = tjmg.baixar_acordaos(df, diretorio="tjmg", retomada="tjmg_acordaos")
```

#### cjpg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa as páginas HTML de [`cjpg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjpg), com os mesmos argumentos.

* **Retorna:**
  O HTML de cada página; com `retomada`, a pasta, que [`cjpg_parse()`](#juscraper.courts.tjmg.client.TJMGScraper.cjpg_parse) lê.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjpg_parse(raw_pages)

Lê as páginas de [`cjpg_download()`](#juscraper.courts.tjmg.client.TJMGScraper.cjpg_download).

* **Parâmetros:**
  **raw_pages** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Páginas de [`cjpg_download()`](#juscraper.courts.tjmg.client.TJMGScraper.cjpg_download), ou a pasta de `retomada`.
* **Retorna:**
  O DataFrame de [`cjpg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjpg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca sentenças de 1º grau no TJMG.

O portal não mostra o texto na lista, só o arquivo: `inteiro_teor` sai
vazio, e [`baixar_sentencas()`](#juscraper.courts.tjmg.client.TJMGScraper.baixar_sentencas) baixa o arquivo de cada linha. A base
tem quase só sentenças antigas: “dano moral” traz 71.112 publicadas em
2016 e 3 em 2025.

* **Parâmetros:**
  * **pesquisa** – Termo de busca, obrigatório no portal. Procura no texto da
    sentença; o acento não faz diferença.
  * **paginas** – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjpgtjmg) de `InputCJPGTJMG`.
    O portal só filtra a data de publicação, `data_publicacao_*`.

O captcha é o do [`cjsg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg). `comarca`, `orgao_julgador` e
`relator` seguem a regra dos
[filtros pelo nome da opção](../api-conventions.html#filtros-pelo-nome-da-opcao);
o nome de juiz com mais de um código no formulário levanta `ValueError`
com as opções, como `"FULANO (123)"`.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, `pesquisa` vazia ou
        `orgao_julgador` sem `comarca`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Nome fora do formulário, ou de mais de um código.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Página que falha depois de outra baixada;
        `.resultado` traz as anteriores.
  * [**CaptchaEsgotadoError**](excecoes.html.md#juscraper.core.exceptions.CaptchaEsgotadoError) – O portal recusou o captcha em todas as tentativas.
  * [**TxtcaptchaAusenteError**](excecoes.html.md#juscraper.core.exceptions.TxtcaptchaAusenteError) – O pacote opcional `txtcaptcha` não está instalado.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – A resposta não é a lista de resultados, ou
        uma página dentro do total vem vazia ou repetida.
* **Retorna:**
  Uma linha por arquivo, com o juiz em `relator` e a chave do arquivo
  : em `id_sentenca`; `tipo_documento` é o que o portal escreve,
    como `Sentença` ou `Conclusão`. `data_julgamento`,
    `classe`, `assunto`, `orgao_julgador` e `inteiro_teor` saem
    vazias, porque a lista não as traz.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjmg = jus.scraper("tjmg")
>>> df = tjmg.cjpg("dano moral", paginas=1, data_publicacao_inicio="2016-03-01",
...                data_publicacao_fim="2016-03-31")
```

#### baixar_sentenca(id_sentenca, diretorio=None)

Baixa o arquivo de uma sentença da busca, em PDF ou em HTML, sem captcha.

O portal guarda a sentença como o sistema de origem a gravou. O arquivo
que já está no destino volta sem pedido.

* **Parâmetros:**
  * **id_sentenca** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `id_sentenca` do [`cjpg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjpg). O número do
    processo não serve.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjmg.client.TJMGScraper.download_path). O
    arquivo vai para `<diretorio>/sentencas/<id_sentenca>.pdf` (ou
    `.html`).
* **Levanta:**
  * **EntradaInvalidaError** – `id_sentenca` vazio ou fora da forma da
        coluna; antes do pedido. Subclasse de `ValueError`.
  * **ArquivoIndisponivelError** – O portal respondeu sem o arquivo; nada é
        gravado. Acontece com parte das sentenças antigas, também no
        navegador.
* **Retorna:**
  Caminho do arquivo gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjmg = jus.scraper("tjmg")
>>> df = tjmg.cjpg("dano moral", paginas=1, data_publicacao_inicio="2016-03-01",
...                data_publicacao_fim="2016-03-31")
>>> caminho = tjmg.baixar_sentenca(df["id_sentenca"].iloc[0])
```

#### baixar_sentencas(cjpg, diretorio=None, `*`, retomada=None)

Baixa o arquivo da sentença de cada linha da busca; ver [`baixar_sentenca()`](#juscraper.courts.tjmg.client.TJMGScraper.baixar_sentenca).

Um pedido por linha, a `sleep_time` segundos ou mais do anterior. A
falha de uma linha não interrompe o lote.

* **Parâmetros:**
  * **cjpg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjpg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjpg), ou tabela com a coluna `id_sentenca`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjmg.client.TJMGScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: cada linha vai para ela assim
    que baixada, e repetir a chamada pede só as que faltam, que
    falharam por motivo passageiro ou cujo arquivo não está mais no
    caminho gravado.
* **Levanta:**
  * **pydantic.ValidationError** – `cjpg` que não é `DataFrame`, ou
        `diretorio` ou `retomada` de tipo errado; nada é pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra tabela.
* **Retorna:**
  As linhas da entrada com `caminho_sentenca` (`None` na falha) e
  : `motivo_falha`: `entrada_invalida` (sem pedido), `nao_pdf`
    (o portal respondeu sem o arquivo) ou um motivo de rede de
    `MOTIVOS_FALHA`, num
    `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` ou
    `erro_de_gravacao` encerra o lote, e as linhas seguintes saem
    com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjmg = jus.scraper("tjmg")
>>> df = tjmg.cjpg("dano moral", paginas=1, data_publicacao_inicio="2016-03-01",
...                data_publicacao_fim="2016-03-31")
>>> df = tjmg.baixar_sentencas(df, diretorio="tjmg", retomada="tjmg_sentencas")
```

#### cposg_download(id_cnj, \*\*kwargs)

Baixa o HTML de resultado e de partes de cada processo, com os argumentos de [`cposg()`](#juscraper.courts.tjmg.client.TJMGScraper.cposg).

* **Retorna:**
  Um dicionário por número, na ordem, que [`cposg_parse()`](#juscraper.courts.tjmg.client.TJMGScraper.cposg_parse) lê –     `id_cnj`, `resultado` (HTML ou `None`; de vários números, a
  parte de cada um na página pedida para todos), `partes`
  (`{número TJMG: HTML ou None}`), `motivo_falha` (da página de
  resultado) e `motivo_falha_partes` (`{número TJMG: motivo}`).
  Com `retomada`, a pasta.
* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[dict](https://docs.python.org/3/builtins/stdtypes.html#dict)] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cposg_parse(raw)

Lê a saída de [`cposg_download()`](#juscraper.courts.tjmg.client.TJMGScraper.cposg_download), sem aviso (ele sai no download).

* **Parâmetros:**
  **raw** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*dict*](https://docs.python.org/3/builtins/stdtypes.html#dict) *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`cposg_download()`](#juscraper.courts.tjmg.client.TJMGScraper.cposg_download), ou a pasta de `retomada`.
* **Retorna:**
  Uma linha por recurso, como em [`cposg()`](#juscraper.courts.tjmg.client.TJMGScraper.cposg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cposg(id_cnj, \*\*kwargs)

Consulta processos de 2º grau do TJMG, com partes e advogados; uma linha por recurso.

Usa a consulta pública de 2ª instância (`www4.tjmg.jus.br/juridico/sf`).
Em parte do dia, o portal pede o captcha do [`cjsg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg), que o
raspador resolve com o `txtcaptcha` (extra `[captcha]`). Os recursos
de até 20 números vêm num pedido, refeito um número por vez se falhar; as
partes, num pedido por recurso.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ (20 dígitos), que traz todos os recursos vinculados, ou
    número TJMG (17 dígitos, como `"1.0000.26.408376-7/001"`, a
    coluna `processo_interno` do [`cjsg()`](#juscraper.courts.tjmg.client.TJMGScraper.cjsg)), que traz só
    aquele. Máscara opcional.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcposgtjmg) de `InputCPOSGTJMG`.
    Na `retomada`, `nao_encontrado` não é pedido de novo.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Argumento desconhecido.
  * **ValidationError** – Número sem 17 nem 20 dígitos.
  * [**TxtcaptchaAusenteError**](excecoes.html.md#juscraper.core.exceptions.TxtcaptchaAusenteError) – O portal pede o captcha e o `txtcaptcha`
        não está instalado.
* **Retorna:**
  Uma linha por recurso; `partes` é uma lista de dicts com `tipo`,
  : `nome`, `baixa` e `advogados`, e cada advogado, um dict com
    `oab` (`None` quando ausente) e `nome`. O número sem recurso
    sai numa linha só com `id_cnj` e `motivo_falha`
    (`MOTIVOS_FALHA`). Recurso com
    `partes=None` e `motivo_falha` teve a página de partes
    falhando; sem motivo, está em segredo de justiça
    (`segredo_justica=True`). `documento_origem` é de onde o
    recurso veio, como o portal escreve: o CNJ do processo, o número
    antigo dele ou o número TJMG de outro recurso. `principal` diz
    se a página traz a marca “Principal”, que sai em todo recurso de
    que outro dependa (`None` em segredo de justiça).
* **Avisos:**
  * **\`\`UserWarning\`\`** – Consulta que falhou, número que o portal não tem ou
  * **página de resultado fora do formato, com a contagem e os três**
  * **primeiros números. Com o captcha falhando em 3 páginas seguidas, o**
  * **lote para, as páginas seguintes saem \`\`captcha_esgotado\`\` e o aviso**
  * **diz quantas ficaram sem consulta. O HTTP 401 que persiste depois do**
  * **captcha aceito conta como falha de captcha; a falha de rede na imagem**
  * **ou na validação do captcha conta como falha de rede e não para o lote.**
  * **Com a consulta fora do ar, o que o portal diz acontecer todo dia das**
  * **23h às 3h, o lote para na primeira página que esgota as tentativas, e**
  * **o aviso diz isso.**
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjmg = jus.scraper("tjmg")
>>> df = tjmg.cposg("5000344-57.2025.8.13.0461")
>>> advs = df.explode("partes").dropna(subset=["partes"])
```

#### vinculos(processos, `*`, retomada=None)

Lista os processos ligados a cada número, lidos da consulta de 2º grau: os recursos e o principal deles.

Pede só a página de resultado do [`cposg()`](#juscraper.courts.tjmg.client.TJMGScraper.cposg), sem as de partes, a de
até 20 números num pedido; o pedido que falha é refeito um número por
vez. Nada é inferido por partes ou assunto. O que corre só
no 1º grau, como o cumprimento de sentença, não aparece. Segue um nível
só: para os embargos de um agravo que tem número próprio, chame de novo
com o número do agravo.

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ (20 dígitos) ou coleção deles; o repetido é
    consultado uma vez. O número TJMG, de 17 dígitos, não serve aqui.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, como no [`cposg()`](#juscraper.courts.tjmg.client.TJMGScraper.cposg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `processos` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * **pydantic.ValidationError** – Quando o número solto é inválido, antes
        de qualquer pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Quando `retomada` guarda outra busca, está
        corrompida, tem arquivos alheios ou é usada por outra
        execução, antes de qualquer pedido. Subclasse de `ValueError`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, quando um bloqueio para o lote
        com número por consultar; `.resultado` traz a tabela da pasta.
  * [**TxtcaptchaAusenteError**](excecoes.html.md#juscraper.core.exceptions.TxtcaptchaAusenteError) – O portal pede o captcha e o `txtcaptcha`
        não está instalado.
* **Retorna:**
  Uma linha por vínculo, com as mesmas colunas em todo tribunal; todo
  : número pedido aparece. `situacao` é `vinculado` ou
    `nao_informado`, quando a consulta não respondeu (o motivo
    fica em `motivo_falha`) ou a página só traz o próprio
    processo; nunca `sem_vinculo`, que o portal não declara.
    `sentido` é `derivado`, no recurso com o número pedido ou
    cujo “Documento Origem” é ele; `principal`, no processo de
    origem do agravo ou de outro que tem número próprio do
    tribunal; ou `relacionado`, quando a busca lista o processo de
    outro número sem dizer a origem (o segredo de justiça).
    `tipo` é `recurso`, `cumprimento` ou `outro`, só pela
    classe. `processo_vinculado` é o CNJ do outro processo, ou o
    número antigo do principal, se a página só traz esse. O recurso
    com o número pedido traz esse mesmo número e se distingue por
    `id_vinculado`, o número TJMG (`1.0000.26.149284-7/001`).
    `relacao` é o campo da página, com o tipo do
    documento de origem, e `data`, a do cadastramento. As falhas
    saem também num `UserWarning`. Com a consulta fora do ar (o
    portal diz que todo dia, das 23h às 3h), o lote para, e o aviso
    diz isso.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjmg = jus.scraper("tjmg")
>>> df = tjmg.vinculos("5000344-57.2025.8.13.0461")
>>> df[["sentido", "tipo", "id_vinculado", "classe"]]
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjmg.schemas.InputCJSGTJMG

Base: `SearchBase`, `DataJulgamentoMixin`, `DataPublicacaoMixin`, `AutoChunkMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJMGScraper.cjsg()`; o download troca os nomes pelos códigos do formulário.

#### *field* base *: BaseCJSG* *= 'acordaos'*

Qual busca do portal: os acórdãos do 2º grau, as decisões monocráticas, as decisões da Vice-Presidência, as das turmas recursais (quase nada desde 2023) ou as das turmas recursais no PJe. Cada uma tem os seus filtros; o que ela não tem é recusado.

#### *field* modo_busca *: ModoBusca* *= 'todas'*

Fora dos acórdãos: `todas` as palavras, `qualquer` uma delas (não no PJe) ou a `frase` exata.

#### *field* numero_processo *: Annotated[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None), NumeroDeProcessoConferido(), AfterValidator(cnj_formatado)]* *= None*

Número CNJ, com ou sem a máscara: traz todos os acórdãos do processo. É outra pesquisa do portal, que não aceita termo nem outro filtro; passe `pesquisa=""`. `tamanho_pagina` e `auto_chunk` não têm efeito nela.

#### *field* comarca *: UmNome* *= None*

Só nas turmas recursais: nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `Uberlândia`.

#### *field* pesquisar_por *: Literal['ementa', 'acordao']* *= 'ementa'*

`acordao` busca no inteiro teor.

#### *field* order_by *: Literal[0, 1, 2, '0', '1', '2']* *= 2*

`2` data de julgamento, `1` data de publicação, `0` precisão.

#### *field* tamanho_pagina *: Literal[10, 20, 50]* *= 50*

Decisões por página. O padrão, o máximo do portal, poupa pedidos e captchas; para uma amostra pequena, use `10` com `paginas=1`.

#### *field* orgao_julgador *: NomeOuLista* *= None*

Nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `1ª CÂMARA CÍVEL`; a lista traz os de qualquer um. Nas turmas recursais, um só, da `comarca` informada; as outras bases não o têm.

#### *field* relator *: NomeOuLista* *= None*

Nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), ou como na coluna `relator`, com ou sem `Des.(a)`, como `Newton Teixeira Carvalho`; sem `(JD Convocado)`, traz também a opção com ele. Fora dos acórdãos, um só, e o nome com mais de uma opção é recusado.

#### *field* classe *: NomeOuLista* *= None*

Nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como na coluna `tipo_ato` (`Apelação Cível`).

#### *field* assunto *: NomeOuLista* *= None*

Caminho, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `CIVIL > Responsabilidade Civil > Indenização por Dano Moral`, ou só o último nível, se ele não se repete.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.courts.tjmg.schemas.InputBaixarAcordaosTJMG

Base: `InputBaixarDoCjsgBase`

Filtros de `TJMGScraper.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*

### *pydantic model* juscraper.courts.tjmg.schemas.InputCJPGTJMG

Base: `SearchBase`, `DataPublicacaoMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJMGScraper.cjpg()`; a data é a da publicação, a única que o portal filtra.

#### *field* modo_busca *: ModoBusca* *= 'todas'*

`todas` as palavras, `qualquer` uma delas ou a `frase` exata.

#### *field* tamanho_pagina *: Literal[10, 20, 50]* *= 50*

Sentenças por página. O padrão, o máximo do portal, poupa pedidos e captchas; para uma amostra pequena, use `10` com `paginas=1`.

#### *field* comarca *: UmNome* *= None*

Nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `Uberlândia`.

#### *field* orgao_julgador *: UmNome* *= None*

Nome da vara, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), depois de escolhida a `comarca`, que o formulário exige.

#### *field* relator *: UmNome* *= None*

Nome do juiz, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), ou como na coluna `relator`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.courts.tjmg.schemas.InputBaixarSentencasTJMG

Base: `DiretorioMixin`, `RetomadaMixin`

Filtros de `TJMGScraper.baixar_sentencas()`.

#### *field* cjpg *: TabelaDeEntrada* *[Required]*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

### *pydantic model* juscraper.courts.tjmg.schemas.InputCPOSGTJMG

Base: `CnjInputBase`, `RetomadaMixin`

Filtros de `TJMGScraper.cposg()`.

#### *field* id_cnj *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], IDS_CNJ_DO_LOTE, NumeroDeProcessoConferido(DIGITOS_TJMG), ImpressaoNaIdentidade()]* *[Required]*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

### *pydantic model* juscraper.schemas.consulta.InputVinculos

Base: `RetomadaMixin`

Filtros de `vinculos()` e do `vinculos` dos demais.

#### *field* processos *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], replace(IDS_CNJ_DO_LOTE, recusa=Recusa('processos deve ser um número CNJ ou uma coleção deles', coluna='id_cnj')), NumeroDeProcessoConferido(), ImpressaoNaIdentidade()]* *[Required]*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
