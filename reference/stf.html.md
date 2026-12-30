# STF: `STFScraper`

Referência completa do raspador do STF. Para uma visão geral, com exemplos e imagens do site, veja a [página do STF](../tribunais/stf.html.md).

### *class* juscraper.courts.stf.client.STFScraper

Base: `AudienciasSTFMixin`, `AcompanhamentoSTFMixin`, `PublicacoesMixin`

Raspador do STF: jurisprudência, PDFs dos acórdãos, acompanhamento, peças, audiências e publicações.

#### \_\_init_\_(waf_token=None, `*`, sleep_time=1.0, download_path=None, \*\*kwargs)

Cria o raspador.

* **Parâmetros:**
  * **waf_token** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Cookie `aws-waf-token` da busca de jurisprudência, já obtido (as
    peças e os PDFs dos acórdãos ficam noutro endereço e não o usam). Sem ele, as buscas vão
    sem cookie; se o WAF desafiar, o raspador obtém um com o Playwright
    (extra `juscraper[navegador]`) e o renova a cada novo desafio.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Intervalo mínimo, em segundos, entre o fim de um pedido
    e o começo do seguinte.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta dos acórdãos e das peças baixados; `None` usa uma temporária.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Repassados a `HTTPScraper`
    (`politica`); nome desconhecido levanta `TypeError`.
* **Tipo de retorno:**
  None

#### baixar_documento_audiencia(url_documento, diretorio=None)

Baixa um documento de audiência pública, o de uma linha do [`listar_audiencias()`](#juscraper.courts.stf.client.STFScraper.listar_audiencias).

O arquivo que já está no destino volta sem pedido.

* **Parâmetros:**
  * **url_documento** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – A coluna `url_documento` do [`listar_audiencias()`](#juscraper.courts.stf.client.STFScraper.listar_audiencias).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.stf.client.STFScraper.download_path). O
    arquivo vai para `<diretorio>/audiencias/`, em PDF ou, em alguns dos
    antigos, em DOCX.
* **Levanta:**
  * **EntradaInvalidaError** – Endereço que não é de documento de audiência,
        como a célula vazia; antes do pedido. Subclasse de `ValueError`.
  * **DocumentoIndisponivelError** – O STF respondeu sem o arquivo; nada é gravado.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O portal recusou o pedido.
* **Retorna:**
  Caminho do arquivo gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> audiencias = stf.listar_audiencias()
>>> caminho = stf.baixar_documento_audiencia(audiencias["url_documento"].dropna().iloc[0])
```

#### baixar_documentos_audiencias(audiencias, diretorio=None, `*`, retomada=None)

Baixa o documento de cada linha do [`listar_audiencias()`](#juscraper.courts.stf.client.STFScraper.listar_audiencias); ver [`baixar_documento_audiencia()`](#juscraper.courts.stf.client.STFScraper.baixar_documento_audiencia).

Baixa todas as linhas que recebe: filtre antes a tabela pelos
documentos que quer. A falha de uma linha não interrompe o lote.

* **Parâmetros:**
  * **audiencias** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`listar_audiencias()`](#juscraper.courts.stf.client.STFScraper.listar_audiencias), inteira ou filtrada, ou tabela com a
    coluna `url_documento`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.stf.client.STFScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: repetir a chamada pede só as
    linhas que faltam, que falharam por motivo passageiro ou cujo
    arquivo não está mais no caminho gravado.
* **Levanta:**
  * **pydantic.ValidationError** – `audiencias` que não é `DataFrame`, ou
        `diretorio` ou `retomada` de tipo errado; nada é pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra tabela.
* **Retorna:**
  As linhas da entrada com `caminho_documento` (`None` na falha) e
  : `motivo_falha`: `entrada_invalida` (linha sem `url_documento` ou de outro formato),
    `nao_pdf` (o STF respondeu sem o arquivo) ou um motivo de rede de
    `MOTIVOS_FALHA`, num `UserWarning` ao
    fim. O primeiro `bloqueio_anti_bot` ou `erro_de_gravacao` encerra o
    lote, e as linhas seguintes saem com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> audiencias = stf.listar_audiencias()
>>> da_adi = audiencias[audiencias["processos"].apply(lambda processos: "ADI 4650" in processos)]
>>> da_adi = stf.baixar_documentos_audiencias(da_adi, diretorio="stf")
```

#### consultar_processos(processos, abas=None, `*`, retomada=None)

Consulta o acompanhamento processual de cada processo no portal do STF.

Cada processo custa um pedido pelo cabeçalho, um por aba e, para quem
vem por classe e número, mais um para achar o incidente: quatro, no
padrão. Peça só as abas de que precisa.

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *None* *]*) – Classe e número (`"ADI 4277"`) ou o incidente, o número
    interno do STF que aparece no endereço do processo no portal
    (`"1480210"`), ou uma coleção deles.
  * **abas** ([*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'informacoes'* *,*  *'partes'* *,*  *'andamentos'* *,*  *'decisoes'* *,*  *'deslocamentos'* *]*  *|* *list* *[* *~typing.Literal* *[* *'informacoes'* *,*  *'partes'* *,*  *'andamentos'* *,*  *'decisoes'* *,*  *'deslocamentos'* *]* *]*  *|* *None*) – As abas a trazer: `informacoes`, `partes`, `andamentos`,
    `decisoes` e `deslocamentos`, uma ou várias. `None` traz
    `partes` e `andamentos`; `[]`, só o cabeçalho.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: repetir a chamada pede só os
    processos que faltam ou que falharam por motivo passageiro.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `processos` que não é texto nem coleção.
  * **ValidationError** – Aba que não existe.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra coleta.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, o bloqueio do portal com processos por pedir.
