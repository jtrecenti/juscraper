# Cobertura por tribunal

O que cada busca alcança, o que falta nela e com que perfil, segundo medições de 27 a 30 de dezembro de 2026. Leia antes de escolher o tribunal e o período da pesquisa. O porquê de cada falha está em [O que os sistemas dos tribunais fazem sem avisar](condutas-dos-sistemas.html.md).

```rst
As bases mudam toda semana: o que faltava pode ter entrado, e outra parte pode ter parado. Antes de coletar, conte as decisões mês a mês e compare com os mesmos meses do ano anterior.

Estes números envelhecem
```

O `cjsg` do TJAC, do TJAL, do TJAM, do TJBA, do TJCE, do TJPB, do TJPI, do TJRO, do TJRS e do TJTO, e o `cjpg` do TJTO, emitem um `BuscaIncompletaWarning` quando a busca alcança o período com falta, inclusive a busca sem data final. O `listar_decisoes` do Falcão faz o mesmo no TRT10, no TRT14 e no TRT16, conforme os tribunais e a coleção da busca. No STM, o `cjsg` avisa quando a busca alcança os últimos 60 dias. No TJBA, o aviso das turmas recursais não sai com `turmas_recursais=False` nem com `tipo_acordaos=False`. Se o filtro é pela outra data (a de julgamento, quando a falta foi medida pela de publicação, ou o contrário), o aviso conta com até 30 dias entre as duas. Para silenciar só ele: `warnings.filterwarnings("ignore", category=BuscaIncompletaWarning)`, com a classe importada de `juscraper.common.exceptions`.

## Como medimos

Sorteamos processos que o DataJud ou o ComunicaCNJ registram como julgados num período e os procuramos, pelo número, na busca do tribunal. Também comparamos o total de decisões de alguns meses com o dos mesmos meses de anos anteriores.

- **“0 de 12 faltam”** quer dizer que os 12 processos sorteados estavam na busca. Uma amostra de 12 sem nenhuma falta ainda permite que faltem até 24% das decisões; uma de 8, até 32%; uma de 6, até 39%. Todos os intervalos desta página são de 95%.
- **As amostras são pequenas**, para não pesar nos portais. Elas mostram falhas grandes, e não provam que a base é completa.
- **As taxas de tribunais diferentes não se somam**, porque cada amostra tem período e origem próprios.
- Deixamos de fora os atos de presidência e de vice-presidência, que as buscas de jurisprudência podem não trazer.
- “Não medido” quer dizer que não testamos, e não que está completo.

## Buscas de jurisprudência com falta conhecida

