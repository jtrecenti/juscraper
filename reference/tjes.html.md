# TJES: `TJESScraper`

Referência completa do raspador do TJES. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJES](../tribunais/tjes.html.md).

### *class* juscraper.courts.tjes.client.TJESScraper

Base: `ConstrutorMixin`, `CjsgComCatalogos`, `CjsgScraper`

Raspador do Tribunal de Justiça do Espírito Santo.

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

apelido de [`InputCJSGTJES`](#juscraper.courts.tjes.schemas.InputCJSGTJES)

#### INPUT_CJPG

apelido de [`InputCJPGTJES`](#juscraper.courts.tjes.schemas.InputCJPGTJES)

#### \_\_init_\_(`*`, sleep_time=1.0, politica=None)

Cria o raspador.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Pausa, em segundos, antes de cada página depois da
    primeira e entre uma busca e a seguinte. Default 1.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis HTTP do raspador, os de
    `perfis_http` (ver `RequestPolicy`),
    por exemplo `{"cjsg": {"timeout": 60, "max_retries": 5}}`.
* **Tipo de retorno:**
  None

#### cjsg_download(pesquisa=None, paginas=None, \*\*kwargs)

Baixa as respostas JSON de [`cjsg()`](#juscraper.courts.tjes.client.TJESScraper.cjsg), com os mesmos argumentos.

* **Retorna:**
  Respostas JSON brutas, uma por página; com `retomada`, a pasta,
  : que [`cjsg_parse()`](#juscraper.courts.tjes.client.TJESScraper.cjsg_parse) lê.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjes.client.TJESScraper.cjsg_download) em tabela e avisa das cópias da mesma decisão.

As cópias ficam na tabela, como o portal as entrega; [`cjsg()`](#juscraper.courts.tjes.client.TJESScraper.cjsg) as tira na coleta completa.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjes.client.TJESScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por resultado do portal, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjes.client.TJESScraper.cjsg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos do PJe no TJES, com as turmas recursais; monocráticas e bases antigas, só com `core`.

* **Parâmetros:**
  * **pesquisa** – Termo de busca. Palavras soltas trazem as decisões com
    qualquer uma delas; para exigir todas, ligue-as com `AND`
    (`"dano AND moral"`); aspas buscam a frase exata, como
    `busca_exata`. `E` não liga as palavras.
  * **paginas** – Páginas 1-based; `None` baixa todas.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjes) de `InputCJSGTJES`.

O portal filtra uma data só em cada core. Nos legados, é a do julgamento,
`data_julgamento_*`. Nos do PJe (`pje2g` e `pje2g_mono`), é a da
juntada, `data_juntada_*`, com o dia em UTC, e `dt_juntada` sai no dia
de Brasília: a juntada das 21:00 às 23:59 de Brasília entra na janela do dia
seguinte. Neles, `data_julgamento_*` é o nome antigo desse filtro: faz a
mesma busca, com `DeprecationWarning`, e sai na 0.9.0. Para o 1º grau, use
[`cjpg()`](#juscraper.courts.tjes.client.TJESScraper.cjpg).

O portal guarda em dobro parte das monocráticas (`pje2g_mono`), com o
mesmo processo, `id_bin` e texto, outro `id` e, às vezes, outra
`dt_juntada`. A coleta completa (`paginas=None`) deixa uma linha de
cada, a que traz `localizacao`; com `paginas`, as cópias ficam. Nos
dois casos, um `DecisoesRepetidasWarning`
diz quantas são. A tabela do `ColetaParcialError` as traz, sem o
aviso. Os cores legados não têm `id_bin` e saem como vêm.

`relator`, `orgao_julgador`, `classe` e `assunto` são conferidos
nas listas do formulário, lidas num pedido só por `core`, na primeira
busca que usa um deles.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, inclusive `data_publicacao_*`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Nome fora da lista do formulário, quando ela é completa,
        antes da busca; ou, num core do PJe, `data_julgamento_*`, o nome
        antigo, junto de `data_juntada_*`.
  * **ValidationError** – Filtro inválido, `core` fora dos de 2º grau,
        `ordenacao` ou data de outro core ou filtro que o core não tem,
        que o Solr trataria como busca no texto.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Primeira página sem `total`, ou página
        dentro do total sem `docs`, vazia ou com os de outra.
* **Retorna:**
  Uma linha por decisão, salvo as cópias acima. `instancia` diz de quem ela é,
  : `"segundo_grau"` ou `"turma_recursal"`. `tipo_decisao` é `"acordao"` no
    `pje2g`, `"monocratica"` no `pje2g_mono` e vazia nas bases antigas,
    que não dizem o tipo. O texto sai em `ementa` e `acordao` no
    `pje2g` e em `inteiro_teor` no `pje2g_mono`. `dt_juntada`
    é a juntada do documento, distinta de `data_julgamento`, e
    `data_hora_juntada`, a juntada com a hora de Brasília; nos
    cores legados, a data vem só em `data_julgamento` (e em
    `data_publicacao`, no `legado`). No `turma_recursal_legado`,
    `data_hora_julgamento` traz a hora de Brasília, e
    `processo` sai no formato CNJ, completado com os zeros à
    esquerda que o portal tira, quando o número completado é do TJES
    e o dígito verificador confere. No `legado`, `processo` traz
    só o CNJ, e `numero_antigo`, os outros números que o portal
    junta a ele (o anterior ao CNJ e, em parte das decisões, o do
    inquérito ou o de origem), separados por `" | "`; sem outro
    número, `None`. As colunas de nome saem sem o
    espaço nas pontas que o índice guarda em parte dos nomes.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjes = jus.scraper("tjes")
>>> df = tjes.cjsg("dano moral", paginas=1,
...                data_juntada_inicio="2024-01-01")
```

#### cjpg_download(pesquisa=None, paginas=None, tamanho_pagina=250, \*\*kwargs)

Baixa as respostas JSON de [`cjpg()`](#juscraper.courts.tjes.client.TJESScraper.cjpg), sem montar a tabela.

* **Retorna:**
  Respostas JSON brutas, uma por página; com `retomada`, a pasta,
  : que [`cjpg_parse()`](#juscraper.courts.tjes.client.TJESScraper.cjpg_parse) lê.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **tamanho_pagina** ([*int*](https://docs.python.org/3/builtins/functions.html#int))
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjpg_parse(resultados_brutos)

Lê as respostas de [`cjpg_download()`](#juscraper.courts.tjes.client.TJESScraper.cjpg_download) e avisa das cópias da mesma sentença, que ficam na tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Respostas de [`cjpg_download()`](#juscraper.courts.tjes.client.TJESScraper.cjpg_download), ou a pasta de
  `retomada`.
* **Retorna:**
  O DataFrame de [`cjpg()`](#juscraper.courts.tjes.client.TJESScraper.cjpg), com as cópias.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, tamanho_pagina: [int](https://docs.python.org/3/builtins/functions.html#int) = \_TAMANHO_PAGINA_PADRAO, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, tamanho_pagina: [int](https://docs.python.org/3/builtins/functions.html#int) = \_TAMANHO_PAGINA_PADRAO, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca sentenças de 1º grau do TJES, no core `pje1g`.

* **Parâmetros:**
  * **pesquisa** – Termo de busca.
  * **paginas** – Páginas 1-based; `None` baixa todas.
  * **tamanho_pagina** – Resultados por página.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjpgtjes) de `InputCJPGTJES`.

O portal só filtra pela data da juntada, a da coluna `dt_juntada`:
`data_juntada_*`, com o dia em UTC; `dt_juntada` e
`data_hora_juntada` saem no horário de Brasília, como em [`cjsg()`](#juscraper.courts.tjes.client.TJESScraper.cjsg).
`data_julgamento_*`, o nome antigo do mesmo filtro, faz a mesma busca,
com `DeprecationWarning`, e sai na 0.9.0.

O portal guarda em dobro muitas sentenças, com o mesmo processo,
`id_bin` e texto e outro `id`, e o total dele conta as duas: em
dezembro de 2026, perto de um quarto das linhas eram cópias. A coleta
completa (`paginas=None`) deixa uma linha de cada, a que traz
`localizacao`; com `paginas`, as cópias ficam. Nos dois casos, um
`DecisoesRepetidasWarning` diz
quantas são. A tabela do `ColetaParcialError` traz as cópias, sem
o aviso.

* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido, inclusive `data_publicacao_*`,
        `core` e `jurisdicao`.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Nome fora da lista do formulário, quando ela é completa,
        antes da busca, ou `data_julgamento_*`, o nome antigo, junto de
        `data_juntada_*`.
  * **ValidationError** – Filtro inválido.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – Primeira página sem `total`, ou página
        dentro do total sem `docs`, vazia ou com os de outra.
* **Retorna:**
  Uma linha por sentença, salvo as cópias acima, com o texto em `inteiro_teor`, a comarca
  : em `comarca` e `id_comarca` e as colunas de nome sem o espaço
    nas pontas que o índice guarda em parte dos nomes.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjes = jus.scraper("tjes")
>>> df = tjes.cjpg("dano moral", paginas=1, data_juntada_inicio="2024-01-01")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjes.schemas.InputCJSGTJES

Base: `_InputFiltrosTJES`, `DataJulgamentoMixin`, `InstanciasMixin`

Filtros de `TJESScraper.cjsg()`; `segundo_grau` e `turmas_recursais` são dos cores do PJe.

#### *field* core *: CoreCJSG* *= 'pje2g'*

`pje2g` traz os acórdãos e `pje2g_mono`, as decisões monocráticas; `legado` e `turma_recursal_legado`, as bases antigas do Tribunal e da Turma Recursal. A data é `data_juntada_*` nos dois primeiros e `data_julgamento_*` nos legados. Outros filtros de cada core: `relator`, `orgao_julgador`, `classe` e `assunto` no `pje2g` e no `pje2g_mono`; `relator` e `orgao_julgador` no `legado`; `relator`, `orgao_julgador` e `classe` no `turma_recursal_legado`.

#### *field* jurisdicao *: Jurisdicao | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Deprecado, sai na 0.9.0: `Tribunal de Justiça` é `turmas_recursais=False`, e `Turma Recursal`, `segundo_grau=False`.

#### *field* ordenacao *: OrdenacaoCJSG | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Sem valor, por relevância. Por core, em `asc` ou `desc`: `dt_juntada` e `nr_processo` no `pje2g` e no `pje2g_mono`; `data_julgamento`, `data_publicacao` e `numero_processo_legado` no `legado`; `data_julgamento` e `num_processo` no `turma_recursal_legado`.

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

#### *field* data_juntada_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_juntada_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* busca_exata *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Põe o termo entre aspas, como a “Busca Exata” do portal.

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como na coluna `relator`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.

#### *field* orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como na coluna `orgao_julgador`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como na coluna `classe`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada. No core `turma_recursal_legado` do `cjsg`, o portal não publica a lista: a classe vai como foi escrita.

#### *field* assunto *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome de um assunto, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.

#### *field* tamanho_pagina *: TamanhoPagina* *= 250*

* **Constraints:**
  - **gt** = 0

### *pydantic model* juscraper.courts.tjes.schemas.InputCJPGTJES

Base: `_InputFiltrosTJES`

Filtros de `TJESScraper.cjpg()`; a data é a da juntada, a única que o portal filtra.

#### *field* comarca *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Como na coluna `comarca` (`Vitória`), [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao).

#### *field* ordenacao *: OrdenacaoCJPG | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Sem valor, por relevância.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

#### *field* data_juntada_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_juntada_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* busca_exata *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Põe o termo entre aspas, como a “Busca Exata” do portal.

#### *field* relator *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como na coluna `relator`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.

#### *field* orgao_julgador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como na coluna `orgao_julgador`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.

#### *field* classe *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome, como na coluna `classe`, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada. No core `turma_recursal_legado` do `cjsg`, o portal não publica a lista: a classe vai como foi escrita.

#### *field* assunto *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Nome de um assunto, [pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao). A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como veio, com aviso se a busca não trouxer nada.

#### *field* tamanho_pagina *: TamanhoPagina* *= 250*

* **Constraints:**
  - **gt** = 0
