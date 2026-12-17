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
- **Fica:** o ente público (Fazenda, Ministério Público como parte, Defensoria, União, município, autarquia, INSS), a pessoa jurídica (banco, `Ltda`, `S/A`, cooperativa, associação, sindicato) e o órgão julgador. Também ficam o juiz, o desembargador, o relator, o revisor e o ministro, o servidor e o encarregado do inquérito no exercício do cargo (encarregado do STM): o nome deles na página é ato oficial de agente público, e os testes de relator dependem dele (decisão de 16/12/2026, que vale também para a jurisprudência e para o magistrado citado em precedente). Fica ainda o nome que a fonte já protege (`REDACTED` do JusBR, `[REDIGIDO]` da PDPJ, iniciais).
- **Texto livre que cita terceiros:** quando o teste não lê o conteúdo, o texto sai inteiro. A decisão e a observação dos processos do STM viram `[texto omitido no sample: cita pessoas]`, e fica só o fundamento legal curto do fim. O `texto` das comunicações do Comunica CNJ vira o mesmo aviso, e o corpo das movimentações das páginas de partes do eSAJ sai. Quando o teste lê o trecho, o nome é trocado (`--parte`/`--representante` no CLI) e conferido como os outros.
- **PDF de processo:** as peças do PJe, a sentença do TJMS e o inteiro teor do STM e do TSE viram um PDF de uma página com o aviso `Documento ficticio`, com o cabeçalho do original (`pdf_ficticio`). O PDF do TSE que vem num envelope multipart é trocado dentro do envelope (`trocar_pdf`). Os testes leem só o cabeçalho, e trocar nome no texto de um PDF não é seguro: o texto pode vir em pedaços, comprimido ou em imagem.

**Como.**

- Todo script de captura grava pelo `dump` de `tests/fixtures/capture/_util.py`, que passa pelo helper. Nenhum script grava sample com `write_bytes`, `write_text` ou `open(..., "w")`.
- O helper reconhece a família do sample pelo caminho (`FAMILIAS`: eSAJ, página e API do PJe, eproc do TRF6, `cposg` do TJMG, processos e movimentações do STM, Comunica CNJ, API do PDPJ (JusBR e PDPJ) e jurisprudência (`cjsg`, `cjpg`, decisões do STF e pesquisa do Falcão)). Os nomes saem dos campos estruturados de cada família (tabela de partes, polos, `participante`, `destinatarios`, a lista de advogados das publicações, `partes`/`representantes` do PDPJ; os extratores do PJe e do eproc usam os parsers de produção) e, em qualquer família, do nome que precede um CPF e do advogado tratado por "Dr." com a OAB logo depois. A troca não distingue maiúsculas nem acentos e pega também a forma em entidade HTML, em `&#N;`, em `\uXXXX`, em mojibake latin-1, depois de `\n` escapado no JSON e com a tag de destaque da busca (`<em>`) ou o `<span>` do Word no meio do nome.
- **Texto livre da jurisprudência** (`nomes_por_rotulo`). O nome é achado pelo papel processual: depois do rótulo com dois-pontos ("APELANTE:", "Advogado do(a) APELADO:", "RECTE.(S) :", "SUCEDIDO:"), inclusive em várias linhas seguidas, depois do verbo na prosa ("ação proposta por", "em face de") e antes dele ("FULANA e BELTRANO ajuizaram"). O que vem depois do rótulo só conta como nome se tiver de 2 a 9 palavras e nenhuma for de texto (`_NAO_E_NOME`, fins como `-DADE` e `-ÇÃO`, com exceções como Nascimento e Conceição): a ementa em maiúsculas depois do rótulo não vira nome. Magistrado citado pelo cargo, lugar ("São Paulo", "Município de Lucena") e os campos de órgão e relator do JSON são neutros. O `preparar` descola o rótulo e a palavra grudados no nome ("absolverJOANA") e zera a OAB sem rótulo ("FULANA - SP123456"). Página de jurisprudência cita muitas pessoas, e a família marca `muitas_pessoas`: prenome ou sobrenome frequente sozinho (`NOMES_FREQUENTES`) não conta como sobra.
- **API do PDPJ** (`preparar_pdpj`). Além dos nomes, os campos pessoais por chave (e-mail, telefone, endereço, CEP, login, filiação) viram `"REDACTED"` ou zeros, e todo CPF ou CNPJ sai: o `numero` ao lado de `tipo` CPF/CNPJ e qualquer valor com dígito verificador válido, em texto ou inteiro (o PDPJ manda o CPF como número e perde o zero à esquerda).
- Sample sem família tem de estar em `SEM_PESSOAS` (`tests/test_samples_pseudonimizados.py`), com o motivo: DataJud, catálogos, pautas e sessões não trazem partes.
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

