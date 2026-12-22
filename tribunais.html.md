# Tribunais e agregadores

O juscraper coleta dados de **tribunais** (cada um com o seu site) e de **agregadores**, que são bases nacionais que juntam dados de vários tribunais, como o DataJud e o PDPJ, do CNJ.

Escolha um tribunal ou agregador para ver o que dá para coletar, com imagens do site, um diagrama dos métodos e um exemplo completo.

``

# Tribunais

* [STF](tribunais/stf.html.md)
* [TSE](tribunais/tse.html.md)
* [STM](tribunais/stm.html.md)
* [TJAC](tribunais/tjac.html.md)
* [TJAL](tribunais/tjal.html.md)
* [TJAM](tribunais/tjam.html.md)
* [TJBA](tribunais/tjba.html.md)
* [TJCE](tribunais/tjce.html.md)
* [TJDFT](tribunais/tjdft.html.md)
* [TJES](tribunais/tjes.html.md)
* [TJMG](tribunais/tjmg.html.md)
* [TJMS](tribunais/tjms.html.md)
* [TJMT](tribunais/tjmt.html.md)
* [TJPA](tribunais/tjpa.html.md)
* [TJPB](tribunais/tjpb.html.md)
* [TJPE](tribunais/tjpe.html.md)
* [TJPI](tribunais/tjpi.html.md)
* [TJPR](tribunais/tjpr.html.md)
* [TJRJ](tribunais/tjrj.html.md)
* [TJRN](tribunais/tjrn.html.md)
* [TJRO](tribunais/tjro.html.md)
* [TJRR](tribunais/tjrr.html.md)
* [TJRS](tribunais/tjrs.html.md)
* [TJSC](tribunais/tjsc.html.md)
* [TJSP](tribunais/tjsp.html.md)
* [TJTO](tribunais/tjto.html.md)
* [TRF1](tribunais/trf1.html.md)
* [TRF3](tribunais/trf3.html.md)
* [TRF5](tribunais/trf5.html.md)
* [TRF6](tribunais/trf6.html.md)

# Agregadores

* [ComunicaCNJ](tribunais/comunica_cnj.html.md)
* [Datajud](tribunais/datajud.html.md)
* [Falcao](tribunais/falcao.html.md)
* [JusBR](tribunais/jusbr.html.md)
* [PDPJ](tribunais/pdpj.html.md)

## O que cada um oferece

Cada linha lista os métodos disponíveis. Os nomes seguem uma convenção que vem do e-SAJ, o sistema usado pelo Tribunal de Justiça de São Paulo, e que o juscraper adota em todos os tribunais:

| Método   | Significado                                                | O que faz                                                      |
|----------|------------------------------------------------------------|----------------------------------------------------------------|
| `cjsg`   | **C**onsulta de **J**urisprudência de **S**egundo **G**rau | Busca acórdãos (decisões dos tribunais) por palavras e filtros |
| `cjpg`   | **C**onsulta de **J**ulgados de **P**rimeiro **G**rau      | Busca sentenças (decisões de juízes de primeira instância)     |
| `cpopg`  | **C**onsulta de **P**rocessos de **P**rimeiro **G**rau     | Abre processos de primeira instância pelo número               |
| `cposg`  | **C**onsulta de **P**rocessos de **S**egundo **G**rau      | Abre processos de segunda instância pelo número                |

Os outros nomes dizem o que fazem: `listar_decisoes`, `contar_processos`, `baixar_acordaos` e assim por diante. A página [O que dá para coletar](o-que-coletar.html.md) explica cada tipo de consulta com calma.

### Tribunais Disponíveis

