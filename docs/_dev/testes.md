# Testes

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

## Estrutura e samples

- Organizar testes em `tests/<tribunal>/`, com `__init__.py` para manter os módulos de tribunais distintos como pacotes.
- Guardar respostas reais em `tests/<tribunal>/samples/<endpoint>/<cenario>.<ext>`. Toda mudança no parser exige sample e teste do formato afetado; o procedimento de captura está em `novo-raspador.md`.
- Formato que o parser trata e que aparece em mais de um tribunal de uma família precisa de sample de cada um deles. Antes de capturar, procurar nos samples existentes pelos marcadores do formato, que variam entre tribunais (no eSAJ, o texto sem formatação traz `N/A` no TJSP e `Ementa: N/A` no TJAM). O que faltar, gravar pelo script de `tests/fixtures/capture/<sigla>.py`, com o cenário no script, em vez de deixar a resposta só na sondagem.
- Testes importam o pacote instalado (`uv sync --extra dev` faz a instalação editável), sem alterar `sys.path`.
- Carregar samples com `tests/_helpers.py::load_sample`; usar `load_sample_bytes` quando o parser deve tratar o encoding, como no eSAJ em latin-1.
- Servidor de socket local em teste (resposta cortada, conexão fechada ou resetada, keep-alive) usa `tests/_helpers.py::servidor_local`, com um atendimento por conexão, que tem prazo no `accept` e em cada leitura e fecha o socket ao sair (com `tls=`, um `ssl.SSLContext`, o servidor fala HTTPS, como o de HTTP/2 de `tests/test_extras_reais.py`); `socket.create_server` ou laço de `.accept()` fora dele reprova em `tests/test_servidor_local.py`.
- Contratos verificam colunas obrigatórias do DataFrame por subset e o payload enviado por matchers. Marcar testes que acessam rede com `integration`; registrar novos markers em `pyproject.toml`, pois `--strict-markers` está ativo.
- Gate de AST (teste que lê `src/juscraper` pela árvore) usa os helpers de `tests/_ast_do_pacote.py`: as árvores vêm de `arvores_do_pacote()`, e os nós de um módulo, de `nos_da_arvore(arvore)` ou, com o escopo, de `nos_com_escopo(arvore)`, que caminham cada árvore uma vez por processo. `ast.walk` fica para subárvore (o corpo de um `except`, uma função). O nome solto ou de atributo (`OSError`, `download.ErroDeGravacaoError`) se lê por `nome_de`, `nomes_em` (os da subárvore) ou `nome_chamado` (o da função chamada), sem cópia local. Em 05/12/2026, os gates que caminhavam o pacote (~155 mil nós) de novo somavam 3,5 s; com o cache, 1,4 s.

`uv run pytest` exclui integração por padrão. Para executar todas as camadas, inclusive rede, usar `uv run pytest -m ""`.

Para achar processo do PJe que sirva de sample, tentar o DataJud uma vez só. Se ele recusar, gerar CNJs vizinhos de um processo conhecido (mesma vara e ano, dígito verificador `98 - int(f"{seq:07d}{ano}{j}{tr}{orig}00") % 97`) e consultar direto no PJe com o `_fetch_one` do raspador (`TJPEConsultaPublicaScraper`, por exemplo), em 3 ou 4 threads com uma sessão cada, parando no primeiro que atende. Em série, cada processo leva cerca de 5 s; em 26/11/2026, 250 processos levaram cerca de 5 minutos em paralelo.

## Dados pessoais nos samples

Os samples são respostas reais e ficam num repositório público. Por isso não guardam nome de pessoa física nem CPF ou número de OAB completo. O parser não precisa do nome verdadeiro para ser exercitado, e manter o nome seria publicar dado pessoal sem finalidade (LGPD). Decisão de 16/12/2026: todo sample é pseudonimizado, e a captura grava só pelo helper `tests/fixtures/capture/_pseudonimizar.py`.

**O que se troca e o que fica.**

