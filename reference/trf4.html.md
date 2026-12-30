# TRF4: `TRF4Scraper`

Referência completa do raspador do TRF4. Para uma visão geral, com exemplos e imagens do site, veja a [página do TRF4](../tribunais/trf4.html.md).

### *class* juscraper.courts.trf4.client.TRF4Scraper

Base: `EprocTRFMixin`, `ConstrutorComPastaMixin`, `CjsgComCatalogos`[[`InputCJSGTRF4`](#juscraper.courts.trf4.schemas.InputCJSGTRF4)], `CjsgScraper`[[`InputCJSGTRF4`](#juscraper.courts.trf4.schemas.InputCJSGTRF4)]

Raspador do Tribunal Regional Federal da 4ª Região (TRF4).

Usa a pesquisa de jurisprudência em `jurisprudencia.trf4.jus.br`, com decisões do tribunal, da Turma Regional
de Uniformização, das turmas recursais do RS, de SC e do PR e, no `cjpg`, algumas sentenças.
Os perfis de `politica` são `"cjsg"` e `"acordao"`.

#### MOTIVO_SEM_CONSULTA_PROCESSUAL *: ClassVar[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= "O juscraper não consulta processos do TRF4, só a jurisprudência (cjsg e cjpg): a consulta pública do eproc está desativada, e a consulta processual unificada (consulta.trf4.jus.br, 2º grau e 1º grau do RS, de SC e do PR) exige um token do Cloudflare Turnstile, validado no servidor, e o desafio pede o clique de uma pessoa, também num navegador controlado por automação; com token inválido, o portal responde 'Captcha inválido' (revalidado em 10/12/2026). Diagnóstico em https://github.com/jtrecenti/juscraper/blob/main/docs/captcha/trf4_captcha.md e na issue #374."*

Por que a consulta processual não existe aqui.

#### INPUT_CJSG

apelido de [`InputCJSGTRF4`](#juscraper.courts.trf4.schemas.InputCJSGTRF4)

#### INPUT_CJPG

apelido de [`InputCJPGTRF4`](#juscraper.courts.trf4.schemas.InputCJPGTRF4)

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos, monocráticas e decisões da Vice-Presidência no TRF4, com as turmas recursais.

O padrão é o do site do TRF4: o termo é procurado no inteiro teor, em todos
os tipos de documento. A diferença é `agrupar_resultados`, que lá vem
marcado: a contagem do navegador sai menor que a daqui.

O acervo começa em 1989, com volume cheio a partir de 2007; o das turmas
recursais, em 2006. As sentenças das varas federais ficam em [`cjpg()`](#juscraper.courts.trf4.client.TRF4Scraper.cjpg).

O portal só ordena pela data, e as decisões do mesmo dia trocam de lugar
entre um pedido e outro: uma página pode repetir uma decisão de outra e
deixar de fora uma terceira. A busca inteira (`paginas=None`) tira as
repetidas e, se faltam decisões para o total, pede as páginas de novo, até
completá-lo ou até quatro vezes. A busca de mais de 500 decisões é
dividida por data de julgamento, e só o período com falta se repete; com
`agrupar_resultados`, não se divide, e a busca toda se repete. Com
`paginas`, a tabela sai como o portal a entrega; para achar as
repetidas, compare `id_jurisprudencia`.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre, procurado no lugar de
    `buscar_em`. Palavras soltas trazem as decisões com todas
    elas; aspas buscam a frase exata; `ou`, `não`, `prox` e
    `*` são os operadores do portal. Pode ficar vazio.
  * **paginas** – Páginas 1-based, de 500 decisões; `None` baixa todas. A
    página cheia pesa de 7 a 11 MB.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtrf4) de `InputCJSGTRF4`.

`classe`, `relator` e `orgao_julgador` são conferidos nas listas do
formulário, lidas num pedido só, na primeira busca que usa um deles. A
lista de órgãos junta as turmas e as varas: o nome de uma vara é aceito, mas
aqui não acha nada; as sentenças dela vêm por [`cjpg()`](#juscraper.courts.trf4.client.TRF4Scraper.cjpg).

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Classe, relator ou órgão fora da lista do formulário,
        com os mais parecidos, antes da busca.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Página sem “N documentos encontrados”, como
        depois de uma mudança do portal. Subclasse de `ValueError`.
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – O portal redireciona a busca (mudança de endereço).
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – A coleta para depois de alguma página baixada;
        `resultado` traz as que vieram.
* **Avisos:**
  * **\`\`TermoSoNaEmentaWarning\`\`** – Termo procurado fora do inteiro teor em
  * **monocráticas ou decisões da Vice-Presidência, que quase nunca têm**
  * **ementa. Subclasse de \`\`UserWarning\`\`, em \`\`juscraper.common.exceptions\`\`.**
* **Retorna:**
  Uma linha por documento. `tipo_documento` traz o tipo como o
  : portal o escreve; `tipo_decisao`, tirada dele, é
    `"acordao"`, `"monocratica"` ou, nas decisões e nos
    despachos da Vice-Presidência, `"decisao_presidencia"`; `instancia`, do nome do órgão, é
    `"segundo_grau"` ou `"turma_recursal"`. Nos acórdãos,
    `decisao` é o parágrafo do resultado, e o texto inteiro vem
    por [`baixar_acordaos()`](#juscraper.courts.trf4.client.TRF4Scraper.baixar_acordaos); nos outros tipos, é o texto da
    decisão. `ementa` sai vazia onde o portal não a mostra: nas
    monocráticas, nas decisões da Vice-Presidência e em quase
    todos os acórdãos das turmas recursais. `id_jurisprudencia`
    é o código que [`baixar_acordaos()`](#juscraper.courts.trf4.client.TRF4Scraper.baixar_acordaos) recebe.
    Nos documentos anteriores ao eproc podem vir também `revisor`,
    `fonte`, `indexacao`, `referencia_legislativa` e outras
    colunas, com o nome do rótulo no portal.

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf4 = jus.scraper("trf4")
>>> df = trf4.cjsg("dano moral", data_julgamento_inicio="01/12/2026",
...                data_julgamento_fim="05/12/2026", tipo_documento="Acórdão")
```

#### cjpg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa as páginas HTML de [`cjpg()`](#juscraper.courts.trf4.client.TRF4Scraper.cjpg), com os mesmos argumentos.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Os filtros de [`cjpg()`](#juscraper.courts.trf4.client.TRF4Scraper.cjpg).
* **Retorna:**
  Uma string HTML por página; com `retomada`, a pasta, que
  : [`cjpg_parse()`](#juscraper.courts.trf4.client.TRF4Scraper.cjpg_parse) lê.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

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

#### baixar_acordao(id_jurisprudencia, diretorio=None)

Baixa o inteiro teor de um documento da busca, em HTML, como o portal o serve.

O link “Inteiro Teor” leva a uma página HTML (ISO-8859-1), e não a um
PDF. No acórdão, ela traz o relatório, o voto, a ementa com o acórdão e
o extrato da ata. O arquivo é gravado como veio; o texto sai, por
exemplo, com `juscraper.common.texto.html_para_texto`. Serve a todos
os tipos de documento, também às monocráticas e às sentenças.

Um pedido por documento, a `sleep_time` segundos ou mais do anterior.
O arquivo que já está no destino volta sem pedido.

* **Parâmetros:**
  * **id_jurisprudencia** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `id_jurisprudencia` da busca, em texto:
    são 29 ou 30 dígitos, que um número arredonda.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.trf4.client.TRF4Scraper.download_path). O
    HTML vai para `<diretorio>/acordaos/<id_jurisprudencia>.html`.
* **Levanta:**
  * **EntradaInvalidaError** – `id_jurisprudencia` vazio ou fora da forma
        do portal; antes do pedido. Subclasse de `ValueError`.
  * **InteiroTeorIndisponivelError** – O portal lista o documento, mas não
        tem o texto dele, como nos acórdãos do TRF4 dos anos 1990; nada
        é gravado.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O portal respondeu com outra página, como a
        de erro, que ele dá ao id que não conhece e, no TRF4, quando não
        alcança o sistema da seção judiciária da turma recursal. A
        mensagem traz o texto da página.
* **Retorna:**
  Caminho do HTML gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf4 = jus.scraper("trf4")
>>> df = trf4.cjsg("dano moral", paginas=1, data_julgamento_inicio="01/12/2026")
>>> caminho = trf4.baixar_acordao(df["id_jurisprudencia"].iloc[0])
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o inteiro teor de cada linha da busca, em HTML; ver [`baixar_acordao()`](#juscraper.courts.trf4.client.TRF4Scraper.baixar_acordao).

Um pedido por linha, na ordem da tabela. A linha cujo arquivo já está
em `diretorio` não faz pedido, e a falha de uma linha não interrompe
o lote.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída da busca, ou tabela com a coluna `id_jurisprudencia`.
    Ao ler a tabela de um CSV, use
    `dtype={"id_jurisprudencia": str}`: como número, o id perde
    dígitos.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.trf4.client.TRF4Scraper.download_path).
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
    portal não tem o texto do documento), `resposta_inesperada`
    ou um motivo de rede de
    `MOTIVOS_FALHA`, num
    `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` ou
    `erro_de_gravacao` encerra o lote, e as linhas seguintes saem
    com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf4 = jus.scraper("trf4")
>>> df = trf4.cjsg("dano moral", paginas=1, data_julgamento_inicio="01/12/2026")
>>> df = trf4.baixar_acordaos(df.head(3), diretorio="trf4", retomada="trf4_acordaos")
```

#### cjpg_parse(resultados_brutos)

Lê as páginas de [`cjpg_download()`](#juscraper.courts.trf4.client.TRF4Scraper.cjpg_download).

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`cjpg_download()`](#juscraper.courts.trf4.client.TRF4Scraper.cjpg_download), ou a pasta de `retomada`.
* **Retorna:**
  O DataFrame de [`cjpg()`](#juscraper.courts.trf4.client.TRF4Scraper.cjpg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.trf4.client.TRF4Scraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.trf4.client.TRF4Scraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.trf4.client.TRF4Scraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.trf4.client.TRF4Scraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.trf4.client.TRF4Scraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.trf4.client.TRF4Scraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cpopg(id_cnj)

Consulta processual de primeiro grau: não implementada, porque o portal exige captcha.

* **Levanta:**
  [**NotImplementedError**](https://docs.python.org/3/builtins/exceptions.html#NotImplementedError) – Sempre, com o motivo e o endereço do diagnóstico.
* **Parâmetros:**
  **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
* **Tipo de retorno:**
  [*NoReturn*](https://docs.python.org/3/library/typing.html#typing.NoReturn)

#### cposg(id_cnj)

Consulta processual de segundo grau: não implementada, porque o portal exige captcha.

* **Levanta:**
  [**NotImplementedError**](https://docs.python.org/3/builtins/exceptions.html#NotImplementedError) – Sempre, com o motivo e o endereço do diagnóstico.
* **Parâmetros:**
  **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
* **Tipo de retorno:**
  [*NoReturn*](https://docs.python.org/3/library/typing.html#typing.NoReturn)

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

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca as sentenças das varas federais que o TRF4 pôs na pesquisa de jurisprudência.

São poucas, e não uma amostra do primeiro grau: 279 em 26/12/2026, de 23
varas e núcleos do RS, de SC e do PR, 266 delas julgadas em 2026. A busca
inteira cabe num pedido.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre, procurado no texto da sentença, com
    as regras de [`cjsg()`](#juscraper.courts.trf4.client.TRF4Scraper.cjsg). Pode ficar vazio.
  * **paginas** – Páginas 1-based, de 500 sentenças; `None` baixa todas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjpgtrf4) de `InputCJPGTRF4`.
    O nome de uma turma passa em `orgao_julgador`, mas não acha nada.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Classe, magistrado ou vara fora da lista do formulário,
        com os mais parecidos, antes da busca.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Página sem “N documentos encontrados”.
        Subclasse de `ValueError`.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – A coleta para depois de alguma página baixada;
        `resultado` traz as que vieram.
* **Retorna:**
  Uma linha por sentença. `relator` traz o magistrado,
  : `orgao_julgador`, a vara, e `inteiro_teor`, a sentença
    inteira. `assunto` sai vazia, porque o portal não o mostra. O
    HTML da sentença vem por [`baixar_acordaos()`](#juscraper.courts.trf4.client.TRF4Scraper.baixar_acordaos), com
    `id_jurisprudencia`.

### Exemplo

```pycon
>>> import juscraper as jus
>>> trf4 = jus.scraper("trf4")
>>> df = trf4.cjpg("aposentadoria")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.trf4.schemas.InputCJSGTRF4

Base: `InputCJSGEprocTRF`

Filtros de `TRF4Scraper.cjsg()`.

#### *field* tipo_documento *: NomeOuLista* *= None*

Tipos de documento, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): Acórdão, Decisão monocrática, Despacho/Decisão da Vice-Presidência. Sem valor, todos.

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.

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

#### *field* processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número do processo, com ou sem a máscara.

#### *field* classe *: NomeOuLista* *= None*

Classe, ou lista delas, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), conferido na lista do formulário. O portal repete nomes que só diferem na caixa ou no acento: escrito exatamente como um deles, vai só ele; de outro jeito, vão todos.

#### *field* relator *: NomeOuLista* *= None*

Relator (no primeiro grau, o magistrado), ou lista deles, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), conferido na lista do formulário.

#### *field* orgao_julgador *: NomeOuLista* *= None*

Órgão julgador, ou lista deles, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), conferido na lista do formulário.

