# TJSP: `TJSPScraper`

Referência completa do raspador do TJSP. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJSP](../tribunais/tjsp.html.md).

### *class* juscraper.courts.tjsp.client.TJSPScraper

Base: `EprocTJSPMixin`, `EsajCpopgScraper`, `EsajCjpgScraper`, `EsajAcordaoCjsgScraper`, `EsajAcordaoScraper`

Raspador principal do TJSP, pelas páginas do eSAJ e, no `cjpg`, no `cjsg` e no acórdão, também pelo eproc.

O inteiro teor do acórdão do eSAJ sai por duas rotas: `baixar_acordao`, pelo
`cd_acordao` do cjsg, num pedido (`juscraper.courts._esaj.acordao_cjsg`),
e `baixar_acordao_por_processo`, pela movimentação do processo, para quem
só tem o número e a data de julgamento (`juscraper.courts._esaj.acordao`).
O do eproc sai por `baixar_acordao_eproc`, pelo `id_jurisprudencia`
(`juscraper.courts.tjsp.eproc.acordao`). `baixar_acordaos` escolhe entre
o `cd_acordao` e o `id_jurisprudencia` pela `fonte` de cada linha.
O `fonte` do `cjpg` e do `cjsg` escolhe o eSAJ, o eproc
(`juscraper.courts.tjsp.eproc`) ou os dois.

#### PADRAO_DA_CONSULTA *: ClassVar[Mapping[[str](https://docs.python.org/3/builtins/stdtypes.html#str), Padronizar]]* *= {'cpopg': <function padronizar_cpopg>, 'cposg': <function padronizar_cposg>}*

Leva a saída do `cpopg` (do eSAJ) e do `cposg` ao formato comum de `jus.cpopg` e `jus.cposg`.

#### INPUT_CJSG

apelido de [`InputCJSGTJSP`](#juscraper.courts.tjsp.schemas.InputCJSGTJSP)

#### INPUT_CJPG

apelido de [`InputCJPGTJSP`](#juscraper.courts.tjsp.schemas.InputCJPGTJSP)

#### \_\_init_\_(`*`, download_path=None, sleep_time=0.5, \*\*kwargs)

Cria o raspador.

* **Parâmetros:**
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta dos arquivos baixados; com `None`, uma pasta
    temporária é criada no primeiro uso.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira. Default 0,5. No eproc, o mínimo é de 3 s, um
    piso, e não um ritmo seguro: o portal bloqueia o IP por horas
    (ver “Coletas grandes no eproc do TJSP” na documentação).
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Demais opções de `HTTPScraper`,
    como `politica`; nome desconhecido levanta `TypeError`.
* **Tipo de retorno:**
  None

#### set_download_path(path=None)

Define a pasta base dos downloads.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta onde os `*_download` gravam os arquivos; com `None`,
  uma pasta temporária é criada no primeiro uso.
* **Tipo de retorno:**
  None

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> tjsp.set_download_path("dados/tjsp")
```

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) = '', paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [int](https://docs.python.org/3/builtins/functions.html#int)

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) = '', paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[False], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) = '', paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: [bool](https://docs.python.org/3/builtins/functions.html#bool), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame) | [int](https://docs.python.org/3/builtins/functions.html#int)

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) = '', paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Pesquisa jurisprudência de segundo grau e do Colégio Recursal do TJSP (CJSG).

Com `fonte="esaj"` (o default), busca no eSAJ, como
`EsajSearchScraper.cjsg`, mas `pesquisa` aceita string vazia,
para buscar só por filtros. Vêm as decisões do tribunal e as do
Colégio Recursal (as turmas recursais dos juizados), na mesma busca, e
a coluna `instancia` diz de quem é cada uma;
`turmas_recursais=False` traz só as do tribunal, e
`segundo_grau=False`, só as das turmas. O eSAJ aceita até 1 ano entre
`data_julgamento_inicio` e `data_julgamento_fim`; com
`auto_chunk` (o default), o intervalo maior é dividido em janelas, e
o acórdão (`cd_acordao`) que aparece em duas sai uma vez.

Parte do TJSP já decide no eproc, e essas decisões não aparecem no
eSAJ: no Colégio Recursal, as turmas cíveis desde 31/03/2025 e as da
Fazenda Pública desde 24/08/2026; no segundo grau, o direito privado
desde 21/07/2025 e o direito público desde 24/08/2026. O processo antigo
levado ao eproc fica no eSAJ só com os acórdãos de antes da migração.
`fonte="eproc"` busca só no eproc, e `fonte="ambos"`, nos dois
(em 144 decisões do eproc sorteadas, nenhuma estava no eSAJ). Com
`fonte="esaj"`, a busca cujo intervalo de julgamento chega a
31/03/2025 (a 21/07/2025, com `turmas_recursais=False`), ou que não tem
fim, emite `DecisoesNoEprocWarning`
(subclasse de `UserWarning`), uma vez por chamada. A medição está em
`docs/condutas-dos-sistemas.md`.

No eproc, a busca inteira (`paginas=None` e `auto_chunk=True`) é
partida até cada pedaço caber numa resposta de 100 decisões: por data,
até o dia, e o dia, pelas facetas do portal (órgão julgador, classe,
assunto e relator). Sem `data_julgamento_inicio`, ela começa em
01/01/2025. O eproc entrega só a primeira página de cada busca (a
segunda repete parte dela), então `paginas` acima de 1 levanta
`ValueError` antes de qualquer pedido, e `auto_chunk=False` traz as
100 primeiras, com `UserWarning`.

Os filtros `assunto_eproc`, `classe_eproc`,
`orgao_julgador_eproc` e `relator_eproc` valem com
`fonte="eproc"` e recebem o nome, e não o id, como no [`cjpg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg).

* **Parâmetros:**
  * **pesquisa** – Termo livre buscado no acórdão e na ementa. Vazio, a
    busca vai só pelos filtros. Até 120 caracteres.
  * **paginas** – Páginas 1-based; `None` baixa todas. Com `"ambos"`,
    vale para cada fonte.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjsp) de `InputCJSGTJSP`.
    Com `"ambos"`, `count_only` soma as duas fontes, e
    `retomada` grava cada uma na sua subpasta, `eproc` e
    `esaj`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado.
  * **ValidationError** – Quando um filtro tem formato inválido, ou um
        filtro só do eSAJ vem com `fonte="eproc"` ou `"ambos"`, ou um
        só do eproc com `fonte="esaj"` ou `"ambos"`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – No eSAJ, quando o intervalo de julgamento passa de 1
        ano com `paginas` (fora de `count_only`) ou com
        `auto_chunk=False`; com `fonte="eproc"` ou `"ambos"`,
        quando `paginas` passa da página 1, ou quando um filtro
        `*_eproc` não existe na busca.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – Quando o eproc recusa o pedido duas
        vezes, com 5 minutos entre elas: o IP está bloqueado. Depois
        de baixada alguma parte, sai como `ColetaParcialError`.
  * **QueryTooLongError** – Quando `pesquisa` passa de 120 caracteres.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Com `fonte="eproc"` ou `"ambos"`, quando
        `retomada` é a pasta de uma coleta só do eSAJ.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Quando a coleta para depois de baixar parte
        do resultado, ou parte das páginas baixadas não pode ser lida;
        o que foi lido vai em `.resultado`. Com `"ambos"`, também
        quando o eproc falha depois do eSAJ.