* **Retorna:**
  Um dicionário de tabelas, ligadas por `processo` e `incidente`. `processos`
  : tem uma linha por processo pedido, com `classe`, `id_cnj` (o número único),
    `relator`, `relator_acordao`, `relator_ultimo_incidente`, `ultimo_incidente`,
    `meio`, `publicidade`, `marcadores` e `motivo_falha`. A aba
    `informacoes` acrescenta a ela `assunto`, `data_protocolo`, `orgao_origem`,
    `origem`, `numero_origem`, `volumes`, `folhas` e `apensos`. Cada outra aba
    é uma tabela: `partes` (`tipo`, `nome` e `oab`; o advogado é uma linha, depois
    da parte), `andamentos` e `decisoes` (`data`, `movimento`, `julgador`,
    `observacao`, `invalido`, para o andamento que o portal risca, e `documentos`, com
    `titulo` e `url`; o portal corta em cerca de 1.000 caracteres a `observacao` de
    alguns julgamentos, e o texto inteiro está no documento) e `deslocamentos`
    (`destino`, `remetente`, `data_envio`, `data_recebimento` e `guia`).
    A aba que não foi pedida não entra no dicionário. O dado que o portal não traz sai
    vazio. O processo que falha, mesmo que numa aba só, sai apenas em `processos`, com
    `motivo_falha`, num `UserWarning` ao fim.
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)]

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> tabelas = stf.consultar_processos(["ADI 4277", "Rcl 11000"])
>>> partes = tabelas["partes"]
>>> amici = partes[partes["tipo"].str.startswith("AM. CURIAE")]
```

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Diretório de download; sem caminho informado, um temporário criado na primeira leitura.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### listar_audiencias()

Lista as audiências públicas do STF, desde a primeira, de 2007, com os arquivos de cada uma.

A lista vem inteira, num pedido por página de 20 audiências: eram três
em 27/12/2026, com 52 audiências.

* **Levanta:**
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O portal respondeu outra página.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O portal recusou o pedido.
* **Retorna:**
  Uma linha por documento, da audiência mais nova à mais antiga; a audiência
  : sem documento sai numa linha com `documento` e `url_documento` vazios.
    `numero`, `titulo`, `data_inicio`, `data_fim` (o período que o portal
    informa, que pode começar antes da audiência), `ministro` (quem a convocou),
    `processos` (como `["ADI 4650"]`), `incidentes` (o número interno
    deles, que `consultar_processos` e `listar_pecas` aceitam) e `descricao`, o texto
    da página, se repetem em cada documento. `ministro` e `processos` saem
    desse texto; o que ele não diz fica vazio.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> audiencias = stf.listar_audiencias()
>>> transcricoes = audiencias[audiencias["documento"].str.contains("Transcri", na=False)]
```

#### listar_estatisticas(serie='movimento')

Lista as estatísticas oficiais do STF por ano, uma série por chamada, num pedido só.