| Tribunal   | Funcionalidades Disponíveis                                                                                                                             |
|------------|---------------------------------------------------------------------------------------------------------------------------------------------------------|
| STF        | contar_decisoes, listar_decisoes                                                                                                                        |
| TSE        | baixar_inteiro_teor, baixar_inteiros_teores                                                                                                             |
| STM        | cjsg, baixar_inteiro_teor, baixar_inteiros_teores, baixar_modais, listar_processos, listar_sessoes, movimentacoes, pautas                               |
| TJAC       | cpopg, cjsg, baixar_acordao_por_processo, baixar_acordaos_por_processo                                                                                  |
| TJAL       | cpopg, cjsg, baixar_acordao_por_processo, baixar_acordaos_por_processo                                                                                  |
| TJAM       | cpopg, cjsg, baixar_acordao_por_processo, baixar_acordaos_por_processo                                                                                  |
| TJBA       | cjsg                                                                                                                                                    |
| TJCE       | cpopg, cjsg, baixar_acordao, baixar_acordaos                                                                                                            |
| TJDFT      | cjsg                                                                                                                                                    |
| TJES       | cjsg, cjpg                                                                                                                                              |
| TJMG       | cposg, cjsg                                                                                                                                             |
| TJMS       | cjsg, cjpg, baixar_acordao, baixar_acordaos, baixar_sentenca, baixar_sentencas                                                                          |
| TJMT       | cjsg                                                                                                                                                    |
| TJPA       | cjsg                                                                                                                                                    |
| TJPB       | cjsg                                                                                                                                                    |
| TJPE       | cpopg, cjsg                                                                                                                                             |
| TJPI       | cjsg                                                                                                                                                    |
| TJPR       | cjsg                                                                                                                                                    |
| TJRJ       | cjsg                                                                                                                                                    |
| TJRN       | cjsg                                                                                                                                                    |
| TJRO       | cjsg                                                                                                                                                    |
| TJRR       | cjsg                                                                                                                                                    |
| TJRS       | cjsg                                                                                                                                                    |
| TJSC       | cjsg                                                                                                                                                    |
| TJSP       | cpopg, cposg, cjsg, cjpg, baixar_acordao, baixar_acordao_por_processo, baixar_acordaos, baixar_acordaos_por_processo, baixar_sentenca, baixar_sentencas |
| TJTO       | cjsg, cjpg, cjsg_ementa                                                                                                                                 |
| TRF1       | cpopg, cposg                                                                                                                                            |
| TRF3       | cpopg, cposg, cjsg                                                                                                                                      |
| TRF5       | cpopg                                                                                                                                                   |
| TRF6       | cpopg                                                                                                                                                   |

### Agregadores Disponíveis

| Nome        | Funcionalidades Disponíveis                                                         |
|-------------|-------------------------------------------------------------------------------------|
| ComunicaCNJ | listar_comunicacoes                                                                 |
| Datajud     | contar_processos, listar_processos                                                  |
| Falcao      | listar_decisoes                                                                     |
| JusBR       | cpopg, download_documents                                                           |
| PDPJ        | cpopg, contar, documentos, download_documents, existe, movimentos, partes, pesquisa |

