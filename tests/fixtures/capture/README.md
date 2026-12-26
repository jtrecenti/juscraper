# Scripts de captura de samples

Scripts manuais que rodam contra os tribunais reais e salvam HTMLs/JSONs crus em
`tests/<tribunal>/samples/<endpoint>/`. Os samples alimentam os testes de
contrato offline (`test_*_contract.py`) via `responses` + `load_sample` ou
`load_sample_bytes`.

Estes scripts **não são rodados pelo pytest**. São ferramentas de manutenção.

Todo script grava pelo `dump` de `_util.py`, que troca os nomes de pessoas
físicas por fictícios e zera CPF e OAB antes de gravar (`_pseudonimizar.py`).
Se sobrar palavra de um nome trocado, nada é gravado. A regra e o que fazer
quando a captura recusa um sample estão no docstring de `_pseudonimizar.py`.
As opções do CLI do `_pseudonimizar`
(`--ignorar`, `--parte`, `--representante`) entram na captura pelo
`lote_pseudonimizado` ou pela `gravacao_conjunta` de fora, que passam aos
lotes de dentro, e, no acórdão do eSAJ, pelo `CasoDeAcordao` de cada caso.
O nome que o extrator não acha entra no script pelo hash (`partes_hash=`,
`representantes_hash=`), e nunca escrito: o script é commitado. O hash sai de
`python -m tests.fixtures.capture._pseudonimizar --hash "NOME"`.

## Samples grandes ficam com gzip

O sample a partir de 16 KB fica no repositório como `<nome>.gz`. O `dump` grava
o arquivo comum; depois da captura, rode

```bash
python -m tests._samples
```

que comprime os grandes e apaga o `.gz` da captura anterior. Sem isso, o sample
regravado fica ao lado do antigo, e `tests/test_samples_comprimidos.py` reprova.
Os testes leem pelo nome sem `.gz`, por `load_sample`, `load_sample_bytes` ou
`tests/_samples.py`. Para ver um sample, `gzip -dc <arquivo>.gz`; para editá-lo
ou passá-lo ao CLI do `_pseudonimizar`, `python -m tests._samples --abrir
<arquivo>` e, no fim, o comando acima. Para o `git diff` mostrar o texto de
dentro, rode uma vez `git config diff.gzip.textconv "gzip -dc"`.

## Páginas de recusa e de erro

A captura que grava uma página de recusa ou de erro conferindo um marcador no
corpo (um texto, uma chave do JSON) exige também o status HTTP que o portal
devolve para ela, conferido ao vivo, com a data na docstring ou num
comentário. É 200 na maioria das páginas (`capture_getarquivo_nao_pdf` em
`_util.py`); quando é outro, a captura exige o observado (500 no
`erro_api.json` de `comunica_cnj.py`, 401 no `chave_invalidada_401.json` de
`datajud.py`). Sem o status ou sem o marcador, a captura levanta e nada é
gravado; se vier a outra resposta aceitável (o PDF, a pasta, o resultado da
busca), avisa e o sample gravado fica como está. O teste da captura cobre os
quatro casos: grava a página, não grava a outra resposta aceitável e para sem
gravar sem o marcador ou com status errado, como em
`tests/_esaj/test_capture_getarquivo_nao_pdf.py`.

A captura que confere a página com o parser do raspador (a exceção que ele
levanta, como em `capture_cjpg_sem_campo` ou `tjro.capture_bloqueio`) segue o
que o raspador aceita, e não precisa desta regra.

## Quando rodar

- Ao adicionar um scraper novo (gera a primeira leva de samples).
- Quando um teste de contrato falha porque o tribunal mudou o layout HTML.
- Periodicamente, em revisão de rotina, para garantir que os samples ainda
  refletem a realidade.

## Como rodar

Da raiz do repositório, com o ambiente dev instalado:

```bash
python -m tests.fixtures.capture.tjac
python -m tests.fixtures.capture.tjal
python -m tests.fixtures.capture.tjam
python -m tests.fixtures.capture.tjce
python -m tests.fixtures.capture.tjms
python -m tests.fixtures.capture.tjdft
python -m tests.fixtures.capture.tjba
python -m tests.fixtures.capture.tjmt
python -m tests.fixtures.capture.tjes
python -m tests.fixtures.capture.tjrs
python -m tests.fixtures.capture.datajud
python -m tests.fixtures.capture.tse
python -m tests.fixtures.capture.stm
```

Cada script eSAJ:

