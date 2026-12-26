# STM: `STMScraper`

Referência completa do raspador do STM. Para uma visão geral, com exemplos e imagens do site, veja a [página do STM](../tribunais/stm.html.md).

### *class* juscraper.courts.stm.client.STMScraper

Base: `PastaDeDownloadMixin`, `CjsgComCatalogos`[[`InputCJSGSTM`](#juscraper.courts.stm.schemas.InputCJSGSTM)]

Raspador do Superior Tribunal Militar.

Usa a Consulta Judicial Unificada da Justiça Militar da União
(`jurisprudencia.stm.jus.br`): a aba de jurisprudência, que reúne os
acórdãos do STM ([`cjsg()`](#juscraper.courts.stm.client.STMScraper.cjsg)), com os modais ([`baixar_modais()`](#juscraper.courts.stm.client.STMScraper.baixar_modais)) e o
PDF do inteiro teor de cada acórdão ([`baixar_inteiro_teor()`](#juscraper.courts.stm.client.STMScraper.baixar_inteiro_teor) e
[`baixar_inteiros_teores()`](#juscraper.courts.stm.client.STMScraper.baixar_inteiros_teores)), e a aba de processos, que cobre também as
Auditorias das Circunscrições Judiciárias Militares
([`listar_processos()`](#juscraper.courts.stm.client.STMScraper.listar_processos)), com as movimentações dos processos em papel
([`movimentacoes()`](#juscraper.courts.stm.client.STMScraper.movimentacoes)). As sessões de julgamento e as pautas
([`listar_sessoes()`](#juscraper.courts.stm.client.STMScraper.listar_sessoes) e [`pautas()`](#juscraper.courts.stm.client.STMScraper.pautas)) vêm do eproc de 2º grau, que
não fica atrás do WAF.

O portal fica atrás de um WAF que recusa pedidos conforme o IP de origem
(em 16/11/2026, recusou todos os de um IP de datacenter fora do Brasil);
nesse caso a busca levanta
[`BotChallengeBlockedError`](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError).

* **Parâmetros:**
  * **sleep_time** – Segundos entre duas páginas de resultados e entre dois
    pedidos de inteiro teor (default 1).
  * **download_path** – Pasta de downloads. `None` usa um diretório temporário.
  * **politica** – Ajustes dos perfis HTTP `cjsg`, `modais`, `processos`, `movimentacoes`,
    `inteiro_teor` e `sessoes`, por campo de
    `RequestPolicy`.

#### INPUT_CJSG

apelido de [`InputCJSGSTM`](#juscraper.courts.stm.schemas.InputCJSGSTM)

#### \_\_init_\_(`*`, sleep_time=1.0, download_path=None, politica=None)

Cria o raspador; os argumentos estão na docstring da classe.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float))
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*)
* **Tipo de retorno:**
  None

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca jurisprudência do STM.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca, com os operadores do portal: `E`
    (padrão entre palavras), `OU`, `NÃO`, aspas para expressão
    exata e os curingas `*` e `?`.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based, de 200 documentos; `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgstm) de `InputCJSGSTM`.
    Os de “Filtrar por” (`classe`, `relator`, `relator_acordao`,
    `revisor` e `assunto`) são conferidos no menu do portal antes
    da busca, o que custa um pedido por raspador.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Com filtro de data, a busca vai pela pesquisa avançada, a única que
filtra por intervalo: ela procura `pesquisa` como expressão exata no
campo de `buscar_em`, sem operadores nem curingas, e aceita
`pesquisa=""`. O termo com mais de uma palavra ou com curinga fora de
aspas emite `UserWarning`, e o lado que falta do intervalo vira
01/01/1990 ou hoje, também com aviso.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Filtro que não está no menu do portal, com os nomes mais
        parecidos; data inválida ou início depois do fim; com filtro de data,
        `pesquisa` com aspas no meio ou barra invertida; em
        `buscar_em="numero"`, algo além do número; página sem o
        contador nem o aviso de busca vazia, ou vazia dentro do total
        ([`PaginaInesperadaError`](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError)).
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O WAF do portal recusou a requisição.
* **Retorna:**
  Uma linha por documento, do julgamento mais recente ao mais antigo.
  : `processo`, `classe`, `relator` e `data_julgamento` vêm em
    todo documento; as demais colunas ficam vazias quando o portal não
    as publica. `url_inteiro_teor` vai para [`baixar_inteiro_teor()`](#juscraper.courts.stm.client.STMScraper.baixar_inteiro_teor), e
    `modais` lista os modais do acórdão, que [`baixar_modais()`](#juscraper.courts.stm.client.STMScraper.baixar_modais)
    baixa. Busca sem resultados devolve o DataFrame vazio com as
    mesmas colunas.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stm = jus.scraper("stm")
>>> df = stm.cjsg("deserção", paginas=1)
>>> df = stm.cjsg("deserção", data_julgamento_inicio="01/03/2025", data_julgamento_fim="31/03/2025")
```

#### cjsg_parse(resultados_brutos)

Lê as páginas de [`cjsg_download()`](#juscraper.courts.stm.client.STMScraper.cjsg_download).

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`cjsg_download()`](#juscraper.courts.stm.client.STMScraper.cjsg_download), ou a pasta de `retomada`.
* **Retorna:**
  O DataFrame de [`cjsg()`](#juscraper.courts.stm.client.STMScraper.cjsg).
* **Levanta:**
  [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – Página com a recusa (“Request Rejected”) do WAF.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### baixar_inteiro_teor(url_inteiro_teor, diretorio=None)

Baixa o PDF do inteiro teor de um acórdão do STM, como o tribunal o publica.

Um pedido por acórdão, a `sleep_time` segundos ou mais do anterior. O
PDF que já está no destino volta sem pedido. Os PDFs antigos, de
`www2`, são digitalizações.

* **Parâmetros:**
  * **url_inteiro_teor** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – A coluna `url_inteiro_teor` do [`cjsg()`](#juscraper.courts.stm.client.STMScraper.cjsg): o
    visualizador do eproc, nos acórdãos recentes, ou o PDF em
    `www2.stm.jus.br`, nos antigos.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.stm.client.STMScraper.download_path). O
    PDF vai para `<diretorio>/inteiro_teor/<nome>.pdf`, com o
    `uuid` do eproc ou, em `www2`, ano, classe e arquivo
    (`2015_50_10022722`).
* **Levanta:**
  * **EnderecoInvalidoError** – Endereço fora desses formatos, como a célula
        vazia; antes do pedido. Subclasse de `ValueError`.
  * **InteiroTeorIndisponivelError** – O portal respondeu sem PDF; nada é gravado.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – Erro que não se resolve pedindo de novo, como o 404.
  * [**RetryExhaustedError**](excecoes.html.md#juscraper.core.exceptions.RetryExhaustedError) – Status passageiro (429, 503) depois de todas as
        tentativas; vale pedir mais tarde.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O WAF do portal recusou a requisição.
* **Retorna:**
  Caminho do PDF gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stm = jus.scraper("stm")
>>> df = stm.cjsg("deserção", paginas=1)
>>> caminho = stm.baixar_inteiro_teor(df["url_inteiro_teor"].dropna().iloc[0])
```

#### baixar_inteiros_teores(cjsg, diretorio=None, `*`, retomada=None)

Baixa o PDF do inteiro teor de cada linha do cjsg; ver [`baixar_inteiro_teor()`](#juscraper.courts.stm.client.STMScraper.baixar_inteiro_teor).

Um pedido por linha, na ordem da tabela; a linha cujo PDF já está em
`diretorio` não faz pedido, e a falha de uma linha não interrompe o lote.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.stm.client.STMScraper.cjsg), ou tabela com a coluna `url_inteiro_teor`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.stm.client.STMScraper.download_path).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: cada linha vai para ela assim
    que baixada, e repetir a chamada pede só as que faltam, que
    falharam por motivo passageiro ou cujo PDF não está mais no
    caminho gravado.
* **Levanta:**
  * **pydantic.ValidationError** – `cjsg` que não é `DataFrame`, ou
        `diretorio` ou `retomada` de tipo errado; nada é pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra tabela.
* **Retorna:**
  As linhas da entrada com `caminho_inteiro_teor` (`None` na
  : falha) e `motivo_falha`: `entrada_invalida`, `nao_pdf` ou um
    motivo de rede de `MOTIVOS_FALHA`,
    num `UserWarning` ao fim. O primeiro `bloqueio_anti_bot` ou
    `erro_de_gravacao` encerra o lote, e as linhas seguintes saem
    com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stm = jus.scraper("stm")
>>> df = stm.cjsg("deserção", paginas=1)
>>> df = stm.baixar_inteiros_teores(df, diretorio="stm", retomada="stm_inteiro_teor")
```

#### baixar_modais(acordaos, tipos=None, retomada=None)

Baixa os modais de cada acórdão: referência legislativa, notas e indexação (tesauro).

Um pedido por modal, com `sleep_time` entre eles. Com o DataFrame do
[`cjsg()`](#juscraper.courts.stm.client.STMScraper.cjsg), só os modais da coluna `modais`; com ids, todos os
`tipos`, e os que o acórdão não tem saem `nao_encontrado`. A
resposta sem texto é pedida de novo numa segunda rodada; o modal que
continua só com espaços ou tags sai com `vazio=True`, num aviso à
parte, e o que continua sem corpo, `nao_encontrado`. O bloqueio
do WAF encerra o lote, e os modais seguintes saem `bloqueio_anti_bot`.

* **Parâmetros:**
  * **acordaos** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – O DataFrame do [`cjsg()`](#juscraper.courts.stm.client.STMScraper.cjsg), uma lista de `id_documento`
    ou um só. O id fora da forma do portal (32 dígitos
    hexadecimais) sai `entrada_invalida`, sem pedido.
  * **tipos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'referencia_legislativa'* *,*  *'notas'* *,*  *'thesaurus'* *]* *]*  *|* *None*) – Modais pedidos, entre `"referencia_legislativa"`,
    `"notas"` e `"thesaurus"`; `None` pede os três.
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável: repetir a chamada com a mesma
    entrada pede só os modais que faltam ou que falharam por motivo
    passageiro.
* **Levanta:**
  * **ValidationError** – DataFrame sem `id_documento`, `acordaos` que não
        é DataFrame, id nem coleção, ou `tipos` vazio ou desconhecido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` de outra coleta.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, bloqueio do WAF; repetir a
        chamada pede os modais que faltam.
* **Retorna:**
  Uma linha por acórdão e modal (`tipo`), na ordem da entrada, com
  : `id_documento` como veio, `texto` (sem HTML, um item por linha),
    `html` (o fragmento bruto), `vazio` (`None` na falha) e
    `motivo_falha`: `nao_encontrado`, `entrada_invalida`,
    `resposta_inesperada`, `bloqueio_anti_bot` ou um motivo de rede
    de `MOTIVOS_FALHA`. As falhas saem
    num `UserWarning` ao fim.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stm = jus.scraper("stm")
>>> acordaos = stm.cjsg("deserção", paginas=1)
>>> modais = stm.baixar_modais(acordaos, tipos=["referencia_legislativa"])
```

#### listar_processos(pesquisa=None, paginas=None, \*\*kwargs)

Lista processos do STM e das Auditorias da Justiça Militar da União, na aba “Processos” do portal.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Número do processo, completo ou parcial. Vazio lista o que
    os filtros selecionam; sem filtro, o portal inteiro (159.701
    processos em 05/12/2026).
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based, de 200 processos; `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistarprocessosstm) de `InputListarProcessosSTM`.
    São os de “Filtrar por”, conferidos no menu do portal antes da
    busca, o que custa um pedido por raspador.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Filtro que não está no menu do portal, com os nomes mais
        parecidos; página sem o contador nem o aviso de busca vazia, vazia
        dentro do total, incompleta ou repetida
        ([`PaginaInesperadaError`](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError)).
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O WAF do portal recusou a requisição.
* **Retorna:**
  Uma linha por processo, da autuação mais recente à mais antiga, com a
  : capa, `assunto`, `partes`, `representantes` e
    `feitos_relacionados` em listas, e o rótulo novo da capa em
    `outros_campos`. `processo`, `classe`, `orgao`, `meio` e
    `situacao` vêm em todo processo; o resto da capa, só quando o
    portal o publica (`relator` e `revisor` nos do STM, `juiz` e
    `conselho` nos das Auditorias, `data_autuacao` (`date`) e
    `data_hora_autuacao` (`datetime`) nos eletrônicos e em parte
    dos em papel). `id_processo` (processos em papel) vai para
    [`movimentacoes()`](#juscraper.courts.stm.client.STMScraper.movimentacoes). O mesmo número aparece em classes e
    órgãos diferentes: a chave é `processo`, `classe` e `orgao`. Busca
    sem resultados devolve o DataFrame vazio com as mesmas colunas.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stm = jus.scraper("stm")
>>> df = stm.listar_processos("0000002-80.2014.7.10.0010")
>>> df = stm.listar_processos(orgao="AUDITORIA DA 10ª CJM", meio="FÍSICO", retomada="stm_processos")
```

#### listar_processos_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa as páginas da busca de processos, com os argumentos de [`listar_processos()`](#juscraper.courts.stm.client.STMScraper.listar_processos).

* **Retorna:**
  O HTML de cada página, na ordem pedida; com `retomada`, a pasta,
  : que [`listar_processos_parse()`](#juscraper.courts.stm.client.STMScraper.listar_processos_parse) lê.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### listar_processos_parse(resultados_brutos)

Lê as páginas de [`listar_processos_download()`](#juscraper.courts.stm.client.STMScraper.listar_processos_download).

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`listar_processos_download()`](#juscraper.courts.stm.client.STMScraper.listar_processos_download), ou a
  pasta de `retomada`.
* **Retorna:**
  O DataFrame de [`listar_processos()`](#juscraper.courts.stm.client.STMScraper.listar_processos).
* **Levanta:**
  [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – Página com a recusa do WAF.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### movimentacoes(id_processo, \*\*kwargs)

Movimentações dos processos em papel do STM e das Auditorias, uma consulta por processo.

O portal responde vazio ao processo sem movimentação e à falha
passageira. Por isso o lote dá uma segunda rodada, depois de uma pausa,
com o que veio vazio ou falhou por motivo passageiro; o que continua
vazio vai para um aviso à parte. O bloqueio do WAF encerra o lote, e os
processos seguintes saem `bloqueio_anti_bot`.

* **Parâmetros:**
  * **id_processo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None* *]*) – Um id ou uma coleção deles, como a coluna
    `id_processo` de [`listar_processos()`](#juscraper.courts.stm.client.STMScraper.listar_processos); os eletrônicos não
    o têm. O id fora da forma do portal (32 dígitos hexadecimais)
    sai `entrada_invalida`, sem pedido.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputmovimentacoesstm) de `InputMovimentacoesSTM`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Argumento desconhecido, ou `id_processo` que não é id
        nem coleção (a tabela inteira, um dicionário, bytes).
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Com `retomada`, bloqueio do WAF; repetir a
        chamada pede os processos que faltam.
* **Retorna:**
  Uma linha por movimentação; `ordem` 1 é a mais recente,
  : `complemento` traz as quebras de linha do portal, e
    `url_documento`, o PDF anexado à movimentação, quando há. O
    processo sem movimentação sai numa linha com `vazio=True`, e o
    que falhou, com `motivo_falha`, num `UserWarning` ao fim; nessas
    linhas, `ordem`, `data` e `data_hora` saem nulos. `data`
    sai em `date`, e `data_hora`, em `datetime`, com a hora.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stm = jus.scraper("stm")
>>> processos = stm.listar_processos(orgao="AUDITORIA DA 10ª CJM", meio="FÍSICO")
>>> movs = stm.movimentacoes(processos["id_processo"], retomada="stm_movs")
```

#### movimentacoes_download(id_processo, \*\*kwargs)

Baixa o modal de movimentações de cada processo, com os argumentos de [`movimentacoes()`](#juscraper.courts.stm.client.STMScraper.movimentacoes).

* **Retorna:**
  Uma consulta por id, na ordem, com o fragmento ou o motivo da falha;
  : com `retomada`, a pasta, que [`movimentacoes_parse()`](#juscraper.courts.stm.client.STMScraper.movimentacoes_parse) lê.
* **Parâmetros:**
  * **id_processo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None* *]*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[*ConsultaDeMovimentacoes*] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### movimentacoes_parse(resultados_brutos)

Lê o que [`movimentacoes_download()`](#juscraper.courts.stm.client.STMScraper.movimentacoes_download) baixou.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[**ConsultaDeMovimentacoes* *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`movimentacoes_download()`](#juscraper.courts.stm.client.STMScraper.movimentacoes_download), ou a
  pasta de `retomada`.
* **Retorna:**
  O DataFrame de [`movimentacoes()`](#juscraper.courts.stm.client.STMScraper.movimentacoes).
* **Levanta:**
  [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Fragmento fora da forma das movimentações.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### listar_sessoes(paginas=None, \*\*kwargs)

Sessões de julgamento do STM no eproc de 2º grau, da mais antiga para a mais recente.

A consulta começa em agosto de 2022 (a migração do STM para o eproc) e
traz também as sessões marcadas. Os processos de cada sessão vêm de
[`pautas()`](#juscraper.courts.stm.client.STMScraper.pautas).

* **Parâmetros:**
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based, de 1.000 sessões; `None` baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputlistarsessoesstm) de `InputListarSessoesSTM`.
    As datas recortam a data da sessão, e o lado que falta fica aberto
    (sem data, todas as sessões).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Data inválida ou início depois do fim; resposta que não é
        a lista do eproc, ou página vazia dentro do total ou repetida
        ([`PaginaInesperadaError`](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError)).
* **Retorna:**
  Uma linha por sessão; `id_sessao` vai para [`pautas()`](#juscraper.courts.stm.client.STMScraper.pautas),
  : `hora_inicio` é nula na sessão que não começou, `url_pauta` e
    `url_ata` são os relatórios do eproc, nulos quando ele não os
    publica, e as chaves do eproc sem coluna própria vão para
    `outros_campos`. Busca sem resultados devolve o DataFrame vazio com as mesmas colunas.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stm = jus.scraper("stm")
>>> sessoes = stm.listar_sessoes(data_julgamento_inicio="01/01/2025", data_julgamento_fim="31/12/2025")
```

#### listar_sessoes_download(paginas=None, \*\*kwargs)

Baixa as páginas da lista de sessões, com os argumentos de [`listar_sessoes()`](#juscraper.courts.stm.client.STMScraper.listar_sessoes).

* **Retorna:**
  O JSON de cada página, na ordem pedida; com `retomada`, a pasta,
  : que [`listar_sessoes_parse()`](#juscraper.courts.stm.client.STMScraper.listar_sessoes_parse) lê.
* **Parâmetros:**
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [*Any*](https://docs.python.org/3/library/typing.html#typing.Any)]] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### listar_sessoes_parse(resultados_brutos)

Lê as páginas de [`listar_sessoes_download()`](#juscraper.courts.stm.client.STMScraper.listar_sessoes_download).

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*dict*](https://docs.python.org/3/builtins/stdtypes.html#dict) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`listar_sessoes_download()`](#juscraper.courts.stm.client.STMScraper.listar_sessoes_download), ou a
  pasta de `retomada`.
* **Retorna:**
  O DataFrame de [`listar_sessoes()`](#juscraper.courts.stm.client.STMScraper.listar_sessoes).
* **Levanta:**
  [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Página que não é a lista do eproc.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### pautas(id_sessao, \*\*kwargs)

Processos pautados nas sessões de julgamento do STM, no eproc de 2º grau.

Pede a pauta de cada sessão e confere que veio o total que o eproc
anuncia, sem repetição. A sessão sem processo pautado é pedida de novo
numa segunda rodada; continuando assim, não sai linha, e ela vai para um
aviso à parte (o eproc responde igual ao id que não conhece).

* **Parâmetros:**
  * **id_sessao** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None* *]*) – Um id ou uma coleção deles, como a coluna `id_sessao`
    de [`listar_sessoes()`](#juscraper.courts.stm.client.STMScraper.listar_sessoes). O id fora da forma do eproc (30
    dígitos) sai `entrada_invalida`, sem pedido.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputpautasstm) de `InputPautasSTM`.
* **Levanta:**
  [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Argumento desconhecido, ou `id_sessao` que não é id nem
      coleção (a tabela inteira, um dicionário, bytes).
* **Retorna:**
  Uma linha por processo pautado, na ordem da pauta (`ordem` é a
  : posição); `processo` sai no formato CNJ com máscara, e `sigilo`
    é o nível de sigilo no eproc (0 sem sigilo). A sessão cuja consulta
    falhou sai numa linha com `motivo_falha` e os demais campos nulos,
    num `UserWarning`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> stm = jus.scraper("stm")
>>> sessoes = stm.listar_sessoes(data_julgamento_inicio="01/03/2025", data_julgamento_fim="31/03/2025")
>>> pautas = stm.pautas(sessoes["id_sessao"], retomada="stm_pautas")
```

#### pautas_download(id_sessao, \*\*kwargs)

Baixa a pauta de cada sessão, com os argumentos de [`pautas()`](#juscraper.courts.stm.client.STMScraper.pautas).

* **Retorna:**
  Uma consulta por id, na ordem, com as páginas da pauta ou o motivo da
  : falha; com `retomada`, a pasta, que [`pautas_parse()`](#juscraper.courts.stm.client.STMScraper.pautas_parse) lê.
* **Parâmetros:**
  * **id_sessao** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None* *]*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list)[*ConsultaDePauta*] | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### pautas_parse(resultados_brutos)

Lê o que [`pautas_download()`](#juscraper.courts.stm.client.STMScraper.pautas_download) baixou.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[**ConsultaDePauta* *]*  *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`pautas_download()`](#juscraper.courts.stm.client.STMScraper.pautas_download), ou a pasta de `retomada`.
* **Retorna:**
  O DataFrame de [`pautas()`](#juscraper.courts.stm.client.STMScraper.pautas).
* **Levanta:**
  [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Página que não é a lista do eproc.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.stm.client.STMScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.stm.client.STMScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.stm.client.STMScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### *property* download_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

Diretório de download; sem caminho informado, um temporário criado na primeira leitura.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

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

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.stm.schemas.InputCJSGSTM

Base: `SearchBase`, `DataJulgamentoMixin`, `DataPublicacaoMixin`, `RetomadaMixin`

Filtros de `STMScraper.cjsg()`.

#### *field* buscar_em *: Literal['ementa', 'inteiro_teor', 'numero']* *= 'ementa'*

`inteiro_teor` inclui a ementa; `numero` busca o número do processo, completo ou parcial.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Como `APELAÇÃO`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Como `CARLOS VUYK DE AQUINO`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* relator_acordao *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Como `relator`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* revisor *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Como `relator`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* assunto *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Como `PECULATO`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* data_publicacao_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

#### *field* data_publicacao_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

* **Constraints:**
  - **func** = <function \_ja_convertida at 0x7fea7f23d4e0>
  - **json_schema_input_type** = str | datetime.date | None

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

### *pydantic model* juscraper.courts.stm.schemas.InputBaixarInteirosTeoresSTM

Base: `InputBaixarDoCjsgBase`

Filtros de `STMScraper.baixar_inteiros_teores()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*

### *pydantic model* juscraper.courts.stm.schemas.InputBaixarModaisSTM

Base: `RetomadaMixin`

Filtros de `STMScraper.baixar_modais()`.

#### *field* acordaos *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[AcordaoComModais], IdsDoLote([str](https://docs.python.org/3/builtins/stdtypes.html#str), recusa=[None](https://docs.python.org/3/builtins/constants.html#None), item=\_acordao, tabela=\_acordaos_da_tabela)]* *[Required]*

* **Constraints:**
  - **tipo_do_item** = <class ‘str’>
  - **id_solto** = True
  - **item** = <function \_acordao at 0x7fea7e462de0>
  - **tabela** = <function \_acordaos_da_tabela at 0x7fea7e462e80>

#### *field* tipos *: [list](https://docs.python.org/3/builtins/stdtypes.html#list)[TipoModal] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

### *pydantic model* juscraper.courts.stm.schemas.InputListarProcessosSTM

Base: `SearchBase`, `RetomadaMixin`

Filtros de `STMScraper.listar_processos()`.

#### *field* meio *: Literal['ELETRÔNICO', 'FÍSICO'] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjm *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome inteiro, como `4ª CIRCUNSCRIÇÃO JUDICIÁRIA MILITAR - MG`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* orgao *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Como `AUDITORIA DA 10ª CJM`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), sem o \`\` - UF\`\` que a coluna `orgao` traz nas Auditorias.

#### *field* conselho *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Como `CONSELHO PERMANENTE DE JUSTIÇA - EXÉRCITO`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Como `DESERÇÃO DE PRAÇA`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* assunto *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Um assunto do processo, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* situacao *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Como `ARQUIVADO`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.courts.stm.schemas.InputMovimentacoesSTM

Base: `RetomadaMixin`

Filtros de `STMScraper.movimentacoes()`.

#### *field* id_processo *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], \_ids_do_portal('id_processo', 'listar_processos'), ImpressaoNaIdentidade()]* *[Required]*

* **Constraints:**
  - **tipo_do_item** = str | None
  - **recusa** = Recusa(texto=’id_processo deve ser um id ou uma coleção de ids (a coluna id_processo de listar_processos)’, coluna=’id_processo’, dica=None)
  - **id_solto** = True
  - **item** = <function \_celula at 0x7fea7e462980>

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

### *pydantic model* juscraper.courts.stm.schemas.InputListarSessoesSTM

Base: `PaginasMixin`, `DataJulgamentoMixin`, `RetomadaMixin`

Filtros de `STMScraper.listar_sessoes()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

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

### *pydantic model* juscraper.courts.stm.schemas.InputPautasSTM

Base: `RetomadaMixin`

Filtros de `STMScraper.pautas()`.

#### *field* id_sessao *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], \_ids_do_portal('id_sessao', 'listar_sessoes'), ImpressaoNaIdentidade()]* *[Required]*

* **Constraints:**
  - **tipo_do_item** = str | None
  - **recusa** = Recusa(texto=’id_sessao deve ser um id ou uma coleção de ids (a coluna id_sessao de listar_sessoes)’, coluna=’id_sessao’, dica=None)
  - **id_solto** = True
  - **item** = <function \_celula at 0x7fea7e462980>

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
