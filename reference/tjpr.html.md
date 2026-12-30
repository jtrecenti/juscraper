# TJPR: `TJPRScraper`

Referência completa do raspador do TJPR. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJPR](../tribunais/tjpr.html.md).

### *class* juscraper.courts.tjpr.client.TJPRScraper

Base: `ConstrutorComPastaMixin`, `CjsgDownloadScraper`

Raspador do Tribunal de Justiça do Paraná.

`sleep_time` é a pausa entre um pedido e outro ao portal, dois por página
de resultados; o padrão, 1 s, trouxe 300 páginas seguidas sem bloqueio em
24/12/2026. Os perfis de `politica` são `"cjsg"` (home e busca),
`"inteiro_teor"` (ementas completas, texto e arquivo da decisão) e
`"ementa"` (a ementa pedida sozinha).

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

apelido de [`InputCJSGTJPR`](#juscraper.courts.tjpr.schemas.InputCJSGTJPR)

#### \_\_init_\_(`*`, sleep_time=1.0, download_path=None, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira, entre uma busca e a seguinte e entre dois inteiros
    teores. Default 1.
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Pasta de `baixar_acordaos`. `None` usa um
    diretório temporário.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador, os de
    `perfis_http` (ver `RequestPolicy`),
    por exemplo `{"cjsg": {"timeout": 60, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa o HTML das páginas de [`cjsg()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg), sem `incluir_corte_idh`.

* **Retorna:**
  Um HTML por página, que [`cjsg_parse()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg_parse) lê, com as ementas
  : completas anexadas e, se `incluir_inteiro_teor`, o texto das
    decisões; com `retomada`,
    a pasta, gravada sem as linhas da Corte IDH.
* **Levanta:**
  [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Com `incluir_corte_idh`: as páginas sempre trazem a Corte
      IDH; para mantê-la, passe a opção a [`cjsg_parse()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg_parse).
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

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

#### cjsg_parse(resultados_brutos, criterio=None, `*`, incluir_corte_idh=False)

Lê as páginas de [`cjsg_download()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg_download).

As ementas já vêm completas de lá. Só pede ao portal as que faltam: as
da Corte IDH, com `incluir_corte_idh`, e as das páginas baixadas por
uma versão anterior.

* **Parâmetros:**
  * **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – HTMLs de [`cjsg_download()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg_download), ou a pasta de
    `retomada`, já com as ementas completas.
  * **criterio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo da busca, repassado ao portal ao buscar a ementa
    completa; só muda o destaque, que o texto descarta.
  * **incluir_corte_idh** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Mantém os precedentes da Corte IDH, como em
    [`cjsg()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg).
* **Retorna:**
  Uma linha por decisão, como em [`cjsg()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg); `inteiro_teor` só
  : das páginas baixadas com `incluir_inteiro_teor`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `incluir_corte_idh` que não é `bool`.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – HTML que não é página de resultados, ou
        página do portal no lugar de uma ementa.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O CloudFront do portal bloqueou o pedido
        de uma ementa da primeira página da lista.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Um pedido de ementa falhou depois de outras
        páginas completadas, que estão em `.resultado`; a mensagem
        diz de onde continuar.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – `incluir_corte_idh=True` com uma pasta de `retomada`
        coletada sem a Corte IDH.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos e monocráticas no TJPR; com termo, as monocráticas sem ementa só com `buscar_em`.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre, procurado no campo de
    `buscar_em`. Palavras soltas trazem as decisões com todas
    elas; aspas buscam a frase exata.
  * **paginas** – Páginas 1-based; `None` busca todas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjpr) de `InputCJSGTJPR`.

Por padrão o termo é procurado só na ementa, como no site, e ficam de
fora as monocráticas que o portal publica sem ementa e os acórdãos que
só trazem o termo no voto. `buscar_em="inteiro_teor"` procura no
texto e na ementa. A busca sem termo traz todas.

O número do processo vai em `numero_processo`, com `pesquisa=""`. No termo,
ele é procurado no texto, e parte das decisões não cita o próprio número: a
busca volta vazia com o processo na base. Os processos do sistema novo do
tribunal, com número iniciado em 6, não estão na busca (12 de 12 conferidos em
27/12/2026).

