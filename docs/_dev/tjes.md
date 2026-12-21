# `cjsg` e `cjpg` do TJES

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

Mudança no TJES (`courts/tjes/download.py`, `parse.py`, `schemas.py` e `client.py`) confere a lista abaixo; cada item tem a guarda em `tests/tjes/` ou nos gates de `tests/`. Item novo entra aqui com o seu contrato.

## A API

A busca é um `GET` em `https://sistemas.tjes.jus.br/consulta-jurisprudencia/api/search`, com `core`, `q`, `page` (1-based), `per_page` e, quando há, `dataIni`/`dataFim` (`AAAA-MM-DD`) e `sort`. A resposta é JSON, com `total`, `total_pages`, a lista `docs` e as contagens por nome de cada campo (`facets`). Por trás está um Solr; na frente, um WAF. A lista de nomes que o formulário oferece vem de `/consulta-jurisprudencia/api/facets?core=<core>`.

Cada core é uma base, e cada uma guarda os mesmos dados sob nomes próprios:

| Core | Método | Relator | Órgão | Classe | Assunto | Jurisdição/comarca | Data | Texto |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `pje2g` (padrão) | `cjsg` | `magistrado` | `orgao_julgador` | `classe_judicial` | `lista_assunto` | `jurisdicao` | `dt_juntada` | `ementa`, `acordao` |
| `pje2g_mono` | `cjsg` | `magistrado` | `orgao_julgador` | `classe_judicial` | `lista_assunto` | `jurisdicao` | `dt_juntada` | `inteiro_teor` |
| `pje1g` | `cjpg` | `magistrado` | `orgao_julgador` | `classe_judicial` | `lista_assunto` | `comarca` | `dt_juntada` | `inteiro_teor` |
| `legado` | `cjsg` | `nome_desembargador` | `orgao_julgador` | — | — | — | `data_julgamento`, `data_publicacao` | `ementa`, `acordao` |
| `turma_recursal_legado` | `cjsg` | `nome_juiz` | `orgao_julgador` | `classe_processo` | — | — | `data_julgamento` | `ementa` |

Três tabelas descrevem os cores, e mudar um core é mudar as três:

- `schemas.CAMPOS_POR_CORE`: filtro do schema -> campo do Solr, por core. O filtro fora dela não existe no core.
- `schemas.ORDENACOES_POR_CORE`: as opções do seletor "Ordenação" do portal, por core.
- `parse._CAMPOS_POR_CORE`: campo do Solr -> coluna de saída, nos cores que fogem dos campos padrão (`pje1g` e os dois legados); os demais usam `parse._CAMPOS_PADRAO`.

## Estado-alvo (definição de pronto)

- [x] **Cores por método.** O `cjsg` consulta os quatro cores do 2º grau; `core="pje1g"` levanta `ValidationError` que aponta o `cjpg`, antes do pedido. O `cjpg` usa sempre o `pje1g` (`test_cjsg_rejects_pje1g_core`, `test_tjes_cjsg_core_fora_do_segundo_grau_aponta_o_cjpg`, `test_tjes_cjsg_core_de_segundo_grau_passa`).
- [x] **Cada filtro no campo do seu core.** Os legados guardam o relator (e o `turma_recursal_legado`, a classe) em outro campo; no campo dos cores novos, o valor virava busca no texto, sem erro (`test_cjsg_filtro_vai_no_campo_do_core`, `test_cjsg_all_supported_filters_land_in_query_params`, `test_cjpg_all_supported_filters_land_in_query_params`, `test_tjes_campos_por_core_sao_campos_do_schema`). Ao vivo, o total cai com o filtro e a página 1 traz só o valor pedido: `test_filtro_relator`, `test_filtro_orgao_julgador`, `test_filtro_classe`, `test_filtro_jurisdicao`, `test_filtro_assunto`, `test_filtro_relator_nos_cores_legados`, `test_filtro_classe_na_turma_recursal_legado` e, no `cjpg`, `test_filtro_comarca` (`test_cjsg.py`).
- [x] **O que cada core recusa, antes do pedido.**
  - O filtro que o core não tem levanta `ValidationError`: `assunto` e `jurisdicao` nos dois legados, `classe` no `legado` (`test_tjes_cjsg_aceita_so_os_filtros_do_core`, `test_cjsg_filtro_sem_campo_no_core_legado_falha_antes_da_rede`).
  - A ordenação de outro core levanta `ValidationError`: a API responderia HTTP 500 ou não ordenaria (`test_tjes_cjsg_ordenacao_aceita_so_as_opcoes_do_core`, `test_tjes_cjsg_ordenacao_cobre_as_opcoes_de_todos_os_cores`, `test_cjsg_ordenacao_de_outro_core_falha_antes_da_rede`).
  - `comarca` no `cjsg`, `jurisdicao` no `cjpg`, `data_publicacao_*`, os nomes antigos (`magistrado`, `classe_judicial`, `per_page`) e o kwarg desconhecido levantam `TypeError` (`tests/test_filtros_recusados.py`).
  - A busca sem termo nem filtro levanta antes da rede (`tests/test_busca_sem_criterio.py`).