Os agregadores: o DataJud é a API pública de metadados processuais do CNJ; o ComunicaCNJ, a API de comunicações processuais do CNJ; o Falcão, a jurisprudência nacional da Justiça do Trabalho (TST e TRTs); o JusBR e o PDPJ, a consulta processual da Plataforma Digital do Poder Judiciário, que exige [login no gov.br](setup.html.md#login-no-jusbr-e-no-pdpj).

## Portais com bloqueio

Alguns portais bloqueiam o acesso automatizado. O relato completo de cada caso, com as exceções que o raspador levanta, está em [Portais bloqueados](setup.html.md#portais-bloqueados).

> ⚠️ **TJAP (sem raspador):** a busca de jurisprudência exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e sem ele o portal responde “A verificação de segurança falhou”. O raspador foi retirado, e `jus.scraper("tjap")` levanta um erro com a explicação. Ver [issue #279](https://github.com/jtrecenti/juscraper/issues/279).
> ⚠️ **TJGO (sem raspador):** desde 12/11/2026 a busca de jurisprudência exige um CAPTCHA (Cloudflare Turnstile) a cada termo buscado e, sem ele, volta vazia, sem mensagem de erro. Num navegador controlado por programa, o CAPTCHA pede o clique de uma pessoa; num Chrome comum, passa sem clique, mas o raspador ainda não usa esse caminho. O raspador foi retirado, e `jus.scraper("tjgo")` levanta um erro com a explicação. Ver [issue #436](https://github.com/jtrecenti/juscraper/issues/436).
> ⚠️ **TSE (sem busca de jurisprudência):** a busca exige um CAPTCHA invisível (hCaptcha) que o raspador, sem navegador, não obtém. Num Chrome comum, o CAPTCHA passa sem desafio, mas o raspador ainda não usa esse caminho. O raspador baixa o inteiro teor de decisões do TSE e dos TREs pelo código de cada uma, e os catálogos do formulário de busca. Ver [issue #378](https://github.com/jtrecenti/juscraper/issues/378).
> ⚠️ **TJSE (sem raspador):** a busca de jurisprudência exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e não há outra rota pública de busca. `jus.scraper("tjse")` levanta um erro com a explicação. Ver [issue #376](https://github.com/jtrecenti/juscraper/issues/376).
> ⚠️ **TJMA (sem raspador):** a busca de jurisprudência exige um captcha de texto e um reCAPTCHA v2, os dois validados no servidor, e `jus.scraper("tjma")` levanta um erro com a explicação. Ver [issue #375](https://github.com/jtrecenti/juscraper/issues/375).
> ⚠️ **TRF2 (sem raspador):** a consulta processual pública do eproc exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e `jus.scraper("trf2")` levanta um erro com a explicação. Ver [issue #373](https://github.com/jtrecenti/juscraper/issues/373).
> ⚠️ **TRF4 (sem raspador):** a consulta processual unificada exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e a do eproc está desativada; `jus.scraper("trf4")` levanta um erro com a explicação. Ver [issue #374](https://github.com/jtrecenti/juscraper/issues/374).
> ⚠️ **TJBA (sem `cpopg`):** a consulta pública do PJe de 1º grau exige um captcha de arrastar (Tencent) validado no servidor, e o `cpopg` levanta um erro com a explicação; o `cjsg` funciona. Ver [issue #370](https://github.com/jtrecenti/juscraper/issues/370).
> ⚠️ **STM (bloqueio por IP):** o portal de jurisprudência recusa conexões de datacenter fora do Brasil (veja [Onde rodar](setup.html.md#onde-rodar)). As sessões de julgamento e as pautas (`listar_sessoes` e `pautas`) não passam por esse bloqueio.

## Implementações e status

Status observado no cenário informado, sem garantia de disponibilidade atual. Sem evidência ou após 30 dias, o estado passa a não verificado na próxima geração. A data limite permanece visível entre atualizações. O último relato de falha continua abaixo.

Tabelas geradas em 2026-12-19.

### Tribunais

| Fonte   | Endpoint                       | Estado                                | Verificação   | Válido até   |
|---------|--------------------------------|---------------------------------------|---------------|--------------|
| STF     | `listar_decisoes`              | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| STF     | `contar_decisoes`              | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| STM     | `cjsg`                         | Não verificado                        | -             | -            |
| STM     | `listar_processos`             | Não verificado                        | -             | -            |
| STM     | `movimentacoes`                | Não verificado                        | -             | -            |
| STM     | `baixar_modais`                | Não verificado                        | -             | -            |
| STM     | `listar_sessoes`               | Não verificado                        | -             | -            |
| STM     | `pautas`                       | Não verificado                        | -             | -            |
| STM     | `baixar_inteiro_teor`          | Não verificado                        | -             | -            |
| STM     | `baixar_inteiros_teores`       | Não verificado                        | -             | -            |
| TJAC    | `cpopg`                        | Funcionando                           | 2026-12-11    | 2027-01-10   |
| TJAC    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJAC    | `baixar_acordao_por_processo`  | Não verificado                        | -             | -            |
| TJAC    | `baixar_acordaos_por_processo` | Não verificado                        | -             | -            |
| TJAL    | `cpopg`                        | Funcionando                           | 2026-12-11    | 2027-01-10   |
| TJAL    | `cjsg`                         | Funcionando                           | 2026-12-11    | 2027-01-10   |
| TJAL    | `baixar_acordao_por_processo`  | Funcionando                           | 2026-12-11    | 2027-01-10   |
| TJAL    | `baixar_acordaos_por_processo` | Funcionando                           | 2026-12-11    | 2027-01-10   |
| TJAM    | `cpopg`                        | Funcionando                           | 2026-12-11    | 2027-01-10   |
| TJAM    | `cjsg`                         | Funcionando                           | 2026-12-16    | 2027-01-15   |
| TJAM    | `baixar_acordao_por_processo`  | Funcionando                           | 2026-12-16    | 2027-01-15   |
| TJAM    | `baixar_acordaos_por_processo` | Funcionando                           | 2026-12-16    | 2027-01-15   |
| TJBA    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJCE    | `cpopg`                        | Funcionando                           | 2026-12-11    | 2027-01-10   |
| TJCE    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJCE    | `baixar_acordao`               | Não verificado                        | -             | -            |
| TJCE    | `baixar_acordaos`              | Não verificado                        | -             | -            |
| TJDFT   | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJES    | `cjsg`                         | Funcionando                           | 2026-12-16    | 2027-01-15   |
| TJES    | `cjpg`                         | Funcionando                           | 2026-12-16    | 2027-01-15   |
| TJMG    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJMG    | `cposg`                        | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJMS    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJMS    | `cjpg`                         | Não verificado                        | -             | -            |
| TJMS    | `baixar_acordao`               | Não verificado                        | -             | -            |
| TJMS    | `baixar_acordaos`              | Não verificado                        | -             | -            |
| TJMS    | `baixar_sentenca`              | Não verificado                        | -             | -            |
| TJMS    | `baixar_sentencas`             | Não verificado                        | -             | -            |
| TJMT    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-11-14    | 2026-12-14   |
| TJPA    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJPB    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJPE    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJPE    | `cpopg`                        | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJPI    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJPR    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJRJ    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJRN    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJRO    | `cjsg`                         | Não verificado (último: Indisponível) | 2026-10-03    | 2026-11-02   |
| TJRR    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJRS    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-14    | 2026-11-13   |
| TJSC    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJSP    | `cpopg`                        | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJSP    | `cposg`                        | Não verificado (último: Funcionando)  | 2026-11-14    | 2026-12-14   |
| TJSP    | `cjsg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJSP    | `cjpg`                         | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TJSP    | `baixar_acordao`               | Não verificado                        | -             | -            |
| TJSP    | `baixar_acordaos`              | Não verificado                        | -             | -            |
| TJSP    | `baixar_acordao_por_processo`  | Não verificado                        | -             | -            |
| TJSP    | `baixar_acordaos_por_processo` | Não verificado                        | -             | -            |
| TJSP    | `baixar_sentenca`              | Não verificado                        | -             | -            |
| TJSP    | `baixar_sentencas`             | Não verificado                        | -             | -            |
| TJTO    | `cjsg`                         | Não verificado (último: Indisponível) | 2026-10-03    | 2026-11-02   |
| TJTO    | `cjpg`                         | Não verificado (último: Indisponível) | 2026-10-03    | 2026-11-02   |
| TJTO    | `cjsg_ementa`                  | Não verificado                        | -             | -            |
| TRF1    | `cpopg`                        | Não verificado (último: Funcionando)  | 2026-10-03    | 2026-11-02   |
| TRF1    | `cposg`                        | Não verificado                        | -             | -            |
| TRF3    | `cpopg`                        | Não verificado                        | 2026-10-14    | -            |
| TRF3    | `cposg`                        | Não verificado                        | -             | -            |
| TRF3    | `cjsg`                         | Não verificado                        | -             | -            |
| TRF5    | `cpopg`                        | Não verificado (último: Indisponível) | 2026-10-14    | 2026-11-13   |
| TRF6    | `cpopg`                        | Não verificado (último: Indisponível) | 2026-10-03    | 2026-11-02   |
| TSE     | `baixar_inteiro_teor`          | Não verificado                        | -             | -            |
| TSE     | `baixar_inteiros_teores`       | Não verificado                        | -             | -            |

### Agregadores

| Fonte        | Endpoint              | Estado                               | Verificação   | Válido até   |
|--------------|-----------------------|--------------------------------------|---------------|--------------|
| Comunica CNJ | `listar_comunicacoes` | Não verificado (último: Funcionando) | 2026-10-03    | 2026-11-02   |
| Datajud      | `listar_processos`    | Não verificado (último: Funcionando) | 2026-10-03    | 2026-11-02   |
| Datajud      | `contar_processos`    | Não verificado (último: Funcionando) | 2026-10-14    | 2026-11-13   |
| Falcão       | `listar_decisoes`     | Não verificado (último: Funcionando) | 2026-10-14    | 2026-11-13   |
| JusBR        | `cpopg`               | Não verificado                       | -             | -            |
| JusBR        | `download_documents`  | Não verificado                       | -             | -            |
| PDPJ         | `existe`              | Não verificado                       | -             | -            |
| PDPJ         | `cpopg`               | Não verificado                       | -             | -            |
| PDPJ         | `documentos`          | Não verificado                       | -             | -            |
| PDPJ         | `movimentos`          | Não verificado                       | -             | -            |
| PDPJ         | `partes`              | Não verificado                       | -             | -            |
| PDPJ         | `pesquisa`            | Não verificado                       | -             | -            |
| PDPJ         | `contar`              | Não verificado                       | -             | -            |
| PDPJ         | `download_documents`  | Não verificado                       | -             | -            |

### Evidências e limitações

#### STF: `listar_decisoes`

Retornou 5 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘stf’).listar_decisoes(pesquisa=’pejotização’, classe=’Rcl’, paginas=1, tamanho_pagina=5). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L362)

#### STF: `contar_decisoes`

Retornou 52 linhas de total e facetas; o total foi positivo.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘stf’).contar_decisoes(pesquisa=’pejotização’, classe=’Rcl’). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L469)

#### TJAC: `cpopg`

Retornou 1 processo, com id_processo e classe preenchidos e 24 movimentações lidas da página do processo; 2 PDF(s) de documento público gravados pela pasta digital. Colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: macOS local, Wi-Fi sem VPN ativa; jus.scraper(‘tjac’).cpopg(id_cnj=’0715474-89.2025.8.01.0001’, download_pecas=True, diretorio=<pasta temporária>). Somente os parâmetros informados, sem validar outros processos, a retomada ou baixar_movimentacoes=False. Versão ou commit testado: 0.6.0; código 92bda1e894a620366890c399db2f8a2797a4157b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/362d98342ebbac1102bd80fae6fcc9c546e51650/docs/status/2026-12-11.json#L19)

#### TJAC: `cjsg`

Retornou 20 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjac’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L519)

#### TJAL: `cpopg`

Retornou 1 processo, com id_processo e classe preenchidos e 33 movimentações lidas da página do processo; 2 PDF(s) de documento público gravados pela pasta digital. Colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: macOS local, Wi-Fi sem VPN ativa; jus.scraper(‘tjal’).cpopg(id_cnj=’0724078-75.2026.8.02.0001’, download_pecas=True, diretorio=<pasta temporária>). Somente os parâmetros informados, sem validar outros processos, a retomada ou baixar_movimentacoes=False. Versão ou commit testado: 0.6.0; código 92bda1e894a620366890c399db2f8a2797a4157b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/362d98342ebbac1102bd80fae6fcc9c546e51650/docs/status/2026-12-11.json#L184)

#### TJAL: `cjsg`

Retornou 40 acórdãos em 2 páginas, com processo, cd_acordao, data_julgamento e ementa preenchidos. Colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Windows local, Wi-Fi residencial; jus.scraper(‘tjal’).cjsg(pesquisa=’dano moral’, paginas=range(1, 3)). Duas páginas, sem outros filtros. Versão ou commit testado: 0.6.0; código 9e09cdad46bbfcfd189cd625c51ff2e5ade1881d.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/78494d53c34d8e6da3b40c44c6dacc05c4c7cab4/docs/status/2026-12-11-tjal.json#L20)

#### TJAL: `baixar_acordao_por_processo`

Gravou o PDF do acórdão da apelação (328866 bytes, começa com %PDF-) pela movimentação no cposg5/, sem login e sem captcha.

Ambiente/cenário: Windows local, Wi-Fi residencial; jus.scraper(‘tjal’).baixar_acordao_por_processo(‘0724125-83.2025.8.02.0001’, ‘23/09/2026’, diretorio=<pasta temporária>). Um processo, cujo acórdão vem depois de um documento com senha. Versão ou commit testado: 0.6.0; código 9e09cdad46bbfcfd189cd625c51ff2e5ade1881d.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/78494d53c34d8e6da3b40c44c6dacc05c4c7cab4/docs/status/2026-12-11-tjal.json#L103)

#### TJAL: `baixar_acordaos_por_processo`

Gravou os 2 PDFs (apelação e incidente de embargos de declaração), com motivo_falha vazio nas duas linhas.

Ambiente/cenário: Windows local, Wi-Fi residencial; jus.scraper(‘tjal’).baixar_acordaos_por_processo(<tabela com 0724125-83.2025.8.02.0001 e 0741201-23.2025.8.02.0001, julgados em 23/09/2026>, diretorio=<pasta temporária>). Sem retomada. Versão ou commit testado: 0.6.0; código 9e09cdad46bbfcfd189cd625c51ff2e5ade1881d.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/78494d53c34d8e6da3b40c44c6dacc05c4c7cab4/docs/status/2026-12-11-tjal.json#L174)

#### TJAM: `cpopg`

Retornou 1 processo, com id_processo e classe preenchidos e 31 movimentações lidas da página do processo; 2 PDF(s) de documento público gravados pela pasta digital. Colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: macOS local, Wi-Fi sem VPN ativa; jus.scraper(‘tjam’).cpopg(id_cnj=’0696361-10.2021.8.04.0001’, download_pecas=True, diretorio=<pasta temporária>). Somente os parâmetros informados, sem validar outros processos, a retomada ou baixar_movimentacoes=False. Versão ou commit testado: 0.6.0; código 92bda1e894a620366890c399db2f8a2797a4157b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/362d98342ebbac1102bd80fae6fcc9c546e51650/docs/status/2026-12-11.json#L349)

#### TJAM: `cjsg`

Retornou 20 acórdãos em 2 páginas, com processo, cd_acordao, data_julgamento e ementa preenchidos. Colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, rede do contribuidor; VPN não inspecionada; jus.scraper(‘tjam’).cjsg(pesquisa=’dano moral’, paginas=range(1, 3)). Duas páginas, sem outros filtros. Versão ou commit testado: 0.7.0; código 5695dbf5c5bcf4dd9d284e2a154e6abb9b6a8779.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/62de41bed838991336f3d6682bd0dccb2b857aeb/docs/status/2026-12-16-tjam.json#L19)

#### TJAM: `baixar_acordao_por_processo`

Gravou o PDF do acórdão da apelação (409743 bytes, começa com %PDF-) pela movimentação no cposgcr/, sem login e sem captcha.

Ambiente/cenário: Linux local, rede do contribuidor; VPN não inspecionada; jus.scraper(‘tjam’).baixar_acordao_por_processo(‘0696361-10.2021.8.04.0001’, ‘26/05/2025’, diretorio=<pasta temporária>). Um processo, cujo acórdão vem depois de um documento com senha. Versão ou commit testado: 0.7.0; código 5695dbf5c5bcf4dd9d284e2a154e6abb9b6a8779.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/62de41bed838991336f3d6682bd0dccb2b857aeb/docs/status/2026-12-16-tjam.json#L102)

#### TJAM: `baixar_acordaos_por_processo`

Gravou os 2 PDFs (duas apelações), com motivo_falha vazio nas duas linhas.

Ambiente/cenário: Linux local, rede do contribuidor; VPN não inspecionada; jus.scraper(‘tjam’).baixar_acordaos_por_processo(<tabela com 0696361-10.2021.8.04.0001, julgado em 26/05/2025, e 0708349-62.2020.8.04.0001, julgado em 25/11/2024>, diretorio=<pasta temporária>). Sem retomada. Versão ou commit testado: 0.7.0; código 5695dbf5c5bcf4dd9d284e2a154e6abb9b6a8779.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/62de41bed838991336f3d6682bd0dccb2b857aeb/docs/status/2026-12-16-tjam.json#L173)

#### TJBA: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjba’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L762)

#### TJCE: `cpopg`

Retornou 1 processo, com id_processo e classe preenchidos e 48 movimentações lidas da página do processo; 6 PDF(s) de documento público gravados pela pasta digital. Colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: macOS local, Wi-Fi sem VPN ativa; jus.scraper(‘tjce’).cpopg(id_cnj=’0050879-05.2020.8.06.0119’, download_pecas=True, diretorio=<pasta temporária>). Somente os parâmetros informados, sem validar outros processos, a retomada ou baixar_movimentacoes=False. Versão ou commit testado: 0.6.0; código 92bda1e894a620366890c399db2f8a2797a4157b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/362d98342ebbac1102bd80fae6fcc9c546e51650/docs/status/2026-12-11.json#L514)

#### TJCE: `cjsg`

Retornou 20 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjce’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L823)

#### TJDFT: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjdft’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L890)

#### TJES: `cjsg`

Retornou 40 acórdãos em 2 páginas no core padrão (pje2g), com processo, relator, ementa e acordao preenchidos, e 40 decisões monocráticas em 2 páginas no core pje2g_mono, com processo, relator e inteiro_teor preenchidos. Colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, rede residencial; jus.scraper(‘tjes’).cjsg(pesquisa=’dano moral’, paginas=range(1, 3)) e o mesmo com core=’pje2g_mono’. Duas páginas, sem outros filtros. Versão ou commit testado: 0.7.0; código 2652a6b44c028e51a6c3a098ff54f4d1d0da6b21.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/7e6d083e8673ed82c658e9b415faf0a4927e3911/docs/status/2026-12-16-tjes.json#L20)

#### TJES: `cjpg`

Retornou 40 sentenças em 2 páginas, com processo, relator, inteiro_teor, comarca e id_comarca preenchidos. O texto da sentença, que faltava na verificação de 03/10/2026, vem em inteiro_teor. Colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, rede residencial; jus.scraper(‘tjes’).cjpg(pesquisa=’dano moral’, paginas=range(1, 3)). Duas páginas, sem outros filtros. Versão ou commit testado: 0.7.0; código 2652a6b44c028e51a6c3a098ff54f4d1d0da6b21.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/7e6d083e8673ed82c658e9b415faf0a4927e3911/docs/status/2026-12-16-tjes.json#L187)

#### TJMG: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjmg’).cjsg(pesquisa=’dano moral presumido’, paginas=1, data_julgamento_inicio=’2025-01-01’, data_julgamento_fim=’2025-03-31’). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1214)

#### TJMG: `cposg`

Retornou três recursos do CNJ consultado, com processo, classe, partes e advogados. Os três registros passaram pelo schema de saída após converter datas ausentes de NaT para None.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjmg’).cposg(id_cnj=’5000344-57.2025.8.13.0461’). Somente esse CNJ; outros processos e recursos não foram verificados.. Versão ou commit testado: 0.4.0; código 85b2a2267bbb2322a5403904879ea8ce4d9b0813.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/7ab5eb287483c346cf264f4d60d24f71a96b2917/docs/status/2026-10-03-tjmg.json#L8)

#### TJMS: `cjsg`

Retornou 100 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjms’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1299)

#### TJMT: `cjsg`

Retornou 10 registros, com processo e ementa preenchidos; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: macOS local, Wi-Fi residencial sem VPN ativa; jus.scraper(‘tjmt’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.5.0; código 38bb88fcaa7f6b509b0e836cb317468ba29e7110.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/f93cc9adf23f9f1e1368b1b2dbc1a8ee20e5903c/docs/status/2026-11-14.json#L583)

#### TJPA: `cjsg`

Retornou 25 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjpa’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1442)

#### TJPB: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjpb’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1513)

#### TJPE: `cjsg`

Retornou 5 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjpe’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1581)

#### TJPE: `cpopg`

Retornou 1 registro; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjpe’).cpopg(id_cnj=’00963022520218172001’). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1651)

#### TJPI: `cjsg`

Retornou 25 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjpi’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1816)

#### TJPR: `cjsg`

Retornou 50 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjpr’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L1874)

#### TJRJ: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjrj’).cjsg(pesquisa=’dano moral’, paginas=1, ano_inicio=2024, ano_fim=2024). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2256)

#### TJRN: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjrn’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2342)

#### TJRO: `cjsg`

As duas tentativas terminaram em JSONDecodeError. A resposta HTTP 200 inspecionada contém uma página que declara bloqueio por suspeita de robotização.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjro’).cjsg(pesquisa=’direito’, paginas=1), executada duas vezes. Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2403)

#### TJRR: `cjsg`

Retornou 20 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjrr’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2479)

#### TJRS: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado. O erro Solr que esvaziou as buscas de 03/10 não se repetiu.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjrs’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código ea68b715d35bc45b07612911c1348a13d6e1fb3b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/6892e5f2417ecc945648c99b05d0bd8bb79d976c/docs/status/2026-10-14.json#L400)

#### TJSC: `cjsg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjsc’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2636)

#### TJSP: `cpopg`

Retornou 1 registro; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjsp’).cpopg(id_cnj=’1000149-71.2024.8.26.0346’, method=’html’). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L2704)

#### TJSP: `cposg`

As consultas HTML pelos dois CNJs retornaram 1 e 2 registros, com processo e classe preenchidos; as movimentações vieram pela rota Ajax carregarMovimentacoes. Colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: macOS local, Wi-Fi residencial sem VPN ativa; jus.scraper(‘tjsp’).cposg(id_cnj=’1000149-71.2024.8.26.0346’, method=’html’); depois jus.scraper(‘tjsp’).cposg(id_cnj=’00221752420038260344’, method=’html’). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.5.0; código 38bb88fcaa7f6b509b0e836cb317468ba29e7110.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/f93cc9adf23f9f1e1368b1b2dbc1a8ee20e5903c/docs/status/2026-11-14.json#L18)

#### TJSP: `cjsg`

Retornou 20 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjsp’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3008)

#### TJSP: `cjpg`

Retornou 10 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjsp’).cjpg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3075)

#### TJTO: `cjsg`

A busca foi recusada com HTTP 403 nas três tentativas internas do cliente e terminou em RetryExhaustedError. A causa do bloqueio não foi determinada.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjto’).cjsg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3149)

Exceção relacionada: juscraper.core.exceptions.RetryExhaustedError.

#### TJTO: `cjpg`

A busca foi recusada com HTTP 403 nas três tentativas internas do cliente e terminou em RetryExhaustedError. A causa do bloqueio não foi determinada.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘tjto’).cjpg(pesquisa=’direito’, paginas=1). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3207)

Exceção relacionada: juscraper.core.exceptions.RetryExhaustedError.

#### TRF1: `cpopg`

Retornou 1 registro; colunas exigidas e preenchimento mínimo conferidos no cenário informado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘trf1’).cpopg(id_cnj=’10088283520214013502’). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3265)

