# TJMS: `TJMSScraper`

Referência completa do raspador do TJMS. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJMS](../tribunais/tjms.html.md).

### *class* juscraper.courts.tjms.client.TJMSScraper

Base: `TokenNoNavegadorMixin`, `EsajCposgScraper`, `EsajCjpgScraper`, `EsajAcordaoCjsgScraper`

TJMS no eSAJ: `cjsg`, `cjpg`, `cpopg`, `cposg` e os PDFs do acórdão (`baixar_acordao`) e da sentença.

A consulta de 2º grau (`cposg`, em `cposg5/`) responde sem login e sem
captcha (sonda de 2026-12-26). A do `cpopg` exige o token de um reCAPTCHA v3, e
o `vinculos`, que lê os dois graus, também. O raspador abre o
Chrome da máquina (ou o Chromium, ou o Edge) numa janela com perfil
temporário, só para gerar os tokens; a janela fica aberta para as chamadas
seguintes e fecha com `close()`, na saída de `with jus.scraper("tjms")
as tjms:` ou no fim do processo. Os processos vêm por pedidos HTTP
comuns. Precisa de um desses navegadores instalado e de um computador com
tela: sem navegador, sobe o [`NavegadorIndisponivelError`](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError),
e o `vinculos` entrega o 2º grau, que não pede token, no
`ColetaParcialError`. Ver `juscraper.courts._esaj.recaptcha`.
O PDF da sentença sai de `baixar_sentenca`.

* **Parâmetros:**
  * **download_path** – Pasta dos arquivos baixados; com `None`, uma pasta
    temporária é criada no primeiro uso.
  * **sleep_time** – Pausa mínima, em segundos, entre dois pedidos, também
    os de um mesmo processo. Default 1,0.
  * **navegador** – Executável do Chrome, Chromium ou Edge que o `cpopg`
    abre; `None` procura um instalado.
  * **\*\*kwargs** – Demais opções de `HTTPScraper`,
    como `politica`; nome desconhecido levanta `TypeError`.

#### INPUT_CJPG

