# TJMS: `TJMSScraper`

Referência completa do raspador do TJMS. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJMS](../tribunais/tjms.html.md).

### *class* juscraper.courts.tjms.client.TJMSScraper

Base: `EsajCjpgScraper`, `EsajAcordaoCjsgScraper`

TJMS no eSAJ: `cjsg`, `cjpg`, o PDF do acórdão (`baixar_acordao`) e o da sentença (`baixar_sentenca`).

#### INPUT_CJPG

apelido de [`InputCJPGEsaj`](#juscraper.courts._esaj.schemas.InputCJPGEsaj)

#### INPUT_CJSG

apelido de [`InputCJSGEsajPuro`](tjac.html.md#juscraper.courts._esaj.schemas.InputCJSGEsajPuro)

#### \_\_init_\_(verbose=0, download_path=None, sleep_time=1.0, \*\*kwargs)

Cria a sessão HTTP e resolve os perfis de requisição.

* **Parâmetros:**
  * **tribunal_name** – Sigla do tribunal; vazio usa o nome da classe.
  * **verbose** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Nível de log; `0` silencia as mensagens informativas.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta dos arquivos baixados; com `None`, uma pasta
    temporária é criada no primeiro uso.
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, entre requisições sucessivas.
  * **politica** – Ajustes por campo dos perfis de `perfis_http`, como
    `{"cjsg": {"timeout": 60}}`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Não aceita outros nomes; qualquer um levanta `TypeError`,
    que orienta a usar `politica` quando o nome é de tentativa ou prazo.
* **Tipo de retorno:**
  None

#### baixar_acordao(cd_acordao, cd_foro, diretorio=None)

Baixa o PDF do inteiro teor do acórdão de uma linha do cjsg.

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
    [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path). O PDF vai para
    `<diretorio>/acordaos/<cd_acordao>.pdf`.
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

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o PDF do acórdão de cada linha do cjsg; ver [`baixar_acordao()`](#juscraper.courts.tjms.client.TJMSScraper.baixar_acordao).

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de `cjsg`, ou qualquer tabela com as
    colunas `cd_acordao` e `cd_foro`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino. Default [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável. Com ela, cada linha vai para a
    pasta assim que baixada, e repetir a chamada com a mesma tabela e
    a mesma pasta baixa só as que faltam ou que falharam por motivo
    passageiro (a de falha definitiva, como `nao_pdf`, fica); a
    tabela devolvida é a da pasta, com índice novo. A pasta com
    outra tabela levanta `PastaRecusadaError` antes de qualquer
    pedido. Ver `docs/api-conventions.md` > “Coleta retomável”.
* **Levanta:**
  **pydantic.ValidationError** – `cjsg` que não é `DataFrame`, ou
      `diretorio` ou `retomada` de tipo errado; nada é pedido.
* **Retorna:**
  As linhas de entrada com `caminho_acordao` (`None` quando
  : falhou) e `motivo_falha`. O motivo é `entrada_invalida`,
    `nao_pdf` ou um motivo de rede de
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
>>> tjms = jus.scraper("tjms")  # ou outro tribunal com esta rota
>>> cjsg = tjms.cjsg("dano moral", paginas=1)
>>> cjsg = tjms.baixar_acordaos(cjsg, diretorio="acordaos")
```

#### baixar_sentenca(cd_processo, cd_foro, cd_documento, nm_alias=None, diretorio=None)

Baixa o PDF da sentença de uma linha do cjpg.

Sem login e sem captcha. Devolve o PDF como o tribunal o publica; a
extração de texto fica com quem usa a biblioteca (o cjpg já traz o
texto na coluna `decisao`; o PDF guarda a formatação e as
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
    [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path). O PDF vai para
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

Baixa o PDF da sentença de cada linha do cjpg; ver [`baixar_sentenca()`](#juscraper.courts.tjms.client.TJMSScraper.baixar_sentenca).

* **Parâmetros:**
  * **cjpg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de `cjpg`, ou qualquer tabela com as
    colunas `cd_processo`, `cd_foro`, `nm_alias` e
    `cd_documento`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino. Default [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável. Com ela, cada linha vai para a
    pasta assim que baixada, e repetir a chamada com a mesma tabela e
    a mesma pasta baixa só as que faltam ou que falharam por motivo
    passageiro (a de falha definitiva, como `nao_pdf`, fica); a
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

#### cjpg(pesquisa='', paginas=None, \*\*kwargs)

Pesquisa jurisprudência de primeiro grau do tribunal (CJPG).

Baixa e lê como [`cjpg_download()`](#juscraper.courts.tjms.client.TJMSScraper.cjpg_download) e [`cjpg_parse()`](#juscraper.courts.tjms.client.TJMSScraper.cjpg_parse) e remove o
diretório temporário antes de retornar; se a leitura falha, ou o
download depois de gravar alguma página, o diretório fica, e o erro
diz o caminho dele. Cada decisão (`cd_documento`) sai uma vez só,
ainda que o portal a liste em mais de uma página. Na busca inteira, se
ainda faltam decisões depois de `max_passadas`, um `UserWarning`
diz quantas.

O eSAJ aceita até 1 ano entre `data_julgamento_inicio` e
`data_julgamento_fim`. Com `auto_chunk` (o default), o intervalo
maior é dividido em janelas; com `count_only=True`, o total é a soma
das janelas, com as decisões repetidas.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo livre buscado na decisão. Vazio, a busca vai só
    pelos filtros (ex.: as decisões de uma vara num intervalo de
    datas).
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas. Ignorado com
    `count_only=True`, com `UserWarning`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjpgesaj) de `InputCJPGEsaj`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado.
  * **ValidationError** – Quando um filtro tem formato inválido, ou sem
        termo nem filtro: o eSAJ recusa a busca com “Preencha ao menos
        um campo de pesquisa.”.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando o intervalo de julgamento passa de 1 ano com
        `paginas` (fora de `count_only`) ou com `auto_chunk=False`.
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – Quando o eSAJ recusa a busca mesmo assim; a
        mensagem do portal vai no erro.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Quando a coleta para depois de baixar parte
        do resultado, ou parte das páginas baixadas não pode ser lida;
        o que foi lido vai em `.resultado`.
* **Retorna:**
  Uma linha por decisão, com as colunas de `OutputCJPGEsaj`
  : (`id_processo`, `cd_processo`, `classe`, `assunto`,
    `relator`, o magistrado, `comarca`, `foro`, `vara`,
    `data_disponibilizacao`, `decisao`); `int` com o total
    de resultados quando `count_only=True`. `data_disponibilizacao`
    vem em texto (`DD/MM/AAAA`) e sai vazia quando o eSAJ grava
    30/12/1899, a data que ele põe no lugar da que falta.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame) | [int](https://docs.python.org/3/builtins/functions.html#int)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjms = jus.scraper("tjms")
>>> df = tjms.cjpg("dano moral", paginas=range(1, 3))
>>> # Só filtros, sem termo:
>>> df = tjms.cjpg(paginas=1, classe=12728, assunto=[3607, 5885],
...                data_julgamento_inicio="01/01/2024",
...                data_julgamento_fim="31/03/2024")
>>> n = tjms.cjpg("dano moral", count_only=True)
```

#### cjpg_download(pesquisa='', paginas=None, diretorio=None, \*\*kwargs)

Baixa as páginas HTML brutas do CJPG (sem parsear).

Recebe os parâmetros de [`cjpg()`](#juscraper.courts.tjms.client.TJMSScraper.cjpg). Se o download falha depois de
gravar alguma página, o diretório fica, e o erro leva o caminho dele
numa nota.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo livre. Default `""`.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path).
    Não combina com `retomada`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Os filtros de [`cjpg()`](#juscraper.courts.tjms.client.TJMSScraper.cjpg).
* **Retorna:**
  Caminho do diretório onde os HTMLs foram salvos; com `retomada`,
  : a pasta dela, que [`cjpg_parse()`](#juscraper.courts.tjms.client.TJMSScraper.cjpg_parse) lê.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `diretorio` e `retomada` vêm juntos, antes de
      qualquer pedido.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjpg_parse(path)

Lê os arquivos HTML baixados por [`cjpg_download()`](#juscraper.courts.tjms.client.TJMSScraper.cjpg_download), ou a pasta de `retomada`.

A decisão repetida (`cd_documento`), que a ordem instável do portal
põe em duas páginas e as novas passadas de [`cjpg_download()`](#juscraper.courts.tjms.client.TJMSScraper.cjpg_download)
gravam de novo, sai uma vez, também no `.resultado` do erro.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Arquivo HTML ou diretório com os arquivos baixados,
  percorrido de forma recursiva, ou a pasta de `retomada`.
* **Retorna:**
  Uma linha por decisão; vazio quando o diretório não tem arquivo
  : HTML ou nenhuma página traz resultados.
* **Levanta:**
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – Quando o arquivo é a recusa do eSAJ, com a
        mensagem do portal.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Quando parte das páginas de um diretório não
        pode ser lida; `.resultado` traz as demais.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando nenhum arquivo do diretório pode ser lido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg(pesquisa, paginas=None, \*\*kwargs)

Pesquisa jurisprudência de segundo grau do tribunal (CJSG).

Baixa e lê como [`cjsg_download()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg_download) e [`cjsg_parse()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg_parse) e remove o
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
    decisão, e não só na ementa; para exigir o termo na ementa,
    use `ementa`.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas. Ignorado com
    `count_only=True`, com `UserWarning`.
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
    `data_julgamento` e `data_publicacao` vêm em texto, como o
    portal as mostra (`DD/MM/AAAA`), e saem vazias quando o eSAJ
    grava 30/12/1899, a data que ele põe no lugar da que falta.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame) | [int](https://docs.python.org/3/builtins/functions.html#int)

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

Recebe os parâmetros de [`cjsg()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg). Se o download falha depois de
gravar alguma página, o diretório fica, e o erro leva o caminho dele
numa nota.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo livre buscado.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path).
    Não combina com `retomada`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Os filtros de [`cjsg()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg).
* **Retorna:**
  Caminho do diretório onde os HTMLs foram salvos; com `retomada`,
  : a pasta dela, que [`cjsg_parse()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg_parse) lê.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `diretorio` e `retomada` vêm juntos, antes de
      qualquer pedido.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjsg_parse(path)

Lê os arquivos HTML baixados por [`cjsg_download()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg_download), ou a pasta de `retomada`.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Arquivo HTML ou diretório com os arquivos baixados,
  percorrido de forma recursiva; ou a pasta de `retomada`
  (com `retomada.sqlite`), lida na ordem da coleta
  (`ler_pasta_do_esaj()`). Os acórdãos repetidos entre
  janelas saem no [`cjsg()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg), e não aqui.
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

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Diretório de download; sem caminho informado, um temporário criado na primeira leitura.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### listar_assuntos(`*`, grau='2')

Lista os assuntos disponíveis para filtrar.

Baixa a árvore de assuntos do eSAJ para descobrir os IDs aceitos pelo
filtro `assunto` de [`cjsg()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg) (e `assunto` de `cjpg` no TJSP e no TJMS).

* **Parâmetros:**
  **grau** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"2"` (segundo grau / cjsg, default) ou `"1"` (primeiro
  grau / cjpg), só nos tribunais com `cjpg` (`EsajCjpgScraper`).
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `grau` não está disponível neste tribunal.
* **Retorna:**
  Árvore de assuntos (mesmas colunas de
  : [`listar_classes()`](#juscraper.courts.tjms.client.TJMSScraper.listar_classes)). Só as linhas com `selecionavel=True`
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
filtro `classe` de [`cjsg()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg) (e `classe` de `cjpg` no TJSP e no TJMS).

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

Lista as comarcas, com o id aceito pelo filtro `comarca` de [`cjsg()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg) (popup “Comarcas”).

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

Lista os juízes de primeiro grau, com o id aceito pelo filtro `juiz_prolator` de [`cjsg()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg).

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
filtro `orgao_julgador` de [`cjsg()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg). Só existe no segundo grau.

* **Parâmetros:**
  **grau** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"2"` (segundo grau / cjsg). Único valor aceito.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `grau` não está disponível neste tribunal.
* **Retorna:**
  Árvore de órgãos julgadores (mesmas colunas de
  : [`listar_classes()`](#juscraper.courts.tjms.client.TJMSScraper.listar_classes)).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ
>>> orgaos = tjac.listar_orgaos(grau="2")
```

#### listar_relatores(`*`, grau='2')

Lista os relatores, com o id aceito pelo filtro `relator` de [`cjsg()`](#juscraper.courts.tjms.client.TJMSScraper.cjsg) (popup “Relatores”).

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
filtro `vara` de [`cjpg()`](#juscraper.courts.tjms.client.TJMSScraper.cjpg). A árvore agrupa as varas por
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

### *pydantic model* juscraper.courts._esaj.schemas.InputCJSGEsajPuro

Base: `InputCJSGEsajBase`, `DataPublicacaoMixin`

Filtros de `EsajSearchScraper.cjsg()` no TJAC, TJAL, TJAM, TJCE e TJMS.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None

#### *field* origem *: Literal['T', 'R']* *= 'T'*

`"T"`, segundo grau; `"R"`, colégio recursal.

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7f82dc816de0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7f82dc816de0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7f82dc816de0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7f82dc816de0>
  - **json_schema_input_type** = str | datetime.date | None

### *pydantic model* juscraper.courts._esaj.schemas.InputCJPGEsaj

Base: `SearchBase`, `DataJulgamentoMixin`, `AutoChunkMixin`, `CountOnlyMixin`, `RetomadaMixin`, `FiltrosComunsEsajMixin`

Filtros de `EsajCjpgScraper.cjpg()` (TJSP e TJMS).

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

#### *field* classe *: IdFiltro* *= None*

A coluna `id` de `listar_classes(grau="1")`; com lista, as de qualquer uma.

* **Constraints:**
  - **func** = <function \_coerce_id_filtro at 0x7f82dc8168e0>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* assunto *: IdFiltro* *= None*

A coluna `id` de `listar_assuntos(grau="1")`; com lista, os de qualquer um.

* **Constraints:**
  - **func** = <function \_coerce_id_filtro at 0x7f82dc8168e0>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* relator *: IdFiltro* *= None*

Magistrado que deu a sentença: a coluna `id` de `listar_relatores(grau="1")`; com lista, as decisões de qualquer um.

* **Constraints:**
  - **func** = <function \_coerce_id_filtro at 0x7f82dc8168e0>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* vara *: IdFiltro* *= None*

A coluna `id` de `listar_varas()` (ex.: `"1-1-1"`); com lista, as de qualquer uma.

* **Constraints:**
  - **func** = <function \_coerce_id_filtro at 0x7f82dc8168e0>
  - **json_schema_input_type** = int | str | list[int | str] | None

#### *field* id_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ, com ou sem máscara: as decisões de um processo.

#### *field* max_passadas *: Annotated[[int](https://docs.python.org/3/builtins/functions.html#int), Field(ge=1, le=10, exclude=True, description='O portal embaralha as decisões entre as páginas, e uma passada pode perder algumas. Na busca inteira (sem \`\`paginas\`\`, \`\`retomada\`\` nem \`\`count_only\`\`), se as decisões distintas não chegam ao total anunciado, a busca é percorrida de novo, até \`\`max_passadas\`\` vezes contando a primeira, ou até uma passada não trazer nada novo. \`\`1\`\` desliga.')]* *= 3*

O portal embaralha as decisões entre as páginas, e uma passada pode perder algumas. Na busca inteira (sem `paginas`, `retomada` nem `count_only`), se as decisões distintas não chegam ao total anunciado, a busca é percorrida de novo, até `max_passadas` vezes contando a primeira, ou até uma passada não trazer nada novo. `1` desliga.

* **Constraints:**
  - **ge** = 1
  - **le** = 10

#### *field* tentativas_no_zero *: Annotated[int, Field(ge=1, le=10, exclude=True, description=f'Consultas à busca que volta sem resultados, contando a primeira, com pausas crescentes ({PAUSA_ANTES_DE_CONFIRMAR_ZERO:g} s, depois {PAUSA_DO_ZERO:g}, {2 \* PAUSA_DO_ZERO:g}, {3 \* PAUSA_DO_ZERO:g} s); se o último zero demora {ZERO_DEMORADO:g} s ou mais (o tempo estourado do portal), emite \`\`UserWarning\`\`. \`\`1\`\` desliga a confirmação do zero.')]* *= 5*

Consultas à busca que volta sem resultados, contando a primeira, com pausas crescentes (10 s, depois 30, 60, 90 s); se o último zero demora 25 s ou mais (o tempo estourado do portal), emite `UserWarning`. `1` desliga a confirmação do zero.

* **Constraints:**
  - **ge** = 1
  - **le** = 10

### *pydantic model* juscraper.courts._esaj.schemas.InputBaixarAcordaosEsaj

Base: `DiretorioMixin`, `RetomadaMixin`

Filtros de `EsajAcordaoCjsgScraper.baixar_acordaos()` e `baixar_acordaos_por_processo()`.

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None

#### *field* cjsg *: pd.DataFrame* *[Required]*

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

### *pydantic model* juscraper.courts._esaj.schemas.InputBaixarSentencasEsaj

Base: `DiretorioMixin`, `RetomadaMixin`

Filtros de `EsajSentencaScraper.baixar_sentencas()` (TJSP e TJMS).

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None

#### *field* cjpg *: pd.DataFrame* *[Required]*
