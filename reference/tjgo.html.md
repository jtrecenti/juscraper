# TJGO: `TJGOScraper`

Referência completa do raspador do TJGO. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJGO](../tribunais/tjgo.html.md).

### *class* juscraper.courts.tjgo.client.TJGOScraper

Base: `PastaDeDownloadMixin`, `TokenNoNavegadorMixin`, `CjsgScraper`

Raspador do Tribunal de Justiça de Goiás.

Cobre a busca de jurisprudência do Projudi ([`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg)), que confere o
token do Cloudflare Turnstile a cada termo buscado, e o PDF do inteiro
teor das decisões ([`baixar_acordaos()`](#juscraper.courts.tjgo.client.TJGOScraper.baixar_acordaos)). O raspador abre o
Chrome da máquina (ou o Chromium, ou o Edge) só para gerar os tokens, e o
deixa aberto até [`close()`](#juscraper.courts.tjgo.client.TJGOScraper.close) (ou a saída de `with jus.scraper("tjgo") as tjgo:`).

* **Parâmetros:**
  * **sleep_time** – Pausa, em segundos, antes de cada página depois da
    primeira e de cada pedido de inteiro teor depois da busca ou de
    outro. Default 1.
  * **download_path** – Pasta de [`baixar_acordaos()`](#juscraper.courts.tjgo.client.TJGOScraper.baixar_acordaos). `None` usa um
    diretório temporário.
  * **politica** – Ajustes dos perfis HTTP `cjsg` e `acordao`, por campo de
    `RequestPolicy`.
  * **navegador** – Executável do Chrome, Chromium ou Edge que gera os tokens;
    `None` procura um instalado.

#### cpopg(id_cnj)

Consulta processual de primeiro grau não implementada.

* **Levanta:**
  [**NotImplementedError**](https://docs.python.org/3/builtins/exceptions.html#NotImplementedError) – Sempre, pois este raspador não oferece a consulta.
* **Parâmetros:**
  * **self** (*HTTPScraper*)
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
* **Tipo de retorno:**
  [*NoReturn*](https://docs.python.org/3/library/typing.html#typing.NoReturn)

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

apelido de [`InputCJSGTJGO`](#juscraper.courts.tjgo.schemas.InputCJSGTJGO)

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg).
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

#### \_\_init_\_(`*`, sleep_time=1.0, download_path=None, politica=None, navegador=None)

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

Busca decisões no TJGO (Projudi), do 2º grau e das turmas recursais, sem dizer o tipo de cada uma.

A busca exige um token do Cloudflare Turnstile a cada termo; as
páginas seguintes do mesmo termo vêm sem token. O raspador abre o
Chrome da máquina numa janela com perfil temporário, só para gerar
os tokens; a janela fica aberta para as chamadas seguintes e fecha
com [`close()`](#juscraper.courts.tjgo.client.TJGOScraper.close), na saída do `with` ou no fim do processo. As
páginas vêm por pedidos HTTP comuns. Precisa do Chrome, do Chromium ou
do Edge instalado e de um computador com tela: não roda no Google Colab nem em CI. Se o Turnstile mostrar
a caixa “Confirme que é humano” na janela, a coleta para.

O formulário filtra só pela data de publicação (`data_publicacao_*`),
e é ela que a página mostra, com o rótulo “Julgado em”. A busca não dá
a data do julgamento.

O portal conta decisões que não lista. Em 25/12/2026, faltavam quase
todas as publicadas de 22/03/2021 a 27/10/2022, e a busca que chega a
uma página sem nenhuma, antes da última, levanta
`PaginaInesperadaError`: colete o período até 21/03/2021 e o que
começa em 28/10/2022 em buscas separadas. Fora dele, as páginas
também trazem um pouco menos decisões que o tamanho pedido, e a
tabela fica menor que o total do portal: na coleta completa (`paginas=None`), um
`DecisoesNaoListadasWarning`
diz as linhas trazidas e o total. Com `paginas`, o aviso só sai
quando a última página da busca é pedida e vem sem nenhuma.

O portal só entrega os 10.000 primeiros resultados de uma busca (200
páginas de 50). A coleta completa para neles, com `UserWarning`:
divida a busca por `data_publicacao_*` para trazer os demais.

Há meses quase sem decisões no portal: em 26/12/2026, “recurso”
publicado em 2024 contava 3.645 em abril, 70 em março e nenhuma em
junho. As decisões existem: em 28/12/2026, nenhuma das 13 de junho de
2024 e de novembro de 2026 procuradas pelo número do processo estava na
busca. Por isso toda busca emite um
`AcervoIncompletoWarning`: a
tabela vazia não prova que não há decisão. Numa série por mês, compare
com um termo muito comum antes de ler uma queda.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre. Palavras soltas trazem as decisões
    com todas elas; aspas buscam a frase exata.
  * **paginas** – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjgo) de `InputCJSGTJGO`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, inclusive `data_julgamento_*`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página além dos 10.000 primeiros resultados; nada é pedido.
  * **ValidationError** – Filtro inválido, inclusive código que os seletores
        do formulário não oferecem para a instância, `id_area` e
        `id_serventia_subtipo`, ou combinação deles que o formulário não monta.
  * **TokenDoCaptchaError** – O Chrome não deu o token (pediu o clique de
        uma pessoa ou a janela foi fechada); fica em
        `juscraper.core.token_no_navegador`.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Não há Chrome, Chromium ou Edge instalado, ou o
        `navegador` informado não existe; o portal não bloqueou nada.
  * **TurnstileRecusadoError** – O Projudi recusou o token em todas as
        tentativas de uma página; fica em `juscraper.courts.tjgo.download`.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – A página 1 traz resultados sem o total, uma
        resposta não é a página da busca, ou uma página dentro do total
        vem sem resultados (menos a última, que sai com o aviso) ou
        repete outra. Com outra página pedida já baixada, vem dentro do
        `ColetaParcialError`. Com o aviso do portal no lugar da
        busca, sai a subclasse `BuscaRecusadaError`.
* **Retorna:**
  Uma linha por decisão. `processo` sai no formato CNJ, também nas
  : decisões antigas, que o portal mostra com ponto no lugar do
    hífen; sem número reconhecível, sai `None`, com
    `UserWarning`. `ementa` e `texto` trazem o mesmo
    texto, a ementa que a página mostra; `data_publicacao` vem
    do “Julgado em” da página, que é a data da publicação (até 3 dias
    depois do julgamento em 18 acórdãos de câmaras; nas turmas
    recursais, não se sabe), e `data_hora_publicacao`, a mesma
    data com a hora. A do julgamento só está no
    inteiro teor, e nem sempre; `instancia`, do nome do órgão,
    diz de quem é a decisão (`"segundo_grau"` ou
    `"turma_recursal"`); `id_arquivo` é o do inteiro
    teor, que [`baixar_acordaos()`](#juscraper.courts.tjgo.client.TJGOScraper.baixar_acordaos) baixa em PDF.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjgo = jus.scraper("tjgo")
>>> df = tjgo.cjsg("dano moral", paginas=1,
...                data_publicacao_inicio="2024-01-01")
```

#### baixar_acordao(id_arquivo, diretorio=None)

Baixa o PDF do inteiro teor de uma decisão da busca.

É o documento do botão “Baixar Inteiro teor” da página de resultados.
O raspador que fez a busca baixa sem token os arquivos que ela
listou, e o Chrome não abre. O arquivo que ele não listou (a tabela
salva de outro dia, ou de outro raspador) pede um token do Cloudflare
Turnstile só para ele, como o [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg): precisa do Chrome
instalado e de um computador com tela. O PDF que já
está no destino volta sem pedido.

* **Parâmetros:**
  * **id_arquivo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `id_arquivo` do [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjgo.client.TJGOScraper.download_path). O
    PDF vai para `<diretorio>/acordaos/<id_arquivo>.pdf`.
* **Levanta:**
  * **EntradaInvalidaError** – `id_arquivo` vazio ou com algo além de
        dígitos; antes do pedido. Subclasse de `ValueError`.
  * **InteiroTeorIndisponivelError** – O portal respondeu sem PDF; nada é
        gravado. `ArquivoIndisponivelError`, a subclasse, quando ele
        diz que o arquivo não está disponível ou está bloqueado, como
        ao id que não conhece.
  * **TokenDoCaptchaError** – O arquivo pede token, e o Chrome não o deu.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – O arquivo pede token, e não há Chrome, Chromium ou
        Edge instalado, ou o `navegador` informado não existe.
  * **TurnstileRecusadoError** – O Projudi recusou todos os tokens.
* **Retorna:**
  Caminho do PDF gravado. Ele traz o voto e o acórdão, e nem sempre
  : repete a ementa. Nos de 2020 conferidos, o portal imprime os
    dados da assinatura digital como caracteres ilegíveis no
    começo e no fim do texto.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjgo = jus.scraper("tjgo")
>>> df = tjgo.cjsg("dano moral", paginas=1)
>>> caminho = tjgo.baixar_acordao(df["id_arquivo"].iloc[0])
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o PDF do inteiro teor de cada linha da busca; ver [`baixar_acordao()`](#juscraper.courts.tjgo.client.TJGOScraper.baixar_acordao).

Use o mesmo raspador da busca: os arquivos que ela listou vêm sem
token, um por `sleep_time` ou pouco mais. Os outros gastam um token
cada: em 24/12/2026, levaram de 11 s a 30 s por arquivo, contra pouco
mais de 1 s dos sem token. Para uma tabela salva, repetir a busca no
mesmo raspador antes do lote custa um token por termo; as páginas
lidas da pasta de `retomada` do [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg) não contam, porque não
são pedidas ao portal. A falha de uma
linha não interrompe o lote.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.tjgo.client.TJGOScraper.cjsg), ou tabela com a coluna `id_arquivo`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjgo.client.TJGOScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: cada linha vai para ela assim
    que baixada, e repetir a chamada pede só as que faltam, que
    falharam por motivo passageiro ou cujo arquivo não está mais no
    caminho gravado.
* **Levanta:**
  * **pydantic.ValidationError** – `cjsg` que não é `DataFrame`, ou
        `diretorio` ou `retomada` de tipo errado; nada é pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra tabela.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Um arquivo pede token, e não há Chrome, Chromium ou
        Edge instalado, ou o `navegador` informado não existe. Sem
        `retomada`, a tabela se perde, mas os PDFs já baixados ficam no
        destino, e a nova chamada não os pede de novo.
* **Retorna:**
  As linhas da entrada com `caminho_acordao` (`None` na falha) e
  : `motivo_falha`: `entrada_invalida` (sem pedido),
    `nao_encontrado` (indisponível ou bloqueado; a `retomada`
    não o pede de novo), `nao_pdf`, `captcha_esgotado` (o portal
    recusou os tokens) ou um motivo de rede de
    `MOTIVOS_FALHA`, num
    `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` (o
    Chrome não deu o token) ou `erro_de_gravacao`, ou o segundo
    `captcha_esgotado` seguido, encerra o lote, e as linhas
    seguintes saem com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> with jus.scraper("tjgo") as tjgo:
...     df = tjgo.cjsg("dano moral", paginas=1)
...     df = tjgo.baixar_acordaos(df, diretorio="tjgo")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjgo.schemas.InputCJSGTJGO

Base: `SearchBase`, `InstanciasMixin`, `DataPublicacaoMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJGOScraper.cjsg()`.

#### *field* id_instancia *: Annotated[Literal['0', '15', '151'] | [None](https://docs.python.org/3/builtins/constants.html#None), \_CODIGO]* *= None*

Deprecado, sai na 0.9.0: `15` é `turmas_recursais=False`, `151`, `segundo_grau=False`, e `0`, o padrão.

#### *field* id_area *: Annotated[Literal['0', '1', '2'], \_CODIGO]* *= '0'*

`0` todas, `1` cível, `2` criminal. Com `segundo_grau=False`, só `0`, como no formulário.

#### *field* id_serventia_subtipo *: Annotated[[str](https://docs.python.org/3/builtins/stdtypes.html#str), \_CODIGO]* *= '0'*

Código do seletor “Órgão” (`14` Câmaras Cíveis, `20` Câmaras Criminais, `66` Turmas Recursais); `0`, todos. Só os que o formulário oferece para a instância e a área. O `6` (Turma Recursal Cível e Criminal), que o formulário oferece, voltou vazio (23/12/2026).

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ do processo.

#### *field* tamanho_pagina *: TamanhoPagina* *= 50*

Itens por página (`qtdeItensPagina`), até 50, o máximo do formulário.

* **Constraints:**
  - **gt** = 0

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.courts.tjgo.schemas.InputBaixarAcordaosTJGO

Base: `InputBaixarDoCjsgBase`

Filtros de `TJGOScraper.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*
