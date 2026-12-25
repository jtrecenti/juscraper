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
* [TJGO](tribunais/tjgo.html.md)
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

As tabelas mostram quais consultas o juscraper oferece. Para saber quando cada uma foi testada e o que o portal devolveu, consulte o [registro de verificações](https://github.com/jtrecenti/juscraper/blob/main/docs/status/README.md).

Os quatro métodos mais comuns seguem a convenção do e-SAJ, sistema usado pelo Tribunal de Justiça de São Paulo.

| Método   | Significado                                                | O que faz                                                      |
|----------|------------------------------------------------------------|----------------------------------------------------------------|
| `cjsg`   | **C**onsulta de **J**urisprudência de **S**egundo **G**rau | Busca acórdãos (decisões dos tribunais) por palavras e filtros |
| `cjpg`   | **C**onsulta de **J**ulgados de **P**rimeiro **G**rau      | Busca sentenças (decisões de juízes de primeira instância)     |
| `cpopg`  | **C**onsulta de **P**rocessos de **P**rimeiro **G**rau     | Abre processos de primeira instância pelo número               |
| `cposg`  | **C**onsulta de **P**rocessos de **S**egundo **G**rau      | Abre processos de segunda instância pelo número                |

Os outros nomes dizem o que fazem: `listar_decisoes`, `contar_processos`, `baixar_acordaos` e assim por diante. A página [O que dá para coletar](o-que-coletar.html.md) explica cada tipo de consulta com calma.

### Tribunais Disponíveis

| Tribunal   | Funcionalidades Disponíveis                                                                                                                                                             |
|------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| STF        | baixar_peca, baixar_pecas, contar_decisoes, listar_decisoes, listar_pecas                                                                                                               |
| TSE        | cjsg, baixar_inteiro_teor, baixar_inteiros_teores                                                                                                                                       |
| STM        | cjsg, baixar_inteiro_teor, baixar_inteiros_teores, baixar_modais, listar_processos, listar_sessoes, movimentacoes, pautas                                                               |
| TJAC       | cpopg, cjsg, baixar_acordao_por_processo, baixar_acordaos_por_processo, vinculos                                                                                                        |
| TJAL       | cpopg, cjsg, baixar_acordao_por_processo, baixar_acordaos_por_processo, vinculos                                                                                                        |
| TJAM       | cpopg, cjsg, baixar_acordao_por_processo, baixar_acordaos_por_processo, vinculos                                                                                                        |
| TJBA       | cjsg, baixar_acordao, baixar_acordaos                                                                                                                                                   |
| TJCE       | cpopg, cjsg, baixar_acordao, baixar_acordaos, vinculos                                                                                                                                  |
| TJDFT      | cjsg                                                                                                                                                                                    |
| TJES       | cjsg, cjpg                                                                                                                                                                              |
| TJGO       | cjsg, baixar_acordao, baixar_acordaos                                                                                                                                                   |
| TJMG       | cposg, cjsg, baixar_acordao, baixar_acordaos, vinculos                                                                                                                                  |
| TJMS       | cpopg, cjsg, cjpg, baixar_acordao, baixar_acordaos, baixar_sentenca, baixar_sentencas, vinculos                                                                                         |
| TJMT       | cjsg                                                                                                                                                                                    |
| TJPA       | cjsg                                                                                                                                                                                    |
| TJPB       | cjsg, baixar_acordao, baixar_acordaos                                                                                                                                                   |
| TJPE       | cpopg, cjsg, vinculos                                                                                                                                                                   |
| TJPI       | cjsg, baixar_acordao, baixar_acordaos                                                                                                                                                   |
| TJPR       | cjsg, baixar_acordao, baixar_acordaos                                                                                                                                                   |
| TJRJ       | cjsg, baixar_acordao, baixar_acordaos                                                                                                                                                   |
| TJRN       | cjsg                                                                                                                                                                                    |
| TJRO       | cjsg                                                                                                                                                                                    |
| TJRR       | cjsg                                                                                                                                                                                    |
| TJRS       | cjsg                                                                                                                                                                                    |
| TJSC       | cjsg, baixar_acordao, baixar_acordaos                                                                                                                                                   |
| TJSP       | cpopg, cposg, cjsg, cjpg, baixar_acordao, baixar_acordao_eproc, baixar_acordao_por_processo, baixar_acordaos, baixar_acordaos_por_processo, baixar_sentenca, baixar_sentencas, vinculos |
| TJTO       | cjsg, cjpg, baixar_acordao, baixar_acordaos, cjsg_ementa                                                                                                                                |
| TRF1       | cpopg, cposg, vinculos                                                                                                                                                                  |
| TRF3       | cpopg, cposg, cjsg, baixar_acordao, baixar_acordaos, vinculos                                                                                                                           |
| TRF5       | cpopg, vinculos                                                                                                                                                                         |
| TRF6       | cpopg, vinculos                                                                                                                                                                         |

### Agregadores Disponíveis

| Nome        | Funcionalidades Disponíveis                                                         |
|-------------|-------------------------------------------------------------------------------------|
| ComunicaCNJ | listar_comunicacoes                                                                 |
| Datajud     | contar_processos, listar_processos                                                  |
| Falcao      | listar_decisoes                                                                     |
| JusBR       | cpopg, download_documents                                                           |
| PDPJ        | cpopg, contar, documentos, download_documents, existe, movimentos, partes, pesquisa |

Os agregadores: o DataJud é a API pública de metadados processuais do CNJ; o ComunicaCNJ, a API de comunicações processuais do CNJ; o Falcão, a jurisprudência nacional da Justiça do Trabalho (TST e TRTs); o JusBR e o PDPJ, a consulta processual da Plataforma Digital do Poder Judiciário, que exige [login no gov.br](setup.html.md#login-no-jusbr-e-no-pdpj).

## Onde está o texto inteiro das decisões

Em muitos tribunais, a busca já traz o texto inteiro da decisão (o **inteiro teor**). Em outros, ela traz só a ementa, e o texto vem num arquivo, que um método `baixar_*` baixa a partir da tabela da busca. A tabela diz o caso de cada tipo de decisão que a busca traz. “Resultado” é só a proclamação do julgamento (“negaram provimento ao recurso, por unanimidade”), sem o relatório e o voto.

As colunas são as do `cjsg`, salvo quando a tabela diz outra consulta. Os raspadores que não aparecem não têm busca de jurisprudência.

| Raspador            | Decisão                                                   | O que a busca traz                                    | Como ter o texto inteiro                                                                                        | Limites                                                                                                                                                |
|---------------------|-----------------------------------------------------------|-------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------|
| STF                 | Acórdão                                                   | Ementa e texto inteiro                                | Coluna `inteiro_teor` do `listar_decisoes`, em texto                                                            | Vazia em quase todos os julgados até 2011. `incluir_inteiro_teor=False` a deixa de fora.                                                               |
| STF                 | Monocrática                                               | Texto inteiro                                         | Coluna `decisao_texto` do `listar_decisoes`, em texto                                                           | Pede `base="decisoes"`.                                                                                                                                |
| TSE                 | Acórdão e resolução (TSE e TREs)                          | Ementa e resultado, em `decisao`                      | `baixar_inteiros_teores`, em PDF                                                                                | 10 s por decisão. `temInteiroTeorPDF` diz se há PDF.                                                                                                   |
| TSE                 | Monocrática e sentença                                    | Texto inteiro                                         | Coluna `inteiro_teor`, em texto                                                                                 | Só vêm com `tipo_decisao`.                                                                                                                             |
| STM                 | Acórdão                                                   | Ementa                                                | `baixar_inteiros_teores`, em PDF, pela `url_inteiro_teor`                                                       | PDFs antigos são imagem digitalizada, sem texto.                                                                                                       |
| TJAC, TJAL, TJAM    | Acórdão                                                   | Ementa                                                | `baixar_acordaos_por_processo`, em PDF                                                                          | Vários pedidos por decisão. A linha sem documento público que corresponda sai `sem_acordao`.                                                           |
| TJAC, TJAL, TJAM    | Monocrática                                               | Quase sempre nenhum texto                             | `baixar_acordaos_por_processo`, em PDF                                                                          | Pede `tipo_decisao="monocratica"`. Os mesmos do acórdão.                                                                                               |
| TJBA                | Acórdão do PJe                                            | Ementa e acórdão, sem o relatório e o voto            | `baixar_acordaos`, em HTML                                                                                      |                                                                                                                                                        |
| TJBA                | Decisão do Projudi (Turmas Recursais) e acórdão do SAJ    | Texto inteiro                                         | Coluna `inteiro_teor`, em texto; o arquivo, por `baixar_acordaos` (HTML, PDF ou DOC)                            | O portal marca os acórdãos do SAJ como monocráticas.                                                                                                   |
| TJBA                | Monocrática do PJe                                        | Texto inteiro                                         | Coluna `inteiro_teor`, em texto                                                                                 | Sem `hash`, não há arquivo para baixar.                                                                                                                |
| TJCE                | Acórdão                                                   | Ementa                                                | `baixar_acordaos`, em PDF                                                                                       | Em 24 e 25/12/2026, o portal não entregava nenhum PDF.                                                                                                 |
| TJCE                | Monocrática                                               | Quase sempre nenhum texto                             | `baixar_acordaos`, em PDF (não verificado)                                                                      | Pede `tipo_decisao="monocratica"`. A conferência espera o portal voltar ([#1413](https://github.com/jtrecenti/juscraper/issues/1413)).                 |
| TJDFT               | Acórdão                                                   | Ementa e texto inteiro                                | Coluna `inteiro_teor`, em texto                                                                                 | `decisao` é só o resultado. Falta o texto no acórdão que o portal marca como sem inteiro teor.                                                         |
| TJDFT               | Monocrática                                               | Texto inteiro                                         | Coluna `inteiro_teor`, em texto                                                                                 | Vem numa linha só, sem os parágrafos.                                                                                                                  |
| TJES                | Acórdão                                                   | Ementa e texto inteiro                                | Coluna `acordao`, em texto                                                                                      | Na base antiga da Turma Recursal (`core="turma_recursal_legado"`), o texto vem em `ementa`.                                                            |
| TJES                | Monocrática                                               | Texto inteiro                                         | Coluna `inteiro_teor`, em texto                                                                                 | Pede `core="pje2g_mono"`.                                                                                                                              |
| TJES                | Sentença                                                  | Texto inteiro                                         | Coluna `inteiro_teor` do `cjpg`, em texto                                                                       |                                                                                                                                                        |
| TJGO                | Decisão de 2º grau e de Turma Recursal                    | Ementa                                                | `baixar_acordaos`, em PDF                                                                                       | A tabela não diz se é acórdão ou monocrática. Fora da busca do mesmo raspador, cada arquivo pede um token do Chrome.                                   |
| TJMG                | Acórdão                                                   | Ementa                                                | `baixar_acordaos`, em PDF                                                                                       | A busca só traz acórdãos.                                                                                                                              |
| TJMS                | Acórdão                                                   | Ementa                                                | `baixar_acordaos`, em PDF                                                                                       |                                                                                                                                                        |
| TJMS                | Monocrática                                               | Quase sempre nenhum texto                             | `baixar_acordaos`, em PDF                                                                                       | Pede `tipo_decisao="monocratica"`.                                                                                                                     |
| TJMS                | Sentença                                                  | Texto inteiro                                         | Coluna `inteiro_teor` do `cjpg`, em texto; o PDF, por `baixar_sentencas`                                        |                                                                                                                                                        |
| TJMT                | Acórdão                                                   | Ementa e texto inteiro                                | Coluna `inteiro_teor`, em texto                                                                                 |                                                                                                                                                        |
| TJMT                | Monocrática                                               | Texto inteiro                                         | Coluna `inteiro_teor`, em texto                                                                                 | Parte das do PJe vem sem texto, e não há outra rota conhecida.                                                                                         |
| TJPA                | Acórdão e monocrática                                     | Ementa nos acórdãos; nenhum texto nas monocráticas    | Sem rota na biblioteca                                                                                          |                                                                                                                                                        |
| TJPB                | Acórdão                                                   | Ementa, cortada em 500 caracteres                     | `baixar_acordaos`, em HTML                                                                                      | Em parte dos acórdãos, a ementa e a data são as de outro julgamento do mesmo processo.                                                                 |
| TJPB                | Monocrática                                               | Ementa do acórdão do processo, e não a da monocrática | `baixar_acordaos`, em HTML                                                                                      | Pede `decisoes=True`. A data também é a do acórdão.                                                                                                    |
| TJPE                | Acórdão                                                   | Texto inteiro; ementa, quando há                      | Coluna `acordao`, em texto                                                                                      | Nos processos físicos, `decisao` é só a certidão do julgamento.                                                                                        |
| TJPE                | Monocrática                                               | Texto inteiro                                         | Coluna `decisao`, em texto                                                                                      |                                                                                                                                                        |
| TJPI                | Acórdão                                                   | Só a ementa                                           | `baixar_acordaos`, em HTML                                                                                      |                                                                                                                                                        |
| TJPI                | Decisão terminativa (monocrática) e tese de uniformização | Texto inteiro                                         | Coluna `inteiro_teor`, em texto; a página da decisão, por `baixar_acordaos` (HTML)                              |                                                                                                                                                        |
| TJPI                | Súmula                                                    | Texto inteiro                                         | Coluna `inteiro_teor`, em texto                                                                                 | O portal não abre a página das súmulas, e `baixar_acordaos` não as baixa.                                                                              |
| TJPR                | Acórdão e monocrática                                     | Ementa nos acórdãos; nenhum texto nas monocráticas    | Coluna `inteiro_teor`, em texto, com `incluir_inteiro_teor=True`; o arquivo, por `baixar_acordaos` (PDF ou ZIP) | Segredo de justiça vem sem texto e sem arquivo. As antigas podem não ter arquivo.                                                                      |
| TJRJ                | Acórdão e monocrática                                     | Ementa                                                | `baixar_acordaos`, em PDF, pela `arq_ged`                                                                       | Segredo de justiça e Tribunais de Alçada não têm o documento. Na Turma Recursal, o PDF é o do voto. PDFs antigos podem ser imagem, sem texto.          |
| TJRN                | Acórdão                                                   | Ementa e texto inteiro                                | Coluna `inteiro_teor`, em texto                                                                                 | Nos do SAJ, a `ementa` vem cortada em 2.000 caracteres.                                                                                                |
| TJRN                | Monocrática e sentença                                    | Texto inteiro                                         | Coluna `inteiro_teor`, em texto                                                                                 | Em geral sem ementa: busque com `buscar_em="inteiro_teor"`.                                                                                            |
| TJRO                | Acórdão                                                   | Ementa e texto inteiro, em linhas separadas           | Coluna `inteiro_teor` das linhas de `tipo` `ACÓRDÃO`, em texto                                                  |                                                                                                                                                        |
| TJRO                | Monocrática, sentença e voto                              | Texto inteiro                                         | Coluna `inteiro_teor`, em texto                                                                                 | Pede `tipo=["DECISÃO"]`, `tipo=["SENTENÇA"]` ou `tipo=["VOTO"]`.                                                                                       |
| TJRR                | Acórdão                                                   | Ementa e texto inteiro                                | Coluna `inteiro_teor`, em texto                                                                                 | Segredo de justiça vem sem o texto.                                                                                                                    |
| TJRR                | Monocrática                                               | Nenhum texto                                          | `cjsg` com `diretorio=`, em PDF, na coluna `caminho_inteiro_teor`                                               | O PDF só pode ser baixado durante a busca.                                                                                                             |
| TJRS                | Acórdão e monocrática                                     | Ementa e texto inteiro                                | Coluna `inteiro_teor`, em texto                                                                                 | Vazia nas decisões de 1998 vistas.                                                                                                                     |
| TJSC                | Acórdão                                                   | Ementa e resultado, em `decisao`                      | `baixar_acordaos`, em HTML                                                                                      |                                                                                                                                                        |
| TJSC                | Monocrática, sentença e despacho                          | Texto da decisão                                      | Coluna `decisao`, em texto; o documento, por `baixar_acordaos` (HTML)                                           | Quase nunca têm ementa: busque com `buscar_em="inteiro_teor"`.                                                                                         |
| TJSP (eSAJ)         | Acórdão                                                   | Ementa                                                | `baixar_acordaos`, em PDF                                                                                       |                                                                                                                                                        |
| TJSP (eSAJ)         | Monocrática                                               | Quase sempre nenhum texto                             | `baixar_acordaos`, em PDF                                                                                       | Pede `tipo_decisao="monocratica"`.                                                                                                                     |
| TJSP (eSAJ)         | Sentença                                                  | Texto inteiro                                         | Coluna `inteiro_teor` do `cjpg`, em texto; o PDF, por `baixar_sentencas`                                        |                                                                                                                                                        |
| TJSP (eproc)        | Acórdão                                                   | Ementa e resultado, em `decisao`                      | `baixar_acordaos`, em HTML                                                                                      | Pede `fonte="eproc"`, como as duas linhas seguintes.                                                                                                   |
| TJSP (eproc)        | Monocrática                                               | Texto inteiro                                         | Coluna `decisao`, em texto                                                                                      | Em 25/12/2026, as do 2º grau paravam em 13/11/2026.                                                                                                    |
| TJSP (eproc)        | Sentença                                                  | Texto inteiro                                         | Coluna `inteiro_teor` do `cjpg`, em texto                                                                       |                                                                                                                                                        |
| TJTO                | Acórdão                                                   | Ementa                                                | `baixar_acordaos`, em HTML                                                                                      | 120 s por documento, por causa do bloqueio do portal.                                                                                                  |
| TJTO                | Monocrática e sentença                                    | Texto inteiro                                         | Coluna `inteiro_teor` do `cjsg` ou do `cjpg`, em texto                                                          | Pede `tipo_documento="decisoes"` ou `tipo_documento="sentencas"`.                                                                                      |
| TRF3                | Acórdão                                                   | Ementa e, nos processos do PJe, texto inteiro         | Coluna `inteiro_teor`, em texto; quando ela vem vazia, `baixar_acordaos` (HTML ou PDF)                          | Vazia em quase todos os julgados até 2016 e em parte dos de 2017 a 2023, em que só vem o resultado, em `decisao`. Até 2002, o PDF é imagem, sem texto. |
| TRF3                | Monocrática                                               | Texto inteiro                                         | Coluna `inteiro_teor`, em texto                                                                                 |                                                                                                                                                        |
| Falcão (TST e TRTs) | Acórdão, monocrática, sentença e recurso de revista       | Texto inteiro; ementa, quando há                      | Coluna `inteiro_teor` do `listar_decisoes`, em texto                                                            | Com `colecao="precedentes"`, vêm enunciados, sem essa coluna.                                                                                          |

O que o portal faz em cada caso, com as medições, está em [Condutas dos sistemas](condutas-dos-sistemas.html.md).

## Portais com bloqueio

Alguns portais bloqueiam o acesso automatizado. O relato completo de cada caso, com as exceções que o raspador levanta, está em [Portais bloqueados](setup.html.md#portais-bloqueados).

> ⚠️ **TJAP (sem raspador):** a busca de jurisprudência exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e sem ele o portal responde “A verificação de segurança falhou”. O raspador foi retirado, e `jus.scraper("tjap")` levanta um erro com a explicação. Ver [issue #279](https://github.com/jtrecenti/juscraper/issues/279).
> ⚠️ **TJGO (`cjsg` com o Chrome da máquina):** desde 12/11/2026 a busca de jurisprudência exige um CAPTCHA (Cloudflare Turnstile) a cada termo buscado. O `cjsg` gera o token num Chrome comum, aberto numa janela só para isso: precisa do extra `navegador` e de um computador com tela, não roda no Google Colab nem em CI, e pede no máximo um token a cada 3 s. O `baixar_acordaos` não pede token para os arquivos listados pela busca do mesmo raspador; para os outros, pede um por arquivo. Muitas aberturas seguidas do Chrome bloqueiam o endereço IP por uns 15 minutos. Ver [TJGO em Instalação e acesso](setup.html.md#tjgo).
> ⚠️ **TJMS (`cpopg` com o Chrome da máquina):** a consulta de processos de 1º grau exige um CAPTCHA invisível (reCAPTCHA v3) a cada busca. O `cpopg` gera o token num Chrome comum, aberto numa janela só para isso: precisa do extra `navegador` e de um computador com tela, não roda no Google Colab nem em CI, e faz no máximo uma busca a cada 3 s. O `cjsg`, o `cjpg` e os PDFs funcionam sem o Chrome. Ver [TJMS em Instalação e acesso](setup.html.md#tjms).
> ⚠️ **TSE (`cjsg` precisa de navegador com tela):** a busca exige um CAPTCHA invisível (hCaptcha) a cada página, que pedidos HTTP simples não obtêm. O `cjsg` abre o Chrome da máquina (ou o Chromium, ou o Edge) numa janela, só para gerar o token, e por isso precisa do extra `navegador` e de um computador com tela: não roda no Google Colab nem em CI. O inteiro teor das decisões do TSE e dos TREs e os catálogos do formulário de busca vêm sem CAPTCHA. Ver [Portais bloqueados](setup.html.md#tse).
> ⚠️ **TJSE (sem raspador):** a busca de jurisprudência exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e não há outra rota pública de busca. `jus.scraper("tjse")` levanta um erro com a explicação. Ver [issue #376](https://github.com/jtrecenti/juscraper/issues/376).
> ⚠️ **TJMA (sem raspador):** a busca de jurisprudência exige um captcha de texto e um reCAPTCHA v2, os dois validados no servidor, e `jus.scraper("tjma")` levanta um erro com a explicação. Ver [issue #375](https://github.com/jtrecenti/juscraper/issues/375).
> ⚠️ **TRF2 (sem raspador):** a consulta processual pública do eproc exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e `jus.scraper("trf2")` levanta um erro com a explicação. Ver [issue #373](https://github.com/jtrecenti/juscraper/issues/373).
> ⚠️ **TRF4 (sem raspador):** a consulta processual unificada exige um CAPTCHA (Cloudflare Turnstile) que pede o clique de uma pessoa, e a do eproc está desativada; `jus.scraper("trf4")` levanta um erro com a explicação. Ver [issue #374](https://github.com/jtrecenti/juscraper/issues/374).
> ⚠️ **TJBA (sem `cpopg`):** a consulta pública do PJe de 1º grau exige um captcha de arrastar (Tencent) validado no servidor, e o `cpopg` levanta um erro com a explicação; o `cjsg` funciona. Ver [issue #370](https://github.com/jtrecenti/juscraper/issues/370).
> ⚠️ **TRF3 (`cpopg` bloqueado):** desde 15/11/2026, a consulta pública do PJe de 1º grau responde HTTP 403 com o sensor de bot da Akamai a qualquer cliente, inclusive a um Chrome comum de IP residencial (verificado de novo em 23/12/2026), e o `cpopg` sai com `motivo_falha="bloqueio_anti_bot"`; o `cposg` e o `cjsg` funcionam. Ver [Portais bloqueados](setup.html.md#trf3).