* **Retorna:**
  Uma linha por decisão (colunas de
  : `OutputCJSGTJSP` — `processo`, `ementa`,
    `data_julgamento`, `relator`, `orgao_julgador`,
    `classe` e `instancia` (`"segundo_grau"` ou
    `"turma_recursal"`), mais `cd_acordao`, `classe_assunto` e
    `assunto` nas linhas do eSAJ e
    `id_jurisprudencia`, `tipo_documento`,
    `relator_para_acordao` e `decisao` nas do eproc), com
    `fonte` dizendo de onde veio cada linha; `int` com o
    total de resultados quando `count_only=True`. Nas linhas do
    eSAJ, `classe` e `assunto` separam o `classe_assunto`
    pela lista de classes do portal (a classe e o assunto também
    podem ter barra); onde ela não diz onde a classe termina, os
    dois ficam vazios, e um `UserWarning` diz em quantas linhas.
    Nas linhas do
    eproc, `processo` é o CNJ sem o sufixo `/TJSP`,
    `classe`, o nome da classe sem a sigla, e
    `tipo_documento`, `"Acórdão"` ou `"Decisão monocrática"`.
    Nelas, `decisao` traz a decisão inteira nas monocráticas, que
    não têm ementa, e só o resultado do julgamento nos acórdãos
    (“decidiu, por unanimidade, negar provimento…”): o relatório
    e o voto não vêm na busca, e saem pelo [`baixar_acordaos()`](#juscraper.courts.tjsp.client.TJSPScraper.baixar_acordaos).
    As datas vêm em `date` nas duas fontes; a que falta, e a que o
    eSAJ grava como 30/12/1899 no lugar dela, sai vazia (`NaT`).

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> df = tjsp.cjsg("dano moral", paginas=range(1, 3),
...                data_julgamento_inicio="01/01/2024")
>>> # As duas fontes, num mês:
>>> df = tjsp.cjsg("dano moral", fonte="ambos",
...                data_julgamento_inicio="01/11/2026",
...                data_julgamento_fim="30/11/2026")
>>> n = tjsp.cjsg("dano moral", count_only=True)
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o inteiro teor de cada linha do cjsg, acórdão ou monocrática, do eSAJ ou do eproc.

A coluna `fonte`, que o [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg) preenche, escolhe a rota de cada
linha: `"eproc"` vai pelo [`baixar_acordao_eproc()`](#juscraper.courts.tjsp.client.TJSPScraper.baixar_acordao_eproc), que grava um
HTML; as demais, e a tabela sem a coluna, pelo [`baixar_acordao()`](#juscraper.courts.tjsp.client.TJSPScraper.baixar_acordao),
que grava um PDF. Um pedido por linha, na ordem da tabela, a 3 s ou mais
do anterior nas do eproc.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg), ou tabela com `cd_acordao` e
    `cd_foro` nas linhas do eSAJ e `id_jurisprudencia` e
    `fonte` nas do eproc. Ao ler a tabela de um CSV, use
    `dtype={"id_jurisprudencia": str}`: como número, o id perde
    dígitos.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino. Default [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável. Com ela, cada linha vai para a
    pasta assim que baixada, e repetir a chamada com a mesma tabela e
    a mesma pasta baixa só as que faltam, que falharam por motivo
    passageiro ou cujo arquivo não está mais no caminho gravado. A
    pasta com outra tabela levanta `PastaRecusadaError` antes de
    qualquer pedido. Ver `docs/api-conventions.md` > “Coleta retomável”.
* **Levanta:**
  * **pydantic.ValidationError** – `cjsg` que não é `DataFrame`, ou
        `diretorio` ou `retomada` de tipo errado; nada é pedido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Tabela sem as colunas da rota de alguma linha.
* **Retorna:**
  As linhas de entrada com `caminho_acordao` (`None` quando
  : falhou) e `motivo_falha`: `entrada_invalida`, `nao_pdf` (no
    eSAJ), `resposta_inesperada` (no eproc, também para o id que o
    portal não conhece) ou um motivo de rede de
    `MOTIVOS_FALHA`; as falhas saem
    também num único `UserWarning` ao fim. O primeiro
    `bloqueio_anti_bot` ou `erro_de_gravacao` encerra o lote, e
    as linhas seguintes, das duas fontes, saem com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> df = tjsp.cjsg("usucapião", fonte="ambos", data_julgamento_inicio="01/12/2026",
...                data_julgamento_fim="01/12/2026")
>>> df = tjsp.baixar_acordaos(df, diretorio="acordaos")
```

#### cjsg_download(pesquisa='', paginas=None, diretorio=None, \*\*kwargs)

Baixa as páginas HTML brutas do CJSG TJSP (sem parsear).

Recebe os parâmetros de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg). Com `fonte="eproc"` ou
`"ambos"`, as respostas de cada fonte vão para a sua subpasta,
`eproc` e `esaj`, que [`cjsg_parse()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg_parse) lê; no eproc, uma
resposta por pedaço da busca, de 1,5 a 3 MB cada. O aviso das decisões
que só o eproc tem sai só de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg).
O download do eproc que para no meio pode deixar na pasta parte de um
dia, do qual faltam decisões.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo livre. Default `""`. Até 120 caracteres.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path).
    Não combina com `retomada`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Os filtros de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg).
* **Retorna:**
  Caminho do diretório onde os HTMLs foram salvos; com `retomada`,
  : a pasta dela, que [`cjsg_parse()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg_parse) lê.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `diretorio` e `retomada` vêm juntos, antes de
      qualquer pedido.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjsg_parse(path)

Lê os arquivos baixados por [`cjsg_download()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg_download), ou a pasta de `retomada`.

A pasta com as subpastas `esaj` e `eproc` (de `fonte="eproc"` ou
`"ambos"`) é lida fonte a fonte; a sem elas, como a do eSAJ.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Arquivo HTML ou diretório com os arquivos baixados, ou a
  pasta de `retomada`.
* **Retorna:**
  Uma linha por decisão, com `fonte`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) = '', paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [int](https://docs.python.org/3/builtins/functions.html#int)

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) = '', paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[False], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) = '', paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: [bool](https://docs.python.org/3/builtins/functions.html#bool), \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame) | [int](https://docs.python.org/3/builtins/functions.html#int)

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) = '', paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Pesquisa jurisprudência de primeiro grau do TJSP (CJPG).

Cada fonte filtra a sua data. No eSAJ, `data_disponibilizacao_*` vai
à data em que a sentença foi disponibilizada (a coluna
`data_disponibilizacao`), a única que ele dá, e que pode vir dias
depois da data em que ela foi dada. No eproc, `data_julgamento_*` vai
à do julgamento. Com `fonte="ambos"`, passe as duas. No eSAJ,
`data_julgamento_*` é o nome antigo do filtro: faz a mesma busca, com
`DeprecationWarning`, e sai na 0.9.0.

Com `fonte="esaj"` (o default), busca no eSAJ, como
`EsajCjpgScraper.cjpg`. O eSAJ aceita até 1 ano entre
`data_disponibilizacao_inicio` e `data_disponibilizacao_fim`; com
`auto_chunk` (o default), o intervalo maior é dividido em janelas.

No eSAJ, a busca sem resultados é repetida depois de 10 s, porque o
portal às vezes responde zero a uma busca que tem decisões. O zero falso
medido demora cerca de 30 s: enquanto a resposta vem demorada, a busca é
repetida outras vezes, com pausas que somam até 190 s, em cada ano da
busca dividida. Um
`BuscaVaziaRepetidaWarning`
avisa no começo, e `tentativas_no_zero` muda o número de consultas.

Parte do primeiro grau já decide no eproc, e essas decisões não aparecem
no eSAJ: o Juizado Especial Cível desde 31/03/2025, o cível desde
21/07/2025 e a Fazenda Pública de 24/08 a 16/11/2026. `fonte="eproc"`
busca só no eproc, e `fonte="ambos"`, nos dois. No eproc vêm as
sentenças e as decisões monocráticas (`tipo_documento`). Com
`fonte="esaj"`, a busca que chega a 31/03/2025, ou que não tem fim,
emite `DecisoesNoEprocWarning`,
uma vez por chamada. A medição está em `docs/condutas-dos-sistemas.md`.