- [x] **Filtros de nome na `q`, com as quatro formas e o `^=0`.** `relator`, `orgao_julgador`, `classe`, `assunto`, `jurisdicao` e `comarca` vão na `q` como `campo:("V" OR "V " OR " V" OR " V ")^=0` (`download._clausula_do_filtro`), e não no parâmetro do campo, que o servidor apara antes de comparar com o nome guardado. As quatro formas pegam o nome com e sem espaço nas pontas; o `^=0` tira o filtro da nota de relevância, para a grafia mais rara não subir ao topo. O schema apara o nome pedido e trata o em branco como sem filtro (`schemas._nome_aparado`); aspas e barra invertida no nome vão escapadas (`test_orgao_com_espaco_no_indice_vai_na_q_com_e_sem_espaco`, `test_composicao_da_q`, `test_tjes_cjsg_nome_aparado_e_em_branco_sem_filtro`). Ao vivo, o total com o órgão do `legado` é a contagem dele na faceta, com e sem espaço no índice (`test_orgao_julgador_do_legado_conta_como_a_faceta`).
- [x] **Termo entre parênteses.** O servidor junta as datas e os filtros ao termo com `AND`, sem parênteses, e o Solr lê "dano moral AND x" como "moral E x". O termo vai entre parênteses sempre que algo se junta a ele; sem termo, a `q` são só os filtros (`test_composicao_da_q`; ao vivo, `test_datas_nao_encolhem_o_termo`).
- [x] **Busca exata entre aspas.** `busca_exata=True` põe o termo entre aspas, como a "Busca Exata" do portal; o termo que já traz aspas segue como veio. O `exact_match=true` zerava qualquer busca (`test_busca_exata_poe_o_termo_entre_aspas`; ao vivo, `test_busca_exata` no `cjsg` e no `cjpg`).
- [x] **Datas.** Um intervalo só, `dataIni`/`dataFim`, em `AAAA-MM-DD`; a data brasileira chega convertida, e o lado que falta é preenchido (`test_datas_brasileiras_chegam_em_iso_ao_solr`, `test_cjpg_so_data_inicio_autopreenche_fim_com_hoje`, `test_cjpg_so_data_fim_autopreenche_inicio_com_1990`; ao vivo, `test_filtro_data`).
- [x] **Colunas de cada core.** As colunas canônicas vêm dos campos de cada core (`parse._CAMPOS_POR_CORE`), e a busca vazia traz as colunas do core consultado (`test_cjsg_core_legado_preenche_colunas_canonicas`, `test_cjsg_core_turma_recursal_legado_preenche_colunas_canonicas`, `test_cjsg_core_pje2g_mono_traz_o_inteiro_teor`, `test_cjsg_core_pje2g_traz_inteiro_teor_vazio`, `test_cjsg_nao_traz_comarca`, `test_cjpg_traz_o_inteiro_teor_e_a_comarca_da_sentenca`, `test_parse_sem_documentos_traz_as_colunas_do_core_atual`, `test_parse_sem_documentos_traz_as_colunas_do_core_legado`, `test_cjpg_no_results`, `test_cjpg_download_le_a_coleta_parcial_com_as_colunas_do_pje1g`). As colunas que o schema de saída declara, e os códigos `id_*`, ficam em `tests/schemas/test_output_columns.py`.
- [x] **Colunas de nome sem espaço nas pontas.** O índice guarda parte dos nomes com espaço no começo ou no fim, e o mesmo nome aparece nas duas grafias. `relator`, `orgao_julgador`, `classe`, `classe_judicial_sigla`, `assunto`, `lista_assunto` (cada item, antes da junção com "; "), `jurisdicao`, `comarca`, `competencia`, `localizacao` e `cargo_julgador` saem aparadas (`parse._COLUNAS_DE_NOME`). Os textos longos (`ementa`, `acordao`, `inteiro_teor`) passam por `normalizar_colunas_texto`, e os `id_*` não são texto. Contratos com samples reais que trazem nomes com espaço: `test_cjsg_colunas_de_nome_saem_sem_espaco_nas_pontas` (`legado` com "TERCEIRA CÂMARA CÍVEL ", e `pje2g` com "INCIDENTE DE SUSPEIÇÃO CÍVEL" nas duas grafias, que sai num nome só) e `test_cjsg_lista_assunto_apara_cada_item`; ao vivo, `_conferir_filtro` compara a coluna sem aparar.
- [x] **Contagem e conferência pelo laço comum.** A página é lida pela `RespostaJson` do módulo (`total`, `docs`, `id`); a página dentro do total sem documento, repetida ou com `total_pages` diferente da conta pelo `total` levanta `PaginaInesperadaError` (`tests/tjes/_conferencia.py`). O corpo vazio que o Solr às vezes devolve com HTTP 200 é pedido de novo e, persistindo, levanta `InvalidJSONResponseError` (`test_cjpg_empty_body_retried_then_succeeds`, `test_cjpg_empty_body_persistent_raises_invalid_json`).
- [x] **Retomada pelo caminho comum.** Com `retomada=`, a pasta guarda as tabelas já lidas pelo `cjsg_parse` (`ler_parcial`), como em `docs/_dev/retomada.md`; o `cjpg` grava a pasta como do `cjpg`.