1. **Samples pseudonimizados.** Todo sample das famílias, consulta processual e jurisprudência, passa de novo pelo helper sem mudar e sem nome real. Confere: `test_sample_das_familias_esta_pseudonimizado`, com a prova `test_nome_real_de_volta_reprova`, em que um nome real no lugar de um fictício reprova em cada família.
2. **Família sem buraco.** O padrão de caminho de cada família casa com algum sample, e todo sample tem família ou motivo em `SEM_PESSOAS`. Confere: `test_cada_familia_cobre_samples`, `test_todo_sample_tem_familia_ou_motivo` e `test_cada_padrao_sem_pessoas_casa_com_samples`.
3. **Gravação só pelo `dump`.** Confere: `test_scripts_de_captura_gravam_pelo_dump`.
4. **Sem CPF completo.** Nenhum sample traz CPF completo. Confere: `test_nenhum_sample_traz_cpf_completo`.
5. **PDF de processo fictício.** Confere: `test_pdf_de_processo_e_o_ficticio`.


**Limites conhecidos.**

- **Nome sem rótulo em texto livre.** A conferência de sobras só vê palavras de nomes que algum extrator achou. Um nome citado em texto livre, sem papel processual, sem CPF ou OAB ao lado e sem aparecer na tabela de partes, só sai pelo corte ou pela troca manual. Na jurisprudência, isso pega a testemunha, o policial e o parente citados pelo nome no relatório ou na sentença ("a genitora Fulana", "Fulana e Beltrano passaram a ocupar"). Na gravação de 16/12/2026, os casos que a conferência de sobras mostrou (o mesmo nome citado só pelo prenome ou sem rótulo) foram trocados com `--parte`; um nome que nenhum extrator acha e não divide palavra com outro nome trocado não aparece na conferência. As movimentações do STM não têm campo de nome; o defensor dativo de `tests/stm/samples/movimentacoes/controles_c1.html` sai pelo extrator do "Dr. ..., OAB".
- **Nome frequente sozinho na jurisprudência.** Com `muitas_pessoas`, o prenome ou sobrenome de `NOMES_FREQUENTES` que sobra sozinho ("Sra. Silva") não reprova: numa página com dezenas de processos, ele quase sempre é de outra pessoa (o relator, o autor citado).
- **Empresa com nome de pessoa.** A firma que não tem marca de pessoa jurídica (`Ltda`, `S/A`, `Comércio`...) e vem depois de um papel processual é trocada como pessoa; a que tem marca fica, mesmo quando leva o sobrenome do sócio ("FULANO & BELTRANO LTDA").
- **Procurador de ente.** O procurador é trocado como representante, sem distinguir se representa parte privada ou ente público.
- **Palavras comuns.** Sobrenome igual a uma palavra de `PALAVRAS_COMUNS` (Rocha, Prado, Dias) passa pela conferência quando aparece sozinho.
- **Agente público.** Juiz, relator, revisor e encarregado do STM aparecem com o nome verdadeiro, por decisão (ver **O que se troca e o que fica**).
- **Sem regravação ao vivo.** Em 16/12/2026, os samples existentes foram pseudonimizados offline com o mesmo helper, os de jurisprudência inclusive. A próxima captura de cada um já passa pelo `dump`.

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
- **`unittest.mock`** — continua disponivel; helpers existentes (`tests/tjsp/test_utils.py`) seguem funcionando ate migrarem oportunisticamente.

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