apelido de [`InputCJPGEsaj`](#juscraper.courts._esaj.schemas.InputCJPGEsaj)

#### INPUT_CJSG

apelido de [`InputCJSGEsajPuro`](tjac.html.md#juscraper.courts._esaj.schemas.InputCJSGEsajPuro)

#### LACUNAS_CJSG *: ClassVar[[tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[LacunaDaBusca, ...]]* *= ()*

a busca que alcança um deles avisa.

* **Type:**
  Os períodos em que o `cjsg` do portal tem poucas decisões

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
    [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path). O PDF vai para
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

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o PDF da decisão de cada linha do cjsg, acórdão ou monocrática; ver [`baixar_acordao()`](#juscraper.courts.tjms.client.TJMSScraper.baixar_acordao).

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de `cjsg`, ou qualquer tabela com as
    colunas `cd_acordao` e `cd_foro`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino. Default [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável. Com ela, cada linha vai para a
    pasta assim que baixada, e repetir a chamada com a mesma tabela e
    a mesma pasta baixa só as que faltam, que falharam por motivo
    passageiro, inclusive `nao_pdf` (a de `entrada_invalida` fica), ou
    cujo PDF não está mais no caminho gravado; a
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
    gravado (disco cheio, pasta sem permissão).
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

#### cjpg(pesquisa='', paginas=None, \*\*kwargs)

Pesquisa jurisprudência de primeiro grau do tribunal (CJPG).

`data_disponibilizacao_*` filtra pela data em que a sentença foi
disponibilizada (a coluna `data_disponibilizacao`), a única que o
portal dá, e não pela data em que ela foi dada, que pode ser de dias
antes. `data_julgamento_*`, o nome antigo do mesmo filtro, faz a
mesma busca, com `DeprecationWarning`, e sai na 0.9.0.

Baixa e lê como [`cjpg_download()`](#juscraper.courts.tjms.client.TJMSScraper.cjpg_download) e [`cjpg_parse()`](#juscraper.courts.tjms.client.TJMSScraper.cjpg_parse) e remove o
diretório temporário antes de retornar; se a leitura falha, ou o
download depois de gravar alguma página, o diretório fica, e o erro
diz o caminho dele. Cada decisão (`cd_documento`) sai uma vez só,
ainda que o portal a liste em mais de uma página. Na busca inteira, se
ainda faltam decisões depois de `max_passadas`, um `UserWarning`
diz quantas.

O eSAJ aceita até 1 ano entre `data_disponibilizacao_inicio` e
`data_disponibilizacao_fim`. Com `auto_chunk` (o default), o intervalo
maior é dividido em janelas; com `count_only=True`, o total é a soma
das janelas, com as decisões repetidas.

A busca sem resultados é repetida depois de 10 s, porque o portal às
vezes responde zero a uma busca que tem decisões. O zero falso medido
demora cerca de 30 s: enquanto a resposta vem demorada, a busca é
repetida outras vezes, com pausas que somam até 190 s, em cada ano da
busca dividida. Um
`BuscaVaziaRepetidaWarning`
avisa no começo, e `tentativas_no_zero` muda o número de consultas.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Termo livre buscado na decisão. Vazio, a busca vai só
    pelos filtros (ex.: as decisões de uma vara num intervalo de
    datas).
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas. Ignorado com
    `count_only=True`, com `UserWarning`, como `retomada`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjpgesaj) de `InputCJPGEsaj`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado.
  * **ValidationError** – Quando um filtro tem formato inválido, ou sem
        termo nem filtro: o eSAJ recusa a busca com “Preencha ao menos
        um campo de pesquisa.”.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando o intervalo de datas passa de 1 ano com
        `paginas` (fora de `count_only`) ou com `auto_chunk=False`,
        ou quando vêm `data_julgamento_*`, o nome antigo, e
        `data_disponibilizacao_*`.
  * [**BuscaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.BuscaRecusadaError) – Quando o eSAJ recusa a busca mesmo assim; a
        mensagem do portal vai no erro.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Quando a coleta para depois de baixar parte
        do resultado, ou parte das páginas baixadas não pode ser lida;
        o que foi lido vai em `.resultado`.
* **Retorna:**
  Uma linha por decisão, com as colunas de `OutputCJPGEsaj`
  : (`processo`, `cd_processo`, `classe`, `assunto`,
    `relator`, o magistrado, `comarca`, `foro`, `orgao_julgador`, a vara,
    `data_disponibilizacao`, `inteiro_teor`, a sentença inteira); `int` com o total
    de resultados quando `count_only=True`. `data_disponibilizacao`
    vem em `date` e sai vazia (`NaT`) quando falta a data ou o
    eSAJ grava 30/12/1899, a data que ele põe no lugar da que falta.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame) | *TotalDeResultados*

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjms = jus.scraper("tjms")
>>> df = tjms.cjpg("dano moral", paginas=range(1, 3))
>>> # Só filtros, sem termo:
>>> df = tjms.cjpg(paginas=1, classe=12728, assunto=[3607, 5885],
...                data_disponibilizacao_inicio="01/01/2024",
...                data_disponibilizacao_fim="31/03/2024")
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
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Antes de qualquer pedido, quando `diretorio` e
      `retomada` vêm juntos, ou `data_julgamento_*`, o nome
      antigo, com `data_disponibilizacao_*`.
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
  * [**FileNotFoundError**](https://docs.python.org/3/builtins/exceptions.html#FileNotFoundError) – Quando `path` não existe.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg(pesquisa, paginas=None, \*\*kwargs)

Busca acórdãos do 2º grau e das turmas recursais (CJSG); monocráticas, só com `tipo_decisao`.

Vêm as decisões do tribunal e as do Colégio Recursal (as turmas
recursais dos juizados), na mesma busca, e a coluna `instancia` diz
de quem é cada uma. `turmas_recursais=False` traz só as do tribunal,
e `segundo_grau=False`, só as das turmas.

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

#### close()

Fecha o Chrome que o raspador abriu para os tokens; a chamada seguinte abre outro.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjgo = jus.scraper("tjgo")
>>> df = tjgo.cjsg("dano moral", paginas=1)
>>> tjgo.close()
```

Ou, com o mesmo efeito na saída do bloco:

```pycon
>>> with jus.scraper("tjgo") as tjgo:
...     df = tjgo.cjsg("dano moral", paginas=1)
```

* **Tipo de retorno:**
  None

#### cpopg(id_cnj, `*`, baixar_movimentacoes=True, download_pecas=False, diretorio=None, retomada=None)

Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraídas.

Baixa numa pasta nova de [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path)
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
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path).
    Com `retomada`, só junto de `download_pecas=True`.
  * **baixar_movimentacoes** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Como no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg). Com `True`, baixa de
    novo o processo que a pasta guarda sem as movimentações.
  * **download_pecas** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Com `True`, grava também o PDF de cada documento
    público das movimentações em
    `<diretorio>/cpopg/<cnj>/documentos/<cdDocumento>.pdf`, como
    no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg), e baixa de novo o processo que a pasta guarda
    com documento público sem PDF, pedindo só os PDFs que faltam.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Como no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg); cada processo vai para a pasta
    com as tabelas, e não em HTML, e os PDFs de `download_pecas`,
    para `diretorio`.
* **Retorna:**
  `{CNJ formatado: motivo_falha}` dos processos que ficaram sem
  : arquivo, com os motivos de [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg); vazio quando todos
    foram baixados. As falhas também saem num `UserWarning` (o
    processo que pede a senha, num aviso à parte) e ficam gravadas
    na pasta, e [`cpopg_parse()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg_parse) as devolve em `basicos`. Com
    `retomada`, a pasta dela, que [`cpopg_parse()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg_parse) lê.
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

`basicos` traz a coluna `motivo_falha`, como no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg):
o arquivo que não pode ser lido e o processo que
[`cpopg_download()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg_download) não baixou nessa pasta saem numa linha com o
motivo, e as falhas, num `UserWarning`. As da pasta de `retomada`
saem no download, e não aqui.

* **Parâmetros:**
  **path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Arquivo HTML ou diretório com os arquivos baixados por
  [`cpopg_download()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg_download), ou a pasta de `retomada`.
* **Retorna:**
  Um DataFrame por tabela, nas chaves `basicos`, `partes`,
  : `movimentacoes`, `peticoes_diversas`, `audiencias`,
    `historico_classes`, `incidentes` e `delegacia`, como em
    [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg). `id_cnj` sai da pasta do arquivo, e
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

Baixa numa pasta nova de [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path)
(`cposg_composto/<data>_<sufixo>`) e, ao terminar, apaga só ela: o
que um `cposg_download` anterior ou o usuário deixou ali não é lido
nem apagado.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, como no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg).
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
    lido; no que falhou, os motivos do [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg), em que
    `nao_encontrado` quer dizer que a consulta de 2º grau não
    mostra o número. As falhas saem num único `UserWarning`. O
    processo levado para outro sistema vem na cópia que ficou no
    eSAJ, com o aviso do [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg) e o nome do sistema novo em
    `outro_sistema`; vazia, ela não diz que o processo segue no
    eSAJ, como no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg), e no TJAC é sempre vazia. Com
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
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta desta chamada, no lugar de [`download_path`](#juscraper.courts.tjms.client.TJMSScraper.download_path).
    Não combina com `retomada`.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Como no [`cposg()`](#juscraper.courts.tjms.client.TJMSScraper.cposg); cada processo vai para a pasta
    com as linhas do [`cposg()`](#juscraper.courts.tjms.client.TJMSScraper.cposg), e não em HTML.
* **Retorna:**
  `{CNJ formatado: motivo_falha}` dos processos que ficaram sem
  : arquivo, com os motivos de [`cposg()`](#juscraper.courts.tjms.client.TJMSScraper.cposg); vazio quando todos
    foram baixados. As falhas também saem num `UserWarning` e
    ficam gravadas na pasta, e [`cposg_parse()`](#juscraper.courts.tjms.client.TJMSScraper.cposg_parse) as devolve no
    DataFrame. Com `retomada`, a pasta dela, que
    [`cposg_parse()`](#juscraper.courts.tjms.client.TJMSScraper.cposg_parse) lê.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `id_cnj` não é texto nem coleção, ou é a
        tabela inteira, um dicionário ou `bytes`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `diretorio` e `retomada` vêm juntos, antes de
        qualquer pedido.
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cposg_parse(path)

Lê os arquivos HTML baixados por [`cposg_download()`](#juscraper.courts.tjms.client.TJMSScraper.cposg_download).

Com a coluna `motivo_falha`, como no [`cposg()`](#juscraper.courts.tjms.client.TJMSScraper.cposg): o arquivo que não
pode ser lido e o processo que [`cposg_download()`](#juscraper.courts.tjms.client.TJMSScraper.cposg_download) não baixou nessa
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
        de download registrada, como no [`cpopg_parse()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg_parse).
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
  * **processos** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ ou coleção deles, como no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável, como no [`cpopg()`](#juscraper.courts.tjms.client.TJMSScraper.cpopg), com uma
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

#### \_\_init_\_(`*`, download_path=None, sleep_time=1.0, navegador=None, \*\*kwargs)

Cria o raspador; os argumentos estão na docstring da classe.

* **Parâmetros:**
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float))
  * **navegador** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  None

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

### *pydantic model* juscraper.courts._esaj.schemas.InputCJPGEsaj

Base: `SearchBase`, `AutoChunkMixin`, `CountOnlyMixin`, `RetomadaMixin`, `FiltrosComunsEsajMixin`

Filtros de `EsajCjpgScraper.cjpg()` (TJSP e TJMS).

#### *field* classe *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_classes(grau="1")`; com lista, as de qualquer uma.

#### *field* assunto *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_assuntos(grau="1")`; com lista, os de qualquer um.

#### *field* relator *: \_IdDoEsaj* *= None*

Magistrado que deu a sentença: a coluna `id` de `listar_relatores(grau="1")`; com lista, as decisões de qualquer um.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

#### *field* data_disponibilizacao_inicio *: DataDoCjpg* *= None*

Data da disponibilização da sentença (a coluna `data_disponibilizacao`), que pode vir dias depois da data em que ela foi dada. Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_disponibilizacao_fim *: DataDoCjpg* *= None*

Data da disponibilização da sentença (a coluna `data_disponibilizacao`), que pode vir dias depois da data em que ela foi dada. Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* vara *: \_IdDoEsaj* *= None*

A coluna `id` de `listar_varas()` (ex.: `"1-1-1"`); com lista, as de qualquer uma.

#### *field* id_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ, com ou sem máscara: as decisões de um processo.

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