| Busca         | O que alcança                                                   | O que falta, e com que perfil                                                                                                                                                                                                                                                                                                                                           | No passado                                                                                                          |
|---------------|-----------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------|
| TJAC          | Só o eSAJ                                                       | As decisões do eproc: 94 de 97 acórdãos da 1ª Turma Recursal de novembro de 2026 (91% a 99%). A troca começa em abril de 2026 pelas turmas recursais e chega às câmaras cíveis em junho; em outubro, 491 de 935 publicações de acórdão no ComunicaCNJ eram do eproc (29/12/2026)                                                                                        | Não medido                                                                                                          |
| TJAL          | Até setembro de 2026                                            | Tudo desde outubro de 2026: 11 de 11 (74% a 100%). A consulta de 2º grau tem acórdãos que a busca não tem: veja [como baixá-los]()                                                                                                                                                                                                                                      | Março de 2022: 0 de 11 faltam                                                                                       |
| TJAM          | Só o eSAJ, até agosto de 2024                                   | As decisões do Projudi, que são quase todas desde 2025: 12 de 12 em novembro de 2026 (76% a 100%). A queda começa em setembro de 2024: 4.927 acórdãos, contra 11.131 em agosto (29/12/2026)                                                                                                                                                                             | Março de 2022: 0 de 8 faltam                                                                                        |
| TJBA          | Câmaras, até 06/10/2026; turmas recursais 1 a 5, até 18/05/2026 | Os acórdãos das turmas recursais 1 a 5 desde 19/05/2026 e quase todo o resto desde 07/10: 12 de 12 em novembro (76% a 100%). Setembro de 2026 já pode estar incompleto. As turmas já tinham minguado em 2025, e o total do mês não mostra: veja [a composição da base](condutas-dos-sistemas.html.md#base-que-troca-de-composicao-sem-que-o-total-mostre) | Março de 2021: 4 de 12 faltam (14% a 61%), sem explicação. No 2º grau, nada com “apelação” publicado de 2008 a 2010 |
| TJCE          | Só o eSAJ, hoje quase só o criminal                             | As decisões do PJe, sobretudo cíveis e de direito público: 9 de 9 em agosto de 2026 (70% a 100%). No DataJud, o PJe já recebia 20% dos processos novos do 2º grau em janeiro de 2024, o primeiro mês medido, e mais da metade em outubro (29/12/2026)                                                                                                                   | Março de 2022: 0 de 12 faltam                                                                                       |
| TJGO          | Uma fração das decisões                                         | A maioria, em todos os anos medidos: 7 de 7 em junho de 2024 (65% a 100%) e 6 de 6 em novembro de 2026 (61% a 100%)                                                                                                                                                                                                                                                     | Não achamos nada antes de junho de 2019                                                                             |
| TJPB          | Até 25/08/2026, e de novo desde 15/12                           | Quase tudo de 26/08 a 14/12/2026: de setembro a novembro, 436 acórdãos e 716 monocráticas, contra 13.416 e 13.835 nos mesmos meses de 2025; de 1º a 14/12, nenhum acórdão (30/12/2026). Dos 5 processos sorteados em novembro, faltam os 5 (57% a 100%)                                                                                                                 | Março de 2021: 0 de 3 faltam no 2º grau e 2 de 2 nas turmas recursais                                               |
| TJPI          | Até junho de 2026                                               | Quase tudo desde julho de 2026: 8 de 8 em novembro (68% a 100%). A queda começa em 2025                                                                                                                                                                                                                                                                                 | Não medido                                                                                                          |
| TJPR          | O sistema antigo                                                | Os processos do sistema novo, com número iniciado em 6: 12 de 12 (76% a 100%). Ainda são poucos                                                                                                                                                                                                                                                                         | Março de 2021: 7 de 12 achados pelo número no texto, que não é prova de falta                                       |
| TJRO          | Tudo o que conferimos, menos 12 dias                            | De 24/10 a 04/11/2026: 3 decisões, contra 2.393 nos mesmos dias de 2025. Dos 12 processos sorteados, faltam 4 (14% a 61%), todos julgados nesses dias. Continuava assim em 30/12, quase dois meses depois de a carga voltar                                                                                                                                             | Março de 2021: 0 de 12 faltam                                                                                       |
| TJRS          | Até setembro de 2026                                            | A maior parte desde 02/10/2026: 15 de 18 (61% a 94%). Em agosto, 0 de 9                                                                                                                                                                                                                                                                                                 | Acórdãos de 2023 e 2024: 1 de 18 falta (1% a 26%)                                                                   |
| TJTO          | Até 15/10/2026                                                  | Tudo depois disso: 11 de 11 em novembro (74% a 100%). E quase tudo em outubro de 2025: 10 de 11 (62% a 98%)                                                                                                                                                                                                                                                             | Março de 2021: 0 de 7 faltam no 2º grau. Nas turmas recursais, 5 casos não bastam para dizer                        |
| Falcão, TRT10 | Até meados de novembro de 2026                                  | Nenhum acórdão, sentença ou monocrática juntado em dezembro de 2026, até o dia 29. Só contagem, sem sorteio de processos                                                                                                                                                                                                                                                | Não medido                                                                                                          |
| Falcão, TRT14 | Até o fim de outubro de 2026                                    | Acórdãos, sentenças e monocráticas de novembro de 2026: 5 de 5 (57% a 100%). Em dezembro, também zero                                                                                                                                                                                                                                                                   | Não medido                                                                                                          |
| Falcão, TRT16 | Acórdãos até março de 2026                                      | Quase todos os acórdãos desde abril de 2026. Dos de outubro e novembro, faltam 5 de 5 (57% a 100%)                                                                                                                                                                                                                                                                      | Não medido                                                                                                          |
| STF           | Uma linha pode reunir várias decisões iguais                    | No 1º semestre de 2025, a busca tem 46% das decisões colegiadas e 63% das monocráticas da estatística do tribunal. Só uma parte da diferença vem das decisões reunidas                                                                                                                                                                                                  | De 40 *habeas corpus* de 2009 a 2012, 11 não aparecem (não sabemos quantos têm decisão)                             |
| STM           | Até cerca de dois meses atrás                                   | O acórdão entra depois da publicação: 2 de 8 julgados de outubro e novembro de 2026 faltavam (7% a 59%)                                                                                                                                                                                                                                                                 | Março e abril de 2021: 0 de 5 faltam                                                                                |

### Baixar acórdãos do TJAL que a busca não tem

O `baixar_acordaos_por_processo` não depende da busca de jurisprudência: ele abre o processo na consulta de 2º grau e baixa o PDF, sem login. É preciso já ter o número do processo e a data do julgamento, que o DataJud dá:

```python
import juscraper as jus
import pandas as pd

tjal = jus.scraper("tjal")
faltantes = pd.DataFrame({
    "processo": ["0809656-09.2026.8.02.0000"],
    "data_julgamento": ["04/11/2026"],
    "tipo_decisao": ["acordao"],
})
baixados = tjal.baixar_acordaos_por_processo(faltantes, "tjal")
```

Em 30/12/2026, esse acórdão, que a busca não trazia, veio inteiro, com 8 pedidos ao portal. Testamos um processo só: não sabemos em quantos dá certo. Para muitos processos, use `retomada=`.

## Buscas de jurisprudência em que não achamos falta recente

| Busca         | Julgados recentes                                                                                       | No passado                                                                                                 | Cuidado                                                                                                                                                                  |
|---------------|---------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| TJDFT         | Novembro de 2026: 0 de 12 faltam                                                                        | Março de 2021: 0 de 12                                                                                     |                                                                                                                                                                          |
| TJES          | Novembro de 2026: 0 de 12 faltam; em um, falta a decisão mais nova                                      | Março de 2021: 2 de 12 não apareceram em nenhuma das bases (5% a 45%)                                      | São quatro bases, e o `cjsg` procura em uma por vez (`core`)                                                                                                             |
| TJMG          | Outubro de 2026, na 9ª Câmara Cível: 6 de 41 faltam (7% a 28%), que parecem monocráticas, de outra base | Não medido. Há acórdãos desde 2001, pelo menos, e nenhum em março de 1998                                  | Novembro de 2026 tem um terço de acórdãos a menos que novembro de 2025. Pode ser atraso                                                                                  |
| TJMS          | Novembro de 2026: 0 de 12 faltam                                                                        | Março de 2022: 0 de 12                                                                                     |                                                                                                                                                                          |
| TJPE          | Novembro de 2026: 0 de 10 faltam                                                                        | Publicados em 2021 e 2022: 0 de 12. O mais antigo do acervo é de 1979, e o eletrônico mais antigo, de 2014 |                                                                                                                                                                          |
| TJRJ          | Outubro de 2026: 1 de 10 falta (2% a 40%)                                                               | Março de 2021: 2 de 10 faltam (6% a 51%)                                                                   | Cada linha é um processo, com a data da primeira decisão. As outras estão na coluna `decisoes`                                                                           |
| TJRN          | 10 de novembro de 2026: 0 de 6 faltam                                                                   | Não medido                                                                                                 |                                                                                                                                                                          |
| TJRR          | Novembro de 2026: 0 de 8 faltam                                                                         | Março de 2021: 1 de 6 falta (3% a 56%), de turma recursal                                                  |                                                                                                                                                                          |
| TJSC          | Novembro de 2026: 0 de 8 faltam no 2º grau                                                              | Março de 2021: 0 de 8                                                                                      | As decisões de varas e juizados só entraram em novembro de 2026: pelo comunicado do tribunal, as emitidas desde o dia 25. Filtre `tipo_documento` para comparar períodos |
| TSE           | 20/10 a 20/11/2026: 0 de 24 faltam                                                                      | Março e abril de 2021 e de 2025: 0 de 48                                                                   | Os TREs não foram medidos                                                                                                                                                |
| Falcão, TRT10 | Usado como controle: 0 de 6 faltam. A falta desde meados de novembro está na tabela acima               | Não medido                                                                                                 | Os demais TRTs não foram conferidos pelo número                                                                                                                          |

**TJSP.** O eSAJ continua no ar com as áreas que ainda não passaram ao eproc, e `fonte="ambos"` busca nos dois. As datas de cada área e as contagens estão em [Tribunal que troca de sistema](condutas-dos-sistemas.html.md#tribunal-que-troca-de-sistema-a-busca-antiga-continua-no-ar-com-so-uma-parte-das-decisoes). Não sorteamos decisões do TJSP nesta medição.

**Sem medição.** O TJMT respondia com erro em 27/12/2026. O TJPA não foi testado. No TRF3, a busca respondeu com erro em 6 de 10 pedidos, e não deu para testar se falta decisão.

### Conferir os tribunais do trabalho antes de coletar

No Falcão, um pedido conta os documentos de todos os tribunais num período:

```python
import juscraper as jus

falcao = jus.scraper("falcao")
antes = falcao.contar_por_tribunal(data_juntada_inicio="2025-11-01", data_juntada_fim="2025-11-30")
agora = falcao.contar_por_tribunal(data_juntada_inicio="2026-11-01", data_juntada_fim="2026-11-30")
antes.merge(agora, on="tribunal", suffixes=("_2025", "_2026"))
```

O zero é sinal de que o tribunal parou de entrar na base, e a queda grande pede cuidado. O TRT10 caiu em novembro de 2026 porque parou no meio do mês. Entre novembro de 2025 e novembro de 2026, estes outros volumes mudaram muito, e não sabemos por quê. A data é a da juntada:

| Tribunal   | Tipo         |   2025 |   2026 |
|------------|--------------|--------|--------|
| TRT3       | Monocráticas |  3.915 | 14.542 |
| TRT6       | Monocráticas |  4.173 |  1.227 |
| TRT8       | Monocráticas |  3.734 |  1.068 |
| TRT17      | Monocráticas |  3.497 |  1.698 |

Em novembro de 2025, o TRT16 e o TRT19 não tinham nenhuma monocrática. Contagens de 28/12/2026.

## Consulta de processos

| Consulta                            | O que alcança                                            | O que falta                                                                                                                                                                                                                                                                                                             |
|-------------------------------------|----------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| TJAC, TJAL, TJAM, TJCE, TJMS e TJSP | Só o eSAJ                                                | Os processos do sistema novo no TJAC, no TJAM, no TJCE e no TJSP saem `nao_encontrado`, ou aparecem com a história cortada e “arquivados”. Um aviso diz isso, menos na cópia do TJAC. Ver [a cópia parada](condutas-dos-sistemas.html.md#processo-que-mudou-de-sistema-com-a-copia-parada-como-arquivado) |
| TRF1                                | 1º grau: 0 de 18 processos faltam (até 18%)              | Os de Minas Gerais passaram ao TRF6. No 2º grau, só conferimos 2: o filtro de acesso do portal (Cloudflare) recusou a segunda busca, 3 segundos depois da primeira                                                                                                                                                      |
| TRF5                                | PJe 2.x e, com o extra `captcha`, PJe 1.x: 0 de 5 faltam | Pode faltar o que nunca chegou ao PJe. No DataJud, 263 de 1.000 registros sorteados do TRF5 têm o sistema “Inválido”, quase todos de juizado. Procuramos dois: um não está em nenhum dos dois sistemas, e o outro não está no 2.x (o 1.x não foi consultado)                                                            |
| TRF6                                | 1º grau: 0 de 12 faltam (até 24%)                        | O 2º grau não é coberto                                                                                                                                                                                                                                                                                                 |
| STM                                 | 0 de 10 processos faltam (até 28%)                       |                                                                                                                                                                                                                                                                                                                         |
| TJMG, TJPE e TRF3                   | Não medimos a cobertura                                  | No TJMG, a consulta sai do ar das 23h às 3h. No TRF3, foi recusada (HTTP 403)                                                                                                                                                                                                                                           |

## DataJud e ComunicaCNJ

Para o DataJud, a tabela traz o último mês com pelo menos 60% do volume normal de processos novos. Depois dele, a queda é de envio, e não de ajuizamentos. Para o ComunicaCNJ, traz o primeiro dia medido com pelo menos 30% do volume normal de 2026. Medimos poucos dias por ano, e o volume pode ter subido até seis meses antes.

| Tribunal                                                                                                                                    | DataJud completo até   | ComunicaCNJ com volume desde   |
|---------------------------------------------------------------------------------------------------------------------------------------------|------------------------|--------------------------------|
| TST                                                                                                                                         | nov/2026               | set/2024                       |
| STJ                                                                                                                                         | nov/2026               | mar/2025                       |
| STM                                                                                                                                         | nov/2026               | mai/2025                       |
| TJRJ                                                                                                                                        | ago/2026               | jan/2025                       |
| TJMA                                                                                                                                        | set/2026               | set/2022                       |
| TJMS                                                                                                                                        | set/2026               | set/2024                       |
| TJGO, TJMG                                                                                                                                  | set/2026               | mar/2025                       |
| TJAC, TJRS, TJSC, TJSP                                                                                                                      | set/2026               | jun/2025                       |
| TJMT, TJPR                                                                                                                                  | out/2026               | set/2022                       |
| TJRO                                                                                                                                        | out/2026               | mar/2024                       |
| TJCE, TJSE                                                                                                                                  | out/2026               | set/2024                       |
| TJBA                                                                                                                                        | out/2026               | jun/2025                       |
| TJPA                                                                                                                                        | nov/2026               | set/2022                       |
| TJDFT                                                                                                                                       | nov/2026               | mar/2024                       |
| TJPE                                                                                                                                        | nov/2026               | set/2024                       |
| TJAL, TJRN                                                                                                                                  | nov/2026               | jan/2025                       |
| TJES, TJPB, TJRR                                                                                                                            | nov/2026               | mar/2025                       |
| TJAM, TJPI                                                                                                                                  | nov/2026               | mai/2025                       |
| TJAP, TJTO                                                                                                                                  | nov/2026               | jun/2025                       |
| TJMRS                                                                                                                                       | ago/2026               | jun/2025                       |
| TJMSP                                                                                                                                       | nov/2026               | set/2022                       |
| TJMMG                                                                                                                                       | nov/2026               | mar/2025                       |
| TRF3                                                                                                                                        | out/2026               | set/2022                       |
| TRF1, TRF4                                                                                                                                  | out/2026               | jun/2025                       |
| TRF2, TRF5, TRF6                                                                                                                            | nov/2026               | jun/2025                       |
| TRT1, TRT9                                                                                                                                  | set/2026               | set/2024                       |
| TRT2                                                                                                                                        | set/2026               | mar/2025                       |
| TRT3, TRT4, TRT5, TRT6, TRT7, TRT8, TRT10, TRT11, TRT12, TRT13, TRT14, TRT15, TRT16, TRT17, TRT18, TRT19, TRT20, TRT21, TRT22, TRT23, TRT24 | nov/2026               | set/2024                       |

Nos tribunais em que o DataJud vai até novembro de 2026, esse era o último mês inteiro na data da medição. Três limites valem para todos:

- processos de família, infância, interdição e investigação criminal quase não aparecem no DataJud ([medições](condutas-dos-sistemas.html.md#o-que-falta-no-datajud-nao-e-ao-acaso));
- a Justiça Eleitoral quase não usa o ComunicaCNJ;
- o STF não está em nenhuma das duas bases.

O CNJ, o CJF, o PJeCor (corregedorias) e o SEEU (execução penal) estão no ComunicaCNJ, mas não entre os índices do DataJud que o juscraper consulta.

No TJDFT, o DataJud não serve para o passado: não tinha registro de 35 de 40 processos com decisão de novembro de 2023 (74% a 95%).

## De onde vêm os números

As medições são da equipe do juscraper, feitas pelo próprio pacote, com até 40 pedidos por tribunal, em série e com pausa. A discussão está no [#1588](https://github.com/jtrecenti/juscraper/pull/1588). O começo da base do TJBA, do TJGO e do TJMG vem do [#1568](https://github.com/jtrecenti/juscraper/issues/1568). Quem repetir uma contagem e achar outro número pode avisar numa [issue](https://github.com/jtrecenti/juscraper/issues).