#### TRF3: `cpopg`

As duas consultas, às 12:31 e 12:34 UTC, receberam HTTP 403 do bot manager Akamai e levantaram BotChallengeBlockedError antes do formulário. O mesmo IP vinha fazendo dezenas de requisições ao TRF3 desde 11:28 UTC, e às 11:30 UTC o cpopg do portal JSF trouxe um processo completo, com HTTP 200 e sem bloqueio. O 403 indica bloqueio por uso intenso do IP, não indisponibilidade do endpoint. Em 03/10 o mesmo CNJ recebeu HTTP 200 e retornou só id_cnj; esta reamostra não chegou ao formulário e não esclarece aquele resultado.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘trf3’).cpopg(id_cnj=’50059460920254036324’), executada duas vezes. Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código ea68b715d35bc45b07612911c1348a13d6e1fb3b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/6892e5f2417ecc945648c99b05d0bd8bb79d976c/docs/status/2026-10-14.json#L683) · [Evidência 2](https://github.com/jtrecenti/juscraper/pull/398#issuecomment-6167865676)

Exceção relacionada: juscraper.core.exceptions.BotChallengeBlockedError.

#### TRF5: `cpopg`

A consulta retornou somente id_cnj, sem processo, classe ou movimentações. O formulário da consulta pública passou a usar o componente classeJudicial e o bloco dataAutuacaoDecoration; o raspador procura o campo classeProcessualProcessoHidden, registra a falha como aviso e devolve a linha sem dados. A coleta falha por incompatibilidade do raspador com o formulário atual.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘trf5’).cpopg(id_cnj=’00584573120254058000’). Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código ea68b715d35bc45b07612911c1348a13d6e1fb3b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/6892e5f2417ecc945648c99b05d0bd8bb79d976c/docs/status/2026-10-14.json#L759)