- **Troca:** o nome de pessoa física em qualquer papel processual, em qualquer campo do sample: parte, interessado, vítima, testemunha, advogado, defensor dativo, procurador de parte privada. A parte vira `Parte Ficticia N`, e o representante, `Advogado Ficticio N`, com `N` pela ordem em que o nome aparece no lote. A firma individual (`ME`, `EPP`, `EIRELI`) também é trocada, porque leva o nome do dono. O membro do Ministério Público que aparece como representante de parte, como no STM, é trocado como os outros representantes. `SA` só marca empresa com ponto ou barra (`S.A.`, `S/A`): "de Sa" é sobrenome.
- **Zera:** os dígitos de CPF e de número de OAB, mantendo o formato (`000.000.000-00`, `OAB 000000/SP`, `"numero_oab": "00000"`). Ficam a máscara de formulário (`999.999.999-99`) e a OAB com uma só casa diferente de zero (`000001`), que já é fictícia.
- **Fica:** o ente público (Fazenda, Ministério Público como parte, Defensoria, União, município, autarquia, INSS), a pessoa jurídica (banco, `Ltda`, `S/A`, cooperativa, associação, sindicato) e o órgão julgador. Também ficam o magistrado, o servidor e o encarregado do inquérito no exercício do cargo (juiz, relator, revisor, encarregado do STM): o nome deles na página é ato oficial de agente público, e os testes de relator dependem dele. Fica ainda o nome que a fonte já protege (`REDACTED` do JusBR, `[REDIGIDO]` da PDPJ, iniciais).
- **Texto livre que cita terceiros:** quando o teste não lê o conteúdo, o texto sai inteiro. A decisão e a observação dos processos do STM viram `[texto omitido no sample: cita pessoas]`, e fica só o fundamento legal curto do fim. O `texto` das comunicações do Comunica CNJ vira o mesmo aviso, e o corpo das movimentações das páginas de partes do eSAJ sai. Quando o teste lê o trecho, o nome é trocado (`--parte`/`--representante` no CLI) e conferido como os outros.
- **PDF de processo:** as peças do PJe e a sentença do TJMS viram um PDF de uma página com o aviso `Documento ficticio`, com o cabeçalho do original (`pdf_ficticio`). Os testes leem só o cabeçalho, e trocar nome no texto de um PDF não é seguro: o texto pode vir em pedaços, comprimido ou em imagem.

**Como.**

- Todo script de captura grava pelo `dump` de `tests/fixtures/capture/_util.py`, que passa pelo helper. Nenhum script grava sample com `write_bytes`, `write_text` ou `open(..., "w")`.
- O helper reconhece a família do sample pelo caminho (`FAMILIAS`: eSAJ, página e API do PJe, eproc do TRF6, `cposg` do TJMG, processos e movimentações do STM e Comunica CNJ). Os nomes saem dos campos estruturados de cada família (tabela de partes, polos, `participante`, `destinatarios`, a lista de advogados das publicações) e, em qualquer família, do nome que precede um CPF e do advogado tratado por "Dr." com a OAB logo depois. A troca não distingue maiúsculas nem acentos e pega também a forma em entidade HTML, em `&#N;`, em `\uXXXX` e em mojibake latin-1. Sample fora das famílias é gravado como veio (ver **Pendente**).
- Os arquivos de um mesmo processo vão juntos em `with lote_pseudonimizado():`, ou em `dump_por_processo` quando o script grava vários processos de uma vez. Muitas vezes só um deles traz a tabela de partes (a lista da busca, a página de movimentações e a peça não trazem), e os nomes dela valem para todos. Fora do bloco, cada arquivo é um lote sozinho, o que só basta para o arquivo que traz a própria tabela de partes. Processos diferentes vão em lotes diferentes, senão o sobrenome de um vira sobra no outro. `gravacao_conjunta()` junta vários processos já pseudonimizados, cada um no seu lote, e grava tudo ou nada.
- No sample já pseudonimizado, a numeração dos nomes novos continua depois do maior `Parte Ficticia N`/`Advogado Ficticio N` do lote.
- Sample já gravado: `uv run python -m tests.fixtures.capture._pseudonimizar <arquivos do processo> [--ignorar PALAVRA] [--parte NOME] [--representante NOME]`. Só regrava o que mudou.
- Família nova: uma `Familia` em `FAMILIAS` com o padrão de caminho, o extrator dos nomes, o texto neutro (onde palavra de nome não conta como sobra, como o foro e a vara) e o `preparar`, que corta o texto livre. A guarda já parametriza pela família.
- Teste que confere nome confere o fictício do sample. Nome real não entra embutido em teste nem em fixture inline: use os fictícios ou um nome claramente inventado.

