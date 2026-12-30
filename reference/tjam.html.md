# TJAM: `TJAMScraper`

Referência completa do raspador do TJAM. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJAM](../tribunais/tjam.html.md).

### *class* juscraper.courts.tjam.client.TJAMScraper

Base: `EsajCposgScraper`, `EsajAcordaoScraper`

Raspador do Tribunal de Justiça do Amazonas, na plataforma eSAJ.

Oferece o `cjsg`, o `cpopg` (com os documentos públicos das
movimentações por `download_pecas`; ver `juscraper.courts._esaj.cpopg`),
o `cposg` (`juscraper.courts._esaj.cposg`) e o PDF do acórdão pela movimentação do processo
(`baixar_acordao_por_processo`). A consulta de 2º grau fica em
`cposgcr/`: `cposg/open.do` responde 503 e `cposg5/open.do` leva ao
login do portal. A rota direta do `cd_acordao` do cjsg pede reCAPTCHA,
com ou sem `casChecked` (sonda de 2026-12-15); ver
`juscraper.courts._esaj.acordao`.

O tribunal passou ao Projudi, e só o eSAJ é consultado aqui: o processo que
nasceu no Projudi sai `nao_encontrado`, e o que foi levado para lá vem
numa cópia parada no dia da mudança, com
`ProcessoEmOutroSistemaWarning`.

#### LACUNAS_CJSG *: ClassVar[[tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[LacunaDaBusca, ...]]* *= (LacunaDaBusca(inicio=datetime.date(2024, 9, 1), fim=None, medida_em=datetime.date(2026, 12, 29), texto='a busca só tinha as decisões do eSAJ, e o tribunal passou ao Projudi: os acórdãos caíam de 11.131 em agosto de 2024 para 4.927 em setembro e 2.669 em outubro; eram 241 em todo o ano de 2025 e nenhum em 2026', data='julgamento', conferir='compare com o ComunicaCNJ ou o DataJud, porque o que sobra no eSAJ pode não representar o tribunal'),)*

a busca que alcança um deles avisa.

* **Type:**
  Os períodos em que o `cjsg` do portal tem poucas decisões

#### INPUT_CJSG

