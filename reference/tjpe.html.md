# TJPE: `TJPEScraper`

Referência completa do raspador do TJPE. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJPE](../tribunais/tjpe.html.md).

### *class* juscraper.courts.tjpe.client.TJPEScraper

Base: `PastaDeDownloadMixin`, `CjsgComCatalogos`

Raspador do Tribunal de Justiça de Pernambuco.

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

apelido de [`InputCJSGTJPE`](#juscraper.courts.tjpe.schemas.InputCJSGTJPE)

#### INPUT_CPOPG

apelido de [`InputCpopgTRF`](#juscraper.courts._trf.schemas.InputCpopgTRF)

#### \_\_init_\_(`*`, sleep_time=1.0, download_path=None, politica=None, max_renovacoes_falhas_seguidas=2)

Configura o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa entre requisições, em segundos, no `cjsg` e no
    `cpopg`.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Diretório das peças do `cpopg` quando
    `diretorio` é omitido. Default `None` (diretório
    temporário).
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes dos perfis HTTP `cjsg` e `cpopg`.
  * **max_renovacoes_falhas_seguidas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* *None*) – No `cpopg`, renovações seguidas
    da sessão do PJe que voltam expiradas e encerram o lote
    (default 2; `None` não encerra). Ver
    `juscraper.courts._trf.base.TRFConsultaScraper`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `max_renovacoes_falhas_seguidas` não é `int` nem `None`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `max_renovacoes_falhas_seguidas` menor que 1.
* **Tipo de retorno:**
  None

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjpe.client.TJPEScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjpe.client.TJPEScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjpe.client.TJPEScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

#### *property* sleep_time *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Pausa entre requisições, em segundos, no `cjsg` e no `cpopg`.

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Pasta das peças do `cpopg` quando `diretorio` é omitido, criada no primeiro uso se não foi dada.

#### set_download_path(path)

Define a pasta das peças do `cpopg`.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta onde o `cpopg` grava as peças quando `diretorio` é
  omitido; com `None`, uma pasta temporária é criada no
  primeiro uso.
* **Tipo de retorno:**
  None

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpe = jus.scraper("tjpe")
>>> tjpe.set_download_path("dados/tjpe")
```

#### cpopg_download(id_cnj, \*\*kwargs)

Baixa o HTML do detalhe de cada `id_cnj`, na mesma sessão de [`cpopg()`](#juscraper.courts.tjpe.client.TJPEScraper.cpopg), sem as peças.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ único ou lista, com ou sem máscara.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Só `retomada`, como em [`cpopg()`](#juscraper.courts.tjpe.client.TJPEScraper.cpopg).
* **Retorna:**
  O HTML de cada CNJ, na ordem da entrada; `None` quando a consulta
  : pública não o devolveu (segredo de justiça, CNJ inexistente ou
    falha, num `UserWarning` ao fim). O bloqueio do WAF encerra o
    lote. Com `retomada`, a pasta, que [`cpopg_parse()`](#juscraper.courts.tjpe.client.TJPEScraper.cpopg_parse) lê.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Argumento desconhecido, `download_pecas=True` ou `diretorio`.
  * **ValidationError** – CNJ em formato inválido.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O WAF desafiou e o Playwright não está instalado.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str) | None] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cpopg_parse(htmls, id_cnj_list=None)

Lê os HTMLs de [`cpopg_download()`](#juscraper.courts.tjpe.client.TJPEScraper.cpopg_download), uma linha por CNJ, sem requisição.

* **Parâmetros:**
  * **htmls** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None* *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – HTMLs de [`cpopg_download()`](#juscraper.courts.tjpe.client.TJPEScraper.cpopg_download), ou a pasta de `retomada`.
  * **id_cnj_list** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* *None*) – CNJs na ordem de `htmls`; dispensado com a pasta.
* **Retorna:**
  As colunas de [`cpopg()`](#juscraper.courts.tjpe.client.TJPEScraper.cpopg), sem `motivo_falha`, que só
  : [`cpopg()`](#juscraper.courts.tjpe.client.TJPEScraper.cpopg) sabe (a pasta de `retomada` o traz). O HTML que
    o parser recusa vira linha só com `id_cnj`, com `UserWarning`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Lista sem `id_cnj_list`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `htmls` e `id_cnj_list` com tamanhos diferentes.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cpopg(id_cnj, `*`, download_pecas=False, diretorio=None, \*\*kwargs)

Consulta processos de 1º grau na consulta pública do PJe do TJPE.

Reaproveita o fluxo dos TRFs
(`juscraper.courts._trf.base.TRFConsultaScraper.cpopg()`). Processo
em segredo de justiça sai como o inexistente, só com `id_cnj`. Quando
o AWS WAF desafia, o cookie vem do Playwright (extra
`juscraper[navegador]` e `playwright install chromium`).

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – CNJ único ou lista, com ou sem máscara.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Se `True`, baixa também as peças públicas (HTML
    do visualizador do PJe). Com `retomada`, o processo gravado
    cuja peça não está mais em `diretorio` é pedido de novo, e
    só as peças que faltam são baixadas se `diretorio` (ou
    `download_path`) for o da coleta: sem nenhum dos dois, cada
    raspador grava numa pasta temporária nova. A consulta refeita
    que falha ou não acha o processo mantém a linha gravada, com
    um `UserWarning`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta das peças, em `<diretorio>/<cnj>/<id>.html`;
    `None` usa `download_path`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcpopgtrf) de `InputCpopgTRF`.
* **Retorna:**
  Uma linha por CNJ, com `motivo_falha` e, com `download_pecas`,
  : `pecas` e `pecas_falhas`, como nos TRFs. O WAF que desafia
    de novo depois da renovação, ou o cookie que não vem, encerra o
    lote: a linha bloqueada e as seguintes saem
    `bloqueio_anti_bot`, com
    [`BloqueioAntiBotWarning`](excecoes.html.md#juscraper.core.exceptions.BloqueioAntiBotWarning).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Argumento desconhecido.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O WAF desafiou e o Playwright não está instalado.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.
* **Avisos:**
  * **\`\`UserWarning\`\`** – `diretorio` sem `download_pecas=True`; a consulta
  * **segue sem as peças.**
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpe = jus.scraper("tjpe")
>>> df = tjpe.cpopg("0000000-00.0000.8.17.0000")
```

#### vinculos(processos, `*`, retomada=None)

Lista os processos ligados a cada número pelo campo “Processo referência” do PJe de 1º grau.

É o fluxo do TRF5
(`juscraper.courts._trf.base.TRFConsultaScraper.vinculos()`): o
detalhe do derivado leva ao principal, e a busca pelo campo, do
principal aos derivados. A apelação e o agravo de instrumento, que
ficam no 2º grau, não aparecem.

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, com ou sem máscara.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, como no [`cpopg()`](#juscraper.courts.tjpe.client.TJPEScraper.cpopg).
* **Retorna:**
  Uma linha por vínculo, com `situacao`, `sentido`, `tipo`,
  : `processo_vinculado`, `id_vinculado`, `classe`,
    `relacao` e `motivo_falha`, como no TRF5; todo número
    pedido aparece. `situacao` nunca é `sem_vinculo`, porque
    parte dos derivados não preenche o campo. O número que a
    consulta não tem sai com `motivo_falha` `nao_encontrado`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `processos` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * **pydantic.ValidationError** – Quando o número solto é inválido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Quando `retomada` guarda outra busca.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, quando a coleta para com
        números sem consulta; `.resultado` traz a tabela da pasta.
  * [**ExtraAusenteError**](excecoes.html.md#juscraper.core.exceptions.ExtraAusenteError) – O WAF desafiou e o Playwright não está instalado.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.
* **Avisos:**
  **\`\`UserWarning\`\`** – a busca não mostrou todos os derivados, nem
  dividida por data de autuação; o número sai também com uma linha
  `nao_informado`, sem `motivo_falha`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpe = jus.scraper("tjpe")
>>> df = tjpe.vinculos("0000700-22.2024.8.17.3320")
>>> df[["situacao", "sentido", "processo_vinculado", "classe"]]
```

#### cjsg_parse(raw_pages)

Lê as páginas de [`cjsg_download()`](#juscraper.courts.tjpe.client.TJPEScraper.cjsg_download).

* **Parâmetros:**
  **raw_pages** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`cjsg_download()`](#juscraper.courts.tjpe.client.TJPEScraper.cjsg_download), ou a pasta de `retomada`.
* **Retorna:**
  Uma linha por decisão, como em [`cjsg()`](#juscraper.courts.tjpe.client.TJPEScraper.cjsg).
* **Levanta:**
  [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Página sem a lista de decisões.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos no TJPE; decisões monocráticas, só com `tipo_decisao`.

Vêm as decisões do 2º grau e das turmas recursais, e `instancia` diz de
quem é cada uma. `tipo_decisao="todos"` traz os dois tipos.

* **Parâmetros:**
  * **pesquisa** – Termo livre, até 100 caracteres, com os operadores do
    portal (`E`, `OU`, `NAO`, `PROX`, aspas e `*`).
    Palavras soltas trazem as decisões com todas elas; aspas buscam
    a frase exata.
  * **paginas** – Páginas 1-based, de 100 decisões; `None` baixa todas. A
    página além da 100 (o teto de 10.000 decisões) levanta
    `ValueError` antes da requisição.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjpe) de `InputCJSGTJPE`.

`relator`, `classe` e `assunto` seguem a regra dos [filtros pelo
nome da opção](../api-conventions.md#filtros-pelo-nome-da-opcao), na
lista do formulário, conferida antes da busca: fora dela, a API
responderia zero decisões sem erro. Cada lista é lida na primeira busca
que a usa e guardada na instância do raspador, sem validade: para a
lista nova, crie outro raspador. Com `paginas=None` e
`auto_chunk`, a busca que chega ao teto é dividida por data de
julgamento, a partir de 01/01/1979 sem data inicial; o dia que sozinho
chega ao teto vem até 10.000 decisões.
Com `auto_chunk=False`, a coleta para no teto, com aviso.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página além da 100, ou `relator`, `classe` ou
        `assunto` fora da lista do formulário ou ambíguo nela.
  * **ValidationError** – Filtro inválido, `pesquisa` com mais de 100
        caracteres, ou busca sem `pesquisa`, `relator`, `classe`,
        `assunto`, `numero_processo` nem data de julgamento.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Página sem `X-Total-Count` ou, dentro do
        total, vazia, incompleta ou repetida.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, também na
        divisão por data, ou segunda decisão que falha na mesma página.
        `resultado` traz as linhas lidas, e a mensagem diz o que pedir
        de novo.
* **Avisos:**
  * **\`\`UserWarning\`\`** – Busca no teto de 10.000 decisões, e decisão que a
  * **API não serve** – a página dela vem uma decisão por vez, sem ela, e o
  * **aviso diz a posição.**
* **Retorna:**
  Uma linha por decisão. `processo` é o NPU ou, sem ele, o número
  : antigo, e `id_documento` é a chave da API. O texto
    inteiro sai em `acordao` nos acórdãos e em `decisao` nas
    monocráticas. Nos acórdãos de processo físico
    (`meio_tramitacao="FISICO"`), `decisao` também vem, mas só com
    a certidão do julgamento (“À unanimidade de votos, negou-se
    provimento ao recurso…”); nos eletrônicos, vem vazia.
    `ementa` é `None` quando a API não a tem. As datas saem em `date`, e a
    hora, quando a API a grava junto da data (em parte das
    decisões), em `data_hora_julgamento` e
    `data_hora_publicacao` (`datetime`). `instancia`, do nome
    do órgão, diz de quem é a decisão: `"segundo_grau"` ou
    `"turma_recursal"`.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpe = jus.scraper("tjpe")
>>> df = tjpe.cjsg("dano moral", paginas=1,
...                data_julgamento_inicio="01/03/2025",
...                data_julgamento_fim="31/03/2025")
>>> df = tjpe.cjsg("", numero_processo="0000051-51.2015.8.17.1290",
...                tipo_decisao="todos")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.schemas.consulta.InputVinculos

Base: `RetomadaMixin`

Filtros de `vinculos()` e do `vinculos` dos demais.

#### *field* processos *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], replace(IDS_CNJ_DO_LOTE, recusa=Recusa('processos deve ser um número CNJ ou uma coleção deles', coluna='id_cnj')), NumeroDeProcessoConferido(), ImpressaoNaIdentidade()]* *[Required]*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

### *pydantic model* juscraper.courts.tjpe.schemas.InputCJSGTJPE

Base: `SearchBase`, `DataJulgamentoMixin`, `AutoChunkMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJPEScraper.cjsg()`.

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome inteiro, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Código CNJ da classe, como na lista do formulário (`"198"` é apelação cível).

#### *field* assunto *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Código CNJ do assunto, como na lista do formulário.

#### *field* meio_tramitacao *: MeioTramitacao | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Sem valor, busca os dois meios.

#### *field* tipo_decisao *: TipoDecisao* *= 'acordaos'*

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ ou, nos processos físicos, o antigo, da coluna `numero_antigo` (`411707900`), com ou sem a máscara. Vale junto com os outros filtros; só por ele, passe `pesquisa=""`. As monocráticas do processo só vêm com `tipo_decisao="todos"`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.courts._trf.schemas.InputCpopgTRF

Base: `CnjInputBase`, `DownloadPecasMixin`, `RetomadaMixin`

Filtros de `TRF5Scraper.cpopg()` e `TJPEScraper.cpopg()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* download_pecas *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

#### *field* id_cnj *: IdCnjDoLote* *[Required]*
