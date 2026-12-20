# Intervalo de datas enviado ao backend

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

Regra: **o intervalo pedido em dias (`data_*_inicio`/`data_*_fim`) é fechado e cobre os dias inteiros no backend.** O início vale desde a meia-noite do primeiro dia e o fim inclui o último instante do último dia, na precisão (segundo, milissegundo, 100 ns) e no fuso em que o backend guarda e compara a data. A busca dividida por data depende disso: duas janelas vizinhas não podem perder nem repetir um dia.

- **Data sem hora** (`DD/MM/AAAA` ou `AAAA-MM-DD` no campo do formulário ou da API, como no eSAJ, TJMG, TJRS, TJSC, TJPR, TJPA, TJPI, TJRO, TJDFT, TRF3, ComunicaCNJ e Falcão): quem fecha o dia é o backend, do mesmo jeito que no portal, e o raspador só repassa a data.
- **Limite montado no código** (hora como `T23:59:59` ou `235959`, `lte` de `range` do Elasticsearch, recorte de fuso): mede-se ao vivo antes, e a medição fica num comentário ao lado do código, com a data. O que se mede:
  - **Soma dos dias:** com um dia útil movimentado `D`, o total de `D..D` mais o de `D+1..D+1` é igual ao de `D..D+1`, e nenhum deles é zero.
  - **Precisão:** o instante guardado (segundo inteiro, milissegundo) e se há documento no último segundo, ou na última fração, do dia. Foi o que pegou o TJMT: o fim em `T23:59:59` perdia o publicado depois desse instante (#858).
  - **Fuso:** se o instante guardado está em UTC ou na hora de Brasília, e se o dia em que o documento cai bate com a data que o portal mostra. Um documento guardado entre 00:00 e 03:00 UTC mostra se a data sem hora fica à meia-noite UTC ou se é um ato da noite anterior em Brasília.
- **Guarda:** `tests/core/test_intervalo_datas_backend.py` reprova, em `src/juscraper`, a hora de limite num literal fora de docstring (`T00:00`, `T23:59:59.9999999`, `000000`, `235959`, `||/d`) e o `lte`/`lt` como chave de dicionário, salvo nos pontos de `PERMITIDOS`, cada um com a referência da medição. Ponto novo entra na lista junto com a medição, e o que deixa de montar limite sai dela.
- **Pronto:** cada limite montado no código tem comentário com a medição da soma dos dias, da precisão e do fuso, e o ponto está em `PERMITIDOS`. Na correção, um teste de contrato confere o corpo ou a query enviada (falha antes e passa depois) e o `CHANGELOG.md` registra o efeito.

Medições registradas:

| Backend | Como vai o limite | Medição |
| --- | --- | --- |
| TJMT | `periodoDataAte` em `T23:59:59.9999999` | Compara até a fração de segundo (`_to_end_of_day`, #858) |
| STM | `[<dia>T00:00:00.000Z TO <dia>T23:59:59.000Z]`, recorte em UTC igual ao do formulário do portal | Instantes em segundos inteiros e UTC; a data sem hora fica à meia-noite UTC e bate com a data mostrada (`montar_consulta_avancada`, #865 e 29/11/2026) |
| TJBA | `dataInicial`/`dataFinal` em `T03:00:00.000Z`, como o portal | Guarda só a data, sempre em `T03:00:00Z`; soma dos dias exata (`_to_iso`, 29/11/2026) |
| STF | `range` com `format: ddMMyyyy` e `lte` | O Elasticsearch completa o fim do dia; soma dos dias exata nos dois campos (`_adicionar_filtro_data`, 29/11/2026) |
| DataJud | `range` de `dataAjuizamento` em ISO (`lte` só com a data) ou na forma compacta (`235959`) | O Elasticsearch completa o fim do dia no ISO, e o compacto vai em segundos inteiros; soma dos dias exata no TJAC (os dois formatos) e no TRF4 (`_build_query_amigavel`, 29/11/2026) |

Limites conhecidos:

- **STM:** o dia é recortado em UTC, como no portal. Um ato com hora entre 21:00 e 23:59 de Brasília cairia no dia UTC seguinte. Em 29/11/2026, nos 40 dias medidos, nenhum documento tinha hora nessa faixa: os que caem entre 00:00 e 03:00 UTC estão à meia-noite UTC, que é como a data sem hora é guardada. O recorte fica igual ao do formulário, para a busca devolver o mesmo que o portal.
- **PDPJ:** `data_atualizacao_*` e `data_primeiro_ajuizamento_*` são instantes (`yyyy-MM-dd'T'HH:mm:ss.SSS`) passados pelo usuário e vão à API como vieram. Quem pede um dia inteiro precisa mandar a hora do fim.
