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
- O teste de um módulo de `src/juscraper/utils/` fica em `tests/utils/`, que `tests/utils` roda: o `__all__` de `utils/params.py` é conferido em `tests/utils/test_params_normalizacao.py`. Mudança em `utils/` ou em docstring ainda inclui dois arquivos da raiz de `tests/`, que varrem o pacote inteiro e ficam fora de `tests/utils tests/core tests/<sigla>`: `tests/test_deprecacao.py` (os reexports e os aliases deprecados) e `tests/test_docstring_griffe.py` (as seções da docstring contra a anotação de retorno). No PR #896, um alias novo passou em 3.938 testes locais e reprovou no CI no `__all__` e no griffe; no #950, o `__all__`, então na raiz, custou outra rodada de CI. A alternativa é a suíte inteira com `-n 4`, cerca de 2 minutos.
- Fixture com escopo maior que `function` num mixin de teste vai como `@pytest.fixture(scope="class")` sobre `@classmethod`, lendo os atributos por `cls`, como em `tests/_cjsg_integracao.py`. Como método de instância, o pytest 9 emite `PytestRemovedIn10Warning`, que o `filterwarnings = ["error"]` transforma em ERROR no setup de todos os testes da classe. Só aparece com `-m integration`, porque os testes offline não usam a fixture: rodar um arquivo `-m integration` antes da rodada completa.
- Toda mudança em `src/`: rodar os diretórios afetados junto com `tests/test_*.py`, os gates da raiz (cerca de 1m50s com `-n 4`), em vez da suíte inteira. Os gates de AST e de varredura do pacote ficam só na raiz e reprovam mudanças pequenas, não só as que movem módulo, renomeiam função ou dão endpoint novo a um tribunal. No #1038, a suíte inteira levou 7,5 min com a máquina carregada, e as 5 falhas que ela achou (imports entre raspadores, leitura de célula, retomada, tabela de cobertura) estavam todas nos gates da raiz; no #1079, uma mudança de poucas linhas em `core/tls_navegador.py` reprovou só no CI, em `test_status_do_http_error_so_por_e_status` (`tests/test_falhas_fonte_unica.py`).
- `test_filtro_lua_converte_como_o_espelho`, em `tests/test_docs_papeis_sphinx.py`, roda o filtro `docs/sphinx_roles.lua` no `quarto pandoc` e pula sem `quarto` no `PATH`. Todas as amostras passam numa chamada só, pelo `tests/sphinx_roles_por_amostra.lua`, que lê cada uma como documento próprio, porque o filtro qualifica `:meth:` pelo primeiro cabeçalho da página. As pernas da suíte offline não instalam o Quarto e pulam esse teste e os dois de diagnóstico do `quarto pandoc`. Quem os roda no CI é a perna `pytest (filtro Lua no Quarto)` do workflow `Testes`, com o Quarto na versão do `docs.yml`, que publica o site, e com `JUSCRAPER_EXIGE_QUARTO=1`, que faz a falta do Quarto reprovar em vez de pular. Limite conhecido: no #1038, com a máquina carregada, um dos casos falhou uma vez na suíte inteira com `-n 8` e passou sozinho. A mensagem se perdeu, porque a `CalledProcessError` não traz o stderr. A falha não se repetiu em 400 chamadas simultâneas do `quarto pandoc` com load acima de 100 nem em 6 rodadas de `tests/test_*.py` com `-n 8`. Hoje a chamada tem prazo (`PRAZO_DO_QUARTO`) e, quando falha ou estoura o prazo, o teste reprova com o código de saída, o stderr e o comando. Se voltar a falhar, guardar essa mensagem na issue ou no PR antes de rodar de novo.
- Com várias sessões na mesma máquina, olhar o `uptime` antes da suíte inteira. Com carga alta, rodar localmente só os testes afetados e ler a cobertura no job `pytest (py3.13)` do CI, passo "Rodar a suíte offline com cobertura", que já impõe o mínimo de 94%. O log de um job sai em segundos com `gh api --allow-escape-sequences repos/jtrecenti/juscraper/actions/jobs/<job_id>/logs`; o `<job_id>` é o número no fim da URL do `gh pr checks`.
