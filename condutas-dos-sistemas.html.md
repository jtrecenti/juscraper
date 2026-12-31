# O que os sistemas dos tribunais fazem sem avisar

Este texto é para quem usa dados do Judiciário sem programar: pesquisadores, procuradores, gestores públicos, servidores de tribunal e do CNJ. Ele reúne o que a equipe do juscraper encontrou nos sistemas dos tribunais e do CNJ ao longo da manutenção do pacote. Cada caso tem fonte pública (uma *issue* ou um *pull request* no GitHub do projeto), quase sempre com a medição feita no próprio portal.

O foco está nos sistemas, e não nos erros do pacote. Em todos os casos abaixo, o sistema responde como se tudo tivesse dado certo, e os dados vêm incompletos, trocados ou fora do filtro pedido. Ninguém recebe mensagem de erro. Um raspador feito às pressas, para uma pesquisa só, segue rodando e entrega uma planilha que parece completa.

## Antes de começar: dado público não é dado aberto

Quase tudo o que está aqui é **público**: qualquer pessoa pode abrir o portal e ler uma decisão. Isso não quer dizer que seja **aberto**, no sentido de ser possível baixar, contar e comparar com segurança. Para isso, um sistema precisaria, no mínimo:

- usar o mesmo formato de data, de número de processo e de código de tribunal em todas as bases;
- dizer o total exato de resultados, ou avisar claramente quando o número é só um piso;
- responder com erro quando algo dá errado, em vez de devolver uma página vazia com aparência de “nenhum resultado”;
- aplicar o filtro pedido ou recusá-lo, e nunca ignorá-lo em silêncio;
- avisar quando o comportamento muda, com data e descrição;
- oferecer a base inteira para download em lote.

Cada seção abaixo mostra o que acontece quando um desses pontos falta.

### Três termos usados no texto

- **Portal** é o site de consulta do tribunal. **API** é a porta de entrada que um programa usa para fazer a mesma consulta e receber a resposta em formato de dados.
- **Raspador** é o programa que faz as consultas e organiza as respostas numa tabela.
- **Sinal de sucesso** é o código que o sistema manda junto com cada resposta para dizer se a consulta deu certo (o código 200, no padrão da web). Um programa simples confere só esse código.

## 1. Cada sistema fala uma língua

### No DataJud, cada tribunal grava a data de um jeito

**O que o sistema faz.** O DataJud é a base nacional do CNJ com os dados dos processos de todos os tribunais, embora [faltem processos antigos](). Ele recebe a data de ajuizamento como cada tribunal a envia. Alguns tribunais mandam `2020-01-21T10:33:23`, outros `20200121103323`. A base não converte os dois para um formato só, e a busca por período compara as datas como se fossem palavras. Por isso, um filtro “ajuizados em 2020”, escrito no primeiro formato, nunca encontra uma data escrita no segundo.

**Por que passa despercebido.** A consulta responde com sucesso e devolve números plausíveis, ou zero. Não há aviso de que parte da base ficou de fora.

**O efeito na pesquisa.** Processos de BPC (assuntos 6114, 11946 e 11947) ajuizados em 2020:

| Tribunal   |   Filtro escrito como “2020-01-01” |   Total real | Ficou de fora   |
|------------|------------------------------------|--------------|-----------------|
| TRF1       |                              1.306 |       60.855 | 97,9%           |
| TRF2       |                             14.905 |       15.041 | 0,9%            |
| TRF3       |                              0     |       28.063 | 100%            |
| TRF4       |                              0     |       26.021 | 100%            |
| TRF5       |                             24.942 |       71.116 | 64,9%           |
| TRF6       |                             10.799 |       11.33  | 4,7%            |

O viés não é aleatório. Tribunais inteiros desaparecem, e uma comparação entre regiões concluiria que a 3ª e a 4ª Regiões não têm ações de BPC. Quem percebeu o problema foi uma pessoa que usava o pacote para baixar esses processos.

Há ainda um terceiro formato, mais raro: um número que conta os milissegundos desde 1970, como `1474982644000` (27/09/2016). Em 27/12/2026, vinha assim em 5 de 1.000 registros sorteados do TRE-AM e em 1 de 250 do TRF3. Quem lê o ano nos quatro primeiros algarismos encontra 1474.