No eproc, a busca inteira (`paginas=None` e `auto_chunk=True`) é
partida até cada pedaço caber numa resposta de 100 decisões, como no
[`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg); sem `data_julgamento_inicio`, ela começa em 01/01/2025,
e `paginas` acima de 1 levanta `ValueError` antes de qualquer
pedido.

Com `fonte="eproc"`, os filtros `assunto_eproc`, `classe_eproc`,
`vara_eproc` e `relator_eproc` recebem um nome ou uma lista, e
`tipo_decisao="sentenca"` deixa só as sentenças. O nome é conferido
nas listas que a própria busca traz, num pedido a mais, e o que não
tem nenhuma decisão nela levanta `ValueError` com os mais parecidos.
[`listar_facetas_eproc()`](#juscraper.courts.tjsp.client.TJSPScraper.listar_facetas_eproc) mostra os nomes que existem, com as
contagens: o mesmo tema costuma ter vários.

* **Parâmetros:**
  * **pesquisa** – Termo livre buscado na decisão. Vazio, a busca vai só
    pelos filtros. Até 120 caracteres.
  * **paginas** – Páginas 1-based; `None` baixa todas. Com `"ambos"`,
    vale para cada fonte; ignorado com `count_only=True`, com
    `UserWarning`.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjpgtjsp) de `InputCJPGTJSP`.
    `max_passadas` e `tentativas_no_zero` só valem no eSAJ.
    Com `"ambos"`, `count_only` soma as duas fontes, e
    `retomada` grava cada uma na sua subpasta, `eproc` e
    `esaj`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado.
  * **ValidationError** – Quando um filtro tem formato inválido, um filtro
        só do eSAJ vem com `fonte="eproc"` ou `"ambos"`, um só do
        eproc com `fonte="esaj"` ou `"ambos"`, a data de uma fonte
        só com `"ambos"`, ou sem termo nem
        filtro: o eSAJ recusa a busca com “Preencha ao menos um campo
        de pesquisa.”.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – No eSAJ, quando o intervalo de datas passa de 1
        ano com `paginas` (fora de `count_only`) ou com
        `auto_chunk=False`; com `fonte="eproc"` ou `"ambos"`,
        quando `paginas` passa da página 1, ou quando um filtro
        `*_eproc` não existe na busca. No eSAJ, também quando vêm
        `data_julgamento_*`, o nome antigo, e `data_disponibilizacao_*`.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – Quando o eproc recusa o pedido duas
        vezes, com 5 minutos entre elas: o IP está bloqueado. Depois
        de baixada alguma parte, sai como `ColetaParcialError`.
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – Quando o eSAJ recusa a busca mesmo assim; a
        mensagem do portal vai no erro.
  * **QueryTooLongError** – Quando `pesquisa` passa de 120 caracteres.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Com `fonte="eproc"` ou `"ambos"`, quando
        `retomada` é a pasta de uma coleta só do eSAJ.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Quando a coleta para depois de baixar parte
        do resultado, ou parte das páginas baixadas não pode ser lida;
        o que foi lido vai em `.resultado`. Com `"ambos"`, também
        quando o eproc falha depois do eSAJ.
* **Retorna:**
  Uma linha por decisão (colunas de `OutputCJPGTJSP` —
  : `processo`, `classe`, `relator`, `orgao_julgador` e
    `inteiro_teor`, a sentença inteira, nas duas fontes; `cd_processo`, `assunto`,
    `comarca`, `foro` e `data_disponibilizacao` nas do eSAJ;
    `id_jurisprudencia`, `tipo_documento`,
    `data_julgamento` e `data_publicacao` nas do eproc), com
    `fonte` dizendo de onde veio cada linha; `int` com o
    total de resultados quando `count_only=True`. Nas linhas do
    eproc, como nas do eSAJ, `orgao_julgador` é a vara e
    `relator`, o magistrado. As datas vêm em `date`; a que
    falta, e a `data_disponibilizacao` que o eSAJ grava como
    30/12/1899 no lugar dela, sai vazia (`NaT`).

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> df = tjsp.cjpg("dano moral", paginas=range(1, 3), vara="1-1-1")
>>> # As duas fontes, num dia:
>>> df = tjsp.cjpg("dano moral", fonte="ambos",
...                data_disponibilizacao_inicio="25/11/2026",
...                data_disponibilizacao_fim="25/11/2026",
...                data_julgamento_inicio="25/11/2026",
...                data_julgamento_fim="25/11/2026")
>>> n = tjsp.cjpg("dano moral", fonte="eproc", count_only=True)
>>> # No eproc, só as sentenças de alguns assuntos:
>>> df = tjsp.cjpg('"dano moral" ou "danos morais"', fonte="eproc", tipo_decisao="sentenca",
...                assunto_eproc=["Inclusão Indevida em Cadastro de Inadimplentes",
...                               "Inclusão Indevida em Cadastro de Inadimplentes (Direito Civil)"],
...                data_julgamento_inicio="01/11/2026", data_julgamento_fim="30/11/2026")
```

#### cjpg_download(pesquisa='', paginas=None, diretorio=None, \*\*kwargs)

Baixa as páginas HTML brutas do CJPG do TJSP (sem parsear).

Recebe os parâmetros de [`cjpg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg). Com `fonte="eproc"` ou
`"ambos"`, as respostas de cada fonte vão para a sua subpasta,
`eproc` e `esaj`, que [`cjpg_parse()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg_parse) lê; no eproc, uma
resposta por pedaço da busca, de 1,5 a 3 MB cada. O aviso das decisões
que só o eproc tem sai só de [`cjpg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg).
O download do eproc que para no meio pode deixar na pasta parte de um
dia, do qual faltam decisões.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo livre. Default `""`. Até 120 caracteres.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path).
    Não combina com `retomada`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Os filtros de [`cjpg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg).
* **Retorna:**
  Caminho do diretório onde os HTMLs foram salvos; com `retomada`,
  : a pasta dela, que [`cjpg_parse()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg_parse) lê.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Antes de qualquer pedido, quando `diretorio` e
      `retomada` vêm juntos ou, no eSAJ, `data_julgamento_*`, o
      nome antigo, com `data_disponibilizacao_*`.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjpg_parse(path)

Lê os arquivos baixados por [`cjpg_download()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg_download), ou a pasta de `retomada`.

A pasta com as subpastas `esaj` e `eproc` (de `fonte="eproc"` ou
`"ambos"`) é lida fonte a fonte; a sem elas, como a do eSAJ
(`EsajCjpgScraper.cjpg_parse`).

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Arquivo HTML ou diretório com os arquivos baixados, ou a
  pasta de `retomada`.
* **Retorna:**
  Uma linha por decisão, com `fonte`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### baixar_acordao(cd_acordao, cd_foro, diretorio=None)

Baixa o PDF do inteiro teor da decisão de uma linha do cjsg, acórdão ou monocrática.

Um pedido por acórdão, sem login e sem captcha. Devolve o PDF como o
tribunal o publica; a extração de texto fica com quem usa a biblioteca.
O PDF que já está no destino (o arquivo começa com `%PDF-`) volta
sem pedido; o arquivo que não começa assim (vazio, uma página HTML) é
baixado outra vez.

* **Parâmetros:**
  * **cd_acordao** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*float*](https://docs.python.org/3/builtins/functions.html#float)) – Coluna `cd_acordao` do cjsg; o `float`
    inteiro da coluna lida de CSV também vale.
  * **cd_foro** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*float*](https://docs.python.org/3/builtins/functions.html#float)) – Coluna `cd_foro` do cjsg, também como
    `float` inteiro.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino. Default
    [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path). O PDF vai para
    `<diretorio>/acordaos/<cd_acordao>.pdf` ou, na decisão de turma
    recursal, `<cd_acordao>_<cd_foro>.pdf`: no TJSP, o mesmo
    `cd_acordao` é de decisões diferentes em foros diferentes.
* **Levanta:**
  * **EntradaInvalidaError** – Código vazio ou que não é só dígitos. Herda
        de `ValueError`.
  * **DocumentoNaoPdfError** – `getArquivo.do` respondeu sem `%PDF-`
        (página “Arquivo não localizado”, captcha ou desvio ao login); nada é
        gravado.
* **Retorna:**
  Caminho do PDF gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjms = jus.scraper("tjms")  # ou outro tribunal com esta rota
>>> df = tjms.cjsg("dano moral", paginas=1)
>>> caminho = tjms.baixar_acordao(df.cd_acordao[0], df.cd_foro[0])
```

#### baixar_acordao_eproc(id_jurisprudencia, diretorio=None)

Baixa o inteiro teor de uma decisão do eproc, em HTML, como o portal o serve.

Nos acórdãos, o [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg) com `fonte="eproc"` traz só a ementa e o
resultado; aqui vêm também o relatório, os votos e, quando há, o
extrato da ata. Vale também para as monocráticas, cujo texto a busca
já traz. O portal entrega uma página HTML (ISO-8859-1), e não um PDF, com
os nomes de pessoas físicas ocultados por ele. O arquivo é gravado como
veio; o texto sai, por exemplo, com
`juscraper.common.texto.html_para_texto`.

Um pedido por documento, a 3 s ou mais do anterior (`sleep_time`, se
maior). O arquivo que já está no destino volta sem pedido.

* **Parâmetros:**
  * **id_jurisprudencia** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `id_jurisprudencia` do [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg), em
    texto: são 30 dígitos, que um número arredonda.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path). O
    HTML vai para `<diretorio>/acordaos/<id_jurisprudencia>.html`.
* **Levanta:**
  * **EntradaInvalidaError** – `id_jurisprudencia` vazio ou sem os 30
        dígitos; antes do pedido. Subclasse de `ValueError`.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O portal respondeu com outra página, como a
        de erro, que ele dá ao id que não conhece; nada é gravado.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O portal recusou o pedido duas vezes, com 5 minutos entre elas.
* **Retorna:**
  Caminho do HTML gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> df = tjsp.cjsg("usucapião", fonte="eproc", paginas=1)
>>> caminho = tjsp.baixar_acordao_eproc(df["id_jurisprudencia"].iloc[0])
```

#### baixar_acordao_por_processo(processo, data_julgamento, diretorio=None, `*`, data_publicacao=None, tipo_decisao=None)

Baixa o PDF da decisão de uma linha do cjsg, acórdão ou monocrática, pela movimentação do processo.

Sem login e sem captcha. Devolve o PDF como o tribunal o publica; a
extração de texto fica com quem usa a biblioteca. Passe os quatro
valores da linha do cjsg: a `data_publicacao` é o que identifica o
documento quando o processo tem mais de uma decisão, porque o portal
repete a `data_julgamento` da primeira em monocráticas dadas depois.
O documento que não corresponde à linha não é entregue.

O PDF escolhido que já está no destino (o arquivo começa com
`%PDF-`) volta sem pedir a pasta nem o PDF de novo; o processo ainda
é consultado, para achar o documento. O arquivo que não começa com
`%PDF-` (vazio, uma página HTML) é baixado outra vez. No TJSP, a
decisão do eproc (`fonte="eproc"` no cjsg) não está na consulta de
2º grau do eSAJ, nem a do Colégio Recursal: o processo sai não
encontrado ou sem acórdão. A do Colégio se baixa por `baixar_acordaos`.

* **Parâmetros:**
  * **processo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Número CNJ, como na coluna `processo` do cjsg.
  * **data_julgamento** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*date*](https://docs.python.org/3/library/datetime.html#datetime.date)) – `DD/MM/AAAA` ou `date`, como na
    coluna `data_julgamento` do cjsg. Nenhum documento anterior a
    ela é olhado.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino. Default
    [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path). O acórdão vai para
    `<diretorio>/acordaos/<cnj>_<cdProcesso>_<cdDocumento>.pdf`, e
    a monocrática, para `<diretorio>/monocraticas/`, com o mesmo nome.
  * **data_publicacao** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*date*](https://docs.python.org/3/library/datetime.html#datetime.date) *|* *None*) – Como na coluna `data_publicacao` do cjsg. Vale o
    documento desse dia; a monocrática, sem ele, a de até três dias
    antes. O acórdão que não estiver ali, ou sem `data_publicacao`, é o
    primeiro a partir de `data_julgamento`, desde que o processo
    não tenha outro julgamento entre os dois; a monocrática sem
    `data_publicacao` só vale no dia do julgamento. No empate de
    data entre acórdãos de incidentes, vale o que a busca lista
    primeiro, e um aviso no log cita o do outro; entre monocráticas
    do mesmo dia, nenhuma é entregue.
  * **tipo_decisao** ([*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'acordao'* *,*  *'monocratica'* *]*  *|* *None*) – `"acordao"` ou `"monocratica"`, como na coluna
    `tipo_decisao` do cjsg. Sem ele, só acórdão é entregue, e não
    quando os documentos indicam que a linha é de monocrática.
* **Levanta:**
  * **EntradaInvalidaError** – `processo` sem 20 dígitos,
        `data_julgamento` vazia (`None`, `NaN`, `NaT`), data
        fora dos formatos aceitos ou impossível (31/02), ou
        `tipo_decisao` desconhecido. Herda de `ValueError`.
  * **ProcessoNaoEncontradoError** – Número inexistente ou processo em
        segredo de justiça (o eSAJ não distingue os dois).
  * **AcordaoNaoEncontradoError** – Nenhum documento acessível corresponde à
        decisão da linha.
  * **RespostaNaoPdfError** – `getPDF.do` respondeu sem `%PDF-`.
  * **RespostaInesperadaError** – Página do cposg ou da pasta fora do formato
        conhecido; a busca para em vez de cair na decisão seguinte.
* **Retorna:**
  Caminho do PDF gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> caminho = tjsp.baixar_acordao_por_processo("1001667-32.2025.8.26.0356", "13/10/2026")
```

#### baixar_acordaos_por_processo(cjsg, diretorio=None, `*`, retomada=None)

Baixa o PDF da decisão de cada linha do cjsg; ver [`baixar_acordao_por_processo()`](#juscraper.courts.tjsp.client.TJSPScraper.baixar_acordao_por_processo).

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de `cjsg`, de acórdãos ou de monocráticas, ou
    qualquer tabela com as colunas `processo` e
    `data_julgamento`. As colunas `data_publicacao` e
    `tipo_decisao`, que a saída do `cjsg` traz, dizem qual
    documento é o da linha; sem elas, a linha de monocrática não é
    baixada, e o acórdão se escolhe só pela data de julgamento.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino. Default [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável. Com ela, cada linha vai para a
    pasta assim que baixada, e repetir a chamada com a mesma tabela e
    a mesma pasta baixa só as que faltam, que falharam por motivo
    passageiro (a de falha definitiva, como `nao_encontrado`, fica) ou
    cujo PDF não está mais no caminho gravado; a
    tabela devolvida é a da pasta, com índice novo. A pasta com
    outra tabela levanta `PastaRecusadaError` antes de qualquer
    pedido. Ver `docs/api-conventions.md` > “Coleta retomável”.
* **Levanta:**
  **pydantic.ValidationError** – `cjsg` que não é `DataFrame`, ou
      `diretorio` ou `retomada` de tipo errado; nada é pedido.
* **Retorna:**
  As linhas de entrada com `caminho_acordao` (`None`
  : quando falhou) e `motivo_falha`. O motivo é `entrada_invalida`,
    `nao_encontrado`, `sem_acordao`, `nao_pdf`,
    `resposta_inesperada` ou um motivo de rede de
    `MOTIVOS_FALHA`; as falhas saem
    também num único `UserWarning` ao fim. O primeiro
    `bloqueio_anti_bot` encerra o lote: as linhas seguintes saem
    com o mesmo motivo, sem pedido ao tribunal. O mesmo vale para
    o `erro_de_gravacao`, do PDF que chegou e não pôde ser
    gravado (disco cheio, pasta sem permissão). No TJSP, a linha
    que veio do eproc (`fonte="eproc"`) sai com
    `entrada_invalida`, sem pedido: o acórdão dela não está no
    eSAJ. A conferência lê a coluna `fonte`; sem ela, a linha
    do eproc vai ao eSAJ. A do Colégio Recursal
    (`instancia="turma_recursal"`) também sai com
    `entrada_invalida`, sem pedido: baixe-a por
    `baixar_acordaos`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjac = jus.scraper("tjac")  # ou outro tribunal com esta rota
>>> cjsg = tjac.cjsg("dano moral", paginas=1)
>>> cjsg = tjac.baixar_acordaos_por_processo(cjsg, diretorio="acordaos")
```

#### baixar_sentenca(cd_processo, cd_foro, cd_documento, nm_alias=None, diretorio=None)

Baixa o PDF da sentença de uma linha do cjpg.

Sem login e sem captcha. Devolve o PDF como o tribunal o publica; a
extração de texto fica com quem usa a biblioteca (o cjpg já traz o
texto na coluna `inteiro_teor`; o PDF guarda a formatação e as
assinaturas).

O PDF que já está no destino (o arquivo começa com `%PDF-`) volta
sem pedido; o arquivo que não começa assim (vazio, uma página HTML) é
baixado outra vez.

* **Parâmetros:**
  * **cd_processo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `cd_processo` do cjpg.
  * **cd_foro** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*float*](https://docs.python.org/3/builtins/functions.html#float)) – Coluna `cd_foro` do cjpg; o `float`
    inteiro (`126.0`) da coluna lida de CSV também vale.
  * **cd_documento** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*float*](https://docs.python.org/3/builtins/functions.html#float)) – Coluna `cd_documento` do cjpg,
    também como `float` inteiro.
  * **nm_alias** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*float*](https://docs.python.org/3/builtins/functions.html#float) *|* *None*) – Coluna `nm_alias` do cjpg, que costuma
    vir vazia no TJSP (`NaN` quando lida de CSV). Default `None`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino. Default
    [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path). O PDF vai para
    `<diretorio>/sentencas/<cd_processo>_<cd_documento>.pdf`.
* **Levanta:**
  * **EntradaInvalidaError** – Código vazio ou fora do formato do eSAJ.
        Herda de `ValueError`.
  * **PastaInesperadaError** – A página da pasta não veio.
  * **DocumentoNaoPdfError** – `getPDF.do` respondeu sem `%PDF-`.
* **Retorna:**
  Caminho do PDF gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")  # ou o TJMS
>>> df = tjsp.cjpg("atraso de voo", paginas=1)
>>> linha = df.iloc[0]
>>> caminho = tjsp.baixar_sentenca(linha.cd_processo, linha.cd_foro, linha.cd_documento, linha.nm_alias)
```

#### baixar_sentencas(cjpg, diretorio=None, `*`, retomada=None)

Baixa o PDF da sentença de cada linha do cjpg; ver [`baixar_sentenca()`](#juscraper.courts.tjsp.client.TJSPScraper.baixar_sentenca).

* **Parâmetros:**
  * **cjpg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de `cjpg`, ou qualquer tabela com as
    colunas `cd_processo`, `cd_foro`, `nm_alias` e
    `cd_documento`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino. Default [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável. Com ela, cada linha vai para a
    pasta assim que baixada, e repetir a chamada com a mesma tabela e
    a mesma pasta baixa só as que faltam, que falharam por motivo
    passageiro, inclusive `nao_pdf` (a de `entrada_invalida` fica), ou
    cujo PDF não está mais no caminho gravado; a
    tabela devolvida é a da pasta, com índice novo. A pasta com
    outra tabela levanta `PastaRecusadaError` antes de qualquer
    pedido. Ver `docs/api-conventions.md` > “Coleta retomável”.
* **Levanta:**
  **pydantic.ValidationError** – `cjpg` que não é `DataFrame`, ou
      `diretorio` ou `retomada` de tipo errado; nada é pedido.
* **Retorna:**
  As linhas de entrada com `caminho_sentenca` (`None`
  : quando falhou) e `motivo_falha`. O motivo é `entrada_invalida`,
    `nao_pdf`, `resposta_inesperada` ou um motivo de rede de
    `MOTIVOS_FALHA`; as falhas saem
    também num único `UserWarning` ao fim. O primeiro
    `bloqueio_anti_bot` encerra o lote: as linhas seguintes saem
    com o mesmo motivo, sem pedido ao tribunal. O mesmo vale para
    o `erro_de_gravacao`, do PDF que chegou e não pôde ser
    gravado (disco cheio, pasta sem permissão). No TJSP, a linha
    que veio do eproc (`fonte="eproc"`) sai com
    `entrada_invalida`, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")  # ou o TJMS
>>> cjpg = tjsp.cjpg("dano moral", paginas=1)
>>> cjpg = tjsp.baixar_sentencas(cjpg, diretorio="sentencas")
```

#### cpopg(id_cnj, `*`, baixar_movimentacoes=True, download_pecas=False, diretorio=None, retomada=None)

Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraídas.

Baixa numa pasta nova de [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path)
(`cpopg_composto/<data>_<sufixo>`) e, ao terminar, apaga só ela: o
que um `cpopg_download` anterior ou o usuário deixou ali não é lido
nem apagado.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles (lista, tupla, a coluna de um
    DataFrame). O número inválido vira a linha
    `entrada_invalida` de `basicos`, sem derrubar o lote.
  * **baixar_movimentacoes** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Com `False`, a tabela das movimentações
    sai vazia (menos na página no formato antigo, que já traz a
    lista), e cada processo deixa de custar um pedido a mais por
    cinco movimentações, mais um.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Com `True`, baixa também o PDF de cada documento
    público das movimentações, sem login, com dois pedidos por
    documento; o documento com senha fica de fora. Exige
    `baixar_movimentacoes=True` e `diretorio`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Onde ficam os PDFs de `download_pecas`, em
    `<diretorio>/cpopg/<cnj>/documentos/<cdDocumento>.pdf`. Só
    com `download_pecas=True`.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: repetida com os mesmos
    argumentos e a mesma pasta, a chamada consulta só os processos
    que faltam ou que falharam por motivo passageiro
    (`nao_encontrado` e `entrada_invalida` ficam) e, com
    `download_pecas`, os gravados com um PDF que sumiu de
    `diretorio` (no TJMS, cada um com o reCAPTCHA). A consulta
    refeita que falha ou não acha o processo gravado com os dados
    mantém as tabelas dele, com aviso. Ver “Coleta retomável” em
    `docs/api-conventions.md`.
* **Levanta:**
  * **pydantic.ValidationError** – Quando `download_pecas` não combina com
        `baixar_movimentacoes` ou `diretorio`, antes de qualquer
        pedido.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `id_cnj` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando nenhum arquivo baixado pode ser lido e nenhum
        processo falhou no download; a pasta da chamada fica, e o erro
        traz o caminho dela.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Quando `retomada` guarda outra busca, está
        corrompida, tem arquivos alheios ou é usada por outra
        execução, antes de qualquer pedido. Subclasse de `ValueError`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, quando a coleta para com
        processo gravado; `.resultado` traz `basicos` da pasta.
* **Retorna:**
  Tabelas `basicos`, `partes`, `movimentacoes`,
  : `peticoes_diversas`, `audiencias`, `historico_classes`,
    `incidentes` e `delegacia`, ligadas a `basicos` por
    `id_cnj`, o número pedido, e `cd_processo`, o código do
    processo no eSAJ, que não muda entre chamadas; use as duas
    colunas, porque a busca de dois números pedidos pode listar
    o mesmo processo. `file_path` é o arquivo lido, que o
    `cpopg` apaga ao terminar. O bloco que a página não tem sai
    como tabela vazia, com as colunas. `basicos` tem uma linha por
    processo que a busca do número lista, e ela pode listar
    mais de um (o processo e um incidente, por exemplo): as
    linhas têm o mesmo `id_cnj` e `cd_processo` diferentes,
    e o `processo` é o número que cada página traz. Todo CNJ pedido, e só ele, aparece em
    `basicos`, com o número em `processo` (`None` na
    célula vazia) e `motivo_falha` `None` quando lido; o que
    falhou tem só `processo` e o motivo (`nao_encontrado`,
    `entrada_invalida`, `http_<status>`, `conexao`,
    `timeout`, `limite_de_requisicoes`, `erro_de_gravacao` ou
    `resposta_inesperada`, este também para o arquivo que não
    pode ser lido), e as falhas saem num único `UserWarning`. O
    processo em segredo de justiça (a página pede a senha) fica
    fora das tabelas, num `UserWarning` à parte, só na chamada que fez a
    consulta. Em `basicos`,
    `situacao` é a do cabeçalho (“Extinto”, “Suspenso” etc.), e
    `tipo_distribuicao`, o texto depois de “ - “ em “dd/mm/aaaa
    às hh:mm - Livre” (“Livre”, “Prevenção”, “Dependência (<CNJ>)”
    etc.), `data_distribuicao` sai em `date` e
    `data_hora_distribuicao`, em `datetime`, com a hora. `partes` traz também as partes que a página
    só mostra depois de “Mais”, e `reu_preso` diz se a parte tem
    a marca “Réu Preso”, que indica que o réu esteve preso em
    algum momento do processo, e não que está preso hoje.
    `incidentes` traz a classe, o CNJ (`id_incidente`, `None`
    no incidente numerado, como “Progressão de Regime - 00001”) e
    `cd_incidente`; `delegacia`, os documentos da polícia
    (comunicação de prisão em flagrante, inquérito, boletim de
    ocorrência). `movimentacoes` traz a lista completa;
    `cd_documento` e `documento_publico` dizem se a linha tem
    documento e se ele abre sem senha, e `caminho_documento`, o
    PDF baixado (`None` sem `download_pecas`, com senha ou com
    falha, que sai num `UserWarning`). A coluna `data` das
    tabelas sai em `date`; as datas saem vazias quando o eSAJ
    grava a data que falta como 30/12/1899. Com `retomada`, as
    tabelas são as da pasta, na ordem de `id_cnj`.
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)]

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ, como o TJSP
>>> tabelas = tjac.cpopg("0000000-00.0000.8.01.0001")
>>> partes = tabelas["partes"]
```

#### cpopg_download(id_cnj, `*`, diretorio=None, baixar_movimentacoes=True, download_pecas=False, retomada=None)

Baixa as páginas HTML do CPOPG.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path).
    Com `retomada`, só junto de `download_pecas=True`.
  * **baixar_movimentacoes** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Como no [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg). Com `True`, baixa de
    novo o processo que a pasta guarda sem as movimentações.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Com `True`, grava também o PDF de cada documento
    público das movimentações em
    `<diretorio>/cpopg/<cnj>/documentos/<cdDocumento>.pdf`, como
    no [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg), e baixa de novo o processo que a pasta guarda
    com documento público sem PDF, pedindo só os PDFs que faltam.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Como no [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg); cada processo vai para a pasta
    com as tabelas, e não em HTML, e os PDFs de `download_pecas`,
    para `diretorio`.
* **Retorna:**
  `{CNJ formatado: motivo_falha}` dos processos que ficaram sem
  : arquivo, com os motivos de [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg); vazio quando todos
    foram baixados. As falhas também saem num `UserWarning` (o
    processo que pede a senha, num aviso à parte) e ficam gravadas
    na pasta, e [`cpopg_parse()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg_parse) as devolve em `basicos`. Com
    `retomada`, a pasta dela, que [`cpopg_parse()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg_parse) lê.
* **Levanta:**
  * **pydantic.ValidationError** – Com `download_pecas=True` e
        `baixar_movimentacoes=False`, antes de qualquer pedido.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `id_cnj` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `diretorio` e `retomada` vêm juntos sem
        `download_pecas=True`, antes de qualquer pedido.
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cpopg_parse(path)

Lê os arquivos baixados do CPOPG e devolve um dict de DataFrames.

`basicos` traz a coluna `motivo_falha`, como no [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg):
o arquivo que não pode ser lido e o processo que
[`cpopg_download()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg_download) não baixou nessa pasta saem numa linha com o
motivo, e as falhas, num `UserWarning`. A pasta de `retomada`
se lê sem aviso, que sai no download.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Arquivo HTML ou diretório com os arquivos baixados por
  [`cpopg_download()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg_download), ou a pasta de `retomada`.
* **Retorna:**
  Um DataFrame por tabela, nas chaves `basicos`, `partes`,
  : `movimentacoes`, `peticoes_diversas`, `audiencias`,
    `historico_classes`, `incidentes` e `delegacia`, como em
    [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg). `id_cnj` sai da pasta do arquivo, e
    `cd_processo`, do nome que o download lhe deu: no arquivo
    movido ou renomeado, os dois saem `None`, e `file_path`
    liga as tabelas.
* **Levanta:**
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `path` é um diretório sem falha de download
        registrada e nenhum arquivo dele pode ser lido, ou quando
        `path` é um arquivo com extensão diferente de `.html`. Ver
        `cpopg_parse_manager`.
  * [**FileNotFoundError**](https://docs.python.org/3/builtins/exceptions.html#FileNotFoundError) – Quando `path` não existe.
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)]

#### cposg(id_cnj, `*`, retomada=None)

Consulta processos de segundo grau pelo número CNJ.

Baixa numa pasta nova de [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path)
(`cposg_composto/<data>_<sufixo>`) e, ao terminar, apaga só ela: o
que um `cposg_download` anterior ou o usuário deixou ali não é lido
nem apagado.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, como no [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `id_cnj` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Quando `retomada` guarda outra busca, está
        corrompida, tem arquivos alheios ou é usada por outra
        execução, antes de qualquer pedido. Subclasse de `ValueError`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, quando a coleta para com
        processo gravado; `.resultado` traz a tabela da pasta.
* **Retorna:**
  *Uma linha por processo que a busca de cada número lista* –

  a
  : apelação e cada incidente dela (embargos de declaração,
    agravo interno) saem em linhas próprias, com o mesmo
    `id_cnj`, o número pedido. `cd_processo`, o código do
    processo no eSAJ, distingue as linhas; antes de um `merge`
    pelo número, escolha a linha de cada um, pela `classe`, por
    exemplo. Todo número pedido aparece, e só ele. `processo` é
    o número da página (`None` na célula vazia), igual ao
    pedido salvo no incidente cujo cabeçalho não o traz e no
    recurso de número próprio. Vêm ainda os dados do processo
    (`data` em `date` nas listas `movimentacoes` e
    `decisoes`) e `motivo_falha`: `None` no processo
    lido; no que falhou, os motivos do [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg), em que
    `nao_encontrado` quer dizer que a consulta de 2º grau não
    mostra o número. As falhas saem num único `UserWarning`. Com
    `retomada`, a tabela da pasta, na ordem de `id_cnj`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> df = tjsp.cposg("0000000-00.0000.0.00.0000")
```

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Diretório de download; sem caminho informado, um temporário criado na primeira leitura.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### listar_assuntos(`*`, grau='2')

Lista os assuntos disponíveis para filtrar.

Baixa a árvore de assuntos do eSAJ para descobrir os IDs aceitos pelo
filtro `assunto` de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg) (e `assunto` de `cjpg` no TJSP e no TJMS).