1. Faz 4 consultas contra o eSAJ do tribunal (typical com paginação, um
   resultado, zero resultados e decisões monocráticas em uma página).
2. Grava os HTMLs em `tests/<tribunal>/samples/cjsg/`.
3. Imprime no stdout quais arquivos escreveu.

## Dependências

- Somente `requests` (já nas deps do projeto).
- Nada de captcha, browser ou auth — os eSAJ do TJAC/TJAL/TJAM/TJCE/TJMS
  aceitam submissões anônimas.

## Convenção de nomes

Para cjsg, os arquivos gerados são:

| Arquivo | Conteúdo |
|---|---|
| `cjsg/post_initial.html` | resposta crua do POST `resultadoCompleta.do` (descartada pelo parser; serve só para o teste mockar o par POST+GET) |
| `cjsg/results_normal_page_01.html` | GET `trocaDePagina.do?pagina=1` para uma busca com múltiplas páginas |
| `cjsg/results_normal_page_02.html` | idem página 2 |
| `cjsg/single_page.html` | GET `?pagina=1` para busca cujos resultados cabem em 1 página (`n_pags == 1`) |
| `cjsg/no_results.html` | GET `?pagina=1` para busca sem resultados |
| `cjsg/monocratica_single_page.html` | GET `?tipoDeDecisao=D&pagina=1` para busca de decisões monocráticas com 1 a 20 resultados (`monocratica_query` de `capture_cjsg_samples`) |

Ao mudar a convenção, atualizar este README e os contratos em conjunto.

## Re-captura após falha de teste

