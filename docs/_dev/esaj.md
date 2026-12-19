# Família eSAJ

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

## Tribunal eSAJ novo

A família eSAJ (TJAC/TJAL/TJAM/TJCE/TJMS/TJSP) compartilha a infra em `src/juscraper/courts/_esaj/`. Para adicionar um novo tribunal eSAJ:

### 1. Caso típico (5 eSAJ-puros) — ~8 linhas

```python
# src/juscraper/courts/tjXX/client.py
from .._esaj.base import EsajSearchScraper

class TJXXScraper(EsajSearchScraper):
    BASE_URL = "https://esaj.tjXX.jus.br/"
    TRIBUNAL_NAME = "TJXX"
```

O scraper herda `cjsg`, `cjsg_download`, `cjsg_parse`, validação via `InputCJSGEsajPuro`, retry/paginação/latin-1, e `OutputCJSGEsaj`.

### 2. Customização pontual (TJCE — TLS)

```python
class TJXXScraper(EsajSearchScraper):
    BASE_URL = "..."
    TRIBUNAL_NAME = "..."

    def _configure_session(self, session: requests.Session) -> None:
        session.mount("https://", CustomTLSAdapter())
```

O adaptador herda de `juscraper.core.tls.ContextoTLSAdapter` e define só o contexto. A base o aplica na conexão direta (`init_poolmanager`) e na conexão via proxy (`proxy_manager_for`): com `HTTPS_PROXY` definido, o `requests` não usa o pool de `init_poolmanager`, e um adaptador que sobrescreva só esse método perde o contexto atrás de proxy.

```python
import ssl

from urllib3.util.ssl_ import create_urllib3_context

from juscraper.core.tls import ContextoTLSAdapter

class CustomTLSAdapter(ContextoTLSAdapter):
    def contexto_ssl(self) -> ssl.SSLContext:
        ctx = create_urllib3_context()
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
        return ctx
```

O teste do adaptador confere o contexto nos dois caminhos, como `tests/tjce/test_tls_granular.py`.

### 3. API divergente (TJSP)

```python
class TJXXScraper(EsajSearchScraper):
    BASE_URL = "..."
    TRIBUNAL_NAME = "..."
    INPUT_CJSG = InputCJSGTJXX        # pydantic próprio quando a API diverge
    headers_por_perfil = {...}         # quando o eSAJ precisa de outros headers (TJSP: os de Chrome)

    def _build_cjsg_body(self, inp: BaseModel) -> dict:
        # sobrescrever quando o form body tem shape diferente
        ...
```

### 4. Hooks disponíveis