apelido de [`InputCJSGEsajPuro`](tjac.html.md#juscraper.courts._esaj.schemas.InputCJSGEsajPuro)

#### \_\_init_\_(`*`, download_path=None, sleep_time=1.0, \*\*kwargs)

Resolve os perfis de requisição; a sessão HTTP nasce no primeiro uso.

* **Parâmetros:**
  * **tribunal_name** – Sigla do tribunal; vazio usa o nome da classe.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, entre requisições sucessivas.
  * **politica** – Ajustes por campo dos perfis de `perfis_http`, como
    `{"cjsg": {"timeout": 60}}`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Não aceita outros nomes; qualquer um levanta `TypeError`,
    que orienta a usar `politica` quando o nome é de tentativa ou prazo.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
* **Tipo de retorno:**
  None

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
    [`download_path`](#juscraper.courts.tjam.client.TJAMScraper.download_path). O acórdão vai para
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

Baixa o PDF da decisão de cada linha do cjsg; ver [`baixar_acordao_por_processo()`](#juscraper.courts.tjam.client.TJAMScraper.baixar_acordao_por_processo).

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de `cjsg`, de acórdãos ou de monocráticas, ou
    qualquer tabela com as colunas `processo` e
    `data_julgamento`. As colunas `data_publicacao` e
    `tipo_decisao`, que a saída do `cjsg` traz, dizem qual
    documento é o da linha; sem elas, a linha de monocrática não é
    baixada, e o acórdão se escolhe só pela data de julgamento.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino. Default [`download_path`](#juscraper.courts.tjam.client.TJAMScraper.download_path).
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

#### cjsg(pesquisa, paginas=None, \*\*kwargs)

Busca acórdãos do 2º grau e das turmas recursais (CJSG); monocráticas, só com `tipo_decisao`.

Vêm as decisões do tribunal e as do Colégio Recursal (as turmas
recursais dos juizados), na mesma busca, e a coluna `instancia` diz
de quem é cada uma. `turmas_recursais=False` traz só as do tribunal,
e `segundo_grau=False`, só as das turmas.

Baixa e lê como [`cjsg_download()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg_download) e [`cjsg_parse()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg_parse) e remove o
diretório temporário antes de retornar. Se a leitura falha, ou o
download depois de gravar alguma página, o diretório fica, e o erro
diz o caminho dele.

O eSAJ aceita até 1 ano entre o início e o fim de cada data. Com
`auto_chunk` (o default), o intervalo de julgamento maior é dividido
em janelas (o de publicação, não), e o acórdão (`cd_acordao`) que aparece
em duas sai uma vez; com `count_only=True`, o total é a soma das
janelas, com os repetidos.

O filtro `data_julgamento_*` é aplicado pelo portal. No TJSP, parte
dos acórdãos de 2019 e 2021 casa com ele no dia seguinte ao da
`data_julgamento` mostrada (em 30/11/2026, a janela de 01/06/2021
trouxe 8 de 41 acórdãos com data 31/05/2021, que não saíram na janela
de 31/05/2021). A janela pode trazer linhas da véspera do início e
deixar de fora as do último dia. As linhas vêm como o portal as
devolve, e um `UserWarning` diz quantas têm `data_julgamento` fora
do intervalo pedido. Para recortar pela data mostrada, peça um dia a
mais no fim e filtre `data_julgamento` localmente. Outros
comportamentos do portal estão em “Comportamentos do portal que
parecem erros”, na página Convenções da API da documentação.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo da pesquisa livre do portal, procurado no texto da
    decisão, e não só na ementa; para exigir o termo na ementa, use
    `ementa`. Palavras soltas trazem as decisões com todas elas;
    aspas buscam a frase exata.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas. Ignorado com
    `count_only=True`, com `UserWarning`, como `retomada`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgesajpuro) de `InputCJSGEsajPuro`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado.
  * **ValidationError** – Quando um filtro tem formato inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando o intervalo de publicação passa de 1 ano, ou o
        de julgamento, com `paginas` (fora de `count_only`) ou com
        `auto_chunk=False`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Quando a coleta para depois de baixar parte
        do resultado, ou parte das páginas baixadas não pode ser lida;
        o que foi lido vai em `.resultado`.
* **Retorna:**
  Uma linha por acórdão, com as colunas de `OutputCJSGEsaj`;
  : `int` com o total de resultados quando `count_only=True`.
    `data_julgamento` e `data_publicacao` vêm em `date`, como
    nos demais tribunais, e saem vazias (`NaT`) quando falta a
    data ou o eSAJ grava 30/12/1899, a data que ele põe no lugar
    da que falta. `classe` e `assunto` separam o
    `classe_assunto` pela lista de classes do portal; onde ela
    não diz onde a classe termina, os dois ficam vazios, e um
    `UserWarning` diz em quantas linhas.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame) | *TotalDeResultados*

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ
>>> df = tjac.cjsg("dano moral", paginas=range(1, 3),
...                data_julgamento_inicio="01/01/2024")
>>> n = tjac.cjsg("dano moral", count_only=True)
```

#### cjsg_download(pesquisa, paginas=None, diretorio=None, \*\*kwargs)

Baixa as páginas HTML brutas do CJSG (sem parsear).

Recebe os parâmetros de [`cjsg()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg). Se o download falha depois de
gravar alguma página, o diretório fica, e o erro leva o caminho dele
numa nota.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo livre buscado.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjam.client.TJAMScraper.download_path).
    Não combina com `retomada`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Os filtros de [`cjsg()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg).
* **Retorna:**
  Caminho do diretório onde os HTMLs foram salvos; com `retomada`,
  : a pasta dela, que [`cjsg_parse()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg_parse) lê.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `diretorio` e `retomada` vêm juntos, antes de
      qualquer pedido.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjsg_parse(path)

