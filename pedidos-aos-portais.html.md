# Menos pedidos aos portais

O juscraper manda aos portais o menor número de pedidos que ainda traga o resultado completo, sem que você precise ajustar nada. Partes, advogados e servidores usam os mesmos sistemas, e vários portais bloqueiam por horas quem pede demais. Uma coleta com menos pedidos pesa menos para o tribunal e termina mais cedo.

Isso quer dizer, na prática:

- pedir a maior página que o portal serve com folga;
- não pedir de novo o que já veio, como a primeira página ou a parte já gravada de uma coleta retomada;
- parar quando o total está completo.

A economia não vale tudo. O raspador não abre pedidos em paralelo, não encurta a pausa entre eles e não usa uma página tão pesada que falhe e precise ser repetida.

## Quantos resultados vêm em cada página

Quando o tribunal aceita mais de um tamanho de página, o padrão é o maior que funcionou com folga nas medições. As de baixo são de 25/12/2026, uma por portal, com uma conexão residencial; em outra conexão, os tempos mudam.

| Método                                                             |   Resultados por página | Tamanho e tempo da resposta                                                    | Dá para mudar?                                          |
|--------------------------------------------------------------------|-------------------------|--------------------------------------------------------------------------------|---------------------------------------------------------|
| ComunicaCNJ `listar_comunicacoes`                                  |                       1 | 19,5 MB em 4,2 s                                                               | `itens_por_pagina`, de 5 a 1.000                        |
| STM `cjsg`                                                         |                     200 | 3 MB em 4,7 s                                                                  | não                                                     |
| STM `listar_sessoes`                                               |                       1 | todas as 308 sessões num pedido                                                | não                                                     |
| TJBA `cjsg`                                                        |                     250 | 11 MB em 23 s                                                                  | `tamanho_pagina`                                        |
| TJDFT `cjsg`                                                       |                      40 | 1,6 MB em 0,7 s                                                                | `tamanho_pagina`, até 40 (o máximo do portal)           |
| TJES `cjsg`                                                        |                     250 | 18,5 MB em 2,3 s                                                               | `tamanho_pagina`                                        |
| TJES `cjpg`                                                        |                     250 | 12,5 MB em 3,6 s                                                               | `tamanho_pagina`                                        |
| TJGO `cjsg`                                                        |                      50 | 0,6 MB em 1 s                                                                  | `tamanho_pagina`, até 50 (o máximo do formulário)       |
| TJMG `cjsg`                                                        |                      50 | 221 KB em 9,5 s (10 acórdãos levam 9,2 s); nas monocráticas, até 1,1 MB em 4 s | `tamanho_pagina`: 10, 20 ou 50 (o máximo do portal)     |
| TJMG `cjpg`                                                        |                      50 | 90 KB em 20 s                                                                  | `tamanho_pagina`: 10, 20 ou 50 (o máximo do portal)     |
| TJRO `cjsg`                                                        |                     100 | 4,5 MB em 11,6 s                                                               | não                                                     |
| TJSC `cjsg`                                                        |                     500 | 17 a 25,5 MB em 14 a 26 s, no inteiro teor (30/12/2026)                        | não                                                     |
| TJTO `cjsg` e `cjpg`                                               |                     100 | 1,9 MB em 3,8 s                                                                | não                                                     |
| TRF1 e TRF3 `cpopg` e `cposg` (partes, movimentações e documentos) |                     100 | 18 kB em 0,2 s, com 55 movimentações (26/12/2026)                              | não                                                     |
| TRF2 `cjsg` e TRF4 `cjsg` e `cjpg`                                 |                     500 | 6,7 a 10,6 MB em 2,6 a 6,7 s, no inteiro teor (26/12/2026)                     | não                                                     |
| TRF3 `cjsg`                                                        |                      50 | 2,7 MB em 1,1 s                                                                | `tamanho_pagina`: 10, 30 ou 50 (o máximo do formulário) |
| TSE `cjsg`                                                         |                     250 | 2,5 MB em 2,5 s                                                                | `tamanho_pagina`, até 250 (o máximo do formulário)      |

Se a sua conexão for lenta e a página não chegar a tempo, aumente o prazo com `politica` (por exemplo, `jus.scraper("tjes", politica={"cjsg": {"timeout": 180}})`) ou, onde dá, peça páginas menores.