- `_configure_session(session)` — montar adapters HTTP customizados (TLS, cookies, etc.)
- Atributo de classe `headers_por_perfil` (de `HTTPScraper`): os headers dos pedidos ao eSAJ, por perfil. A família declara `HEADERS_DO_ESAJ` (`_esaj/download.py`, com o `User-Agent` do juscraper) para `cjsg`, `documento` e `arvore`; o TJSP os troca pelos de Chrome (`HEADERS_DE_CHROME`, em `tjsp/client.py`) e acrescenta o do `eproc`. Vão em cada pedido, sem mudar a sessão do raspador (`falhas.md` > **Política HTTP por perfil**)
- `_build_cjsg_body(inp)` — trocar o builder do form body quando diverge do default `build_cjsg_form_body`
- `EsajCpopgScraper` (`_esaj/cpopg.py`): mixin do `cpopg`, `cpopg_download` e `cpopg_parse`, com `download_pecas` pela pasta digital sem login. Entra na herança quando a busca do `cpopg` do tribunal abre sem captcha (TJAC, TJAL, TJAM, TJCE e TJSP; o TJMS pede captcha)
- `_cjsg_download`, `_cjsg_parse`, `_cjpg_download` e `_cjpg_parse` — o download e a leitura da família. O template `_run_search` chama só estes ganchos privados (e a si mesmo, em cada janela do auto-chunk), e nunca os métodos públicos, que são invólucros finos deles. Assim o raspador pode sobrescrever o método público sem que o template volte a ele: o TJSP despacha pelo `fonte` no `cjsg`/`cjpg` público e avisa ali, uma vez por chamada com `fonte="esaj"`, que parte das decisões está no eproc (`courts/tjsp/cobertura.py`, #164). Confere: `tests/tjsp/test_eproc_contract.py::test_parte_do_esaj_nao_volta_ao_fonte`
- Atributos de classe `INPUT_CJSG` e `INPUT_CJPG`: o schema do tribunal, onde fica a regra de entrada dele (TJSP: limite de 120 caracteres de `pesquisa`). O auto-chunk monta o schema antes de dividir a busca em janelas, e a recusa chega ao usuário em vez de virar falha de janela

**Não adicionar `if tribunal == "X"` no código compartilhado.** Se a particularidade não encaixar via hook/atributo, prefira um scraper próprio fora da família em vez de vazar a diferença na base.

### 5. Quando generalizar algo para `_esaj/` (regra de promoção sob demanda)

Aplicar a **Regra de generalização** de `CONTRIBUTING.md` > **Regras de todo PR**. Validators, exceções e helpers específicos permanecem no diretório do tribunal enquanto não houver evidência para compartilhá-los. Os hooks de `EsajSearchScraper` permitem essas diferenças sem condicionar o código comum ao nome do tribunal.

## Filtros de seleção múltipla do formulário

Área fechada em 18/12/2026, depois de #1098, #1121, #1128 e #1135; a listagem de comarcas entrou em #1157. São os campos do formulário que o eSAJ mostra como `spwInputSelect` com `multiplaSelecao="true"`: no `cjsg`, `comarca`, `relator` e `juiz_prolator`; no `cjpg`, `relator` (o magistrado). Mudança neles, ou campo novo do mesmo tipo, confere a lista abaixo, e cada item diz o que o confere. O que não está na lista nem em **Limites conhecidos dos filtros de seleção múltipla** não é pendência da área.

1. **Um mecanismo só.** Todo campo de seleção múltipla é uma `SelecaoMultipla` (`_esaj/selecao.py`), e o corpo da busca sai de `campos_do_formulario(ids)` (no `cjpg`, que só manda os itens, de `campos_indexados(ids)`). O campo de pessoa e a comarca do `cjsg` são um `PopupDePessoas` (`_esaj/pessoas.py`), a `SelecaoMultipla` com o popup que lista os ids. Nenhum builder escreve à mão o bloco de um desses campos: `campos_comuns_cjsg` (`_esaj/forms.py`), que o eSAJ-puro e o TJSP usam, tem uma linha por campo. Confere: os contratos do item 2.
2. **O corpo como o navegador.** O bloco vai na ordem do formulário: `<tag>SelectedEntitiesList`, `contador<tag>` e `contadorMaior<tag>` com a quantidade de itens (`0` sem item; conferido no `cjsg/consultaCompleta.do` do TJSP em 18/12/2026, com zero, uma e duas comarcas), as caixas de digitação vazias e `<property>[<i>].<campo>`, um item por id. Só o campo indexado filtra: o servidor ignora a caixa de digitação (#1098). Confere: `tests/_esaj/test_cjsg_filters_contract.py` (os seis tribunais, com zero, um e dois itens), `tests/tjsp/test_cjsg_filters_contract.py` e os helpers `make_esaj_body` e `make_tjsp_cjsg_body` de `tests/fixtures/capture/_util.py`, que escrevem os nomes dos campos por extenso, sem importar o raspador.
3. **Lista de ids.** Todo campo aceita um id ou uma lista (`IdFiltro`); a lista vai um item por id, e o portal faz OU entre os itens. O id de pessoa já é uma lista de `cdAgente` unidos por `-`, que o servidor também lê como OU (`_esaj/pessoas.py`). Id vazio ou só de espaços na lista ou entre vírgulas é recusado no schema (`ValidationError`), o texto solto em branco é sem filtro (`None`), como em todo filtro de lista (`schemas.md` > **Item vazio e texto em branco nos filtros de lista**), e o corpo da busca confia nos ids validados. Confere: os contratos do item 2 e `tests/schemas/test_id_filtro.py`.
4. **Conferência ao vivo.** Cada campo tem teste `integration` em que dois itens somam os dois totais (`count_only`) e a página 1 do primeiro só traz ele, quando a coluna existe (`comarca` e `relator`, por `conferir_filtro_de_lista` de `tests/_cjsg_integracao.py`; o juiz prolator, sem coluna, se confere pelo total menor que o da busca sem ele). Com o filtro ignorado pelo portal, a soma falha sem baixar o tribunal inteiro. Os ids dos testes saem das listas do portal e são os mesmos dos contratos, menos os provisórios do TJAL (ver os limites). Confere: `test_filtro_comarca`, `test_filtro_relator` e `test_filtro_juiz_prolator` em `tests/_cjsg_integracao.py`, `test_cjsg_comarca_filtra` em `tests/tjsp/test_cjsg_integration.py` e `tests/tjsp/test_filtros_de_pessoa_integration.py`.
5. **Todo filtro de seleção tem `listar_*`.** O id de cada campo sai de uma listagem pública com as colunas `id` e `nome`: `listar_comarcas()`, `listar_relatores()` (no `cjpg`, `grau="1"`) e `listar_juizes_prolatores()`. A listagem lê o popup do campo, uma entrada de `POPUPS_DE_PESSOAS` (`_esaj/pessoas.py::ListasDosPopupsMixin`, com o `entityPKClass` do `spwInputSelect` em `classe_pk`), por `listar_pessoas`, sem parser próprio. Confere: `tests/_esaj/test_pessoas_contract.py` (os samples `pessoas/<lista>_min.html`, de `python -m tests.fixtures.capture._esaj_pessoas`), e ao vivo `test_lista_de_comarcas` e `test_listas_de_pessoas` (`tests/_cjsg_integracao.py`) e `test_listar_comarcas` (`tests/tjsp/test_cjsg_integration.py`), com os mesmos ids do item 4.

### Limites conhecidos dos filtros de seleção múltipla

- **Caixas de digitação.** O navegador preenche a caixa de digitação com o último item escolhido (ou "2 Registros selecionados") e manda também o nome de cada item (`<property>[<i>].nmComarca`) e a lista em `<tag>SelectedEntitiesList`. O raspador manda as caixas e a lista vazias e só os códigos indexados: o servidor filtra só por eles (#1098, #1128).
- **TJAL.** Os ids de pessoa e a segunda comarca do TJAL não foram conferidos ao vivo: o portal ficou fora do ar de 17 a 18/12/2026, e o popup de comarca, que o `listar_comarcas()` lê, seguia sem conexão em 19/12/2026 (sem sample em `tests/tjal/samples/pessoas/`). A conferência fica com #1130.
- **Id repetido na lista de comarcas.** No TJCE, em 19/12/2026, o popup de comarcas trazia o id `1` em duas linhas, Acopiara e "Conversão". `listar_comarcas()` devolve as duas, como o portal.

## Download cpopg e cposg do eSAJ

Área fechada em 30/11/2026, depois de #835, #846, #849, #870, #880 e #883. O `cpopg` era só do TJSP; desde #486 ele é da família (`_esaj/cpopg.py::EsajCpopgScraper`) e vale também no TJAC, no TJAL, no TJAM e no TJCE, cuja página do processo já traz todas as movimentações (o `carregarMovimentacoesAjax.do` do TJSP responde 400 neles). O `cposg` segue só do TJSP. Mudança nela confere a lista abaixo, e cada item diz o que o confere. O que não está na lista nem em **Limites conhecidos do download cpopg e cposg** não é pendência da área, e a revisão não abre sessão nova por item que já está lá.

1. **Um laço, o mesmo nos dois graus.** `cpopg_download_html` e `cposg_download_html` percorrem o lote por `_esaj/falhas_processo.py::baixar_processos` e refazem cada processo por `_esaj/tentativas.py::com_novas_tentativas`; com `retomada`, o laço é o `consultar_em_lote`, e o resto desta lista vale igual (`retomada.md` > **Inventário**). Confere: `tests/tjsp/test_download_processo_politica_contract.py`, em que cada caso roda nos dois graus.
2. **O que repete.** Até `TENTATIVAS` (5, em `_esaj/prazos.py`) tentativas por processo, cada uma com a busca refeita, porque é ela que reabre o processo na sessão do eSAJ. Repete o que `falha_passageira` aceita: status de `RETRYABLE_STATUSES` (403, 429, 500, 502, 503 e 504), `ConnectionError`, `Timeout`, `ChunkedEncodingError`, o aviso de consultas simultâneas (`ConsultaBloqueadaError`) e a página de outro tipo com HTTP 200 (`PaginaInesperadaError` da conferência da busca, do `show.do` e das movimentações). Confere: o contrato do item 1.
3. **Espera.** `sleep_time` entre as tentativas; depois do aviso de consultas simultâneas, `max(sleep_time, 1) * 2 ** n` (1, 2, 4 e 8 s com o default). Nenhuma espera depois da última tentativa. Fora dela, o processo que ainda não está na pasta começa a `sleep_time` ou mais do fim do anterior do lote, também do que falhou (**Pausa entre pedidos**; o primeiro do lote não espera), e no cpopg cada documento público, a `sleep_time` ou mais do fim do pedido anterior (as movimentações, no primeiro). Confere: os testes de pausa do contrato do item 1 e de `test_cposg_contract.py`.
4. **O que falha na hora.** Os demais status 4xx, `TooManyRedirects`, URL inválida e `ContentDecodingError`; a `MarcacaoInesperadaError` (`_esaj/processo.py`), página do tipo certo com marcação que o código não lê (busca sem link, link sem `processo.codigo`, listagem ou modal vazios, processo sem `cdProcesso`, cursor de movimentações que não avança); o `ValueError` do código impróprio para nome de arquivo; e o `OSError` de disco. Os documentos de um processo são gravados juntos, por `core/download.py::gravar_textos`, nos dois graus: o erro de disco não deixa parte deles na pasta. A busca "Não existem informações disponíveis" sai `nao_encontrado` sem nova tentativa, como o processo cuja página pede a senha (o TJCE lista na busca o processo restrito e abre no `show.do` a página da senha, sem nenhum campo de dado); para este, um `UserWarning` à parte diz que o motivo é a senha. Confere: o contrato do item 1, `tests/tjsp/test_cpopg_download_single_granular.py` e `tests/tjce/test_cpopg_contract.py`.
5. **Exceção e `motivo_falha`.** `motivo_do_processo` lê o último erro (`__cause__` do `TentativasEsgotadasError`) quando as tentativas se esgotam e tira dele o motivo por `motivo_do_item`, que relança a falha que propaga (`falhas.md` > **Falha por linha**). Confere: o contrato do item 1.

   | Exceção | `motivo_falha` |
   | --- | --- |
   | `requests.HTTPError` | `http_<status>` |
   | `ConnectionError`, `ChunkedEncodingError` | `conexao` |
   | `Timeout` | `timeout` |
   | `ConsultaBloqueadaError` | `limite_de_requisicoes` |
   | `PaginaInesperadaError` (com a `MarcacaoInesperadaError`), outro `ValueError`, `ContentDecodingError`, `TooManyRedirects` e os demais `RequestException` | `resposta_inesperada` |
   | `ErroDeGravacaoError` (`core/download.py`), da gravação do processo ou de um PDF | `erro_de_gravacao`, e o lote para: os CNJs seguintes saem com o mesmo motivo, sem pedido |
   | outro `OSError` que não é de `requests` (a leitura de um arquivo já salvo) e o erro do raspador (`AttributeError`, `KeyError`, `TypeError`) | `resposta_inesperada` |
   | CNJ que não é texto com 20 dígitos | `entrada_invalida`, sem pedido |
   | busca sem informações, ou só com processos cuja página pede a senha | `nao_encontrado` |

6. **`except` por linha pela matriz.** O lote dos dois graus segue a `falhas.md` > **Matriz de falhas**: a falha que propaga (o `ImportError`) sobe, depois de `registrar_falhas` gravar as falhas dos CNJs já tentados; o erro de gravação encerra o lote; o resto, inclusive o erro do raspador, vira a linha do CNJ. A leitura dos dois graus usa `falha_vira_linha` (`core/failures.py`), como o `cjsg` e o `cjpg` do eSAJ. Confere: `test_except_largo_classifica_ou_repassa` (`tests/test_matriz_de_falhas.py`), `test_erro_do_raspador_vira_resposta_inesperada_e_o_lote_segue` e `test_erro_que_propaga_sobe_mesmo_quando_o_registro_de_falhas_falha`.
7. **Documento completo não é refeito.** A tentativa seguinte não pede de novo o documento que já saiu inteiro: no cpopg, o `show.do`, as movimentações e os PDFs; no cposg, as movimentações. Confere: `test_falha_parcial_repete_busca_sem_refazer_o_documento_completo` e `test_processo_refeito_nao_pede_de_novo_o_documento_do_incidente_ja_baixado`.
8. **Família eSAJ.** O critério de transporte (`_esaj/prazos.py::falha_de_transporte_passageira`) é o mesmo no cpopg, no cposg e no `cjpg` do eSAJ (TJSP e TJMS), que dá a página como perdida na primeira falha que não passa. Confere: `test_cjpg_pagina_com_falha_que_nao_passa_desiste_na_primeira_tentativa`.

### Limites conhecidos do download cpopg e cposg

O que fica fora da definição de pronto por decisão, com o motivo. A revisão não o reabre sem fato novo, como um portal que muda ou um defeito medido.

- **`show.do` do cposg.** A nova tentativa do cposg pede de novo o `show.do` de cada incidente, porque `processos_da_busca` (compartilhada com o acórdão por processo do TJAC e do TJSP) busca e abre os processos numa chamada só. Só as movimentações já baixadas ficam.
- **Página de erro que não passa.** O eSAJ usa a mesma marcação (o formulário com `#mensagemRetorno`) para o erro passageiro ("Não foi possível executar esta operação") e para o permanente ("O tipo de pesquisa informado é inválido"), e os dois repetem cinco vezes. O raspador não envia o pedido que provoca o segundo; distinguir pelo texto quebraria na primeira mudança de redação.
- **Leitura.** O arquivo que o parser não lê (`falha_vira_linha`, as falhas de `Destino.LINHA`) vira a linha do CNJ com `resposta_inesperada`; no `cjsg` e no `cjpg` do eSAJ, a página vai para o `ColetaParcialError` (`falhas.md` > **Coleta de páginas** > **Leitura de diretório**). O erro do raspador no parse também, e a causa fica só no log.
- **`open.do` do cposg.** O status da página inicial não é conferido; só a falha de rede dela conta como tentativa.
- **Erro de TLS e de proxy.** `SSLError` e `ProxyError` herdam de `ConnectionError` e repetem como ela. O certificado recusado e o proxy mal configurado não passam, mas a conexão cortada no meio do handshake ("EOF occurred in violation of protocol") costuma passar, e o tipo não separa os casos.
- **Documento que o eSAJ não apresenta.** No TJAC e no TJCE, parte dos documentos públicos com `cdFormatoDoc=2` responde 415 no `getPDF.do`, e o próprio eSAJ diz no navegador que não foi possível apresentar o documento. Cada um sai como falha do documento (`http_415`), sem derrubar o processo; não há outra rota sem login que entregue o arquivo.
- **Ritmo do eSAJ.** A espera fixa e o recuo do aviso de consultas simultâneas não se ajustam ao limite real do portal, que segue em aberto em #687.