* **Parâmetros:**
  **grau** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"2"` (segundo grau / cjsg, default) ou `"1"` (primeiro
  grau / cjpg), só nos tribunais com `cjpg` (`EsajCjpgScraper`).
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `grau` não está disponível neste tribunal.
* **Retorna:**
  Árvore de assuntos (mesmas colunas de
  : [`listar_classes()`](#juscraper.courts.tjsp.client.TJSPScraper.listar_classes)). Só as linhas com `selecionavel=True`
    valem como filtro.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ
>>> assuntos = tjac.listar_assuntos(grau="2")
```

#### listar_classes(`*`, grau='2')

Lista as classes processuais disponíveis para filtrar.

Baixa a árvore de classes do eSAJ para descobrir os IDs aceitos pelo
filtro `classe` de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg) (e `classe` de `cjpg` no TJSP e no TJMS).

* **Parâmetros:**
  **grau** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"2"` (segundo grau / cjsg, default) ou `"1"` (primeiro
  grau / cjpg), só nos tribunais com `cjpg` (`EsajCjpgScraper`).
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `grau` não está disponível neste tribunal.
* **Retorna:**
  Árvore de classes (colunas `id`, `nome`,
  : `id_pai`, `nivel`, `selecionavel`, `caminho`). Só as
    linhas com `selecionavel=True` valem como filtro.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> classes = tjsp.listar_classes()
>>> classes.loc[classes["selecionavel"], ["id", "nome"]].head()
```

