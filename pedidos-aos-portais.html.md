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
| TJTO `cjsg` e `cjpg`                                               |                     100 | 1,9 MB em 3,8 s                                                                | não                                                     |
| TRF1 e TRF3 `cpopg` e `cposg` (partes, movimentações e documentos) |                     100 | 18 kB em 0,2 s, com 55 movimentações (26/12/2026)                              | não                                                     |
| TRF3 `cjsg`                                                        |                      50 | 2,7 MB em 1,1 s                                                                | `tamanho_pagina`: 10, 30 ou 50 (o máximo do formulário) |
| TSE `cjsg`                                                         |                     250 | 2,5 MB em 2,5 s                                                                | `tamanho_pagina`, até 250 (o máximo do formulário)      |

Se a sua conexão for lenta e a página não chegar a tempo, aumente o prazo com `politica` (por exemplo, `jus.scraper("tjes", politica={"cjsg": {"timeout": 180}})`) ou, onde dá, peça páginas menores.

Se um portal deixar de aceitar o tamanho da tabela, a busca para com um erro, e não com resultados a menos: o raspador confere se a primeira página veio cheia e se o total bate. Nesse caso, [abra uma issue](https://github.com/jtrecenti/juscraper/issues).

## O que só vem se você pedir

Alguns conteúdos custam um pedido a mais por item, e por isso ficam desligados no padrão. No `download_documents` do JusBR e do PDPJ, vem o texto de cada peça, e o arquivo original (em geral, o PDF) só vem com `with_binary=True`.

## Onde a página não pode ser maior

Nestes tribunais, tentamos e não deu, ou não compensa:

| Tribunal                     |   Página | O que acontece com uma maior                                                             |
|------------------------------|----------|------------------------------------------------------------------------------------------|
| TJMG, só as turmas recursais |       10 | o portal repete documentos entre as páginas, e a de 50 recupera menos deles (25/12/2026) |
| TJPB e TJRN                  |       10 | o portal ignora o tamanho pedido e manda 10 (25/12/2026)                                 |
| TJPI                         |       25 | o portal ignora o tamanho pedido e manda 25 (25/12/2026)                                 |
| TJRR                         |       10 | o portal responde com erro quando se pedem 50 ou 100 (25/12/2026)                        |
| TJSC                         |       10 | o portal manda sempre 10 (30/11/2026)                                                    |
| TJPR                         |       50 | o portal manda sempre 50                                                                 |
| TJPE                         |      100 | com 500, o portal responde com erro (HTTP 500)                                           |
| TJPA                         |      100 | com 500, a página leva 48 segundos (22/12/2026)                                          |
| TJRS                         |       10 | 10 decisões, com o texto completo, já chegam a 13,9 MB (25/12/2026)                      |

## Pedidos que parecem sobrar, mas ficam

Estes foram estudados em 25/12/2026 e continuam, porque tirá-los poria o resultado em risco ou renderia muito pouco:

- **A primeira página pedida de novo no `cjsg` dos tribunais do eSAJ (TJAC, TJAM e TJMS).** A resposta da busca já traz a primeira página, e o raspador a pede outra vez. Aproveitá-la pouparia um pedido por busca. No TJAL, a resposta da busca deixou de trazer decisões; no TJMS, o total de decisões monocráticas nela é outro (38.264, contra 38.161 na página).
- **A busca sem resultados repetida no `cjpg` do TJSP e do TJMS.** O portal às vezes responde zero a uma busca que tem decisões, e por isso o zero só é aceito depois de até cinco consultas ([#1089](https://github.com/jtrecenti/juscraper/issues/1089)).
- **O CAPTCHA de cada processo no TRF6.** O portal não aceita o segundo processo com o CAPTCHA do primeiro.
- **As datas em que a divisão de uma busca grande começa, no Falcão (1900) e no ComunicaCNJ (2000), e o limite de oito partes na divisão das buscas do eproc do TJSP.** Em simulações, mudá-los pouparia cerca de 10% dos pedidos, ou menos.
- **Um pedido por chamada em alguns portais:** o código da sessão do CAPTCHA no TJMS, o código de segurança do formulário no TJPB, a página inicial no TJPR e a lista de acórdãos do processo que o `baixar_acordaos` do TRF3 às vezes repete.
- **A segunda rodada do STM nos processos que não vieram na primeira.** Só repete o que faltou.