Se um portal deixar de aceitar o tamanho da tabela, a busca para com um erro, e não com resultados a menos: o raspador confere se a primeira página veio cheia e se o total bate. Nesse caso, [abra uma issue](https://github.com/jtrecenti/juscraper/issues).

## Quando uma decisão troca de página

No TJBA, no TSE, no TJSC, no TRF2 e no TRF4, a ordem dos resultados muda entre um pedido e outro: uma página repete uma decisão de outra e deixa uma terceira de fora. A coleta completa compara as decisões distintas com o total do portal e, se faltam, pede as páginas de novo, só até completar o total.

No TJBA, que entrega até 10.000 resultados por busca, e no eproc do TJSC, do TRF2 e do TRF4, a busca grande é dividida por data, e só o período em que falta decisão é pedido de novo. O eproc não tem esse limite de resultados, e a divisão existe só para poupar pedidos. Dividir também custa, porque cada período tem a sua última página incompleta e é preciso contar os períodos: por isso ela só começa acima de 500 decisões. Numa simulação com as 234 mil decisões de “dano moral” no TJSC (30/12/2026), a coleta inteira sai com cerca de 1.000 pedidos; repetindo a busca toda a cada falta, seriam 2.300. Entre 500 e 1.000 decisões, a divisão pode custar mais do que poupa: 1 ou 2 pedidos a mais, ou uns 7 quando elas são todas dos últimos anos e a busca não tem data inicial. Informar `data_julgamento_inicio` evita esses 7. As decisões sem data de julgamento não entram em período nenhum: elas vêm das últimas páginas da busca, que, se faltar uma decisão ali, são repetidas em bloco.

O formulário do TJSC, do TRF2 e do TRF4 oferece até 100 por página, mas o servidor atende a mais, e o juscraper pede 500. Como a divisão por data também começa acima de 500, o período dividido cabe numa página, em que não há troca. O pedido repetido fica para as últimas páginas da busca, com as decisões sem data de julgamento, e para o dia com mais de 500 decisões: no TRF4, “direito” julgado em 06/03/2024 (1.566) trouxe 1.553 na primeira passada e as 1.566 com a segunda.

## Vários processos por pedido no TJMG

A consulta de 2º grau do TJMG aceita até 20 números de uma vez, e o `vinculos` e o `cposg` pedem assim a lista de recursos: 100 processos custam 5 pedidos, e não 100. No `cposg`, as partes continuam a custar um pedido por recurso. Em 26/12/2026, 20 números vieram em 4,3 segundos, com 67 recursos, e outros 20, escolhidos por terem mais recursos, em 6,4 segundos, com 102 (455 KB). A página não divide a lista em partes.

A página mistura os recursos de todos os números e não diz a qual pedido cada um pertence. Alguns, como o agravo de instrumento, têm um número de processo que ninguém pediu. A ligação sai do número TJMG: consultado sozinho, um processo traz todos os recursos que têm o mesmo número TJMG, sem contar o final (`/001`, `/002`). Em 26/12/2026, essa regra deu os mesmos recursos, com os mesmos dados e na mesma ordem, que a consulta de um por um em 11 números: processos com agravos, agravos pedidos junto com o processo de origem, processos em segredo de justiça e números inexistentes ([#1479](https://github.com/jtrecenti/juscraper/issues/1479)).

Quando o pedido falha, ou quando sobra um recurso sem número pedido ou o total da página não bate, o juscraper consulta os números daquele pedido um por um.

## Coletas grandes no eproc do TJSP

O buscador do eproc do TJSP entrega até 100 decisões por pedido, da mais recente para a mais antiga. Quando a busca passa de 100, o `cjpg` e o `cjsg` com `fonte="eproc"` guardam os dias que vieram inteiros e pedem só o resto. Numa coleta real de 2.919 sentenças, de setembro de 2025 a janeiro de 2026, refeita em simulação, isso dá 35 pedidos; antes, em que a resposta acima de 100 era descartada e o período cortado, eram 67. O ganho é grande até umas 40 decisões por dia e quase some a partir de 150, porque aí cada dia precisa ser dividido por órgão, classe ou assunto.

O firewall do portal recusa pedidos (HTTP 403) de dois jeitos: uma recusa isolada, que passa em minutos, e um bloqueio do endereço de internet (IP), que dura horas. O juscraper espera 5 minutos e repete o pedido uma vez. Se for recusado de novo, a coleta para: com `ColetaParcialError`, que diz a causa e traz em `.resultado` o que já foi baixado, ou com `BotChallengeBlockedError`, se nada tiver sido. O que se mediu até agora, sempre de uma conexão residencial:

| Data       | Ritmo                         | O que aconteceu                                                                                                                                        |
|------------|-------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------|
| 23/12/2026 | cerca de 1 pedido por segundo | recusas isoladas desde os primeiros segundos; uns 6 minutos depois, todos os pedidos recusados, ainda 5 horas mais tarde                               |
| 26/12/2026 | 1 a cada 20 segundos          | duas recusas isoladas, que passaram em uns 5 minutos; depois de cerca de 90 pedidos em pouco mais de meia hora, bloqueio de pelo menos uma hora e meia |

Não se sabe qual é o limite, nem se ele conta a velocidade ou a quantidade de pedidos. O intervalo mínimo do juscraper, de 3 segundos, é um piso, e não um ritmo seguro. Numa coleta que passe de umas 100 respostas (de 4 a 8 mil decisões):

- restrinja a busca antes, com os filtros pelo nome (`assunto_eproc`, `classe_eproc`), e veja o tamanho dela com `count_only=True`;
- faça uma chamada só com o período inteiro, em vez de uma por mês: o raspador divide melhor;
- use `retomada=` e um `sleep_time` alto, como 60;
- se o portal bloquear, deixe para o dia seguinte e repita a mesma chamada: ela continua de onde parou.

```python
tjsp = jus.scraper("tjsp", sleep_time=60)
df = tjsp.cjpg("dano moral", fonte="eproc", assunto_eproc="Protesto Indevido de Título",
               data_julgamento_inicio="01/09/2025", data_julgamento_fim="30/11/2026",
               retomada="coleta_protesto")
```

## Processos longos no eSAJ

No TJSP, a página do processo não traz as movimentações, e no TJAL e no TJMS isso acontece no 2º grau. O `cpopg` e o `cposg` as pedem à parte, de cinco em cinco, como faz o botão “Mais” do site: um processo com 145 movimentações custa 29 pedidos. O pedido leva só o código do processo e a posição na lista, sem um campo para o tamanho da página, e por isso não há como pedir menos vezes (29/12/2026).

Cada pedido espera o `sleep_time` do raspador (0,5 segundo no TJSP) desde o fim do anterior, também dentro do mesmo processo. Antes, a pausa separava só os processos, e as 29 páginas saíam em cerca de 2 segundos. Com o valor padrão, elas somam uns 15 segundos de espera no TJSP e uns 30 no TJAL e no TJMS, onde o padrão é 1 segundo. A posição na lista continuou valendo depois de 60 segundos parada, e mais que isso não medimos: por isso, dentro de um processo, a pausa para em 60 segundos, mesmo com um `sleep_time` maior. No TJMS, o pedido do código do reCAPTCHA e a busca que o usa saem seguidos, como no site.

Quem não precisa das movimentações as dispensa no `cpopg` e no `cpopg_download` com `baixar_movimentacoes=False`. O `cposg` não tem essa opção.

## A base do Justiça em Números guardada no computador

A primeira chamada custa dois pedidos ao CNJ: a página, que diz qual é o arquivo da vez, e o arquivo, de 4 MB, com todos os anos e indicadores. Outra sessão custa um, o da página, até o CNJ publicar outro arquivo; com `atualizar=False`, nenhum ([CNJ: Justiça em Números](cnj.html.md)).

## O mesmo raspador em várias buscas no TJPB

O código de segurança do formulário do TJPB é pedido uma vez por raspador, e não por busca. Para procurar vários processos, crie `jus.scraper("tjpb")` uma vez e use o mesmo em todas as buscas: a partir da segunda, cada uma custa um pedido, e não dois. A pausa (`sleep_time`) vale também entre uma busca e outra, como nos outros tribunais (no TSE, a pausa da busca é sempre de 1 segundo).

## O que só vem se você pedir

Alguns conteúdos custam um pedido a mais por item, e por isso ficam desligados no padrão. No `download_documents` do JusBR e do PDPJ, vem o texto de cada peça, e o arquivo original (em geral, o PDF) só vem com `with_binary=True`. No `consultar_processos` do STF, cada aba da página do processo é um pedido: o padrão traz só as partes e os andamentos, e `abas=` escolhe outras. O cabeçalho vem da página de impressão, de uns 16 KB, em vez da página comum, de uns 70 KB (27/12/2026).

O texto dos atos do CNJ também custa um pedido por ato, em `detalhar_atos`: a lista já traz a ementa, para escolher antes ([CNJ](cnj.html.md#atos-normativos)).

## Onde a página não pode ser maior

Nestes tribunais, tentamos e não deu, ou não compensa:

| Tribunal             |   Página | O que acontece com uma maior                                                  |
|----------------------|----------|-------------------------------------------------------------------------------|
| CNJ `listar_atos`    |       10 | o portal ignora o tamanho pedido e manda 10 (28/12/2026)                      |
| TJPB e TJRN          |       10 | o portal ignora o tamanho pedido e manda 10 (25/12/2026)                      |
| TJPI                 |       25 | o portal ignora o tamanho pedido e manda 25 (25/12/2026)                      |
| TJRR                 |       10 | o portal responde com erro quando se pedem 50 ou 100 (25/12/2026)             |
| TJPR                 |       50 | o portal manda sempre 50                                                      |
| TJPE                 |      100 | com 500, o portal responde com erro (HTTP 500)                                |
| TJPA                 |      100 | com 500, a página leva 48 segundos (22/12/2026)                               |
| TJSC `listar_diario` |       20 | o portal ignora o tamanho pedido e manda 20 (com 50 e com 100, em 28/12/2026) |
| TJRS                 |       10 | 10 decisões, com o texto completo, já chegam a 13,9 MB (25/12/2026)           |

## Pedidos que parecem sobrar, mas ficam

Estes foram estudados em 25 e 26/12/2026 e continuam, porque tirá-los poria o resultado em risco ou renderia muito pouco:

- **A primeira página pedida de novo no `cjsg` dos tribunais do eSAJ (TJAC, TJAM e TJMS).** A resposta da busca já traz a primeira página, e o raspador a pede outra vez. Aproveitá-la pouparia um pedido por busca. No TJAL, a resposta da busca deixou de trazer decisões; no TJMS, o total de decisões monocráticas nela é outro (38.264, contra 38.161 na página).
- **A busca sem resultados repetida no `cjpg` do TJSP e do TJMS.** O portal às vezes responde zero a uma busca que tem decisões, e por isso o zero é confirmado com uma segunda consulta, 10 segundos depois, com um aviso antes da pausa. As seguintes, até cinco no total, só saem enquanto a resposta vazia demora 25 segundos ou mais, a marca do zero falso medido ([#1089](https://github.com/jtrecenti/juscraper/issues/1089)).
- **O CAPTCHA de cada processo no TRF6.** O portal não aceita o segundo processo com o CAPTCHA do primeiro.
- **A segunda consulta do `cpopg` e do `vinculos` do TRF5, no PJe 1.x.** Só é feita para o número que o PJe 2.x não acha. O número não diz em qual dos dois sistemas o processo está, e o 1.x pede a imagem do CAPTCHA a cada busca. O `vinculos` para na busca pelo número, sem abrir a página do processo, que não mostra vínculo. A busca do 1.x por processo associado, que traria os derivados, ficou de fora: em 26/12/2026, levou de 40 a 47 segundos em Sergipe e, em Pernambuco e em Alagoas, terminou aos 60 segundos com erro ou página de bloqueio.
- **As datas em que a divisão de uma busca grande começa, no Falcão (1900) e no ComunicaCNJ (2000), e o limite de oito partes no corte por data das buscas do eproc do TJSP.** Em simulações, mudá-los pouparia cerca de 10% dos pedidos, ou menos.
- **Um pedido por chamada em alguns portais:** o código da sessão do CAPTCHA no TJMS, a página inicial no TJPR e a lista de acórdãos do processo que o `baixar_acordaos` do TRF3 às vezes repete.
- **A segunda rodada do STM nos processos que não vieram na primeira.** Só repete o que faltou.
- **Um pedido por recurso nas partes do `cposg` do TJMG.** A página de partes e advogados não aceita vários recursos: pedida para três, trouxe só o primeiro (26/12/2026).
- **A página de resultados do `cjsg` do TJRJ, em cada busca.** O raspador só lê o endereço dela, porque as decisões vêm num pedido à parte. Mas é essa página que prepara a busca no portal: sem abri-la, o pedido das decisões responde com erro (HTTP 500), e, depois de aberta, o mesmo pedido funciona (29/12/2026).
- **A contagem grande do DataJud num pedido só.** Dividir o `contar_processos` por período não evita o tempo esgotado e multiplica os pedidos. Em 28/12/2026, a contagem do TJSP de 2017 a outubro de 2020 esgotou os 60 segundos na primeira vez e respondeu em 41 e em 24 segundos nas duas seguintes. Ano a ano, 2019 e 2020 esgotaram o tempo. No TJRJ, o período inteiro levou 20 segundos, e cada ano, de 24 a 56, com a mesma soma. O tempo depende mais da carga do servidor que do período: repetir a chamada resolve ([#1571](https://github.com/jtrecenti/juscraper/issues/1571)).
