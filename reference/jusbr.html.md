# JusBR: `JusbrScraper`

Referência completa do raspador do JusBR. Para uma visão geral, com exemplos e imagens do site, veja a [página do JusBR](../tribunais/jusbr.html.md).

### *class* juscraper.aggregators.jusbr.client.JusbrScraper

Base: `PdpjSsoMixin`, `HTTPScraper`

Raspador para o JusBR (consulta unificada da PDPJ-CNJ).

Este scraper interage com a API da Plataforma Digital do Poder Judiciário (PDPJ).

#### INPUT_AUTH

apelido de [`InputAuthJusBR`](#juscraper.aggregators.jusbr.schemas.InputAuthJusBR)

#### INPUT_AUTH_GOVBR

apelido de [`InputAuthGovbrJusBR`](#juscraper.aggregators.jusbr.schemas.InputAuthGovbrJusBR)

#### INPUT_CPOPG

apelido de [`InputCPOPGJusBR`](#juscraper.aggregators.jusbr.schemas.InputCPOPGJusBR)

#### INPUT_DOWNLOAD_DOCUMENTS

apelido de [`InputDownloadDocumentsJusBR`](#juscraper.aggregators.jusbr.schemas.InputDownloadDocumentsJusBR)

#### \_\_init_\_(`*`, sleep_time=0.5, token=None, politica=None)

Cria o raspador; com `token=`, valida-o por [`auth()`](#juscraper.aggregators.jusbr.client.JusbrScraper.auth).

* **Parâmetros:**
  * **sleep_time** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Intervalo mínimo, em segundos, entre os pedidos de um
    processo e os do seguinte, e entre os de um documento e os do
    seguinte (o documento sem arquivo não faz pedido nem espera).
  * **token** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – JWT do SSO da PDPJ. `None` carrega a credencial de
    `PDPJ_JWT`, de `JUSBR_JWT` ou do cache de [`auth_govbr()`](#juscraper.aggregators.jusbr.client.JusbrScraper.auth_govbr);
    sem nenhuma, exige [`auth()`](#juscraper.aggregators.jusbr.client.JusbrScraper.auth) antes das consultas.
  * **politica** ([*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Mapping*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *,* [*Any*](https://docs.python.org/3/library/typing.html#typing.Any) *]* *]*  *|* *None*) – Ajustes por campo dos perfis `"listagem"` e
    `"documento"`, como `{"documento": {"timeout": 10}}`. Ver
    `RequestPolicy` em `juscraper.core.http`.
* **Levanta:**
  [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando `token` é inválido ou está expirado, ou quando
      `politica` cita perfil ou campo desconhecido ou traz valor
      inválido (`max_retries` que não é inteiro >= 1,
      `base_backoff`, `max_backoff` ou `max_retry_after` que
      não é número positivo e finito, `expect_json` que não é
      `bool`, `timeout` que não é `None`, número positivo e
      finito nem o par `(conexão, leitura)`).
* **Tipo de retorno:**
  None

#### auth(token, \*\*kwargs)

Define o token JWT para autenticação e o decodifica para verificação.

A decodificação não confere a assinatura: só o formato e a validade.
Um token recusado não muda o estado: o token anterior, se havia, continua
em `token` e no header.

* **Parâmetros:**
  * **token** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str)) – JWT da PDPJ, como o que `auth_govbr()` obtém ou o copiado
    do devtools do navegador logado no PJe.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Nenhum parâmetro adicional é aceito.
* **Retorna:**
  Sempre `True`; token recusado levanta `ValueError`.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado (schema
        `InputAuthJusBR`, `extra="forbid"`).
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando o token é inválido ou está expirado (ver
        `juscraper.core.auth.validar_jwt()`).
* **Tipo de retorno:**
  [bool](https://docs.python.org/3/builtins/functions.html#bool)

### Exemplo

```pycon
>>> import juscraper as jus
>>> jusbr = jus.scraper("jusbr")
>>> jusbr.auth("eyJhbGciOi...")
```

#### cpopg(id_cnj, \*\*kwargs)

Consulta processos pelo número CNJ (ou lista de números CNJ) via API nacional.

Uma consulta que falha não interrompe o lote: a linha sai com
`status_consulta` igual a `STATUS_CONSULTA_FALHA` (de
`juscraper.core.failures`) e o motivo na coluna
`motivo_falha` (`http_<status>`, `retry_esgotado_<status>`,
`timeout`, `conexao` ou `json_invalido`). O CNJ que a listagem
responde com 404 sai “Nao encontrado na lista inicial”, com
`motivo_falha` `nao_encontrado`; o 404 nos detalhes é falha
(`http_404`). O item da listagem sem número sai `resposta_inesperada`.
O número inválido da coleção (sem 20 dígitos, com letras, a célula
vazia) sai `entrada_invalida`, sem pedido.

O 403 na listagem sai `http_403`, e o motivo não diz a causa. Em
campo, ele apareceu junto de processo ausente do data lake da PDPJ,
mas também pode ser negativa real de acesso. Este raspador não
consulta a PDPJ para separar os dois casos; quem precisa separar cruza
o resultado com [`PdpjScraper`](pdpj.html.md#juscraper.aggregators.pdpj.client.PdpjScraper),
que marca o processo ausente com `nao_encontrado`.

* **Parâmetros:**
  * **id_cnj** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* [*Iterable*](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable) *[*[*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *]*) – Número CNJ, com ou sem máscara, ou uma coleção deles
    (lista, tupla, a coluna de um DataFrame).
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputcpopgjusbr) de
    `InputCPOPGJusBR`. Com `retomada`, cada CNJ vai para a
    pasta assim que consultado, e repetir a chamada com os mesmos
    CNJs e a mesma pasta consulta só o que falta ou falhou por
    motivo passageiro; a tabela devolvida é a da pasta.
* **Retorna:**
  Uma linha por processo encontrado (ou por CNJ, quando a consulta
  : falha ou não acha o processo), com `processo_pesquisado` na
    primeira coluna, `status_consulta`, `motivo_falha` e os
    detalhes do processo. `processo` é o número pedido, no formato
    CNJ, e sai `None` na linha
    `entrada_invalida` da célula vazia. Sem nenhuma linha, um
    DataFrame vazio com `processo` e `motivo_falha`, as colunas
    que toda linha traz.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado (schema
        `InputCPOPGJusBR`, `extra="forbid"`).
  * **ValidationError** – Quando `id_cnj` é um número solto inválido (sem
        20 dígitos, com letras, em branco).
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando `id_cnj` não é número nem coleção (a tabela
        inteira, um dicionário).
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – Quando `auth(token)` não foi chamado antes.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – Quando a API responde 401 (token ausente,
        expirado ou inválido). As linhas já obtidas se perdem, e as
        falhas anteriores vão numa nota do próprio erro (`__notes__`).
  * **ErroSsoPdpj** – Quando o SSO do PJe recusa ou não consegue renovar o
        token no meio do lote. Propaga como o 401, com as falhas
        anteriores numa nota do erro. Com `retomada`, o SSO fora do ar
        (`SsoPdpjIndisponivelError`) depois de um processo gravado sai
        como `ColetaParcialError`, com a pasta em `.resultado`.
* **Avisos:**
  * **\`\`UserWarning\`\`** – Quando pelo menos uma consulta falhou ou não achou o
  * **processo; um aviso por chamada, com a contagem e alguns exemplos.**
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> jusbr = jus.scraper("jusbr")
>>> jusbr.auth_govbr()
>>> df = jusbr.cpopg("0000000-00.0000.0.00.0000")
```

#### download_documents(base_df, max_docs_per_process=None, \*\*kwargs)

Baixa e limpa os documentos dos processos de um DataFrame.

Vêm os documentos de todas as tramitações do processo (o 1º grau, o recurso), com a sigla do
grau na coluna `grau` (`"G1"`, `"G2"`). Os da tramitação atual, em geral a do grau mais alto, vêm
primeiro. Cada identificador sai uma vez, mas a peça do 1º grau que subiu com o recurso tem outro
identificador no 2º e sai nos dois; para contar peças, filtre um `grau`.

De cada documento vem o texto que a API extraiu dele. O arquivo original (em geral, o PDF)
só vem com `with_binary=True`, porque é um pedido a mais por documento; sem ele, a coluna
`_raw_binary_api` sai `None`, e a peça que só tem o arquivo (sem `hrefTexto`) sai sem conteúdo.

O limite é aplicado ao `numeroProcesso` em todo o DataFrame, inclusive
quando o mesmo processo aparece em mais de uma linha, e soma as tramitações:
com um limite baixo, podem vir só os documentos da atual.

Um download que falha não interrompe o lote: o conteúdo sai `None` e a
coluna `motivo_falha` traz o motivo, o do texto quando o texto falha,
senão o do binário pedido. O `UserWarning` agregado cita as duas falhas.

O documento que a API diz não existir (404 com “Não foram encontrados
registros”) sai `nao_encontrado`, e o de id fora do formato (400 com
“Filtro Id do Documento inválido”), `entrada_invalida`: a `retomada`
não pede nenhum dos dois de novo. Qualquer outro 404 ou 400 sai
`http_404` ou `http_400`. Se só um dos dois conteúdos sai com motivo
definitivo e o outro falha por motivo passageiro, a coluna traz
o passageiro, para a `retomada` pedir o processo de novo.

A peça sem `arquivo` no metadado não tem conteúdo no data lake, e a
API responde 404 ao pedido de texto dela. Ela sai com os metadados,
`texto` e respostas brutas `None` e `motivo_falha` `None`, sem
requisição e fora do aviso: o metadado já diz por que não há texto.

* **Parâmetros:**
  * **base_df** ([*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)) – Processos com as colunas `numeroProcesso`
    e `detalhes`, como retornados por [`cpopg()`](#juscraper.aggregators.jusbr.client.JusbrScraper.cpopg).
  * **max_docs_per_process** ([*int*](https://docs.python.org/3/builtins/functions.html#int) *|* *None*) – Limite de documentos por processo.
    `None` baixa todos; `0` não faz downloads. Default `None`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – [Filtros](../filtros.html.md#inputdownloaddocumentsjusbr) de
    `InputDownloadDocumentsJusBR`. Com `retomada`, cada
    processo, com os documentos dele, vai para a pasta assim que
    baixado, e repetir a chamada com a mesma tabela e a mesma pasta
    baixa só o que falta ou falhou por motivo passageiro; a tabela
    devolvida é a da pasta. Outra tabela, ou a dos mesmos processos
    com outros documentos, levanta `PastaRecusadaError`, como a
    pasta da 0.7.0, que só tem os documentos da tramitação atual.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado (schema
        `InputDownloadDocumentsJusBR`, `extra="forbid"`).
  * **ValidationError** – Quando `base_df` não é um DataFrame ou
        `max_docs_per_process` é negativo.
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – Quando `auth(token)` não foi chamado antes.
  * [**requests.HTTPError**](https://requests.readthedocs.io/en/latest/api/#requests.HTTPError) – Quando a API responde 401 (token ausente,
        expirado ou inválido). As linhas já baixadas se perdem, e as
        falhas anteriores vão numa nota do próprio erro (`__notes__`).
  * **ErroSsoPdpj** – Quando o SSO do PJe recusa ou não consegue renovar o
        token no meio do lote. Propaga como o 401, com as falhas
        anteriores numa nota do erro. Com `retomada`, o SSO fora do ar
        (`SsoPdpjIndisponivelError`) depois de um processo gravado sai
        como `ColetaParcialError`, com a pasta em `.resultado`.
* **Avisos:**
  * **\`\`UserWarning\`\`** – Quando pelo menos um download falhou; um aviso por
  * **chamada, emitido quando a coleta termina. Outro, antes do primeiro**
  * **pedido, quando \`\`base_df\`\` tem linhas sem \`\`numeroProcesso\`\` ou sem**
  * **\`\`detalhes\`\`** (o processo não encontrado ou que falhou no [`cpopg()`](#juscraper.aggregators.jusbr.client.JusbrScraper.cpopg))
  * **que são puladas.**
* **Retorna:**
  Uma linha por documento, com `processo`, o `numeroProcesso`
  : da linha de `base_df` no formato CNJ, que a liga ao processo, `grau`, metadados
    (id, tipo, data, URL), texto limpo, respostas brutas disponíveis e `motivo_falha`. Sem
    documento a baixar, sai vazio com as colunas fixas da saída.
* **Tipo de retorno:**
  [*DataFrame*](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.html#pandas.DataFrame)

### Exemplo

```pycon
>>> import juscraper as jus
>>> jusbr = jus.scraper("jusbr")
>>> jusbr.auth_govbr()
>>> processos = jusbr.cpopg("0000000-00.0000.0.00.0000")
>>> docs = jusbr.download_documents(processos, max_docs_per_process=5)
>>> com_pdf = jusbr.download_documents(processos, with_binary=True)
```

#### auth_govbr(timeout=300.0, `*`, salvar=True, navegador=None, \*\*kwargs)

Obtém o token do PDPJ pelo login no gov.br, no Chrome da máquina.

Abre o portal de serviços do PDPJ no Chrome, Chromium ou Edge
instalado, com perfil temporário; a pessoa faz o login (CPF, senha,
captcha e segundo fator) e o método captura o token que o portal
recebe. Com refresh token, as requisições seguintes renovam o access
token sozinhas. Exige navegador com janela, então não roda em Colab
nem em CI; nesses ambientes, use `auth(token)` ou a variável
`PDPJ_JWT`.

* **Parâmetros:**
  * **timeout** ([*float*](https://docs.python.org/3/builtins/functions.html#float)) – Segundos para concluir o login. Default `300`.
  * **salvar** ([*bool*](https://docs.python.org/3/builtins/functions.html#bool)) – Grava a credencial em
    `$XDG_CONFIG_HOME/juscraper/pdpj_token.json` (ou
    `~/.config/...`), com permissão `0600`, para as proximas
    instâncias do JusBR e do PDPJ carregarem sem novo login; as
    renovações também são gravadas. Default `True`.
  * **navegador** ([*str*](https://docs.python.org/3/builtins/stdtypes.html#str) *|* *None*) – Executável do Chrome, Chromium ou Edge.
    `None` procura um instalado. Default `None`.
  * **\*\*kwargs** ([*Any*](https://docs.python.org/3/library/typing.html#typing.Any)) – Nenhum parâmetro adicional é aceito.
* **Retorna:**
  `True` quando o token foi aceito.
* **Levanta:**
  * [**TypeError**](https://docs.python.org/3/builtins/exceptions.html#TypeError) – Quando um kwarg desconhecido é passado.
  * [**NavegadorIndisponivelError**](excecoes.html.md#juscraper.core.exceptions.NavegadorIndisponivelError) – Não há Chrome, Chromium ou Edge instalado, ou o
        `navegador` informado não existe. Subclasse de `RuntimeError`.
  * [**RuntimeError**](https://docs.python.org/3/builtins/exceptions.html#RuntimeError) – Quando a janela é fechada ou o prazo acaba sem token.
  * [**ValueError**](https://docs.python.org/3/builtins/exceptions.html#ValueError) – Quando o token capturado é inválido ou já expirou.
* **Tipo de retorno:**
  [bool](https://docs.python.org/3/builtins/functions.html#bool)

### Exemplo

```pycon
>>> import juscraper as jus
>>> jusbr = jus.scraper("jusbr")
>>> jusbr.auth_govbr()
>>> df = jusbr.cpopg("0000000-00.0000.0.00.0000")
```

#### SEE ALSO
`InputAuthGovbrJusBR` e `InputAuthGovbrPdpj`.

#### *property* intervalo_entre_pedidos *: IntervaloEntrePedidos*

O intervalo que separa a `sleep_time` ou mais os pedidos da instância ao portal.

Um por instância, compartilhado entre threads; usado em
`with ....pedido(self.sleep_time):`; a subclasse não cria o seu.

#### *property* session *: [Session](https://requests.readthedocs.io/en/latest/api/#requests.Session)*

Sessão HTTP do raspador, criada por `nova_sessao` e configurada na primeira leitura.

## Schemas de entrada

Cada método confere os parâmetros recebidos com um destes modelos (schemas pydantic) antes de acessar o site. Um parâmetro com nome errado ou valor fora do formato levanta erro na hora.

### *pydantic model* juscraper.aggregators.jusbr.schemas.InputAuthJusBR

Base: `EntradaEstrita`

Filtros de `JusbrScraper.auth()`.

#### *field* token *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *[Required]*

### *pydantic model* juscraper.aggregators.jusbr.schemas.InputAuthGovbrJusBR

Base: `InputAuthGovbrBase`

Filtros de `JusbrScraper.auth_govbr()`; campos em `InputAuthGovbrBase`.

#### *field* timeout *: [float](https://docs.python.org/3/builtins/functions.html#float)* *= 300.0*

* **Constraints:**
  - **gt** = 0

#### *field* salvar *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

#### *field* navegador *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

### *pydantic model* juscraper.aggregators.jusbr.schemas.InputCPOPGJusBR

Base: `CnjInputBase`, `RetomadaMixin`

Filtros de `JusbrScraper.cpopg()`.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.

#### *field* id_cnj *: IdCnjDoLote* *[Required]*

### *pydantic model* juscraper.aggregators.jusbr.schemas.InputDownloadDocumentsJusBR

Base: `RetomadaMixin`

Filtros de `JusbrScraper.download_documents()`.

#### *field* base_df *: TabelaDeEntrada* *[Required]*

#### *field* max_docs_per_process *: [int](https://docs.python.org/3/builtins/functions.html#int) | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

* **Constraints:**
  - **ge** = 0

#### *field* with_binary *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

`True` baixa também o arquivo original de cada peça (em geral, o PDF), em bytes, na coluna `_raw_binary_api`: um pedido a mais por documento. O texto não depende dele.

#### *field* retomada *: [str](https://docs.python.org/3/builtins/stdtypes.html#str) | Path | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, a chamada baixa só o que falta.