#### *field* buscar_em *: NoneUsaOPadrao[Literal['inteiro_teor', 'ementa', 'caput']]* *= 'inteiro_teor'*

`inteiro_teor` inclui a ementa; `caput` é só o começo da ementa, com as palavras-chave. Fora do inteiro teor, faltam os documentos que o portal mostra sem ementa: quase todas as monocráticas e as decisões da Vice-Presidência e, no TRF4, quase todos os acórdãos das turmas recursais. `None` usa o padrão.

#### *field* so_precedentes_relevantes *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Só os documentos que o tribunal marcou como precedente relevante.

#### *field* agrupar_resultados *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Junta os documentos que o portal considera repetidos, e mostra um de cada grupo. No site, a opção vem marcada, e a contagem do navegador sai menor que a daqui. A busca agrupada não se divide por data.

### *pydantic model* juscraper.courts.trf4.schemas.InputCJPGTRF4

Base: `InputEprocTRFBase`

Filtros de `TRF4Scraper.cjpg()`.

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

#### *field* processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número do processo, com ou sem a máscara.

#### *field* classe *: NomeOuLista* *= None*

Classe, ou lista delas, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), conferido na lista do formulário. O portal repete nomes que só diferem na caixa ou no acento: escrito exatamente como um deles, vai só ele; de outro jeito, vão todos.

#### *field* relator *: NomeOuLista* *= None*

Relator (no primeiro grau, o magistrado), ou lista deles, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), conferido na lista do formulário.

#### *field* orgao_julgador *: NomeOuLista* *= None*

Órgão julgador, ou lista deles, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), conferido na lista do formulário.

### *pydantic model* juscraper.courts._eproc.trf_schemas.InputBaixarAcordaosEprocTRF

Base: `InputBaixarDoCjsgBase`

Filtros de `EprocTRFMixin.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*
