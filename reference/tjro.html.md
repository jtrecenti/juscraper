# TJRO: `TJROScraper`

Referência completa do raspador do TJRO. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJRO](../tribunais/tjro.html.md).

### *class* juscraper.courts.tjro.client.TJROScraper

Base: `ConstrutorMixin`, `CjsgComCatalogos`[[`InputCJSGTJRO`](#juscraper.courts.tjro.schemas.InputCJSGTJRO)], `CjsgScraper`[[`InputCJSGTJRO`](#juscraper.courts.tjro.schemas.InputCJSGTJRO)]

Raspador do Tribunal de Justiça de Rondônia (TJRO).

Usa o backend do JURIS, sobre Elasticsearch, em `juris-back.tjro.jus.br`.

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

apelido de [`InputCJSGTJRO`](#juscraper.courts.tjro.schemas.InputCJSGTJRO)

#### cjsg(pesquisa=None, paginas=None, \*\*kwargs)

Busca ementas e acórdãos no TJRO; decisões monocráticas, sentenças e votos, só com `tipo`.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca livre. Palavras soltas trazem as decisões
    com qualquer uma delas; para exigir todas, ligue-as com `AND`
    (`"dano AND moral"`); aspas buscam a frase exata, como
    `termo_exato`. `E` não liga as palavras.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas 1-based, de 100 decisões; `None` baixa todas. O
    portal entrega só os 10.000 primeiros resultados.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcjsgtjro) de `InputCJSGTJRO`.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Com `paginas=None` e `auto_chunk`, a busca com mais de 10.000
resultados é dividida por data de julgamento, a partir de 01/01/1990 sem
data inicial, com `UserWarning` na primeira divisão; a ordem por
relevância vale dentro de cada janela, e a soma pode diferir do total
inicial, porque o portal segue indexando. O dia que sozinho passa do
teto vem até o teto, também com aviso. Com `auto_chunk=False`, `None`
baixa as 100 primeiras páginas, com aviso.

`relator`, `classe` e os dois filtros de órgão são conferidos nas
listas do formulário, lidas num pedido só, na primeira busca que usa um
deles.

* **Levanta:**
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O firewall serve a “Página Bloqueada” no
        lugar do JSON, sem nova tentativa. Ele também bloqueia por
        alguns minutos o IP que faz muitos pedidos seguidos; a mensagem
        diz o que fazer.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON (corpo vazio ou HTML)
        depois das tentativas do perfil `"cjsg"`, ou JSON que não é objeto.
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página além da 1.000, ou filtro fora da lista do
        formulário, com os mais parecidos, antes da busca.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, também na
        divisão por data; `.resultado` traz o que foi baixado, e a
        mensagem, o intervalo ou as páginas que faltam.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

O filtro `tipo` escolhe os documentos, cada um numa linha. O padrão,
`["EMENTA", "ACÓRDÃO"]`, traz a ementa e o acórdão inteiro de cada
julgamento; `tipo=["EMENTA"]` traz só as ementas. `DECISÃO`
(monocrática), `SENTENÇA` e `VOTO` também trazem o documento
inteiro.

* **Retorna:**
  Uma linha por documento; `id_documento` é a chave dele no portal.
  : A ementa sai em `ementa`, só nas linhas do tipo `EMENTA`;
    o documento inteiro dos outros tipos, do cabeçalho à
    assinatura, sai em `inteiro_teor`, em texto puro.
    Os ids são numerados à parte em cada `sistema_origem`.
    `id_processo` é o mesmo em todos os documentos do processo
    no sistema, e o `id_documento_principal` da ementa e do voto
    é o `id_processo_documento` do acórdão a que eles pertencem:
    `ementas.merge(acordaos, left_on=["sistema_origem",
    "id_documento_principal"], right_on=["sistema_origem",
    "id_processo_documento"])` põe cada ementa ao lado do seu
    acórdão. Os três ids são inteiros, e `id_documento_principal`
    vem vazio (`<NA>`) nos demais tipos.
    O portal indexa algumas decisões duas vezes, com conteúdo igual:
    as linhas só diferem em `id_documento` e
    `id_processo_documento`, e nenhuma é removida.
    `data_publicacao` só vem nos documentos do sistema antigo
    (`sistema_origem` `SDSG_ACORDAO` e `SDSG_DECISAO`): nos do
    PJe, o que inclui toda ementa, o portal não a informa, e ela
    sai vazia (`NaT`).
    A coluna `instancia`, do nome do órgão, diz de quem é a
    decisão: `"segundo_grau"` ou `"turma_recursal"`; sai vazia
    nas de 1º grau, como as sentenças. O filtro `instancia` é
    outra coisa, o `grau_jurisdicao`, que vale 2 também nas
    turmas recursais.
    `tipo_decisao`, tirada de `tipo`, é `"acordao"`,
    `"monocratica"`, `"sentenca"` ou `"decisao_primeiro_grau"`. As
    partes do julgamento, que o portal publica à parte, saem com
    `"ementa"`, `"voto"` ou `"relatorio"`: filtrar por
    `"acordao"` deixa uma linha por acórdão, sem a da ementa.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjro = jus.scraper("tjro")
>>> df = tjro.cjsg("dano moral", paginas=1,
...                data_julgamento_inicio="2024-01-01")
>>> ementas = tjro.cjsg("dano moral", paginas=1, tipo=["EMENTA"])
```

#### \_\_init_\_(`*`, sleep_time=1.0, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira. Default 1.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador, os de
    `perfis_http` (ver `RequestPolicy`),
    por exemplo `{"cjsg": {"timeout": 60, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjro.client.TJROScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjro.client.TJROScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjro.client.TJROScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjro.client.TJROScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjro.client.TJROScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjro.client.TJROScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjro.schemas.InputCJSGTJRO

Base: `SearchBase`, `DataJulgamentoMixin`, `AutoChunkMixin`, `RetomadaMixin`

Filtros de `TJROScraper.cjsg()`.

#### *field* tipo *: NomeOuLista* *[Optional]*

Tipos de documento, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao): `EMENTA`, `ACÓRDÃO`, `DECISÃO`, `SENTENÇA` e `VOTO`; sem valor, `["EMENTA", "ACÓRDÃO"]`. Os tipos que não são `EMENTA` trazem o documento inteiro, na coluna `inteiro_teor`; só as ementas, `["EMENTA"]`.

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ, com ou sem a máscara.

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome inteiro, como na coluna `relator` (`ROBERTO GIL DE OLIVEIRA`), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* orgao_julgador *: [int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como na coluna `orgao_julgador` (`1ª Turma Recursal - Gabinete 02`), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), ou ID do órgão julgador, também conferido.

#### *field* orgao_julgador_colegiado *: [int](https://docs.python.org/3/builtins/functions.html#int) | [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como na coluna `orgao_julgador_colegiado` (`1ª Câmara Cível`), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), ou ID do órgão colegiado. O portal não publica a lista dos IDs: o que não existe devolve zero resultados, sem erro.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome inteiro, como na coluna `classe`, como `APELAÇÃO CÍVEL`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal traz as 300 classes de mais documentos: a que está fora dela vai como veio, com aviso se a busca não trouxer nada.

#### *field* instancia *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list) | [None](https://docs.python.org/3/builtins/constants.html#None), SemItemVazio]* *= None*

Como `[2]` ou `[1, 2]`. Com o `tipo` padrão, só de 2º grau, `[1]` devolve zero resultados sem `SENTENÇA`.

#### *field* termo_exato *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Põe `pesquisa` entre aspas; termo que já traz aspas vai como veio.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*
