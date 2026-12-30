# TSE: `TSEScraper`

Referência completa do raspador do TSE. Para uma visão geral, com exemplos e imagens do site, veja a [página do TSE](../tribunais/tse.html.md).

### *class* juscraper.courts.tse.client.TSEScraper

Base: `TokenNoNavegadorMixin`, `PastaDeDownloadMixin`, `CjsgComCatalogos`, `CjsgScraper`

Raspador do Tribunal Superior Eleitoral.

Cobre a busca de jurisprudência do TSE e dos TREs ([`cjsg()`](#juscraper.courts.tse.client.TSEScraper.cjsg)), que
precisa do Chrome da máquina para o captcha, e o que o portal entrega sem
captcha: o PDF do inteiro teor pelo código da decisão, do TSE ou de um
TRE, e os catálogos do formulário (classes, relatores, eleições e normas).

* **Parâmetros:**
  * **sleep_time** – Segundos entre dois pedidos de inteiro teor (default 10).
    O serviço recusa pedidos mais próximos com “Excesso de requisições”.
    O intervalo conta entre todas as instâncias do processo, porque o
    serviço não distingue uma da outra; cada pedido espera o
    `sleep_time` da instância que o faz.
  * **download_path** – Pasta padrão dos PDFs. `None` usa um diretório temporário.
  * **politica** – Ajustes dos perfis HTTP `cjsg`, `catalogo` e
    `inteiro_teor`, por campo de `RequestPolicy`.
  * **navegador** – Executável do Chrome, Chromium ou Edge que o [`cjsg()`](#juscraper.courts.tse.client.TSEScraper.cjsg)
    abre; `None` procura um instalado. O Chrome fica aberto até
    [`close()`](#juscraper.courts.tse.client.TSEScraper.close) (ou a saída de `with jus.scraper("tse") as tse:`).

#### INPUT_CJSG

apelido de [`InputCJSGTSE`](#juscraper.courts.tse.schemas.InputCJSGTSE)

#### \_\_init_\_(`*`, sleep_time=10.0, download_path=None, politica=None, navegador=None)

Cria o raspador; os argumentos estão na docstring da classe.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float))
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*)
  * **navegador** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
* **Tipo de retorno:**
  None

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos e resoluções do TSE; monocráticas, só com `tipo_decisao`, e TREs, com `tribunal`.

A busca exige um token do hCaptcha do portal a cada página. O
raspador abre o Chrome da máquina (ou o Chromium, ou o Edge) numa
janela com perfil temporário, só para gerar os tokens; a janela fica
aberta para as chamadas seguintes e fecha com [`close()`](#juscraper.courts.tse.client.TSEScraper.close), na saída
do `with` ou no fim do processo. As páginas vêm por pedidos HTTP
comuns. Precisa de
um desses navegadores instalado e de um computador com tela: não roda no
Google Colab nem em CI. Se o hCaptcha mostrar um desafio na janela, a
coleta para.

* **Parâmetros:**
  * **pesquisa** – Termo de busca, com os operadores do Elasticsearch
    (`AND`, `OR`, `NOT`, aspas para a frase exata). Palavras
    soltas trazem as decisões com todas elas. `E`, `OU` e
    `NÃO`, que o formulário do portal traduz, aqui são palavras
    comuns. Pode ser `""` com `classe` ou uma data, para listar
    tudo o que os filtros alcançam.
  * **paginas** – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtse) de `InputCJSGTSE`.

A API só entrega os primeiros 10.000 resultados de uma busca: com
`tamanho_pagina=250`, o padrão, as 40 primeiras páginas. Para ir além,
divida a busca por data.

A API desempata de um jeito diferente a cada pedido as decisões da
mesma data: uma página pode repetir uma decisão de outra e deixar
uma de fora. Com `paginas=None` e a busca abaixo do teto, o
raspador tira as repetidas e passa de novo pelas páginas atrás das
que faltam (até quatro vezes; duas seguidas sem decisão nova
encerram), e avisa se ainda faltar alguma; com `paginas`
explícitas, as páginas vêm como a API as serviu.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `pesquisa` ausente, ou filtro desconhecido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data inválida, início posterior ao fim, `tribunal`,
        `tipo_decisao` ou `classe` desconhecidos, ou página além dos
        primeiros 10.000 resultados.
  * **ValidationError** – Filtro inválido, como `tamanho_pagina` acima de
        250, ou busca sem `pesquisa`, `classe` nem data.
  * **TokenDoCaptchaError** – O Chrome não deu o token (o hCaptcha pediu um
        desafio ou a janela foi fechada); fica em
        `juscraper.core.token_no_navegador`.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Não há Chrome, Chromium ou Edge instalado, ou o
        `navegador` informado não existe; o portal não bloqueou nada.
  * **VerificacaoAntirroboError** – A API recusou o token em todas as
        tentativas de uma página; fica em `juscraper.courts.tse.download`.
  * **ServidorDaBuscaError** – A API respondeu com erro do servidor (429,
        5xx) em todas as tentativas de uma página, cada uma com um
        token novo; é `RetryExhaustedError` e fica em
        `juscraper.courts.tse.download`.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O Akamai do portal bloqueou o IP.
* **Avisos:**
  **\`\`UserWarning\`\`** – Com `paginas=None`, quando a busca passa de
  10.000 resultados e o download para neles, ou quando, depois
  das passadas extras, ainda faltam decisões do total informado.
* **Retorna:**
  Uma linha por decisão. `processo` é o número único (CNJ) e,
  : nas decisões antigas sem ele, o número que o portal mostra;
    `ementa` e `decisao` vêm em texto. Nas decisões
    monocráticas e nas sentenças, `decisao` é o texto inteiro,
    repetido em `inteiro_teor`. Nos acórdãos, nas resoluções e nas decisões
    sem resolução, é só o resultado do julgamento, e o texto inteiro
    está no PDF; `inteiro_teor` sai vazio.
    A coluna `tipo_decisao` é `"acordao"`, `"monocratica"`,
    `"sentenca"`, `"resolucao"` ou `"decisao_sem_resolucao"`;
    `tipo_decisao_portal` traz o rótulo do portal, que é
    o que o filtro `tipo_decisao` recebe.
    Sem o filtro `tipo_decisao`, a busca segue o padrão do portal e deixa de
    fora as monocráticas e as sentenças. `relator` junta os nomes
    de `relatores` com `competencia` de relator, e
    `data_publicacao` é a da primeira publicação; `assunto`
    junta os nomes da lista `assuntos` da API. As demais
    chaves da API saem com o nome dela (`siglaClasse`,
    `siglaTribunalJE`, `partes`, `publicacoes`…).
    `codigo_decisao` baixa o PDF em [`baixar_inteiro_teor()`](#juscraper.courts.tse.client.TSEScraper.baixar_inteiro_teor), e
    `temInteiroTeorPDF` (`"true"` ou `"false"`) diz se há um;
    [`baixar_inteiros_teores()`](#juscraper.courts.tse.client.TSEScraper.baixar_inteiros_teores) recebe a tabela inteira.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tse = jus.scraper("tse")
>>> df = tse.cjsg("propaganda antecipada", paginas=1)
>>> df_tre_sp = tse.cjsg(
...     "abuso de poder",
...     paginas=1,
...     tribunal="tre-sp",
...     tipo_decisao=["Acórdão", "Decisão monocrática"],
...     data_julgamento_inicio="01/01/2024",
...     data_julgamento_fim="31/12/2024",
... )
```

As consultas julgadas em 2020, sem termo de busca:

```pycon
>>> consultas = tse.cjsg(
...     "",
...     classe="Consulta",
...     tipo_decisao=["Acórdão", "Resolução", "Decisão monocrática"],
...     data_julgamento_inicio="01/01/2020",
...     data_julgamento_fim="31/12/2020",
... )
```

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tse.client.TSEScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tse.client.TSEScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tse.client.TSEScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tse.client.TSEScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tse.client.TSEScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tse.client.TSEScraper.cjsg).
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

#### listar_classes(tribunal='tse')

Lista as classes processuais do formulário de jurisprudência do TSE ou dos TREs.

* **Parâmetros:**
  **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"tse"` (default), um TRE (`"tre-sp"`) ou
  `"tres"`, os 27 TREs juntos. Vale o mesmo nos demais
  `listar_*`.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `tribunal` desconhecido, antes de qualquer pedido.
* **Retorna:**
  Colunas `sigla_classe` e `descricao_classe`, como o portal as
  : devolve. A mesma descrição aparece com mais de uma sigla
    (`RESPE` e `REspEl`, por exemplo).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tse = jus.scraper("tse")
>>> classes = tse.listar_classes()
>>> classes_tre_sp = tse.listar_classes(tribunal="tre-sp")
```

#### listar_relatores(tribunal='tse')

Lista os relatores do formulário de jurisprudência do TSE ou dos TREs.

* **Parâmetros:**
  **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Ver [`listar_classes()`](#juscraper.courts.tse.client.TSEScraper.listar_classes).
* **Retorna:**
  Coluna `relator`, com o nome como o portal o devolve. Nos TREs
  : a lista traz também textos que não são nomes, digitados no
    campo do relator.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tse = jus.scraper("tse")
>>> relatores = tse.listar_relatores(tribunal="tre-sp")
```

#### listar_eleicoes(tribunal='tse')

Lista as eleições do formulário de jurisprudência do TSE ou dos TREs.

* **Parâmetros:**
  **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Ver [`listar_classes()`](#juscraper.courts.tse.client.TSEScraper.listar_classes).
* **Retorna:**
  Coluna `eleicao`, com o ano em texto, como o portal o devolve.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tse = jus.scraper("tse")
>>> eleicoes = tse.listar_eleicoes()
```

#### listar_normas(tribunal='tse')

Lista as normas (legislação) do formulário de jurisprudência do TSE ou dos TREs.

* **Parâmetros:**
  **tribunal** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Ver [`listar_classes()`](#juscraper.courts.tse.client.TSEScraper.listar_classes).
* **Retorna:**
  Colunas `sigla`, `tipo`, `numero`, `ano` e `norma` (a
  : ementa ou o nome da norma), como o portal as devolve.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tse = jus.scraper("tse")
>>> normas = tse.listar_normas()
```

#### baixar_inteiro_teor(codigo_decisao, diretorio=None)

Baixa o PDF do inteiro teor de uma decisão do TSE ou de um TRE.

Um pedido por decisão, sem login nem captcha; o código basta para achar
a decisão, do TSE ou de um TRE. Pedidos seguidos guardam `sleep_time`
entre si, também entre instâncias do raspador no mesmo processo. O PDF
que já está no destino (começa com `%PDF-`) volta sem pedido; o
arquivo que não começa assim é baixado outra vez.

* **Parâmetros:**
  * **codigo_decisao** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*float*](https://docs.python.org/3/builtins/functions.html#float) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – O `codigoDecisao` da busca, que também fecha o
    link de inteiro teor (`.../rest/download/pdf/<codigo>`).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tse.client.TSEScraper.download_path). O
    PDF vai para `<diretorio>/inteiro_teor/<codigo_decisao>.pdf`.
* **Levanta:**
  * **CodigoInvalidoError** – Código que não é inteiro nem texto só de
        dígitos, antes do pedido; subclasse de `ValueError`. As três
        exceções ficam em `juscraper.courts.tse.download`.
  * **LimiteDeRequisicoesError** – O serviço recusou o pedido por excesso
        de requisições; espere e peça de novo.
  * **InteiroTeorIndisponivelError** – Resposta sem PDF, como a de código
        que não existe; nada é gravado.
* **Retorna:**
  Caminho do PDF gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tse = jus.scraper("tse")
>>> caminho = tse.baixar_inteiro_teor(3522031)
```

#### baixar_inteiros_teores(codigos_decisao, diretorio=None, `*`, retomada=None)

Baixa o PDF do inteiro teor de várias decisões, uma linha por decisão.

Chama [`baixar_inteiro_teor()`](#juscraper.courts.tse.client.TSEScraper.baixar_inteiro_teor) para cada código, na ordem da
entrada (10 s por decisão no default). A falha de uma decisão não
interrompe o lote; duas recusas seguidas por excesso de requisições, ou
o erro ao gravar um PDF, encerram o lote, e as linhas seguintes saem com
o mesmo motivo, sem pedido.

* **Parâmetros:**
  * **codigos_decisao** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*float*](https://docs.python.org/3/builtins/functions.html#float) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – O DataFrame do [`cjsg()`](#juscraper.courts.tse.client.TSEScraper.cjsg) (ou outro com a coluna
    `codigo_decisao`), ou os códigos, como em
    [`baixar_inteiro_teor()`](#juscraper.courts.tse.client.TSEScraper.baixar_inteiro_teor), numa lista ou coluna. O repetido,
    como o que já está em `diretorio`, sai com o caminho, sem
    pedido. No DataFrame, a linha com `temInteiroTeorPDF` falso
    (o das monocráticas e das sentenças, cujo texto já vem na busca)
    sai `nao_encontrado`, sem pedido; sem a coluna, ou com a
    célula vazia, a decisão é pedida.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino, como em [`baixar_inteiro_teor()`](#juscraper.courts.tse.client.TSEScraper.baixar_inteiro_teor).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável. Repetir a chamada com a mesma
    lista e a mesma pasta baixa só as linhas que faltam, que
    falharam por motivo passageiro ou cujo PDF não está mais no
    caminho gravado; a tabela devolvida é a da pasta.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `codigos_decisao` é um código só, um dicionário ou
        outro valor que não é coleção.
  * **pydantic.ValidationError** – DataFrame sem `codigo_decisao`, ou
        `diretorio` ou `retomada` de tipo errado; nada é pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` com outra lista, antes
        do pedido.
* **Avisos:**
  **\`\`UserWarning\`\`** – Ao fim do lote, com as falhas; as decisões sem PDF
  vêm num aviso à parte.
* **Retorna:**
  As linhas do DataFrame, com todas as colunas dele, ou uma linha por
  : código da lista, com `codigo_decisao` como veio na entrada
    (inclusive o `float` de CSV e a célula vazia). A elas se somam
    `caminho_inteiro_teor` (`None` na falha) e `motivo_falha`:
    `nao_encontrado` (a busca marca a decisão como sem PDF, sem
    pedido), `nao_pdf` (resposta sem PDF),
    `limite_de_requisicoes` (basta pedir de novo),
    `entrada_invalida` (código inválido ou célula vazia, sem
    pedido), `erro_de_gravacao` ou um motivo de rede de
    `MOTIVOS_FALHA`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tse = jus.scraper("tse")
>>> baixados = tse.baixar_inteiros_teores([2972172, 3522031])
>>> df = tse.cjsg("propaganda antecipada", paginas=1, tamanho_pagina=10)
>>> df = tse.baixar_inteiros_teores(df, diretorio="tse")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tse.schemas.InputBaixarInteirosTeoresTSE

Base: `DiretorioMixin`, `RetomadaMixin`

Filtros de `TSEScraper.baixar_inteiros_teores()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* codigos_decisao *: Annotated[list[Any], IdsDoLote(lambda: int | np.integer | float | str, recusa=Recusa('codigos_decisao deve ser o DataFrame do cjsg ou uma coleção de códigos', coluna='codigo_decisao', dica=_dica_do_codigo_solto), id_solto=False, tabela=_codigos_da_tabela)]* *[Required]*

### *pydantic model* juscraper.courts.tse.schemas.InputCJSGTSE

Base: `SearchBase`, `DataJulgamentoMixin`, `DataPublicacaoMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TSEScraper.cjsg()`; viram cláusulas da consulta Elasticsearch que o portal envia.

#### *field* tribunal *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= 'tse'*

`"tse"`, `"tres"` (os 27 TREs juntos) ou um TRE (`"tre-sp"`).

#### *field* tipo_decisao *: NomeOuLista* *= None*

Tipos de decisão, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): Acórdão, Decisão monocrática, Sentença, Resolução, Decisão sem resolução. Sem valor, os que o portal marca por padrão (Acórdão, Resolução, Decisão sem resolução), que deixam de fora as decisões monocráticas e as sentenças.

#### *field* classe *: NomeOuLista* *= None*

Nomes ou siglas das classes, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao) de `TSEScraper.listar_classes()`. O portal guarda a mesma classe com mais de uma sigla: `Consulta`, `CTA` ou `CtaEl` trazem as três da consulta (`CTA`, `CTA_` e `CtaEl`). Com `tribunal="tres"`, uma sigla pode ser outra classe em algum TRE (`REC`, por exemplo): confira a coluna `classe`.

#### *field* buscar_em *: NoneUsaOPadrao[BuscarEm]* *= 'ementa'*

`inteiro_teor` soma o texto completo da decisão aos campos da busca padrão, como a caixa “Incluir inteiro teor” do portal; `None` usa o padrão.

#### *field* tamanho_pagina *: NoneUsaOPadrao[TamanhoPagina]* *= 250*

Cada página pede um token do captcha; `None` usa o padrão.

* **Constraints:**
  - **le** = 250
  - **gt** = 0

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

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
