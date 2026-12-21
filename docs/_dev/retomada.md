# Retomada (`retomada=`)

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

Uma regra para todos: **todo método público que faz mais de uma requisição aceita `retomada="pasta"`**, com o mesmo comportamento:

- pasta ausente ou vazia: começa a coleta;
- mesma busca: continua, sem pedir o que já está gravado;
- outra busca, banco corrompido, outro formato ou pasta com arquivos alheios: `PastaRecusadaError` (subclasse de `ValueError`) antes de requisitar, sem apagar nada;
- `*_parse(pasta)` com a pasta de outro tribunal ou de outro método, ou com banco ilegível: `PastaRecusadaError`, sem apagar nada;
- total diferente do da sessão anterior na parte incompleta (busca sem divisão, janela da divisão, lista do índice): as unidades gravadas dela são descartadas atomicamente no SQLite, sai `UserWarning`, e ela recomeça; a busca por cursor só avisa;
- coleta já completa: volta da pasta sem requisições;
- em todos: a mesma trava (`.lock`), as mesmas mensagens, `ColetaParcialError.resultado` preguiçoso com o que está na pasta, `*_parse(pasta)` lendo a pasta e `*_download` devolvendo a pasta.

A exceção (uma requisição só, login) fica registrada com o motivo em `SEM_RETOMADA`, em `tests/test_retomada_gates.py`, que confere os contratos públicos (campo `retomada` nos schemas, `*_parse` recusando pasta de outra coleta, e `baixar_com_retomada` usado nos raspadores).

## Como ligar

O motor é único e mora em `utils/pagination/retomada.py`. Ele grava tudo num único banco SQLite (`retomada.sqlite`, só com `sqlite3` da biblioteca padrão, WAL enquanto aberto e consolidado em `DELETE` ao fechar) com três tabelas (`meta`, `partes` e `unidades`) e trava exclusiva (`.lock`):

- o schema de entrada herda `RetomadaMixin`, e a docstring do método público traz o bullet `retomada`;
- o `*_download` devolve `baixar_com_retomada(inp, tribunal=..., metodo=..., baixar=lambda retomada: ...)` (com `unidade="item"` ou `"cursor"` quando não é página, e `identidade=` para dados fora do schema), que abre a pasta e devolve as páginas de `baixar` ou, com `retomada`, o caminho da pasta;
- campos de lista longa de ids (`id_cnj`, `id_processo`, `numero_processo`) levam `ImpressaoNaIdentidade` (`Annotated[str | list[str], ImpressaoNaIdentidade()]`): `identidade_da_busca` grava no banco o sha256 da lista em vez dos ids (`tests/schemas/test_retomada_identidade.py`);
- o `*_parse` devolve `tabela_da_retomada(brutos, <parse>, tribunal=..., metodo=...)` (ou `tabelas_da_retomada` para unidades com várias tabelas nomeadas, como `cpopg` do TJSP);
- coletas feitas de várias buscas ou janelas usam `retomada.parte(nome)`: cada parte tem seus próprios totais, filhas, conclusão e unidades, e a leitura junta todas na ordem de aparição.
- a janela da divisão que vira listas (`BuscaComTeto.listas_da_janela`) registra as listas como filhas e anota (`Retomada.anotar`) o rótulo, a descrição de cada uma e o que ficou fora delas; a retomada repete os avisos pela anotação e devolve as descrições ao gancho, que remonta o dia subdividido sem contá-lo de novo (`paginacao.md` > **Subdivisão do dia em listas**).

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
  - **Download que abre a busca antes do laço:** o `cjsg` do TJMG (formulário, captcha e página 1), do TJRR e do TRF3 (formulário e `POST` da busca) faz esses pedidos também com a pasta completa, porque o laço de páginas, que sabe que ela está completa, vem depois deles; com o portal fora, a chamada que só leria a pasta falha. Por que não há uma marca de pasta concluída que pule o download: `schemas.md` > **Filtros pelo nome da opção** > **Limites conhecidos**. O TJBA e o TJPE leem a lista de opções só antes do primeiro pedido de página, e a pasta completa não pede nada.
  - **Busca viva sem divisão:** buscas sem data final ou com datas recentes que mudam de total entre sessões recomeçam a cada retomada; feche o intervalo ou use `auto_chunk=True`.
  - **STF:** a janela concluída não é recontada; a janela incompleta com mesmo total continua (e recomeça uma vez com `UserWarning` se os IDs não fecharem); IDs duplicados entre janelas levantam `ValueError` (ou `PastaRecusadaError` nas sessões seguintes).
  - **eSAJ com `retomada`:** páginas são gravadas como tabelas no SQLite em vez de HTMLs; o auto-chunk para na primeira janela que falha e deduplica entre janelas na leitura do `cjsg`/`cjpg` (`cjsg_parse` devolve todas as linhas); o `cjpg` não faz as novas passadas (`esaj.md` > **Limites conhecidos da busca `cjsg` e `cjpg`**). No TJSP com `fonte="ambos"`, o fim aberto é um só para as duas subpastas, o da `esaj` ou, sem ela, o da `eproc`.
  - **Cursor (DataJud e PDPJ):** mudança de total só avisa e segue do cursor gravado; no DataJud, o término prematuro tolera a diferença de crescimento do total desde a sessão inicial do cursor.
  - **Avisos lidos da pasta em lotes:** o aviso agregado de falhas é reconstruído das colunas da tabela gravada (`motivo_falha`/`pecas_falhas`), podendo ter menos detalhe que a sessão em memória.
  - **Falcão sem `retomada`:** mantém gravação de JSON bruto em `diretorio`.