Lê os arquivos HTML baixados por [`cjsg_download()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg_download), ou a pasta de `retomada`.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Arquivo HTML ou diretório com os arquivos baixados,
  percorrido de forma recursiva; ou a pasta de `retomada`
  (com `retomada.sqlite`), lida na ordem da coleta
  (`ler_pasta_do_esaj()`). Os acórdãos repetidos entre
  janelas saem no [`cjsg()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg), e não aqui.
* **Retorna:**
   *(pd.DataFrame)* –

  Uma linha por acórdão; vazio quando o diretório
  : não tem arquivo HTML ou nenhuma página traz resultados.
* **Levanta:**
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Quando parte dos arquivos de um diretório não
        pode ser lida; `.resultado` traz o DataFrame das páginas lidas.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando nenhum arquivo de um diretório pode ser lido.
  * [**FileNotFoundError**](https://docs.python.org/3/builtins/exceptions.html#FileNotFoundError) – Quando `path` não existe.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cpopg(id_cnj, `*`, baixar_movimentacoes=True, download_pecas=False, diretorio=None, retomada=None)

Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraídas.

Baixa numa pasta nova de [`download_path`](#juscraper.courts.tjam.client.TJAMScraper.download_path)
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
    consulta. O processo que o tribunal levou para outro sistema
    sai com a cópia que ficou no eSAJ, parada no dia da mudança, e um
    `ProcessoEmOutroSistemaWarning`
    (só com as movimentações, que trazem o registro da mudança).
    Nessas linhas de `basicos`, `outro_sistema` traz o nome do
    sistema novo (“Projudi”, “PJe”, “eproc”); vazia, ela diz que
    esse registro não foi visto, e não que o processo segue no
    eSAJ. Em `basicos`,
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
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjam.client.TJAMScraper.download_path).
    Com `retomada`, só junto de `download_pecas=True`.
  * **baixar_movimentacoes** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Como no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg). Com `True`, baixa de
    novo o processo que a pasta guarda sem as movimentações.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Com `True`, grava também o PDF de cada documento
    público das movimentações em
    `<diretorio>/cpopg/<cnj>/documentos/<cdDocumento>.pdf`, como
    no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg), e baixa de novo o processo que a pasta guarda
    com documento público sem PDF, pedindo só os PDFs que faltam.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Como no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg); cada processo vai para a pasta
    com as tabelas, e não em HTML, e os PDFs de `download_pecas`,
    para `diretorio`.
* **Retorna:**
  `{CNJ formatado: motivo_falha}` dos processos que ficaram sem
  : arquivo, com os motivos de [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg); vazio quando todos
    foram baixados. As falhas também saem num `UserWarning` (o
    processo que pede a senha, num aviso à parte) e ficam gravadas
    na pasta, e [`cpopg_parse()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg_parse) as devolve em `basicos`. Com
    `retomada`, a pasta dela, que [`cpopg_parse()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg_parse) lê.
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

`basicos` traz a coluna `motivo_falha`, como no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg):
o arquivo que não pode ser lido e o processo que
[`cpopg_download()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg_download) não baixou nessa pasta saem numa linha com o
motivo, e as falhas, num `UserWarning`. As da pasta de `retomada`
saem no download, e não aqui.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Arquivo HTML ou diretório com os arquivos baixados por
  [`cpopg_download()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg_download), ou a pasta de `retomada`.
* **Retorna:**
  Um DataFrame por tabela, nas chaves `basicos`, `partes`,
  : `movimentacoes`, `peticoes_diversas`, `audiencias`,
    `historico_classes`, `incidentes` e `delegacia`, como em
    [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg). `id_cnj` sai da pasta do arquivo, e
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