* **Parâmetros:**
  **serie** ([*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'movimento'* *,*  *'classes'* *,*  *'controle_concentrado'* *]*) – `movimento` traz os processos recebidos, distribuídos e julgados
  e os acórdãos publicados desde 1940; `classes`, os processos de cada
  classe, de 1990 a 2020; `controle_concentrado`, as ADI, ADC, ADO e
  ADPF autuadas, baixadas e decididas desde 1988, e o resultado das
  decisões finais desde 2000.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Os números são os que o STF publicou, sem conta nem correção, e cada série
tem limites próprios, descritos na [página do STF](../stf.html): o arquivo do
movimento não traz 2020 a 2023, e as séries não batem entre si. O mesmo
raspador não baixa de novo o arquivo que já baixou.

* **Levanta:**
  * **ValidationError** – `serie` que não existe.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O site respondeu outra coisa no lugar do arquivo,
        o arquivo mudou de formato ou uma soma dele não confere.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – O arquivo não está mais no endereço.
* **Retorna:**
  *Uma linha por número* –

  `ano`, `indicador` (`recebidos`,
  : `distribuidos`…), `classe` (vazia em `movimento`),
    `resultado` (só em `decisoes_finais_por_resultado`), `n` e
    `ano_em_curso`, que é `True` no ano que ainda corria quando o STF
    gerou o arquivo e por isso está incompleto. O número que o STF deixou
    em branco não tem linha.
* **Parâmetros:**
  **serie** ([*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'movimento'* *,*  *'classes'* *,*  *'controle_concentrado'* *]*)
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> movimento = stf.listar_estatisticas()
>>> movimento.pivot(index="ano", columns="indicador", values="n")
```

#### listar_informativos()

Lista os julgados de todos os Informativos do STF, desde o nº 1, de agosto de 1995.

Vem da planilha que o STF publica, num pedido só (cerca de 9 MB). O mesmo
raspador não a baixa de novo; para ver um informativo que saiu depois,
crie outro. Os filtros ficam por conta do pandas, como no exemplo.

* **Levanta:**
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O site respondeu outra coisa no lugar da planilha,
        ou ela mudou de formato.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – O arquivo não está mais no endereço.
* **Retorna:**
  *Uma linha por julgado, do informativo mais novo para o mais antigo* –     `informativo` (o número), `processo` (`"ADI 2945"`), `classe`,
  `numero`, `incidente_julgamento` (`AgR`, `MC`), `uf`,
  `data_julgamento`, `relator`, `relator_acordao`,
  `orgao_julgador`, `tipo_julgamento` (`Presencial` ou
  `Virtual`), `situacao_julgamento`, `titulo`, `tese`,
  `resumo`, `noticia`, `noticia_completa`, `ramo_direito`,
  `materia`, `repercussao_geral`, `tema_repercussao_geral`,
  `legislacao`, `ods`, `covid_19` e `observacao`. O mesmo
  processo aparece em mais de uma linha quando saiu em mais de um
  informativo. `resumo` só há nos mais novos.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> informativos = stf.listar_informativos()
>>> penais = informativos[informativos["ramo_direito"].str.contains("Direito Penal", na=False)]
```

#### listar_noticias(pesquisa=None, paginas=None, \*\*kwargs)

Lista as notícias do portal do STF, com o texto inteiro, da mais nova para a mais antiga.

O portal tem notícias desde 22/01/2001: eram 65.550 em 27/12/2026, em páginas
de 100. Sem termo nem período, são mais de 650 pedidos.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Palavras seguidas a procurar no título, no resumo e no texto
    (`"ADI 3510"` acha `"(ADI) 3510"` e `"ADI 3.510"`). O portal
    acha as notícias com as palavras em qualquer lugar, e o método tira
    as que não as têm seguidas. `None` traz todas.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based da busca do portal; com `pesquisa`, cada
    uma pode dar menos de 100 linhas. `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistarnoticiasstf) de `InputListarNoticiasSTF`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data ilegível ou início depois do fim.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem a lista de notícias.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Resposta sem a contagem, ou página dentro do
        total vazia ou repetida.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página lida; `.resultado`
        traz as notícias baixadas, com as que `pesquisa` tiraria.
* **Retorna:**
  *Uma linha por notícia* –

  `id_noticia`, `data_publicacao`,
  : `data_hora_publicacao`, `titulo`, `resumo` (vazio em boa parte
    delas), `texto` (um parágrafo por linha) e `url`. A agenda do
    presidente saía como notícia e vem junto.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> df = stf.listar_noticias("ADI 3510")
>>> maio = stf.listar_noticias(data_publicacao_inicio="01/05/2008", data_publicacao_fim="31/05/2008")
```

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

