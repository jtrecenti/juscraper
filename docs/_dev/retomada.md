# Retomada (`retomada=`)

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

Uma regra para todos: **todo método público que faz mais de uma requisição aceita `retomada="pasta"`**, com o mesmo comportamento:

- pasta ausente ou vazia: começa a coleta;
- mesma busca: continua, sem pedir o que já está gravado;
- outra busca, banco corrompido, outro formato ou pasta com arquivos alheios: `PastaRecusadaError` (subclasse de `ValueError`) antes de requisitar, sem apagar nada;
- `*_parse(pasta)` com a pasta de outro tribunal ou de outro método, ou com banco ilegível: `PastaRecusadaError`, sem apagar nada;
- total diferente do da sessão anterior na parte incompleta (busca sem divisão, janela da divisão, lista do índice): as unidades gravadas dela são descartadas atomicamente no SQLite, sai `UserWarning`, e ela recomeça; a busca por cursor só avisa;
- coleta já completa: volta da pasta sem requisições, nenhuma, nem a que abre a busca (sessão, formulário, captcha, token, lista de opções, página 1); o que o raspador pede antes do laço só se pede quando há página a pedir;
- em todos: a mesma trava (`.lock`), as mesmas mensagens, `ColetaParcialError.resultado` preguiçoso com o que está na pasta, `*_parse(pasta)` lendo a pasta e `*_download` devolvendo a pasta.

A exceção (uma requisição só, login) fica registrada com o motivo em `SEM_RETOMADA`, em `tests/test_retomada_gates.py`, que confere os contratos públicos (campo `retomada` nos schemas, `*_parse` recusando pasta de outra coleta, e `baixar_com_retomada` usado nos raspadores).

O contrato da pasta completa tem trava própria, `tests/test_retomada_pasta_completa.py` (seção **Pasta completa sem requisição**).

## Como ligar

O motor é único e mora em `utils/pagination/retomada.py`. Ele grava tudo num único banco SQLite (`retomada.sqlite`, só com `sqlite3` da biblioteca padrão, WAL enquanto aberto e consolidado em `DELETE` ao fechar) com três tabelas (`meta`, `partes` e `unidades`) e trava exclusiva (`.lock`):

- o schema de entrada herda `RetomadaMixin`, e a docstring do método público traz o bullet `retomada`;
- o `*_download` devolve `baixar_com_retomada(inp, tribunal=..., metodo=..., baixar=lambda retomada: ...)` (com `opcoes=OpcoesDaPasta(unidade="item")` ou `"cursor"` quando não é página, e `identidade=` na mesma `OpcoesDaPasta` para dados fora do schema), que abre a pasta e devolve as páginas de `baixar` ou, com `retomada`, o caminho da pasta;
- campos de lista longa de ids (`id_cnj`, `id_processo`, `numero_processo`) levam `ImpressaoNaIdentidade` (`Annotated[str | list[str], ImpressaoNaIdentidade()]`): `identidade_da_busca` grava no banco o sha256 da lista em vez dos ids (`tests/schemas/test_retomada_identidade.py`);
- o `*_parse` devolve `tabela_da_retomada(brutos, <parse>, tribunal=..., metodo=...)` (ou `tabelas_da_retomada` para unidades com várias tabelas nomeadas, como `cpopg` do TJSP);
- coletas feitas de várias buscas ou janelas usam `retomada.parte(nome)`: cada parte tem seus próprios totais, filhas, conclusão e unidades, e a leitura junta todas na ordem de aparição.
- a janela da divisão que vira listas (`BuscaComTeto.listas_da_janela`) registra as listas como filhas e anota (`Retomada.anotar`) o rótulo, a descrição de cada uma e o que ficou fora delas; a retomada repete os avisos pela anotação e devolve as descrições ao gancho, que remonta o dia subdividido sem contá-lo de novo (`paginacao.md` > **Subdivisão do dia em listas**).

## Pasta completa sem requisição

O laço comum já cumpre o contrato sozinho: com a coleta completa e `pagina_1 is None`, `baixar_paginas_pedidas` devolve `[]` sem pedido e sem aviso. O furo está no raspador que pede algo antes de chegar ao laço (o formulário e o `POST` da busca, a sessão, o captcha, o token, a página 1 passada em `pagina_1`): com a pasta completa, esses pedidos saem do mesmo jeito, e a chamada que só leria a pasta falha com o portal fora (TJMG, TJRR, TRF3, TJRJ, TJPB e TJPR faziam isso, e nenhum teste olhava a segunda chamada). Os avisos de uma coleta completa saem do banco ou do laço, e o que só o pedido da busca traz (a mudança do total, a página pedida além do total) não se repete quando a busca não é aberta, como já era no eSAJ. Duas ligações, as duas já em uso:

