# TJBA: `TJBAScraper`

Referência completa do raspador do TJBA. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJBA](../tribunais/tjba.html.md).

### *class* juscraper.courts.tjba.client.TJBAScraper

Base: `ConstrutorComPastaMixin`, `CjsgComCatalogos`, `CjsgScraper`

Raspador do Tribunal de Justiça do Estado da Bahia.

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

apelido de [`InputCJSGTJBA`](#juscraper.courts.tjba.schemas.InputCJSGTJBA)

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

Baixa os resultados brutos da pesquisa de jurisprudência.

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg_parse) aceita os dois formatos.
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

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg_download) em tabela e avisa da decisão que veio repetida.

A tabela fica como o portal entregou; a repetição sai num
`DecisoesRepetidasWarning`,
que conta à parte a cópia da mesma página, que o portal guarda em
dobro, e a repetida em outra página, que pode ter tomado o lugar de
outra decisão: a ordem do portal entre as da mesma data de publicação
muda de um pedido para outro (`docs/condutas-dos-sistemas.md`).
A coleta completa de [`cjsg_download()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg_download) (`paginas=None`) já a evita (ver [`cjsg()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg)).
Só as linhas com `hash` entram na conta: sem ele, a coleta completa olha também o relator, a classe
e o tipo, que não estão nas colunas do aviso.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão entregue, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cpopg(id_cnj)

Consulta processual de primeiro grau: não implementada para o TJBA, porque o portal exige captcha.

