# `cjsg` do TJPE

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

Em dezembro de 2026, o TJPE trocou a consulta JSF/RichFaces (`www.tjpe.jus.br/consultajurisprudenciaweb`) pelo +Jurisprudência (`consultajurisprudencia.app.tjpe.jus.br`), um app Angular sobre uma API REST. A consulta antiga continua no ar e responde "Nenhum documento encontrado" a toda busca: na madrugada de 17/12/2026 e às 9h25 e às 13h40 de 18/12/2026, no raspador e no navegador, com termo, só com data e só com acórdãos marcados. A página inicial do TJPE aponta para o sistema novo. O raspador passou para a API nova no mesmo dia; o histórico do fluxo JSF (#738 a #950) fica no git.

Mudança no `cjsg` do TJPE (`courts/tjpe/download.py`, `parse.py`, `schemas.py` e o `cjsg` de `client.py`) confere a lista abaixo; cada item tem a guarda em `tests/tjpe/`. Item novo entra aqui com o seu contrato.

## A API

A busca é um `GET` em `/api/v1/jurisprudencias`, com os filtros na query string e a contagem no cabeçalho `X-Total-Count`; o corpo é a lista de decisões. Os nomes dos campos estão no bundle do app (`formFilters`, em `46.<hash>.js`) e foram conferidos um a um em 18/12/2026:

| Filtro do raspador | Campo da API | Valor |
| --- | --- | --- |
| `pesquisa` | `pesquisaLivre.contains` | até 100 caracteres; com 101, HTTP 500 |
| `data_julgamento_inicio`, `data_julgamento_fim` | `dataJulgamento.greaterThanOrEqual`, `.lessThanOrEqual` | `AAAA-MM-DD`, limites inclusivos (em `DD/MM/AAAA`, HTTP 400) |
| `relator` | `relator.equals` | o nome da lista `/api/v1/relatores`, sem diferença de caixa nem de acento, inteiro (o `id` da lista dá zero); vai o nome como a lista o escreve. `relator.in` conta o mesmo, mas parte o valor na vírgula |
| `classe` | `classeCNJ.in` | o `codigo` CNJ da lista `/api/v1/classes` |
| `assunto` | `assuntoCNJ.in` | o `codigo` CNJ da lista `/api/v1/assuntos` |
| `meio_tramitacao` | `origem.in` | `FISICO`, `ELETRONICO`; sem o filtro, `ELETRONICO,FISICO` |
| `tipo_decisao` | `tipoSentenca.in` | `A` (acórdãos), `D` (monocráticas); `todos` é `A,D` |

`page` (0-based) e `size` são obrigatórios (sem eles, HTTP 400), e o raspador manda a ordem do navegador (`sort=dataJulgamento,desc`). A API tem também `orgaoJulgador.in`, `competencia.in`, `npuSemFormatacao.equals` e `numAntigo.equals`, que o raspador não expõe. Não há WAF: o `curl` comum responde.

## Estado-alvo (definição de pronto)

- [x] **Critério exigido.** Sem `pesquisa`, `relator`, `classe`, `assunto` nem data de julgamento, levanta `ValidationError` antes da requisição: a busca sem critério conta 10.000, o teto, e a divisão baixaria o acervo inteiro. `meio_tramitacao` e `tipo_decisao` sozinhos não bastam. A `pesquisa` de mais de 100 caracteres e o meio fora do enum também levantam (`test_cjsg_schema.py`, `test_cjsg_entrada_invalida_levanta_antes_da_requisicao`).
- [x] **Cada filtro no seu campo.** O contrato confere a query inteira contra os nomes da API escritos à mão (`test_cjsg_todos_os_filtros_vao_na_query`), e a integração confere `relator` e `assunto` ao vivo: o total cai com o filtro, e a página 1 traz só o valor pedido (`test_filtro_relator`, `test_filtro_assunto`).
- [x] **Valor fora da lista do formulário.** Com `relator`, `classe` ou `assunto` fora da lista, a API responde zero sem erro ("Fulano de Tal", "Eurico", a classe pelo nome): o raspador baixa a lista do filtro informado e levanta `ValueError` antes da busca (`test_cjsg_filtro_fora_da_lista_levanta_antes_da_busca`). A comparação do relator é sem caixa e sem acento, como a da API (`test_cjsg_relator_sem_caixa_nem_acento_e_aceito`).
- [x] **Os dois meios e os dois tipos numa busca só.** `origem.in=ELETRONICO,FISICO` soma as buscas de cada meio, e `tipoSentenca.in=A,D` as de cada tipo (18/12/2026: 1897 acórdãos + 99 monocráticas = 1996 em "dano moral" em março de 2025). A opção "Ambos" da consulta antiga perdia processos; a da nova, não (`test_cjsg_tipo_decisao_e_os_dois_meios`, `test_sem_meio_traz_os_dois_meios`).
- [x] **Contagem e conferência pelo laço comum.** A página que o download devolve é `{"total": X-Total-Count, "jurisprudencias": corpo}`, lida pela `RespostaJson` do módulo; a página sem o cabeçalho, a página dentro do total sem decisões e a página 1 de várias que não vem cheia levantam `PaginaInesperadaError` (`tests/tjpe/_conferencia.py`).
- [x] **Teto de 10.000 decisões.** `X-Total-Count` para em 10.000, e a página além dele dá HTTP 500. Com `paginas=None` e `auto_chunk=True`, a busca no teto é dividida por data de julgamento, a partir de 01/01/1979 sem data inicial (a decisão mais antiga é de 22/10/1979; o eletrônico mais antigo, de 24/09/2014); a data de cada decisão (`dataJulgamentoString`) confere a janela. Com `auto_chunk=False`, a coleta para no teto com `UserWarning`. A página além da 100 levanta `ValueError` antes da requisição (`test_busca_no_teto_e_dividida_por_data`, `test_cjsg_sem_divisao_para_no_teto_e_avisa`, `test_cjsg_pagina_alem_do_teto_levanta_antes_da_requisicao`).
- [x] **Colunas.** Cada campo da API numa coluna, sempre as mesmas, também na busca vazia (`parse.COLUNAS`). Os textos saem sem as entidades HTML e sem a marca de destaque da busca (`<mark>`), a única tag que aparece neles; as datas, como `date` (`test_cjsg_colunas_e_valores`, `test_cjsg_busca_vazia_traz_as_colunas`). `processo` é o NPU ou, sem ele, o número antigo (`test_parse_sem_npu_usa_o_numero_antigo`).
- [x] **Retomada pelo caminho comum.** A chave de cada decisão é a `chave` da API (`id_documento`) (`test_cjsg_retomada_nao_pede_de_novo_a_coleta_completa`).

## Limites conhecidos (não são defeito a corrigir sem fato novo)

- **Decisão que a API não serve.** Algumas decisões fazem a API responder HTTP 500 ("Erro ao processar a consulta.") a toda página que as contém, sempre. Em 18/12/2026, a 188ª decisão de "dano moral" (julgada em 10/12/2026, entre 15h27 e 15h32) derrubava a página 2 de 100, a 4 de 50 e a 19 de 10, e só ela, com `size=1`; nas primeiras 2.000 decisões dessa busca, foi a única. Com o filtro de relator, as vizinhas vieram, e ela não estava. Depois das novas tentativas do perfil `cjsg`, a coleta levanta `ColetaParcialError` com o que veio antes. Contornar (baixar a página com defeito uma decisão por vez e pular a que falha, com aviso) é decisão em aberto.
- **Ordem sem desempate.** A busca vai ordenada por `dataJulgamento,desc`, e a API não aceita um segundo critério (`sort=chave,asc` junto dá HTTP 500). Os empates de data vieram na mesma ordem em duas coletas seguidas (231 acórdãos físicos de "dano moral" de 2005, 39 datas na página 1, 19/12/2026), e a conferência de páginas (`itens_da_pagina`) levanta se uma página repetir decisão de outra.
- **Textos por tipo e meio.** O inteiro teor vem em `textoAcordao` (nas monocráticas, em `textoDecisao`); nos físicos, `textoDecisao` traz o dispositivo. Nos acórdãos eletrônicos, `textoEmenta` (o documento da ementa, com o cabeçalho do gabinete) vem em parte deles e nulo nos demais: em 18/12/2026, nos 100 primeiros acórdãos eletrônicos de "dano moral" julgados em março de cada ano, a ementa vinha em 100 de 2015, 2 de 2017, 18 de 2019, 72 de 2021, 89 de 2023, 90 de 2025 e 60 de 2026, e em nenhum dos 57 do sample (01 a 10/03/2016). As monocráticas não têm `textoEmenta`. O raspador entrega cada campo na sua coluna, como veio (P8). Os textos são cortados nos samples (`tests/fixtures/capture/tjpe.py`), e o parser só os copia.
- **Sem link para o inteiro teor.** A API não tem endereço por decisão: o texto vem na própria resposta. A coluna `url_inteiro_teor` da consulta antiga saiu.
- **Relator escrito pela API.** A coluna `relator` vem como a API a dá, às vezes em maiúsculas e sem acento ("EURICO BRANDAO DE BARROS CORREIA"), às vezes como na lista ("Helena Caúla Reis").
- **Páginas de 100 decisões.** Com 100, cada página leva cerca de 2,5 s e 4 MB em "dano moral"; com 10, 0,7 s. A página de 100 rende mais por segundo, com a pausa de `sleep_time` entre elas. O `size` vai de 5 a 100; 500 dá HTTP 500.