**Conferência de sobras (obrigatória).** Depois da troca, nenhuma palavra de quatro letras ou mais dos nomes trocados pode restar no lote. O caso típico é o sobrenome citado sozinho numa certidão. Os trechos neutros da família (o foro e a vara com a cidade da comarca, os scripts, o órgão do JSON) e os nomes que ficam (o ente, a empresa) saem antes da busca, inteiros: a cidade "Rio Preto" passa no foro e conta como sobra na certidão. As palavras de `PALAVRAS_COMUNS` (`dias`, `campos`, `rocha` etc.) não contam em ponto nenhum. Se sobrar, o helper levanta `RuntimeError` com as palavras, e nada é gravado. A saída depende do trecho:

- a palavra é o nome de alguém que o extrator não acha: troque-o com `--parte`/`--representante`;
- o texto livre não precisa estar no sample: corte-o no `preparar` da família;
- a palavra está em outro sentido, como a comarca de mesmo nome ou o sobrenome do juiz: use `--ignorar`.

Por fim, o helper confere que o extrator não acha mais nenhum nome real no resultado (`nomes_reais`).

**Estado-alvo e definição de pronto.** Cada item tem o teste que o confere, todos em `tests/test_samples_pseudonimizados.py`:

1. **Consulta processual pseudonimizada.** Todo sample das famílias passa de novo pelo helper sem mudar e sem nome real. Confere: `test_sample_de_consulta_processual_esta_pseudonimizado`, com a prova `test_nome_real_de_volta_reprova`, em que um nome real no campo da parte reprova em cada família.
2. **Família sem buraco.** O padrão de caminho de cada família casa com algum sample. Confere: `test_cada_familia_cobre_samples`.
3. **Gravação só pelo `dump`.** Confere: `test_scripts_de_captura_gravam_pelo_dump`.
4. **Sem CPF completo.** Nenhum sample traz CPF completo, fora os de `CPF_EM_JURISPRUDENCIA`, lista que só encolhe. Confere: `test_nenhum_sample_traz_cpf_completo`.
5. **PDF de processo fictício.** Confere: `test_pdf_de_processo_e_o_ficticio`.

**Pendente.** A jurisprudência ainda não passa pelo helper: ementas e inteiro teor de `cjsg` e `cjpg`, e os PDFs do TSE. Ela segue a mesma regra, com os nomes achados por rótulo ou campo estruturado e a mesma conferência de sobras, no PR seguinte ao desta seção.

**Limites conhecidos.**

- **Nome sem rótulo em texto livre.** A conferência de sobras só vê palavras de nomes que algum extrator achou. Um nome citado em texto livre, sem rótulo, sem CPF ou OAB ao lado e sem aparecer na tabela de partes, só sai pelo corte ou pela troca manual. As movimentações do STM não têm campo de nome; o defensor dativo de `tests/stm/samples/movimentacoes/controles_c1.html` sai pelo extrator do "Dr. ..., OAB".
- **Palavras comuns.** Sobrenome igual a uma palavra de `PALAVRAS_COMUNS` (Rocha, Prado, Dias) passa pela conferência quando aparece sozinho.
- **Agente público.** Juiz, relator, revisor e encarregado do STM aparecem com o nome verdadeiro, por decisão (ver **O que se troca e o que fica**).
- **Sem regravação ao vivo.** Em 16/12/2026, os samples existentes foram pseudonimizados offline com o mesmo helper. A próxima captura de cada um já passa pelo `dump`.

## Estado-alvo dos testes e definição de pronto

Para o teste não voltar a ser copiado, cada coisa mora num lugar só:

1. **Teste de código de família mora na família.** O que testa `src/juscraper/courts/_esaj/`, `_trf/` e as demais famílias (parse, download, ordem da listagem) fica em `tests/_esaj/`, `tests/_trf/` etc., com sample de um tribunal da família carregado pela sigla; não em `tests/<sigla>/`. Em `tests/<sigla>/` ficam o contrato do tribunal e o código que só ele tem (o `cposg` do TJSP). Quem roda a pasta da família roda todo o parser dela. O caminho antigo de reexportação (`juscraper.courts.tjsp.cpopg_parse`) tem um teste só, no diretório do tribunal.
2. **Constante, credencial e registro comuns a mais de um arquivo moram em `tests/<sigla>/_<nome>.py`** (`tests/trf5/_cpopg.py`: CNJs, URLs, `_registrar_ate_o_detalhe`; `tests/tjsc/_cjsg.py`: `add_page`; `tests/jusbr/_raspador.py`: raspador autenticado). Arquivo de teste não importa de outro arquivo de teste (`from tests.x.test_y import ...`), para não ficar preso à ordem de coleta nem quebrar quando o outro muda.
3. **Credencial falsa nasce uma vez.** O token JWT de teste vem de `tests/_helpers.py::jwt_de_teste`; o do PDPJ está em `tests/pdpj/_raspador.py` (`FAKE_TOKEN`) e os demais testes o importam dali.
4. **Helper vai para `tests/_helpers.py` quando serve a mais de um diretório de `tests/`**; se só um tribunal ou família usa, fica no módulo auxiliar dele.
5. **Trocar trecho de sample real usa `tests/_helpers.py::trocar(texto, antes, depois, vezes=1)`.** Ele reprova se `antes` não aparece exatamente `vezes` vezes (`vezes=None`: uma ou mais, e todas são trocadas). Assim o teste de borda não passa sem tocar no sample.
6. **Nenhum bloco de 10 linhas ou mais repetido entre arquivos do mesmo diretório de `tests/`.** Confere: `tests/test_duplicacao_entre_testes.py`, que roda o detector do pylint (o do `symilar`, sem importações e sem docstrings) em cada diretório; custa cerca de 5 s na suíte. Arquivo que não vale extrair entra em `EXCECOES` desse teste, com o motivo; `test_excecoes_ainda_valem` tira da lista a que já não divide bloco. Para ver os blocos de 4 a 9 linhas: `uvx --from pylint symilar -d 4 --ignore-imports --ignore-docstrings tests/<dir>/*.py`.

**Limites conhecidos.**