- o download confere `coleta_completa(retomada, paginas, teto, tribunal=...)` (`utils/pagination/laco.py`) antes de abrir a busca e volta sem pedir nada: o eSAJ (`baixar_no_esaj`), o TRF3, o TJRR e o TJRJ. Sem `retomada`, ela dá `False`;
- o pedido de preparo vai para dentro do primeiro pedido de página, em `functools.cache` (a sessão e o captcha do TJMG, o `XSRF-TOKEN` do TJPB, a sessão do TJPR, a lista de opções do TJBA e do TJPE), e o raspador passa `primeira=None` a `baixar_com_teto` quando há pasta. Na seleção `paginas` sem a página 1, o TJMG abre a busca antes, porque o gancho das listas da busca categorizada lê a página 1 que ele abriu (`baixar_com_teto` só chama o gancho com a página 1 pedida ou aberta), e a pasta completa dessa seleção ainda pede a sessão. A divisão por data decide pelos totais gravados: a pasta completa repete os avisos da divisão pelo banco, sem requisição (`test_retomada_pula_o_dia_subdividido_completo_e_repete_o_aviso_da_lista_cortada`, `tests/utils/test_subdivisao_do_dia.py`).

A trava (`tests/test_retomada_pasta_completa.py`) lista todo método público com `retomada` em um de três lugares: `CENARIOS` (um portal simulado grava a pasta, a chamada se repete e `responses.calls` tem de ficar vazio), `COBERTOS` (outro teste já confere a repetição sem requisição, com o nome dele) ou `SEM_CENARIO` (o motivo de não haver portal simulado: dívida declarada, e não isenção). Os laços de itens da família TRF/PJe (`cposg` do TRF1, `cpopg` e `cposg` do TRF3, `cpopg` do TRF5 e do TJPE) já estão em `CENARIOS`: o laço só abre a sessão (formulário, token) ao pedir um item, e a pasta completa não pede nenhum, então nada foi preciso consertar. Método novo com `retomada` que não está em nenhuma das três reprova. **Pronto**, para ligação nova de `retomada`: o método entra em `CENARIOS` ou `COBERTOS`, e a segunda chamada não pede nada.

### Escopo congelado

Decisão do Bruno (22/12/2026), depois de medir o custo da retomada nos ~35 raspadores: a retomada fica em todos os tribunais, e o motor não cresce.