Baixa numa pasta nova de [`download_path`](#juscraper.courts.tjam.client.TJAMScraper.download_path)
(`cposg_composto/<data>_<sufixo>`) e, ao terminar, apaga só ela: o
que um `cposg_download` anterior ou o usuário deixou ali não é lido
nem apagado.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, como no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg).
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
    lido; no que falhou, os motivos do [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg), em que
    `nao_encontrado` quer dizer que a consulta de 2º grau não
    mostra o número. As falhas saem num único `UserWarning`. O
    processo levado para outro sistema vem na cópia que ficou no
    eSAJ, com o aviso do [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg) e o nome do sistema novo em
    `outro_sistema`; vazia, ela não diz que o processo segue no
    eSAJ, como no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg), e no TJAC é sempre vazia. Com
    `retomada`, a tabela da pasta, na ordem de `id_cnj`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjal = jus.scraper("tjal")  # ou outro tribunal eSAJ, como o TJSP
>>> df = tjal.cposg("0000000-00.0000.8.02.0001")
```

#### cposg_download(id_cnj, `*`, diretorio=None, retomada=None)

Baixa as páginas HTML do CPOSG.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjam.client.TJAMScraper.download_path).
    Não combina com `retomada`.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Como no [`cposg()`](#juscraper.courts.tjam.client.TJAMScraper.cposg); cada processo vai para a pasta
    com as linhas do [`cposg()`](#juscraper.courts.tjam.client.TJAMScraper.cposg), e não em HTML.
* **Retorna:**
  `{CNJ formatado: motivo_falha}` dos processos que ficaram sem
  : arquivo, com os motivos de [`cposg()`](#juscraper.courts.tjam.client.TJAMScraper.cposg); vazio quando todos
    foram baixados. As falhas também saem num `UserWarning` e
    ficam gravadas na pasta, e [`cposg_parse()`](#juscraper.courts.tjam.client.TJAMScraper.cposg_parse) as devolve no
    DataFrame. Com `retomada`, a pasta dela, que
    [`cposg_parse()`](#juscraper.courts.tjam.client.TJAMScraper.cposg_parse) lê.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `id_cnj` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `diretorio` e `retomada` vêm juntos, antes de
        qualquer pedido.
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cposg_parse(path)

Lê os arquivos HTML baixados por [`cposg_download()`](#juscraper.courts.tjam.client.TJAMScraper.cposg_download).

Com a coluna `motivo_falha`, como no [`cposg()`](#juscraper.courts.tjam.client.TJAMScraper.cposg): o arquivo que não
pode ser lido e o processo que [`cposg_download()`](#juscraper.courts.tjam.client.TJAMScraper.cposg_download) não baixou nessa
pasta saem numa linha com o motivo, e as falhas, num `UserWarning`.
As falhas da pasta de `retomada` saem no download, e não aqui.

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
        de download registrada, como no [`cpopg_parse()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg_parse).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Diretório de download; sem caminho informado, um temporário criado na primeira leitura.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### listar_assuntos(`*`, grau='2')

Lista os assuntos disponíveis para filtrar.