- O gate só vê repetição dentro do mesmo diretório e a partir de 10 linhas. Sobram blocos de 4 a 9 linhas (cabeçalhos de `responses.add`, `pytestmark`, montagem de raspador), onde o helper custaria mais linhas que a cópia.
- `tests/tjsp/test_cjpg*.py` e `tests/tjba/` ficaram de fora do fechamento por terem PR e sessão abertos (#1095, #1116); a matriz `tests/_pontos_de_falha_*.py` só trocou o import do token e dos processos do PDPJ.
- Teste que importa de outro arquivo de teste ainda existe (`tests/falcao/`, `tests/tjpe/`, `tests/tjmt/`, `tests/tjsp/test_cpopg_*`); a regra 2 vale para os novos e para o que se mexer.

## Pirâmide de testes

| Camada | Sufixo do arquivo | Marker | Quando construir |
|---|---|---|---|
| **Contrato** — API publica via `responses` + samples | `test_*_contract.py` | nenhum | Antes da refatoracao #84 |
| **Granular** — funcao pura testada direto | `test_*_granular.py` | nenhum | Apos cada fase da #84 |
| **Cassete** — fluxo multi-step com `pytest-recording` | `test_*_cassette.py` | `vcr` | Caso a caso (TJPE, TJRR, JusBR) |
| **Integracao** — scraper contra tribunal real | `test_*_integration.py` | `integration` | Todo endpoint público (ver `integracao.md` > **Estado-alvo da integração e definição de pronto**) |

## Ferramentas

- **`responses`** (getsentry) — padrao para mockar `requests.Session` em testes de contrato. Usar `@responses.activate` ou context manager. Validar payload enviado com matchers (`urlencoded_params_matcher`, `json_params_matcher`).
- **`pytest-mock`** — para mockar `time.sleep`, file I/O, `datetime` etc. via fixture `mocker`. Em testes novos, prefira `mocker.patch(...)` em vez de `from unittest.mock import patch`.
- **`pytest-recording`** (vcr.py): para fluxos com estado (ViewState, JWT, sessão crypto). Adotar caso a caso e medir o peso agregado antes de generalizar; limite indicativo de 20 MB de cassetes no repositório.
- **`unittest.mock`** — continua disponivel para o que o `responses` e o `mocker` não cobrem.

## Convergência com a refatoração #84

Antes de refatorar um tribunal pela #84, ele precisa ter contratos passando. A camada de contrato valida só a API pública e sobrevive à mudança estrutural; serve como rede de segurança da refatoração. Granulares vêm depois, na estrutura já refatorada. **TJSP refatora por último** (mais usado, mais complexo).

## Rodar os testes localmente

- Em worktree nova, `uv sync --extra dev` antes de qualquer `uv run`. Começar por `uv run pre-commit` cria um ambiente sem o extra, e o `uv run pytest` seguinte falha com "Failed to spawn: pytest".
- Com mais de um diretório de `tests/`, passar `-n 4`: o `pytest-xdist` está no extra `dev`, mas o `addopts` não liga o paralelismo. Não acrescentar `-q`: o `addopts` já o tem, e `-qq` esconde a linha final "N passed".
- O teste de um módulo de `src/juscraper/utils/` fica em `tests/utils/`, que `tests/utils` roda: o `__all__` de `utils/params.py` é conferido em `tests/utils/test_params_normalizacao.py`. Mudança em `utils/` ou em docstring ainda inclui dois arquivos da raiz de `tests/`, que varrem o pacote inteiro e ficam fora de `tests/utils tests/core tests/<sigla>`: `tests/test_filtros_so_nomeados.py` (rejeição de filtros passados por posição) e `tests/test_docstring_griffe.py` (as seções da docstring contra a anotação de retorno). No PR #896, um alias novo passou em 3.938 testes locais e reprovou no CI no `__all__` e no griffe; no #950, o `__all__`, então na raiz, custou outra rodada de CI. A alternativa é a suíte inteira com `-n 4`, cerca de 2 minutos.
- Fixture com escopo maior que `function` num mixin de teste vai como `@pytest.fixture(scope="class")` sobre `@classmethod`, lendo os atributos por `cls`, como em `tests/_cjsg_integracao.py`. Como método de instância, o pytest 9 emite `PytestRemovedIn10Warning`, que o `filterwarnings = ["error"]` transforma em ERROR no setup de todos os testes da classe. Só aparece com `-m integration`, porque os testes offline não usam a fixture: rodar um arquivo `-m integration` antes da rodada completa.
- Toda mudança em `src/`: rodar os diretórios afetados junto com `tests/test_*.py`, os gates da raiz (cerca de 1m50s com `-n 4`), em vez da suíte inteira. Os gates de AST e de varredura do pacote ficam só na raiz e reprovam mudanças pequenas, não só as que movem módulo, renomeiam função ou dão endpoint novo a um tribunal. No #1038, a suíte inteira levou 7,5 min com a máquina carregada, e as 5 falhas que ela achou (imports entre raspadores, leitura de célula, retomada, tabela de cobertura) estavam todas nos gates da raiz; no #1079, uma mudança de poucas linhas em `core/tls_navegador.py` reprovou só no CI, em `test_status_do_http_error_so_por_e_status` (`tests/test_falhas_fonte_unica.py`).
- `test_filtro_lua_converte_como_o_espelho`, em `tests/test_docs_papeis_sphinx.py`, roda o filtro `docs/sphinx_roles.lua` no `quarto pandoc` e pula sem `quarto` no `PATH`. Todas as amostras passam numa chamada só, pelo `tests/sphinx_roles_por_amostra.lua`, que lê cada uma como documento próprio, porque o filtro qualifica `:meth:` pelo primeiro cabeçalho da página. As pernas da suíte offline não instalam o Quarto e pulam esse teste e os dois de diagnóstico do `quarto pandoc`. Quem os roda no CI é a perna `pytest (filtro Lua no Quarto)` do workflow `Testes`, com o Quarto na versão do `docs.yml`, que publica o site, e com `JUSCRAPER_EXIGE_QUARTO=1`, que faz a falta do Quarto reprovar em vez de pular. Limite conhecido: no #1038, com a máquina carregada, um dos casos falhou uma vez na suíte inteira com `-n 8` e passou sozinho. A mensagem se perdeu, porque a `CalledProcessError` não traz o stderr. A falha não se repetiu em 400 chamadas simultâneas do `quarto pandoc` com load acima de 100 nem em 6 rodadas de `tests/test_*.py` com `-n 8`. Hoje a chamada tem prazo (`PRAZO_DO_QUARTO`) e, quando falha ou estoura o prazo, o teste reprova com o código de saída, o stderr e o comando. Se voltar a falhar, guardar essa mensagem na issue ou no PR antes de rodar de novo.
- Com várias sessões na mesma máquina, olhar o `uptime` antes da suíte inteira. Com carga alta, rodar localmente só os testes afetados e ler a cobertura no job `pytest (py3.13)` do CI, passo "Rodar a suíte offline com cobertura", que já impõe o mínimo de 94%. O log de um job sai em segundos com `gh api --allow-escape-sequences repos/jtrecenti/juscraper/actions/jobs/<job_id>/logs`; o `<job_id>` é o número no fim da URL do `gh pr checks`.