- Nenhum motor de divisão novo e nenhuma semântica de retomada por família. O que falta a um tribunal se liga ao motor que existe (`baixar_paginas_pedidas`, `baixar_com_teto`, `baixar_em_lote`, `ColetaPorCursor`).
- O eSAJ (`_esaj/janelas.py`), o STF (`stf/_coleta.py`) e o eproc do TJSP (`tjsp/eproc/coleta.py`) só migram para `BuscaComTeto` quando forem mexidos por outro motivo.
- Toda ligação nova de `retomada` passa pela trava acima, e o que o raspador pede antes do laço só se pede quando há página a pedir.
- Não há tabela de avisos no banco nem marca de pasta concluída que pule o download: foi tentada e revertida (#1194), porque pulava o `baixar` inteiro e calava os avisos que a retomada da divisão repete.

## Garantias e modelo de dados

- **Armazenamento atômico em SQLite.** Cada unidade (página, item ou busca por cursor) grava atomicamente na tabela `unidades` o(s) bloco(s) da tabela serializada em JSON+gzip (`utils/pagination/_tabelas.py`, preservando dtypes, datas, fusos, tipos mistos, listas e dicionários, sem dependência externa) junto com `n_itens`, `chaves` (canonizadas por `chave_canonica`: textos acima de 128 caracteres viram `sha256:...`), `motivo` e `cursor`. Não há arquivos soltos por página nem re-verificação de SHA-256 na abertura.
- **Identidade e `fins_abertos`.** A identidade normalizada (tribunal, método, parâmetros validados, seleção `paginas` canônica e caminhos normalizados com `PurePath.as_posix()`) fica em `meta`. Buscas só com `data_*_inicio` gravam `fins_abertos` em `meta` para que a retomada em outro dia repita o mesmo fim. Uma pasta sem progresso aceita nova busca.
- **Unidades (`pagina`, `item`, `cursor`).**
  - `pagina`: usada pelo laço comum (`baixar_paginas_pedidas`), pela divisão por data (`baixar_com_teto`, `baixar_dividindo_por_data`), pelo eSAJ e pelo STF. Partes completas não fazem requisições; partes incompletas relêem o total e, se mudou, descartam as unidades gravadas (`atualizar_total` / `descartar`) e recomeçam com `UserWarning`.
  - `item`: usada por `consultar_em_lote`, `coletar_linhas_por_item` e `baixar_em_lote`. Itens gravados sem falha ou com falha definitiva (`MOTIVOS_DEFINITIVOS`) não são pedidos de novo; itens com falha passageira são reconsultados e sobrescritos atomicamente. Unidades multi-tabela (`cpopg` do TJSP) gravam uma linha por tabela nomeada (`ordem_tabela = 0` é a principal, usada no `.resultado` do `ColetaParcialError`).
  - `cursor`: usada por DataJud (`listar_processos`, uma parte por alias) e PDPJ (`pesquisa`), via `ColetaPorCursor`. Guarda o cursor da próxima página em cada unidade e marca o fim com `concluir()`; mudança de total só avisa (`UserWarning`) e segue do cursor gravado.
- **Coleta parcial preguiçosa e trava.** Falha com unidade gravada (salvo `PastaRecusadaError` e erros que repetir não resolve) levanta `ColetaParcialError` com leitura preguiçosa via conexão SQLite read-only no primeiro acesso a `.resultado` (`ajustar_resultado` compõe transformações sem antecipar a leitura). `travar_pasta` usa `flock`/`msvcrt` em `.lock` (liberando com `LOCK_UN` só no PID dono, seguro sob `fork`).

## Inventário e limites conhecidos

- **Cobertura:** todos os `cjsg`/`cjpg` paginados e com divisão por data, eSAJ (`cjsg`, `cjpg`, `cpopg`, `cposg` e downloads de PDF), STF (`listar_decisoes`), Falcão (`listar_decisoes`), ComunicaCNJ (`listar_comunicacoes`), DataJud (`listar_processos`), PDPJ (`pesquisa`, `cpopg`, `documentos`, `movimentos`, `partes`, `existe`, `download_documents`), JusBR (`cpopg`, `download_documents`), TRF1/TRF3/TRF5/TRF6/TJPE/TJMG (`cpopg`/`cposg`), TSE e STM (`cjsg`, `listar_processos`, `listar_sessoes`, `movimentacoes`, `pautas`, `baixar_modais`, `baixar_inteiros_teores`).
- **Fora da regra (`SEM_RETOMADA`):** endpoints de uma requisição (`contar_decisoes`, `cjsg_ementa`, `contar`), contagem agregada sem tabela (`contar_processos`) e login (`auth*`).
- **Limites conhecidos:**
  - **Coleta completa e janelas completas:** uma pasta completa (ou janela/parte concluída) volta sem consultar o portal, mantendo o retrato da sessão que a concluiu; para uma foto nova, use outra pasta.
  - **Métodos sem portal simulado de pasta completa:** os de `SEM_CENARIO` (`tests/test_retomada_pasta_completa.py`), com o motivo de cada família; nesses o laço de itens não pede o item gravado, mas o que o download pede antes dele (sessão, token, login) ainda não é conferido. O eSAJ por item (`cpopg`, `baixar_acordaos_por_processo`, `baixar_acordaos` e `baixar_sentencas`) já tem cenário e não pede nada antes do laço: cada item abre a própria sessão e a busca dele, e a pasta serve os gravados sem pedido. PDPJ, JusBR, TSE e DataJud também têm cenário: token em cache não é requisição, e o DataJud não consulta o índice nem conta de novo com a pasta completa.
  - **Busca viva sem divisão:** buscas sem data final ou com datas recentes que mudam de total entre sessões recomeçam a cada retomada; feche o intervalo ou use `auto_chunk=True`.
  - **STF:** a janela concluída não é recontada; a janela incompleta com mesmo total continua (e recomeça uma vez com `UserWarning` se os IDs não fecharem); IDs duplicados entre janelas levantam `ValueError` (ou `PastaRecusadaError` nas sessões seguintes).
  - **eSAJ com `retomada`:** páginas são gravadas como tabelas no SQLite em vez de HTMLs; o auto-chunk para na primeira janela que falha e deduplica entre janelas na leitura do `cjsg`/`cjpg` (`cjsg_parse` devolve todas as linhas); o `cjpg` não faz as novas passadas (`esaj.md` > **Limites conhecidos da busca `cjsg` e `cjpg`**). No TJSP com `fonte="ambos"`, o fim aberto é um só para as duas subpastas, o da `esaj` ou, sem ela, o da `eproc`.
  - **Cursor (DataJud e PDPJ):** mudança de total só avisa e segue do cursor gravado; no DataJud, o término prematuro tolera a diferença de crescimento do total desde a sessão inicial do cursor.
  - **Avisos lidos da pasta em lotes:** o aviso agregado de falhas é reconstruído das colunas da tabela gravada (`motivo_falha`/`pecas_falhas`), podendo ter menos detalhe que a sessão em memória.
  - **Falcão sem `retomada`:** mantém gravação de JSON bruto em `diretorio`.