Baixa a árvore de assuntos do eSAJ para descobrir os IDs aceitos pelo
filtro `assunto` de [`cjsg()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg) (e `assunto` de `cjpg` no TJSP e no TJMS).

* **Parâmetros:**
  **grau** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"2"` (segundo grau / cjsg, default) ou `"1"` (primeiro
  grau / cjpg), só nos tribunais com `cjpg` (`EsajCjpgScraper`).
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `grau` não está disponível neste tribunal.
* **Retorna:**
  Árvore de assuntos (mesmas colunas de
  : [`listar_classes()`](#juscraper.courts.tjam.client.TJAMScraper.listar_classes)). Só as linhas com `selecionavel=True`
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
filtro `classe` de [`cjsg()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg) (e `classe` de `cjpg` no TJSP e no TJMS).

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

Lista as comarcas, com o id aceito pelo filtro `comarca` de [`cjsg()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg) (popup “Comarcas”).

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

#### listar_juizes_prolatores()

Lista os juízes de primeiro grau, com o id aceito pelo filtro `juiz_prolator` de [`cjsg()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg).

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
filtro `orgao_julgador` de [`cjsg()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg). Só existe no segundo grau.

* **Parâmetros:**
  **grau** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"2"` (segundo grau / cjsg). Único valor aceito.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `grau` não está disponível neste tribunal.
* **Retorna:**
  Árvore de órgãos julgadores (mesmas colunas de
  : [`listar_classes()`](#juscraper.courts.tjam.client.TJAMScraper.listar_classes)).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ
>>> orgaos = tjac.listar_orgaos(grau="2")
```

#### listar_relatores(`*`, grau='2')

Lista os relatores, com o id aceito pelo filtro `relator` de [`cjsg()`](#juscraper.courts.tjam.client.TJAMScraper.cjsg) (popup “Relatores”).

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

#### *property* url_cpopg *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

a raiz das páginas do `cpopg`.

* **Type:**
  `BASE_URL` mais `CPOPG_PATH`

#### *property* url_cposg *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

a raiz das páginas do `cposg`.

* **Type:**
  `BASE_URL` mais `CPOSG_PATH`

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
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, como no [`cpopg()`](#juscraper.courts.tjam.client.TJAMScraper.cpopg), com uma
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
    de 2º grau só traz esse (“533.01.2009.010301-0”), que no TJAC,
    no TJAL, no TJAM e no TJCE pode ser o do próprio pedido; vazio no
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

### *pydantic model* juscraper.courts._esaj.schemas.InputCJSGEsajPuro

Base: `InputCJSGEsajBase`, `DataPublicacaoMixin`

Filtros de `EsajSearchScraper.cjsg()` no TJAC, TJAL, TJAM, TJCE e TJMS.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.

#### *field* classe *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_classes()`; com lista, as de qualquer uma.

#### *field* assunto *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_assuntos()`; com lista, os de qualquer um.

#### *field* relator *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_relatores()`; com lista, as decisões de qualquer um.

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

#### *field* tipo_decisao *: TipoDecisao* *= 'acordao'*

`"acordao"`, os acórdãos; `"monocratica"`, as decisões monocráticas.

#### *field* ementa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Termo exigido na ementa.

#### *field* numero_recurso *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número do recurso (a coluna `processo`), com ou sem máscara.

#### *field* comarca *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_comarcas()`; com lista, as de qualquer uma.

#### *field* orgao_julgador *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_orgaos()`; com lista, os de qualquer um.

#### *field* juiz_prolator *: \_IdDoEsaj* *= None*

Juiz de primeiro grau que deu a decisão recorrida: a coluna `id` de `listar_juizes_prolatores()`; com lista, as de qualquer um.

#### *field* origem *: Literal['T', 'R'] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Deprecado, sai na 0.9.0: `"T"` é `turmas_recursais=False`, e `"R"`, `segundo_grau=False`.

### *pydantic model* juscraper.courts._esaj.schemas.InputCPOPGEsaj

Base: `InputCPOPGDownloadEsaj`, `DownloadPecasMixin`

Filtros de `EsajCpopgScraper.cpopg()`.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* download_pecas *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* id_cnj *: IdCnjDoLote* *[Required]*

#### *field* baixar_movimentacoes *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

### *pydantic model* juscraper.courts._esaj.schemas.InputCPOSGEsaj

Base: `ConsultaPorCnjEsaj`

Filtros de `EsajCposgScraper.cposg()` e `EsajCposgScraper.cposg_download()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* id_cnj *: IdCnjDoLote* *[Required]*

### *pydantic model* juscraper.schemas.consulta.InputVinculos

Base: `RetomadaMixin`

Filtros de `vinculos()` e do `vinculos` dos demais.

#### *field* processos *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], replace(IDS_CNJ_DO_LOTE, recusa=Recusa('processos deve ser um número CNJ ou uma coleção deles', coluna='id_cnj')), NumeroDeProcessoConferido(), ImpressaoNaIdentidade()]* *[Required]*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

### *pydantic model* juscraper.courts._esaj.schemas.InputBaixarAcordaosEsaj

Base: `InputBaixarDoCjsgBase`

Filtros de `EsajAcordaoCjsgScraper.baixar_acordaos()` e `baixar_acordaos_por_processo()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*