#### listar_comarcas()

Lista as comarcas, com o id aceito pelo filtro `comarca` de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg) (popup “Comarcas”).

* **Retorna:**
  Uma linha por comarca, colunas `id` (o `cdComarca`) e `nome`.
  : O id pode repetir: no TJCE e no TJAL, o `1` é também de
    “Conversão”.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> comarcas = jus.scraper("tjsp").listar_comarcas()
>>> ids = comarcas.loc[comarcas["nome"].isin(["Campinas", "Jundiaí"]), "id"].tolist()
```

#### listar_facetas_eproc(pesquisa='', `*`, grau='1', \*\*kwargs)

Lista os assuntos, classes, órgãos e magistrados de uma busca no eproc do TJSP, com as contagens.

São os nomes que os filtros `assunto_eproc`, `classe_eproc`,
`vara_eproc`, `orgao_julgador_eproc` e `relator_eproc` de
[`cjpg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg) e [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg) aceitam. O portal não publica a lista à
parte: ela sai da própria busca e só traz o que tem alguma decisão
nela. O mesmo tema costuma aparecer com vários nomes (“Usucapião
Extraordinária”, “Usucapião Extraordinária (Direito Civil)”); quem
filtra por um só perde as decisões dos outros.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo livre, como no [`cjpg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg) e no [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg).
  * **grau** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"1"`, as decisões do [`cjpg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg); `"2"`, as do
    [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg), do tribunal e do Colégio Recursal (só as de um,
    com `turmas_recursais=False` ou `segundo_grau=False`).
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Os filtros do eproc de [`cjpg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg) ou de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg),
    como `data_julgamento_inicio` e `tipo_decisao`. Com um
    filtro pelo nome, as listas dos outros campos contam só as
    decisões dele, e a do próprio campo vem inteira, como no
    portal.