#### TRF6: `cpopg`

As duas tentativas falharam ao localizar o CAPTCHA esperado. A resposta inspecionada exige JavaScript antes de exibir o conteúdo; o fluxo HTTP do cliente não chegou à consulta.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘trf6’).cpopg(id_cnj=’10052295520234063801’), executada duas vezes. Somente os parâmetros informados, sem validar outros processos ou filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L3594)

Exceção relacionada: builtins.RuntimeError.

#### Comunica CNJ: `listar_comunicacoes`

Retornou 5 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado. A primeira tentativa terminou em timeout; a repetição da mesma consulta retornou 5 comunicações.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘comunica_cnj’).listar_comunicacoes(pesquisa=’resolucao’, paginas=1, itens_por_pagina=5, data_disponibilizacao_inicio=’2026-09-28’, data_disponibilizacao_fim=’2026-10-02’), executada duas vezes. Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L26)

#### Datajud: `listar_processos`

Retornou 1 registro; colunas exigidas e preenchimento mínimo conferidos no cenário informado. A consulta por CNJ funcionou; a tentativa anterior sem CNJ recebeu HTTP 504 e retornou vazio. O estado se limita à consulta por CNJ.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘datajud’).listar_processos(tribunal=’TJSP’, paginas=1, tamanho_pagina=10); depois jus.scraper(‘datajud’).listar_processos(tribunal=’TJSP’, paginas=1, tamanho_pagina=10, numero_processo=’1000413-22.2017.8.26.0415’). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código 91799582d901756b414e7e7eabe774fd3c635ec4.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/18d506ed586599844a64c81081dcdb73d31112f4/docs/status/2026-10-03.json#L142)