## Limites conhecidos (não são defeito a corrigir sem fato novo)

- **O servidor apara o parâmetro de filtro.** Pelo parâmetro do campo (`orgao_julgador=...`), o nome guardado com espaço dá zero, com ou sem o espaço; por isso o filtro vai na `q`. `filter(...)` na `q` levaria o filtro para fora da nota de relevância, mas leva 403 do WAF; o `^=0` faz o mesmo e passa (20/12/2026, #1174).
- **As quatro formas cobrem um espaço em cada ponta.** O nome guardado com dois espaços, ou com outro branco nas pontas (tabulação, espaço sem quebra), não entra no filtro. Esse caso não foi medido.
- **Facetas cortadas em 100.** A medição dos nomes com espaço (6 dos 12 órgãos do `legado`; classes e assuntos dos cores PJe) vem das facetas, que listam até 100 nomes por campo: pode haver mais nomes com espaço. O filtro e a saída aparada não dependem da lista.
- **Pasta de `retomada` antiga.** A pasta guarda as tabelas já lidas, e as páginas gravadas antes do parse aparar os nomes continuam com o espaço; para tê-las aparadas, colete numa pasta nova.
- **Número de processo da Turma Recursal.** O `turma_recursal_legado` entrega o número CNJ só com os dígitos e sem os zeros à esquerda; o formato CNJ é o #1147.