* **Retorna:**
  Uma linha por valor, com `filtro` (o parâmetro que o recebe),
  : `valor` e `n` (decisões), na ordem do portal, da maior
    contagem para a menor; vazia quando a busca não acha nada.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um filtro desconhecido é passado, ou `paginas`,
        `retomada`, `count_only` ou `auto_chunk`, que não valem aqui.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `grau` não é `"1"` nem `"2"`, quando
        falta o termo, o número e a data, ou quando um filtro pelo
        nome não existe na busca.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – Quando o portal recusa o pedido duas vezes, com 5 minutos entre elas.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> facetas = tjsp.listar_facetas_eproc("usucapião", data_julgamento_inicio="01/12/2026")
>>> assuntos = facetas[facetas["filtro"] == "assunto_eproc"]
>>> nomes = assuntos.loc[assuntos["valor"].str.contains("Usucapião"), "valor"].tolist()
>>> df = tjsp.cjpg("usucapião", fonte="eproc", assunto_eproc=nomes,
...                data_julgamento_inicio="01/12/2026")
```

#### listar_juizes_prolatores()

Lista os juízes de primeiro grau, com o id aceito pelo filtro `juiz_prolator` de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg).

* **Retorna:**
  Uma linha por pessoa, colunas `id` e `nome`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> juizes = jus.scraper("tjsp").listar_juizes_prolatores()
```

#### listar_orgaos(`*`, grau='2')

Lista os órgãos julgadores (seções) de segundo grau.

Baixa a árvore de seções do eSAJ para descobrir os IDs aceitos pelo
filtro `orgao_julgador` de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg). Só existe no segundo grau.

* **Parâmetros:**
  **grau** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"2"` (segundo grau / cjsg). Único valor aceito.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `grau` não está disponível neste tribunal.
* **Retorna:**
  Árvore de órgãos julgadores (mesmas colunas de
  : [`listar_classes()`](#juscraper.courts.tjsp.client.TJSPScraper.listar_classes)).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ
>>> orgaos = tjac.listar_orgaos(grau="2")
```

#### listar_relatores(`*`, grau='2')