O portal mistura à tabela até 10 precedentes da Corte IDH por página.
Por padrão eles ficam de fora, e a página rende menos de 50 linhas: a
contagem do portal soma as duas fontes. Com `retomada`, a pasta só
tem a Corte IDH se `incluir_corte_idh` estava ligado; a mesma pasta
não serve às duas opções.

São 2 pedidos por página: a lista, que corta as ementas longas, e a
página que traz todas elas inteiras. As da Corte IDH vêm uma por
pedido, até 10 por página.

O texto das decisões é opcional. Com `incluir_inteiro_teor`,
ele vem na coluna `inteiro_teor`, em texto puro e um parágrafo por
linha, no mesmo pedido das ementas (cerca de 1 MB por página), também
nas monocráticas sem ementa. É a
transcrição que o portal mostra, sem as imagens e sem o voto vencido;
o documento original é o de [`baixar_acordaos()`](#juscraper.courts.tjpr.client.TJPRScraper.baixar_acordaos). Na busca de
muitas páginas, use `retomada`, que não guarda as páginas na memória.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, ou `incluir_corte_idh` que não é `bool`.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – A primeira página baixada não permite fixar o total de
        páginas (`juscraper.utils.pagination.resolve_total_pages()`).
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Resposta que não é a página de resultados (a
        da intranet, uma página de erro), ou página dentro do total vazia
        ou repetida, ou ementas e textos de outras decisões que não as
        da página.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O CloudFront do portal bloqueou os
        pedidos na primeira página.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha, inclusive o bloqueio, depois de outras
        páginas baixadas. `resultado` traz as anteriores, completas,
        e a mensagem diz as que faltam. Com `retomada`, repetir a
        chamada continua de onde parou.
* **Avisos:**
  * **\`\`UserWarning\`\` quando o \`\`numero_processo\`\` CNJ começa em 6 e nada vem** – a
  * **falta não prova que o processo não foi julgado.**
  * **\`\`EmentaPendenteWarning\`\`** – Decisões cuja ementa o portal ainda não
  * **liberou (“Conteúdo pendente de análise e liberação para consulta**
  * **pública.”), com a contagem; é comum (79 das 100 primeiras linhas de**
  * **\`\`cjsg** (‘“apostas online”’)\`\` em 30/11/2026)
  * **\`\`UserWarning\`\`, em \`\`juscraper.courts.tjpr.exceptions\`\`.**
* **Retorna:**
  Uma linha por decisão, sem `data_publicacao`, mais `fonte` e
  : `caso` com `incluir_corte_idh=True`; nas linhas da Corte IDH, `processo`,
    `orgao_julgador`, `relator`, `id_documento`,
    `tipo_decisao`, `tipo_decisao_portal` e `url_documento` vêm vazios. `ementa` é `None`
    na decisão que o portal publica sem ementa, em geral
    monocrática, e na que tem a ementa pendente. `tipo_decisao` é `"acordao"` ou
    `"monocratica"`, e `tipo_decisao_portal`, o rótulo do portal
    (`"Acórdão"`, `"Decisão monocrática"`); `id_documento` serve a
    [`baixar_acordaos()`](#juscraper.courts.tjpr.client.TJPRScraper.baixar_acordaos) e `url_documento` abre a decisão no
    portal. `inteiro_teor`, só com `incluir_inteiro_teor=True`,
    é `None` nas decisões em segredo de justiça e em parte das de
    1998, que o portal publica sem o texto. `instancia`, do nome do
    órgão, diz de quem é a decisão: `"segundo_grau"` ou
    `"turma_recursal"`; sai vazia nas linhas da Corte IDH e nas do
    Tribunal de Alçada, extinto (`"Nona Câmara Cível (extinto TA)"`).

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpr = jus.scraper("tjpr")
>>> df = tjpr.cjsg("dano moral", paginas=1, incluir_corte_idh=True)
>>> corte_idh = df[df["fonte"] == "Corte IDH"]
>>> df = tjpr.cjsg("dano moral", paginas=1, incluir_inteiro_teor=True)
>>> df = tjpr.cjsg("dano moral", paginas=1, buscar_em="inteiro_teor")
>>> df = tjpr.cjsg("", numero_processo="0002216-78.2021.8.16.0000")
```

#### baixar_acordao(id_documento, diretorio=None)

Baixa o arquivo de uma decisão da busca, acórdão ou monocrática, como o portal o serve.

É um PDF ou, nas decisões mais novas, um ZIP com um ou mais PDFs (o
acórdão e os votos vencidos), que fica como veio. São dois pedidos por
decisão, a `sleep_time` um do outro: a página dela e o arquivo, cujo
endereço o portal gera na página. O arquivo que já está no destino
volta sem pedido.

As decisões em segredo de justiça e as antigas não têm arquivo (em
24/12/2026, tinham as de 2012 em diante, e não as de 2008 para trás);
o texto das antigas vem no [`cjsg()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg) com `incluir_inteiro_teor`.

* **Parâmetros:**
  * **id_documento** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `id_documento` do [`cjsg()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjpr.client.TJPRScraper.download_path). O
    arquivo vai para `<diretorio>/acordaos/<id_documento>.pdf` ou
    `.zip`.
* **Levanta:**
  * **IdDocumentoInvalidoError** – `id_documento` que não é só dígitos,
        como a célula vazia; antes do pedido. Subclasse de `ValueError`.
  * **ArquivoIndisponivelError** – O portal não oferece o arquivo da decisão.
  * **ArquivoInesperadoError** – O arquivo não é PDF nem ZIP; nada é gravado.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O portal respondeu com outra página.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O CloudFront do portal bloqueou o pedido.
* **Retorna:**
  Caminho do arquivo gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpr = jus.scraper("tjpr")
>>> df = tjpr.cjsg("dano moral", paginas=1)
>>> caminho = tjpr.baixar_acordao(df["id_documento"].iloc[0])
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o arquivo de cada linha do cjsg, acórdão ou monocrática; ver [`baixar_acordao()`](#juscraper.courts.tjpr.client.TJPRScraper.baixar_acordao).

Dois pedidos por linha, na ordem da tabela; a linha cujo arquivo já
está em `diretorio` não faz pedido, e a falha de uma linha não
interrompe o lote. Para só o texto,
`cjsg(..., incluir_inteiro_teor=True)` faz 2 pedidos por página
de até 50 decisões.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.tjpr.client.TJPRScraper.cjsg), ou tabela com a coluna `id_documento`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjpr.client.TJPRScraper.download_path).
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
  : `motivo_falha`: `entrada_invalida` (também nas linhas da
    Corte IDH), `nao_encontrado` (sem arquivo no portal),
    `nao_pdf`, `resposta_inesperada` ou um motivo de rede de
    `MOTIVOS_FALHA`, num
    `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` ou
    `erro_de_gravacao` encerra o lote, e as linhas seguintes saem
    com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjpr = jus.scraper("tjpr")