#### listar_decisoes(pesquisa=None, paginas=None, \*\*kwargs)

Lista os acórdãos da busca de jurisprudência do STF ou, com `base="decisoes"`, as decisões monocráticas.

Cada chamada traz uma das duas bases. Para saber quantos documentos há em
cada uma, use [`contar_decisoes()`](#juscraper.courts.stf.client.STFScraper.contar_decisoes).

Uma linha pode valer por várias decisões: o portal junta as iguais na linha
de um dos processos e lista as outras “no mesmo sentido”. `n_decisoes` diz
quantas são, e `processos_mesmo_sentido`, os outros processos, que não têm
linha própria; um `LinhaComVariasDecisoesWarning` (subclasse de
`UserWarning`) avisa quando há linhas assim.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termos na sintaxe do portal: `$` como curinga
    (`terceiriz$`), `ou` como disjunção, `AND`/`NOT` e aspas do
    Elasticsearch. A distância entre palavras vai como `"direito saúde"~3`;
    `adj3` e `prox1`, da pesquisa antiga, dão zero. `None` busca tudo o que os filtros selecionam.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas. A página repetida
    sai uma vez só, e a além do total vai para o log, sem requisição.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistardecisoesstf) de `InputListarDecisoesSTF`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Com `paginas=None`, a busca acima do teto de 10.000 é dividida em