Lista os relatores, com o id aceito pelo filtro `relator` de [`cjsg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjsg) (popup “Relatores”).

* **Parâmetros:**
  **grau** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"2"` (cjsg, default) ou `"1"`, os magistrados do `relator`
  do `cjpg`, só nos tribunais com `cjpg` (TJSP e TJMS).
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `grau` não está disponível neste tribunal.
* **Retorna:**
  Uma linha por pessoa, colunas `id` e `nome`. No TJSP, o juiz
  : do Colégio Recursal tem linha própria (”- Colégio Recursal”).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> relatores = jus.scraper("tjsp").listar_relatores()
```

#### listar_varas(`*`, grau='1')

Lista as varas de primeiro grau disponíveis para filtrar (cjpg).

Baixa a árvore de varas do eSAJ para descobrir os IDs aceitos pelo
filtro `vara` de [`cjpg()`](#juscraper.courts.tjsp.client.TJSPScraper.cjpg). A árvore agrupa as varas por
comarca/foro, então `id_pai`/`caminho` carregam essa hierarquia.

* **Parâmetros:**
  **grau** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"1"` (primeiro grau / cjpg). Único valor aceito.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `grau` não está disponível.
* **Retorna:**
  Árvore de varas (colunas `id`, `nome`,
  : `id_pai`, `nivel`, `selecionavel`, `caminho`).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")  # ou o TJMS
>>> varas = tjsp.listar_varas()
```

#### *property* url_cpopg *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

a raiz das páginas do `cpopg`.

* **Type:**
  `BASE_URL` mais `CPOPG_PATH`

#### cposg_download(id_cnj, `*`, diretorio=None, retomada=None)

Baixa as páginas HTML do CPOSG.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjsp.client.TJSPScraper.download_path).
    Não combina com `retomada`.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Como no [`cposg()`](#juscraper.courts.tjsp.client.TJSPScraper.cposg); cada processo vai para a pasta
    com as linhas do [`cposg()`](#juscraper.courts.tjsp.client.TJSPScraper.cposg), e não em HTML.
* **Retorna:**
  `{CNJ formatado: motivo_falha}` dos processos que ficaram sem
  : arquivo, com os motivos de [`cposg()`](#juscraper.courts.tjsp.client.TJSPScraper.cposg); vazio quando todos
    foram baixados. As falhas também saem num `UserWarning` e
    ficam gravadas na pasta, e [`cposg_parse()`](#juscraper.courts.tjsp.client.TJSPScraper.cposg_parse) as devolve no
    DataFrame. Com `retomada`, a pasta dela, que
    [`cposg_parse()`](#juscraper.courts.tjsp.client.TJSPScraper.cposg_parse) lê.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `id_cnj` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `diretorio` e `retomada` vêm juntos, antes de
        qualquer pedido.
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cposg_parse(path)

Lê os arquivos HTML baixados por [`cposg_download()`](#juscraper.courts.tjsp.client.TJSPScraper.cposg_download).

Com a coluna `motivo_falha`, como no [`cposg()`](#juscraper.courts.tjsp.client.TJSPScraper.cposg): o arquivo que não
pode ser lido e o processo que [`cposg_download()`](#juscraper.courts.tjsp.client.TJSPScraper.cposg_download) não baixou nessa
pasta saem numa linha com o motivo, e as falhas, num `UserWarning`.
A pasta de `retomada` se lê sem aviso, que sai no download.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Arquivo HTML de um processo, pasta do download (ou a
  subpasta `cposg` dela), ou a pasta de `retomada`.
* **Retorna:**
  Uma linha por arquivo, com `processo`, `id_cnj` (o número da
  : pasta do arquivo, `None` no arquivo fora dela),
    `cd_processo` (o código do nome do arquivo, `None` no
    arquivo com outro nome e na pasta de `retomada` gravada
    antes desta coluna), os dados do processo e
    `motivo_falha`.
* **Levanta:**
  * [**FileNotFoundError**](https://docs.python.org/3/builtins/exceptions.html#FileNotFoundError) – Quando `path` não existe.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando a pasta não tem arquivo de processo nem falha
        de download registrada, como no [`cpopg_parse()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg_parse).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### vinculos(processos, `*`, retomada=None)

Lista os processos ligados a cada número: recursos, cumprimentos de sentença, principal e apensos.

Consulta cada número nos dois graus, e `fonte` diz de qual veio a
linha: a página de 1º grau (`cpopg`) traz os cumprimentos de sentença
e os incidentes; a de 2º grau (`cposg`), a apelação, que tem o mesmo
número, o agravo de instrumento, que tem número próprio, e, a partir do
agravo, o processo principal. Nada é inferido por partes ou assunto.
Segue um nível só: os embargos de declaração de um agravo saem quando o
número pedido é o do agravo. As movimentações não são baixadas.

* **Parâmetros:**
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, como no [`cpopg()`](#juscraper.courts.tjsp.client.TJSPScraper.cpopg), com uma
    subpasta por consulta, `cpopg` e `cposg`: a chamada
    repetida consulta de novo só o grau que falhou.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `processos` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * **pydantic.ValidationError** – Quando o número solto é inválido, antes
        de qualquer pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Quando `retomada` guarda outra busca, está
        corrompida, tem arquivos alheios ou é usada por outra
        execução. Subclasse de `ValueError`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, quando o lote de um grau para
        com números sem consulta, ou, com ou sem ela, quando a segunda
        consulta para por um erro inesperado; `.resultado` traz as
        linhas dos dois graus já lidas.
* **Retorna:**
  Uma linha por vínculo em cada `fonte`, na ordem de `processos`;
  : a consulta sem vínculo sai numa linha só, e todo número pedido
    aparece nas duas. `situacao` é `vinculado`;
    `sem_vinculo`, quando a página declara que não há, o que
    vale só para a consulta de `fonte` (a de 1º grau pode dizer
    que não há recursos quando a de 2º traz o agravo); ou
    `nao_informado`, quando a consulta não respondeu ou não tem o
    número (o motivo fica em `motivo_falha`) ou a página não traz
    a seção. O número que só um dos graus tem sai no outro com
    `nao_encontrado`: no `cposg`, a consulta pública não mostra
    recurso, que pode não existir ou estar em segredo de justiça.
    `sentido` é o que o outro processo é para o pedido:
    `derivado`, `principal` ou `relacionado`, quando a página
    não diz qual é o principal. `tipo` é `cumprimento`,
    `recurso` ou `outro`, só pelo nome da classe.
    `processo_vinculado` é o número do outro processo: o mesmo do
    pedido na apelação; o antigo, sem o formato CNJ, quando a página
    de 2º grau só traz esse (“533.01.2009.010301-0”); vazio no
    incidente numerado (“Embargos de Declaração Cível - 50000”).
    O código do eSAJ em `id_vinculado` separa os processos de
    mesmo número. `classe`, `relacao` (o lugar da página) e
    `data` (a do recebimento ou do apensamento) são os da página.
    O processo citado em mais de um lugar da mesma fonte sai uma
    vez; o citado nas duas, uma em cada. As falhas saem também num
    `UserWarning`, menos o `nao_encontrado` num grau só.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsp = jus.scraper("tjsp")
>>> df = tjsp.vinculos("0016674-44.2023.8.26.0100")
>>> df[["fonte", "situacao", "processo_vinculado", "classe"]]
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjsp.schemas.InputCJSGTJSP

Base: `InputCJSGEsajBase`, `InputCJSGEprocTJSP`, `_PesquisaAte120`, `_FonteDaBusca`

Filtros de `TJSPScraper.cjsg()`: os do eSAJ e os do eproc, sem `data_publicacao_*`.

#### *field* numero_recurso *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número do recurso (a coluna `processo`), com ou sem máscara. No eproc, vai em `txtProcesso`, em que o recurso guarda o número do processo de origem.

#### *field* baixar_sg *: [bool](https://docs.python.org/3/builtins/functions.html#bool) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Deprecado, sai na 0.9.0: `True` é `turmas_recursais=False`, e `False`, `segundo_grau=False`.

#### *field* fonte *: Fonte* *= 'esaj'*

Onde buscar: no eSAJ, no eproc ou nos dois, um depois do outro, sem tirar a decisão que estiver nos dois. Com `"eproc"` ou `"ambos"`, o filtro que só o eSAJ entende (os ids de `listar_*` e `ementa`) levanta `ValidationError` antes de qualquer pedido, e também a busca sem `pesquisa`, número nem data de julgamento. Os filtros só do eproc (os `*_eproc`) pedem `fonte="eproc"`.

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.

#### *field* assunto_eproc *: NomeOuLista* *= None*

No eproc (`fonte="eproc"`), o assunto principal, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): um nome ou uma lista, que traz as decisões de qualquer um. O mesmo tema costuma ter vários nomes; os que existem, com as contagens, saem de `listar_facetas_eproc()`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* classe_eproc *: NomeOuLista* *= None*

No eproc, a classe, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `assunto_eproc`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* relator_eproc *: NomeOuLista* *= None*

No eproc, o magistrado que assina a decisão (a coluna `relator`), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `assunto_eproc`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* classe *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_classes()`; com lista, as de qualquer uma.

* **Constraints:**
  - **func** = <function \_so_ids at 0x7fea7ef9a840>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* assunto *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_assuntos()`; com lista, os de qualquer um.

* **Constraints:**
  - **func** = <function \_so_ids at 0x7fea7ef9a840>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* relator *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_relatores()`; com lista, as decisões de qualquer um.

* **Constraints:**
  - **func** = <function \_so_ids at 0x7fea7ef9a840>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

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

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

#### *field* tipo_decisao *: TipoDecisao* *= 'acordao'*

`"acordao"`, os acórdãos; `"monocratica"`, as decisões monocráticas.

#### *field* orgao_julgador_eproc *: NomeOuLista* *= None*

No eproc, o órgão julgador (a coluna `orgao_julgador`), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `assunto_eproc`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* ementa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Termo exigido na ementa.

#### *field* comarca *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_comarcas()`; com lista, as de qualquer uma.