1. Reproduza a falha e identifique qual sample quebrou (via `pytest -x -s`).
2. Rode o script do tribunal afetado e `python -m tests._samples` (ver "Samples
   grandes ficam com gzip", inclusive para o `git diff` mostrar o texto).
3. Revise o `git diff` dos samples para confirmar que a mudança é um upgrade
   de layout legítimo, não ruído.
4. Ajuste o parser ou o teste conforme necessário e commite sample + fix
   juntos.

## Familia 1B (APIs JSON/GraphQL)

Os scripts `tjdft.py`, `tjba.py`, `tjmt.py`, `tjes.py` e `tjrs.py`
capturam samples JSON para os contratos da familia 1B. A mesma convencao de
cenarios vale para os endpoints JSON:

| Arquivo | Conteudo |
|---|---|
| `cjsg/results_normal_page_01.json` | primeira pagina de uma busca typical |
| `cjsg/results_normal_page_02.json` | segunda pagina da mesma busca |
| `cjsg/single_page.json` | busca que cabe em uma pagina |
| `cjsg/no_results.json` | busca sem resultados |

Excecoes: TJMT tambem salva `cjsg/config.json` porque o scraper consulta
`config.json` antes da API; TJES tambem salva samples em `cjpg/` porque expoe
`cjpg` alem de `cjsg`.

## TJMG cposg

`python -m tests.fixtures.capture.tjmg_cposg [--dest <dir>]` recaptura os
samples `cposg/resultado_*.html` e `cposg/partes_*.html`; as particularidades
(LF, campos voláteis, processos que evoluem) estão no docstring do script.

## TJPE cpopg

`python -m tests.fixtures.capture.tjpe_cpopg [cpopg] [vinculos]` recaptura os samples da
consulta pública do PJe de 1º grau. Precisa do extra `navegador` (`uv sync --extra
dev --extra navegador` e `uv run playwright install chromium`): quando o AWS WAF
desafia, o raspador obtém o cookie pelo Playwright e repete a requisição.
Às vezes o WAF não desafia nem o cliente de linha de comando e responde o
formulário com HTTP 200: o script avisa (`logger.warning`), mantém o
`waf_challenge.html` já gravado e grava os demais samples. Outro status (403,
5xx) ou uma página que não é desafio nem formulário interrompe a captura.

| Arquivo | Conteúdo |
|---|---|
| `cpopg/form_initial.html` | formulário da consulta, de onde saem os IDs JSF (`j_idNNN`) |
| `cpopg/search_one_result.html` | busca pelo `FOUND_CNJ` do script, com o token `ca` do detalhe |
| `cpopg/detail_normal.html` | detalhe do `FOUND_CNJ`: movimentações e documentos numa página só, com 2 ou mais documentos |
| `cpopg/search_no_results.html` | busca pelo `MISSING_CNJ`, sem token `ca` |
| `cpopg/detail_paginated.html` | detalhe do `PAGINATED_CNJ`: 16 movimentações, 15 na página 1 e o paginador do Richfaces; documentos numa página só |
| `cpopg/movs_page_2.html` | a página 2 das movimentações do `PAGINATED_CNJ` (POST do paginador, da mesma consulta), com a linha que falta |
| `cpopg/waf_challenge.html` | página de desafio do AWS WAF (HTTP 202), pedida com `curl/8.7.1` + `Accept: text/html` |
| `cpopg/search_sessao_expirada.html` | a busca do `MISSING_CNJ` numa sessão sem o cookie do formulário: o redirecionamento Ajax para o login, com HTTP 200 |
| `cpopg/movs_page_sessao_expirada.html` | a página 2 das movimentações pedida numa sessão sem o cookie do formulário: o redirecionamento Ajax para o login, com HTTP 200 |
| `cpopg/detail_acesso_negado.html` | o detalhe com um token `ca` que não vem de nenhuma busca: "Acesso negado!", com HTTP 200 |
| `cpopg/peca_sessao_expirada.html` | o formulário de busca, aonde a peça pedida numa sessão sem o cookie do formulário chega depois de passar pelo `login.seam` |
| `cpopg/peca.html` | a primeira peça do `PAGINATED_CNJ` no visualizador (`documentoSemLoginHTML.seam`), com o link "Gerar PDF" (`idProcDocBin`) que o raspador confere |
| `cpopg/peca_erro.html` | a página de erro do PJe (`error.seam`), aonde vai a peça pedida com um `ca` válido e um `idProcessoDoc` que não existe |
| `cpopg/detail_derivado.html` | detalhe do `DERIVADO_CNJ`, com o `PRINCIPAL_CNJ` em "Processo referência" |
| `cpopg/search_derivados.html` | busca pelo `PRINCIPAL_CNJ` no campo "Processo referência" |

O `jsessionid`, o nó do servidor, os tokens dos links das peças e as chaves do
desafio mudam a cada captura; as buscas vêm idênticas. Os contratos leem esses
valores do próprio sample, mas os IDs JSF do formulário (`j_id245`, `j_id163`)
ficam escritos no contrato: confira-os a cada recaptura, como o campo do
slider das movimentações de `detail_paginated.html` (`j_id147:j_id562:j_id563`).
Se o `FOUND_CNJ` passar de uma página de movimentações ou de documentos, ou o
`PAGINATED_CNJ` deixar de ter exatamente uma página extra de movimentações, o
script para e pede outro CNJ; nada é gravado antes de todas as respostas
serem conferidas.

## Agregadores

### JusBR (PDPJ-CNJ)

`tests/fixtures/capture/jusbr.py` exercita `cpopg` (lista + detalhes) e
documentos (`hrefTexto` + `hrefBinario`) contra a API PDPJ. Diferente dos
scrapers eSAJ, exige autenticacao real:

```bash
JUSBR_JWT=<token> JUSBR_CNJ_1=<cnj-real> JUSBR_CNJ_2=<outro-cnj-real> \
  python -m tests.fixtures.capture.jusbr
```

| Env var | Obrigatoria? | Descricao |
|---|---|---|
| `JUSBR_JWT` | sim | JWT valido obtido do devtools do navegador logado em `portaldeservicos.pdpj.jus.br`. |
| `JUSBR_CNJ_1` | sim | CNJ real (com ou sem mascara) que retorne 1+ processo. Sera substituido por `00000000000000000000` no sample. |
| `JUSBR_CNJ_2` | sim | Segundo CNJ real para o cenario `list[str]`. Substituido por `11111111111111111111`. |

Saida em `tests/jusbr/samples/`:

| Arquivo | Conteudo |
|---|---|
| `cpopg/typical_single.json` | resposta do `GET /api/v2/processos/?numeroProcesso=...` (1 item). |
| `cpopg/typical_single_details.json` | resposta do `GET /api/v2/processos/{numeroOficial}`. |
| `cpopg/list_two_first*.json` + `list_two_second*.json` | par de capturas para o cenario `list[str]`. |
| `documents/text_typical.txt` | texto de um documento (UTF-8, PII redatada e truncado). |
| `documents/binary_typical.bin` | HTML do documento, redatado e truncado (~8 KB). |

> **Sem sample de "nenhum resultado".** A API V2 do PDPJ responde `HTTP 404`
> (com JSON de erro) para CNJ inexistente, nunca `HTTP 200` com
> `content: []`. Os testes cobrem esse caminho com `status=404`, sem sample.
ado e inofensivo.

**Saneamento pos-captura.** O script so troca os CNJs reais por neutros
(`00...0`, `11...1`) e trunca os campos textuais longos (`ementa`, `decisao`,
...) em 80 caracteres. Os dados pessoais saem no `dump`, pela familia
"PDPJ (API)" do helper `_pseudonimizar.py`:

- nome de parte, representante e signatario vira `Parte Ficticia N` /
  `Advogado Ficticio N`, inclusive no texto do documento;
- campos pessoais por chave (`email`, `telefone`, `endereco`, `cep`, `login`,
  `cpf`, `nomeMae`, ...) viram `"REDACTED"` (numero, so zeros);
- CPF/CNPJ por valor: o `numero` ao lado de `tipo` CPF/CNPJ e qualquer valor
  com digito verificador valido sao zerados em qualquer campo (o PDPJ manda o
  CPF tambem como inteiro, sem o zero a esquerda);
- e-mail e OAB sem rotulo no texto sao redigidos.

Um documento cujo binario seja PDF/opaco (nao-sanitizavel como texto) faz o
script pular `documents/` com aviso, para nao vazar dado pessoal.

### PDPJ e JusBR: respostas de ausência

`tests/fixtures/capture/pdpj_ausencia.py` não grava sample: mede como os dois
raspadores são respondidos ao pedir documento ou processo que não existe e id
malformado, e imprime uma tabela Markdown sem token, CNJ nem id reais. Sem
token válido em cache, abre o login do gov.br no Chrome.

```bash
uv run --extra dev --extra navegador python -m tests.fixtures.capture.pdpj_ausencia
```

### DataJud (CNJ)

`tests/fixtures/capture/datajud.py` captura samples para o contrato de
`DatajudScraper.listar_processos`. O DataJud expoe o indice Elasticsearch
da CNJ via API publica (`api-publica.datajud.cnj.jus.br`). A
`DEFAULT_API_KEY` publicada na documentacao oficial fica embutida em
`aggregators/datajud/client.py` e o script reusa via import. Quando o CNJ
a recusa (HTTP 401), `JUSCRAPER_DATAJUD_API_KEY` passa a chave vigente,
publicada em https://datajud-wiki.cnj.jus.br/api-publica/acesso.

Diferencas vs. familia 1B:

- Auth: header `Authorization: APIKey <key>`.
- POST com body JSON (Elasticsearch DSL).
- Paginacao por **cursor** `search_after` (nao offset). A 2a pagina depende
  do `sort` do ultimo hit da 1a, exigindo `OrderedRegistry` no contrato.

Saida em `tests/datajud/samples/listar_processos/`:

| Arquivo | Conteudo |
|---|---|
| `results_normal_page_01.json` | `tribunal=TJSP` + `tamanho_pagina=10`: exatamente 10 hits, cada um com campo `sort`. |
| `results_normal_page_02.json` | mesma busca + `search_after` do hit final da p1. |
| `single_page.json` | `numero_processo=<CNJ_TJSP>` + `tamanho_pagina=1000`: 1 hit (`< tamanho_pagina` forca break). |
| `no_results.json` | `numero_processo="00000000000000000000"` (estruturalmente valido, inexistente): `hits.hits == []`. |
| `chave_invalidada_401.json` | corpo do HTTP 401 com a `CHAVE_INVALIDADA` (chave publica que o CNJ invalidou em dezembro de 2026). Gravado primeiro, porque nao depende de chave valida. |
| `single_page_com_movs.json` | o processo do `single_page.json` com `mostrar_movs=True`: `_source.movimentos` real, cortado nas 3 primeiras (`MOVS_NO_SAMPLE`). `python -m tests.fixtures.capture.datajud com_movs` captura so este cenario, lendo o CNJ do `single_page.json` gravado. |

Saneamento pos-captura: remove `highlight` (defesa) e corta os arrays de
`movimentos`/`movimentacoes` no `_source`. Nos cenarios com
`mostrar_movs=False` o corte zera os arrays (rede de seguranca: o payload ja
os exclui no servidor); no `single_page_com_movs.json` guarda as
`MOVS_NO_SAMPLE` primeiras.

O body Elasticsearch e construido por
`build_listar_processos_payload` em `aggregators/datajud/download.py` —
a mesma funcao usada pelo client em producao. O capture e os contratos
em `tests/datajud/test_listar_processos_*_contract.py` importam dessa
funcao (capture e producao falham juntos quando o body real do
scraper muda).
