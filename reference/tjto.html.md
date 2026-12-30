# TJTO: `TJTOScraper`

Referência completa do raspador do TJTO. Para uma visão geral, com exemplos e imagens do site, veja a [página do TJTO](../tribunais/tjto.html.md).

### *class* juscraper.courts.tjto.client.TJTOScraper

Base: `ConstrutorComPastaMixin`, `CjsgScraper`

Raspador do Tribunal de Justiça do Tocantins.

Entre dois inteiros teores, a pausa é a maior entre `sleep_time` e 120 s ([`baixar_acordao()`](#juscraper.courts.tjto.client.TJTOScraper.baixar_acordao)).
Os perfis de `politica` são `"ementa"`, `"cjsg"` e `"acordao"`.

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

apelido de [`InputCJSGTJTO`](#juscraper.courts.tjto.schemas.InputCJSGTJTO)

#### INPUT_CJPG

apelido de [`InputCJPGTJTO`](#juscraper.courts.tjto.schemas.InputCJPGTJTO)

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

Aceita os mesmos parâmetros de [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg); veja lá a lista completa.

* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Termo de busca.
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*) – Páginas a baixar. Com `None`, baixa todas.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Filtros do tribunal, descritos em [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg).
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando os únicos erros são nomes de filtros desconhecidos.
  * **ValidationError** – Para os demais erros do schema.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Falha depois de outra página baixada, com o que
        foi baixado em `resultado`.
* **Retorna:**
  Lista de respostas do portal ou, com `retomada`, o caminho da
  : pasta da coleta. [`cjsg_parse()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg_parse) aceita os dois formatos.
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjba = jus.scraper("tjba")
>>> paginas = tjba.cjsg_download("dano moral", paginas=1)
```

#### cjsg_parse(resultados_brutos)

Converte os resultados de [`cjsg_download()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg_download) em tabela.

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista devolvida por [`cjsg_download()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg_download) ou
  pasta de `retomada`, cujas tabelas são juntadas.
* **Retorna:**
  Uma linha por decisão, com as colunas descritas em [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg).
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

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjsg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca acórdãos no TJTO, com as turmas recursais; monocráticas e sentenças, só com `tipo_documento`.

Os acórdãos das duas instâncias vêm na mesma busca, na ordem pedida.
As monocráticas (`tipo_documento="decisoes"`) custam uma busca por
instância, porque o portal guarda as turmas recursais junto do 1º
grau: vêm primeiro as do tribunal, e depois as das turmas. As
sentenças são só das turmas, porque o tribunal não as tem.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre. Palavras soltas trazem as decisões
    com qualquer uma delas; para exigir todas, ligue-as com `E`
    ou `AND` (`"dano E moral"`); aspas buscam a frase exata.
  * **paginas** – Páginas 1-based, de 100 decisões; `None` baixa todas. Nas
    monocráticas, valem para cada busca: `paginas=1` traz a
    primeira de cada instância. A menor página pedida sai
    primeiro, e o total dela descarta as páginas além do fim da
    busca, sem pedi-las, com aviso no logger `juscraper.tjto`.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjsgtjto) de `InputCJSGTJTO`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O AWS WAF desafia ou pede CAPTCHA, o que
        acontece depois de algumas buscas seguidas do mesmo IP, antes de
        qualquer página.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Página que falha (o bloqueio do WAF, por
        exemplo) depois de outra baixada; `.resultado` traz as
        anteriores, e a mensagem, as que faltam.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – A resposta não é a lista de resultados, ou
        uma página dentro do total vem vazia ou repetida.
* **Retorna:**
  Uma linha por decisão, com o texto que a busca já traz, sem pedido
  : a mais. Com `tipo_documento="acordaos"`, a ementa, em
    `ementa`, igual à de [`cjsg_ementa()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg_ementa), sem o rodapé de
    citação; com `"decisoes"` (monocráticas) ou `"sentencas"`,
    a decisão inteira, até a assinatura, em `inteiro_teor`, com um
    parágrafo por linha. A outra coluna fica `None`. `instancia`
    diz de quem é a decisão: `"segundo_grau"` ou
    `"turma_recursal"`. `tipo_decisao` é `"acordao"`,
    `"monocratica"` ou `"sentenca"`, pelo `tipo_documento` da
    busca.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjto = jus.scraper("tjto")
>>> df = tjto.cjsg("dano moral", paginas=1,
...                data_julgamento_inicio="2024-01-01")
```

#### cjpg_download(pesquisa=None, paginas=None, tipo_documento='sentencas', ordenacao='DESC', numero_processo=None, data_julgamento_inicio=None, data_julgamento_fim=None, `*`, soementa=False, \*\*kwargs)

Baixa as páginas HTML de [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg), com os mesmos argumentos.

* **Retorna:**
  Uma string HTML por página; com `retomada`, a pasta, que
  : [`cjpg_parse()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg_parse) lê.
* **Parâmetros:**
  * **pesquisa** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **paginas** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*range*](https://docs.python.org/3/builtins/stdtypes.html#range) *|* *None*)
  * **tipo_documento** ([*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'sentencas'* *,*  *'decisoes'* *]*)
  * **ordenacao** ([*Literal*](https://docs.python.org/3/library/typing.html#typing.Literal) *[* *'ASC'* *,*  *'DESC'* *,*  *'RELEV'* *]*)
  * **numero_processo** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **data_julgamento_inicio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*date*](https://docs.python.org/3/library/datetime.html#datetime.date) *|* *None*)
  * **data_julgamento_fim** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*date*](https://docs.python.org/3/library/datetime.html#datetime.date) *|* *None*)
  * **soementa** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool))
  * **kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any))
* **Tipo de retorno:**
  [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [str](https://docs.python.org/3/builtins/stdtypes.html#str)

#### cjpg_parse(resultados_brutos)

Lê as páginas de [`cjpg_download()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg_download).

* **Parâmetros:**
  **resultados_brutos** ([*list*](https://docs.python.org/3/builtins/stdtypes.html#list) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*PathLike*](https://docs.python.org/3/library/os.html#os.PathLike) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Lista de [`cjpg_download()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg_download), ou a pasta de `retomada`.
* **Retorna:**
  O DataFrame de [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg).
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, tipo_documento: Literal['sentencas', 'decisoes'] = 'sentencas', ordenacao: Literal['ASC', 'DESC', 'RELEV'] = 'DESC', numero_processo: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, data_julgamento_inicio: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | date | [None](https://docs.python.org/3/builtins/constants.html#None) = None, data_julgamento_fim: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | date | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, soementa: [bool](https://docs.python.org/3/builtins/functions.html#bool) = False, count_only: Literal[True], \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → TotalDeResultados

#### cjpg(pesquisa: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, paginas: [int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [list](https://docs.python.org/3/builtins/stdtypes.html#list) | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, tipo_documento: Literal['sentencas', 'decisoes'] = 'sentencas', ordenacao: Literal['ASC', 'DESC', 'RELEV'] = 'DESC', numero_processo: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None) = None, data_julgamento_inicio: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | date | [None](https://docs.python.org/3/builtins/constants.html#None) = None, data_julgamento_fim: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | date | [None](https://docs.python.org/3/builtins/constants.html#None) = None, `*`, soementa: [bool](https://docs.python.org/3/builtins/functions.html#bool) = False, \*\*kwargs: [Any](https://docs.python.org/3/library/typing.html#typing.Any)) → [DataFrame](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

Busca sentenças e decisões de 1º grau no TJTO, com as condutas de [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg).

O portal guarda as turmas recursais junto do 1º grau e não tem filtro
que as tire: as poucas sentenças e decisões delas que vêm nas páginas
não entram na tabela, que pode ter menos linhas que o total do portal.
Elas saem em [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg), com `segundo_grau=False`.

* **Parâmetros:**
  * **pesquisa** – Termo de busca livre.
  * **paginas** – Páginas 1-based; `None` baixa todas.
  * **tipo_documento** – `"sentencas"`, ou `"decisoes"`, as do juiz fora
    da sentença, como as liminares.
  * **ordenacao** – `"DESC"` (mais recentes), `"ASC"` (mais antigos) ou
    `"RELEV"` (mais relevantes).
  * **numero_processo** – Número CNJ do processo.
  * **data_julgamento_inicio** – Data inicial de julgamento, como
    `"01/03/2024"` ou `date`.
  * **data_julgamento_fim** – Data final de julgamento, nos mesmos formatos.
  * **soementa** – Se `True`, busca só no texto da ementa.
  * **\*\*kwargs** – [Filtros](../filtros.html.md#inputcjpgtjto) de `InputCJPGTJTO`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Filtro desconhecido.
  * **ValidationError** – Filtro inválido, como `tipo_documento="acordaos"`,
        que o 1º grau não tem.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O AWS WAF desafia ou pede CAPTCHA antes de
        qualquer página.
  * [**ColetaParcialError**](excecoes.html.md#juscraper.core.exceptions.ColetaParcialError) – Página que falha depois de outra baixada;
        `.resultado` traz as anteriores.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – A resposta não é a lista de resultados, ou
        uma página dentro do total vem vazia ou repetida.
* **Retorna:**
  Uma linha por decisão, com as colunas de [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg), menos
  : `instancia`; `relator` traz o juiz, e `inteiro_teor`, a
    decisão inteira. `ementa` vem vazia.

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjto = jus.scraper("tjto")
>>> df = tjto.cjpg("dano moral", paginas=1)
```

#### cjsg_ementa(uuid)

Busca a ementa de um documento pelo UUID, num pedido ao `ementa.php`.

O [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg) e o [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg) já trazem o mesmo texto, sem pedido a
mais: a ementa dos acórdãos em `ementa` e a decisão inteira das
monocráticas e das sentenças em `inteiro_teor`. Este método serve
para o documento de que só se tem o `uuid`, e devolve também o
rodapé de citação (`rodape_ementa`). Cada pedido conta para o
bloqueio do AWS WAF, que chega depois de poucas requisições.

* **Parâmetros:**
  **uuid** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – UUID do documento, da coluna `uuid` do resultado de
  [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg) ou [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg).
* **Retorna:**
  Dicionário do `ementa.php` –

  `ementa`, em HTML, `rodape_ementa`
  : e `numero_processo`; vazio quando o documento não é achado.
* **Levanta:**
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O AWS WAF desafia ou pede CAPTCHA.
  * [**InvalidJSONResponseError**](excecoes.html.md#juscraper.core.exceptions.InvalidJSONResponseError) – Resposta sem JSON depois das tentativas
        do perfil `"ementa"`, ou fora da forma
        `{"response": {"docs": [...]}}`.
* **Tipo de retorno:**
  [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjto = jus.scraper("tjto")
>>> df = tjto.cjsg("dano moral", paginas=1)
>>> ementa = tjto.cjsg_ementa(df["uuid"].iloc[0])
```

#### baixar_acordao(uuid, diretorio=None)

Baixa o inteiro teor de um documento da busca, em HTML, como o portal o serve.

O botão “Inteiro Teor” da busca leva a uma página HTML (ISO-8859-1),
e não a um PDF. No acórdão, ela traz o voto, o acórdão, o relatório
e o extrato da ata, um depois do outro. O arquivo é
gravado como veio; o texto sai, por exemplo, com
`juscraper.common.texto.html_para_texto`. Serve também às decisões
monocráticas e às sentenças, cujo texto já vem na busca, em
`inteiro_teor`.

Um pedido por documento, a 120 s ou mais do anterior, também de uma
página da busca (ou `sleep_time`, se maior). O AWS WAF do portal
conta as buscas e os documentos juntos: de IP de datacenter, o 6º
pedido recebeu o desafio mesmo com 120 s entre eles (sonda de
24/12/2026). Pela mesma razão, a falha do servidor tem uma nova
tentativa só, 120 s depois. O arquivo que já está no destino volta sem
pedido.

* **Parâmetros:**
  * **uuid** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – Coluna `uuid` do [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg) ou do [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg).
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjto.client.TJTOScraper.download_path). O
    HTML vai para `<diretorio>/acordaos/<uuid>.html`.
* **Levanta:**
  * **UuidInvalidoError** – `uuid` fora da forma do portal (32 dígitos
        hexadecimais), como a célula vazia; antes do pedido. Subclasse
        de `ValueError`.
  * **DocumentoNaoEncontradoError** – O portal respondeu sem documento (corpo
        vazio), como ao `uuid` que ele não conhece; nada é gravado.
  * [**PaginaInesperadaError**](excecoes.html.md#juscraper.core.exceptions.PaginaInesperadaError) – O portal respondeu com outra página.
  * [**BotChallengeBlockedError**](excecoes.html.md#juscraper.core.exceptions.BotChallengeBlockedError) – O AWS WAF desafiou ou pediu CAPTCHA.
* **Retorna:**
  Caminho do HTML gravado.
* **Tipo de retorno:**
  [str](https://docs.python.org/3/builtins/stdtypes.html#str)

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjto = jus.scraper("tjto")
>>> df = tjto.cjsg("dano moral", paginas=1)
>>> caminho = tjto.baixar_acordao(df["uuid"].iloc[0])
```

#### baixar_acordaos(cjsg, diretorio=None, `*`, retomada=None)

Baixa o inteiro teor de cada linha da busca, em HTML; ver [`baixar_acordao()`](#juscraper.courts.tjto.client.TJTOScraper.baixar_acordao).

Um pedido por linha, na ordem da tabela, a 120 s ou mais do anterior:
um lote de 20 documentos leva uns 40 minutos. A linha cujo arquivo já
está em `diretorio` não faz pedido, e a falha de uma linha não
interrompe o lote. O bloqueio do AWS WAF encerra o lote; repita a
chamada com a mesma `retomada` depois de pelo menos 10 minutos.

* **Parâmetros:**
  * **cjsg** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Saída de [`cjsg()`](#juscraper.courts.tjto.client.TJTOScraper.cjsg) ou de [`cjpg()`](#juscraper.courts.tjto.client.TJTOScraper.cjpg), ou tabela com a
    coluna `uuid`.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino; `None` usa [`download_path`](#juscraper.courts.tjto.client.TJTOScraper.download_path).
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
  : `motivo_falha`: `entrada_invalida`, `nao_encontrado`,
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
>>> tjto = jus.scraper("tjto")
>>> df = tjto.cjsg("dano moral", paginas=1)
>>> df = tjto.baixar_acordaos(df.head(3), diretorio="tjto", retomada="tjto_acordaos")
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tjto.schemas.InputCJSGTJTO

Base: `_InputFiltrosTJTO`, `InstanciasMixin`

Filtros de `TJTOScraper.cjsg()`.

#### *field* tipo_documento *: Literal['acordaos', 'decisoes', 'sentencas']* *= 'acordaos'*

`decisoes` são as monocráticas; `sentencas`, as poucas que o portal guarda nas turmas recursais.

#### *field* segundo_grau *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as decisões do tribunal. Com `turmas_recursais=False`, levanta `ValidationError`.

#### *field* turmas_recursais *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

`False` deixa de fora as turmas recursais dos juizados. Com `segundo_grau=False`, levanta `ValidationError`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

#### *field* ordenacao *: Literal['ASC', 'DESC', 'RELEV']* *= 'DESC'*

`DESC` mais recentes, `ASC` mais antigos, `RELEV` mais relevantes.

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ do processo.

#### *field* soementa *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Busca só no texto da ementa.

### *pydantic model* juscraper.courts.tjto.schemas.InputCJPGTJTO

Base: `_InputFiltrosTJTO`

Filtros de `TJTOScraper.cjpg()`.

#### *field* tipo_documento *: Literal['sentencas', 'decisoes']* *= 'sentencas'*

`decisoes` são as decisões do juiz fora da sentença, como as liminares.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* count_only *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Devolve só o total de resultados (`int`), sem baixar as páginas; o total que não é exato sai com `ContagemInexataWarning`.

#### *field* data_julgamento_inicio *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* data_julgamento_fim *: DataConvertida* *= None*

Dia inclusive. Aceita `DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD` ou `AAAA/MM/DD`.

#### *field* paginas *: InteiroSemBool | [range](https://docs.python.org/3/builtins/stdtypes.html#range) | [list](https://docs.python.org/3/builtins/stdtypes.html#list)[InteiroSemBool] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* pesquisa *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

#### *field* ordenacao *: Literal['ASC', 'DESC', 'RELEV']* *= 'DESC'*

`DESC` mais recentes, `ASC` mais antigos, `RELEV` mais relevantes.

#### *field* numero_processo *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Número CNJ do processo.

#### *field* soementa *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

Busca só no texto da ementa.

### *pydantic model* juscraper.courts.tjto.schemas.InputBaixarAcordaosTJTO

Base: `InputBaixarDoCjsgBase`

Filtros de `TJTOScraper.baixar_acordaos()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* diretorio *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

#### *field* cjsg *: TabelaDeEntrada* *[Required]*

### *pydantic model* juscraper.courts.tjto.schemas.InputCjsgEmentaTJTO

Base: `EntradaEstrita`

Filtros de `TJTOScraper.cjsg_ementa()`: o `uuid` de um resultado do `cjsg` ou do `cjpg`.

#### *field* uuid *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*