A consulta pública do PJe de 1º grau (pje1g-consulta.tjba.jus.br) exige um
Tencent Captcha de arrastar, validado no servidor, que pede uma pessoa
(revalidado em 10/12/2026, issue #370).

* **Levanta:**
  [**NotImplementedError**](https://docs.python.org/3/builtins/exceptions.html#NotImplementedError) – Sempre; a mensagem explica o captcha.
* **Parâmetros:**
  **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*)
* **Tipo de retorno:**
  [*NoReturn*](https://docs.python.org/3/library/typing.html#typing.NoReturn)

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos no TJBA; as monocráticas do PJe, com termo de busca, só com `tipo_acordaos=False`.

Vêm as decisões do 2º grau e das turmas recursais. Na busca com termo, o
portal deixa de fora as monocráticas do PJe, o sistema atual, mesmo com os
dois tipos ligados: um
[`MonocraticasDeForaWarning`](excecoes.html.md#juscraper.common.exceptions.MonocraticasDeForaWarning) avisa. Sem
termo, elas vêm.

O portal desempata de um jeito diferente a cada pedido as decisões da
mesma data de publicação, e a paginação repete umas e perde outras com o
total certo. Também guarda em dobro muitas decisões do SAJ e do Projudi,
publicadas de 2015 a 2023, e conta as cópias no total.
Com `paginas=None`, a coleta tira as repetidas e pede as páginas de
cada janela de novo, até 4 vezes, até as decisões distintas e as cópias
da mesma página somarem o total; duas passadas seguidas sem decisão nova
a encerram, com `UserWarning`. Nesses anos, o dia com mais de 250
decisões se parte em páginas, as cópias separadas não se distinguem da
troca de ordem, e cada página é pedida três vezes; `tamanho_pagina`
maior, com um período curto, evita isso. Com
`paginas` explícito, a tabela fica como o portal entrega, e a decisão
repetida sai em `DecisoesRepetidasWarning`.

* **Parâmetros:**
  * **pesquisa** – Termo de busca. Palavras soltas trazem as decisões com
    qualquer uma delas; para exigir todas, ligue-as com `AND`
    (`"dano AND moral"`); aspas buscam a frase exata. `E` não
    liga as palavras: conta como mais uma.
  * **paginas** – Páginas 1-based; `None` baixa todas. O portal entrega só
    os 10.000 primeiros resultados.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjba) de `InputCJSGTJBA`.

Com `paginas=None` e `auto_chunk`, a busca acima do teto é dividida
por data de publicação, da mais recente para a mais antiga, a partir de
01/02/1980 sem data inicial; a soma pode diferir do total inicial,
porque o portal segue indexando. O dia que sozinho passa do teto vem até
10.000 resultados, com `UserWarning`.

`relatores`, `orgaos` e `classe` são conferidos nas listas do
portal, cada uma lida na primeira busca que a usa e guardada na
instância do raspador, sem validade: para a lista nova, crie outro
raspador.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Página além do teto de 10.000 resultados, antes da
        requisição; `relatores`, `orgaos` ou `classe` fora da lista do
        portal, antes da busca; ou erro na resposta da API GraphQL.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON (corpo vazio ou HTML)
        depois das tentativas do perfil `"cjsg"`, ou JSON que não é objeto.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Lista do portal que não vem, lida antes da
        busca com `relatores`, `orgaos` ou `classe`; primeira página sem
        `itemCount`; ou página dentro do total vazia ou com as
        decisões de outra.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, também na
        divisão por data; `.resultado` traz o que foi baixado, e a
        mensagem, o intervalo ou as páginas que faltam.
* **Avisos:**
  * **\`\`MonocraticasDeForaWarning\`\`** – Busca com termo e os dois tipos, que
  * **deixa de fora as monocráticas do PJe, publicadas de 2020 em diante.**
  * **Subclasse de \`\`UserWarning\`\`, em \`\`juscraper.common.exceptions\`\`.**
  * **\`\`UserWarning\`\`** – Na primeira divisão por data, com o total e o número
  * **aproximado de requisições, e, com \`\`auto_chunk=False\`\`, quando a**
  * **coleta para no teto.**
  * **\`\`AcordaosDoSajForaWarning\`\`** – Busca com
  * **\`\`tipo_decisoes_monocraticas=False\`\` que alcança o 2º grau de 2012 a**
  * **junho de 2022** – saem também os acórdãos do SAJ, que o portal rotula de
  * **monocráticas. Subclasse de \`\`UserWarning\`\`, em**
  * **\`\`juscraper.courts.tjba.exceptions\`\`.**
* **Retorna:**
  Uma linha por decisão. `instancia` diz de quem ela é,
  : `"segundo_grau"` (as Câmaras) ou `"turma_recursal"`.
    `tipo_decisao` é `"acordao"` ou `"monocratica"`, e sai
    vazia nas decisões do SAJ, que o portal rotula de monocráticas e
    eram acórdãos em todas as conferidas; `tipo_decisao_portal`
    traz o rótulo dele (`"ACORDAO"` ou `"DECISAO_MONOCRATICA"`).
    `inteiro_teor` traz o texto inteiro, um
    parágrafo por linha, onde a API o entrega: nas decisões do
    Projudi (Turmas Recursais), do SAJ (Câmaras, até 2022) e nas
    monocráticas do PJe. Nos acórdãos do PJe, das Câmaras e das
    Turmas, sai `None`, porque a API só traz o cabeçalho, a ementa
    e o acórdão; o relatório e o voto vêm por [`baixar_acordaos()`](#juscraper.courts.tjba.client.TJBAScraper.baixar_acordaos).
    `ementa` é o campo que a API chama assim: no Projudi e nas
    monocráticas do PJe, a decisão inteira; nos acórdãos do PJe, o
    cabeçalho, a ementa e o acórdão; no SAJ, só a ementa.
    `hash` é o código que [`baixar_acordaos()`](#juscraper.courts.tjba.client.TJBAScraper.baixar_acordaos) recebe, calculado
    do texto; nas monocráticas do PJe, vem vazio.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> df = tjba.cjsg("dano moral", paginas=1,
...                data_publicacao_inicio="2024-01-01")
```

#### baixar_acordao(hash_decisao, diretorio=None)

Baixa o inteiro teor de uma decisão da busca, no formato em que o portal o serve.

É o arquivo do botão “Inteiro Teor”: HTML nos acórdãos do PJe, com o
relatório, o voto, a ementa e o acórdão; HTML, PDF ou DOC nas decisões
do Projudi; PDF nas do SAJ. É gravado como veio. O HTML do Projudi pode
estar em Windows-1252, sem o declarar; o texto sai, por exemplo, com
`juscraper.common.texto.html_para_texto`.

Um pedido por documento, a `sleep_time` segundos ou mais do anterior.
O arquivo que já está no destino volta sem pedido.

* **Parâmetros:**
  * **hash_decisao** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `hash` do [`cjsg()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjba.client.TJBAScraper.download_path). O
    arquivo vai para `<diretorio>/acordaos/<hash>`, com a extensão
    `.html`, `.pdf` ou `.doc`.
* **Levanta:**
  * **EntradaInvalidaError** – `hash_decisao` vazio, como nas monocráticas do PJe,
        ou fora da forma do portal; antes do pedido. Subclasse de
        `ValueError`.
  * **DocumentoNaoEncontradoError** – O portal não tem o documento (HTTP 404).
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – A resposta não é HTML, PDF nem DOC, ou é
        outra página; nada é gravado.
* **Retorna:**
  Caminho do arquivo gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> df = tjba.cjsg("dano moral", paginas=1, turmas_recursais=False)
>>> caminho = tjba.baixar_acordao(df["hash"].iloc[0])
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o inteiro teor de cada linha da busca; ver [`baixar_acordao()`](#juscraper.courts.tjba.client.TJBAScraper.baixar_acordao).

Um pedido por linha, na ordem da tabela, salvo a linha cujo arquivo já
está em `diretorio`, como a que repete um `hash` já baixado. A falha
de uma linha não interrompe o lote. As decisões que já trazem o texto em `inteiro_teor` dispensam
o download; para só as outras, passe
`df[df["inteiro_teor"].isna()]`.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.tjba.client.TJBAScraper.cjsg), ou tabela com a coluna `hash`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjba.client.TJBAScraper.download_path).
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
  : `motivo_falha`: `entrada_invalida` (também nas monocráticas
    do PJe, sem `hash`), `nao_encontrado`,
    `resposta_inesperada` ou um motivo de rede de
    `MOTIVOS_FALHA`, num
    `UserWarning` ao fim. O primeiro `erro_de_gravacao`
    encerra o lote, e as linhas seguintes saem com ele, sem pedido.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> df = tjba.cjsg("dano moral", paginas=1, turmas_recursais=False)
>>> df = tjba.baixar_acordaos(df, diretorio="tjba", retomada="tjba_acordaos")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjba.schemas.InputCJSGTJBA

Base: `SearchBase`, `InstanciasMixin`, `DataPublicacaoMixin`, `AutoChunkMixin`, `CountOnlyMixin`, `RetomadaMixin`

Filtros de `TJBAScraper.cjsg()`.

#### *field* numero_recurso *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número do processo ou do recurso.

#### *field* orgaos *: \_IdOuNome* *= None*

Id do órgão julgador, como na coluna `orgao_julgador_id`, ou nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como na coluna `orgao_julgador`; um ou vários, conferidos na lista do portal antes da busca. O nome que o portal repete no 2º grau e nas turmas recursais leva os dois.

#### *field* relatores *: NomeOuLista* *= None*

Nome do relator, como na coluna `relator`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao) na lista de relatores do portal, conferida antes da busca; vai à busca como a lista o escreve. O id levanta `ValidationError`.

#### *field* classe *: \_IdOuNome* *= None*

Id da classe, como na coluna `classe_id`, ou nome, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao), como na coluna `classe`; uma ou várias, conferidas na lista do portal antes da busca. `Apelação` leva a cível (198) e a criminal (417), que têm o mesmo nome.

#### *field* tipo_acordaos *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` traz só o que o portal rotula de `DECISAO_MONOCRATICA` em `tipo_decisao_portal`. O padrão traz os acórdãos, as decisões do SAJ, que têm esse rótulo mesmo sendo acórdãos, e, na busca sem termo, também as monocráticas do PJe.

#### *field* tipo_decisoes_monocraticas *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` traz só o que o portal rotula de `ACORDAO`. Tira também as decisões do SAJ (Câmaras, publicadas de 2012 a junho de 2022), rotuladas de monocráticas mesmo sendo acórdãos, com `AcordaosDoSajForaWarning` quando o período as alcança. Com `tipo_acordaos=False`, levanta `ValidationError`. Na busca com termo, `True` não traz as monocráticas do PJe: para tê-las, `tipo_acordaos=False`.

#### *field* ordenado_por *: OrdenadoPor* *= 'dataPublicacao'*

#### *field* tamanho_pagina *: TamanhoPagina* *= 250*

Decisões por página. O padrão poupa pedidos ao portal; para uma amostra pequena, use um valor menor com `paginas=1`. Acima de 500, a página pode passar de 20 MB.

* **Constraints:**
  - **gt** = 0

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* auto_chunk *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; `False` mantém a busca inteira, e o teto vale.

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

### *pydantic model* juscraper.courts.tjba.schemas.InputBaixarAcordaosTJBA

Base: `InputBaixarDoCjsgBase`

Filtros de `TJBAScraper.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*