#### Datajud: `contar_processos`

Retornou 1 linha para o TJSP, com contagem 1 e relação exata (eq); colunas exigidas, preenchimento mínimo e total positivo conferidos no cenário informado. A resposta levou cerca de 40 segundos. O estado se limita à contagem por CNJ.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘datajud’).contar_processos(tribunal=’TJSP’, numero_processo=’1000413-22.2017.8.26.0415’). Somente a contagem pelo CNJ informado, sem validar filtros por classe, assunto, ano, data ou movimentação. Versão ou commit testado: 0.4.0; código ea68b715d35bc45b07612911c1348a13d6e1fb3b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/6892e5f2417ecc945648c99b05d0bd8bb79d976c/docs/status/2026-10-14.json#L23)

#### Falcão: `listar_decisoes`

Retornou 5 registros; colunas exigidas e preenchimento mínimo conferidos no cenário informado. A chamada única recebeu HTTP 200; o HTTP 429 de 03/10 não se repetiu. A ementa veio preenchida em 3 dos 5 registros.

Ambiente/cenário: Linux local, Wi-Fi sem VPN ativa; jus.scraper(‘falcao’).listar_decisoes(pesquisa=’dano moral’, paginas=1, tamanho_pagina=5). Somente a primeira página, sem validação de paginação adicional ou de outros filtros. Versão ou commit testado: 0.4.0; código ea68b715d35bc45b07612911c1348a13d6e1fb3b.

[Evidência 1](https://github.com/jtrecenti/juscraper/blob/6892e5f2417ecc945648c99b05d0bd8bb79d976c/docs/status/2026-10-14.json#L77)