* **Constraints:**
  - **func** = <function \_so_ids at 0x7fea7ef9a840>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* orgao_julgador *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_orgaos()`; com lista, os de qualquer um.

* **Constraints:**
  - **func** = <function \_so_ids at 0x7fea7ef9a840>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* juiz_prolator *: \_IdDoEsaj* *= None*

Juiz de primeiro grau que deu a decisão recorrida: a coluna `id` de `listar_juizes_prolatores()`; com lista, as de qualquer um.

* **Constraints:**
  - **func** = <function \_so_ids at 0x7fea7ef9a840>
  - **json_schema_input_type** = int | str | list[int | str] | None

### *pydantic model* juscraper.courts.tjsp.schemas.InputCJPGTJSP

Base: [`InputCJPGEsaj`](tjms.html.md#juscraper.courts._esaj.schemas.InputCJPGEsaj), `InputCJPGEprocTJSP`, `_PesquisaAte120`, `_FonteDaBusca`

Filtros de `TJSPScraper.cjpg()`: os do eSAJ e os do eproc.

#### *field* data_disponibilizacao_inicio *: DataDoCjpgTJSP* *= None*

Só do eSAJ: a data da disponibilização da sentença (a coluna `data_disponibilizacao`), que pode vir dias depois da data em que ela foi dada. Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_disponibilizacao_fim *: DataDoCjpgTJSP* *= None*

Só do eSAJ: a data da disponibilização da sentença (a coluna `data_disponibilizacao`), que pode vir dias depois da data em que ela foi dada. Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_julgamento_inicio *: JulgamentoNoEproc* *= None*

Só do eproc: a data do julgamento. Com `fonte="esaj"`, é o nome antigo de `data_disponibilizacao_*` e sai na 0.9.0. Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_julgamento_fim *: JulgamentoNoEproc* *= None*

Só do eproc: a data do julgamento. Com `fonte="esaj"`, é o nome antigo de `data_disponibilizacao_*` e sai na 0.9.0. Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* id_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ, com ou sem máscara: as decisões de um processo. No eproc, vai em `txtProcesso`.

#### *field* fonte *: Fonte* *= 'esaj'*

Onde buscar: no eSAJ, no eproc ou nos dois, um depois do outro, sem tirar a decisão que estiver nos dois. Com `"eproc"` ou `"ambos"`, o filtro que só o eSAJ entende (os ids de `listar_*` e `ementa`) levanta `ValidationError` antes de qualquer pedido, e também a busca sem `pesquisa`, número nem data de julgamento. Os filtros só do eproc (os `*_eproc`) pedem `fonte="eproc"`.

#### *field* assunto_eproc *: NomeOuLista* *= None*

No eproc (`fonte="eproc"`), o assunto principal, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): um nome ou uma lista, que traz as decisões de qualquer um. O mesmo tema costuma ter vários nomes; os que existem, com as contagens, saem de `listar_facetas_eproc()`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* classe_eproc *: NomeOuLista* *= None*

No eproc, a classe, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `assunto_eproc`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* relator_eproc *: NomeOuLista* *= None*

No eproc, o magistrado que assina a decisão (a coluna `relator`), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `assunto_eproc`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* classe *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_classes(grau="1")`; com lista, as de qualquer uma.

* **Constraints:**
  - **func** = <function \_so_ids at 0x7fea7ef9a840>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* assunto *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_assuntos(grau="1")`; com lista, os de qualquer um.

* **Constraints:**
  - **func** = <function \_so_ids at 0x7fea7ef9a840>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* relator *: \_IdDoEsaj* *= None*

Magistrado que deu a sentença: a coluna `id` de `listar_relatores(grau="1")`; com lista, as decisões de qualquer um.

* **Constraints:**
  - **func** = <function \_so_ids at 0x7fea7ef9a840>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

#### *field* vara_eproc *: NomeOuLista* *= None*

No eproc, a vara (a coluna `orgao_julgador`), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como `assunto_eproc`.

* **Constraints:**
  - **func** = <function \_sem_item_vazio at 0x7fea7f23d080>
  - **json_schema_input_type** = PydanticUndefined

#### *field* tipo_decisao *: Literal['sentenca', 'monocratica'] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

No eproc, `"sentenca"` ou `"monocratica"` (as demais decisões do juiz); `None`, as duas. Só com `fonte="eproc"`.

#### *field* vara *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_varas()` (ex.: `"1-1-1"`); com lista, as de qualquer uma.

* **Constraints:**
  - **func** = <function \_so_ids at 0x7fea7ef9a840>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* max_passadas *: Annotated[[int](https://docs.python.org/3/builtins/functions.html#int), Field(ge=1, le=10, exclude=True, description='O portal embaralha as decisões entre as páginas, e uma passada pode perder algumas. Na busca inteira (sem \`\`paginas\`\`, \`\`retomada\`\` nem \`\`count_only\`\`), se as decisões distintas não chegam ao total anunciado, a busca é percorrida de novo, até \`\`max_passadas\`\` vezes contando a primeira, ou até uma passada não trazer nada novo. \`\`1\`\` desliga.')]* *= 3*

O portal embaralha as decisões entre as páginas, e uma passada pode perder algumas. Na busca inteira (sem `paginas`, `retomada` nem `count_only`), se as decisões distintas não chegam ao total anunciado, a busca é percorrida de novo, até `max_passadas` vezes contando a primeira, ou até uma passada não trazer nada novo. `1` desliga.

* **Constraints:**
  - **ge** = 1
  - **le** = 10

#### *field* tentativas_no_zero *: Annotated[int, Field(ge=1, le=10, exclude=True, description=f'Máximo de consultas à busca que volta sem resultados, contando a primeira. A segunda confirma o zero; as seguintes só saem enquanto ele demora {ZERO_DEMORADO:g} s ou mais, com pausas crescentes ({PAUSA_ANTES_DE_CONFIRMAR_ZERO:g} s, depois {PAUSA_DO_ZERO:g}, {2 \* PAUSA_DO_ZERO:g}, {3 \* PAUSA_DO_ZERO:g} s), depois de um aviso (\`\`BuscaVaziaRepetidaWarning\`\`); se o último zero ainda é demorado (o tempo estourado do portal), emite \`\`UserWarning\`\`. \`\`1\`\` desliga a confirmação do zero.')]* *= 5*

Máximo de consultas à busca que volta sem resultados, contando a primeira. A segunda confirma o zero; as seguintes só saem enquanto ele demora 25 s ou mais, com pausas crescentes (10 s, depois 30, 60, 90 s), depois de um aviso (`BuscaVaziaRepetidaWarning`); se o último zero ainda é demorado (o tempo estourado do portal), emite `UserWarning`. `1` desliga a confirmação do zero.

* **Constraints:**
  - **ge** = 1
  - **le** = 10

### *pydantic model* juscraper.courts._esaj.schemas.InputCPOPGEsaj

Base: `InputCPOPGDownloadEsaj`, `DownloadPecasMixin`

Filtros de `EsajCpopgScraper.cpopg()`.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* download_pecas *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* id_cnj *: IdCnjDoLote* *[Required]*

* **Constraints:**
  - **tipo_do_item** = <class ‘str’>
  - **recusa** = Recusa(texto=’id_cnj deve ser um número CNJ ou uma coleção deles’, coluna=’id_cnj’, dica=None)
  - **id_solto** = True
  - **item** = <function \_sem_celula_vazia at 0x7fea7f23fb00>
  - **digitos** = (20,)
  - **na_lista** = False

#### *field* baixar_movimentacoes *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

### *pydantic model* juscraper.courts.tjsp.schemas.InputCPOSGTJSP

Base: `ConsultaPorCnjEsaj`

Filtros de `TJSPScraper.cposg()` e `TJSPScraper.cposg_download()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* id_cnj *: IdCnjDoLote* *[Required]*

* **Constraints:**
  - **tipo_do_item** = <class ‘str’>
  - **recusa** = Recusa(texto=’id_cnj deve ser um número CNJ ou uma coleção deles’, coluna=’id_cnj’, dica=None)
  - **id_solto** = True
  - **item** = <function \_sem_celula_vazia at 0x7fea7f23fb00>
  - **digitos** = (20,)
  - **na_lista** = False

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

### *pydantic model* juscraper.courts._esaj.schemas.InputBaixarAcordaosEsaj

Base: `InputBaixarDoCjsgBase`

Filtros de `EsajAcordaoCjsgScraper.baixar_acordaos()` e `baixar_acordaos_por_processo()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*

### *pydantic model* juscraper.courts._esaj.schemas.InputBaixarSentencasEsaj

Base: `DiretorioMixin`, `RetomadaMixin`

Filtros de `EsajSentencaScraper.baixar_sentencas()` (TJSP e TJMS).

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjpg *: TabelaDeEntrada* *[Required]*
