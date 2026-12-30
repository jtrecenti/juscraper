# TJSC: `TJSCScraper`

Referência completa do raspador do TJSC. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJSC](../tribunais/tjsc.html.md).

### *class* juscraper.courts.tjsc.client.TJSCScraper

Base: `ConstrutorComPastaMixin`, `CjsgScraper`[[`InputCJSGTJSC`](#juscraper.courts.tjsc.schemas.InputCJSGTJSC)]

Raspador do Tribunal de Justiça de Santa Catarina (TJSC).

Usa a busca de jurisprudência do eproc em `eprocwebcon.tjsc.jus.br` e a
do Diário da Justiça eletrônico em `busca.tjsc.jus.br`. Os perfis de
`politica` são `"cjsg"`, `"acordao"` e `"diario"`.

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

apelido de [`InputCJSGTJSC`](#juscraper.courts.tjsc.schemas.InputCJSGTJSC)

#### perfis_http *: ClassVar[Mapping[[str](https://docs.python.org/3/builtins/stdtypes.html#str), RequestPolicy]]* *= {'acordao': RequestPolicy(timeout=60, max_retries=3, base_backoff=2.0, max_backoff=300.0, max_retry_after=300.0, retryable_statuses=frozenset({403, 500, 502, 503, 504, 429}), retry_on_timeout=False, retry_on_connection_error=False, expect_json=False), 'cjsg': RequestPolicy(timeout=60, max_retries=3, base_backoff=2.0, max_backoff=300.0, max_retry_after=300.0, retryable_statuses=frozenset({403, 500, 502, 503, 504, 429}), retry_on_timeout=True, retry_on_connection_error=True, expect_json=False), 'diario': RequestPolicy(timeout=60, max_retries=3, base_backoff=2.0, max_backoff=300.0, max_retry_after=300.0, retryable_statuses=frozenset({403, 500, 502, 503, 504, 429}), retry_on_timeout=True, retry_on_connection_error=True, expect_json=True)}*

O portal derruba às vezes a conexão keep-alive reaproveitada. A busca é POST, que o `HTTPScraper` não
repete sozinho nessa queda (#440); o perfil liga a nova tentativa. Também às vezes não responde: em 26/12/2026,
2 de cerca de 50 buscas ficaram 60 segundos em silêncio, e uma delas, repetida, veio em 0,7 s.

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos no TJSC, pela ementa; as monocráticas e as sentenças com o termo, só com `buscar_em`.

Por padrão, o termo é procurado na ementa, e as monocráticas, as sentenças
e os despachos quase nunca têm uma: a busca aceita todos os tipos, mas traz
na prática só acórdãos, do tribunal e das turmas recursais. Em 24/12/2026,
“direito” achava 0 sentenças na ementa e 77.583 no inteiro teor, com
`buscar_em="inteiro_teor"`. A busca com
termo que os alcança avisa, com
[`TermoSoNaEmentaWarning`](excecoes.html.md#juscraper.common.exceptions.TermoSoNaEmentaWarning), salvo se a
chamada escolhe `buscar_em` e não pede esses tipos.

O portal só ordena pela data, e as decisões do mesmo dia trocam de lugar
entre um pedido e outro: uma página pode repetir uma decisão de outra e
deixar de fora uma terceira. A busca inteira (`paginas=None`) tira as
repetidas e, se faltam decisões para o total, pede as páginas de novo, até
completá-lo ou até quatro vezes. A busca de mais de 500 decisões é
dividida por data de julgamento, e só o período com falta se repete; as
decisões sem essa data, que o filtro `data_julgamento_*` não alcança,
vêm das últimas páginas da busca sem datas.
Com `paginas`, a tabela sai como o portal a entrega; para achar as
repetidas, compare `id_jurisprudencia`.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre, procurado no campo de
    `buscar_em`. Palavras soltas trazem as decisões com todas
    elas; aspas buscam a frase exata.
  * **paginas** – Páginas 1-based, de 100 decisões; `None` baixa todas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjsc) de `InputCJSGTJSC`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página sem “N documentos encontrados”, como depois de
        uma mudança do portal, também com `paginas=1`.
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – O portal redireciona a busca (mudança de endereço).
  * [**requests.ConnectionError**](https://requests.readthedocs.io/en/latest/api/#requests.ConnectionError) – O portal derruba a conexão em todas as
        tentativas do perfil `"cjsg"` (ajustável com `politica=`).
  * [**requests.Timeout**](https://requests.readthedocs.io/en/latest/api/#requests.Timeout) – O portal não responde em nenhuma delas.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – A coleta para depois de alguma página baixada;
        `resultado` traz as que vieram.
* **Avisos:**
  * **\`\`TermoSoNaEmentaWarning\`\`** – Busca com termo na ementa que alcança
  * **tipos quase sempre sem ementa. Subclasse de \`\`UserWarning\`\`, em**
  * **\`\`juscraper.common.exceptions\`\`.**
  * **\`\`PrimeiroGrauDesdeNovembroWarning\`\`** – Busca de todos os tipos, no
  * **inteiro teor ou sem termo, que alcança novembro de 2026 em diante,**
  * **quando o portal passou a trazer as decisões de varas e juizados.**
  * **Subclasse de \`\`UserWarning\`\`, em \`\`juscraper.courts.tjsc.exceptions\`\`.**
  * **\`\`UserWarning\`\`** – Registro sem número de processo (nem link nem texto
  * **\`\`<numero>/TJSC\`\`), que sai com \`\`processo\`\` vazio; ou a busca**
  * **inteira que, depois de repassar as páginas, ainda não soma o total; ou**
  * **a coleta dividida de mais de 100 pedidos, com a dica da \`\`retomada\`\`.**
* **Retorna:**
  Uma linha por decisão. O item só com a `decisao` a repete em
  : `ementa`, e `classe` sai sem o código do portal (`ApCiv -
    Apelação` vira `Apelação`). `data_julgamento` sai vazia
    quando o portal grava 01/01/1900 no lugar da que falta.
    `tipo_documento` traz o tipo como o portal o escreve;
    `instancia`, tirada dele, é `"segundo_grau"`,
    `"turma_recursal"` ou, nos documentos do primeiro grau, vazia;
    `tipo_decisao`, também tirada dele, é `"acordao"`,
    `"monocratica"`, `"sentenca"`, `"decisao_presidencia"` (da
    Vice-Presidência) e `"decisao_primeiro_grau"`, as duas com os
    despachos, que o portal não separa, ou `"termo_audiencia"`; e
    `id_jurisprudencia`, o código que [`baixar_acordaos()`](#juscraper.courts.tjsc.client.TJSCScraper.baixar_acordaos)
    recebe. `relator` traz, nos documentos do primeiro grau, o
    magistrado que os assina. Nos acórdãos, `decisao` é só o parágrafo do
    resultado, e o texto inteiro vem por [`baixar_acordaos()`](#juscraper.courts.tjsc.client.TJSCScraper.baixar_acordaos);
    nas monocráticas, nas sentenças e nos despachos, é o texto da
    decisão.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsc = jus.scraper("tjsc")
>>> df = tjsc.cjsg("dano moral", paginas=1,
...                data_publicacao_inicio="2024-01-01")
```

#### baixar_acordao(id_jurisprudencia, diretorio=None)

Baixa o inteiro teor de um documento da busca, em HTML, como o portal o serve.

O botão “Exibir inteiro teor do documento” leva a uma página HTML
(ISO-8859-1), e não a um PDF. No acórdão do eproc, ela traz o
relatório, o voto, a ementa com o acórdão e o extrato da ata. O arquivo
é gravado como veio; o texto sai, por exemplo, com
`juscraper.common.texto.html_para_texto`. Serve a todos os tipos de
documento, também às monocráticas e às sentenças.

Um pedido por documento, a `sleep_time` segundos ou mais do anterior.
O arquivo que já está no destino volta sem pedido.

* **Parâmetros:**
  * **id_jurisprudencia** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `id_jurisprudencia` do [`cjsg()`](#juscraper.courts.tjsc.client.TJSCScraper.cjsg), em
    texto: são até 30 dígitos, que um número arredonda.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjsc.client.TJSCScraper.download_path). O
    HTML vai para `<diretorio>/acordaos/<id_jurisprudencia>.html`.
* **Levanta:**
  * **EntradaInvalidaError** – `id_jurisprudencia` vazio ou fora da forma
        do portal; antes do pedido. Subclasse de `ValueError`.
  * **DocumentoIndisponivelError** – O portal respondeu que o conteúdo não
        está disponível para visualização; nada é gravado.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O portal respondeu com outra página, como a
        de erro, que ele dá também ao id que não conhece.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O portal pediu a verificação de segurança
        (CAPTCHA).
* **Retorna:**
  Caminho do HTML gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsc = jus.scraper("tjsc")
>>> df = tjsc.cjsg("dano moral", paginas=1)
>>> caminho = tjsc.baixar_acordao(df["id_jurisprudencia"].iloc[0])
```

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

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o inteiro teor de cada linha da busca, em HTML; ver [`baixar_acordao()`](#juscraper.courts.tjsc.client.TJSCScraper.baixar_acordao).

Um pedido por linha, na ordem da tabela. A linha cujo arquivo já está
em `diretorio` não faz pedido, e a falha de uma linha não interrompe
o lote.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.tjsc.client.TJSCScraper.cjsg), ou tabela com a coluna
    `id_jurisprudencia`. Ao ler a tabela de um CSV, use
    `dtype={"id_jurisprudencia": str}`: como número, o id perde
    dígitos.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjsc.client.TJSCScraper.download_path).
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
  : `motivo_falha`: `entrada_invalida`, `nao_encontrado` (o
    portal diz que o conteúdo não está disponível),
    `resposta_inesperada` ou um motivo de rede de
    `MOTIVOS_FALHA`, num
    `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` ou
    `erro_de_gravacao` encerra o lote, e as linhas seguintes saem
    com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsc = jus.scraper("tjsc")
>>> df = tjsc.cjsg("dano moral", paginas=1)
>>> df = tjsc.baixar_acordaos(df, diretorio="tjsc", retomada="tjsc_acordaos")
```

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjsc.client.TJSCScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjsc.client.TJSCScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjsc.client.TJSCScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjsc.client.TJSCScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjsc.client.TJSCScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjsc.client.TJSCScraper.cjsg).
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

#### listar_diario(pesquisa=None, paginas=None, \*\*kwargs)

Busca no Diário da Justiça eletrônico do TJSC, desde 03/07/2006, com o texto de cada página.

O resultado é a página do diário, e não o ato: a mesma página traz atos de
vários processos, e um ato pode continuar na seguinte. O diário mudou de
alcance: “intimação” achava 323.456 páginas de 2019, 29.520 de 2021 e
6.353 de 2026 (28/12/2026), e a queda não quer dizer menos decisões. As
comunicações recentes estão no `listar_comunicacoes` do ComunicaCNJ.

O portal manda 20 páginas do diário por pedido, e não mais. Restrinja a
busca pelo período, pela edição ou pelo caderno: sem termo nem filtro, ela
traz o diário inteiro, em mais de 100 mil pedidos.

Numa coleta grande, termine o período num dia que já passou. A edição que
sai durante a coleta desloca os resultados: alguns se repetem, e os mais
antigos podem faltar. Com `retomada`, as páginas gravadas são pedidas de novo.

O diário traz nomes de partes. Ele é público, mas a base com os nomes pede
cuidado: guarde só o que a pesquisa precisa e retire os nomes do que for
divulgar.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Palavras a procurar no texto da página, sem diferença de
    acento: as soltas têm de estar todas nela, e aspas buscam a frase
    exata. Serve também ao número do processo. `None` traz todas as
    páginas dos filtros.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based da busca, de 20 resultados; `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistardiariotjsc) de `InputListarDiarioTJSC`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, como o caderno que não existe.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data ilegível ou início depois do fim.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta que não é o JSON da busca.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Resposta sem a contagem, ou página dentro do
        total vazia ou repetida.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página lida; `.resultado`
        traz o que veio.
* **Retorna:**
  Uma linha por página do diário, da edição mais nova para a mais
  : antiga: `id_pagina`, `edicao`, `data_disponibilizacao` (a
    impressa na edição; a publicação é o dia útil seguinte),
    `data_hora_disponibilizacao` (meia-noite nas edições antigas, em
    que o portal não guarda a hora), `caderno`, `pagina`, `texto`
    e `url`, o PDF da página. O texto vem de um PDF, e alguns títulos
    saem com as letras separadas (“Se gun da-fe i ra”).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjsc = jus.scraper("tjsc")
>>> df = tjsc.listar_diario('"voo cancelado"', data_disponibilizacao_inicio="01/01/2015",
...                         data_disponibilizacao_fim="31/12/2016")
>>> edicao = tjsc.listar_diario(edicao=3074, caderno="Caderno Jurisdicional do Tribunal de Justiça")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjsc.schemas.InputCJSGTJSC

Base: `SearchBase`, `InstanciasMixin`, `DataJulgamentoMixin`, `DataPublicacaoMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJSCScraper.cjsg()`.

#### *field* buscar_em *: NoneUsaOPadrao[BuscarEm]* *= 'ementa'*

`inteiro_teor` inclui a ementa; `None` usa o padrão.

#### *field* processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* tipo_documento *: NomeOuLista* *= None*

Tipos de documento, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): Acórdãos do Tribunal de Justiça, Decisões Monocráticas do Tribunal de Justiça, Despachos/Decisões da Vice-Presidência, Acórdãos das Turmas Recursais, Decisões Monocráticas das Turmas Recursais, Acórdãos das Turmas de Uniformização, Decisões Monocráticas das Turmas de Uniformização, Acórdãos do Conselho da Magistratura, Sentenças, Despachos/Decisões do Primeiro Grau, Termos de Audiência do Primeiro Grau. Sem valor, todos os das instâncias pedidas; não combina com `segundo_grau` nem `turmas_recursais`. As monocráticas, os despachos e os documentos do primeiro grau quase nunca têm ementa, e só aparecem com `buscar_em="inteiro_teor"`.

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

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.courts.tjsc.schemas.InputBaixarAcordaosTJSC

Base: `InputBaixarDoCjsgBase`

Filtros de `TJSCScraper.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*

### *pydantic model* juscraper.courts.tjsc.schemas.InputListarDiarioTJSC

Base: `SearchBase`, `RetomadaMixin`

Filtros de `TJSCScraper.listar_diario()`.

#### *field* pesquisa *: NoneUsaOPadrao[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= ''*

#### *field* edicao *: InteiroPositivo | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número da edição.

#### *field* caderno *: NomeOuLista* *= None*

Cadernos do diário, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): Caderno Único (de 03/07/2006 a 14/08/2016), Caderno Jurisdicional do Tribunal de Justiça (de 15/08/2016 a 28/01/2022), Caderno Jurisdicional das Turmas de Recursos e de Uniformização (de 15/08/2016 a 28/01/2022), Caderno Jurisdicional das Comarcas (de 15/08/2016 a 28/01/2022), Caderno Jurisdicional do Poder Judiciário (desde 29/01/2022), Caderno Administrativo do Poder Judiciário (desde 15/08/2016). Sem valor, todos.

#### *field* data_disponibilizacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_disponibilizacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*
