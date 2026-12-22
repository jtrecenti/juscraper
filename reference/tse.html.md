# TSE: `TSEScraper`

Referência completa do raspador do TSE. Para uma visão geral, com exemplos e imagens do site, veja a [página do TSE](../tribunais/tse.html.md).

### *class* juscraper.courts.tse.client.TSEScraper

Base: `HTTPScraper`

Raspador do Tribunal Superior Eleitoral.

Cobre o que o portal de jurisprudência entrega sem captcha: o PDF do
inteiro teor pelo código da decisão, do TSE ou de um TRE, e os catálogos
do formulário (classes, relatores, eleições e normas), do TSE e dos TREs.
A busca de jurisprudência exige um token de captcha validado no servidor,
que requisições HTTP puras não têm como gerar, e não está implementada;
ver [`cjsg()`](#juscraper.courts.tse.client.TSEScraper.cjsg).

* **Parâmetros:**
  * **sleep_time** – Segundos entre dois pedidos de inteiro teor (default 10).
    O serviço recusa pedidos mais próximos com “Excesso de requisições”.
    O intervalo conta entre todas as instâncias do processo, porque o
    serviço não distingue uma da outra; cada pedido espera o
    `sleep_time` da instância que o faz.
  * **download_path** – Pasta padrão dos PDFs. `None` usa um diretório temporário.
  * **verbose** – Nível de detalhe do log.
  * **politica** – Ajustes dos perfis HTTP `catalogo` e `inteiro_teor`, por
    campo de `RequestPolicy`.

#### \_\_init_\_(`*`, sleep_time=10.0, download_path=None, verbose=0, politica=None)

Cria o raspador; os argumentos estão na docstring da classe.

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float))
  * **download_path** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*)
  * **verbose** ([*int*](https://docs.python.org/3/builtins/functions.html#int))
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*)
* **Tipo de retorno:**
  None

#### cjsg(\*args, \*\*kwargs)

Busca de jurisprudência: não implementada para o TSE, porque o portal exige captcha.

* **Levanta:**
  [**NotImplementedError**](https://docs.python.org/3/builtins/exceptions.html#NotImplementedError) – Sempre; a mensagem indica os métodos que baixam o inteiro teor sem captcha.
* **Parâmetros:**
  * **args** ([*object*](https://docs.python.org/3/builtins/functions.html#object))
  * **kwargs** ([*object*](https://docs.python.org/3/builtins/functions.html#object))
* **Tipo de retorno:**
  [*NoReturn*](https://docs.python.org/3/library/typing.html#typing.NoReturn)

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

Baixa o PDF do inteiro teor de várias decisões, uma linha por código.

Chama [`baixar_inteiro_teor()`](#juscraper.courts.tse.client.TSEScraper.baixar_inteiro_teor) para cada código, na ordem da
entrada (10 s por decisão no default). A falha de uma decisão não
interrompe o lote; duas recusas seguidas por excesso de requisições, ou
o erro ao gravar um PDF, encerram o lote, e as linhas seguintes saem com
o mesmo motivo, sem pedido.

* **Parâmetros:**
  * **codigos_decisao** ([*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *integer* *|* [*float*](https://docs.python.org/3/builtins/functions.html#float) *|* [*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Códigos, como em [`baixar_inteiro_teor()`](#juscraper.courts.tse.client.TSEScraper.baixar_inteiro_teor), numa
    lista ou coluna de DataFrame. O repetido, como o que já está em
    `diretorio`, sai com o caminho, sem pedido.
  * **diretorio** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta de destino, como em [`baixar_inteiro_teor()`](#juscraper.courts.tse.client.TSEScraper.baixar_inteiro_teor).
  * **retomada** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Path*](https://docs.python.org/3/library/pathlib.html#pathlib.Path) *|* *None*) – Pasta da coleta retomável. Repetir a chamada com a mesma
    lista e a mesma pasta baixa só as linhas que faltam ou que
    falharam por motivo passageiro; a tabela devolvida é a da pasta.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – `codigos_decisao` é um código só, a tabela inteira
        (passe a coluna), um dicionário ou outro valor que não é coleção.
  * **pydantic.ValidationError** – `diretorio` ou `retomada` de tipo
        errado; nada é pedido.
  * [**PastaRecusadaError**](excecoes.html.md#juscraper.core.exceptions.PastaRecusadaError) – Pasta de `retomada` com outra lista, antes
        do pedido.
* **Avisos:**
  **\`\`UserWarning\`\`** – Ao fim do lote, com as falhas.
* **Retorna:**
  Uma linha por código, com `codigo_decisao` como veio na entrada
  : (inclusive o `float` de CSV e a célula vazia),
    `caminho_inteiro_teor` (`None` na falha) e `motivo_falha`:
    `nao_pdf` (resposta sem PDF),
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
>>> tjrs = jus.scraper("tjrs")
>>> tjrs.set_download_path("dados/tjrs")
```

#### set_verbose(verbose)

Define o nível de detalhe das mensagens do raspador.

* **Parâmetros:**
  **verbose** ([*int*](https://docs.python.org/3/builtins/functions.html#int)) – Nível de detalhe; `0` não registra nada.
* **Tipo de retorno:**
  None

### Exemplo

```pycon
>>> import juscraper as jus
>>> tjrs = jus.scraper("tjrs")
>>> tjrs.set_verbose(1)
```

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.courts.tse.schemas.InputBaixarInteirosTeoresTSE

Base: `DiretorioMixin`, `RetomadaMixin`

Filtros de `TSEScraper.baixar_inteiros_teores()`.

#### *field* codigos_decisao *: Annotated[[list](https://docs.python.org/3/builtins/stdtypes.html#list)[Any], IdsDoLote([int](https://docs.python.org/3/builtins/functions.html#int) | np.integer | [float](https://docs.python.org/3/builtins/functions.html#float) | [str](https://docs.python.org/3/builtins/stdtypes.html#str), recusa=Recusa('codigos_decisao deve ser uma coleção de códigos', coluna='codigo_decisao', dica=\_dica_do_codigo_solto), id_solto=False)]* *[Required]*

* **Constraints:**
  - **tipo_do_item** = int | numpy.integer | float | str
  - **recusa** = Recusa(texto=’codigos_decisao deve ser uma coleção de códigos’, coluna=’codigo_decisao’, dica=<function \_dica_do_codigo_solto at 0x7faecc7d1440>)
  - **id_solto** = False

#### model_post_init(context, `/`)

This function is meant to behave like a BaseModel method to initialize private attributes.

It takes context as an argument since that’s what pydantic-core passes when calling it.

* **Parâmetros:**
  * **self** (*BaseModel*) – The BaseModel instance.
  * **context** (*Any*) – The context.
* **Tipo de retorno:**
  None
