# Datas

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

Duas áreas: o intervalo de datas que o raspador manda ao backend e a data que falta na saída do parse.

## Intervalo de datas enviado ao backend

Regra: **o intervalo pedido em dias (`data_*_inicio`/`data_*_fim`) é fechado e cobre os dias inteiros no backend.** O início vale desde a meia-noite do primeiro dia e o fim inclui o último instante do último dia, na precisão (segundo, milissegundo, 100 ns) e no fuso em que o backend guarda e compara a data. A busca dividida por data depende disso: duas janelas vizinhas não podem perder nem repetir um dia.

- **Data sem hora** (`DD/MM/AAAA` ou `AAAA-MM-DD` no campo do formulário ou da API, como no eSAJ, TJMG, TJRS, TJSC, TJPR, TJPA, TJPI, TJRO, TJDFT, TRF3, ComunicaCNJ e Falcão): quem fecha o dia é o backend, do mesmo jeito que no portal, e o raspador só repassa a data.
- **Limite montado no código** (hora como `T23:59:59` ou `235959`, `lte` de `range` do Elasticsearch, recorte de fuso): mede-se ao vivo antes, e a medição fica num comentário ao lado do código, com a data. O que se mede:
  - **Soma dos dias:** com um dia útil movimentado `D`, o total de `D..D` mais o de `D+1..D+1` é igual ao de `D..D+1`, e nenhum deles é zero.
  - **Precisão:** o instante guardado (segundo inteiro, milissegundo) e se há documento no último segundo, ou na última fração, do dia. Foi o que pegou o TJMT: o fim em `T23:59:59` perdia o publicado depois desse instante (#858).
  - **Fuso:** se o instante guardado está em UTC ou na hora de Brasília, e se o dia em que o documento cai bate com a data que o portal mostra. Um documento guardado entre 00:00 e 03:00 UTC mostra se a data sem hora fica à meia-noite UTC ou se é um ato da noite anterior em Brasília.
- **Data mínima do portal.** O portal que recusa data anterior a um dia (devolve o formulário, um erro ou a busca vazia) tem esse dia como constante no schema de entrada, com a medição num comentário: um `model_validator` recusa, com `ValidationError` antes de qualquer pedido, a data anterior no início ou no fim, e o `PISO_DA_DATA` do schema (`ClassVar[date]`) é o início que `fill_open_ended_dates` põe quando só o fim vem, no lugar de `OPEN_ENDED_DATE_FLOOR` (01/01/1990). Sem ele, a busca só com o fim iria com 01/01/1990 e cairia na recusa. O fim sozinho anterior ao piso fica sem início, e o schema o recusa pela data mínima. Mede-se o dia anterior e o próprio dia, no início e no fim, em cada data do filtro; o `minDate` do calendário do formulário é a pista, e não a prova.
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
| TJRR | `menuinicial:datainicial_input` e `datafinal_input` a partir de 01/01/2006 (`DATA_MINIMA` de `tjrr/schemas.py` e `InputCJSGTJRR.PISO_DA_DATA`) | O calendário declara `minDate:"01/01/2006"` nas duas datas, e o servidor segue: 01/01/2006 a 31/01/2006 trouxe a decisão de 24/01/2006, e 31/12/2005 no início ou no fim, no julgamento ou na publicação, devolveu o formulário (`PaginaInesperadaError`). O `maxDate:"today"` é só do navegador: o fim no futuro passa (21/12/2026) |

Limites conhecidos:

- **STM:** o dia é recortado em UTC, como no portal. Um ato com hora entre 21:00 e 23:59 de Brasília cairia no dia UTC seguinte. Em 29/11/2026, nos 40 dias medidos, nenhum documento tinha hora nessa faixa: os que caem entre 00:00 e 03:00 UTC estão à meia-noite UTC, que é como a data sem hora é guardada. O recorte fica igual ao do formulário, para a busca devolver o mesmo que o portal.
- **PDPJ:** `data_atualizacao_*` e `data_primeiro_ajuizamento_*` são instantes (`yyyy-MM-dd'T'HH:mm:ss.SSS`) passados pelo usuário e vão à API como vieram. Quem pede um dia inteiro precisa mandar a hora do fim.

## Data ausente na saída

Regra: **a data que o backend grava no lugar da que falta sai vazia, igual à célula que veio sem data.** Vários sistemas não deixam o campo de data vazio e gravam nele o "zero" de data do programa: 01/01/1970 (época Unix), 30/12/1899 (Delphi e OLE), 01/01/1900 (SQL Server) ou 01/01/0001 (.NET). Quem analisa os dados toma esse valor por uma data real, e uma decisão "julgada em 1899" distorce séries e médias sem aviso.

- **Como.** O parser chama `core/parse_utils.py::esvaziar_data_ausente(df, colunas, DATA_AUSENTE)` antes de converter as colunas de data. `DATA_AUSENTE` é uma constante do `parse.py` do tribunal (ou da família), com a medição num comentário ao lado: quantas decisões, de que período e em que data. O marcador vira `None` e sai como o `null`: `NaT` nas colunas convertidas para data, vazio nas que ficam em texto (eSAJ). Sem aviso por linha: a docstring do método e o `Output*` dizem que a data sai vazia e por quê.
- **Quando é marcador.** A evidência vem de uma sondagem ao vivo, pelo filtro de data no dia do marcador: muitos registros no mesmo dia, data anterior ao tribunal ou ao sistema, ou processos numerados anos depois da data. Data antiga plausível (acervo histórico) fica como veio e entra em `DATAS_REAIS`, com o motivo.
- **Guarda.** `tests/test_data_ausente_na_saida.py::test_nenhum_sample_entrega_data_marcador` roda o parser de todo endpoint de `tests/schemas/test_output_columns.py::LEITURAS` sobre todos os samples e reprova a célula que é uma das datas de `MARCADORES` (as quatro acima e 31/12/1969, a época Unix no fuso de Brasília), em qualquer coluna, fora das de `DATAS_REAIS`. Sample novo com o marcador num tribunal sem a regra reprova a guarda.
- **Pronto.** Cada tribunal com o marcador medido tem `DATA_AUSENTE` no parser, sample real com o marcador gravado pelo script de captura e um caso em `CASOS` (`test_data_marcador_sai_vazia`), que confere quantas linhas saem vazias. O `CHANGELOG.md` registra o efeito, e `docs/condutas-dos-sistemas.qmd` > **Datas: formato, fuso e dias que não existem** descreve a conduta.

Marcadores medidos (sondagens de 19 a 21/12/2026, sem termo, filtro de data no dia do marcador; na consulta de processo, os processos com o marcador em outra fonte):

| Backend | Marcador | Colunas | Medição |
| --- | --- | --- | --- |
| TJPA (`cjsg`) | 01/01/1970 | `data_julgamento`, `data_publicacao` | 118.505 decisões do tribunal e 136.100 das turmas recursais em 18/12/2026 (#1158, `docs/_dev/tjpa.md`) |
| eSAJ (`cjsg` de TJSP, TJAC, TJAL, TJAM, TJCE e TJMS) | 30/12/1899 | `data_julgamento`, `data_publicacao` | TJMS: 61 decisões no julgamento e 7 na publicação, de processos de 2009 em diante e publicadas de 2010 a 2026 (o tribunal é de 1979). TJSP, TJAC, TJAM, TJCE e TJAL (21/12/2026): 0. A regra vale para a família, que grava a data do mesmo jeito |
| eSAJ (`cjpg` de TJSP e TJMS) | 30/12/1899 | `data_disponibilizacao` | TJSP: 65 sentenças, de processos de 2007 a 2015. TJMS: 0 |
| eSAJ (`cpopg` de TJSP, TJAC, TJAL, TJAM e TJCE) | 30/12/1899 | `data` de todas as tabelas, `data_distribuicao` | TJSP: a condenação e o trânsito em julgado de dois processos de 2011 e 2015, por último nas movimentações, depois da distribuição (três processos do `cjpg` com a disponibilização em 1899, 21/12/2026). TJAC e TJCE: 0 nos quatro processos que o DataJud dá como ajuizados em 1899 e 1900. A regra vale para a família, que usa o mesmo parser |
| TJRN (`cjsg`) | 30/12/1899 | `data_julgamento`, `data_publicacao` | 388 decisões do SAJ com o dia nas três datas do índice, de processos de 2012 em diante |
| TJSC (`cjsg`) | 01/01/1900 | `data_julgamento` | 29 decisões de turmas recursais, de processos de 2009 a 2013, sem data de publicação |
| TJMT (`cjsg`) | 01/01/0001 | `data_publicacao` (e `data_julgamento`, pela mesma regra) | 2.620 monocráticas sem termo em 29/11/2026; as de 20/12/2026 eram julgadas de 2020 a 2021 |
| TJRJ (`cjsg`) | 01/01/0001 (`/Date(-62135589600000)/`) | (nenhuma) | Só em `DtHrMovOrd`, que o parser não lê. `_parse_aspnet_date` já devolve `None` para o instante menor ou igual a zero |

Sem marcador nas sondagens (os cinco dias, no julgamento e na publicação quando o filtro existe): STF, STM, TJAL (21/12/2026), TJBA, TJDFT, TJES (`cjsg` e `cjpg`), TJPB, TJPE, TJPI, TJPR, TJRS e TJTO (`cjsg` e `cjpg`). No TJRO, que bloqueia o IP depois de poucos pedidos, só 01/01/1970 e 30/12/1899 no julgamento. Em 21/12/2026, também:

- **TJMG (`cjsg`):** o formulário exige um termo; com "dano", 0 nos cinco dias, na publicação e no julgamento, onde o mesmo filtro trouxe 10 decisões em 10/12/2026. O julgamento em 01/01/1900 (o dia só ou até 02/01/1900) volta o erro do portal "ORA-01830" (`TJMGBuscaSemListaError`), nas duas tentativas.
- **Falcão (`listar_decisoes`):** 0 nos cinco dias de `data_juntada`, sem termo, em `acordaos`, `sentencas`, `decisoesmonocraticas` e `recursorevista`, que trouxeram resultados em 10/12/2026; `precedentes` não tem data de juntada.
- **Consulta de processo do PJe:** o `cpopg` do TJPE no processo que o DataJud dá como ajuizado em 01/01/1970 traz a distribuição em 26/11/2019, sem marcador. O DataJud não tinha processo do TRF1, TRF3, TRF5 e TRF6 ajuizado nos dias do marcador.
- **`cposg` do TJSP:** 0 nos três processos do `cpopg` acima.

Limites conhecidos:

- **Não medidos.**
  - **TRF3 (`cjsg`):** fora do ar em 19, 20 e 21/12/2026 (`ReadTimeout` em todas as tentativas, a última às 15:52 de 21/12).
  - **TJRR (`cjsg`):** o portal só aceita datas a partir de 01/01/2006 (seção **Intervalo de datas enviado ao backend**), então a sondagem pelo dia do marcador não se aplica; a guarda cobre os samples.
  - **JusBR e PDPJ:** pedem login gov.br, sem credencial na máquina da sondagem; a guarda cobre os samples.
  - **Consulta de processo** (`cpopg`, `cposg`, PJe, movimentações): a sondagem por filtro não se aplica. Foram consultados os processos com o marcador no `cjpg` do eSAJ ou no DataJud (acima); os demais sistemas e o `cposg` do TJMG (os processos do DataJud com 01/01/1900 no TJMG são de 1º grau) ficam com a guarda, que roda o parser de todos os endpoints de consulta, inclusive o `cpopg` e o `cposg` do TRF1 e do TRF3, sobre todos os samples.
- **`cposg` do TJSP sem a regra.** O `cposg` tem parser próprio e entrega o 30/12/1899 como vem, enquanto o `cpopg` o esvazia. Os três processos com o marcador no 1º grau não o tinham no 2º (21/12/2026), e não há sample real com ele; pela regra (P8), a mudança espera a evidência. A guarda reprova o sample do `cposg` que trouxer o marcador.
- **DataJud.** O DataJud repassa o documento do Elasticsearch como vem, e `dataAjuizamento` pode trazer o marcador (`"18991230000000"`): 25 processos do TJSP e 3 do TJSC em 20/12/2026; em 21/12/2026, também 30/12/1899 e 01/01/1970 no TJAC, 01/01/1900 no TJCE e no TJMG e 01/01/1970 no TJPE (`"1970-01-01T00:00:00.000Z"`). Nos processos consultados no portal do TJAC, do TJCE e do TJPE, a distribuição tem data real: o marcador está nos dados enviados ao CNJ. Fica como vem, como o resto do JSON da API.
- **Data impossível que não é marcador.** Datas no futuro ou de digitação (TJSC 09/07/2027, TJRS 2995, TJPA 8201) e o 01/06/2004 do TJAM, que aparece em processos de 2024 e não é o "zero" de nenhum programa, ficam como vieram (`docs/condutas-dos-sistemas.qmd`): não há prova de que sejam a data que falta.
- **Acervo antigo do STM.** O STM tem julgados de 1983 e crimes de 1968 a 1971 em `data_crime`; são datas reais. O 01/01/1970 da página sem resultado do STM está num quadro de IRDR (trânsito em julgado) que o parser não lê.
- **Acórdão pela data do eSAJ.** `baixar_acordaos_por_processo` (TJAC, TJAL e TJAM) escolhe o acórdão pela `data_julgamento` do `cjsg`. Na linha em que ela saísse vazia, a linha sairia com `entrada_invalida`, onde antes, com 30/12/1899, viria o primeiro acórdão do processo. Nas sondagens, o TJAC, o TJAM e o TJAL (21/12/2026) não tinham o marcador. O `baixar_acordaos` do TJSP, TJCE e TJMS vai pelo `cd_acordao` e não usa a data.