*Fonte:* [issue #51](https://github.com/jtrecenti/juscraper/issues/51) (fevereiro de 2026); para o terceiro formato, [#1598](https://github.com/jtrecenti/juscraper/pull/1598). O juscraper pergunta pelos dois primeiros formatos ao mesmo tempo.

### No DataJud, o código do tribunal segue o nome do estado

**O que o sistema faz.** O número único do processo traz o código do tribunal. Na Justiça Estadual, ele segue a ordem alfabética do nome do estado, e não a da sigla: 8.11 é o TJMT, 8.12 o TJMS e 8.13 o TJMG. Os processos da Justiça Militar da União (7.01 a 7.12) ficam na base do STM.

**Por que passa despercebido.** Quem monta a tabela de códigos pela sigla consulta a base do tribunal errado, e ela responde, com sucesso, que o processo não existe.

**O efeito na pesquisa.** Processos que existem são dados como inexistentes, e as bases de dois estados se misturam.

*Fonte:* `src/juscraper/aggregators/datajud/mappings.py`, conferido contra cada base.

### Datas: formato, fuso e dias que não existem

**O que os sistemas fazem.**

- **Formato aceito no filtro.** O TJRS e o TJSC só aceitam datas como `13/03/2025`. Em outro formato, a busca volta vazia. O TJRN só aceita `13-03-2025`, com hífen. Em outro formato, o filtro é descartado e a busca volta **sem filtro**.
- **Qual data o filtro usa.** No TJPB, o filtro de data muda de alvo conforme a busca. Com termo de pesquisa, vale a data da ementa, que é a do acórdão do processo. Sem termo, vale a data do próprio documento, que o resultado não mostra, e a data exibida pode ser de outro ano ou vir vazia. Em 25/12/2026, em páginas sorteadas de três meses (de 2019, 2023 e 2025), a data exibida estava dentro do período em todas as 201 decisões da busca com termo. Na busca sem termo, estava fora dele ou vazia em 69 de 120 acórdãos e em 119 de 120 decisões monocráticas. Na busca com data e sem termo, o juscraper traz todas as decisões que o portal devolve, com a data do documento na coluna `data_documento`, que obtém buscando um dia por vez ou abrindo cada decisão ([#1425](https://github.com/jtrecenti/juscraper/pull/1425)). Na busca com termo, o recorte continua sendo o da data da ementa: “dano moral” nas monocráticas de agosto traz as de processos com ementa de agosto, e não as dadas em agosto. No TJPI, o formulário tem um campo chamado só de “Data”, que filtra a publicação, e não o julgamento: em 25/12/2026, “recurso” com esse campo em 29/06/2026 trouxe 25 de 25 decisões publicadas nesse dia, e um dos acórdãos tinha sido julgado na sessão de 19 a 26/06/2026 ([#1454](https://github.com/jtrecenti/juscraper/issues/1454)). O juscraper chama o filtro de `data_publicacao_*`. Na busca de sentenças do eSAJ (TJSP e TJMS), o campo se chama só “Data” e filtra a disponibilização da sentença, que pode vir dias depois da data em que ela foi dada: com esse campo em 17/04/2024, “dano moral” trouxe, no TJSP, 10 de 10 sentenças disponibilizadas nesse dia, das quais uma dada em 10/04 e outra em 15/04 (25/12/2026), e no TJMS, também 10 de 10, uma delas dada em 12/04 (26/12/2026; nove não traziam a data no texto). Quem conta sentenças por mês conta as disponibilizadas no mês. O juscraper chama o filtro de `data_disponibilizacao_*` e traz a data em `data_disponibilizacao` ([#1469](https://github.com/jtrecenti/juscraper/issues/1469)).
- **Uma data em cada base.** O TJES tem um filtro de período só, e a data que ele filtra muda com a base. Nas do PJe, é a da juntada do documento ao processo. Nas bases antigas, é a do julgamento: em 26/12/2026, “dano moral” com o período de março de 2014 trouxe 231 decisões na do Tribunal e 203 na da Turma Recursal, e as 50 primeiras de cada uma tinham sido julgadas no mês (na do Tribunal, 29 delas foram publicadas fora dele). Quem junta as bases com o mesmo período mistura as duas datas. O juscraper chama o filtro de `data_juntada_*` nas bases do PJe e de `data_julgamento_*` nas antigas.
- **Fuso horário.** O TJBA grava toda data às 3h da manhã no horário universal (meia-noite em Brasília). O TJDFT grava o instante exato em horário universal, e uma decisão de 13/11 à noite aparece como 14/11. O STM recorta o dia pelo horário universal, e um ato de 21h a 23h59 em Brasília cairia no dia seguinte (nos 40 dias medidos em 29/11/2026, nenhum documento tinha hora nessa faixa).
- **Data que só um dos sistemas grava.** A busca de jurisprudência do TJRO junta os documentos do PJe e os de um sistema anterior, e só os do sistema anterior trazem a data de publicação. Em 23/12/2026, nos 100 primeiros resultados de “dano moral” de cada tipo de documento, ela vinha em 12 dos acórdãos e em 3 das decisões, todos do sistema anterior, e em nenhuma ementa nem em nenhuma sentença. Nos documentos do PJe, a data falta sem aviso, e quem conta decisões pela data de publicação perde quase todas. O juscraper entrega a data de publicação quando o portal a traz e a deixa vazia nos demais ([#1294](https://github.com/jtrecenti/juscraper/pull/1294)).
- **Dia final de fora.** Na busca das turmas recursais do TJMG no PJe, o filtro deixa de fora o dia final: o período de um dia só volta vazio (25/12/2026). O juscraper envia o dia seguinte.
- **Hora local marcada como UTC.** O DataJud grava a hora dos movimentos com um `Z` no fim (`2025-03-11T14:03:22.000Z`), que quer dizer hora de Londres. Mas, no TJES, ela é a de Brasília: em 28/12/2026, 323 de 324 julgamentos tinham no DataJud a mesma hora que o portal mostra. O programa que converte a hora tira três horas de todos os atos e joga para a véspera os da madrugada. Em amostras de 100 processos do TJSP, do TJBA, do TJMT e do TRT2 (29/12/2026), a hora sem conversão também cai no expediente; no TJRS e no TRF3, a amostra não decide. Nesses, compare alguns atos com o portal antes de usar a hora. O `tabela_movimentos` do juscraper não converte ([#1575](https://github.com/jtrecenti/juscraper/issues/1575)).
- **Precisão.** O TJMT compara o fim do dia até o milésimo de segundo. Um filtro que termina em “23:59:59” deixa de fora o que foi publicado entre 23:59:59,001 e 23:59:59,999.
- **Data do movimento gravada como texto.** No DataJud do TJRN, a data de cada movimento está gravada como texto, e não como data. O filtro por período dos movimentos responde zero, sem erro, embora 473.537 registros de 2º grau e de turma recursal tenham movimento de julgamento (27/12/2026). O juscraper não oferece esse filtro: o problema é de quem escreve a própria consulta.
- **Data da decisão, posterior ao dia em que foi tomada.** Em 5 de 72 decisões do TSE sorteadas no DataJud (7%; IC 95%: 3% a 15%), o movimento de julgamento está datado de 3, 18, 22, 27 e 104 dias depois da data que a busca do tribunal traz. Um acórdão de 19/12/2024 aparece em 02/04/2025, em outro ano (28/12/2026, [#1588](https://github.com/jtrecenti/juscraper/pull/1588)).
- **Data de publicação que falta.** Na busca do TJRS, 1.572.316 das 11.621.966 decisões julgadas de 1950 a 2026 (13,5%) não têm a data de publicação, e o filtro por ela as deixa de fora, sem aviso (27/12/2026, [#1588](https://github.com/jtrecenti/juscraper/pull/1588)). A maior parte é antiga: a busca tinha 1.350.079 decisões julgadas até 2004 e só 2.487 publicadas até aquele ano. O volume fica normal em março de 2005. Para o período anterior, use a data de julgamento. O juscraper avisa quando o filtro por publicação o alcança.
- **Datas impossíveis.**
  - O TJMT registra 2.620 decisões monocráticas antigas com data de publicação 01/01/0001, e elas ficam fora de qualquer recorte de período. O juscraper entrega essa data vazia ([#1175](https://github.com/jtrecenti/juscraper/pull/1175)).
  - O TJPA tem decisões julgadas “no ano 8201” ou “em 2106”, que aparecem em primeiro lugar quando se ordena da mais recente para a mais antiga.
  - O TJDFT não preenche a data de julgamento das decisões monocráticas, e o filtro por essa data as deixa todas de fora, sem aviso. Em 25/12/2026, “dano moral” de 10 a 14/03/2025 trazia 315 acórdãos e nenhuma monocrática pela data de julgamento; pela de publicação, 118 acórdãos e 62 monocráticas ([#1453](https://github.com/jtrecenti/juscraper/issues/1453)). O juscraper avisa e sugere a data de publicação.
  - O TJSC também deixa decisões sem a data de julgamento, e o filtro por essa data não as traz, sem aviso. Em 26/12/2026, eram 340.772 dos 3.966.815 documentos com “direito” no inteiro teor (8,6%), a maioria publicada de 2016 a 2020, e 95 dos 234.289 com “dano moral” na ementa. A data de publicação elas têm, e a busca sem datas as traz nas últimas páginas. Na coleta completa sem datas, o juscraper as busca ali.
  - O TJPA grava a data que falta como 01/01/1970, e o filtro de data deixa essas decisões de fora. Quase todas as decisões monocráticas julgadas desde 2022 estão assim na data de julgamento. A busca só delas, com julgamento em março de 2024, volta vazia. Nas turmas recursais, 2.776 das 2.861 monocráticas que mencionam “dano moral” têm o julgamento em 01/01/1970. A data de publicação falta na maior parte das decisões: dos 1.310 acórdãos do tribunal com “dano moral” julgados em outubro de 2025, nenhum aparece pela data de publicação desse mês. Cada decisão traz também a data do documento, mas a busca não deixa filtrar por ela (sondagem de 18/12/2026). Esse dia sozinho passa do limite de 10.000 resultados que o portal entrega por busca: sem termo de busca, eram 118.505 decisões do tribunal e 136.100 das turmas recursais em 01/01/1970. O juscraper entrega essas datas vazias e baixa o dia em pedaços menores, por relator, órgão julgador e classe ([#1158](https://github.com/jtrecenti/juscraper/pull/1158)).
  - Outros sistemas também gravam, no lugar da data que falta, a data “zero” do programa em que foram feitos, e quem analisa os dados a toma por uma data real.
    - Nos tribunais do eSAJ, essa data é 30/12/1899. O TJMS tinha 61 decisões “julgadas” nesse dia, de processos de 2009 em diante e publicadas de 2010 a 2026, num tribunal criado em 1979. O TJSP tinha 65 sentenças de primeiro grau “disponibilizadas” nesse dia, de processos de 2007 a 2015. Na consulta de processo do TJSP, a condenação e o trânsito em julgado de dois processos de 2011 e 2015 aparecem em 30/12/1899, por último na lista das movimentações, depois da distribuição (21/12/2026).
    - O TJRN grava o mesmo dia nas três datas de 388 decisões vindas do sistema antigo, todas de processos de 2012 em diante.
    - O TJSC grava 01/01/1900 na data de julgamento de 29 decisões de turmas recursais, de processos de 2009 a 2013.
    - No DataJud, 25 processos do TJSP e 3 do TJSC aparecem ajuizados em 30/12/1899 (sondagens de 19 e 20/12/2026, sem termo de busca). Há outros no TJAC (30/12/1899 e 01/01/1970), no TJCE e no TJMG (01/01/1900) e no TJPE (01/01/1970). No TJMG não são poucos: 2.367.482 registros, 6,3% dos que têm data, estão com o ajuizamento em janeiro de 1900 (27/12/2026). No STJ, são 6.393 em dezembro de 1899 (27/12/2026, [#1598](https://github.com/jtrecenti/juscraper/pull/1598)). Nos processos do TJAC, do TJCE e do TJPE consultados no portal do próprio tribunal, a distribuição tem data real, de 2017 a 2021 (21/12/2026): o dia que falta está nos dados enviados ao CNJ, e não no processo.
    - O juscraper entrega essas datas vazias nas buscas de jurisprudência e na consulta de processo do eSAJ e deixa o DataJud como ele vem ([#1175](https://github.com/jtrecenti/juscraper/pull/1175), [#1195](https://github.com/jtrecenti/juscraper/pull/1195)).
  - Nas sondagens de 19 a 21/12/2026, sem termo de busca e com o filtro de data nos dias 01/01/1970, 30/12/1899, 01/01/1900 e 01/01/0001, não apareceu essa data “zero” no STF, no STM, no TJAL, no TJBA, no TJDFT, no TJES, no TJPB, no TJPE, no TJPI, no TJPR, no TJRS, no TJTO, no TJMG nem no Falcão. No TJMG, filtrar o julgamento em 01/01/1900 devolve o erro do banco “ORA-01830”. O TJRJ grava 01/01/0001 num campo (`DtHrMovOrd`) que o juscraper não lê. Não foram medidos o TRF3 (fora do ar nesses dias), o TJRR (que só aceita datas a partir de 2006) nem o JusBR e o PDPJ (pedem login gov.br).
  - O TJSC tem um acórdão do Conselho da Magistratura julgado, segundo o portal, em 09/07/2027.
  - Nas contagens por ano que o TJRS devolve junto com cada busca aparecem julgamentos nos anos 2995 e 2996 e uma publicação em 26/04/2055 (sondagem de 30/11/2026).
  - Na busca de jurisprudência do TJAM, agravos internos e apelações aparecem julgados em 01/06/2004, sempre nesse dia, também em processos de 2024. A data vem assim no HTML da busca. Em 17/12/2026, foram 25 dos 150 resultados das três primeiras páginas de cinco buscas: 11 de 30 em “contrato bancário”, 8 em “dano moral”, 5 em “servidor público”, 1 em “plano de saúde” e nenhum em “tráfico”. Quem baixa o acórdão pelo número do processo e pela data de julgamento recebe o primeiro acórdão do processo a partir de 2004, que pode não ser o daquele julgamento quando o processo tem mais de um. Nos 14 processos com essa data baixados na sondagem, o PDF era o acórdão da linha.
- **Janela máxima.** Os tribunais do eSAJ (TJSP, TJAC, TJAL, TJAM, TJCE e TJMS) só aceitam buscas de até um ano de calendário, e não de 365 ou 366 dias. Num caso do TJAC, uma busca de 2010 a 2016, dividida em blocos de 366 dias, trouxe só o acórdão de 2016: todos os outros blocos foram recusados.
- **Data mínima.** O TJRR só aceita datas a partir de 01/01/2006, no início e no fim do período. Com 31/12/2005, a busca volta a tela de pesquisa em branco, sem mensagem de erro, e quem consulta por programa e não confere a página lê “nenhum resultado”; com 01/01/2006 a 31/01/2006, vem a decisão de 24/01/2006 (21/12/2026). O calendário do portal não deixa escolher a data mais antiga, mas nada avisa quem digita a data ou a manda por programa. O juscraper recusa a data anterior a 01/01/2006 antes de consultar o portal ([#1195](https://github.com/jtrecenti/juscraper/pull/1195)).

**Por que passa despercebido.** “Nenhum resultado” ou “resultados fora do período” parecem respostas legítimas. A data impossível vem num campo preenchido.

**O efeito na pesquisa.** Séries históricas com meses vazios, recortes temporais que não recortam, decisões que somem de qualquer período e perda nas bordas de cada janela.

*Fontes:* [#496](https://github.com/jtrecenti/juscraper/issues/496) (TJRS), [#124](https://github.com/jtrecenti/juscraper/issues/124) (TJRN), [#195](https://github.com/jtrecenti/juscraper/issues/195) (TJPB), [#858](https://github.com/jtrecenti/juscraper/pull/858) (TJMT), [#878](https://github.com/jtrecenti/juscraper/pull/878) (fuso), [#573](https://github.com/jtrecenti/juscraper/pull/573) (TJSC), [#459](https://github.com/jtrecenti/juscraper/pull/459) (eSAJ), [#468](https://github.com/jtrecenti/juscraper/issues/468) (TJAM); TJPA em `src/juscraper/courts/tjpa/client.py` e, para a data 01/01/1970, em [#1138](https://github.com/jtrecenti/juscraper/pull/1138), em que o juscraper passou a avisar quando o filtro de data deixa decisões de fora e a recusar a busca só de decisões monocráticas julgadas a partir de 2023, e em [#1158](https://github.com/jtrecenti/juscraper/pull/1158), em que passou a entregar essas datas vazias e a baixar o dia em pedaços; para 30/12/1899, 01/01/1900 e 01/01/0001 no eSAJ, no TJRN, no TJSC e no TJMT, [#1175](https://github.com/jtrecenti/juscraper/pull/1175); para a data mínima do TJRR e a consulta de processo do eSAJ, [#1195](https://github.com/jtrecenti/juscraper/pull/1195).

### Quantos resultados cabem numa página, e qual é a primeira

**O que os sistemas fazem.**

- **Tamanho da página.** No mesmo sistema eSAJ, o TJAM mostra 10 acórdãos por página e o TJMS 100. O TJPR mostra sempre 50, qualquer que seja o número pedido, mas calcula o link “última página” com o número pedido: com 10, aponta para 480 páginas, das quais 384 vêm vazias. O formulário do TJSC oferece 10, 25, 50 ou 100, mas o servidor atende a pedidos de 500 (30/12/2026), e só no campo que a própria tela usa (`selTamanhoPagina`): o número mandado em outro campo é ignorado, sem erro, e vêm 10 (26/12/2026). No TRF2 e no TRF4, que usam o mesmo eproc, o formulário também para em 100, e o servidor atende a pedidos de 500 e de 1.000 (26/12/2026). A base de processos do CNJ (PDPJ) entrega 100 quando se pedem 5. O STM entrega até 200: quem pede 500 recebe 200, sem aviso, e quem segue pedindo de 500 em 500 perde as decisões 201 a 500 de cada bloco (medido em 25/12/2026).
- **Texto da contagem.** O resumo muda com o número. A consulta antiga do TJPE escrevia “1 documento encontrado”, o detalhe de processo do PJe (família TRF) escreve “1 resultados encontrados” e o STM, “de 1 documentos”. Um programa que só reconhece o plural dá a busca de um resultado como vazia (TJPE, 01/12/2026).
- **Numeração.** A API do TJDFT conta as páginas a partir de zero. Quem pede “a página 1” recebe os resultados 11 a 20 e nunca vê os 10 primeiros, justamente os que o próprio portal considera mais relevantes.

**Por que passa despercebido.** A primeira página vem certa, e o total de páginas parece plausível.

**O efeito na pesquisa.** No TJAM, quem supunha 20 por página baixava metade das páginas (140 de 280). No TJDFT, uma busca por “anticrese” trazia 10 decisões de 29.

*Fontes:* [#824](https://github.com/jtrecenti/juscraper/pull/824) (eSAJ), [#356](https://github.com/jtrecenti/juscraper/pull/356) (TJPR), [#601](https://github.com/jtrecenti/juscraper/pull/601) (TJDFT); PDPJ em `src/juscraper/aggregators/pdpj/client.py`.

### Valores de filtro com maiúscula, acento ou sigla

**O que os sistemas fazem.**

- **TJRN.** O portal distingue maiúsculas e minúsculas nos filtros: “Monocraticas” dá zero, mesmo com 83.270 resultados para “dano moral” sem o filtro.
- **TJAP.** O filtro de votação “Unanime”, sem acento, trazia os mesmos acórdãos de “Maioria”.
- **TRF3.** “1A. SEÇÃO” dá zero, e “1A” encontra.
- **Falcão (Justiça do Trabalho).** A classe escrita por extenso, em vez da sigla, dá zero. A sigla do tribunal, a da classe, a prioridade e a fase só valem com as maiúsculas do site (“trt1”, “rot”, “idoso” e “co” dão zero); o relator e o órgão aceitam qualquer caixa, mas não a falta de acento: “Emerson José Alves Lage” trazia 12 acórdãos de “dano moral” juntados em 04/03/2024, e “Emerson Jose Alves Lage”, nenhum. As listas que o site mostra ao lado da busca nem sempre têm tudo: a de relatores traz 600 nomes em acórdãos, que somam 10,4 dos 12,7 milhões, e a de prioridades para em 30; nas decisões monocráticas, o TST aparece com zero, e a busca filtrada por ele passa das 10.000 (26/12/2026). O juscraper confere o nome nessas listas e só recusa o que falta na que soma a coleção inteira.
- **ComunicaCNJ.** A sigla em minúsculas dá zero: “tjsp” em 03/11/2026 com “resolucao” trazia 0, e “TJSP” passa das 10.000. A sigla que não está na lista do site, como “STF” ou “TRE-PB”, dá HTTP 500 com “O sistema está muito ocupado”, que parece uma falha passageira (26/12/2026). O juscraper confere a sigla na lista antes da busca.
- **TJRO.** Um campo de filtro deixou de funcionar sem aviso: “alimentos” voltava zero até o filtro passar a usar outro nome interno do campo, e então passou a trazer 6.578. O número do processo só encontra o processo escrito só com os dígitos: com pontos e traço, como o número aparece em qualquer lugar, dá zero (17/12/2026). A classe ia num campo que procura cada palavra separadamente. Nele, “APELAÇÃO CÍVEL” trazia 1.944 das 2.029 ementas de “dano moral” em março de 2025, com os recursos inominados cíveis junto. No campo exato, eram 683, todas apelações, e só com a classe em maiúsculas. O relator repetia o mesmo comportamento: no campo que procura cada palavra, “ROBERTO GIL DE OLIVEIRA” trazia 221 resultados (o mesmo total de buscar só “OLIVEIRA”, incluindo “OSNY CLARO DE OLIVEIRA JUNIOR”), contra 207 no campo exato, que também zera fora de maiúsculas (19/12/2026). O campo próprio de busca exata do portal zera qualquer busca (0 contra as 2.029), enquanto o termo entre aspas traz 1.198 (19/12/2026). O juscraper envia classe e relator nos campos exatos em maiúsculas e põe o termo entre aspas na busca exata.
- **TJPI.** O tipo de decisão só filtra com acento: “Decisao Terminativa” dá zero, e “Decisão Terminativa” traz 1.812 de 5.001 (17/12/2026).
- **TJMG.** A busca das turmas recursais no PJe diferencia o acento do termo: “usucapião” encontra uma decisão, e “usucapiao”, nenhuma. As outras buscas do mesmo portal ignoram o acento (24/12/2026).
- **TJPA.** O tipo de decisão e a origem também só filtram com acento, mas aceitam maiúsculas: “decisao monocratica” dá zero, e “Decisão Monocrática” traz as 10.000 decisões que o portal mostra para “dano moral” no tribunal; “turmas recursais”, sem o resto do nome, também dá zero (18/12/2026). O catálogo de filtros que o próprio portal publica não está padronizado: nos relatores de uma mesma origem há nomes iguais que só diferem por um espaço no fim (“EVA DO AMARAL COELHO” e “EVA DO AMARAL COELHO “); as 210 classes vêm em minúsculas e sem acento, enquanto a faceta da busca as traz com acento (“198 - apelação cível”); e os assuntos são exatamente 250, o que sugere corte da lista (20/12/2026). A busca, por sua vez, compara o relator, o órgão julgador e a classe com o valor exato do catálogo: “ezilda pastana mutran”, em minúsculas, dá zero, e “EZILDA PASTANA MUTRAN” traz as decisões; a classe aceita maiúsculas, mas não a falta de acento nem o código que a faceta da busca põe na frente (“198 - apelação cível” dá zero). E cada grafia é um valor à parte: “apelação cível” traz 203.085 decisões, e “apelacao civel”, outras 6.689; “EVA DO AMARAL COELHO”, 7.603, e o mesmo nome com espaço no fim, outras 184. Os assuntos de fato estão cortados: são os 250 primeiros em ordem alfabética (o último começa por “a”), e a busca filtra também pelos que ficam fora deles (“indenização por dano moral” passa das 10.000 decisões). Nenhum desses filtros aceita mais de um valor: a lista dá HTTP 400 (24/12/2026). O juscraper lê o catálogo antes da busca e leva o nome digitado ao valor dele, recusando o que está fora; o assunto vai como foi escrito ([#1186](https://github.com/jtrecenti/juscraper/issues/1186)).
- **STF.** No portal de processos, a sigla da classe só vale com as maiúsculas e minúsculas do tribunal: “RCL 53688” responde “Processo não encontrado”, e “Rcl 53688” abre o processo. O mesmo acontece com Pet, Inq e RvC (23/12/2026). Na busca de jurisprudência, a sigla fora dessa grafia dá zero: em 25/12/2026, “pejotização” tinha 3.438 decisões monocráticas em “Rcl” e nenhuma em “RCL”. O juscraper aceita a sigla em qualquer caixa, escreve-a como o portal exige e recusa na busca a que não existe.
- **STM.** A lista de filtros mostra alguns assuntos com aspas, como `"LAVAGEM" OU OCULTAÇÃO DE BENS`. Escolhido assim, inclusive pelo link da própria lista, o filtro dá zero; o servidor só o entende com as aspas marcadas por uma barra antes de cada uma (17/12/2026: 10 processos e 3 acórdãos).
- **O mesmo nome em duas grafias.** O filtro compara letra por letra, e a mesma classe foi gravada de mais de um jeito. No TJRN, “dano moral” no inteiro teor, de 2015 a 2020, dava 7.733 decisões com “Apelação Cível” (o SAJ, o sistema antigo) e 5.682 com “APELAÇÃO CÍVEL” (o PJe); “apelação cível” dava zero. As listas do formulário só trazem parte dos nomes do SAJ. No TJES, 22 das 79 classes do 2º grau aparecem em duas grafias, como “Recurso Inominado Cível” e “RECURSO INOMINADO CÍVEL”, e a lista de cada filtro para em 100 nomes. No TJRO, quatro magistrados aparecem com e sem acento. No STM, “CLAUDIO PORTUGAL DE VIVEIROS” e “CLÁUDIO PORTUGAL DE VIVEIROS” são duas opções, e cinco relatores do acórdão estão no menu também com espaço sobrando, em 1 ou 2 documentos cada um (26/12/2026). No TSE, a mesma classe tem mais de uma sigla, e o filtro do portal é pela sigla: das 92 consultas julgadas em 2020, 59 estão em “CTA” e 33 em “CtaEl” (26/12/2026). O juscraper confere o nome nas listas antes da busca; quando ele casa com mais de uma grafia, manda todas, ou levanta erro com elas onde o portal aceita um nome só.

**Por que passa despercebido.** Zero é uma resposta possível, e a busca por uma só das grafias traz um número que parece completo.

**O efeito na pesquisa.** Recortes vazios ou trocados, sem nenhuma indicação de que o filtro não foi entendido.

*Fontes:* [#733](https://github.com/jtrecenti/juscraper/pull/733) (TJRN), [#512](https://github.com/jtrecenti/juscraper/pull/512) (TJRO), [#1127](https://github.com/jtrecenti/juscraper/pull/1127) (TJRO, TJPI e STM), [#1154](https://github.com/jtrecenti/juscraper/pull/1154) (TJRO, classe e termo exato), [#1165](https://github.com/jtrecenti/juscraper/pull/1165) (TJRO, relator no campo exato e termo exato entre aspas), [#1138](https://github.com/jtrecenti/juscraper/pull/1138) (TJPA), [#1449](https://github.com/jtrecenti/juscraper/issues/1449) (STF, busca de jurisprudência), [#1520](https://github.com/jtrecenti/juscraper/pull/1520) (as duas grafias no TJRN, TJES, TJRO e STM); TRF3 e Falcão nos schemas e clientes de cada um em `src/juscraper/`; TJAP no schema do raspador, retirado em dezembro de 2026 ([#279](https://github.com/jtrecenti/juscraper/issues/279)).

### A mesma turma com e sem o zero

**O que o sistema faz.** No Falcão, o TRT3 (Minas Gerais) escreve as nove primeiras turmas com um zero na frente, “05ª Turma”. Os outros tribunais que as numeram escrevem “5ª Turma”. O filtro de órgão julgador trata os dois nomes como órgãos diferentes. O TRT5, o TRT6, o TRT14, o TRT19, o TRT20 e o TRT21 escrevem por extenso, como “Quinta Turma”.

**Por que passa despercebido.** “5ª Turma” traz muitos acórdãos, de vários tribunais, e nada diz que o TRT3 ficou de fora.

**O efeito na pesquisa.** Na lista do site em 26/12/2026, a “05ª Turma” do TRT3 tinha 99.340 acórdãos, e as nove turmas com zero, 909.060. Quem compara a 5ª Turma entre tribunais perde o TRT3 inteiro; quem filtra o TRT3 pela “5ª Turma” recebe zero.

*Fonte:* lista de órgãos do próprio site ([#1470](https://github.com/jtrecenti/juscraper/issues/1470)). No juscraper, `orgao_julgador="5ª Turma"` leva as duas grafias, e `"05ª Turma"`, só a do TRT3. Conferido no portal em 29/12/2026 ([#1539](https://github.com/jtrecenti/juscraper/issues/1539)): a “5ª Turma”, com “dano moral” e juntada de 04 a 08/03/2024, deu 417 acórdãos, e a mesma busca só no TRT3, que antes daria zero, 86. A página 1 da “1ª TURMA”, no TRT3 e no TRT18, trouxe as duas grafias. Os nomes por extenso precisam ser pedidos à parte, como em `["5ª Turma", "Quinta Turma"]`.

### O mesmo assunto com vários nomes

**O que o sistema faz.** No buscador de jurisprudência do eproc do TJSP, o mesmo tema aparece na lista de assuntos com nomes diferentes. A inscrição indevida em cadastro de devedores, por exemplo, está em “Inclusão Indevida em Cadastro de Inadimplentes”, no mesmo nome seguido de “(Direito Civil)” ou de “(Direito Bancário)” e em “Inclusão Indevida no Cadastro de Inadimplentes (Contratos Bancários)”. Cada decisão conta só no nome em que o processo foi cadastrado, e o portal não liga um nome ao outro. Também há nomes que só mudam nas maiúsculas, como “Indenização por dano moral” e “Indenização por Dano Moral”.

**Por que passa despercebido.** O filtro por um dos nomes funciona e traz milhares de decisões, todas do tema certo. Nada na página diz que há outras em um nome parecido.

**O efeito na pesquisa.** Quem filtra por um nome só perde as decisões dos demais, e a perda pode não ser ao acaso: o complemento indica o ramo do Direito ou o tipo de contrato. Em 23/12/2026, as decisões de primeiro grau com “dano moral” ou “danos morais” eram 514.950, de 31/03/2025 a 22/12/2026, e foi preciso juntar 10 nomes para reunir as 19.336 sentenças sobre negativação e protesto indevidos. Antes de filtrar, vale ler a lista inteira de assuntos da busca e registrar quais nomes entraram.

*Fontes:* medição de 23/12/2026 e respostas gravadas em `tests/tjsp/samples/`. No juscraper, `listar_facetas_eproc()` mostra os nomes com as contagens, `assunto_eproc` aceita vários de uma vez, e os que só mudam nas maiúsculas, nos acentos ou nos espaços vão juntos.

### Codificação de caracteres

**O que os sistemas fazem.** O eSAJ declara um padrão de acentuação e envia outro: o travessão chega como um caractere de controle invisível. No TJBA, o mesmo acontece com o travessão e as aspas curvas nas decisões que vieram do SAJ, o sistema anterior: em 25/12/2026, em 117 de 381 ementas de uma amostra. Nas do Projudi, das Turmas Recursais, é raro (4 de 797). O TJSC também declara um padrão e envia outro: na busca de 25/12/2026 pelas decisões gravadas com a data 01/01/1900, os travessões da ementa vieram como controles. Em uma página de cada um, consultada no mesmo dia, o TJGO, o eproc do TJSP e o TRF6, que declaram o mesmo padrão, não os trouxeram. No PJe, a página do processo vem num padrão e as movimentações carregadas depois vêm em outro, e “petição” vira “petiÃ§Ã£o” da segunda página em diante. As ementas do TJBA, e cerca de uma em cada dez do eSAJ, trazem espaços especiais, diferentes do espaço comum. No caminho inverso, o TJPR lê o termo de busca num padrão antigo de acentuação (ISO-8859-1), sem dizer qual espera; no padrão atual da web (UTF-8), o termo chega trocado: “homicídio” vira “homicÃ­dio” e dá zero, e “tributário” trazia 6 decisões, de 126.642 (19/12/2026). Aspas curvas (“ ”) e travessão (–), que os editores de texto põem no lugar das aspas retas e do hífen, ficam fora do padrão antigo, e o portal os ignora: “dano moral coletivo” entre aspas retas traz a expressão exata, 487 decisões; entre aspas curvas, as palavras soltas, 2.112 (22/12/2026).

**Por que passa despercebido.** O texto vem quase todo legível.

**O efeito na pesquisa.** A busca por palavra falha: “art. 14” com espaço comum não encontra “art. 14” com o espaço especial; no TJPR, a busca com acento voltava vazia ou quase, e a busca entre aspas curvas não buscava a expressão.

*Fontes:* [#291](https://github.com/jtrecenti/juscraper/issues/291) (PJe), [#731](https://github.com/jtrecenti/juscraper/pull/731); eSAJ em `src/juscraper/courts/_esaj/parse.py`; TJBA e TJSC, em medições de 25/12/2026. O juscraper devolve o travessão, as aspas e o espaço comum em todos os tribunais (“Texto na saída” do `CONTRIBUTING.md`); [#1151](https://github.com/jtrecenti/juscraper/issues/1151) e [#1153](https://github.com/jtrecenti/juscraper/pull/1153) (TJPR, em que o juscraper passou a enviar o termo no padrão que o portal lê, com aspas retas e hífen no lugar das curvas e do travessão).

### O número do processo em formatos diferentes

**O que os sistemas fazem.** O número do processo tem um padrão nacional desde 2008, o número CNJ (`0040308-32.2008.8.08.0024`), mas cada sistema o entrega de um jeito.

- **TJRS.** O número vem só com os dígitos, sem pontos nem traços (`50517078820228210001`, que é `5051707-88.2022.8.21.0001`). Eram assim todas as 40 decisões das buscas gravadas para os testes do juscraper e as 20 das duas primeiras páginas de “dano moral” consultadas ao vivo em dezembro de 2026.
- **TJES, base antiga do Tribunal.** O campo do número junta, separados por uma barra vertical, o número anterior ao CNJ e o CNJ (`024.08.040308-2 | 0040308-32.2008.8.08.0024`) e, em parte das decisões, outros números: um segundo CNJ, o do inquérito, o de origem ou um número sem formato reconhecível (`0008914-90.2016.8.08.0035 | 2333`). Em 21/12/2026, das 326.849 decisões da base, 175.684 traziam só o CNJ, 147.875 o número antigo e o CNJ, e 3.290 outras combinações; todas traziam ao menos um CNJ, e 74 traziam dois.
- **TJES, base antiga da Turma Recursal.** O número do processo vem só com dígitos e sem os zeros à esquerda (`145275020158080545`, que é `0014527-50.2015.8.08.0545`), misturado a números antigos dos Juizados, de 14 dígitos e sem CNJ (`17320118831275`), e a números com o dígito verificador errado. Passa despercebido porque o número parece completo; na pesquisa, o cruzamento pelo número com outras tabelas perde a linha, sem erro. Em 18/12/2026, de 2.355 números distintos em buscas com 16 termos, 2.013 eram CNJ sem os zeros (de 14 a 19 dígitos), 333 eram números antigos e 9 traziam o dígito errado. O juscraper completa os zeros só quando o número completado é do TJES (`8.08`) e o dígito verificador confere; os demais saem como vieram ([#1147](https://github.com/jtrecenti/juscraper/pull/1147)).
- **TJGO.** Nas decisões mais antigas da busca de jurisprudência, o número vem com ponto no lugar do hífen (`5447441.46.2017.8.09.0051`, que é `5447441-46.2017.8.09.0051`). Em 25/12/2026, na busca por “recurso”, eram assim as 197 decisões conferidas, cíveis e criminais, publicadas em junho e dezembro de 2019 e em maio de 2020; nas conferidas de agosto de 2020 em diante, o número vinha com hífen. A busca não trouxe nenhuma decisão anterior a junho de 2019.
- **Decisões anteriores ao CNJ.** No STM, no TJDFT, no TJMT (Turmas Recursais), no TJPR, no TJRN, no TJSC (Turmas de Recursos) e no TRF4, decisões antigas vêm só com o número que o processo tinha antes do padrão, como `2008.01.034516-7` (STM), `20151010074516APC` (TJDFT, com a sigla da classe), `396/2007` (TJMT) e `20120028287` (TJRN), sem o CNJ em nenhum outro campo. O TJPR chega a encaixar o número antigo `1196654-2/01` na máscara do CNJ, como `0000000-01.1966.5.4-.2/01`.

**Por que passa despercebido.** O número aparece, e parece completo.

**O efeito na pesquisa.** Quem cruza tabelas de fontes diferentes pelo número do processo perde, sem erro, as linhas em que o número veio em outro formato; quem procura um processo pelo número formatado não o acha. O juscraper entrega o número no formato CNJ quando o sistema traz o CNJ (no TJRS, só com os dígitos; na base antiga do TJES, junto de outros números, que vão para uma coluna à parte, `numero_antigo`) e o número anterior ao CNJ como o sistema o manda.

*Fontes:* [#1146](https://github.com/jtrecenti/juscraper/pull/1146) (TJRS), [#1147](https://github.com/jtrecenti/juscraper/pull/1147) (Turma Recursal do TJES), [#1200](https://github.com/jtrecenti/juscraper/pull/1200) (base antiga do Tribunal do TJES e as decisões anteriores ao CNJ) e [#1421](https://github.com/jtrecenti/juscraper/pull/1421) (TJGO).

## 2. Números que não são o que parecem

### “10.000” no DataJud quer dizer “pelo menos 10.000”

**O que o sistema faz.** Por padrão, o DataJud para de contar em 10.000 e responde `{"value": 10000, "relation": "gte"}`, que significa “pelo menos 10.000”. O total exato só vem se a consulta pedir expressamente.

**Por que passa despercebido.** 10.000 parece um número de verdade, e o “pelo menos” fica num campo técnico ao lado.

**O efeito na pesquisa.** No TRF4, a contagem de processos de BPC dizia 10.000. O total real era **509.395**, cinquenta vezes mais. Qualquer dimensionamento feito com esse número (força de trabalho, custo, amostra) erra na mesma proporção.

*Fonte:* [issue #51](https://github.com/jtrecenti/juscraper/issues/51). O juscraper sempre pede o total exato.

### No DataJud, a classe de cima não traz as de baixo, e o total conta registros

**O que o sistema faz.** As classes e os assuntos do CNJ formam uma árvore, dos mais gerais aos mais específicos. O DataJud guarda em cada processo só os códigos que o tribunal registrou, e o filtro compara o código exato: pedir um código geral não traz os processos registrados nos específicos. Além disso, cada resultado é um registro, um por grau em que o processo tramitou, e não um processo.

**Por que passa despercebido.** O zero, ou o número pequeno, é uma resposta possível, e quem usa a árvore no site do CNJ espera que o ramo inclua os seus galhos. O total vem com o nome de “processos” em quase toda descrição.

**O efeito na pesquisa.** No TJAC, em 26/12/2026, a classe 1107 dava 0 registros, e a 7, abaixo dela, 66.446. O assunto 6220 dava 762, e o 7779, abaixo dele, 15.371, sem nenhum registro com os dois. No TRF6, 15 números de processo correspondiam a 23 registros.

Contar um registro por grau também não basta, porque o mesmo processo pode ter vários no mesmo grau. No TJAL, isso acontecia com 51 de 262 processos (19%; IC 95%: 15% a 25%), alguns com cinco registros. Em 27/12/2026, a repetição aparecia ainda no TJRJ (12 de 351), no TRF5 (10 de 383), no TRT11 (4 de 254) e no TJMG (6 de 343). Isso é possível porque parte dos registros tem a classe e o órgão no identificador, além do grau e do número.

*Fonte:* medições de 26/12/2026 ([#1470](https://github.com/jtrecenti/juscraper/issues/1470)) e, para a repetição no mesmo grau, de 27/12/2026, em processos com comunicação publicada ([#1598](https://github.com/jtrecenti/juscraper/pull/1598)). O juscraper não abre a árvore: liste os códigos específicos, uma busca por classe ou vários em `assunto`. Para contar processos, conte os números distintos de `listar_processos`; para contar por grau, os pares distintos de número e grau.

### O atraso do DataJud parece queda de ajuizamentos

**O que o sistema faz.** Cada tribunal envia os seus processos ao DataJud no seu ritmo, e alguns estão meses atrasados. A base responde com o que recebeu e não diz até que mês o envio está completo. Registros por mês de ajuizamento, em 27/12/2026:

| Tribunal   |   Out/2025 |   Ago/2026 |   Set/2026 |   Out/2026 | Última atualização de um registro   |
|------------|------------|------------|------------|------------|-------------------------------------|
| TJSP       |    481.462 |    285.559 |    264.09  |      0     | 26/10/2026                          |
| TJRJ       |    158.329 |    132.478 |      5.049 |    123     | 13/11/2026                          |
| TJRS       |    157.502 |    157.071 |    131.134 |    205     | 09/11/2026                          |
| TRT2       |     65.91  |     67.922 |     66.736 |     93     | 30/11/2026                          |
| TJGO       |     91.642 |     91.865 |    135.745 |     16.375 | 10/12/2026                          |
| TJMA       |     54.303 |     49.857 |     46.356 |      9.603 | 10/11/2026                          |

O atraso também pode ser só de uma parte. No TJPR, o DataJud mostrava 127 processos de 2º grau e de turma recursal com julgamento de 03 a 20/11/2026, e os 43 sorteados eram todos do sistema novo do tribunal. A busca de jurisprudência do TJPR tinha 93.750 decisões de outubro e novembro.

**Por que passa despercebido.** Os números caem, mas não somem de uma vez, e a base não avisa. A data da última atualização também engana: o TJGO tinha registro atualizado em dezembro, e outubro já estava incompleto.

**O efeito na pesquisa.** Um gráfico de processos novos por mês mostra uma queda no fim da série que não aconteceu. Compare os últimos meses com os mesmos meses do ano anterior e corte a série antes da queda.

*Fonte:* contagens de 27 e 28/12/2026 ([#1588](https://github.com/jtrecenti/juscraper/pull/1588)). O último mês completo de cada tribunal está em [Cobertura por tribunal](cobertura-por-tribunal.html.md#datajud-e-comunicacnj). O juscraper devolve a contagem como o DataJud a dá.

### O que falta no DataJud não é ao acaso

**O que o sistema faz.** O DataJud é descrito como a base de todos os processos, mas parte deles não está lá, e a falta se concentra em alguns assuntos e tribunais.

- **Família, infância, interdição e investigação criminal.** Procuramos no DataJud os processos com comunicação publicada no ComunicaCNJ em setembro de 2026. Os desse grupo quase nunca estavam; os demais, quase sempre. A causa provável é o segredo de justiça, que não conferimos processo a processo.

| Tribunal   | Ausentes nesse grupo   | Ausentes entre os demais, sem contar precatórios   |
|------------|------------------------|----------------------------------------------------|
| TJRR       | 47 de 48               | 6 de 163                                           |
| TJAM       | 54 de 60               | 3 de 207                                           |
| TJDFT      | 47 de 53               | 7 de 242                                           |
| TJCE       | 57 de 67               | 23 de 200                                          |
| TJPE       | 28 de 34               | 14 de 235                                          |
- **Justiça Militar.** Dos processos com comunicação em setembro de 2026, faltavam no DataJud 137 de 277 no STM (IC 95%: 44% a 55%), 124 de 282 no TJMMG (38% a 50%) e 107 de 261 no TJMRS (35% a 47%). Dos inquéritos policiais militares, faltavam quase todos: 48 de 52 no STM, 42 de 43 no TJMMG e 74 de 77 no TJMRS.
- **Precatórios, em alguns tribunais.** Faltavam 50 de 50 no TJRR, 11 de 11 no TJAL, 5 de 5 no TJRN e 7 de 11 no TJAM. No TRT22, faltava 1 de 28. Não sabemos se os tribunais deixam de enviá-los.
- **TRE-DF.** O índice tem 5.546 registros, e faltavam 24 dos 25 processos com comunicação no ComunicaCNJ, 16 deles prestações de contas anuais. Não sabemos por quê.
- **O passado do TJDFT.** O índice do tribunal tem 870.679 registros. De 40 processos com decisão publicada em novembro de cada ano na busca do próprio TJDFT, não tinham registro nenhum no DataJud 35 em 2023, 32 em 2024, 30 em 2025 e 9 em 2026. Os 40 são os primeiros da lista, e não um sorteio.

Um sinal ajuda a reconhecer esses processos em alguns tribunais que usam o eproc: a comunicação vem sem o link do documento. Em setembro de 2026, no TJRS, faltavam no DataJud 48 de 49 processos com comunicação sem link e nenhum dos 251 com link. No TRF4, eram 28 de 30 e 1 de 270; no TJSC, 23 de 24 e 1 de 274; no STM, 129 de 132 e 8 de 145. Em outros tribunais, a falta de link não quer dizer nada: no TJAM, nenhuma das comunicações conferidas tinha link.

**Por que passa despercebido.** A consulta pelo número responde que não achou nada, e a contagem do tribunal parece plausível.

**O efeito na pesquisa.** Não dá para contar ações de família ou inquéritos pelo DataJud nesses tribunais. No TJDFT, uma série feita com ele cresce de 2023 a 2026 (3.603 processos ajuizados em novembro de 2023 e 40.912 em novembro de 2026) sem que o tribunal tenha recebido tantos processos a mais.

*Fonte:* amostras de até 300 comunicações por tribunal, seguidas e concentradas em poucos órgãos, por isso menos precisas que um sorteio, também nos intervalos de confiança (27 e 28/12/2026, [#1588](https://github.com/jtrecenti/juscraper/pull/1588) e [#1598](https://github.com/jtrecenti/juscraper/pull/1598)). O juscraper devolve os registros que o DataJud tem.

### Registros vazios, e sistemas com o nome trocado

**O que o sistema faz.** Parte dos registros do DataJud vem sem número de processo, sem grau e sem data. No TJSP, eram 4.997.671 de 76.102.235 (6,6%) em 27/12/2026; no TJPE, 38.083 de 6.911.921; no TJMG, 13.451 de 37.701.699. Outros têm número, mas nenhum movimento: 161.888 de 448.067 no TRT16 (36%) e 462.623 de 3.202.659 no TJES (14%).

O registro vazio ainda guarda o número do processo no identificador interno, que a busca por número não lê. De 77 processos do TJSP que essa busca não achou, 6 estavam na base assim (27/12/2026).

Há também registros que o tribunal não atualiza há anos. Em 27/12/2026, a última atualização era de 2024 ou antes em 62% dos registros do TJTO, 54% dos do TJMG e do TRF2, 52% dos do TJAL e 46% dos do TJSP. A base não distingue o processo encerrado do que andou sem que o tribunal mandasse a novidade.

O campo que diz em que sistema o processo corre também erra. No TRF6, 3.829.380 dos 4.746.512 registros dizem “Projudi”, e os 12 processos sorteados estavam no eproc. No STM, os 250 registros sorteados em 28/12/2026 também diziam “Projudi”. No TJAM, 4.863.156 dos 4.939.847 dizem “Eproc”, e os processos correm no Projudi.

**Por que passa despercebido.** O registro vazio entra no total do tribunal e não aparece em nenhuma busca por número, grau ou data. O registro sem movimento parece o de um processo parado, e o nome do sistema vem preenchido, como um dado qualquer.

**O efeito na pesquisa.** No TJSP, o total do tribunal e a soma dos processos por ano diferem em cinco milhões. Quem mede processos parados pela falta de movimento erra: no TJAC, um processo sem nenhum movimento no DataJud tinha 221 no portal do tribunal e estava arquivado desde 2017.

*Fonte:* contagens de 27/12/2026 ([#1588](https://github.com/jtrecenti/juscraper/pull/1588); identificador interno e última atualização em [#1598](https://github.com/jtrecenti/juscraper/pull/1598)). O juscraper deixa o DataJud como ele vem.

### “Publicação” no DataJud que não é publicação no diário

**O que o sistema faz.** O DataJud registra os andamentos com os códigos do CNJ. O código 92, “Publicação”, nem sempre quer dizer que o ato saiu no diário eletrônico; para isso há outro, o 1061, “Disponibilização no Diário da Justiça Eletrônico”. Procuramos no ComunicaCNJ seis processos por tribunal com um dos dois códigos entre 03 e 27/11/2026:

- **TJGO.** Nenhum dos seis tinha comunicação a até cinco dias da data. Todos traziam só o código 92, em vários casos no dia de uma audiência ou decisão. A explicação provável é o ato publicado na própria audiência.
- **TJBA.** Também nenhum dos seis, embora trouxessem os dois códigos, todos com a data de 03/11/2026. Não sabemos por quê.
- **TJTO, TJES e sete tribunais do trabalho (TRTs 4, 9, 15, 17, 20, 23 e 24).** Faltava a comunicação próxima em 3 de 6 no TJTO, 2 de 6 no TJES e 8 de 42 nos do trabalho. No TJES e nos do trabalho, eram todos de 2º grau. Podem ser pautas de julgamento, o que não conferimos.

Todos esses processos tinham comunicações em outras datas.

**Por que passa despercebido.** O nome do andamento é “Publicação”, e a data vem preenchida.

**O efeito na pesquisa.** Quem mede o tempo entre a decisão e a publicação, ou conta publicações por mês, mistura atos de naturezas diferentes. Com seis processos por tribunal, a medição mostra que o problema existe, e não o tamanho dele.

*Fonte:* consultas de 27/12/2026 ([#1598](https://github.com/jtrecenti/juscraper/pull/1598)). O juscraper entrega os andamentos com o código e o nome que o DataJud traz.

### No ComunicaCNJ, a primeira comunicação não é o começo da cobertura

**O que o sistema faz.** O ComunicaCNJ reúne as comunicações processuais dos tribunais, que passaram a enviá-las em datas diferentes e, muitas vezes, aos poucos. O TJSP tem comunicações desde agosto de 2023, mas quase todas são de meados de 2025 em diante. Comunicações do TJSP em algumas quartas-feiras:

|   13/03/2024 |   12/03/2025 |   07/05/2025 |   11/06/2025 |   18/11/2026 |
|--------------|--------------|--------------|--------------|--------------|
|            0 |            0 |       21.276 |      186.889 |      257.467 |

Há mais cinco limites:

- **A Justiça Eleitoral quase não está lá.** De seis processos com publicação registrada no DataJud em novembro de 2026, em cada um de 23 TREs e no TSE, nenhum tinha comunicação a até cinco dias da data em 22 TREs e no TSE. No TRE-PI, três tinham.
- **O texto pode ser só um aviso.** Em 18/11/2026, dos 679 processos de 2º grau e de turmas do TJPE com comunicação que fala em acórdão, 13 traziam o texto dele. Os outros diziam só que as partes foram intimadas. No TJRS e no TJSC, as comunicações do dia conferido em novembro de 2026 eram avisos do eproc.
- **Há dias quase vazios em um só tribunal.** O TJPR teve 8.707 comunicações em 16/09/2026, uma quarta-feira, contra 64.385 no dia seguinte, 87.463 em 19/08 e 88.863 em 14/10. O TJSE teve 6 em 18/03/2026 e 26.037 no dia seguinte; o TRT19, nenhuma em 16/09/2026 e 3.568 no dia seguinte; o TRT6, 33 em 16/12/2026 e 2.703 na véspera; o TRT22, nenhuma em 13 e 14/05/2026. Não sabemos por quê. Antes de ler uma queda, olhe os dias vizinhos.
- **Há dias de pico que não são de mais trabalho.** Em 21/01/2026, primeiro dia útil depois da suspensão de prazos do começo do ano, o TJGO teve 562.822 comunicações, contra 50.407 em 11/02. O TJRS teve 533.951, contra 61.311, e o TJRJ, 508.403, contra 54.877.
- **O total muda com o jeito de perguntar.** O ComunicaCNJ tem uma busca e um arquivo com as comunicações de cada dia, o caderno. Nos dias comparados, o caderno trazia de 0% a 4% menos: no TJPR, em 16/09/2026, 8.707, contra 9.021 na busca. O caderno de 13/09/2023 não existe para nenhum dos 27 tribunais em que o pedimos, mas a busca desse dia tem comunicações (926 no TRF1). E, na busca sem termo, só por tribunal e data, a página pedida sem passar pela primeira costuma dar como total o número de itens dela mesma (226 de 282 respostas): no TJPR, a página 38 daquele dia dava 100. Com um termo, o total veio certo.

**Por que passa despercebido.** A busca num período sem envio responde zero, como a de um termo que não existe, e a data da primeira comunicação sugere que tudo dali em diante está na base.

**O efeito na pesquisa.** Uma série longa mede a entrada dos tribunais no sistema, e não o número de comunicações. Na maioria dos tribunais estaduais e federais, o volume só fica estável em 2025, e nos do trabalho, a partir de setembro de 2024.

*Fonte:* contagens de uma quarta-feira por mês, em 27/12/2026 ([#1588](https://github.com/jtrecenti/juscraper/pull/1588)); dias vizinhos, picos e totais em [#1598](https://github.com/jtrecenti/juscraper/pull/1598). A busca do juscraper pede sempre um termo ou um número de processo. A data de cada tribunal está em [Cobertura por tribunal](cobertura-por-tribunal.html.md#datajud-e-comunicacnj).

### Sistemas que só entregam os 10.000 primeiros

**O que os sistemas fazem.** Há duas variantes:

- **Contagem travada.** No ComunicaCNJ (as comunicações processuais) e no Falcão, a própria contagem trava em 10.000, sem o “pelo menos”. Desde 05/12/2026, o Falcão só entrega a quem não faz login os 200 primeiros documentos de uma busca e recusa a página seguinte com erro.
- **Total certo, entrega parcial.** No TJBA, no TJRO, no TJMT e no TJPB, o portal informa o total verdadeiro (116.350 no TJRO, 230.639 no TJMT), mas só deixa ver os 10.000 primeiros. Depois disso vem erro, ou, no TJBA, uma resposta de sucesso sem nenhum dado. O TJGO faz como o TJBA: em 25/12/2026, a busca “recurso” nas decisões publicadas em 2024 contava 15.776, a 200ª página de 50 veio cheia, e a 201ª, sem decisões e sem o total. O limite não muda com o tamanho da página: em 26/12/2026, a 1.000ª de 10 e a 333ª de 30 vieram cheias, e as seguintes, vazias. No TJRJ, o limite são as 20.000 primeiras decisões, ou 1.999 páginas: em 25/12/2026, a página 2.000 respondeu com erro do servidor em “dano moral” julgado em 2024 (78.523 processos) e em “recurso”, na competência criminal, julgado em 2023 (28.727). As decisões vêm, em geral, das mais recentes para as mais antigas, e o corte leva os anos anteriores: em 26/12/2026, “tráfico de drogas”, na competência criminal, em todos os anos desde 1975, contava 183.644 processos, e a página 1.999 já era de setembro e outubro de 2025.

O TJPA também para em 10.000, e reparte o teto entre acórdãos (2.000) e decisões monocráticas (8.000). Ele ao menos avisa, num campo da resposta (`excedeuLimiteTecnico`) e na mensagem “Mais de 10.000 resultados encontrados. Exibindo os primeiros 10.000 registros” (sondagem de 30/11/2026). O teto não muda com o tamanho da página: em 22/12/2026, “dano moral” contou 10.000 com 25, 100, 200 e 500 decisões por página, e a última página alcançável foi a 400ª, a 100ª, a 50ª e a 20ª. Com 25 e com 100, as 10.000 eram as mesmas e vinham na mesma ordem. A página maior demora mais: cerca de 4 segundos com 25 decisões, 11 com 100 e 48 com 500. Numa busca abaixo do teto (“pix”, 1.484 decisões), três coletas inteiras, com 100, 25 e 100 por página, trouxeram as mesmas 1.484, sem repetição, na mesma ordem. O TSE também (22/12/2026): a contagem traz o total verdadeiro (303.498 decisões de “propaganda” nos TREs), mas a página que passa das 10.000 primeiras volta com sinal de sucesso, nenhuma decisão e a mensagem “Limite de paginação”; o juscraper recusa essa página antes de pedi-la e, sem `paginas`, para nas 10.000 e avisa ([#378](https://github.com/jtrecenti/juscraper/issues/378)). O STF tem o mesmo teto, e o +Jurisprudência do TJPE também: a contagem para em 10.000 e a página além dela dá erro do servidor (18/12/2026). O novo buscador de jurisprudência do TJSP no eproc mostra só os 1.000 primeiros. Pedidas diretamente, as páginas seguintes vêm, mas a ordem muda de uma página para a outra: numa busca de 3.049 decisões, baixada em páginas de 100, só 2.351 eram distintas, e até nas dez primeiras páginas 94 de 1.000 se repetiam (16/12/2026).

**Por que passa despercebido.** A coleta para quando as páginas acabam, e acabar em 10.000 parece coincidência.

**O efeito na pesquisa.** No ComunicaCNJ, a busca “usucapião extraordinária” entre 03 e 12/11/2026 contava 10.000. Dividida em duas metades por data, eram 13.448. Nos tribunais, ficam só os primeiros da ordem do portal, e no TJRO essa ordem é a de “relevância”, um critério que ninguém conhece. É uma amostra cortada que se apresenta como o universo.

*Fontes:* [#845](https://github.com/jtrecenti/juscraper/pull/845) (ComunicaCNJ), [#694](https://github.com/jtrecenti/juscraper/pull/694) (TJBA e TJRO), [#1431](https://github.com/jtrecenti/juscraper/pull/1431) (TJGO), [#858](https://github.com/jtrecenti/juscraper/pull/858) (TJMT e TJPB), [#1169](https://github.com/jtrecenti/juscraper/issues/1169) (TJPA, tamanho da página; o juscraper passou a pedir 100 decisões por página), [#1455](https://github.com/jtrecenti/juscraper/issues/1455) (TJRJ; o portal só filtra por ano, e o ano que sozinho passa do limite vem cortado, com aviso), [#164](https://github.com/jtrecenti/juscraper/issues/164) (TJSP eproc). O juscraper divide a busca por período até cada pedaço caber no teto e, quando o portal informa o total verdadeiro, confere se a soma bate com ele. No eproc do TJSP, em que só a primeira página é confiável (ver **Ordem que se embaralha entre as páginas**), o pedaço tem de caber em uma página de 100: a busca se parte por dia e, no dia acima de 100, pelas contagens que a própria resposta traz por órgão julgador, classe, assunto e relator. Cada pedaço é conferido contra a contagem que o gerou.

### O total conta processos, e as páginas andam por decisões

**O que o sistema faz.** Na busca de jurisprudência do TJRJ, o total é o número de processos, e cada linha da lista é um processo. As páginas, porém, andam pelas decisões que casaram com a busca, e um processo pode ter várias (o acórdão, os embargos, o agravo interno). Cada página olha 20 decisões, avança 10 em relação à anterior e mostra os 10 primeiros processos que encontra. Isso tem três consequências:

- **Páginas a mais.** O próprio site calcula o número de páginas dividindo o total por 10. Em 25/12/2026, a busca “enfiteuse laudêmio”, só acórdãos julgados em 2023 e 2024, informava 58 processos, e o site oferecia 6 páginas. As decisões eram 71, e havia uma sétima página, com 9 processos que nenhuma das anteriores mostrava.
- **Processos repetidos.** O mesmo processo reaparece em cada página que olha uma decisão dele. As 6 páginas somavam 60 linhas, de 49 processos; um deles veio em quatro páginas.
- **Rótulo de outra decisão.** A linha mostra sempre a primeira decisão do processo, e não a que casou com a busca. Por isso a busca só de acórdãos trazia uma linha “Decisão monocrática”: o acórdão que casou era outro, do mesmo processo. As 71 decisões encontradas eram todas acórdãos, de 2023 e 2024: o filtro funciona.

**Por que passa despercebido.** Todas as páginas vêm cheias, e o número de páginas do site bate com o total. Os repetidos parecem erro de ordem, e o rótulo, erro do filtro.

**O efeito na pesquisa.** Quem percorre só as páginas que o site oferece perde o fim da lista, isto é, as decisões mais antigas da busca. Naquele exemplo, 9 de 58 processos. Os totais por tipo também não somam: “dano moral” de 2024 dava 78.523 processos com os dois tipos, 72.904 só com acórdãos e 6.365 só com monocráticas. A diferença, de 746, são os processos com decisão dos dois tipos, contados uma vez em cada busca.

Além da última página, o portal responde com erro do servidor (HTTP 500), e não com página vazia. O tamanho da página é fixo: o parâmetro que parece mudá-lo não tem efeito.

*Fonte:* sondagens de 25/12/2026. O juscraper lê em cada página as decisões que ela olhou, segue até ter todos os processos do total, ou até a última página, e entrega cada processo uma vez. Com `paginas=None`, conferiu 58 de 58 e 60 de 60 processos em “enfiteuse laudêmio” e 47 de 47 numa busca da Turma Recursal. As decisões do processo estão na coluna `decisoes`, cada uma com o tipo e a data.

### Uma linha que vale por várias decisões

**O que o sistema faz.** Na busca de jurisprudência do STF, decisões iguais podem sair numa linha só. A linha é a de um dos processos, e as decisões dos outros ficam numa lista dentro dela, “no mesmo sentido”. Nas buscas que fizemos, uma linha chegava a reunir 60 decisões monocráticas, e outra, 36 acórdãos.

De 160 números de processo sorteados em 28/12/2026 (reclamações, *habeas corpus* e recursos extraordinários, de 2009 a 2012 e de 2023 e 2024), 70 não tinham linha na busca. Desses, 21 (30%; IC 95%: 21% a 42%) estavam na lista de outro processo. Os outros 49 não apareciam de nenhum modo, e não sabemos quantos deles têm decisão.

**Por que passa despercebido.** O total do portal conta linhas e é chamado de número de decisões. A lista fica dentro da página de cada resultado.

**O efeito na pesquisa.** Quem conta linhas conta a menos, sobretudo em matéria repetitiva, e quem procura um processo pelo número da linha conclui que ele não foi julgado. A distância até a estatística do próprio STF ([PDF, em cópia do Migalhas](https://www.migalhas.com.br/arquivos/2025/7/6714C14D6674BF_PRESTACAO-JURISDICIONAL-2025-4.pdf)) é grande:

| Semestre   | Tipo         |   Linhas na busca |   Decisões na estatística | Linhas sobre decisões   |
|------------|--------------|-------------------|---------------------------|-------------------------|
| 1º de 2024 | Colegiadas   |             4.687 |                    10.034 | 47%                     |
| 1º de 2025 | Colegiadas   |             5.191 |                    11.353 | 46%                     |
| 1º de 2024 | Monocráticas |            28.172 |                    43.403 | 65%                     |
| 1º de 2025 | Monocráticas |            28.993 |                    45.712 | 63%                     |

As listas explicam uma parte da diferença, que não medimos. O resto não está explicado.

*Fonte:* medições de 28/12/2026 ([#1588](https://github.com/jtrecenti/juscraper/pull/1588)). Das 781 decisões que estavam nas listas, nenhuma tinha linha própria nem se repetia em outra lista. No juscraper, o `listar_decisoes` conta as decisões de cada linha em `n_decisoes`, traz os outros processos em `processos_mesmo_sentido` e avisa quando há linhas assim ([como usar](stf.html.md#uma-linha-pode-valer-por-varias-decisoes)). O `contar_decisoes` conta linhas, porque o portal não dá o outro total.

### Um “saldo” de consultas que não avisa do bloqueio

**O que o sistema faz.** O Falcão (a Jurisprudência Nacional da Justiça do Trabalho) limita quantas consultas um mesmo endereço de internet pode fazer por dia. Cada resposta traz um campo técnico, `x-rate-limit-remaining`, que parece o saldo de consultas restantes, mas não acompanha esse limite. Em 22/12/2026, sem nenhuma outra consulta ao Falcão a partir do mesmo endereço naquele dia, 181 consultas seguidas, com pausa de 3 segundos entre elas, foram atendidas das 18:59:42 às 19:10:00 (horário UTC). O “saldo” ficou entre 33 e 39, subindo e descendo sem ordem. A 182ª consulta, às 19:10:03, foi recusada com o código 429 (“muitas requisições”), com ordem de esperar 28.140 segundos, até as 23:59:03 no horário de Brasília. Os bloqueios de 23/09 e de 03/10/2026 também acabavam às 23:59 de Brasília (às 23:59:02 e às 23:59:44): a contagem recomeça à meia-noite. Em 03/10, o “saldo” das respostas atendidas era 49, e não 39. Em 14/10/2026, com outra coleta consultando ao mesmo tempo do mesmo endereço, veio outra recusa, mais curta: o código 403 depois de 26 consultas, liberado em menos de seis minutos.

**Por que passa despercebido.** Um saldo de 34 parece folga de 34 consultas. Um programa que espera “quando o saldo chegar perto de zero” nunca espera, porque o bloqueio chega com o saldo em 34.

**O efeito na pesquisa.** Com 10 documentos por página, 181 consultas trazem cerca de 1.800 documentos, ou nove buscas completas de 200 documentos (o máximo sem login; ver **Sistemas que só entregam os 10.000 primeiros**). Uma coleta maior para no meio, e o resto só pode ser buscado no dia seguinte.

**O que ainda não se sabe.**

- O que o “saldo” mede. Os números são compatíveis com um limite de curto prazo contado em separado em cada um dos servidores que se revezam atrás do site, mas isso é hipótese.
- Se o limite do dia é sempre de cerca de 180 consultas ou se muda com o ritmo das consultas. O 403 de 14/10 sugere um segundo limite, para rajadas.
- Se a contagem é por endereço de internet ou pelo código de sessão que cada consulta leva. As 181 consultas de 22/12 usaram o mesmo código.

*Fontes:* [#350](https://github.com/jtrecenti/juscraper/issues/350) (medições de 23/09, 03/10, 14/10 e 22/12/2026) e [#390](https://github.com/jtrecenti/juscraper/pull/390). No bloqueio, o juscraper levanta erro com a hora da liberação e guarda as páginas já baixadas. Ele não usa o “saldo” para frear as consultas, porque esse campo não antecipa o bloqueio.

### Data de julgamento repetida em outra decisão do processo

**O que o sistema faz.** Na jurisprudência de 2º grau do eSAJ, parte das decisões monocráticas aparece com a data de julgamento de uma decisão anterior do mesmo processo. Num processo do TJAC, sete monocráticas dadas entre 19/09/2017 e 04/01/2018 aparecem, todas, como julgadas em 19/09/2017. Em outros casos, a monocrática que admite um recurso ao STJ, ou que homologa um acordo, leva a data do julgamento do acórdão, de anos antes. A data de publicação, ao lado, é a da própria decisão. Também há acórdãos com data de julgamento anterior ao processo: no TJSP, processos distribuídos em 2024 aparecem como julgados em 01/09/2017.

**Por que passa despercebido.** A data vem preenchida, no formato certo, e nada na página diz que ela é de outra decisão.

**O efeito na pesquisa.** O tempo até a decisão sai menor do que foi, e as decisões por mês vão para o mês errado. Quem procura o texto pela data de julgamento acha outra decisão do processo. Em 24/12/2026, numa amostra de 142 decisões do TJAC, do TJAL, do TJAM e do TJSP, com datas de julgamento de 2014 a 2026, 18 das 68 monocráticas tinham a data de uma decisão anterior; as outras, a sua. Para achar o documento, o juscraper usa a data de publicação: ele entrou no processo nesse dia, ou até três dias antes, em todas as 67 monocráticas baixadas. Nos acórdãos de 2014 do TJAM, a data de publicação é a de uma carga feita meses depois, e vale a do julgamento.

*Fonte:* [#1341](https://github.com/jtrecenti/juscraper/issues/1341) (dezembro de 2026).

### “Julgado em” que não é o dia do julgamento

**O que o sistema faz.** Na busca de jurisprudência do TJGO, cada decisão traz “Julgado em”, com dia e hora. Essa data é a da publicação, e não a do julgamento. Até novembro de 2026, a página mostrava a mesma data com o rótulo “Publicado em”. O filtro “data de publicação” do formulário é o que a compara: em seis buscas de um dia só, de 2020 a 2026, as 257 decisões listadas (50 delas de turmas recursais) traziam em “Julgado em” o dia pedido.

**Por que passa despercebido.** O rótulo diz “Julgado”, e a diferença é de poucos dias.

**O efeito na pesquisa.** O tempo até o julgamento sai maior, e decisões do fim de um mês podem ir para o seguinte. Em 18 acórdãos de câmaras, de 2020 a 2026, que trazem no texto o dia do julgamento, “Julgado em” era o mesmo dia em 2, um dia depois em 4, dois dias depois em 9 e três dias depois em 3. Nunca vinha antes.

**O que ainda não se sabe.** De quantos dias é a diferença nas turmas recursais e nas monocráticas. Os 14 inteiros teores de turmas recursais conferidos não trazem a data do julgamento, só “datado e assinado digitalmente” ou algo parecido, e as buscas não acharam nenhuma monocrática para conferir.

*Fonte:* inteiros teores e buscas de 26/12/2026 ([#1470](https://github.com/jtrecenti/juscraper/issues/1470)). O juscraper põe essa data na coluna `data_publicacao`, e a tabela do TJGO não tem `data_julgamento`: o dia do julgamento, quando existe, está no inteiro teor.

### No Justiça em Números, a soma do ramo é mais uma linha da tabela

**O que o sistema faz.** A base do Justiça em Números, do CNJ, tem uma linha por tribunal e ano. Entre elas, sem nenhuma coluna que as separe, há linhas com a soma do ramo inteiro: `TJ` é a soma dos 27 tribunais de justiça; `TRT`, a dos 24 tribunais do trabalho. O arquivo também muda de conteúdo sem mudar de data: o publicado em 17/09/2026 traz a base com o nome de 23/06/2026.

**Por que passa despercebido.** `TJ` parece a sigla de mais um tribunal, e só o código da linha (999991, ou 999992 na Justiça Militar da União) mostra que não é.

**O efeito na pesquisa.** Quem soma a coluna dos magistrados da Justiça Estadual em 2025 encontra 24.538, o dobro dos 12.269 que existem (medido em 28/12/2026). Média e mediana por tribunal também saem erradas.

O juscraper tira essas linhas no padrão, traz com `totais=True` e registra em cada linha a data da base e o arquivo de onde ela saiu ([#1564](https://github.com/jtrecenti/juscraper/issues/1564)).

## 3. “Sucesso” que esconde uma falha

### O DataJud entrega resposta parcial como completa

**O que o sistema faz.** O DataJud distribui cada base entre vários servidores. Quando alguns deles falham, por excesso de carga, a resposta vem com sinal de sucesso e só com o que os outros encontraram. O aviso fica num campo técnico (`_shards.failed`).

**Por que passa despercebido.** O sinal é de sucesso. Uma página vazia por falha parece o fim dos resultados.

**O efeito na pesquisa.** Em 15/11/2026, a base do TJRJ contou 1 processo e devolveu a página vazia, porque um dos servidores recusou a consulta. A coleta para no meio ou pula registros, e a perda cai nos momentos de maior uso do sistema.

*Fontes:* [#489](https://github.com/jtrecenti/juscraper/issues/489), [#566](https://github.com/jtrecenti/juscraper/pull/566). O juscraper confere o campo e só aceita a coleta que chega ao total exato.

### Bloqueio, CAPTCHA e erro com cara de “nenhum resultado”

**O que os sistemas fazem.**

- **TJGO.** Desde 12/11/2026, a busca sem a verificação anti-robô (um token do Cloudflare Turnstile, de uso único), ou com um token já usado, devolve o formulário sem resultados, com sinal de sucesso. Até 22/12/2026 a página era idêntica à de uma busca que de fato não encontrou nada; em 23/12/2026, ela trazia o aviso “O sistema de proteção identificou um comportamento incomum”, que a busca vazia não traz. Num navegador controlado por programa, a verificação pede o clique de uma pessoa, e por isso o juscraper ficou sem o TJGO de 10 a 23/12/2026. Num Chrome comum, ela passa sem clique, e a cobertura voltou assim, e cada termo novo pede uma verificação nova (as páginas seguintes do mesmo termo vêm sem ela). O arquivo do inteiro teor que a busca não listou, pedido sem a verificação, também volta com sinal de sucesso, como a página da busca com o aviso “Não foi possível confirmar a verificação de segurança”, e o que o portal não tem, como a página “arquivo não disponível ou bloqueado” (24/12/2026): o programa que grava o que chegou fica com uma página no lugar do PDF. O juscraper gera um token por termo num Chrome comum, no máximo um a cada 3 s, tenta outro quando o portal recusa e, se a recusa se repete, interrompe a coleta com o motivo `captcha_esgotado`. A busca sem termo também volta sem resultados, com o aviso “É necessário informar algum filtro da pesquisa.”; o juscraper a recusa antes de pedi-la.
- **TJAP.** Responde com sucesso e o texto “A verificação de segurança falhou”, sem a lista de decisões. A verificação pede o clique de uma pessoa, e por isso o juscraper deixou de cobrir o TJAP em dezembro de 2026.
- **TSE.** A busca sem a verificação anti-robô (um token do hCaptcha, de uso único), ou com um token já usado, volta com sinal de sucesso, contagem zero, lista vazia e a mensagem “Falha na verificação antirrobô.” num campo que a tela não mostra como erro (22/12/2026). O juscraper gera um token novo por página num Chrome comum e, se a recusa se repete, interrompe a coleta com erro ([#378](https://github.com/jtrecenti/juscraper/issues/378)). Como o token é de uso único, o pedido que volta com erro do servidor (HTTP 429 ou 5xx) não é reenviado igual: o servidor pode ter gasto o token antes de falhar, e o mesmo pedido voltaria recusado pelo antirrobô. O juscraper repete a página com um token novo e, se o erro persiste, interrompe a coleta com um erro que diz que a falha foi do servidor.
- **TJMS.** A consulta de processos de 1º grau sem a verificação anti-robô (um token do reCAPTCHA v3, de uso único, e um código que o portal dá à sessão) devolve o formulário da busca, sem o processo, às vezes com o aviso “ocorreu um problema de validação” e às vezes sem aviso nenhum. O código pedido numa sessão não vale em outra. A verificação dá uma nota ao navegador e a nota cai com a pressa: em 23/12/2026, num Chrome comum, 40 de 40 buscas com 4 s entre elas deram certo, e 1 de 10 em rajada. O juscraper gera um token por busca num Chrome comum, no máximo um a cada 3 s, tenta outro quando o portal recusa e, se a recusa se repete, interrompe a coleta com o motivo `captcha_esgotado`.
- **TJTO.** Depois de cerca de 7 buscas seguidas, o firewall (o filtro de acesso que protege o site) responde com uma página vazia. O inteiro teor das decisões conta junto com as buscas: em 24/12/2026, com 2 minutos entre os pedidos, o 6º pedido de inteiro teor do mesmo IP já recebeu a página vazia. O inteiro teor que o portal não conhece também volta como página vazia, mas com sinal de sucesso.
- **TJPR.** O portal limita os pedidos por conexão e responde “acesso negado” (HTTP 403) a todos os endereços dele. Em 24/12/2026, uns 60 pedidos em poucos minutos, parte ao mesmo tempo, levaram ao bloqueio, que durava 2 minutos depois e tinha acabado depois de outros 8 sem pedidos. No mesmo dia, um pedido por vez com 1 s entre eles, foram 601 pedidos em 19 minutos (300 páginas de resultados) sem bloqueio. A lista corta as ementas longas, e quem pede cada uma em separado faz até 41 pedidos por página. O próprio juscraper fazia assim e, no bloqueio, gravava a mensagem de erro no lugar da ementa; agora pede todas as da página de uma vez e interrompe a coleta.
- **STM e TJSC.** Servem a página de bloqueio (“Request Rejected” no STM; “Verificação de segurança”, com CAPTCHA, no TJSC) com sinal de sucesso. O caso do TJSC é de 30/11/2026, numa consulta sem identificação de navegador. No inteiro teor, o TJSC também responde com sinal de sucesso quando não entrega o documento: “Conteúdo Indisponível”, para decisões que a própria busca lista, e “Falha no processamento da solicitação”, para o código que não conhece (24/12/2026).
- **TJRS e TJMG.** O erro do motor de busca vem dentro de uma resposta de sucesso. No TJMG, toda busca sem data respondia “ORA-20000: Oracle Text error”, em 8 de 8 tentativas (novembro de 2026). No inteiro teor, o TJMG responde ao acórdão que não conhece com o formulário de busca e o aviso “Acórdão não encontrado.”, no lugar do PDF e também com sinal de sucesso (24/12/2026). Ao pedido do arquivo de parte das sentenças antigas, responde só com o texto `java.lang.NullPointerException`, também com sinal de sucesso: foi assim nas 6 sentenças de 2009 testadas (25/12/2026).
- **TJRO.** Desde 30/11/2026, o firewall responde com a página “STIC - Página Bloqueada” (“Seu acesso a esta página foi bloqueado por suspeita de robotização”), também com sinal de sucesso, a todo programa que não se apresenta como navegador. O programa que se apresenta como navegador passa, mas depois de cerca de 30 consultas em um minuto a conexão inteira fica bloqueada por 4 a 5 minutos, inclusive para quem usa o site no navegador. Depois do primeiro bloqueio, 6 consultas espaçadas bastaram para bloquear de novo, mesmo após 15 minutos de pausa. O limite continuava baixo 4 horas depois: a 6ª consulta, com 3 segundos entre elas, foi bloqueada (18/12/2026). Em 16/12/2026, quem se apresentava como navegador sem os demais dados que a página do tribunal envia recebeu, também com sinal de sucesso, uma página que só um navegador consegue resolver (um desafio em JavaScript), no lugar dos resultados; dois dias depois, o mesmo pedido recebia os resultados.
- **TJPI.** A busca sem termo volta com sinal de sucesso e só a moldura da página: sem resultados e sem o aviso de “nenhum resultado”.
- **TJPE.** Em 15/11/2026, o portal respondia “Nenhum documento encontrado” a qualquer busca, inclusive num navegador comum. Em dezembro de 2026, o tribunal passou a pesquisa para outro sistema (+Jurisprudência), e a consulta antiga, ainda no ar, responde assim a toda busca (17 e 18/12/2026), sem aviso de que saiu de uso. No sistema novo, o relator escrito de outro jeito que o da lista do formulário (só o prenome, por exemplo) e a classe ou o assunto que não estão na lista dão zero decisões, também sem erro. Algumas decisões fazem a API responder erro do servidor a toda página que as contém, também pedidas sozinhas: em 18/12/2026, a 188ª decisão de “dano moral” (julgada em 10/12/2026) derrubava a página 2 de 100, a 4 de 50 e a 19 de 10, e foi a única nas primeiras 2.000 da busca. O juscraper pede essa página uma decisão por vez, deixa de fora a que falha e avisa a posição dela.
- **eSAJ do TJSP, do TJAC, do TJAL e do TJCE.** Buscas de processo feitas ao mesmo tempo, na mesma sessão (a conexão que o programa mantém com o portal), recebem “Foram identificadas multiplas consultas simultâneas” no lugar do processo; no TJSP e no TJCE, também buscas seguidas, sem pausa. Em 22/12/2026, de 8 buscas ao mesmo tempo, 6 ou 7 voltaram com o aviso em cada um dos quatro; de 15 seguidas, 10 no TJSP e 9 no TJCE, depois das 4 ou 5 primeiras. O TJAM não deu o aviso, nem com 16 buscas ao mesmo tempo. Num teste anterior no TJSP, 0 de 5 processos criminais reais voltaram.
- **CJPG do TJSP.** A consulta de sentenças de primeiro grau responde, às vezes, “Não foi encontrado nenhum resultado” a uma busca com centenas de sentenças, com os filtros preenchidos no formulário. Em 16/12/2026, 12 de 20 contagens das ações penais ordinárias de dias de setembro de 2023, com 527 a 590 sentenças cada, voltaram assim; o mesmo dia alternava entre zero e o total de uma rodada para outra, e minutos depois 12 de 12 contagens vieram certas. A pesquisadora do tjsp-criminal já tinha visto esses zeros em novembro de 2026 e passou a confirmar todo zero com uma segunda consulta. O pacote [tjsp](https://github.com/jjesusfilho/tjsp), de José de Jesus Filho, registrou o mesmo em novembro de 2026, com e sem login: a busca volta “nenhum resultado” depois de cerca de 30 segundos, ou a página vem sem sentenças. Por isso, o pacote repete a busca e cada página até cinco vezes. Na mesma tarde, a busca por “roubo” voltou zero em três de quatro sessões novas, e em duas delas a segunda consulta deu zero de novo. Numa dessas rajadas de consultas, as 16 respostas “nenhum resultado” a buscas com resultados levaram de 31 a 34 segundos. Das 13 novas consultas feitas 10 e 40 segundos depois, na mesma sessão ou em sessão nova, só uma trouxe o total. O tempo não basta para separar os dois zeros: com o portal lento, a resposta certa levou 31 segundos, e uma busca vazia de verdade, 33.
- **PJe (TRF5, TJPE e, até novembro de 2026, TRF1).** Com a sessão expirada, o pedido de uma peça devolve a tela de login, também com sinal de sucesso.
- **PJe 1.x do TRF5.** O firewall responde com a página “Requisição - Rejeitada” (“Por motivos de segurança, seu acesso ao serviço foi bloqueado”), também com sinal de sucesso. Em 26/12/2026, na seção de Alagoas, ela veio aos 60 segundos em duas buscas por processo associado, que o juscraper não faz. O juscraper marca o número como `bloqueio_anti_bot` e, até o fim do lote, não pede mais nada àquela seção.
- **eSAJ do TJSP e do TJMS.** O link do inteiro teor do acórdão, aberto sem login, devolve com sinal de sucesso uma página que só manda o navegador conferir o login e voltar; o PDF não vem. O TJMS passou a fazer isso em dezembro de 2026, sem aviso. Um programa que grava o que chegou fica com uma página no lugar do acórdão.
- **eSAJ do TJCE.** Em 23/12/2026, o link do inteiro teor do acórdão na jurisprudência de 2º grau devolvia, com sinal de sucesso, a página “Arquivo não econtrado, por favor tente novamente mais tarde” no lugar do PDF, para todos os acórdãos testados (dezenas, julgados de janeiro de 2024 a dezembro de 2026), também num navegador comum, depois de uma busca feita nele. Em 16/12/2026, o mesmo link entregava o PDF. No mesmo dia 23, a página do processo de 1º grau respondia erro do servidor (HTTP 500) a qualquer processo: a recusa do acórdão pode ser parte de uma instabilidade passageira, mas chega como página comum, e não como erro. O TJCE não tem consulta pública de processo de 2º grau no eSAJ, então não há outra rota sem login para o acórdão. O juscraper não grava a página e marca a linha como `nao_pdf`. Em 25/12/2026, a falha já era maior: qualquer endereço da jurisprudência do TJCE no eSAJ (`/cjsg` e `/cjpg`, inclusive o formulário de busca) levava, também com sinal de sucesso, à página inicial do portal, enquanto a consulta de processos seguia aberta. O juscraper interrompe a busca com erro, em vez de devolver uma tabela vazia.
- **eSAJ do TJAC e do TJCE.** Parte dos documentos públicos do processo (`cdFormatoDoc=2`) responde erro 415 ao pedido do PDF, e o próprio eSAJ diz no navegador que não foi possível apresentar o documento. Não há outra rota sem login que entregue o arquivo.

**Por que passa despercebido.** Para um programa simples, tudo isso é “a consulta funcionou e não havia nada”, ou “o documento é este”.

**O efeito na pesquisa.** Meses e comarcas aparentemente sem litígio, processos dados como inexistentes e peças substituídas pela tela de login. O efeito no gráfico é o de uma queda brusca do volume, que pode ser lida como fenômeno real.

*Fontes:* [#436](https://github.com/jtrecenti/juscraper/issues/436) e [#536](https://github.com/jtrecenti/juscraper/pull/536) (TJGO), [#279](https://github.com/jtrecenti/juscraper/issues/279) (TJAP), [#433](https://github.com/jtrecenti/juscraper/issues/433) (TJTO), [#692](https://github.com/jtrecenti/juscraper/pull/692) (TJRS), [#612](https://github.com/jtrecenti/juscraper/pull/612) e [#1335](https://github.com/jtrecenti/juscraper/issues/1335) (TJMG), [#554](https://github.com/jtrecenti/juscraper/pull/554) e [#1148](https://github.com/jtrecenti/juscraper/pull/1148) (TJPE), [#472](https://github.com/jtrecenti/juscraper/issues/472) (eSAJ), [#687](https://github.com/jtrecenti/juscraper/issues/687) (consultas simultâneas no eSAJ), [#1088](https://github.com/jtrecenti/juscraper/issues/1088), [#1089](https://github.com/jtrecenti/juscraper/issues/1089), o [tjsp-criminal](https://github.com/thaislimaf/tjsp-criminal) e o [tjsp](https://github.com/jjesusfilho/tjsp) (CJPG do TJSP), [#859](https://github.com/jtrecenti/juscraper/issues/859) (PJe), [#714](https://github.com/jtrecenti/juscraper/issues/714) (acórdão do TJSP), [#1114](https://github.com/jtrecenti/juscraper/pull/1114) (acórdão do TJMS), [#1307](https://github.com/jtrecenti/juscraper/pull/1307) (acórdão do TJCE), [#1125](https://github.com/jtrecenti/juscraper/pull/1125) e [#1142](https://github.com/jtrecenti/juscraper/pull/1142) (TJRO). O juscraper reconhece cada uma dessas páginas e avisa ou interrompe, guardando o que já foi baixado. O zero do CJPG não se distingue da busca vazia; no CJPG, o juscraper confirma o zero com uma segunda consulta, 10 segundos depois, e aceita o que chega rápido. Enquanto o zero vem demorado (25 segundos ou mais, a marca dos zeros falsos cronometrados), repete a busca, até cinco consultas, com pausas de 30, 60 e 90 segundos, como o pacote tjsp, e, se a última resposta ainda for um zero demorado, avisa que ele pode ser falso. No TJAP, a verificação pede uma pessoa, e o tribunal ficou sem raspador; no TJGO, ela passa num Chrome comum, que o juscraper abre só para gerar o token.

Para quem programa, os portais que bloqueiam o juscraper, com a resposta de cada um, o erro que o pacote levanta e a data da verificação, estão em [Portais bloqueados](setup.html.md#portais-bloqueados).

## 4. Filtros ignorados

### TJSC: uma palavra inventada trazia a base inteira

**O que o sistema faz.** O portal de jurisprudência do TJSC mudou de endereço. O endereço antigo continuou funcionando, mas passou a redirecionar a consulta de um jeito que descarta o termo e os filtros.

**Por que passa despercebido.** Vêm resultados, muitos e plausíveis.

**O efeito na pesquisa.** A busca pela palavra inventada “xyzzyqwertyabc” trazia os mesmos **4.145.654** documentos que a busca por “direito”. Qualquer estudo temático no TJSC, feito pelo endereço antigo, estudava a base inteira sem saber.

*Fonte:* [#495](https://github.com/jtrecenti/juscraper/issues/495), [#573](https://github.com/jtrecenti/juscraper/pull/573). O juscraper recusa o redirecionamento e avisa que o portal mudou de endereço.

### Duas palavras: as duas, ou qualquer uma

**O que o sistema faz.** Na busca `dano moral`, a maioria dos portais traz as decisões com as duas palavras. Outros trazem as que têm qualquer uma delas. Para exigir as duas nestes, é preciso ligá-las com o operador do portal, quando ele tem um (no Falcão não se achou nenhum), e o operador não é o mesmo: `AND` no TJBA, no TJES e no TJRO; `E` ou `AND` no TJTO. No TJBA, no TJES e no TJRO, `E` não é operador.

**Por que passa despercebido.** A página não diz como junta as palavras, e as primeiras decisões da lista costumam ter as duas. Quem escreve `usucapião E extraordinária` no portal errado também recebe resultados.

**O efeito na pesquisa.** A mesma busca mede coisas diferentes em cada tribunal. Busca por `usucapião xqzwptk`, em que a segunda palavra não existe, em 25 e 26/12/2026 (o Falcão, em 29/12):

| Portal            | Sem operador   | Com `E`   | Com `AND`                   | Entre aspas   |
|-------------------|----------------|-----------|-----------------------------|---------------|
| TJBA              | 2.148          | 2.890.010 | 0                           | 0             |
| TJES              | não medido     | 1.870     | 0                           | 0             |
| TJRO              | 2.966          | 2.966     | 0                           | 0             |
| TJTO              | 2.055          | 0         | 0                           | 0             |
| Falcão (acórdãos) | 5.430          | 5.430     | 10.000 (a contagem para aí) | não medido    |

No TJBA, o `E` conta como mais uma palavra, que quase toda decisão tem.

No Falcão, da Justiça do Trabalho, nenhum operador medido nos acórdãos exige todas as palavras. O `AND` conta como mais uma palavra e aumenta a busca. O `E`, o `+` antes de cada palavra e as aspas em cada uma (`"usucapião" "xqzwptk"`) deram os mesmos 5.430 da busca sem operador. A página de busca do site só tem um campo de texto, sem opção para “todas as palavras”. Só a frase entre aspas restringe: `"discriminação etária"`, no TRT2 e no TRT15, com juntada de 01/03/2020 a 01/07/2022, deu 3 acórdãos, todos com a frase; `discriminação AND idoso`, com os mesmos filtros, bateu no teto de 10.000. Para ter as duas palavras fora de uma frase, busque só a mais rara, baixe todos os resultados e filtre a outra na coluna `inteiro_teor`; as 20 primeiras páginas só trazem 200 decisões.

A busca por `usucapião xqzwptk`, sem operador, deu zero no TJSP, TJDFT, TJGO, TJMG, TJPB, TJPE, TJPI, TJPR, TJRJ, TJRN, TJRR, TJRS, TJSC, TRF3 e ComunicaCNJ, que exigem todas as palavras. As aspas buscam a frase exata em quase todos. Busca por `extraordinária usucapião`, nessa ordem, em 26/12/2026:

| Portal                                  |   Sem aspas |   Com aspas |
|-----------------------------------------|-------------|-------------|
| TJSP                                    |      39.14  |          65 |
| TJRS                                    |       5.211 |          37 |
| TJPR                                    |       4.516 |          28 |
| TJSC                                    |       3.976 |           2 |
| TJPE                                    |       1.422 |           3 |
| TJRJ (2ª instância, cível, 2023 e 2024) |     831     |           1 |
| TJPB                                    |     406     |         406 |
| TJRN                                    |     310     |           0 |

No TJPB, as aspas não mudam nada, e não há como pedir a frase. O TJMT não foi medido: o portal respondia com HTTP 503 em 26/12/2026.

*Fontes:* [#1465](https://github.com/jtrecenti/juscraper/issues/1465) e [#1577](https://github.com/jtrecenti/juscraper/issues/1577) (Falcão). O juscraper envia o termo como foi escrito; a docstring de cada `cjsg` diz, em `pesquisa`, como o portal junta as palavras, e `jus.cjsg` avisa quando os tribunais pedidos diferem.

### Outros filtros descartados

- **TJRN:** a data em formato diferente é descartada, e um termo de busca feito só de preposições conta como busca vazia, que traz tudo.
- **TJRN:** o filtro de jurisdição separa o Tribunal das turmas recursais só nas decisões do PJe. As que vieram do SAJ não têm a marca, e somem das duas escolhas: em 26/12/2026, “dano moral” tinha 85.068 decisões, 7.749 delas do SAJ, e com “Tribunal de Justiça” ou “Turmas Recursais” nenhuma do SAJ aparecia. Quem escolhe o Tribunal perde as decisões antigas dele sem aviso. O juscraper diz a instância de cada linha pelo órgão que julgou.
- **TJMT:** a API marca como “Segunda” instância tanto as decisões das câmaras quanto as das turmas recursais que vêm do PJe; só parte das turmas sai como “Recursal”. Contar por esse campo atribui decisões das turmas ao tribunal. O juscraper identifica as turmas pelo nome do órgão (26/12/2026).
- **TJDFT:** a API marca as decisões das turmas recursais no campo `turmaRecursal`, mas ele faltava nas 106 monocráticas vistas em 26/12/2026, a maioria de turmas recursais, e vinha como falso no único acórdão visto das Turmas Recursais Reunidas. Quem separa por ele atribui essas decisões ao tribunal. O juscraper diz a instância pelo nome do órgão.
- **TJRO:** o grau de jurisdição vale 2 tanto nas câmaras quanto nas turmas recursais. Quem filtra o 2º grau recebe as duas. O juscraper as separa pelo órgão colegiado (26/12/2026).
- **TJPE:** as Turmas Extraordinárias são turmas recursais, mas o nome do órgão (“3º Gabinete da 2ª Turma Extraordinária”) não o diz: em 26/12/2026, eram delas 49 dos 300 recursos inominados vistos. Quem procura “Recursal” no nome as conta como do tribunal. O juscraper as marca como turma recursal.
- **TRF3:** o servidor ignora o código da opção escolhida na lista do formulário e pesquisa só o texto que o formulário copia para um campo escondido. Quem envia só o código recebe a busca sem aquele filtro.
- **TJMG:** a jurisprudência lê o termo de busca em ISO-8859-1, uma codificação antiga de texto. O termo com acento enviado em UTF-8, o padrão dos programas de hoje, dá zero resultados, sem erro: em 24/12/2026, na busca de setembro de 2024, “usucapião” dava 0 em UTF-8 e 158 em ISO-8859-1, os mesmos 158 de “usucapiao” sem acento. O juscraper envia na codificação do portal.
- **TJTO:** o filtro “1º grau” traz também as decisões das turmas recursais, que julgam recursos, e a página só as distingue pela competência “TURMAS RECURSAIS”. Quem busca acórdãos no 1º grau recebe só os delas: em 26/12/2026, os 14 acórdãos de 1º grau com “despejo” eram todos de turma recursal. O portal tem filtro para ver só as turmas, e não para tirá-las. O juscraper as entrega na busca de 2º grau, com a instância em cada linha, e as tira da busca de 1º grau.
- **CNJ, busca de atos normativos:** o número escrito com o ano, “76/2009”, é ignorado, e vem a base inteira, com cerca de 6.800 atos; só “76” filtra. O endereço da busca com um campo do formulário a menos, mesmo vazio, responde que não há ato nenhum, sem erro; os links de página do próprio portal são assim, e quem os abre vê a lista vazia. O “º” foi gravado de duas formas, e “nº 343” acha só parte dos atos que citam essa resolução: “nº 343”, o código do mesmo sinal, acha outros (28/12/2026). O juscraper só aceita o número inteiro e envia todos os campos ([#1565](https://github.com/jtrecenti/juscraper/issues/1565)).
- **TJSC, Diário da Justiça:** o campo “uma dessas palavras” do formulário não filtra quando há outra palavra na busca. Em 28/12/2026, as páginas com “dano”, “moral” e a frase “voo cancelado”, sem “bagagem”, eram 70, com e sem “gol tam” nesse campo. Só a ordem por relevância muda. Quem o usa para restringir a busca recebe páginas sem nenhuma das palavras, sem aviso. O `listar_diario` não oferece esse campo.
- **TJRJ:** trocar a origem e o ano na mesma consulta faz o ano voltar para o corrente.
- **TJRJ:** com os acórdãos desmarcados, sobram alguns documentos que a lista rotula como “Acórdão”. Em 18/12/2026, na busca criminal de “dano moral” em 2025, os 3.665 resultados caíam para 2, os dois rotulados “Acórdão”; na busca cível de 2024, dos 6.365 que sobravam dos 78.523, a primeira página trazia um acórdão. Aqui o filtro não falha: a linha mostra a primeira decisão do processo, e a monocrática que casou é outra (ver **O total conta processos, e as páginas andam por decisões**). Quem separa acórdãos de monocráticas pelo filtro e quem separa pela coluna do tipo chegam a números um pouco diferentes. O juscraper entrega o tipo como o portal o rotula, e o de cada decisão do processo em `decisoes`.
- **eSAJ (TJSP, TJAC, TJAL, TJAM, TJCE e TJMS):** na jurisprudência de 2º grau, o servidor ignora a caixa onde se digita o código da comarca e filtra só pela comarca que o formulário guarda num campo escondido quando ela é escolhida na lista. Quem envia só a caixa recebe o tribunal inteiro: em 17/12/2026, no TJSP, a busca por um assunto com julgamento em 2025 trouxe os mesmos 38.829 acórdãos com e sem a comarca de Campinas, 17 comarcas diferentes já na primeira página; pelo campo escondido, vieram 1.020, todos de Campinas. Os outros cinco tribunais nem mostram a comarca no formulário, mas o servidor filtra pelo mesmo campo escondido. O juscraper envia a comarca nesse campo. O relator e o juiz prolator da jurisprudência de 2º grau, e o magistrado da de 1º grau, seguem a mesma regra: só filtra a pessoa escolhida na lista, e não a caixa de digitação. No 2º grau, a pessoa tem um código para o Tribunal e outro para o Colégio Recursal, e cada busca lê só o da sua origem: em 17/12/2026, no TJSP, o código de uma relatora no campo do Colégio Recursal deu zero acórdãos na busca do Tribunal, onde o outro código deu 12. O juscraper envia a pessoa no campo da lista, com os dois códigos.
- **TJPB:** o servidor ignora o número do processo quando ele vem no campo `nr_rocesso`, o nome escrito com erro que o próprio código do portal ainda traz, e devolve a busca inteira (744 resultados com e sem o número, em 17/12/2026). Só o campo que o formulário preenche, `nr_processo`, filtra. O juscraper envia o número nesse campo.
- **TJRN:** classe, órgão julgador, relator e colegiado filtram pelo nome, e só quando o nome vai numa lista, como o formulário o envia. O nome ou o código interno enviados soltos são ignorados: em 17/12/2026, “dano moral” em março de 2025 trazia os mesmos 1.185 resultados com e sem cada um deles; na lista, o relator trazia 29, todos dele. O juscraper envia o nome na lista.
- **TJBA:** o filtro de relator compara o nome completo, em maiúsculas e sem acento, como a decisão o traz. O número do relator, que a própria resposta do portal informa, dá zero: em 17/12/2026, 0 contra 594 pelo nome. Qualquer diferença na escrita também dá zero, sem aviso: em 20/12/2026, “VERA LUCIA FREIRE DE CARVALHO” trazia 64 decisões de “dano moral”, e o mesmo nome em minúsculas, com acento em “LÚCIA”, com um espaço no fim ou sem o primeiro nome dava 0. O portal publica a lista dos nomes que compara (216, que cobrem os relatores de todas as 3,9 milhões de decisões). O juscraper confere o nome nessa lista antes da busca, sem diferença de acento e de maiúsculas, e o envia como ela o escreve; o nome que não está nela dá erro, com os mais parecidos.
- **TJES:** a opção “busca exata” do formulário põe o termo entre aspas. O campo próprio de busca exata que o servidor também aceita zera qualquer busca, inclusive de uma palavra só: “dano moral” dava 0, contra 1.508 entre aspas (17/12/2026). O juscraper põe o termo entre aspas.
- **TJES, bases antigas do 2º grau:** o servidor trata o filtro que a base não tem como busca no texto, sem erro, e o resultado encolhe como se o filtro valesse. Nas bases antigas do Tribunal e da Turma Recursal, o relator fica num campo com outro nome, e a classe também, na da Turma Recursal; o enviado no campo das bases novas virava texto: em 18/12/2026, “dano moral” com um desembargador trazia 2.391 decisões, 7 de 50 dele na primeira página; pelo campo da base, 252, todas dele (esse total ainda vinha encolhido pelo defeito do item seguinte; em 20/12/2026, 527). Assunto e jurisdição, que essas bases não têm, e a classe na base antiga do Tribunal encolhiam o total do mesmo jeito. O juscraper envia o relator e a classe no campo de cada base e recusa os filtros que ela não tem.
- **TJES, nomes com espaço nas pontas:** parte dos nomes que o formulário oferece foi guardada com um espaço no começo ou no fim, e o servidor tira esse espaço do nome pedido antes de compará-lo com o guardado. Esses nomes dão zero, com ou sem o espaço, e quem filtra não sabe que o filtro falhou. Na base antiga do Tribunal, são 6 dos 12 órgãos julgadores (“TERCEIRA CÂMARA CÍVEL “, “QUARTA CÂMARA CÍVEL “, “CONSELHO DA MAGISTRATURA “ e outros); nas bases novas, parte das classes e dos assuntos (” Remessa Necessária Cível”, “Habeas Corpus Cível “, “Furto “). Em 20/12/2026, “dano moral” na Terceira Câmara Cível dava zero, e a contagem por órgão que o próprio servidor devolve com a busca dava 10.454 decisões dessa câmara; e o assunto “Furto” dava zero, contra 1.140 decisões guardadas como “Furto “. Quando o nome existe nas duas formas, o filtro trazia só a sem espaço: “INCIDENTE DE SUSPEIÇÃO CÍVEL” trazia 16 de 28. O juscraper escreve o filtro junto do termo de busca, onde o espaço é respeitado, e pede o nome com e sem espaço nas pontas. Na tabela que entrega, o nome sai sem o espaço, para as duas grafias contarem como um nome só.
- **TJES, filtro que encolhe o termo de busca:** o servidor junta o filtro, inclusive o de datas, ao termo de busca sem separá-lo, e o termo de mais de uma palavra muda de sentido: “dano moral” com um filtro passa a pedir as decisões com “moral” e o filtro, e deixa de fora as que só falam em “dano”. O resultado parece certo, porque toda decisão é do filtro pedido, só que vem menor. Em 20/12/2026, na base nova do 2º grau, “dano moral” com as datas do 1º semestre de 2024 trazia 6.634 acórdãos, o mesmo total de “moral” sozinho, contra 11.415 com o termo separado do filtro; com a 1ª Câmara Cível, 5.680 contra 12.691. Na base antiga, a Segunda Câmara Cível trazia 3.752 das 8.677 decisões de “dano moral” que a contagem por órgão do servidor dava para ela. O juscraper põe o termo entre parênteses quando junta a ele um filtro ou as datas.
- **TJMG:** o formulário tem, para o órgão julgador, o relator, a classe e o assunto, uma caixa onde se escolhe a opção e uma lista para onde ela é copiada, e só a lista filtra. O código enviado na caixa é ignorado: em 18/12/2026, “dano moral” de 01 a 15/03/2024 trazia os mesmos 2.226 acórdãos com e sem o relator, a classe, o órgão ou o assunto na caixa; na lista, 33 acórdãos, todos do relator, 1.939 de Apelação Cível, 24 da 1ª Câmara Cível e 11 do assunto. Várias opções na mesma lista somam (24 da 1ª Câmara Cível, 41 com a 2ª). Com o órgão julgador ou o relator na lista, a busca sem palavras é listada. O juscraper envia os filtros nas listas.
- **Falcão (Justiça do Trabalho):** o filtro “tem ementa” só aceita `S` ou `N`; “verdadeiro” (`true`) dá zero. A busca só nas ementas também dá zero se não vier junto com “tem ementa = S”, como o site a envia (17/12/2026: 0 contra 6.282). O juscraper envia os dois como o site.
- **Falcão, filtro que a coleção não tem:** o servidor o ignora e devolve a busca inteira. Em 26/12/2026, “dano moral” em 04/03/2024 trazia as mesmas 852 decisões monocráticas, 314 decisões de admissibilidade de recurso de revista e 2.000 acórdãos com e sem a fase processual; as mesmas 2.398 sentenças com “tem ementa” em `S`, em `N` e sem ele; e os mesmos 535 precedentes com e sem a classe e a prioridade. O juscraper recusa o filtro fora das coleções em que ele vale.
- **DataJud:** o nome do órgão julgador casa com qualquer palavra do nome. “Vara Unica de Rodrigues Alves”, no TJAC, em março de 2024, trazia 4.629 dos 5.595 processos do mês, de vários órgãos; pedido como expressão, 60, todos do órgão (17/12/2026). O juscraper pede o nome como expressão.
- **Campos que o servidor ignora:** no TJPA, o tipo de busca e o campo onde procurar (qualquer valor, até um inventado, dá o mesmo total, e o termo é procurado na ementa e no inteiro teor); no TJRR, a espécie da decisão, que o formulário não tem mais; e, no TJES, a jurisdição na busca de 1º grau, que a base das sentenças não tem e que vira busca no texto (17/12/2026). O juscraper não oferece esses filtros.
- **TSE:** o pedido da busca traz um campo `tribunais`, que o próprio formulário preenche, mas o servidor o ignora: em 22/12/2026, na busca dos TREs, “propaganda antecipada” com `tribunais` só do TRE-SP trazia as mesmas 55.774 decisões dos 27 TREs; filtrada pela sigla do tribunal dentro da consulta, como o formulário faz ao escolher o tribunal na lista de refinamento, 6.574, todas do TRE-SP. O formulário também marca, por padrão, só acórdãos, resoluções e decisões sem resolução: quem não abre a busca avançada fica sem as decisões monocráticas e as sentenças, sem aviso. O juscraper filtra o TRE pela sigla, usa os tipos do formulário como padrão e aceita os demais em `tipo_decisao` ([#378](https://github.com/jtrecenti/juscraper/issues/378)). O campo do texto da decisão também muda de conteúdo conforme o tipo, sem aviso: em 24/12/2026, nas 170 decisões monocráticas (100 do TSE e 70 de 17 TREs) e nas 50 sentenças conferidas, trazia a decisão inteira; nos acórdãos, nas resoluções e nas decisões sem resolução, só o resultado do julgamento (“O Tribunal, por unanimidade, …”). O texto inteiro desses está num PDF, que as monocráticas e as sentenças não têm. No juscraper, só elas saem com a coluna `inteiro_teor` preenchida ([#1343](https://github.com/jtrecenti/juscraper/issues/1343)).
- **TJRR:** o servidor só guarda o relator escolhido quando a escolha chega pela chamada que o formulário faz a cada clique na caixa do relator, antes da busca. O relator enviado só com a busca é ignorado: em 17/12/2026, “dano moral” no 1º semestre de 2025 trazia as mesmas 54 páginas de acórdãos com e sem o relator, 3 de 20 linhas dele na primeira página; com a chamada antes, 7 páginas, 20 de 20 linhas dele. O juscraper faz essa chamada antes da busca. O formulário tem três caixas de relatores (2º grau, Turma Recursal e magistrados aposentados e ex-convocados), cada uma com a sua chamada, e a escolha numa soma-se à das outras. O intervalo de datas do formulário vale para a data escolhida no campo “Procedimento”; no padrão, “Todos”, vale para o julgamento e a publicação ao mesmo tempo, e fica de fora o que foi julgado no intervalo e publicado depois (junho de 2025: 58 páginas de acórdãos, contra 73 com “Julgamento”, em 18/12/2026). O juscraper manda “Julgamento” ou “Publicação”, conforme a data pedida. O órgão julgador só filtra pelo código interno: com o nome que o formulário mostra (“Primeira Turma Cível”, e não `PRIMEIRA_TURMA_CIVEL`), a busca volta inteira, sem erro. Em 25/12/2026, “dano moral” trazia as mesmas 20 linhas com e sem o nome, de quatro órgãos diferentes ([#1452](https://github.com/jtrecenti/juscraper/issues/1452)). O juscraper aceita o nome ou o código e recusa o que não está no formulário.
- **eSAJ, nome no lugar do código:** classe, assunto, órgão julgador e comarca só filtram pelo código interno. Com o nome, o servidor ignora o filtro e devolve a busca inteira, sem erro: em 26/12/2026, no TJAC, “dano moral” em junho de 2025 trazia as mesmas 417 decisões sem filtro e com o nome em cada um dos quatro. No relator e no juiz prolator, e na classe, no assunto e no magistrado das sentenças do TJMS, o nome dá zero. O juscraper recusa o que não tem a forma do código.
- **Código que não existe (eSAJ, TJBA, TJPB, TJRJ e TJRS):** a busca volta com zero decisões, sem erro, e parece que o tribunal não julgou nada daquilo (26/12/2026, com o código 999999). Nem sempre dá para conferir antes, porque as listas de opções dos portais não trazem tudo. No TJPB, a soma dos 14 órgãos da lista dá 197.151 dos 198.325 acórdãos com “recurso”; os 1.174 restantes são de quatro órgãos que ela omite. No TJRS, a lista de classes não traz 24 das 97 que têm decisões com “recurso”, entre elas o Recurso Inominado (774.845 decisões). No TJRJ, a lista de órgãos muda com a competência escolhida, e a que abre com o formulário não traz as câmaras criminais nem as turmas recursais criminais e fazendárias. No TJBA, as listas cobrem todos os órgãos e classes das 3.152.524 decisões da busca sem termo. O juscraper recusa o código fora da lista no TJBA e avisa no TJPB e, quando a busca vem vazia, no TJRJ. Nos três e no TJRS, também aceita o nome do órgão e do relator, conferido na lista: o dos órgãos que ela omite não é achado, e eles só vão pelo código. No TJRJ, o nome é procurado também nas listas das outras competências.
- **TJRS, asterisco:** o `*` sozinho, que em outros sistemas pede tudo, é procurado como caractere. Com datas, ele traz tudo (67.402 decisões julgadas em novembro de 2025); sem datas, zero, sem erro (27/12/2026). A busca sem termo traz a base inteira, e o juscraper envia o `*` sozinho assim.
- **TJRS, tipo de processo:** o filtro compara o texto exato. “Apelação Cível” trazia 2.972 decisões de “dano moral” em junho de 2025; “apelacao civel” e “Apelação”, zero, sem erro (26/12/2026). O juscraper leva o nome à grafia da lista do portal e avisa quando ele não está nela.

*Fontes:* `src/juscraper/courts/tjrn/schemas.py`, `src/juscraper/courts/trf3/cjsg_download.py`, [#475](https://github.com/jtrecenti/juscraper/pull/475), [#1098](https://github.com/jtrecenti/juscraper/issues/1098), `src/juscraper/courts/_esaj/pessoas.py`; [#1127](https://github.com/jtrecenti/juscraper/pull/1127) (TJPB, TJRN, TJBA, TJPA, TJES, TJRR, Falcão e DataJud); [#1129](https://github.com/jtrecenti/juscraper/pull/1129) (TJRR); `src/juscraper/courts/tjes/download.py` (bases antigas do TJES); [#1174](https://github.com/jtrecenti/juscraper/pull/1174) (TJES, nomes com espaço nas pontas e filtro que encolhe o termo) e [#1183](https://github.com/jtrecenti/juscraper/pull/1183) (TJES, nome sem o espaço na saída); [#1144](https://github.com/jtrecenti/juscraper/pull/1144) (TJRJ, tipo de documento); [#1181](https://github.com/jtrecenti/juscraper/pull/1181) (TJBA, nome do relator); [#1519](https://github.com/jtrecenti/juscraper/pull/1519) (filtros por código do eSAJ, do TJBA, do TJPB, do TJRJ e do TJRS).

## 5. Respostas que mudam

### A mesma consulta, outra resposta

**O que os sistemas fazem.** No TJRJ e no TJRR, o portal guarda a busca na sessão do navegador. Uma segunda busca, na mesma sessão, recebe o resultado da primeira.

No Falcão, o servidor responde ao acaso, a qualquer busca, HTTP 400 com a mensagem “Request execution cancelled”, em menos de 0,1 segundo: os pedidos caem em servidores diferentes atrás do balanceador de carga (o sistema que reparte os pedidos entre os servidores), e um deles cancela a consulta. O mesmo pedido, repetido, passa. Em 05/12/2026, com “dano moral”, 15 de 32 pedidos receberam o 400, no máximo 3 seguidos, e a busca simples sem filtro, repetida 6 vezes, deu 2 vezes 400 e 4 vezes 200, sem padrão. Quem só vê o erro nos pedidos com ordenação e data conclui, por engano, que esses filtros são recusados. O juscraper repete o pedido até 20 vezes, com espera, e só levanta se todas falharem.

No CJPG do TJSP, o próprio total muda entre duas buscas iguais. Em 16/12/2026, a busca pelas ações penais ordinárias de 05/09/2023 anunciou 530 resultados numa sessão e 552 noutra, com a mesma primeira página; a de 04/09/2023 anunciou 521 e, depois, 531. Uma só busca de 05/09/2023 trouxe 539 sentenças diferentes, mais que os 530 anunciados antes. O mesmo portal lista uma sentença duas vezes na mesma página, e o total a conta duas vezes: em 04/09/2023, 531 resultados eram 530 sentenças.

No CJSG do TJSP, o total também muda, em poucas unidades. Em 22/12/2026, a busca por “dano moral” nas apelações cíveis julgadas de 01/06/2025 a 15/06/2025 anunciou 7.966 acórdãos e, um minuto depois, 7.967; a mesma busca nas apelações cíveis e nos agravos de instrumento, 9.616 e, depois, 9.621.

**Por que passa despercebido.** Os resultados são reais, só que de outra pergunta.

**O efeito na pesquisa.** No TJRJ, 20 consultas com termos, anos e origens diferentes deram todas o mesmo total, **962**. No TJRR, uma busca filtrada para 2024 voltou com julgados de novembro de 2026.

*Fontes:* [#475](https://github.com/jtrecenti/juscraper/pull/475) (TJRJ), [#611](https://github.com/jtrecenti/juscraper/pull/611) (TJRR), [#1089](https://github.com/jtrecenti/juscraper/issues/1089) (TJSP); Falcão em `src/juscraper/aggregators/falcao/download.py`. Por isso o juscraper não trata como erro a coleta do CJPG que fica abaixo do total: avisa quantas sentenças faltam.

### Ordem que se embaralha entre as páginas

**O que os sistemas fazem.** No STF e no Falcão, a ordem por “relevância” muda conforme o servidor que responde. No STF, a mesma página 4, pedida duas vezes, veio em ordem diferente e trouxe uma decisão que já estava nas páginas 1 a 3. No Falcão, saíram três versões diferentes da página 3 de “dano moral” em três minutos. No buscador de jurisprudência do eproc do TJSP, a única ordem é “mais recentes”, e as decisões do mesmo dia empatam: numa busca de 1.998 decisões de segundo grau, a página 2 (de 100) repetiu 16 decisões da página 1 (16/12/2026).

Na consulta de sentenças de primeiro grau do TJSP (o CJPG), a lista vem em ordem de data, e as sentenças do mesmo dia não têm ordem fixa entre uma página e outra. Em 16/12/2026, a mesma busca pelas ações penais ordinárias de 04/09/2023 (531 resultados, 54 páginas) foi feita três vezes seguidas. A primeira e a terceira trouxeram 530 sentenças diferentes; a segunda, 517: 13 sentenças apareceram em duas páginas vizinhas, e outras 13 ficaram de fora. As três buscas juntas trouxeram as 530. Na busca pelas de 05/09/2023 (552 resultados anunciados), vieram 539 sentenças diferentes: 13, das páginas 43 a 46, apareceram duas vezes.

No mesmo portal, uma página pode responder com erro em toda tentativa. A página 12 da busca pelas ações penais ordinárias de 28/09/2012, que a pesquisadora do tjsp-criminal encontrou em novembro de 2026, ainda respondia com erro do servidor em 16/12/2026, em três tentativas seguidas, e nas cinco do juscraper. O tjsp-criminal procura as sentenças dessa página na mesma busca em ordem de data crescente. Em 16/12/2026, as páginas 1 a 12 da busca em ordem crescente não trouxeram nenhuma sentença que faltasse às decrescentes, e a página 11 respondeu com erro do servidor: numa busca de um dia, as sentenças empatam na data, a ordem crescente não espelha a decrescente, e a sentença que derruba a página parece levar o erro junto, para a página em que cai.

Na coleção `precedentes` do Falcão, os documentos não têm data de juntada, e pedir a ordem do mais antigo para o mais novo não fixa nada: com “dano moral” (528 resultados, 05/12/2026) e 5 por página, a página 2 veio em duas versões em três pedidos seguidos, e uma delas deixava de fora dois documentos que a outra traz. Com 10 por página, as páginas 1 e 2 vieram iguais em três rodadas ao longo de 15 minutos. O juscraper mantém essa coleção na ordem de relevância e avisa que a ordem é instável.

No TJBA, acontece também na ordem por data de publicação, que é a padrão. As decisões publicadas no mesmo dia empatam, e cada pedido desempata de um jeito: a mesma página, pedida 12 vezes seguidas, veio em duas versões, quase meio a meio. O sistema só aceita duas ordens, por data e por relevância, e recusa qualquer outra; não há como pedir uma ordem que não mude.

No TSE, a ordem por data da decisão, a do portal, também desempata a cada pedido as decisões do mesmo dia. Em 23/12/2026, a busca por “propaganda antecipada” julgada em 2024 (68 decisões, 10 por página) trouxe 68 linhas com 67 decisões distintas: uma repetida e outra de fora. Numa coleta, a segunda passada trouxe a que faltava; noutra, nem três passadas a trouxeram. Com 100 por página, a busca cabe numa página e vem inteira.

No TJSC, que também usa o eproc, a lista só se ordena pela data (“mais recentes” ou “mais antigos”), e as decisões do mesmo dia trocam de lugar entre um pedido e outro. Em 25/12/2026, com 10 por página, as 60 primeiras linhas de “dano moral” julgado em 11/03/2025 (171 documentos) tinham 51 decisões distintas. Páginas maiores ajudam, mas não resolvem: em 26/12/2026, com 100 por página, essa busca veio inteira, e a de “direito” no mesmo dia (798 documentos, 8 páginas) trouxe, em três coletas, 756, 732 e 730 decisões distintas na primeira passada. As duas primeiras juntas tinham 780; na terceira, uma segunda passada completou as 798. Numa busca que passa de um dia, a troca aparece só onde a virada de página cai no meio de um dia: “dano moral” julgado de 10 a 21/03/2025 (719 documentos, 8 páginas) trouxe 706 distintos, com 12 repetições na última virada e uma na segunda (26/12/2026). Com 500 por página, a mesma busca, em 2 páginas, trouxe 717 (30/12/2026).

O mesmo acontece no eproc do TRF2 e do TRF4. Em 26/12/2026, “direito” julgado em 06/03/2024 no TRF4 (1.566 documentos), com 500 por página, trouxe 1.553 distintos na primeira passada, e a segunda completou os 1.566. No TRF2, a mesma busca (336 documentos), com 100 por página, trouxe 314; num pedido só, veio inteira.

**Por que passa despercebido.** O total bate, e toda página vem cheia.

**O efeito na pesquisa.** Decisões repetidas e decisões que faltam, com o número final “certo”. É o erro mais difícil de achar, porque fecha a conta. Tirar as repetidas não basta: a planilha fica com menos linhas que o total, e quem confere só o total não vê a falta.

No TJBA, em 16/12/2026, três coletas de “dano moral” publicadas em 14/03/2024 (520 decisões, 10 por página) perderam 8, 13 e 6 decisões, e no lugar delas vieram repetidas outras tantas. Com 50 por página, uma das três coletas perdeu 6. Na ordem por relevância, com 10 por página, duas das três perderam 1. Juntar duas coletas da mesma busca, sem as repetidas, recuperou de 517 a 520 decisões. Numa busca menor (82 decisões publicadas em 03 e 04/11/2025), quatro coletas trouxeram as mesmas decisões, com três delas em outra ordem. Em 14/03/2024, sem termo de busca (1.020 decisões, 10 por página), uma passada trouxe 996 decisões distintas e duas passadas, 1.016; mais duas passadas não trouxeram nenhuma outra. Parecia que o portal deixava quatro decisões de fora. Em 25/12/2026, o dia inteiro pedido numa página só mostrou que não: os 1.020 resultados são 1.017 decisões, três delas guardadas duas vezes (a conta de antes tomava por uma só duas decisões sem código de identificação do mesmo processo; ver **A mesma decisão guardada duas vezes**). Como a diferença não vem por mais que se repita o pedido, o repasse para quando duas passadas seguidas não acrescentam nada.

*Fontes:* [#349](https://github.com/jtrecenti/juscraper/pull/349) (STF), [#695](https://github.com/jtrecenti/juscraper/pull/695) (Falcão), [#1089](https://github.com/jtrecenti/juscraper/issues/1089) e o [tjsp-criminal](https://github.com/thaislimaf/tjsp-criminal), de Thaís Lima, que mediu a ordem instável do CJPG em novembro de 2026 (TJSP), [#164](https://github.com/jtrecenti/juscraper/issues/164) (TJSP eproc), [#1116](https://github.com/jtrecenti/juscraper/pull/1116) (TJBA). No STF e no Falcão, o juscraper ordena a coleta completa por um critério estável (número do documento ou data). No eproc do TJSP, usa só a primeira página de cada busca e a parte até cada pedaço caber nela. No CJPG do TJSP e do TJMS, ele compara as sentenças diferentes com o total anunciado e, se faltam, percorre a busca de novo, até três vezes, e avisa quantas ainda faltam; a página com erro em todas as tentativas fica de fora das novas passadas e sobe no `ColetaParcialError`. Limite conhecido: com `paginas` ou `retomada`, não há novas passadas, e a sentença que a ordem instável deixar de fora não é procurada; as repetidas saem pelo `cd_documento`. No TJBA, a coleta completa (`paginas=None`) tira as decisões repetidas e repassa as páginas de cada janela até as distintas e as cópias da mesma página somarem o total, com até 4 passadas extras; duas seguidas sem decisão nova a encerram, e o aviso diz quantos resultados ficaram sem explicação. A coleta com `paginas=` explícito segue como o portal entrega, com `DecisoesRepetidasWarning` se vier repetida. No TSE, a coleta completa abaixo do teto de 10.000 faz o mesmo repasse, com até 4 passadas extras; com `paginas=` explícito, as páginas vêm como a API as serve ([#378](https://github.com/jtrecenti/juscraper/issues/378)). No TJSC, também: a coleta completa de mais de 500 decisões se divide por data de julgamento, só o período com falta é repassado, e com `paginas=` explícito as repetidas saem na tabela, com o mesmo `id_jurisprudencia` ([#1458](https://github.com/jtrecenti/juscraper/issues/1458)). Nos demais portais em que a busca não é dividida por data, a coleta completa que traz a mesma decisão em duas páginas emite um aviso com o número de repetidas, menos no TJRJ, no TJRR, no TRF3 e no `cjsg` do eSAJ sem `retomada`, em que nada avisa. Com `retomada`, o aviso sai na sessão que termina a coleta.

### Resultados agrupados sem dizer quantos saíram

**O que o sistema faz.** No site da jurisprudência do TRF2 e do TRF4, a caixa “Agrupar resultados” já vem marcada. Ela mostra um só de cada grupo de documentos que o portal considera repetidos, e a contagem no alto da página é a dos grupos. Em 26/12/2026, “dano moral” tinha 200.080 documentos no TRF4 e 173.739 com a caixa marcada (13% a menos); no TRF2, 59.788 e 56.742 (5% a menos).

**Por que passa despercebido.** A caixa vem marcada sem que ninguém a escolha, e o resultado não diz quais documentos representam um grupo, nem de que tamanho ele é.

**O efeito na pesquisa.** Quem conta decisões pelo site conta menos do que há, e a diferença muda de tribunal para tribunal. O `cjsg` traz todos os documentos; `agrupar_resultados=True` repete o que o site mostra.

*Fontes:* `src/juscraper/courts/_eproc/trf_schemas.py`.

### A mesma decisão guardada duas vezes

**O que o sistema faz.** A busca de jurisprudência do TJBA guarda muitas decisões em dobro e devolve as duas cópias, iguais em todos os campos. O total que ela informa conta as duas. Em 14/03/2018, as 514 decisões do SAJ, o sistema das Câmaras até 2022, são 257, cada uma duas vezes. Não é só no SAJ: também acontece no Projudi, o sistema das Turmas Recursais. Decisões publicadas num dia de cada ano, pedidas numa página só em 25/12/2026:

| Dia de publicação   |   SAJ: linhas |   SAJ: decisões |   Projudi: linhas |   Projudi: decisões |
|---------------------|---------------|-----------------|-------------------|---------------------|
| 13/08/2014          |           197 |             197 |           207     |                 207 |
| 10/06/2015          |           652 |             326 |           918     |                 497 |
| 10/08/2016          |           276 |             138 |             1.081 |                 550 |
| 15/03/2017          |           978 |             489 |           780     |                 387 |
| 15/08/2018          |           578 |             289 |             1.674 |                 843 |
| 11/09/2019          |           482 |             241 |             1.12  |                 563 |
| 12/08/2020          |           102 |              51 |           766     |                 313 |
| 11/08/2021          |            30 |              15 |           373     |                 188 |
| 19/10/2022          |             0 |               0 |             1.639 |                 855 |
| 16/08/2023          |             0 |               0 |             1.127 |                 870 |
| 11/06/2025          |             0 |               0 |            70     |                  70 |

As decisões do PJe, o sistema atual, quase nunca vêm em dobro. É um dia por ano: a tabela mostra que o caso é comum de 2015 a 2023, e não a proporção exata de cada ano.

A busca do TJES faz o mesmo com as sentenças e com as decisões monocráticas do 2º grau do PJe. As duas linhas têm o mesmo processo, o mesmo documento e o mesmo texto; mudam o código da linha, a hora da juntada (em milésimos de segundo ou, em algumas monocráticas, em dias) e a localização no tribunal, que uma delas costuma trazer vazia. Decisões juntadas em cada dia, medidas em 26/12/2026:

| Base do TJES                            | Dia da juntada   |   Linhas |   Decisões |
|-----------------------------------------|------------------|----------|------------|
| Sentenças                               | 21/12/2026       |     84   |     65     |
| Sentenças (as 1.500 primeiras de 1.654) | 10/12/2026       |      1.5 |      1.091 |
| Monocráticas do 2º grau                 | 10/12/2026       |    216   |    197     |
| Acórdãos                                | 10/12/2026       |    451   |    451     |

Nas duas bases antigas do TJES, não há o código do documento, e as linhas de mesmo processo e mesmo texto trazem outra data ou outro recurso: não dá para dizer que são cópias.

**Por que passa despercebido.** As duas cópias não vêm juntas: no TJBA, entre elas há dezenas ou centenas de outras decisões do mesmo dia. Com 10 por página, caem quase sempre em páginas diferentes (em 150 linhas de 14/03/2018, só um par veio na mesma página), e parecem a troca de ordem da seção anterior.

**O efeito na pesquisa.** A contagem do portal quase dobra nesses anos e volta ao normal depois: um gráfico de decisões por ano mostra uma queda que não houve. Em junho de 2016, os 6.044 resultados das Câmaras são 3.015 decisões. Quem calcula proporções dá peso dois às decisões repetidas. No TJES, perto de um quarto das linhas de sentença são cópias.

*Fonte:* sondagens de 25/12/2026, a partir do [#1411](https://github.com/jtrecenti/juscraper/pull/1411). A coleta completa do juscraper (`paginas=None`) já tira as cópias; com `paginas=`, elas ficam na tabela, e o aviso conta à parte as que vieram na mesma página. Quando o dia inteiro cabe numa página (`tamanho_pagina`), todas são reconhecidas, e a coleta não precisa repetir as páginas. No TJES, medição da [#1459](https://github.com/jtrecenti/juscraper/issues/1459): a coleta completa deixa uma linha de cada decisão, e com `paginas=` as cópias ficam; nos dois casos, um aviso diz quantas são.

### Página que se repete

**O que os sistemas fazem.** No TJPA, a página pedida além das 10.000 decisões que o portal entrega devolve a última página de novo; abaixo desse teto, a página além do total vem vazia (22/12/2026). No TJRR, o portal ignorava o número da página e devolvia sempre a primeira. O DataJud e o PDPJ às vezes devolvem o mesmo marcador de “próxima página” que receberam. No TJSP, a mesma página de movimentações volta com um marcador novo a cada pedido.

Nas turmas recursais do TJMG, muitas páginas seguidas trazem as mesmas decisões, com a numeração da página certa (“Listando documentos de 11 até 20”), e o total anunciado cresce de uma página para outra. Em 25/12/2026, “dano moral” publicado de março a junho de 2023 teve 28 páginas até a primeira vazia, com 15 documentos diferentes. O tamanho da página não muda os processos que vêm. Em 26/12/2026, a mesma busca trouxe os 15 documentos em 7 páginas de 50 e em 29 de 10. Nas turmas do PJe, três buscas trouxeram os mesmos processos com 10 e com 50 por página (69, 27 e 186). A de 10 trouxe a mais 8, 3 e 13 arquivos, todos o voto ou a ementa de um processo que já tinha vindo; nos quatro que abrimos, o texto estava inteiro no acórdão.

**Por que passa despercebido.** Cada página é válida.

**O efeito na pesquisa.** Linhas duplicadas, ou uma coleta que nunca termina. No TJRR, uma busca com 1.241 páginas devolvia, em todas elas, os mesmos 10 processos da primeira.

*Fontes:* [#287](https://github.com/jtrecenti/juscraper/issues/287) (TJRR); TJPA, TJSP, DataJud e PDPJ em `src/juscraper/`. Turmas recursais do TJMG em [#1335](https://github.com/jtrecenti/juscraper/issues/1335). O juscraper recusa página repetida e marcador que não avança. Nas turmas do TJMG, em que a repetição é o normal, ele confere a posição do primeiro resultado, segue até a página vazia, tira os documentos repetidos e avisa que pode faltar decisão.

### O comportamento muda sem aviso

**O que o sistema faz.** Em 15/11/2026, o filtro de data de julgamento do TJPA andava um dia: buscar os julgados de 13/03 trazia os de 14/03. Em 26/11/2026, o portal deixou de deslocar o filtro. Nos dois momentos, não houve comunicado.

**Por que passa despercebido.** Numa janela larga, todas as datas devolvidas caem dentro do período pedido. Perdem-se só o primeiro dia e o último.

**O efeito na pesquisa.** Quem corrigiu o desvio passou a errar no sentido contrário. As bordas da janela, onde costumam estar mudanças de lei e de entendimento, ficam erradas.

*Fontes:* [#604](https://github.com/jtrecenti/juscraper/pull/604), [#734](https://github.com/jtrecenti/juscraper/pull/734).

## 6. Conteúdo escondido ou misturado

### Ementa repetida, e ementa que não existe

**O que o sistema faz.** Na busca de jurisprudência do eSAJ, cada acórdão de ementa longa traz duas versões da ementa: uma prévia cortada, visível, e a completa, escondida até o clique em “mais”. Quem lê o texto da página junta as duas. Além disso, cerca de 32% dos acórdãos do TJSP não têm ementa, e o campo traz a palavra “N/A”.

**Por que passa despercebido.** A ementa vem inteira, só que com o começo repetido.

**O efeito na pesquisa.** Numa coleta de 7.262 acórdãos criminais do TJSP, 52% vieram com o início repetido. Isso distorce a contagem de tamanho, a busca de duplicatas e a classificação automática de resultados.

No +Jurisprudência do TJPE, o campo da ementa vem preenchido em parte dos acórdãos eletrônicos e nulo nos demais, conforme o ano: nos 100 primeiros acórdãos eletrônicos de “dano moral” julgados em março de cada ano, a ementa vinha em 100 de 2015, 2 de 2017, 18 de 2019, 72 de 2021, 89 de 2023, 90 de 2025 e 60 de 2026 (18/12/2026). As decisões monocráticas não têm o campo, e nos processos físicos o texto da decisão traz o dispositivo.

*Fonte:* [#713](https://github.com/jtrecenti/juscraper/issues/713).

### Ementa cortada em 2.000 caracteres

**O que o sistema faz.** Na busca de jurisprudência do TJRN, a ementa dos acórdãos vindos do SAJ, o sistema antigo do tribunal, para em 2.000 caracteres, no meio da frase ou da palavra. Em 22/12/2026, nos 200 primeiros acórdãos do SAJ com “dano moral”, 44 (22%) tinham a ementa com exatamente 2.000 caracteres, e nenhuma era maior. Fora dessa busca, o corte é mais raro: 9 de 240 acórdãos do SAJ, 30 por ano em oito anos de 2005 a 2020. Nos 200 primeiros do PJe, o sistema atual, nenhuma parava aí.

**Por que passa despercebido.** Não há reticências nem aviso. Só chama atenção quem lê o fim do texto ou estranha tantas ementas do mesmo tamanho.

**O efeito na pesquisa.** O fim da ementa costuma trazer o resultado do julgamento (“recurso conhecido e desprovido”). Quem classifica decisões só por ela perde o desfecho justamente nas mais longas. O texto completo vem na mesma resposta, em outro campo, e o juscraper o entrega na coluna `inteiro_teor`. Esse campo tem outra armadilha: em parte dos acórdãos do SAJ, vem sem nenhum acento (“Apelacao Civel”). Foram os 200 da busca por “dano moral” e 128 dos 240 da outra amostra. Procurar “apelação” na coluna `inteiro_teor` da tabela não acha essas decisões; tire os acentos dos dois lados antes de comparar. Os textos sem acento também começam com um cabeçalho que repete a ementa, e quem conta palavras a conta duas vezes.

*Fontes:* [#226](https://github.com/jtrecenti/juscraper/issues/226) e [#1274](https://github.com/jtrecenti/juscraper/pull/1274) (medição de 22/12/2026).

### Ementa cortada em 500 caracteres, e ementa de outra decisão

**O que o sistema faz.** Na busca de jurisprudência do TJPB, a ementa de cada resultado para em 500 caracteres, com reticências no fim. Em 24/12/2026, 40 das 50 primeiras decisões de “dano moral” vinham cortadas. Além disso, a ementa e a data da lista são as do acórdão do processo, mesmo quando a linha é outro documento. Na busca “recurso”, as 18 monocráticas conferidas traziam uma ementa que não está no texto delas e uma data diferente da data em que foram juntadas. O mesmo valia para parte dos 18 acórdãos: em 7, a ementa não estava no texto, e em 9 a data era outra.

**Por que passa despercebido.** O número do processo está certo, e a ementa trata do mesmo caso. Só se percebe abrindo a decisão. Em uma delas, a lista mostra a ementa e a data do julgamento do recurso, em agosto de 2024, e o documento é o despacho de abril que marcou esse julgamento.

**O efeito na pesquisa.** Quem classifica monocráticas do TJPB pela ementa classifica os acórdãos, e quem as conta por mês usa a data do acórdão. Muitas ementas também param no meio do cabeçalho, com os nomes das partes, antes de dizer o que foi decidido.

*Fonte:* [#1340](https://github.com/jtrecenti/juscraper/issues/1340) (medições de 24/12/2026). O `cjsg` do juscraper entrega a ementa e a data como o portal as manda, e o `baixar_acordaos` traz o texto inteiro da decisão de cada linha.

### Relator que não é o relator

**O que o sistema faz.** Na busca de jurisprudência do TJRN, as decisões de 2º grau vindas do SAJ, o sistema antigo do tribunal, trazem no campo do magistrado um nome que quase nunca é o do relator. Comparado com o relator escrito na própria decisão, o campo trazia outra pessoa em 200 de 200 acórdãos com “dano moral” (22/12/2026), em 234 de 234 acórdãos de 2005 a 2020 e em 205 de 208 monocráticas de 2008 a 2022 (23/12/2026). O portal tem 186.056 acórdãos e 184.909 monocráticas do SAJ. O próprio site, nessas decisões, não usa o campo: procura “Relator:” no texto.

**Por que passa despercebido.** O campo traz um nome de pessoa, com cara de magistrado, em toda linha. Só se percebe lendo a decisão.

**O efeito na pesquisa.** Quem agrupa ou filtra as decisões do SAJ por relator conta pessoas erradas, sem aviso. O filtro de relator do portal compara com esse mesmo campo: com o sistema SAJ, o nome de um desembargador, como a decisão o traz, não acha nada. Nos acórdãos e monocráticas do SAJ, o juscraper lê o relator no texto: na marcação do índice, na linha “Relator:” do cabeçalho ou na assinatura, e deixa a coluna vazia quando a decisão não o diz, como nos atos da Presidência e da Vice-Presidência. Desde 23/12/2026, lê também a linha “Relator - “ do cabeçalho das decisões antigas, como as de 2006. Numa amostra de 240 decisões de 2006 a 2021 (23/12/2026, antes dessa leitura), achou o relator em 117 de 120 acórdãos e 86 de 120 monocráticas. O nome sai como a decisão o escreve, com o cargo e às vezes abreviado (“Des. Joao Reboucas”, “Desembargador João Rebouças”).

*Fontes:* [#1275](https://github.com/jtrecenti/juscraper/issues/1275) (medições de 22 e 23/12/2026).

### Linha de sentença sem a sentença

**O que o sistema faz.** Na consulta de sentenças de primeiro grau do TJSP (o CJPG), parte das linhas vem sem o texto da decisão. No piloto do tjsp-criminal (ações penais ordinárias de 04/09/2023, novembro de 2026), 28% das linhas vieram assim, e as que a pesquisadora abriu eram certidões de trânsito em julgado. Em 16/12/2026, foram 151 de 530 linhas (28,5%) nas ações penais ordinárias de 04/09/2023 e 180 de 539 (33,4%) nas de 05/09/2023.

**Por que passa despercebido.** A linha traz processo, classe, assunto, juiz, vara e data, como as demais.

**O efeito na pesquisa.** Quem conta sentenças pelo número de linhas conta também documentos que não são sentença. Quem classifica o resultado pelo texto perde perto de um terço das linhas sem saber o que elas são.

*Fontes:* o [tjsp-criminal](https://github.com/thaislimaf/tjsp-criminal), de Thaís Lima (README, “O que os testes mostraram”), e [#1089](https://github.com/jtrecenti/juscraper/issues/1089). O juscraper entrega essas linhas como vieram, com o texto vazio; o código do documento (`cd_documento`) abre o arquivo com `baixar_sentencas`.

### Ementa “pendente de liberação” no lugar do texto

**O que o sistema faz.** Na busca de jurisprudência do TJPR, parte das decisões aparece na lista com a frase “Conteúdo pendente de análise e liberação para consulta pública.” no campo da ementa. A decisão está na base e entra na contagem, mas o texto da ementa ainda não foi liberado ao público.

**Por que passa despercebido.** A frase ocupa o lugar da ementa e parece um texto como outro qualquer. A pendência também não depende só da idade da decisão: decisões de mais de um ano continuam assim, e as da última semana podem vir com a ementa.

**O efeito na pesquisa.** Em 30/11/2026, 79 das 100 primeiras decisões da busca “apostas online” vinham com a frase. Em 16/12/2026, 11 das 80 primeiras decisões julgadas de 10 a 13/03/2025 vinham assim, e nenhuma das 80 primeiras julgadas de 1º a 5/12/2026. Quem conta, classifica ou lê as ementas sem separar essas linhas trata a frase do portal como decisão, e a mesma busca, repetida meses depois, traz ementas que antes não vinham.

*Fontes:* [#905](https://github.com/jtrecenti/juscraper/pull/905) e [#1112](https://github.com/jtrecenti/juscraper/pull/1112) (TJPR; medição de 16/12/2026). O juscraper devolve essas ementas vazias e avisa quantas linhas vieram assim.

### Decisão monocrática sem o texto

**O que o sistema faz.** Na busca de jurisprudência do TJMT, parte das decisões monocráticas do PJe, o sistema atual do tribunal, vem sem texto nenhum: os dois campos de texto da resposta, o da ementa e o do inteiro teor, vêm vazios. Nas demais monocráticas, o campo da ementa traz a decisão inteira. O site não tem outro caminho para o texto, porque a página da busca só consulta essa mesma resposta, e procurar no inteiro teor ou em todos os campos não muda nada. Em 24/12/2026, vinham assim as 3.451 monocráticas com a data de publicação 01/01/0001 (ver “Datas impossíveis”, acima). Das 5.802 monocráticas publicadas em março de 2024, as 20 primeiras da busca sem termo vinham sem texto; a busca por “decisão” no mesmo mês achava 4.822, todas com o texto. Até 980 (17%) ficavam, então, sem ele.

**Por que passa despercebido.** A linha traz processo, classe, relator, órgão julgador e datas, como as demais, e entra na contagem.

**O efeito na pesquisa.** Quem classifica as monocráticas pelo texto perde parte delas sem saber o que decidiram. Quem procura um termo não as acha, e a busca com termo conta menos decisões que a busca sem termo do mesmo período.

*Fonte:* [#1328](https://github.com/jtrecenti/juscraper/issues/1328) (sondagens de 24/12/2026). O juscraper entrega essas linhas com a `ementa` vazia e o `inteiro_teor` nulo.

### Acórdão sem o voto, e acórdão com rótulo de monocrática

**O que o sistema faz.** A busca de jurisprudência do TJBA junta decisões de três sistemas, e cada um manda uma parte diferente do texto. Nas Turmas Recursais (Projudi), a resposta traz a decisão inteira. Nos acórdãos do sistema atual, o PJe, traz só o cabeçalho, a ementa e o acórdão; o relatório e o voto ficam atrás do botão “Inteiro Teor”. Em 24/12/2026, de 57 acórdãos das Câmaras sorteados entre 2018 e 2026 (33 cíveis e 24 criminais), nenhum tinha o voto na resposta, e 56 o tinham no botão; o outro não tem o botão. Os acórdãos das Câmaras que vieram do SAJ, o sistema anterior, têm outro problema: o portal os marca como “decisão monocrática”. Das 136 decisões do SAJ olhadas, de 2014 a 2021, todas eram acórdãos, com voto ou lugar para a assinatura do presidente e do procurador; em 25/12/2026, também as 74 olhadas de 2022. A mais recente que se achou saiu em 28/06/2022. Em 2016, o 2º grau aparece no portal com 78.868 “monocráticas” e nenhum acórdão. Os totais desta seção são os do portal, que conta em dobro muitas decisões desses anos (ver **A mesma decisão guardada duas vezes**): em junho de 2016, as 6.044 “monocráticas” são 3.015 decisões.

A opção que mostra ou esconde as monocráticas muda de efeito conforme a busca. Com as duas opções ligadas, o padrão do juscraper, a busca sem termo traz os acórdãos e todas as monocráticas; a busca com termo deixa de fora as monocráticas do PJe e mantém as do SAJ. Decisões publicadas em junho de cada ano, medidas em 24/12/2026:

| Busca        |   Ano |   Só acórdãos |   Só monocráticas |   As duas opções ligadas |
|--------------|-------|---------------|-------------------|--------------------------|
| sem termo    |  2016 |        19.265 |             6.044 |                   25.309 |
| sem termo    |  2025 |        17.177 |            17.784 |                   34.961 |
| “dano moral” |  2016 |         9.446 |           396     |                    9.842 |
| “dano moral” |  2025 |         3.185 |             2.306 |                    3.185 |

Com as duas opções desligadas, o portal não devolve zero: ignora as duas e traz o mesmo que com as duas ligadas (os quatro totais da última coluna, em 25/12/2026). Faz o mesmo com as duas instâncias, o 2º grau e as Turmas Recursais: com as duas desligadas, junho de 2025 dá as mesmas 34.961 decisões, e “dano moral”, as mesmas 3.185. O TJRJ também: com as caixas de acórdão e de monocrática desmarcadas, “enfiteuse laudêmio” julgada em 2023 e 2024 trouxe os mesmos 60 documentos que com as duas marcadas.

**Por que passa despercebido.** O campo se chama “ementa” nos três casos, e nada na resposta diz que o voto falta. O rótulo de monocrática vem preenchido em todas as linhas, como um dado qualquer.

**O efeito na pesquisa.** Quem procura fundamentos no texto acha os das Turmas Recursais e não os das Câmaras. Quem conta acórdãos das Câmaras pelo rótulo conclui que não houve nenhum em 2012, 2014 e 2016, e quem separa as monocráticas mistura a elas milhares de acórdãos. Quem pede só os acórdãos perde os das Câmaras que vieram do SAJ: o 2º grau fica com zero em 2016 e com 11 em junho de 2019.

*Fonte:* [#1338](https://github.com/jtrecenti/juscraper/issues/1338) (sondagens de 24/12/2026). O juscraper só preenche `inteiro_teor` quando o texto vem inteiro, baixa o documento do botão com `baixar_acordaos` e mantém o rótulo do portal em `tipo_decisao_portal`; em `tipo_decisao`, a “monocrática” do SAJ sai vazia. O filtro `tipo_decisoes_monocraticas=False` pede só os acórdãos e avisa quando a busca alcança as decisões do SAJ. Os dois tipos desligados são recusados, no TJBA e no TJRJ, e as duas instâncias, no TJBA.

### Decisão contada, mas não listada

**O que o sistema faz.** Na busca de jurisprudência do TJGO, o portal diz quantas decisões encontrou, mostra os números das páginas e, em parte das buscas, não lista nenhuma decisão. Em 25/12/2026, era assim com quase todas as decisões publicadas de 22/03/2021 a 27/10/2022: a busca “recurso” contava 32.407 de 23/03/2021 a 27/10/2022, e as cinco páginas conferidas, entre a primeira e a 200ª, vieram vazias. O resultado foi o mesmo com outros termos (“dano moral”, “direito”), nas áreas cível e criminal, em períodos de um dia, de um mês e de mais de um ano, e no formulário do próprio portal, preenchido no navegador. No começo do intervalo, a falta é parcial: da busca de 22/03/2021, com 199 decisões, a primeira página mostrou 1 das 50, e a segunda, nenhuma. Fora do intervalo, a falta é pequena: 27 páginas de 50 decisões listaram 1.329 das 1.350 esperadas. A causa não é conhecida.

**Por que passa despercebido.** A resposta vem com sinal de sucesso, com o total certo e sem mensagem de erro. Quem anota só o total não nota nada, e um programa que lê a página vazia entende que a busca acabou.

**O efeito na pesquisa.** Uma série por ano perde nove meses de 2021 e quase dez de 2022, embora o portal conte as decisões desses meses. A queda parece do tribunal, e é da página de busca.

*Fonte:* medições de 25/12/2026, no [#1431](https://github.com/jtrecenti/juscraper/pull/1431). O juscraper para com um erro que explica o caso e diz quais períodos dá para coletar. Nas páginas que listam só uma parte, a tabela sai com menos decisões que o total do portal: em 26/12/2026, a busca “divórcio” publicada em agosto de 2024 contava 4 e listava 3. No fim da coleta completa, um aviso diz as linhas trazidas e o total ([#1460](https://github.com/jtrecenti/juscraper/issues/1460)). A última página da busca que vem sem nenhuma decisão, depois de páginas que listaram, não para a coleta: a falta sai no aviso.

### Meses com quase nenhuma decisão, ou nenhuma

**O que o sistema faz.** Na busca de jurisprudência do TJGO, alguns meses têm muito menos decisões que os vizinhos, e um não tem nenhuma. Decisões com a palavra “recurso” por mês de publicação, segundo o total do portal, em 26 e 27/12/2026:

| Mês       |    2023 |    2024 | 2025       | 2026       |
|-----------|---------|---------|------------|------------|
| Janeiro   |  13     |   1.084 | 734        | não medido |
| Fevereiro | 195     |   1.539 | 1.310      | não medido |
| Março     |   1.743 |  70     | 6.508      | não medido |
| Abril     |   1.048 |   3.645 | 1.334      | não medido |
| Maio      |   1.977 | 634     | 5.814      | não medido |
| Junho     | 772     |   0     | 3.611      | não medido |
| Julho     | 111     |   1.474 | 8.524      | 1.275      |
| Agosto    | 102     |   1.533 | não medido | 765        |
| Setembro  | 123     |   1.971 | não medido | 703        |
| Outubro   |   2.361 |   2.713 | 4.139      | 1.994      |
| Novembro  | 977     | 724     | 2.526      | 2.067      |
| Dezembro  | 483     | 389     | não medido | não medido |

O número de fevereiro de 2024 é a diferença entre o de janeiro e fevereiro juntos (2.623) e o de janeiro. Com “direito”, o resultado é parecido: nenhuma decisão em junho de 2024, 24 em março e 2.609 em outubro. O filtro de data não é a causa: os meses de 2024 somam 15.776, o mesmo que a busca do ano inteiro na véspera. Não se sabe por que as decisões desses meses faltam, nem se o portal ainda vai recebê-las. Os meses fora da tabela não foram conferidos.

As decisões que faltam existem. Em 28/12/2026, procuramos pelo número processos que o DataJud registra como julgados: 7 de 7 com julgamento de 10 a 14/06/2024 (IC 95%: 65% a 100%) e 6 de 6 com julgamento de 03 a 20/11/2026 (IC 95%: 61% a 100%) não tinham na busca a decisão do período.

**Por que passa despercebido.** A resposta vem com sinal de sucesso e sem aviso. No mês vazio, é igual à de um termo que não existe. Num termo menos comum, o zero parece um acaso: “despejo” tem 94 decisões publicadas em 2024, e nenhuma em março.

**O efeito na pesquisa.** Uma série mensal cai a quase zero e volta, sem que se possa dizer que o tribunal julgou menos. A soma do ano também sai menor, e a comparação entre 2023 e 2024 mistura a atividade do tribunal com o que está na base. Antes de ler uma queda, compare com o total de um termo muito comum, como “recurso”, no mesmo mês.

*Fonte:* medições de 26/12/2026, no [#1514](https://github.com/jtrecenti/juscraper/pull/1514), e de 27 e 28/12/2026, no [#1588](https://github.com/jtrecenti/juscraper/pull/1588). O `cjsg` do juscraper devolve o que o portal traz: a tabela vazia desses meses não se distingue da busca sem resultado, e por isso toda busca avisa que o portal só tem uma parte das decisões.

### Diário que perdeu quase todo o conteúdo e continua no ar

**O que o sistema faz.** O Diário da Justiça eletrônico do TJSC tem edições de 03/07/2006 até hoje, todas na mesma busca. A partir de 2021, porém, ele traz muito menos comunicações de processos.

**Por que passa despercebido.** A busca continua a trazer resultados de todos os anos, e nada na página avisa da mudança.

**O efeito na pesquisa.** Em 28/12/2026, as páginas do diário com a palavra “intimação” eram 323.456 em 2019, 203.817 em 2020, 29.520 em 2021 e 6.353 em 2026. Uma série temporal feita só com ele mostra uma queda que é do diário, e não da atividade do tribunal.

*Fonte:* [#1570](https://github.com/jtrecenti/juscraper/issues/1570). O `listar_diario` avisa da mudança na documentação; as comunicações recentes do TJSC estão no `listar_comunicacoes` do ComunicaCNJ.

### Decisão na lista, sem o texto e sem o arquivo

**O que o sistema faz.** Na busca de jurisprudência do TJPR, as decisões em segredo de justiça aparecem na lista, com processo, relator, órgão julgador e data, mas a página delas não traz o texto nem o arquivo. Parte das decisões de 1998 também vem com o espaço do texto vazio, sem aviso. Em 24/12/2026, de 40 decisões da busca “recurso” em cada um de 9 anos, de 1998 a 2026, 32 das 360 estavam em segredo e 25, todas de 1998, tinham o texto vazio. O arquivo original (PDF ou ZIP) só apareceu nas decisões de 2012 em diante, e não nas de 1998, 2004 e 2008.

**Por que passa despercebido.** A linha entra na contagem como as demais, quase sempre com a ementa. A lista marca “Segredo de Justiça” na linha, mas não diz que o texto falta, e nas de 1998 com o texto vazio não há marca nenhuma.

**O efeito na pesquisa.** A falta de texto não é aleatória: na busca “guarda compartilhada”, 92 das 94 primeiras decisões vinham sem o texto. Em temas de família, quem lê só as decisões com texto lê uma fração pequena e nada representativa delas.

*Fonte:* [#1333](https://github.com/jtrecenti/juscraper/issues/1333) (sondagens de 24/12/2026). O juscraper entrega essas linhas com o `inteiro_teor` nulo e, ao baixar o arquivo, marca `nao_encontrado`.

### “Inteiro teor” que é só o resultado do julgamento

**O que o sistema faz.** Na busca de jurisprudência do TRF3, cada acórdão traz um campo de inteiro teor. Nos processos do PJe, o sistema atual, é o acórdão inteiro, com o relatório e o voto. Nos que ainda estavam no sistema anterior quando foram julgados, é só o parágrafo do resultado (“decide a Egrégia Terceira Turma…, por unanimidade, negar provimento”). O que separa os dois casos é o sistema, e não o ano: entre 2017 e 2023, a mesma semana tem acórdãos dos dois tipos. O número do processo também não separa, porque muitos processos antigos, com número anterior ao PJe, foram levados para ele e têm o texto inteiro.

Em 24/12/2026 foram lidos 6.850 acórdãos, em 106 semanas de julgamento sorteadas: duas por ano, de 1989 a 2026, com os 50 primeiros acórdãos da lista, e mais quatro por ano, de 2016 a 2023, com 100 acórdãos de duas páginas da lista. O sistema é o do link “Consultar Processo” de cada acórdão.

| Julgamento   |   Acórdãos lidos |   Do sistema anterior |   Do PJe |
|--------------|------------------|-----------------------|----------|
| 1989 a 2015  |              2.6 |                   2.6 |        0 |
| 2016         |            500   |                 499   |        1 |
| 2017         |            500   |                 433   |       67 |
| 2018         |            500   |                 300   |      200 |
| 2019         |            500   |                 271   |      229 |
| 2020         |            500   |                   2   |      498 |
| 2021         |            450   |                   0   |      450 |
| 2022         |            500   |                  51   |      449 |
| 2023         |            500   |                   4   |      496 |
| 2024 a 2026  |            300   |                   0   |      300 |

Os 2.690 do PJe traziam o texto inteiro, com 13.632 caracteres na mediana. Dos 4.160 do sistema anterior, três (de 2020 e 2023) traziam o texto inteiro, e os outros 4.157, só o resultado ou nada: o campo vinha vazio em 256 dos 343 lidos de 1989 a 1992.

**Por que passa despercebido.** O campo vem preenchido nos dois casos, com o mesmo nome, e o texto curto é parte verdadeira do acórdão. O portal não avisa que falta o voto.

**O efeito na pesquisa.** Quem procura um argumento no texto dos acórdãos do TRF3 não acha quase nada até 2016 e acha muito a partir de 2020, sem que o tribunal tenha mudado de entendimento. Uma série que atravesse esses anos mede a troca de sistema.

*Fonte:* [#1344](https://github.com/jtrecenti/juscraper/issues/1344) (medição de 24/12/2026). O juscraper entrega o resultado na coluna `decisao` e deixa `inteiro_teor` vazio nessas linhas; o que as separa é o texto inteiro citar o número do próprio processo. O acórdão completo está em outra página do portal, que o `baixar_acordaos` do TRF3 lê: de 96 acórdãos do sistema anterior, julgados entre 1989 e 2022, 94 estavam lá com a data de publicação da busca. Até 2002, o documento é uma imagem digitalizada, que só vira texto com OCR.

No buscador de jurisprudência do eproc do TJSP, o campo “DECISÃO” muda de sentido conforme o tipo da decisão. Nas sentenças e nas monocráticas, traz a decisão inteira. Nos acórdãos, traz só o resultado (“decidiu, por unanimidade, negar provimento ao recurso, nos termos do relatório, votos e notas de julgamento que ficam fazendo parte integrante do presente julgado”), e o relatório e o voto não aparecem na busca. Em 25/12/2026, foi assim nos 138 acórdãos olhados, julgados de 1 a 5 de dezembro: 100 do 2º grau, com 330 caracteres na mediana, e 38 do Colégio Recursal, com 256. As 100 monocráticas do 2º grau e as 5 do Colégio Recursal olhadas no mesmo dia traziam o texto da decisão. No portal da consulta pública (`eproc-consulta.tjsp.jus.br`), os botões “Exibir inteiro teor do documento” e “Gerar PDF para impressão” não entregam o documento: em 25/12/2026, num navegador comum e logo depois da busca, os dois levavam à página inicial da consulta processual, sem mensagem de erro, no 2º grau e no Colégio Recursal (o primeiro, também nas monocráticas). A mesma busca existe, também aberta e sem login, em outro endereço do tribunal (`eproc2g.tjsp.jus.br`), e lá o botão do inteiro teor funciona: dos 24 acórdãos pedidos no mesmo dia ali e no endereço do 1º grau, 12 de cada origem, todos vieram com o relatório e o voto, de 6.537 a 68.086 caracteres. O tribunal oculta neles os nomes das pessoas físicas.

*Fonte:* [#1324](https://github.com/jtrecenti/juscraper/issues/1324) (sondagens de 25/12/2026). O juscraper entrega o campo na coluna `decisao` do `cjsg` com `fonte="eproc"`, como o portal o manda, e o `baixar_acordaos` baixa o acórdão inteiro pelo endereço em que o botão funciona.

Na busca do TJPI, o texto que o portal oferece para copiar em cada resultado também muda conforme o tipo. Nas decisões terminativas, é a decisão inteira; nos acórdãos, é a ementa com a citação no fim, sem o relatório e o voto, que só aparecem na página da decisão. Em 25/12/2026, em quatro acórdãos comparados, o texto da busca tinha de 2.527 a 5.390 caracteres, e o da página, de 13.141 a 52.411. No mesmo dia, foi assim em 233 acórdãos olhados, de 2018 a 2026: nenhum trazia o relatório e o voto na busca. As súmulas vêm inteiras na busca, mas o link delas leva a uma página de erro (3 de 3).

*Fonte:* [#1324](https://github.com/jtrecenti/juscraper/issues/1324) (sondagens de 25/12/2026). Nos acórdãos, o juscraper entrega a ementa em `ementa` e deixa `inteiro_teor` vazio; o `baixar_acordaos` baixa a página da decisão, com o relatório e o voto.

### Movimentações atrás de um botão

**O que os sistemas fazem.** No TJSP, as movimentações do processo passaram a aparecer só depois do clique em “Exibir movimentações”, cinco por vez. Na consulta de segundo grau do TJAL, a página do processo trazia a lista inteira de movimentações até 11/12/2026; em 23/12/2026, ela vinha sem nenhuma, e o navegador as buscava à parte, cinco por vez, depois de abrir a página. Não houve aviso. No PJe (TRF5 e TJPE; no TRF1 e no TRF3, até a troca da consulta pública por uma API, em 2026), a página do processo mostra só as 15 primeiras, e só as 10 primeiras pessoas de cada polo e do quadro “Outros interessados”, onde ficam o Ministério Público como fiscal da lei, os terceiros e os peritos; o resto fica nos números de página sob cada tabela. No eproc do TRF6, ela mostra só os 10 últimos eventos, e os outros ficam atrás do link “Clique aqui para listar todos os eventos”, no fim da página.

**Por que passa despercebido.** A página do processo vem completa, com partes, classe e assunto.

**O efeito na pesquisa.** Numa coleta do TJSP, os 20 processos vieram sem nenhuma movimentação. No PJe, um processo do TRF5 com 499 movimentações aparecia com 15. Com as partes é igual: em 26/12/2026, uma ação coletiva do TRF5 com 28 pessoas no polo ativo aparecia com 10, e uma ação do TJPE com 344 réus, também com 10. Contar litisconsortes ou procurar uma parte pelo nome nesses processos dá resultado errado. No TRF6, um processo com 141 eventos aparecia com 10, e o que some são os mais antigos: a distribuição, a citação e, muitas vezes, a sentença (medido em 25/12/2026). No TJAL, quem procura o acórdão pelas movimentações do processo passou a não achar nenhum documento, e o acórdão parece não existir: em 23/12/2026, foi o que aconteceu com uma apelação e uns embargos de declaração julgados em 23/09/2026, cujos acórdãos estavam no processo. Estudos de tempo de tramitação e de fases do processo ficam inviáveis ou enviesados. O juscraper passou a decidir pela própria página se as movimentações vêm nela ou à parte, e a parar com erro quando não acha nenhuma das duas.

*Fontes:* [#476](https://github.com/jtrecenti/juscraper/pull/476) (TJSP), [#126](https://github.com/jtrecenti/juscraper/pull/126) e [#1470](https://github.com/jtrecenti/juscraper/issues/1470) (PJe), [#1307](https://github.com/jtrecenti/juscraper/pull/1307) (TJAL), [#1443](https://github.com/jtrecenti/juscraper/issues/1443) (TRF6).

### O sorteio do processo escondido no campo da data

**O que o sistema faz.** Na página do processo do eSAJ, o campo da distribuição junta a data, a hora e o tipo de distribuição: “26/03/2026 às 09:32 - Direcionada”. O tipo diz se o processo foi sorteado entre as varas ou se foi para uma vara certa, por prevenção, por dependência de outro processo ou por encaminhamento. Cada tribunal escreve o sorteio de um jeito: “Livre” no TJSP, onde a movimentação do mesmo processo diz “Distribuído Livremente (por Sorteio)”, e “Sorteio” no TJAC. Nos processos sondados em dezembro de 2026 apareceram também “Prevenção” (TJAL), “Vinculada” (TJAM), “Encaminhamento” (TJCE), “Direcionada” e “Dependência”, esta seguida do número do processo principal (TJSP). Na página de um incidente, o campo traz só a data e a hora.

**Por que passa despercebido.** Quem lê o campo como data vê uma data. O tipo fica no fim do texto, e a conversão para data o descarta.

**O efeito na pesquisa.** Pesquisas que comparam juízes partem de que o processo foi sorteado entre eles. Sem separar o tipo, o processo que foi para a vara de um processo anterior, por prevenção ou dependência, entra na amostra como sorteado. Como o nome do sorteio muda entre tribunais, uma regra escrita para um (“Livre”) deixa de fora os de outro (“Sorteio”).

O juscraper entrega o tipo numa coluna própria do `cpopg` (`tipo_distribuicao`), com o texto que o portal escreve, a data em `data_distribuicao` (`date`) e a data com a hora em `data_hora_distribuicao` (`datetime`).

*Fontes:* [tjsp-criminal](https://github.com/thaislimaf/tjsp-criminal), de Thaís Lima, que separa o tipo na leitura dos processos criminais do TJSP; [#1088](https://github.com/jtrecenti/juscraper/issues/1088) (dezembro de 2026).

### Partes atrás do botão “Mais”

**O que o sistema faz.** No primeiro grau do eSAJ, quando o processo tem muitas partes, a página mostra só as primeiras. As outras ficam escondidas até o clique em “Mais”, numa segunda lista que repete as primeiras e traz o resto.

**Por que passa despercebido.** A lista visível parece completa: traz autor e réu, cada um com os advogados.

**O efeito na pesquisa.** Quem lê só a lista visível perde partes sem aviso. Num processo cível do TJSP, a lista visível tinha 2 das 10 partes (um dos 9 autores e a ré). Numa sondagem de 16/12/2026 com 20 processos criminais do TJSP com sentença de outubro ou novembro de 2026 (achados pela busca de julgados com “corréus réus presos”, que puxa processos com mais de um réu), a lista escondida tinha mais partes que a visível em todos: até 20 partes, contra 8 visíveis. Num processo com vários réus, ficam réus de fora da base. A lista escondida aparece também no TJAC, no TJAL, no TJAM e no TJCE. O juscraper passou a ler a lista escondida quando ela existe.

*Fontes:* [#1087](https://github.com/jtrecenti/juscraper/issues/1087) e o [tjsp-criminal](https://github.com/thaislimaf/tjsp-criminal/blob/e1861c40500cc499a075777c715d39f6c8a57205/etapa3_ler.py#L85-L117), de Thaís Lima.

### “Réu Preso” que não quer dizer preso hoje

**O que o sistema faz.** Na lista de partes do primeiro grau do eSAJ, o réu pode vir com a marca “Réu Preso”, em vermelho, ao lado do nome. A marca continua em processos arquivados há anos.

**Por que passa despercebido.** A marca parece descrever a situação atual do réu.

**O efeito na pesquisa.** A marca indica que o réu esteve preso em algum momento do processo, e não que está preso hoje. Usada como situação atual, ela superestima quem está preso. Ela some junto com o nome quando o réu fica oculto (caso seguinte). O juscraper registra a marca na coluna `reu_preso` da tabela de partes, sem o texto da marca no nome. Nas sondagens de 16/12/2026, a marca apareceu no TJSP e no TJAL, e não apareceu nos processos criminais sondados do TJAC, do TJAM e do TJCE, nem em 12 apelações criminais do segundo grau do TJSP.

*Fonte:* [tjsp-criminal](https://github.com/thaislimaf/tjsp-criminal/blob/e1861c40500cc499a075777c715d39f6c8a57205/etapa3_ler.py#L194-L204), de Thaís Lima, e [#1087](https://github.com/jtrecenti/juscraper/issues/1087).

### Réu que some da página do processo

**O que o sistema faz.** Em processos criminais extintos, o TJSP tira da página do processo a linha do réu. Sobra a defesa, em linha própria (“Def. Púb”, “Advogado”), ou só o autor, em geral o Ministério Público. O nome do réu continua no texto da sentença, na busca de julgados de primeiro grau.

**Por que passa despercebido.** A página abre sem erro e com partes. A linha solta da defesa parece uma parte, com o nome do advogado no lugar do nome da parte e “Advogado” no lugar do tipo de parte.

**O efeito na pesquisa.** O processo parece não ter réu, ou parece ter o advogado como parte. No tjsp-criminal, de Thaís Lima, 16 processos com o réu oculto foram abertos com login no portal, e nenhum mostrou o réu; sem login, nem o juscraper nem o pacote `tjsp` do R o mostraram (dezembro de 2026). Numa sondagem de 16/12/2026 com 10 processos criminais cuja sentença, de março de 2012, cita a extinção da punibilidade, 5 não mostravam o réu: 2 só com o autor e 3 com advogados em linhas soltas. O juscraper entrega a linha solta como vem, com o tipo “Advogado” e o nome do advogado na coluna `nome`. Para contar réus, o processo sem linha de réu deve ser tratado como réu oculto, e não como processo sem réu.

*Fontes:* [tjsp-criminal](https://github.com/thaislimaf/tjsp-criminal/blob/e1861c40500cc499a075777c715d39f6c8a57205/etapa3_ler.py#L194-L204) (CHANGELOG 0.2.0), de Thaís Lima, e [#1087](https://github.com/jtrecenti/juscraper/issues/1087).

### Registros que não são do tribunal

**O que os sistemas fazem.**

- **TJPR.** Nas primeiras páginas, a cada cinco linhas, a lista de acórdãos traz um caso da Corte Interamericana de Direitos Humanos, sem número de processo, sem relator e com data fora do filtro.
- **TJRR.** A página traz duas listas, de acórdãos e de decisões monocráticas, cada uma com a sua paginação. Quem lê a paginação errada perde páginas da outra.
- **TJMG.** Quando há recursos repetitivos no resultado, o portal mostra só a contagem por categoria (por exemplo, 1 repetitivo e 2.522 acórdãos), sem a lista.

**O efeito na pesquisa.** No TJPR, 20% das linhas da primeira página não eram do tribunal. No TJRR, as páginas 42 a 65 dos acórdãos se perdiam. No TJMG, a busca parecia vazia.

*Fontes:* [#494](https://github.com/jtrecenti/juscraper/issues/494) (TJPR), [#319](https://github.com/jtrecenti/juscraper/issues/319) e [#826](https://github.com/jtrecenti/juscraper/pull/826) (TJRR), [#612](https://github.com/jtrecenti/juscraper/pull/612) (TJMG).

### Processos antigos que não estão no DataJud

**O que o sistema faz.** O DataJud não tem todos os processos dos tribunais. A busca por número devolve os que ele tem e não diz nada dos outros. Em 27/12/2026, foram pedidos, pelo número, processos de juizados especiais federais que existem, de uma vara por tribunal:

| Tribunal              |   Pedidos |   Encontrados |
|-----------------------|-----------|---------------|
| TRF1 (Amapá)          |        38 |             4 |
| TRF2 (Rio de Janeiro) |        84 |            43 |
| TRF3 (São Paulo)      |        78 |            78 |
| TRF4 (Paraná)         |       112 |           112 |

No TRF1 e no TRF2, a falta se concentra nos mais antigos:

| Ano do número   | TRF1, encontrados   | TRF2, encontrados   |
|-----------------|---------------------|---------------------|
| 2014 a 2016     | 0 de 14             | 0 de 11             |
| 2017            | 0 de 8              | 4 de 25             |
| 2018            | 1 de 12             | 24 de 33            |
| 2019            | 3 de 4              | 15 de 15            |

A cobertura também varia dentro do mesmo tribunal. Num sorteio de processos de 1º grau coletados nos portais em 2020, o DataJud tinha 15 dos 60 do TRF3, todos de 2017 e de varas em geral, e 4 dos 12 do TJRJ.

O 2º grau também pode ter começado depois. Registros de 2º grau no DataJud, pelo ano de ajuizamento, em 27/12/2026:

| Tribunal   |   2014 |   2016 |    2018 |   2019 |   2022 |
|------------|--------|--------|---------|--------|--------|
| TJAC       | 58     | 97     | 374     |  2.631 |  5.129 |
| TJPE       |  2.544 |  8.025 |  23.558 | 49.969 | 75.868 |

Não comparamos esses números com os do próprio tribunal. Um crescimento desse tamanho em poucos anos indica cobertura, e não mais recursos.

**Por que passa despercebido.** A resposta vem com sucesso e com processos de verdade. Só quem compara o que pediu com o que recebeu nota a diferença, e na busca por período não há com o que comparar.

**O efeito na pesquisa.** Contar os processos de 2015 a 2019 nesses tribunais dá uma série que parece crescer, quando parte do crescimento pode ser só cobertura. Antes de montar uma série histórica, compare a contagem com outra fonte, como o Justiça em Números ou o portal do tribunal.

*Fonte:* [#1573](https://github.com/jtrecenti/juscraper/issues/1573). As amostras são pequenas, e não sabemos por que os processos faltam; o TRF5 não foi consultado. Na busca por número, o juscraper avisa quantos não vieram, e quais.

### Tribunal que troca de sistema: a busca antiga continua no ar, com só uma parte das decisões

**O que o sistema faz.** O TJSP está trocando o eSAJ pelo eproc, uma área de cada vez. Entraram no eproc o Juizado Especial Cível e as turmas cíveis do Colégio Recursal (a partir de 31/03/2025), a área cível de primeiro e de segundo grau (a partir de 21/07/2025) e a Fazenda Pública (de 24/08 a 16/11/2026). Família, execução fiscal, criminal e infância estão previstas para 2027. O processo novo dessas áreas já nasce no eproc, e o antigo está sendo levado para lá aos poucos: os do Juizado desde outubro de 2025, os cíveis desde fevereiro de 2026, com término previsto para novembro de 2027. A busca de jurisprudência do eSAJ continua no ar e responde normalmente, mas só com o que foi decidido no eSAJ. O que é decidido no eproc fica num buscador à parte, o do eproc, que mostra só os 1.000 primeiros resultados de cada busca.

**Por que passa despercebido.** A busca antiga não avisa que deixou de cobrir parte do tribunal. O número de decisões cai aos poucos, uma área depois da outra, e a queda se confunde com recesso, greve ou mudança na distribuição de processos.

**O efeito na pesquisa.** Contagem de decisões por mês de julgamento nos dois buscadores, medida em 16/12/2026 (no eSAJ, pela classe do processo; no eproc, pela classe e pela instância):

| Decisões por mês                                |   eSAJ, média de jan. a jul./2025 |   eSAJ, nov./2026 |   eproc, nov./2026 |
|-------------------------------------------------|-----------------------------------|-------------------|--------------------|
| 1º grau, Procedimento do Juizado Especial Cível |                            63.289 |             2.915 |             50.273 |
| 1º grau, Procedimento Comum Cível               |                           106.218 |            32.36  |             66.13  |
| 1º grau, Ação Penal (procedimento ordinário)    |                            15.378 |            16.657 |              0     |
| 1º grau, todas as classes                       |                           637.137 |           399.306 |            204.614 |
| Colégio Recursal, acórdãos                      |                            18.461 |            26.509 |              8.693 |
| 2º grau, acórdãos                               |                            88.202 |            63.197 |             40.194 |

A soma dos dois buscadores volta perto do nível de 2025: quem pesquisa só no eSAJ vê, em novembro de 2026, cerca de 5% das sentenças do Juizado Especial Cível, um terço das do procedimento comum cível e 61% dos acórdãos de segundo grau. O criminal, que ainda não migrou, segue inteiro no eSAJ. A queda no eSAJ começa em agosto de 2025, no Juizado e no cível, e se acentua a partir de novembro de 2025, depois que os processos antigos do Juizado começaram a ser levados, em outubro.

As decisões do eproc não aparecem no eSAJ. Em 144 decisões sorteadas do eproc, de seis dias entre outubro e dezembro de 2026 (72 de primeiro grau, 36 do Colégio Recursal e 36 de segundo grau), nenhuma estava no eSAJ. Dos 25 processos antigos levados ao eproc (com número anterior a ele), 4 ainda tinham no eSAJ alguma decisão anterior à migração, de 2021 a 2025, e nenhuma posterior. Como controle, 45 decisões do eSAJ do mesmo período, buscadas do mesmo modo, foram todas encontradas. Os dois buscadores podem não contar do mesmo modo (o do eproc conta documentos), por isso a comparação de volumes é aproximada.

*Fontes:* cronograma e notícias do TJSP de [13/02/2025](https://www.tjsp.jus.br/Noticias/Noticia?codigoNoticia=106145), [11/06/2025](https://www.tjsp.jus.br/Noticias/Noticia?codigoNoticia=108392), [31/03/2026](https://www.tjsp.jus.br/Eproc/Noticias/Noticia?codigoNoticia=113889), [09/04/2026](https://www.tjsp.jus.br/Noticias/Noticia?codigoNoticia=113957) e [10/12/2026](https://www.tjsp.jus.br/Eproc/Noticias/Noticia?codigoNoticia=116287); medição em [#164](https://github.com/jtrecenti/juscraper/issues/164). O `cjpg` e o `cjsg` do TJSP buscam também no eproc, com `fonte="eproc"` (só nele) ou `fonte="ambos"` (nos dois, somados). O padrão continua `fonte="esaj"`, e a busca só no eSAJ avisa quando o período pedido chega à data em que parte da instância passou a decidir no eproc.

No TJMG, as sentenças e a busca antiga das turmas recursais também continuam no ar quase sem decisões novas. Em 25/12/2026, “dano moral” tinha 71.112 sentenças publicadas em 2016 e 3 em 2025, e a busca antiga das turmas quase não tinha decisões publicadas depois de 2023. As decisões das turmas no PJe, de 2019 a 2026, ficam em outra busca do mesmo portal ([#1335](https://github.com/jtrecenti/juscraper/issues/1335)).

Em 27 e 28/12/2026, achamos o mesmo em outros quatro tribunais. Em todos, procuramos na busca decisões que outra base registra (o ComunicaCNJ no TJAC e o DataJud nos demais):

| Tribunal   | Troca                                                   | Decisões do sistema novo que faltam na busca                                                                  | O que acontece com o total                                                                     |
|------------|---------------------------------------------------------|---------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| TJAC       | eSAJ para eproc                                         | 94 de 97 acórdãos da 1ª Turma Recursal publicados de 03 a 24/11/2026 (97%; IC 95%: 91% a 99%), todos do eproc | 1.253 acórdãos julgados em novembro de 2025 e 752 em novembro de 2026                          |
| TJAM       | eSAJ para Projudi                                       | 12 de 12 processos julgados em novembro de 2026 (IC 95%: 76% a 100%)                                          | 91.971 acórdãos julgados em 2024, 241 em 2025 e nenhum em 2026                                 |
| TJCE       | eSAJ para PJe                                           | 9 de 9 processos do PJe julgados em agosto de 2026 (IC 95%: 70% a 100%)                                       | 5.073 acórdãos julgados em novembro de 2024, 1.762 em 2025 e 227 em 2026                       |
| TJPR       | Sistema antigo para um novo, com números iniciados em 6 | 12 de 12 processos julgados de 03 a 20/11/2026 (IC 95%: 76% a 100%)                                           | Ainda não cai: 83.413 decisões em outubro e novembro de 2025 e 93.750 nos mesmos meses de 2026 |

O que sobra na busca antiga não é uma amostra do tribunal. No TJCE, 19 dos 20 acórdãos mais recentes de novembro de 2026 eram criminais: comparar o cível com o criminal nesses meses mede a troca de sistema. Não achamos busca pública de jurisprudência do eproc do TJAC, e não procuramos a do Projudi do TJAM nem a do PJe do TJCE. Nesses três tribunais, o `cjsg` do juscraper lê só o eSAJ, e a busca que alcança o período da troca emite um `BuscaIncompletaWarning`: desde abril de 2026 no TJAC, setembro de 2024 no TJAM e janeiro de 2024 no TJCE (medições no [#1588](https://github.com/jtrecenti/juscraper/pull/1588) e, das datas, em 29/12/2026).

Como achamos as datas: no TJAC, pelos números do eproc entre as publicações de acórdão do ComunicaCNJ, uma página por mês; no TJAM, contando os acórdãos da busca mês a mês; no TJCE, pelos processos novos do 2º grau que o DataJud registra em cada sistema. No TJCE, a troca pode ter começado antes de 2024, que não medimos. No TJAC, o total da busca não mostra a troca: eram 1.152 acórdãos em abril de 2026, 1.338 em junho e 839 em outubro.

### Processo que mudou de tribunal, com uma cópia parada no antigo

**O que os sistemas fazem.** A Justiça Federal de Minas Gerais era do TRF1 e passou ao TRF6 em agosto de 2022. Os processos mudaram de tribunal e mantiveram o número, que continua dizendo TRF1 (`4.01.38xx`). A consulta do TRF1 ainda mostra a maior parte deles, com as movimentações até a mudança, e não diz que o processo segue em outro lugar. Outros ela não mostra. No DataJud, cada tribunal tem o seu registro do mesmo processo.

**Por que passa despercebido.** Quem procura pelo número vai ao tribunal que ele indica, e o TRF1 responde com um processo que parece completo: classe, partes e movimentações, a última em 2022.

**O efeito na pesquisa.** O processo parece parado há anos, ou não existir. Em 26/12/2026, foram consultados 12 números de Minas nos dois tribunais:

| Situação                                |   Processos |
|-----------------------------------------|-------------|
| No TRF6 com mais andamento que no TRF1  |           7 |
| Só no TRF6                              |           1 |
| Nos dois, com o andamento atual no TRF1 |           1 |
| Só no TRF1                              |           2 |
| Em nenhum dos dois                      |           1 |

Um deles tinha 31 movimentações no TRF1, até 30/08/2022, e 73 no TRF6, até 29/04/2026. No DataJud, de 3.739 números de Minas ajuizados em cinco dias e registrados no TRF6, 2.944 (79%) estavam também no TRF1; quem consultava só o índice do TRF1 perdia os outros. Os processos que começaram no segundo grau (`4.01.0000`) e nas turmas recursais não dizem no número de que estado são, e por isso não dá para saber quais foram para o TRF6.

*Fonte:* [#1470](https://github.com/jtrecenti/juscraper/issues/1470) (sondagens de 26/12/2026). `jus.cpopg` e `jus.vinculos` procuram esses números no TRF6 e, se ele não os tem, no TRF1; o DataJud, consultado pelo número, usa os dois índices; e as consultas do TRF1 avisam.

### Movimentos que não estão no DataJud

**O que o sistema faz.** O DataJud traz os movimentos de cada processo, mas não necessariamente todos. Em 15 processos do TRF3, até a última data de uma coleta feita no portal em 2020, ele tinha 121 movimentos, e o portal, 380 (27/12/2026). Outros registros vêm sem movimento nenhum: 27 de 569 do TJES, em 28/12/2026. Há também movimento sem código nem nome, só com a data: 1.460 de 27.974 na mesma amostra.

**Por que passa despercebido.** O processo aparece, com classe, assunto e órgão julgador, e a lista de movimentos não diz que está incompleta.

**O efeito na pesquisa.** O processo sem movimentos parece parado, e o julgamento que falta parece não ter acontecido. Antes de medir tempo entre atos, confira uma amostra no portal do tribunal.

*Fonte:* [#1575](https://github.com/jtrecenti/juscraper/issues/1575). As amostras são pequenas, de dois tribunais. O `tabela_movimentos` do juscraper deixa vazios o agente e o ramo do movimento sem código.

### Resultado do julgamento no DataJud

**O que o sistema faz.** O DataJud não tem um campo com o resultado do processo. Ele traz os movimentos que o tribunal registrou, como “Procedência” (219) ou “Não-Provimento” (239), e um processo pode ter vários. O `tabela_resultados` do juscraper usa o primeiro julgamento de cada registro e lista os outros em `demais_resultados`.

**Por que passa despercebido.** O movimento é lançado pelo tribunal e pode divergir do que a decisão diz. E o processo sem movimento de julgamento não quer dizer processo sem julgamento.

**O quanto acerta.** As medidas são de 27 e 28/12/2026:

| Amostra                                                                                                   | O que se comparou                                      | Resultado                             |
|-----------------------------------------------------------------------------------------------------------|--------------------------------------------------------|---------------------------------------|
| 236 processos de juizados especiais federais (TRF1 a TRF4), com o resultado anotado por leitura dos autos | O primeiro julgamento, em quatro categorias            | 212 iguais (90%)                      |
| 186 dos processos acima, com a data anotada                                                               | A data da sentença                                     | 177 iguais (95%)                      |
| 40 sentenças do TRT9                                                                                      | O movimento de até 7 dias da sentença com o texto dela | 40 com movimento, nenhuma contradição |
| 75 sentenças do TJES                                                                                      | O mesmo                                                | 63 com movimento, nenhuma contradição |
| 250 acórdãos do TJES, da 2ª instância e das turmas recursais                                              | O mesmo                                                | 248 com movimento, 2 contradições     |

Nas duas contradições, o texto nega o recurso e o movimento registra provimento ou provimento em parte. Em outros 7 acórdãos há mais de um resultado no mesmo dia, porque as duas partes recorreram.

**O efeito na pesquisa.** Uma taxa de procedência tirada dos movimentos tem erro, e o processo sem resultado não pode entrar como improcedente. O primeiro julgamento também não é sempre o que vale no fim: a sentença pode ter sido anulada, e um acordo pode vir antes da sentença de outro pedido. Leia uma amostra das decisões antes de publicar a taxa.

*Fonte:* [#1572](https://github.com/jtrecenti/juscraper/issues/1572). Nas amostras do TRT9 e do TJES, a leitura foi feita por um agente de IA, em trechos das decisões, e em 3 das sentenças do TRT9 o trecho não dizia o resultado. Elas conferem o movimento da data da decisão, e não a escolha do primeiro. Os outros tribunais não foram medidos.

### Processo encerrado que ficou só no sistema antigo

**O que o sistema faz.** A Justiça Federal da 5ª Região trocou de versão do PJe em 2025. O [Ato 423/2025](https://espacomemoria.jfpe.jus.br/biblioteca/atos/Ato_423_2025.pdf) mandou migrar os processos em tramitação para o PJe 2.x. Os outros ficaram no PJe 1.x, que continua no ar com uma consulta para cada seção judiciária (Alagoas, Ceará, Paraíba, Pernambuco, Rio Grande do Norte e Sergipe). A consulta do PJe 2.x, a única das varas e dos juizados que a página de busca processual do tribunal lista, responde que não achou nada, sem dizer que o processo pode estar na outra.

**Por que passa despercebido.** A resposta é a mesma do número que não existe e do processo em segredo de justiça.

**O efeito na pesquisa.** Quem consulta uma lista de processos perde sobretudo os encerrados, e o que sobra parece mais lento e menos resolvido do que é. Em 26/12/2026, 13 de 13 ações civis públicas que o DataJud registra no 1º grau do TRF5 (sete com número de 2023 e seis com número mais antigo) não apareciam no PJe 2.x. No DataJud, todas tinham baixa definitiva.

| Onde os números foram procurados (26/12/2026)                   | Resultado                                              |
|-----------------------------------------------------------------|--------------------------------------------------------|
| PJe 2.x, 15 números: os 13 e mais um de Alagoas e um de Sergipe | nenhum achado                                          |
| PJe 1.x, 6 dos 15, de cinco seções                              | os 6 achados                                           |
| PJe 1.x do Ceará                                                | erro 503 em quase todos os pedidos, em três tentativas |

Dos 6, cinco tinham como último evento a baixa definitiva, e o de Alagoas, uma certidão de trânsito em julgado. Um deles veio da Justiça estadual e manteve o número do TJPE. O processo migrado também aparece no PJe 1.x, numa cópia que termina no envio ao “outro sistema eletrônico”; um processo baixado já no PJe 2.x aparece nele. No DataJud, 811.710 dos 1.442.610 processos de 1º grau no PJe do TRF5 (56%) têm baixa definitiva. É o máximo que pode estar nessa situação, e não a medida dela, porque a conta inclui os que foram baixados já no PJe 2.x.

No TJPE, que usa o mesmo sistema, a consulta mostra processo arquivado: um de três consultados, todos com baixa no DataJud, apareceu. Os outros dois, de 2014 e 2015, não, e não sabemos por quê.

**Os processos ligados, no sistema antigo.** A página do processo no PJe 1.x não diz qual é o principal: em 26/12/2026, a de três embargos à execução fiscal não trazia esse campo. O formulário tem a busca por “Processo associado/originário/referência”, que parte do principal, mas ela nem sempre responde:

| Seção (26/12/2026)                                   | Busca por processo associado                                                                       |
|------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| Sergipe, execução fiscal com um embargo conhecido    | só o embargo, em 47 segundos                                                                       |
| Sergipe, execução fiscal do IBAMA                    | 147 processos, em 40 segundos                                                                      |
| Pernambuco, execução fiscal com um embargo conhecido | sem resposta: o portal corta aos 60 segundos                                                       |
| Alagoas, dois processos                              | sem resposta: aos 60 segundos, a página “Requisição Rejeitada”, que diz que o acesso foi bloqueado |

Dos 147, os 15 da primeira página incluem um processo que cita essa execução nas peças e outros sem relação aparente com ela, como ações de servidores contra o IBAMA. A lista não diz por que cada um está ali. Além disso, a busca guarda o que foi preenchido na anterior: quem procura um número e, em seguida, um processo associado recebe só o que atende aos dois, sem aviso.

*Fontes:* [consultas do PJe](https://www.trf5.jus.br/index.php/pje) e Atos 423 e [454/2025](https://www.jfal.jus.br/noticias/6482/Ato%20da%20Presidencia%20454-2025.%20Suspensa%CC%83o%20prazo%20-%20migrac%CC%A7a%CC%83o%20PJe%20(1).pdf) do TRF5; sondagens de 26/12/2026. O `cpopg` do TRF5 procura no PJe 1.x da seção judiciária o que o 2.x não acha, com o extra `captcha`; sem ele, um aviso diz que o 1.x não foi consultado. O `vinculos` só confere se o número está no 1.x, e não traz os vínculos de lá.

### Processo que mudou de sistema, com a cópia parada como “arquivado”

**O que os sistemas fazem.** Quando o tribunal leva um processo do eSAJ para outro sistema, a consulta do eSAJ pode continuar a mostrá-lo, com a história cortada no dia da mudança e uma situação que parece o fim do processo. O processo que já nasceu no sistema novo não aparece, e a resposta é a mesma do número que não existe. Processos consultados em 27/12/2026:

| Tribunal   | Só no sistema novo, e não achado no eSAJ   | Cópia parada no eSAJ   | O que a cópia diz                                   |
|------------|--------------------------------------------|------------------------|-----------------------------------------------------|
| TJAM       | 5 de 8                                     | 3 de 8                 | “Arquivado” e “Processo transferido para o PROJUDI” |
| TJCE       | 3 de 4                                     | 1 de 4                 | “Remetido a outro foro” e “Migração SAJ PJe”        |
| TJAC       | 2 de 2                                     | 0 de 2                 |                                                     |
| TJSP       | 1 de 2                                     | 1 de 2                 | “Cancelado” e “migração para outro sistema”         |

Contamos só os processos que correm no sistema novo. São poucos, e a tabela mostra que o caso existe, e não com que frequência.

**Por que passa despercebido.** A página abre sem erro, com partes, classe e movimentações. O aviso da mudança é só mais uma linha entre as movimentações.

**O efeito na pesquisa.** A duração do processo sai menor, e a transferência conta como encerramento. Um processo do TJAM terminava em 30/01/2025 no eSAJ e foi julgado em 19/11/2026. Um do TJCE terminava em 13/11/2023 e seguia em andamento em novembro de 2026. Antes de medir duração ou arquivamento, separe as linhas em que a coluna `outro_sistema` do juscraper está preenchida (`df[df["outro_sistema"].isna()]` tira as cópias paradas). Vazia, ela não prova que o processo segue no eSAJ. Preenchida, ela diz que a mudança foi registrada: não vimos processo que tenha voltado ao eSAJ, mas, se houver, ele também sai marcado, com movimentações posteriores à mudança. Em dados de outra origem, procure “migração”, “transferido” e “remetido” nas movimentações, e não só na última: no TJSP, a publicação da remessa no diário vem depois dela.

*Fonte:* consultas de 27/12/2026, comparadas com o DataJud ([#1588](https://github.com/jtrecenti/juscraper/pull/1588)). O `cpopg` e o `cposg` do juscraper entregam o que o eSAJ mostra e avisam nos dois casos. O aviso de `nao_encontrado`, nesses tribunais, diz que o processo pode correr no outro sistema. A cópia parada do TJAM, do TJCE e do TJSP emite um `ProcessoEmOutroSistemaWarning`, com o número e a data da mudança, e traz o nome do sistema novo na coluna `outro_sistema` (em `basicos`, no `cpopg`); no TJAC, não vimos nenhuma cópia, e por isso não sabemos reconhecê-la. A frase da mudança no TJCE e no TJSP foi lida na consulta de 1º grau; no 2º, o juscraper procura a mesma, e não a conferimos. O aviso diz também o `cd_processo`, porque um número pode ter vários autos, e só um deles ter mudado. No TJAM e no TJSP, o `baixar_acordaos_por_processo` emite o mesmo aviso quando não acha a decisão (`motivo_falha="sem_acordao"`) e a página registra a mudança: a decisão pode estar no sistema novo.

### Decisões monocráticas que param numa data

**O que o sistema faz.** No buscador de jurisprudência do eproc do TJSP, as decisões monocráticas do 2º grau param em 13/11/2026. Em 25/12/2026, a busca por “recurso” achava 10.722 monocráticas julgadas de 14/10 a 13/11/2026 e nenhuma de 14/11 a 25/12/2026. Os acórdãos do mesmo grau continuavam entrando: 48.385 no segundo período. Não se sabe se o tribunal deixou de publicá-las ali ou se a carga está atrasada.

**Por que passa despercebido.** A busca do período sem decisões responde “0 documentos encontrados”, como a de um termo que não existe.

**O efeito na pesquisa.** Uma série mensal de monocráticas cai em novembro e vai a zero em dezembro, sem que os desembargadores tenham deixado de decidir sozinhos.

*Fonte:* [#1324](https://github.com/jtrecenti/juscraper/issues/1324) (contagens de 25/12/2026).

### Busca que para numa data, ou com um intervalo vazio no meio

**O que os sistemas fazem.** Em vários tribunais, a busca de jurisprudência deixou de receber decisões a partir de uma data, ou tem um intervalo quase vazio, e continua a responder normalmente. O tribunal não parou: processos que o DataJud ou o ComunicaCNJ registram como julgados no período não têm a decisão na busca. As amostras, com os intervalos de confiança, estão em [Cobertura por tribunal](cobertura-por-tribunal.html.md#buscas-de-jurisprudencia-com-falta-conhecida). Medições de 27 a 30/12/2026:

| Busca         | O que falta                                                                          | Contagem no portal                                                                                                                        |
|---------------|--------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------|
| TJAL          | Tudo desde outubro de 2026; a última publicação é de 29/09                           | Julgados em novembro: 9.031 em 2025, 0 em 2026                                                                                            |
| TJBA          | Acórdãos das turmas recursais 1 a 5 desde 19/05/2026; quase todo o resto desde 07/10 | Publicadas em outubro: 23.992 em 2025, 2.987 em 2026; em novembro: 21.618 e 0                                                             |
| TJPB          | Quase tudo de 26/08 a 14/12/2026                                                     | De setembro a novembro, 13.416 acórdãos e 13.835 monocráticas em 2025; 436 e 716 em 2026. Acórdãos de 1º a 14/12: 0; de 15 a 29/12: 2.623 |
| TJPI          | Quase tudo desde julho de 2026                                                       | “Recurso”, publicadas em novembro: 3.684 em 2024, 1.715 em 2025, 91 em 2026                                                               |
| TJRO          | De 24/10 a 04/11/2026                                                                | Julgadas nesses 12 dias: 2.393 em 2025, 3 em 2026                                                                                         |
| TJRS          | A maior parte desde 02/10/2026                                                       | Publicadas em outubro: 70.471 em 2025, 27.456 em 2026; em novembro: 62.369 e 8.986                                                        |
| TJTO          | Tudo depois de 15/10/2026                                                            | Acórdãos julgados em novembro: 2.433 em 2025, 0 em 2026                                                                                   |
| TJTO          | Quase tudo em outubro de 2025                                                        | Acórdãos julgados: 166 em outubro de 2025, 2.433 no mês seguinte                                                                          |
| Falcão, TRT10 | Acórdãos, sentenças e monocráticas desde a segunda metade de novembro de 2026        | Últimos acórdãos juntados em 22/11, sentenças em 16/11 e monocráticas em 23/11. Em dezembro, até o dia 29, zero nas três                  |
| Falcão, TRT14 | Acórdãos, sentenças e monocráticas desde o fim de outubro de 2026                    | Últimos acórdãos juntados em 23/10, sentenças e monocráticas em 28/10. Acórdãos juntados em novembro: 1.058 em 2025, 0 em 2026            |
| Falcão, TRT16 | Quase todos os acórdãos desde abril de 2026                                          | Juntados em fevereiro de 2026: 612; em abril: 176; de maio a agosto: 9; de setembro em diante: 0                                          |

**A causa: a carga para, e a busca não.** A busca lê uma cópia das decisões, que uma rotina abastece. Quando a rotina para, a busca responde com o que já tinha. Em dois tribunais, a data em que cada registro entrou na base mostra isso:

| Busca   | Última carga vista antes da parada   | Primeira carga vista depois   | O período parado, em 30/12/2026   |
|---------|--------------------------------------|-------------------------------|-----------------------------------|
| TJRO    | 23/10/2026, às 21h27                 | 03/11/2026, às 11h09          | Continua com 3 decisões           |
| TJPB    | 25/08/2026, às 20h03                 | 15/12/2026, às 12h09          | Continua quase vazio              |

Nos dois, a carga voltou só com as decisões novas e não repôs as do período parado. O intervalo do TJTO em outubro de 2025 também continuava quase vazio mais de um ano depois. O TJRS é o contraexemplo: um acórdão de setembro de 2025 entrou em março de 2026, e um lote grande, com decisões desde junho, no fim de agosto. No TJAL, no TJBA, no TJPI, no TJRS e no TJTO, a carga que parou, ou que passou a trazer só uma parte, é a explicação mais provável para a falta de 2026, mas não sabemos por que parou nem se o período será reposto.

No TJBA, cada sistema de origem parou num dia: o Projudi (turmas recursais 1 a 5) em 18/05/2026, os acórdãos das câmaras em 06/10, os da 6ª Turma Recursal em 08/10 e as monocráticas do 2º grau em 30/10. O tribunal já registrou problema parecido: a [ata de uma reunião de 02/10/2025](https://www.tjba.jus.br/portal/wp-content/uploads/2025/10/ATA-DA-REUNIAO-2025.pdf) diz que a consulta não era atualizada desde fevereiro daquele ano, por uma limitação do sistema depois da entrada das decisões do Projudi. A ata não explica a parada de 2026.

No TJRS, nove dos 15 processos ausentes eram da mesma câmara, mas a contagem cai no tribunal inteiro.

**Por que passa despercebido.** A busca responde “nenhum resultado”, ou traz só o que tem, sem aviso. O intervalo curto se dilui no mês: no TJRO, outubro de 2026 parece só 30% menor que o do ano anterior. E o total do ano pode parecer normal: o do TJPI em 2026 é o dobro do de 2025, quase todo do primeiro semestre.

**O efeito na pesquisa.** A série cai a zero sem que o tribunal tenha julgado menos, e uma amostra do ano inteiro fica só com os primeiros meses. Antes de coletar, conte as decisões mês a mês e compare com os mesmos meses do ano anterior. Meses depois, repita a contagem: o que era atraso terá entrado. O que continuar faltando pode não entrar mais: busque em outra fonte, como o `listar_comunicacoes` do ComunicaCNJ ou, no TJAL, a [consulta de 2º grau](cobertura-por-tribunal.html.md#baixar-acordaos-do-tjal-que-a-busca-nao-tem).

*Fonte:* [#1588](https://github.com/jtrecenti/juscraper/pull/1588), [#1603](https://github.com/jtrecenti/juscraper/pull/1603) (TJPB e a repetição das contagens em 29/12), [#1613](https://github.com/jtrecenti/juscraper/pull/1613) (Falcão, em 30/12) e [#1620](https://github.com/jtrecenti/juscraper/pull/1620) (as datas de carga, em 30/12). O juscraper devolve o que o portal traz. No TJAL, no TJBA, no TJPB, no TJPI, no TJRO, no TJRS, no TJTO e no Falcão, a busca que alcança o período emite um `BuscaIncompletaWarning`, com a data e os números da medição. No Falcão, o `contar_por_tribunal` conta os documentos de todos os tribunais num pedido, e o que parou aparece com zero ([exemplo](cobertura-por-tribunal.html.md#conferir-os-tribunais-do-trabalho-antes-de-coletar)).

### Base que troca de composição sem que o total mostre

**O que o sistema faz.** Na busca do TJBA, as turmas recursais 1 a 5 eram a maior parte das decisões até 2024 e viraram uma fração pequena em 2025, enquanto o 2º grau cresceu. Decisões por mês de publicação, em 30/12/2026:

| Mês              |   Total da busca |   Turmas recursais 1 a 5 |   2º grau |
|------------------|------------------|--------------------------|-----------|
| Novembro de 2023 |           17.881 |                   15.184 |     2.262 |
| Novembro de 2024 |           17.503 |                   13.916 |     3.034 |
| Novembro de 2025 |           21.618 |                    2.572 |    17.609 |

**Por que passa despercebido.** O total do mês sobe um pouco de 2024 para 2025 e parece normal. A falta de um lado é coberta pelo que entrou do outro.

**O efeito na pesquisa.** Uma série de todas as decisões compara juizados, até 2024, com câmaras, em 2025. Mudam os temas, os valores e as taxas de provimento, sem que os julgadores tenham mudado. Conte e analise o 2º grau e as turmas recursais em separado.

*Fonte:* contagens de 30/12/2026 ([#1620](https://github.com/jtrecenti/juscraper/pull/1620)). No juscraper, os filtros são `segundo_grau`, `turmas_recursais` e `orgaos`.

### O primeiro grau que entra na busca de um mês para o outro

**O que o sistema faz.** Em novembro de 2026, a busca de jurisprudência do TJSC passou a trazer em massa as decisões de varas e juizados. Até outubro, quase só trazia as do Tribunal e das turmas recursais. Decisões por mês de julgamento, em 28/12/2026:

| Mês              |   Total da busca |   De varas e juizados |
|------------------|------------------|-----------------------|
| Novembro de 2024 |           27.319 |                 0     |
| Novembro de 2025 |           29.22  |                 0     |
| Outubro de 2026  |           44.317 |                22     |
| Novembro de 2026 |           96.153 |                54.642 |

Separamos o primeiro grau pelo nome do órgão, e alguns órgãos podem ter ficado de fora dessa conta. As sentenças eram 9 em outubro e 19.076 em novembro.

A mudança foi do tribunal. Segundo o [comunicado do TJSC](https://www.tjsc.jus.br/web/processo-eletronico-eproc/comunicados-eproc/-/asset_publisher/IVOd1XEqYaAc/content/id/30708506), as sentenças, decisões, despachos e termos de audiência do primeiro grau, sem sigilo, passaram a ser consultáveis em 25/11/2026, e só os emitidos dessa data em diante. O primeiro grau anterior a essa data continua quase todo fora da busca.

**Por que passa despercebido.** A busca é a mesma, com o mesmo nome e o mesmo formulário, e nada avisa que ela passou a cobrir outra instância.

**O efeito na pesquisa.** O número de decisões mais que dobra de um mês para o outro, e o salto não é do tribunal. Para comparar períodos, filtre o tipo: os acórdãos do Tribunal e das turmas foram 14.393 em novembro de 2025 e 19.013 em novembro de 2026.

*Fonte:* contagens de 28/12/2026 ([#1588](https://github.com/jtrecenti/juscraper/pull/1588)). No juscraper, o filtro é `tipo_documento`, e a busca de todos os tipos que alcança novembro de 2026, no inteiro teor ou sem termo, avisa do salto.

### Busca no inteiro teor que não lê as decisões do sistema novo

**O que o sistema faz.** O formulário de jurisprudência do TJRS deixa escolher entre procurar na ementa, que é o padrão, e procurar em todo o inteiro teor. A segunda opção só procura nas decisões do Themis, o sistema antigo. As do eproc, em que o tribunal passou a julgar aos poucos a partir de 2019, estão na base e aparecem na busca pela ementa, mas a busca no inteiro teor não acha nenhuma. O texto delas vem codificado, em Base64, na resposta do portal, e é provável que o índice de busca não o leia. Em 158 decisões do eproc julgadas em março de 2021, em março de 2023 e de setembro a novembro de 2026, vistas em 24/12/2026, o texto veio em todas, e em nenhuma vazio.

**Por que passa despercebido.** A opção se chama “Pesquisa em todo o Inteiro teor” e devolve milhares de decisões, sem aviso. Nos anos anteriores ao eproc, ela traz mais decisões que a busca na ementa, como se espera.

**O efeito na pesquisa.** Decisões com a palavra “recurso” julgadas em março de cada ano, medidas em 23/12/2026 (do eproc são as de número começado em 5):

|   Julgadas em março de |   Busca na ementa |   Das quais do eproc |   Busca no inteiro teor |   Das quais do eproc |
|------------------------|-------------------|----------------------|-------------------------|----------------------|
|                   2019 |            26.696 |                1     |                  43.418 |                    0 |
|                   2020 |            10.894 |                1.282 |                  15.364 |                    0 |
|                   2021 |            20.176 |                8.549 |                  14.356 |                    0 |
|                   2022 |            23.893 |               16.95  |                   8.407 |                    0 |
|                   2023 |            32.668 |               29.066 |                   4.01  |                    0 |
|                   2024 |            31.84  |               31.09  |                 925     |                    0 |
|                   2025 |            40.487 |               39.282 |                 763     |                    0 |
|                   2026 |            68.067 |               66.897 |                  22     |                    0 |

Uma série anual feita com a busca no inteiro teor cai mais de 99% entre 2019 e 2026 sem que o tribunal tenha julgado menos. Até o começo de 2019, a busca no inteiro teor serve; depois, só a busca na ementa cobre os dois sistemas, e as decisões do eproc que trazem o termo só no corpo do voto não são achadas por nenhuma das duas.

*Fonte:* [#1301](https://github.com/jtrecenti/juscraper/pull/1301) (medição de 23/12/2026) e [#1325](https://github.com/jtrecenti/juscraper/issues/1325) (o texto das decisões do eproc, 24/12/2026). O `cjsg` do TJRS procura na ementa, como o site, e no inteiro teor com `buscar_em="inteiro_teor"`; essa busca avisa quando o período pedido chega às decisões do eproc. O texto de cada decisão, dos dois sistemas, sai decodificado na coluna `inteiro_teor`.

### Processo do sistema antigo que só aparece pelo número antigo

**O que o sistema faz.** A busca de jurisprudência do TJRS tem um campo para o número do processo e guarda um número só por decisão. Nas do eproc, é o número CNJ; nas do Themis, o sistema anterior, é o antigo, de 11 dígitos. O processo `0091615-08.2016.8.21.7000` tem duas decisões na busca, guardadas como `70068814219`. Em 30/12/2026, o campo do número dava zero com o CNJ e as duas com o número antigo.

**Por que passa despercebido.** O portal responde com sucesso e zero resultados, como faz com o processo que não está na base. O CNJ aparece no texto da decisão, e parece natural procurar por ele.

**O efeito na pesquisa.** Quem confere uma lista de números CNJ conclui que os processos antigos não foram julgados, ou que a base está incompleta. O CNJ entre aspas na busca pelo inteiro teor achou as duas decisões do exemplo. Nas decisões de 2010 e antes que vimos, o texto não traz o CNJ, e só o número antigo serve.

*Fonte:* sondagem de 30/12/2026. No juscraper, o filtro `numero_processo` do `cjsg` do TJRS aceita os dois números e avisa quando recebe um CNJ que não começa em 5, como os do eproc.

### Busca no inteiro teor que só alcança os acórdãos recentes

**O que o sistema faz.** A busca de jurisprudência do STF tem a opção de pesquisar no inteiro teor. Ela só acha a palavra nos acórdãos cujo texto está na base do portal, e isso quase só acontece nos julgados de 2012 em diante. Em 24/12/2026, tinham o texto 119.630 dos 119.658 acórdãos julgados desde 2012, e 2.657 dos 254.810 anteriores (1%). Parte desses antigos vem de documento digitalizado, com palavras fora de ordem ou faltando. As 767.825 decisões monocráticas tinham todas o texto, que já entra na busca comum.

**Por que passa despercebido.** Os acórdãos antigos estão na base, com ementa e ata, e aparecem na busca comum. O portal não avisa que, neles, a opção não tem onde procurar.

**O efeito na pesquisa.** A série por ano cresce por causa do acervo, e não do tribunal. Acórdãos com a palavra “terceirização”, medidos em 24/12/2026:

|   Julgados em |   Busca comum |   Com o inteiro teor |
|---------------|---------------|----------------------|
|          2006 |             1 |                    1 |
|          2008 |             0 |                    0 |
|          2010 |             5 |                    5 |
|          2011 |             3 |                    7 |
|          2012 |             7 |                   11 |
|          2014 |            17 |                   47 |
|          2018 |            28 |                   53 |
|          2024 |           457 |                  630 |

Até 2010, a opção não acrescenta nada nessa busca; em 2014, quase triplica o resultado. Quem compara os dois períodos com a opção ligada compara buscas diferentes.

*Fonte:* [#1337](https://github.com/jtrecenti/juscraper/issues/1337) (medições de 24/12/2026). O juscraper procura no inteiro teor com `buscar_em="inteiro_teor"` e traz o texto dos acórdãos na coluna `inteiro_teor`, que sai vazia quando o STF não tem o texto.

### Estatística oficial com anos que faltam

**O que o sistema faz.** O STF publica num arquivo o movimento de processos por ano, desde 1940. Em 27/12/2026, o arquivo ia até 2019 e pulava para 2024, sem 2020 a 2023. A linha de 2024 tem só os primeiros meses: 15.036 processos recebidos, contra 93.197 em 2019. O critério também muda no meio: em 2019, os processos distribuídos são 87.595, e a outra estatística do tribunal, por classe, dá 42.310 distribuídos e 45.306 registrados à Presidência, que somam 87.616. Nos anos anteriores, o arquivo parece contar só os primeiros (55.201 em 2018, contra 55.227 por classe).

**Por que passa despercebido.** Os anos estão em três quadros separados, e nenhum aviso diz que faltam quatro. O quadro de 2024 se chama só “Ano Atual”.

**O efeito na pesquisa.** Um gráfico feito com a tabela mostra uma queda de mais de 80% entre 2019 e 2024 e um salto na distribuição em 2019. Nenhum dos dois aconteceu.

*Fonte:* o [arquivo do STF](https://www.stf.jus.br/arquivo/cms/publicacaoBOInternet/anexo/movimentacao.mhtml), medido em 27/12/2026. O juscraper traz os números como estão no `listar_estatisticas`, com a coluna `ano_em_curso` para o ano incompleto.

### Acórdãos antigos que faltam na busca do STF

**O que o sistema faz.** A busca de jurisprudência do STF não reúne todos os acórdãos que o tribunal publicou. Em 27/12/2026, ela tinha 4.068 acórdãos publicados em 2006, e a estatística oficial do STF registra 11.421 no mesmo ano.

**Por que passa despercebido.** A busca filtra por data de publicação e dá um total exato, sem dizer que há acórdãos fora dela.

**O efeito na pesquisa.** Uma série anual feita com o total da busca mede o acervo da busca, e não a produção do tribunal. Em 2006, ela mostraria pouco mais de um terço dos acórdãos.

*Fonte:* conferência de 27/12/2026, só do ano de 2006. O juscraper devolve o total da busca em `contar_decisoes`, e a página do STF traz o aviso.

### Acórdãos do STF que recebem o PDF de outro

**O que o sistema faz.** Nos acórdãos antigos, o endereço do PDF que a busca do STF informa leva só a classe e o número do processo. Quando o mesmo processo tem mais de um acórdão da mesma classe, o endereço é igual para todos, e o portal responde sempre o mesmo PDF. O ACO 312 AgR tem acórdãos de 1983, 2003 e 2007, e vem sempre o de 20/02/2003. A AP 252 tem um de 1978 e outro de 1979, e vem o de 31/10/1979.

**Por que passa despercebido.** O PDF vem inteiro, da classe e do número pedidos. Só a data do julgamento, na primeira página, mostra que é outro.

**O efeito na pesquisa.** O voto lido ou classificado pode ser de outro julgamento. Em 1.198 acórdãos de ACO, Inq e AP julgados até 2011, 11 dividiam o endereço com outro.

*Fonte:* sondagem de 27/12/2026. O `baixar_acordaos` do juscraper avisa quando a tabela traz os acórdãos que dividem o endereço; quando ela traz só um deles, não há como saber.

### Operadores antigos que a busca do STF lê como palavras

**O que o sistema faz.** Artigos e manuais trazem buscas com `adj3` e `prox1`, operadores que limitam a distância entre as palavras. A busca atual do STF não os conhece e procura “adj3” no texto da decisão. Hoje, a distância se escreve depois das aspas: `"direito saúde"~3`.

**Por que passa despercebido.** A resposta é zero, sem erro, igual à da busca que não achou nada.

**O efeito na pesquisa.** Refazer a busca de um artigo antigo dá a impressão de que os acórdãos sumiram. Em 27/12/2026, `direito adj3 saúde` e `direito prox1 saúde` davam zero acórdãos, e `"direito saúde"~3`, 1.467.

*Fonte:* sondagem de 27/12/2026. O juscraper manda o termo como ele vem, e a página do STF mostra a forma atual.

### Decisões que a busca na ementa não mostra

**O que o sistema faz.** O formulário de jurisprudência do TJSC deixa escolher entre procurar na ementa e procurar no inteiro teor, e tem um filtro com 11 tipos de documento, de acórdãos a sentenças. As decisões monocráticas, os despachos e os documentos do primeiro grau quase nunca têm ementa. Na busca pela ementa, eles não aparecem, mesmo quando o tipo é escolhido no filtro.

**Por que passa despercebido.** O filtro aceita o tipo e responde com sucesso, com poucas decisões ou com “0 documentos encontrados”, igual à busca que de fato não achou nada.

**O efeito na pesquisa.** Quem procura monocráticas na ementa conclui que há poucas, quase todas antigas. Decisões com a palavra “direito”, medidas em 24/12/2026:

| Tipo de documento                                 |   Busca na ementa | Busca no inteiro teor   |
|---------------------------------------------------|-------------------|-------------------------|
| Acórdãos do Tribunal de Justiça                   |           707.645 | 2.239.149               |
| Decisões Monocráticas do Tribunal de Justiça      |            13.344 | 981.883                 |
| Despachos/Decisões da Vice-Presidência            |             0     | 186.293                 |
| Acórdãos das Turmas Recursais                     |            94.614 | 273.117                 |
| Decisões Monocráticas das Turmas Recursais        |             0     | 48.777                  |
| Acórdãos das Turmas de Uniformização              |           397     | 1.028                   |
| Decisões Monocráticas das Turmas de Uniformização |             0     | 397                     |
| Acórdãos do Conselho da Magistratura              |           495     | 1.782                   |
| Sentenças                                         |             0     | 77.583                  |
| Despachos/Decisões do Primeiro Grau               |             0     | 152.308                 |
| Termos de Audiência do Primeiro Grau              |             0     | 3.825                   |

No TJPR, a busca também começa na ementa, e o formulário oferece “INTEIRO TEOR” e “AMBAS”. Ficam de fora as decisões monocráticas publicadas sem ementa e os acórdãos que só trazem o termo no voto. A opção “INTEIRO TEOR” não resolve sozinha, porque deixa de fora as decisões com o termo só na ementa. Registros da busca “dano moral” julgada em março de 2025, medidos em 26/12/2026 (os totais do portal incluem os precedentes da Corte Interamericana que ele mistura à lista):

| Tipo de decisão   |   “EMENTA” | “INTEIRO TEOR”   |   “AMBAS” |
|-------------------|------------|------------------|-----------|
| Todas             |      4.013 | 8.732            |     8.792 |
| Só monocráticas   |    275     | não medido       |   778     |

Nessa busca, a maior parte do que falta na ementa é de acórdãos. No TJPR, a lista da busca no inteiro teor mostra ainda o começo da decisão no lugar da ementa que não existe, sem dizer que não é uma ementa; o juscraper deixa a coluna `ementa` vazia nessas linhas.

No TRF2 e no TRF4, o formulário já começa no inteiro teor, e quem muda para “Ementa” perde as decisões sem ela: “dano moral” cai de 59.788 documentos para 22.004 no TRF2 e de 200.080 para 28.820 no TRF4 (26/12/2026). As monocráticas e as decisões da Vice-Presidência não têm ementa, e no TRF4 quase nenhum acórdão recente das turmas recursais tem.

*Fontes:* [#1461](https://github.com/jtrecenti/juscraper/issues/1461) (TJPR; o `cjsg` procura na ementa, e nas duas com `buscar_em="inteiro_teor"`) e [#1332](https://github.com/jtrecenti/juscraper/issues/1332) (TJSC). O `cjsg` do TJSC procura na ementa, e no inteiro teor com `buscar_em="inteiro_teor"`; o filtro `tipo_documento` recebe os nomes da tabela. O `cjsg` do TJSC e o do TJRN, onde só os acórdãos e umas poucas monocráticas têm ementa, emitem um `TermoSoNaEmentaWarning` na busca que alcança os tipos sem ementa, e o do TRF2 e o do TRF4, na que os pede em `tipo_documento` com `buscar_em` fora do inteiro teor ([#1462](https://github.com/jtrecenti/juscraper/issues/1462)).

### Número do processo que não acha o próprio processo

**O que o sistema faz.** Os formulários de jurisprudência do TJPR e do TJMG têm um campo para as palavras e outro para o número do processo. O número escrito no campo das palavras é procurado no texto da decisão, que muitas vezes não cita o próprio número. No TJPR, em 27/12/2026, 5 de 12 processos julgados em março de 2021 não apareceram assim; o que foi procurado depois no campo do número estava na busca. No TJMG, o processo `0214365-85.2013.8.13.0518` não apareceu pelas palavras em 27/12/2026, e apareceu em 29/12/2026 pela “Pesquisa por Número”, com o acórdão de 14/10/2026.

**Por que passa despercebido.** O portal responde com sucesso e zero resultados, como faz com o processo que de fato não está na base. No TJPR, o total ainda sai como 1, porque ele soma a toda busca um precedente da Corte Interamericana.

**O efeito na pesquisa.** Quem confere uma lista de processos pelo número conclui que parte deles não foi julgada, ou que a base do tribunal está incompleta. Use sempre o campo do número. No TJMG, essa pesquisa só alcança os acórdãos: a decisão monocrática do mesmo processo fica em outra base, e não aparece.

*Fonte:* sondagens de 27 e 29/12/2026. No juscraper, o `cjsg` dos dois tribunais tem o filtro `numero_processo`, e avisa quando o termo da busca é só um número CNJ.

### Resposta que pesa mais que o conteúdo

**O que os sistemas fazem.** O TJRS manda o inteiro teor de cada decisão duas vezes na mesma resposta, em dois campos, além de 1,7 MB de contagens auxiliares por página. Uma página de 10 decisões chega a 13,9 MB. No TJSC, uma página de 500 decisões, na busca pelo inteiro teor, chega a 25,5 MB (30/12/2026).

**O efeito na pesquisa.** Baixar a base inteira do TJRS, cerca de 11,6 milhões de documentos, significaria trafegar algo como 16 TB, a maior parte repetida. O custo de coletar recai sobre quem pesquisa, e também sobre o próprio tribunal, que serve esse volume.

### Identificador que não identifica

**O que os sistemas fazem.** No TJBA, o código de cada decisão é calculado a partir do texto, e não do documento: 444 de 11.361 decisões repetem o código de outra, e 3 vêm sem código. Na nova API do TJMT, as decisões monocráticas antigas vêm com o identificador zero: as 20 primeiras de uma busca por “dano moral”, todas iguais.

**O efeito na pesquisa.** Ao remover duplicatas pelo código, decisões diferentes são apagadas. No TJBA, 2 decisões distintas sumiram assim.

*Fontes:* [#694](https://github.com/jtrecenti/juscraper/pull/694) (TJBA), [#490](https://github.com/jtrecenti/juscraper/issues/490) (TJMT). No TJBA, o juscraper identifica a decisão pelo código, pelo processo, pela data de publicação, pelo órgão julgador e pelo texto; na que vem sem código, acrescenta o relator, a classe e o tipo. O texto entra porque duas decisões diferentes podem ter os outros quatro iguais: em 25/12/2026, um caso entre as 594 linhas do SAJ publicadas em 15/03/2016, e nenhum em outros 15 dias, de 2012 a 2026.

### O que é público no processo não é aleatório

**O que o sistema faz.** No primeiro grau do eSAJ, parte dos documentos ligados às movimentações só abre com a senha do processo, dada às partes no cartório. O link desses documentos não leva ao arquivo, e sim a um formulário de senha.

**Por que passa despercebido.** Não há erro. A coleta de documentos só fica menor.

**O efeito na pesquisa.** A restrição segue um padrão. Sentenças, decisões e despachos vêm públicos. Certidões, intimações, cartas e decursos de prazo vêm sob senha: 19 de 58 documentos no TJSP, 29 de 33 no TJAM e 369 de 416 no TJCE, nos processos sondados. Um estudo sobre comunicação de atos e prazos fica com a base enviesada para os atos decisórios.

*Fonte:* [#481](https://github.com/jtrecenti/juscraper/issues/481) (aberta, novembro de 2026).

### Busca com aspas que perde a sigla entre parênteses

**O que o sistema faz.** O portal de notícias do STF aceita aspas para procurar uma expressão exata. Só que as notícias costumam escrever a sigla do processo entre parênteses, “(ADI) 3510”, e às vezes o número com ponto, “RE 349.703”. Para o portal, nada disso é igual a “ADI 3510”.

**Por que passa despercebido.** A busca com aspas parece a mais precisa, e traz notícias que são mesmo do processo. Nada indica que outras ficaram de fora.

**O efeito na pesquisa.** Em 27/12/2026, a busca por “ADI 3510” entre aspas, o caso das células-tronco, achou 66 notícias. Sem as aspas, e descartadas as que só têm as duas palavras em lugares diferentes do texto, são 130. Quem mede a atenção dada a um caso pela busca com aspas conta a metade.

*Fonte:* [#1583](https://github.com/jtrecenti/juscraper/pull/1583) (medições de 27/12/2026). O `listar_noticias` manda as palavras soltas ao portal e confere aqui se elas estão seguidas, sem contar parênteses nem pontos.

### Processo que aparece na busca e só abre com senha

**O que o sistema faz.** No primeiro grau do eSAJ do TJCE, a busca pelo número de um processo restrito devolve a lista com o processo, como se ele fosse público. Ao abrir o processo, o portal mostra, com sinal de sucesso, um formulário que pede a senha, sem número, partes nem movimentações. O TJSP, no mesmo caso, responde que não há informações sobre o processo.

**Por que passa despercebido.** A busca encontrou o processo e a página abriu sem erro. Um raspador que lê essa página registra o processo com todos os campos em branco, sem dizer por quê.

**O efeito na pesquisa.** O processo entra na planilha como se tivesse sido coletado, mas vazio, e se mistura aos processos com dados faltantes por outros motivos. O juscraper passa a registrar esse caso como processo não encontrado na consulta pública, o mesmo tratamento do número inexistente, e avisa que o processo existe, mas só abre com a senha.

*Fonte:* [#486](https://github.com/jtrecenti/juscraper/issues/486) (dezembro de 2026).

### Andamento anulado que continua na lista

**O que o sistema faz.** No acompanhamento processual do STF, o andamento lançado por engano não sai da lista: o portal só o mostra riscado. Em 27/12/2026, 9 de 20 processos de classes e épocas variadas tinham ao menos um. No AI 791292, eram 6 dos 30 andamentos, cinco deles “Determinada a devolução, art. 543-B do CPC”.

**Por que passa despercebido.** O risco é só um estilo da página. O texto copiado dela, ou lido por um raspador, é igual ao de um andamento válido.

**O efeito na pesquisa.** Contagens e prazos passam a incluir atos que o tribunal anulou. O `consultar_processos` do juscraper mantém a linha e a marca com `invalido=True`.

**Outras armadilhas do mesmo portal.** O texto de alguns julgamentos aparece cortado em cerca de 1.000 caracteres, no meio da frase e sem aviso: 15 dos 4.033 andamentos dos mesmos 20 processos, de 2008 a 2022. O texto inteiro está no arquivo “Decisão de Julgamento” do andamento. E, quando uma parte tem vários advogados, a lista pode repetir o último: na ADO 26, isso acontece com cinco deles; no AI 791292, um aparece quatro vezes. O juscraper tira essa repetição.

**Outros vazios do mesmo portal.** O processo sigiloso mostra os andamentos, mas traz a lista de partes em branco, sem dizer que a omitiu (Inq 4781). O endereço de um processo que não existe responde como sucesso, com a página sem os dados.

*Fonte:* conferência de 20 processos em 27/12/2026.

### A página que diz não haver recursos quando há

**O que o sistema faz.** No e-SAJ do TJSP, a página do processo de 1º grau tem uma seção de “Incidentes, ações incidentais, recursos e execuções de sentenças”. Quando ela está vazia, a página afirma: “Não há incidentes, ações incidentais, recursos ou execuções de sentenças vinculados a este processo”. A frase vale só para o que tramita no 1º grau. O agravo de instrumento, que corre no 2º grau com número próprio, não aparece ali.

**Por que passa despercebido.** A frase fala em “recursos” e não faz ressalva. Quem coleta só o 1º grau registra “sem recurso” com o aval do próprio tribunal.

**O efeito na pesquisa.** A taxa de recorribilidade sai menor do que é. Em 24/12/2026, conferimos quatro processos que tinham agravo de instrumento julgado: a página de 1º grau não mostrava o agravo em nenhum, e em três dizia que não havia recursos. Nos quatro, a consulta de 2º grau com o mesmo número trazia o agravo.

*Fonte:* [issue #1383](https://github.com/jtrecenti/juscraper/issues/1383). O `vinculos` do juscraper consulta os dois graus no TJSP e diz em `fonte` de qual consulta veio cada resposta; `sem_vinculo` vale só para ela.

**No TJMG, a ida e a volta não batem.** O agravo de instrumento traz, em “Documento Origem”, o número do processo de 1º grau, mas a consulta de 2º grau por esse número pode responder “Nenhum processo encontrado”. Foi o que vimos em 25/12/2026 num processo de 2022 com agravo de 2024. Em outro, que também tinha apelação, a consulta pelo número do processo trouxe a apelação, os embargos e os dois agravos. São dois casos só: a apelação, que corre com o número do processo, parece ser o que leva a consulta aos agravos.

*Fonte:* [issue #1408](https://github.com/jtrecenti/juscraper/issues/1408).

### O processo ligado que nem sempre aparece como ligado

**O que o sistema faz.** O PJe tem um campo “Processo referência”, em que os embargos à execução ou o cumprimento de sentença trazem o número do processo principal. A consulta pública do TRF5 e do TJPE também permite buscar por esse campo, e assim achar o que saiu de um processo. Só que o campo fica vazio em parte dos processos, e a busca não tem segunda página: mostra no máximo 30 processos no TJPE e, nas buscas que conferimos, um só no TRF5, qualquer que seja a contagem.

**Por que passa despercebido.** O campo vazio não aparece na página, como se o processo não tivesse principal. A busca que parou em 30 avisa no alto que “somente os 30 primeiros serão exibidos”, mas a contagem embaixo diz “30 resultados encontrados”, e nada informa o total. Quem lê só a tabela toma 30 pelo total.

**O efeito na pesquisa.** Contar embargos ou cumprimentos por esse caminho dá um número menor do que o real, e a diferença é maior nas ações coletivas, que geram muitos cumprimentos. Em 25/12/2026, três de quatro embargos à execução fiscal do TRF5 não traziam o campo. No TJPE, dois processos com muitos cumprimentos deram exatamente 30 cada um; num deles, a mesma busca dividida por data de autuação achou 31. No TRF5, uma busca contava 18 processos e mostrava um; dividida por data, mostrou cinco, porque 14 dos 18 têm a mesma data de autuação.

*Fonte:* [issue #1389](https://github.com/jtrecenti/juscraper/issues/1389). O `vinculos` do juscraper nunca registra “sem vínculo” nesses tribunais, divide a busca por data de autuação quando ela não mostra tudo e avisa se ainda faltar algum.

### A ligação que só um dos processos mostra

**O que o sistema faz.** No eproc do TRF6, a página do processo de 1º grau pode trazer a lista “Processos relacionados”. Quando não há nada a listar, essa parte some da página, sem nenhum aviso. E a ligação pode aparecer num processo e faltar no outro: em 25/12/2026, o 1005229-55.2023.4.06.3801 listava o 1002345-87.2022.4.06.3801 como “Dependente”, e a página deste não listava processo nenhum.

**Por que passa despercebido.** A página sem a lista parece a de um processo sem relacionados.

**O efeito na pesquisa.** Quem parte só de um dos lados perde a ligação. A ausência da lista não prova que o processo não tem outro ligado a ele.

*Fonte:* [issue #1386](https://github.com/jtrecenti/juscraper/issues/1386), um caso. O `vinculos` do juscraper devolve `nao_informado`, e não `sem_vinculo`, para a página sem a lista.

## Perguntas para fazer a qualquer base de dados judiciais

1. O total que a base informa é exato, ou é um teto (10.000, 1.000)?
2. A soma do que foi baixado bate com esse total?
3. Em que formato a base guarda as datas, e em que fuso? O filtro de data é aplicado à data que eu quero?
4. O que a base faz com um filtro que não entende: recusa, devolve zero ou ignora?
5. Quando a consulta falha ou é bloqueada, a base avisa, ou devolve uma página vazia?
6. A ordem dos resultados é estável de uma página para a outra?
7. Os identificadores são únicos?
8. O que fica de fora por sigilo, senha ou carregamento posterior, e isso segue algum padrão?
9. Quando o comportamento da base mudou pela última vez, e quem avisou?

## Como este documento é mantido

Os casos vêm de *issues* e *pull requests* do juscraper, com a data da medição. Os sistemas mudam: um comportamento descrito aqui pode ter mudado de novo. Quem encontrar um caso novo, ou notar que um caso mudou, pode abrir uma [issue](https://github.com/jtrecenti/juscraper/issues). A regra de atualização para quem mantém o pacote está no `CONTRIBUTING.md`, em **Condutas dos sistemas**.
