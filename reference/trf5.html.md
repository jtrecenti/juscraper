# TRF5: `TRF5Scraper`

Referência completa do raspador do TRF5. Para uma visão geral, com exemplos e imagens do site, veja a [página do TRF5](../tribunais/trf5.html.md).

### *class* juscraper.courts.trf5.client.TRF5Scraper

Base: `TRFConsultaScraper`

Raspador do TRF5 (1º grau): consulta pública do PJe 2.x e, para o que ela não mostra, do PJe 1.x.

O `cpopg` procura no PJe 1.x da seção judiciária, que o número indica, o processo que o 2.x não acha, como os
baixados que não foram migrados em 2025. Cada busca no 1.x exige ler um captcha de imagem, com o extra
`juscraper[captcha]`; sem ele, só o 2.x é consultado, e o aviso diz isso. O `vinculos` só confere se o número
está no 1.x e não traz os vínculos de lá.

O `bloqueio_anti_bot` do 1.x de uma seção não encerra o lote: só ela deixa de receber pedidos, e os números dela
que o 2.x não acha saem com esse motivo. O bloqueio do 2.x encerra o lote.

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

#### PARAMETRO_DO_DETALHE *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'ca'*

Parâmetro do endereço do detalhe que leva o token da busca.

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
    `polo_passivo`, `outros_interessados`, `movimentacoes`,
    `documentos` (nas duas, `data` em `date` e `data_hora` em `datetime`) e
    `motivo_falha`; com `download_pecas=True`, também `pecas`
    (caminhos gravados) e `pecas_falhas` (`{"id", "motivo_falha"}`
    das que faltam). `motivo_falha` é `None` no processo
    lido; o ausente ou sob sigilo sai numa linha só com `id_cnj`
    e `nao_encontrado`. As falhas saem num `UserWarning` ao fim. O
    bloqueio anti-bot, o erro ao gravar uma peça e
    `max_renovacoes_falhas_seguidas` sessões renovadas que voltam
    expiradas encerram o lote, sem novos pedidos; no TRF5, o
    bloqueio do PJe 1.x de uma seção judiciária para só ela.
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
  : `None` (processo ausente, sob sigilo ou consulta que falhou,
    com o motivo num `UserWarning`); com `retomada`, a pasta,
    que [`cpopg_parse()`](#juscraper.courts.trf5.client.TRF5Scraper.cpopg_parse) lê.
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

#### vinculos(processos, `*`, retomada=None)

Lista os processos ligados a cada número pelo campo “Processo referência” do PJe, nos dois sentidos.

O detalhe do derivado (embargos à execução, cumprimento de sentença)
mostra o número do principal, e a busca por esse campo lista os
derivados do número pedido. Só o 1º grau é consultado: a apelação e o
agravo de instrumento não aparecem. Nada é inferido por partes ou
assunto. São os pedidos do [`cpopg()`](#juscraper.courts.trf5.client.TRF5Scraper.cpopg) sem as páginas extras das
tabelas, e mais um por número; com muitos derivados, até mais 30, com a
busca dividida por data de autuação.

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, com ou sem máscara.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, como no [`cpopg()`](#juscraper.courts.trf5.client.TRF5Scraper.cpopg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `processos` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * **pydantic.ValidationError** – Quando o número solto é inválido, antes
        de qualquer pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Quando `retomada` guarda outra busca, está
        corrompida, tem arquivos alheios ou é usada por outra
        execução. Subclasse de `ValueError`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, quando a coleta para com
        números sem consulta; `.resultado` traz a tabela da pasta.
* **Retorna:**
  Uma linha por vínculo, com `fonte` `cpopg`; o número sem vínculo
  : a mostrar sai numa linha só, e todo número pedido aparece.
    `situacao` é `vinculado` ou `nao_informado`; nunca
    `sem_vinculo`, porque parte dos derivados não preenche o
    campo. `motivo_falha` fica vazio quando a consulta tem o
    processo e não mostra vínculo; sai `nao_encontrado` quando
    ela não tem o número (que não existe ou está em segredo de
    justiça; no TRF5, o número é procurado também no PJe 1.x da
    seção judiciária, de onde não vêm vínculos), numa linha a mais
    se ainda assim houver derivados, e o motivo da falha quando não
    respondeu. `sentido` é o que o outro processo é para o pedido: `principal` ou `derivado`.
    `tipo` é `cumprimento`, `recurso` ou `outro`, só pelo
    nome da classe, que o PJe não dá para o principal.
    `id_vinculado` é o código do derivado no PJe, e `data` sai
    vazia. As falhas saem também num `UserWarning`.
* **Avisos:**
  **\`\`UserWarning\`\`** – a busca não mostrou todos os derivados, nem
  dividida por data de autuação. Cada página mostra até 30
  processos no TJPE e um no TRF5, e a data não separa os
  autuados no mesmo dia. O número sai com os derivados mostrados e mais uma
  linha `nao_informado`, sem `motivo_falha`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf5 = jus.scraper("trf5")
>>> df = trf5.vinculos(["0801032-05.2019.4.05.8103", "0031394-13.2025.4.05.8103"])
>>> df[["id_cnj", "situacao", "sentido", "processo_vinculado", "classe"]]
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.schemas.consulta.InputVinculos

Base: `RetomadaMixin`

Filtros de `vinculos()` e do `vinculos` dos demais.

#### *field* processos *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], replace(IDS_CNJ_DO_LOTE, recusa=Recusa('processos deve ser um número CNJ ou uma coleção deles', coluna='id_cnj')), NumeroDeProcessoConferido(), ImpressaoNaIdentidade()]* *[Required]*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

### *pydantic model* juscraper.courts._trf.schemas.InputCpopgTRF

Base: `CnjInputBase`, `DownloadPecasMixin`, `RetomadaMixin`

Filtros de `TRF5Scraper.cpopg()` e `TJPEScraper.cpopg()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* download_pecas *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

#### *field* id_cnj *: IdCnjDoLote* *[Required]*