>>> df = tjpr.cjsg("dano moral", paginas=1)
>>> df = tjpr.baixar_acordaos(df.head(5), diretorio="tjpr")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjpr.schemas.InputCJSGTJPR

Base: `SearchBase`, `DataJulgamentoMixin`, `DataPublicacaoMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJPRScraper.cjsg()`.

#### *field* buscar_em *: NoneUsaOPadrao[BuscarEm]* *= 'ementa'*

`inteiro_teor` procura no texto da decisão e na ementa, e é o que acha as monocráticas sem ementa; `None` usa o padrão.

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ, com ou sem a máscara, ou o antigo, como na coluna `processo` (`138114-2`). Vale junto com os outros filtros; só por ele, passe `pesquisa=""`.

#### *field* incluir_corte_idh *: StrictBool* *= False*

Mantém os precedentes da Corte IDH que o portal mistura à tabela; neles, os filtros de data não valem. Só no `cjsg`.

#### *field* incluir_inteiro_teor *: StrictBool* *= False*

Traz o texto inteiro de cada decisão na coluna `inteiro_teor`, que vem no mesmo pedido das ementas completas.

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

### *pydantic model* juscraper.courts.tjpr.schemas.InputBaixarAcordaosTJPR

Base: `InputBaixarDoCjsgBase`

Filtros de `TJPRScraper.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*