janelas de data disjuntas, e o resultado traz todas as linhas ou levanta
erro. A coleta compara contagens e IDs, sem garantir snapshot:
alteração que conserva o total pode passar. A `retomada` grava cada
página e cada janela num banco SQLite; não pede de novo a janela
concluída, e a incompleta é contada de novo e continua de onde parou ou,
se a contagem mudou, recomeça na página 1 com `UserWarning`.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página além do teto, dia acima do teto, contagem inexata
        ou alterada, IDs inválidos.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra busca, com o banco
        corrompido, com outros arquivos ou com IDs repetidos entre
        janelas concluídas; nunca é sobrescrita.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, a coleta que para com alguma
        página gravada; `.resultado` traz o que está na pasta, e o erro
        original fica em `__cause__`.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Corpo da busca sem JSON (manutenção ou
        proxy) depois das tentativas do perfil `cjsg`, ou JSON que não
        é objeto.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Objeto JSON da busca sem `result` (corpo de
        erro).
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – A API recusa a busca (403 com `detail`, como o
        limite de documentos por consulta).
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – Resposta parcial por timeout ou shards falhos.
  * [**WafChallengeError**](excecoes.html.md#juscraper.core.exceptions.WafChallengeError) – O WAF desafia de novo logo depois da renovação do
        cookie `aws-waf-token`, ou o cookie não pôde ser obtido.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O WAF desafia e o Playwright não está instalado.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.
* **Retorna:**
  Uma linha por documento. A `ementa` só vem nos acórdãos; o texto
  : inteiro das monocráticas sai em `decisao_texto`. O dos acórdãos
    (ementa, relatório, votos e extrato de ata) sai em
    `inteiro_teor`, salvo com `incluir_inteiro_teor=False`; é
    `None` em quase todos os julgados até 2011, de que o índice do
    STF não tem o texto; [`baixar_acordaos()`](#juscraper.courts.stf.client.STFScraper.baixar_acordaos) baixa o PDF deles.
    `n_decisoes` conta a decisão da linha e as da lista “no mesmo
    sentido”, e `processos_mesmo_sentido` traz a classe, o número e
    o incidente de cada uma da lista. O restante do `_source` da
    API sai com o nome dela.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> acordaos = stf.listar_decisoes("pejotização", paginas=1, tamanho_pagina=50)
>>> monocraticas = stf.listar_decisoes("pejotização", base="decisoes", classe="Rcl",
...                                    paginas=1, data_publicacao_fim="20/08/2023")
```

#### contar_decisoes(pesquisa=None, \*\*kwargs)

Conta os resultados de uma busca, separados por tipo de documento, numa requisição só.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termos na sintaxe do portal, como em [`listar_decisoes()`](#juscraper.courts.stf.client.STFScraper.listar_decisoes).
    `None` conta tudo o que os filtros selecionam.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcontardecisoesstf) de `InputContarDecisoesSTF`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, inclusive `base`, porque a contagem traz
        todas.
  * **ValidationError** – Filtro inválido.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Corpo da busca sem JSON (manutenção ou
        proxy) depois das tentativas do perfil `cjsg`, ou JSON que não
        é objeto.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Objeto JSON da busca sem `result` (corpo de
        erro) ou sem a contagem de algum tipo.
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – A API recusa a busca (403 com `detail`).
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – Resposta parcial por timeout ou shards falhos.
  * [**WafChallengeError**](excecoes.html.md#juscraper.core.exceptions.WafChallengeError) – O WAF desafia de novo logo depois da renovação do
        cookie `aws-waf-token`, ou o cookie não pôde ser obtido.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O WAF desafia e o Playwright não está instalado.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.
* **Retorna:**
  *Quantos documentos há de cada tipo* –

  `acordaos`, `decisoes` (as
  : monocráticas), `sumulas` e `informativos`. Os dois primeiros
    nomes são os valores de `base` em [`listar_decisoes()`](#juscraper.courts.stf.client.STFScraper.listar_decisoes), que
    não lista súmulas nem informativos. As súmulas não têm classe, nem
    os informativos, data de publicação: com esses filtros, saem `0`.
    Documento não é decisão: o portal junta decisões iguais num só, e
    a contagem fica abaixo do número de decisões. Para somá-las, use
    `n_decisoes` de [`listar_decisoes()`](#juscraper.courts.stf.client.STFScraper.listar_decisoes).
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [int](https://docs.python.org/3/builtins/functions.html#int)]

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> n = stf.contar_decisoes("pejotização")
>>> n["acordaos"], n["decisoes"]
```

#### listar_facetas(pesquisa=None, \*\*kwargs)

Conta os acórdãos ou as monocráticas de uma busca por classe, ministro, UF e órgão, numa requisição só.

São os números que o portal mostra ao lado dos filtros.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termos na sintaxe do portal, como em [`listar_decisoes()`](#juscraper.courts.stf.client.STFScraper.listar_decisoes).
    `None` conta tudo o que os filtros selecionam.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistarfacetasstf) de `InputListarFacetasSTF`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Corpo da busca sem JSON (manutenção ou
        proxy) depois das tentativas do perfil `cjsg`, ou JSON que não
        é objeto.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Objeto JSON da busca sem `result` (corpo de
        erro).
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – A API recusa a busca (403 com `detail`).
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – Resposta parcial por timeout ou shards falhos.
  * [**WafChallengeError**](excecoes.html.md#juscraper.core.exceptions.WafChallengeError) – O WAF desafia de novo logo depois da renovação do
        cookie `aws-waf-token`, ou o cookie não pôde ser obtido.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O WAF desafia e o Playwright não está instalado.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.
* **Retorna:**
  Colunas `faceta`, `valor` e `n`. A primeira linha é
  : `faceta="total"`, com `valor=None`; as demais são os baldes das agregações do portal
    (`base`, `ministro_facet`, classe, UF, órgão julgador e
    indicadores). Com `classe`, a faceta de classe ignora o próprio
    filtro, como no portal. A soma de `ministro_facet` pode passar
    do total: uma decisão pode ter mais de um ministro.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> facetas = stf.listar_facetas("pejotização")
>>> facetas[facetas["faceta"] == "ministro_facet"]
```

#### baixar_acordaos(decisoes, diretorio=None, `*`, retomada=None)

Baixa o PDF do inteiro teor de cada linha do [`listar_decisoes()`](#juscraper.courts.stf.client.STFScraper.listar_decisoes).

Serve sobretudo aos julgados até 2011, em geral sem a coluna
`inteiro_teor`. O PDF deles costuma ser a imagem das páginas, sem
texto que se copie: lê-lo por programa pede OCR, que o juscraper não
faz.

Baixa todas as linhas que recebe, um download por acórdão: filtre antes a
tabela (para um acórdão só, passe uma linha: `df.head(1)`). A linha
cujo PDF já está em `diretorio` não faz pedido, e a falha de uma linha
não interrompe o lote.

Nos acórdãos antigos, o endereço só diz a classe e o número: dois
acórdãos de mesma classe no mesmo processo (dois `ACO 312 AgR`)
recebem o mesmo PDF, que é de um deles. Um `UserWarning` diz quais
são, quando a tabela traz os dois e a coluna `id`.

* **Parâmetros:**
  * **decisoes** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`listar_decisoes()`](#juscraper.courts.stf.client.STFScraper.listar_decisoes), inteira ou filtrada, ou
    tabela com a coluna `inteiro_teor_url`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.stf.client.STFScraper.download_path). O
    PDF vai para `<diretorio>/acordaos/<classe>_<numero>.pdf` ou,
    nos endereços com o id do documento, `<id>.pdf`.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: repetir a chamada pede só as
    linhas que faltam, que falharam por motivo passageiro ou cujo
    PDF não está mais no caminho gravado.
* **Levanta:**
  * **pydantic.ValidationError** – `decisoes` que não é `DataFrame`, ou
        `diretorio` ou `retomada` de tipo errado; nada é pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra tabela.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, o bloqueio do WAF com linhas por pedir.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O Playwright não está instalado (extra `juscraper[navegador]`).
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Falta o Chromium: rode `playwright install chromium`.
* **Retorna:**
  As linhas da entrada com `caminho_acordao` (`None` na falha) e
  : `motivo_falha`: `entrada_invalida` (linha sem `inteiro_teor_url` ou de
    monocrática), `nao_pdf` ou um motivo de rede de
    `MOTIVOS_FALHA`, num `UserWarning` ao fim. O
    primeiro `bloqueio_anti_bot` ou `erro_de_gravacao` encerra o lote, e as linhas
    seguintes saem com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> df = stf.listar_decisoes("aborto", data_julgamento_fim="31/12/2011", paginas=1)
>>> df = stf.baixar_acordaos(df[df["inteiro_teor"].isna()].head(5), diretorio="stf")
```

#### listar_pecas(processos, `*`, retomada=None)

Lista as peças dos autos eletrônicos de cada processo, com o título que o STF dá a elas.

Um pedido por processo, e mais um para achar o incidente de quem vem
por classe e número. Para baixar, filtre a tabela pelo título e passe-a a
[`baixar_pecas()`](#juscraper.courts.stf.client.STFScraper.baixar_pecas).

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *None* *]*) – Classe e número (`"ADI 3220"`) ou o incidente, o número
    interno do STF que aparece no endereço do processo no portal
    (`"2224694"`), ou uma coleção deles.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: repetir a chamada pede só os
    processos que faltam ou que falharam por motivo passageiro.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `processos` que não é texto nem coleção.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra coleta.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, o bloqueio do WAF com processos por pedir.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O Playwright, que obtém o cookie do WAF, não está
        instalado (extra `juscraper[navegador]`).
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.
* **Retorna:**
  *Uma linha por peça, na ordem dos autos* –

  `processo`, `incidente`,
  : `grupo` (a petição avulsa, o protocolo ou o incidente em que ela está,
    `None` nas do próprio processo), `titulo`, `situacao`, `id_peca` e
    `url_peca`. A `situacao` é `disponivel`, `excluida` (o STF tirou o
    documento; muitas vezes há outro de mesmo título) ou `indisponivel` (o
    portal diz só “Ausência de peça eletrônica ou visualização restrita”); as
    duas últimas não têm `id_peca` nem `url_peca`. O processo sem peças sai
    numa linha sem `titulo`. O processo que falha sai
    numa linha só com a entrada e `motivo_falha`, num `UserWarning` ao fim.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> pecas = stf.listar_pecas(["ADI 3220", "ADPF 623"])
>>> iniciais = pecas[
...     (pecas["situacao"] == "disponivel")
...     & pecas["titulo"].str.contains("petição inicial", case=False)
... ]
>>> iniciais = stf.baixar_pecas(iniciais, diretorio="stf")
```

#### baixar_peca(url_peca, diretorio=None)

Baixa o PDF de uma peça dos autos, a de uma linha do [`listar_pecas()`](#juscraper.courts.stf.client.STFScraper.listar_pecas).

O PDF que já está no destino volta sem pedido.

* **Parâmetros:**
  * **url_peca** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – A coluna `url_peca` do [`listar_pecas()`](#juscraper.courts.stf.client.STFScraper.listar_pecas).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.stf.client.STFScraper.download_path). O
    PDF vai para `<diretorio>/pecas/<incidente>_<id_peca>.pdf`.
* **Levanta:**
  * **EntradaInvalidaError** – Endereço fora desse formato, como a célula
        vazia; antes do pedido. Subclasse de `ValueError`.
  * **PecaIndisponivelError** – O STF respondeu sem PDF, como na peça de
        acesso restrito; nada é gravado.
  * [**WafChallengeError**](excecoes.html.md#juscraper.core.exceptions.WafChallengeError) – O WAF desafia de novo logo depois da renovação do
        cookie, ou o cookie não pôde ser obtido.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O Playwright não está instalado (extra `juscraper[navegador]`).
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.
* **Retorna:**
  Caminho do PDF gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> pecas = stf.listar_pecas("ADI 3220")
>>> caminho = stf.baixar_peca(pecas["url_peca"].dropna().iloc[0])
```

#### baixar_pecas(pecas, diretorio=None, `*`, retomada=None)

Baixa o PDF de cada linha do [`listar_pecas()`](#juscraper.courts.stf.client.STFScraper.listar_pecas); ver [`baixar_peca()`](#juscraper.courts.stf.client.STFScraper.baixar_peca).

Baixa todas as linhas que recebe: filtre antes a tabela pelas peças que
quer. A linha cujo PDF já está em `diretorio` não faz pedido, e a
falha de uma linha não interrompe o lote.

* **Parâmetros:**
  * **pecas** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`listar_pecas()`](#juscraper.courts.stf.client.STFScraper.listar_pecas), inteira ou filtrada, ou tabela com a coluna `url_peca`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.stf.client.STFScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: repetir a chamada pede só as
    linhas que faltam, que falharam por motivo passageiro ou cujo
    PDF não está mais no caminho gravado.
* **Levanta:**
  * **pydantic.ValidationError** – `pecas` que não é `DataFrame`, ou
        `diretorio` ou `retomada` de tipo errado; nada é pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra tabela.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O Playwright não está instalado (extra `juscraper[navegador]`).
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.
* **Retorna:**
  As linhas da entrada com `caminho_peca` (`None` na falha) e
  : `motivo_falha`: `entrada_invalida` (linha sem `url_peca`, a da
    peça excluída ou indisponível), `nao_pdf` (como a de acesso restrito) ou um
    motivo de rede de `MOTIVOS_FALHA`,
    num `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` ou
    `erro_de_gravacao` encerra o lote, e as linhas seguintes saem
    com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stf = jus.scraper("stf")
>>> pecas = stf.listar_pecas("ADI 3220")
>>> pecas = stf.baixar_pecas(pecas[pecas["situacao"] == "disponivel"], diretorio="stf")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.stf.schemas.InputListarDecisoesSTF

Base: `PaginasMixin`, `RetomadaMixin`, `_InputBaseSTF`

Filtros de `STFScraper.listar_decisoes()`.

#### *field* tamanho_pagina *: TamanhoPagina* *= 250*

O máximo é o limite da API.

* **Constraints:**
  - **le** = 250
  - **gt** = 0

#### *field* incluir_inteiro_teor *: StrictBool* *= True*

Traz o texto inteiro de cada acórdão na coluna `inteiro_teor`. `False` o deixa de fora, com os mesmos pedidos e respostas cerca de seis vezes menores. Não muda nada com `base='decisoes'`: o texto das monocráticas já vem em `decisao_texto`.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* pesquisa *: NoneUsaOPadrao[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= '\*'*

#### *field* classe *: NomeOuLista* *= None*

Siglas das classes, como `Rcl`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* buscar_em *: BuscarEm* *= 'ementa'*

`ementa` busca nos campos padrão do portal (ementa, texto da decisão, indexação, partes), sem o inteiro teor; `inteiro_teor` soma o inteiro teor, que o STF só tem, em regra, dos acórdãos julgados de 2012 em diante.

#### *field* base *: Literal['acordaos', 'decisoes']* *= 'acordaos'*

`decisoes` são as monocráticas.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

### *pydantic model* juscraper.courts.stf.schemas.InputContarDecisoesSTF

Base: `_InputFiltrosSTF`

Filtros de `STFScraper.contar_decisoes()`: os da listagem, sem `base`, paginação nem `retomada`.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* pesquisa *: NoneUsaOPadrao[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= '\*'*

#### *field* classe *: NomeOuLista* *= None*

Siglas das classes, como `Rcl`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* buscar_em *: BuscarEm* *= 'ementa'*

`ementa` busca nos campos padrão do portal (ementa, texto da decisão, indexação, partes), sem o inteiro teor; `inteiro_teor` soma o inteiro teor, que o STF só tem, em regra, dos acórdãos julgados de 2012 em diante.

### *pydantic model* juscraper.courts.stf.schemas.InputListarFacetasSTF

Base: `_InputBaseSTF`

Filtros de `STFScraper.listar_facetas()`: os da listagem, sem paginação nem `retomada`.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* pesquisa *: NoneUsaOPadrao[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= '\*'*

#### *field* classe *: NomeOuLista* *= None*

Siglas das classes, como `Rcl`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* buscar_em *: BuscarEm* *= 'ementa'*

`ementa` busca nos campos padrão do portal (ementa, texto da decisão, indexação, partes), sem o inteiro teor; `inteiro_teor` soma o inteiro teor, que o STF só tem, em regra, dos acórdãos julgados de 2012 em diante.

#### *field* base *: Literal['acordaos', 'decisoes']* *= 'acordaos'*

`decisoes` são as monocráticas.

### *pydantic model* juscraper.courts.stf.schemas.InputListarPecasSTF

Base: `RetomadaMixin`

Filtros de `STFScraper.listar_pecas()`.

#### *field* processos *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], IdsDoLote([str](https://docs.python.org/3/builtins/stdtypes.html#str) | [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None), recusa=Recusa('processos deve ser um processo (classe e número, ou o incidente) ou uma coleção deles', coluna='processo', dica=\_dica_do_incidente_solto)), ImpressaoNaIdentidade()]* *[Required]*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

### *pydantic model* juscraper.courts.stf.processos_schemas.InputConsultarProcessosSTF

Base: [`InputListarPecasSTF`](#juscraper.courts.stf.schemas.InputListarPecasSTF)

Filtros de `STFScraper.consultar_processos()`.

#### *field* abas *: [list](https://docs.python.org/3/builtins/stdtypes.html#list)[Aba]* *= ['partes', 'andamentos']*

As abas da página do processo a trazer, uma ou uma lista. Cada uma é um pedido a mais por processo. `None` traz `partes` e `andamentos`; `[]`, só o cabeçalho.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* processos *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], IdsDoLote([str](https://docs.python.org/3/builtins/stdtypes.html#str) | [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None), recusa=Recusa('processos deve ser um processo (classe e número, ou o incidente) ou uma coleção deles', coluna='processo', dica=\_dica_do_incidente_solto)), ImpressaoNaIdentidade()]* *[Required]*

### *pydantic model* juscraper.courts.stf.schemas.InputBaixarPecasSTF

Base: `DiretorioMixin`, `RetomadaMixin`

Filtros de `STFScraper.baixar_pecas()`.

#### *field* pecas *: TabelaDeEntrada* *[Required]*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

### *pydantic model* juscraper.courts.stf.schemas.InputBaixarAcordaosSTF

Base: `DiretorioMixin`, `RetomadaMixin`

Filtros de `STFScraper.baixar_acordaos()`.

#### *field* decisoes *: TabelaDeEntrada* *[Required]*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

### *pydantic model* juscraper.courts.stf.schemas.InputListarEstatisticasSTF

Base: `EntradaEstrita`

Filtros de `STFScraper.listar_estatisticas()`.

#### *field* serie *: Literal['movimento', 'classes', 'controle_concentrado']* *= 'movimento'*

`movimento` é o total do tribunal por ano; `classes`, o de cada classe; `controle_concentrado`, o das ADI, ADC, ADO e ADPF.

### *pydantic model* juscraper.courts.stf.schemas.InputListarInformativosSTF

Base: `EntradaEstrita`

Filtros de `STFScraper.listar_informativos()`: nenhum, porque a planilha vem inteira.

### *pydantic model* juscraper.courts.stf.schemas.InputListarNoticiasSTF

Base: `PaginasMixin`, `DataPublicacaoMixin`, `RetomadaMixin`

Filtros de `STFScraper.listar_noticias()`.

#### *field* pesquisa *: NoneUsaOPadrao[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= ''*

Palavras inteiras e seguidas, no título, no resumo ou no texto, sem diferença de acento, caixa nem pontuação.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

### *pydantic model* juscraper.courts.stf.audiencias_schemas.InputListarAudienciasSTF

Base: [`BaseModel`](https://pydantic.dev/docs/validation/latest/api/pydantic/base_model/#pydantic.BaseModel)

Filtros de `STFScraper.listar_audiencias()`: nenhum, a lista vem inteira.

### *pydantic model* juscraper.courts.stf.audiencias_schemas.InputBaixarDocumentosAudienciasSTF

Base: `DiretorioMixin`, `RetomadaMixin`

Filtros de `STFScraper.baixar_documentos_audiencias()`.

#### *field* audiencias *: TabelaDeEntrada* *[Required]*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*
