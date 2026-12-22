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
- `_cjsg_download`, `_cjsg_baixar`, `_cjsg_parse`, `_cjsg_count_only` e os do `cjpg` — o download público validado, o download de uma janela com a entrada já validada, a leitura e a contagem de uma janela da família, que `_busca_cjsg` e `_busca_cjpg` juntam numa `BuscaDoEsaj` (`_esaj/janelas.py`). O template `_run_search` / `_executar_busca` chama só os ganchos privados sobre a entrada validada (também numa janela só, sem passar por `*_download` de novo), e nunca os métodos públicos, que são invólucros finos deles. Assim o raspador pode sobrescrever o método público sem que o template volte a ele: o TJSP despacha pelo `fonte` no `cjsg`/`cjpg` público e avisa ali, uma vez por chamada com `fonte="esaj"`, que parte das decisões está no eproc (`courts/tjsp/cobertura.py`, #164). Confere: `tests/tjsp/test_eproc_contract.py::test_parte_do_esaj_nao_volta_ao_fonte`
- Atributos de classe `INPUT_CJSG` e `INPUT_CJPG`: o schema do tribunal, onde fica a regra de entrada dele (TJSP: limite de 120 caracteres de `pesquisa`). O auto-chunk monta o schema antes de dividir a busca em janelas, e a recusa chega ao usuário em vez de virar falha de janela

**Não adicionar `if tribunal == "X"` no código compartilhado.** Se a particularidade não encaixar via hook/atributo, prefira um scraper próprio fora da família em vez de vazar a diferença na base.

### 5. Quando generalizar algo para `_esaj/` (regra de promoção sob demanda)

Aplicar a **Regra de generalização** de `CONTRIBUTING.md` > **Regras de todo PR**. Validators, exceções e helpers específicos permanecem no diretório do tribunal enquanto não houver evidência para compartilhá-los. Os hooks de `EsajSearchScraper` permitem essas diferenças sem condicionar o código comum ao nome do tribunal.

## Busca `cjsg` e `cjpg` do eSAJ

Área fechada em 19/12/2026, depois de #1095 e #1132 e do PR que fechou o laço de páginas do `cjpg`, o laço de janelas e o fim aberto de `fonte="ambos"`. Mudança nela confere a lista abaixo, e cada item diz o que o confere. O que não está na lista nem em **Limites conhecidos da busca `cjsg` e `cjpg`** não é pendência da área, e a revisão não abre sessão nova por item que já está lá.

- [x] **Um laço de páginas por caminho no `cjpg`.** Sem `retomada`, a primeira passada e as novas passam por `_esaj/cjpg_passadas.py::PassadasDoCjpg._percorrer`; com `retomada`, pelo laço comum (`baixar_paginas_pedidas`). Não há laço à parte para as novas passadas. Confere: `test_um_laco_de_paginas_e_uma_conferencia_no_cjpg` (`tests/_esaj/test_cjpg_um_laco_de_paginas.py`).
- [x] **A mesma conferência em toda página.** Os dois laços conferem a página por `ITENS_DO_CJPG` (`itens_da_pagina_esaj`, que passa por `_raise_page_error`), numa leitura só: a página de erro ou de captcha com HTTP 200 é recusada na primeira passada, nas novas e na retomada. Confere: `test_pagina_de_captcha_e_recusada_em_todo_caminho` e `test_pagina_de_captcha_numa_nova_passada_e_recusada_como_na_primeira` (`tests/_esaj/test_cjpg_passadas.py`), que falhava antes.
- [x] **A busca perdida é refeita nos dois laços.** A página vazia no meio da busca (a sessão do eSAJ perdeu a busca) abre a busca de novo e pede a página outra vez, sem e com `retomada` (`cjpg_passadas.py::pedir_refazendo_a_busca`). Confere: `test_pagina_vazia_no_meio_abre_a_busca_de_novo` e `test_com_retomada_a_pagina_vazia_abre_a_busca_de_novo`.
- [x] **A página recusada volta nas novas passadas.** A página recusada na conferência da primeira passada fica marcada na pasta e é pedida de novo em cada nova passada, até `max_passadas`; a que nunca volta certa fica no `ColetaParcialError`. A passada sem nada novo não encerra as passadas enquanto há página recusada: a busca reaberta com menos páginas não a pede. Confere: `test_pagina_recusada_na_primeira_passada_e_pedida_de_novo`, `test_pagina_recusada_alem_da_busca_reaberta_nao_encerra_as_passadas` e `test_pagina_recusada_que_nao_volta_certa_fica_na_coleta_parcial`.
- [x] **Zero e passadas, como decididos.** O zero é confirmado até `tentativas_no_zero` consultas, com as pausas de 10, 30, 60 e 90 s, e só o zero demorado avisa (`UserWarning`); `max_passadas` é parâmetro; as novas passadas só correm na busca inteira, sem `paginas`, `retomada` nem `count_only`. Confere: `tests/_esaj/test_cjpg_zero.py` e `test_max_passadas_*` (`tests/_esaj/test_cjpg_passadas.py`).
- [x] **Schema leve.** `_esaj/schemas.py` não importa os módulos de pedido: os defaults `MAX_PASSADAS` e `TENTATIVAS_NO_ZERO` moram nele, e o download os importa dele. Vale para todo `schemas.py` de `courts/` e `aggregators/`. Confere: `test_schema_nao_importa_modulo_de_pedido_do_proprio_pacote` (`tests/test_schemas_sem_modulo_de_pedido.py`).
- [x] **Um laço de janelas.** A divisão do `auto_chunk` fica em `_esaj/janelas.py`: `dividir_em_janelas` valida a entrada uma vez e `validar_intervalo_do_esaj` decide as janelas, e `baixar_janelas` baixa cada janela, uma cópia da entrada (`model_copy`), com e sem `retomada`. Sem `retomada`, a janela que falha não para as demais (`juntar_janelas`); com ela, cada janela grava na sua parte da pasta. O `count_only` soma as mesmas janelas por `somar_contagens_por_janela`. Confere: `test_um_laco_de_janelas_no_esaj` (`tests/_esaj/test_um_laco_de_janelas.py`).
- [x] **Validação única da busca.** A busca do eSAJ passa por `apply_input_pipeline_search` uma vez por chamada: `dividir_em_janelas` devolve sempre a entrada validada e as janelas (também numa janela só, com `auto_chunk=False` ou `count_only=True`), `_executar_busca` baixa a janela única por `baixar_no_esaj` e `busca.baixar` (sem voltar ao pipeline), e a parte do eSAJ de `fonte="ambos"` no TJSP recebe a entrada já validada em `_entrada_por_fonte` (ajustada por `_entrada_do_esaj`, com `retomada` na subpasta `esaj`). O aviso do fim aberto sai uma vez por chamada. Confere: `test_validacao_unica_da_busca_do_esaj` (`tests/_esaj/test_um_laco_de_janelas.py`) e `test_ambos_sem_data_fim_emite_aviso_do_fim_aberto_uma_vez` (`tests/tjsp/test_eproc_contract.py`).
- [x] **Ganchos por nome.** O `_run_search` recebe a `BuscaDoEsaj` do endpoint (`_busca_cjsg`, `_busca_cjpg`), com os ganchos privados da família, e não os acha por `getattr` com nome montado em texto. Confere: `test_ganchos_do_esaj_nao_vem_por_texto` (`tests/_esaj/test_um_laco_de_janelas.py`) e `test_parte_do_esaj_nao_volta_ao_fonte` (`tests/tjsp/test_eproc_contract.py`).
- [x] **Um fim aberto em `fonte="ambos"`.** Com `retomada` e sem `data_julgamento_fim`, as duas fontes cobrem o mesmo intervalo: o fim é lido uma vez, da subpasta `esaj` ou, sem ela, da `eproc` (`tjsp/eproc/raspador.py::fins_da_chamada`), entra na validação pública de `_entrada_por_fonte` e segue na entrada validada às duas partes (`_entrada_do_esaj` e `_entrada_do_eproc`), sem canal lateral nem aviso duplicado. Decisão: a subpasta `esaj` vence, porque é a primeira que `"ambos"` grava. Confere: `test_ambos_com_retomada_em_outro_dia_cobre_o_mesmo_intervalo_nas_duas_fontes` e `test_ambos_sem_data_fim_emite_aviso_do_fim_aberto_uma_vez`.

### Limites conhecidos da busca `cjsg` e `cjpg`

O que fica fora da definição de pronto por decisão, com o motivo. A revisão não o reabre sem fato novo, como um portal que muda ou um defeito medido.

- **Novas passadas com `paginas` ou `retomada`.** Decisão do Bruno: a retomada fica como limite conhecido. Ligar as passadas nela não é trivial: a pasta guarda uma unidade por página, e a nova passada grava a página que traz decisões novas ao lado da primeira (`cjpg_NNNNN_passadaK.html`); na pasta da retomada, isso pediria outra unidade por passada e a regra de quando a coleta está completa.
- **Custo das novas passadas quando só restam páginas recusadas.** Cada nova passada do `cjpg` pede todas as páginas de novo (até `(max_passadas - 1) × n_pags` pedidos), mesmo quando só falta recuperar uma página recusada. Pedir apenas os números recusados mudaria o padrão de requisições num portal que embaralha a ordem das decisões entre buscas; fica registrado como limite conhecido por decisão do Bruno.
- **Página 1 do `cjpg` lida antes da contagem.** `contar_pelo_texto` (`_esaj/parse.py`) remove as linhas da árvore (`drop_tree()`) antes de procurar o resumo e o aviso de busca vazia; por isso `cjpg_download.py` lê linhas e chaves da página 1 antes de `_extract_page_count` e as passa em `lidos_1` para `PassadasDoCjpg._guardar_lida`. Evitar `drop_tree()` exigiria copiar a árvore inteira ou duplicar o parse (o que contraria a regra sem parse duplo de `paginacao.md`), além de manter a gravação do HTML de diagnóstico da página 1 de captcha.
- **Página que falhou no transporte.** A página que não chegou na primeira passada (marca `MARCA_PAGINA_NAO_BAIXADA`) não é pedida nas novas: elas buscam decisões que a ordem instável do portal deixou de fora, e a página que falhou no transporte já teve as tentativas dela (`_esaj/prazos.py::falha_de_transporte_passageira`). Vai para o `ColetaParcialError`.
- **`auto_chunk` com `retomada`.** A coleta para na primeira janela que falha, com o que está na pasta; sem `retomada`, as demais janelas seguem e a que falha entra no `ColetaParcialError`. A repetição com a mesma pasta continua da janela que parou.
- **`count_only`.** Soma as janelas sem tirar repetidas e para na primeira que falha, com a janela numa nota: contagem parcial não tem uso.
- **Padrões repetidos fora da área.** O `try`/`except ColetaParcialError` com `ajustar_resultado` (quatro cópias) e o prefixo do método por `info.context` nos validadores (duas cópias) ficam como estão: não são do laço de páginas nem do de janelas.

## Filtros de seleção múltipla do formulário

Área fechada em 18/12/2026, depois de #1098, #1121, #1128 e #1135; a listagem de comarcas entrou em #1157. São os campos do formulário que o eSAJ mostra como `spwInputSelect` com `multiplaSelecao="true"`: no `cjsg`, `comarca`, `relator` e `juiz_prolator`; no `cjpg`, `relator` (o magistrado). Mudança neles, ou campo novo do mesmo tipo, confere a lista abaixo, e cada item diz o que o confere. O que não está na lista nem em **Limites conhecidos dos filtros de seleção múltipla** não é pendência da área.

1. **Um mecanismo só.** Todo campo de seleção múltipla é uma `SelecaoMultipla` (`_esaj/selecao.py`), e o corpo da busca sai de `campos_do_formulario(ids)` (no `cjpg`, que só manda os itens, de `campos_indexados(ids)`). O campo de pessoa e a comarca do `cjsg` são um `PopupDePessoas` (`_esaj/pessoas.py`), a `SelecaoMultipla` com o popup que lista os ids. Nenhum builder escreve à mão o bloco de um desses campos: `campos_comuns_cjsg` (`_esaj/forms.py`), que o eSAJ-puro e o TJSP usam, tem uma linha por campo. Confere: os contratos do item 2.
2. **O corpo como o navegador.** O bloco vai na ordem do formulário: `<tag>SelectedEntitiesList`, `contador<tag>` e `contadorMaior<tag>` com a quantidade de itens (`0` sem item; conferido no `cjsg/consultaCompleta.do` do TJSP em 18/12/2026, com zero, uma e duas comarcas), as caixas de digitação vazias e `<property>[<i>].<campo>`, um item por id. Só o campo indexado filtra: o servidor ignora a caixa de digitação (#1098). Confere: `tests/_esaj/test_cjsg_filters_contract.py` (os seis tribunais, com zero, um e dois itens), `tests/tjsp/test_cjsg_filters_contract.py` e os helpers `make_esaj_body` e `make_tjsp_cjsg_body` de `tests/fixtures/capture/_util.py`, que escrevem os nomes dos campos por extenso, sem importar o raspador.
3. **Lista de ids.** Todo campo aceita um id ou uma lista (`IdFiltro`); a lista vai um item por id, e o portal faz OU entre os itens. O id de pessoa já é uma lista de `cdAgente` unidos por `-`, que o servidor também lê como OU (`_esaj/pessoas.py`). Id vazio ou só de espaços na lista ou entre vírgulas é recusado no schema (`ValidationError`), o texto solto em branco é sem filtro (`None`), como em todo filtro de lista (`schemas.md` > **Item vazio e texto em branco nos filtros de lista**), e o corpo da busca confia nos ids validados. Confere: os contratos do item 2 e `tests/schemas/test_id_filtro.py`.
4. **Conferência ao vivo.** Cada campo tem teste `integration` em que dois itens somam os dois totais (`count_only`) e a página 1 do primeiro só traz ele, quando a coluna existe (`comarca` e `relator`, por `conferir_filtro_de_lista` de `tests/_cjsg_integracao.py`; o juiz prolator, sem coluna, se confere pelo total menor que o da busca sem ele). Com o filtro ignorado pelo portal, a soma falha sem baixar o tribunal inteiro. Os ids dos testes saem das listas do portal e são os mesmos dos contratos, menos os provisórios do TJAL (ver os limites). Confere: `test_filtro_comarca`, `test_filtro_relator` e `test_filtro_juiz_prolator` em `tests/_cjsg_integracao.py`, `test_cjsg_comarca_filtra` em `tests/tjsp/test_cjsg_integration.py` e `tests/tjsp/test_filtros_de_pessoa_integration.py`.
5. **Todo filtro de seleção tem `listar_*`.** O id de cada campo sai de uma listagem pública com as colunas `id` e `nome`: `listar_comarcas()`, `listar_relatores()` (no `cjpg`, `grau="1"`) e `listar_juizes_prolatores()`. A listagem lê o popup do campo, uma entrada de `POPUPS_DE_PESSOAS` (`_esaj/pessoas.py::ListasDosPopupsMixin`, com o `entityPKClass` do `spwInputSelect` em `classe_pk`), por `listar_pessoas`, sem parser próprio. Um `listar_*` novo entra em `LISTAS_DE_VALORES`, a lista única de auxiliares de `scripts/tabela_cobertura.py` ([novo-raspador.md](novo-raspador.md), item 15). Confere: `tests/_esaj/test_pessoas_contract.py` (os samples `pessoas/<lista>_min.html`, de `python -m tests.fixtures.capture._esaj_pessoas`), e ao vivo `test_lista_de_comarcas` e `test_listas_de_pessoas` (`tests/_cjsg_integracao.py`) e `test_listar_comarcas` (`tests/tjsp/test_cjsg_integration.py`), com os mesmos ids do item 4.

### Limites conhecidos dos filtros de seleção múltipla

- **Caixas de digitação.** O navegador preenche a caixa de digitação com o último item escolhido (ou "2 Registros selecionados") e manda também o nome de cada item (`<property>[<i>].nmComarca`) e a lista em `<tag>SelectedEntitiesList`. O raspador manda as caixas e a lista vazias e só os códigos indexados: o servidor filtra só por eles (#1098, #1128).
- **TJAL.** Os ids de pessoa e a segunda comarca do TJAL não foram conferidos ao vivo: o portal ficou fora do ar de 17 a 18/12/2026, e o popup de comarca, que o `listar_comarcas()` lê, seguia sem conexão em 19/12/2026 (sem sample em `tests/tjal/samples/pessoas/`). A conferência fica com #1130.
- **`numero_recurso` e `tipo_decisao` no TJAM.** Conferidos ao vivo em 22/12/2026 no TJAC, TJAL, TJCE e TJMS (`numero_recurso` com e sem máscara traz só o processo da coluna `processo`, e número inexistente, zero; `tipo_decisao` muda o total e as decisões) e, o `tipo_decisao`, também no TJSP. O TJAM não respondeu nesse dia (`consultasaj.tjam.jus.br` sem conexão a partir da máquina de desenvolvimento), então os dois filtros dele só têm o teste de integração comum (`test_filtro_numero_recurso`), que ainda não rodou. As colunas do `cjsg` não trazem o número do processo de origem, então não se conferiu se o filtro também casa com ele.
- **Id repetido na lista de comarcas.** No TJCE, em 19/12/2026, o popup de comarcas trazia o id `1` em duas linhas, Acopiara e "Conversão". `listar_comarcas()` devolve as duas, como o portal.

## Download cpopg e cposg do eSAJ

Área fechada em 30/11/2026, depois de #835, #846, #849, #870, #880 e #883. O `cpopg` era só do TJSP; desde #486 ele é da família (`_esaj/cpopg.py::EsajCpopgScraper`) e vale também no TJAC, no TJAL, no TJAM e no TJCE, cuja página do processo já traz todas as movimentações (o `carregarMovimentacoesAjax.do` do TJSP responde 400 neles). O `cposg` segue só do TJSP. Mudança nela confere a lista abaixo, e cada item diz o que o confere. O que não está na lista nem em **Limites conhecidos do download cpopg e cposg** não é pendência da área, e a revisão não abre sessão nova por item que já está lá.

1. **Um laço, o mesmo nos dois graus.** `cpopg_download_html` e `cposg_download_html` percorrem o lote por `_esaj/falhas_processo.py::baixar_processos` e refazem cada processo por `_esaj/tentativas.py::com_novas_tentativas`; com `retomada`, o laço é o `consultar_em_lote`, e o resto desta lista vale igual (`retomada.md` > **Inventário e limites conhecidos**). Confere: `tests/tjsp/test_download_processo_politica_contract.py`, em que cada caso roda nos dois graus.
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
   | item da coleção que não é número de processo (`numero_de_processo_valido`: texto só com dígitos e máscara, com 20 dígitos); o número solto inválido levanta `ValidationError` no schema | `entrada_invalida`, sem pedido |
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
