# Contributing

Contributions are welcome, and they are greatly appreciated! Every little bit
helps, and credit will always be given.

## Types of Contributions

### Report Bugs

If you are reporting a bug, please include:

* Your operating system name and version.
* Any details about your local setup that might be helpful in troubleshooting.
* Detailed steps to reproduce the bug.

### Fix Bugs

Look through the GitHub issues for bugs. Anything tagged with "bug" and "help
wanted" is open to whoever wants to implement it.

### Implement Features

Look through the GitHub issues for features. Anything tagged with "enhancement"
and "help wanted" is open to whoever wants to implement it.

### Write Documentation

You can never have enough documentation! Please feel free to contribute to any
part of the documentation, such as the official docs, docstrings, or even
on the web in blog posts, articles, and such.

### Submit Feedback

If you are proposing a feature:

* Explain in detail how it would work.
* Keep the scope as narrow as possible, to make it easier to implement.
* Remember that this is a volunteer-driven project, and that contributions
  are welcome :)

## Get Started!

Ready to contribute? Here's how to set up `juscraper` for local development.

1. Download a copy of `juscraper` locally.
2. Install the editable package and development dependencies with `uv`:

    ```console
    $ uv sync --extra dev
    ```

3. Work on a feature branch in a dedicated worktree, reusing it if the session already provides one. Follow `CLAUDE.md` > **Worktree e GitHub** for isolation and cleanup.

4. When you're done making changes, check that your changes conform to any code formatting requirements and pass any tests.

5. Commit your changes and open a pull request.

## Pull Request Guidelines

Before you submit a pull request, check that it meets these guidelines:

1. The pull request should include additional tests if appropriate.
2. If the pull request adds functionality, the docs should be updated.
3. The pull request should work for all currently supported operating systems and versions of Python.

Ao alterar, deprecar ou remover uma API pública, seguir a [política de deprecação](#política-de-deprecação), incluindo anúncio da versão-alvo, migração e testes de compatibilidade ou rejeição.

## Code of Conduct

Please note that the `juscraper` project is released with a
Code of Conduct. By contributing to this project you agree to abide by its terms.

---

# Internal Dev Guide

As seções a seguir são notas internas para quem contribui com novos raspadores, schemas ou refatorações. Estão em português para acompanhar o conteúdo original do `CLAUDE.md`. Termos técnicos do projeto (`pesquisa`, `paginas`, `data_julgamento_*`, etc.) ficam no original.

## Tests

### Estrutura e samples

- Organizar testes em `tests/<tribunal>/`, com `__init__.py` para manter os módulos de tribunais distintos como pacotes.
- Guardar respostas reais em `tests/<tribunal>/samples/<endpoint>/<cenario>.<ext>`. Toda mudança no parser exige sample e teste do formato afetado; o procedimento de captura está em **Adding a new tribunal**.
- Formato que o parser trata e que aparece em mais de um tribunal de uma família precisa de sample de cada um deles. Antes de capturar, procurar nos samples existentes pelos marcadores do formato, que variam entre tribunais (no eSAJ, o texto sem formatação traz `N/A` no TJSP e `Ementa: N/A` no TJAM). O que faltar, gravar pelo script de `tests/fixtures/capture/<sigla>.py`, com o cenário no script, em vez de deixar a resposta só na sondagem.
- Carregar samples com `tests/_helpers.py::load_sample`; usar `load_sample_bytes` quando o parser deve tratar o encoding, como no eSAJ em latin-1.
- Contratos verificam colunas obrigatórias do DataFrame por subset e o payload enviado por matchers. Marcar testes que acessam rede com `integration`; registrar novos markers em `pyproject.toml`, pois `--strict-markers` está ativo.
- Gate de AST (teste que lê `src/juscraper` pela árvore) usa os helpers de `tests/_ast_do_pacote.py`: as árvores vêm de `arvores_do_pacote()`, e os nós de um módulo, de `nos_da_arvore(arvore)` ou, com o escopo, de `nos_com_escopo(arvore)`, que caminham cada árvore uma vez por processo. `ast.walk` fica para subárvore (o corpo de um `except`, uma função). O nome solto ou de atributo (`OSError`, `download.ErroDeGravacaoError`) se lê por `nome_de`, `nomes_em` (os da subárvore) ou `nome_chamado` (o da função chamada), sem cópia local. Em 05/12/2026, os gates que caminhavam o pacote (~155 mil nós) de novo somavam 3,5 s; com o cache, 1,4 s.

`uv run pytest` exclui integração por padrão. Para executar todas as camadas, inclusive rede, usar `uv run pytest -m ""`.

Para achar processo do PJe que sirva de sample, tentar o DataJud uma vez só. Se ele recusar, gerar CNJs vizinhos de um processo conhecido (mesma vara e ano, dígito verificador `98 - int(f"{seq:07d}{ano}{j}{tr}{orig}00") % 97`) e consultar direto no PJe com o `_fetch_one` do raspador (`TJPEConsultaPublicaScraper`, por exemplo), em 3 ou 4 threads com uma sessão cada, parando no primeiro que atende. Em série, cada processo leva cerca de 5 s; em 26/11/2026, 250 processos levaram cerca de 5 minutos em paralelo.

### Workflows de CI

Os workflows ficam em `.github/workflows/` e seus passos são testados em `tests/ci_workflows/`:

- `Testes` (`tests.yml`): suíte offline em cada versão de Python da matriz, mais a perna do piso do pandas; a perna `cobertura` aplica o piso de cobertura. Ver **CI da suíte offline**.
- `Lint` (`lint.yml`): `uv.lock`, Ruff, controle de dispensas e pre-commit. Ver **Política de lint e adoção gradual** > **CI**.
- `Qualidade` (`quality.yml`): gate de complexidade e Semgrep. Ver **Complexidade de código (lizard + complexipy)**.
- `Changelog` (`changelog.yml`): reprova o PR que muda `src/juscraper/` sem tocar o `CHANGELOG.md`. Ver **Changelog**.
- `Integração` (`integration.yml`): testes ao vivo e notebooks contra os tribunais, só por disparo manual. Ver **Workflow `Integração` (disparo manual)**.
- `Docs - Publish` (`docs.yml`) publica o site em push para a `main` que muda `docs/`; `Publish to PyPI` (`publish.yml`) gera e publica o pacote na release.

### CI da suíte offline

O workflow `Testes` (`.github/workflows/tests.yml`) roda `uv run pytest -n auto` em todo PR e em pushes para `main`, com uma perna por versão de Python da matriz declarada no próprio arquivo, mais a perna `pytest (py3.11, piso do pandas)`, que troca o pandas do lock pela série do piso do `pyproject.toml` (hoje `pandas==2.0.*`, com `numpy<2`) antes de rodar a suíte. Ao mudar o piso do pandas, mude também essa perna; `tests/ci_workflows/` reprova a divergência. A integração fica de fora pelo `-m 'not integration'` de `addopts`, então nenhuma perna acessa tribunal. O job `Testes obrigatórios` reúne o resultado dessas pernas e é o nome a exigir na proteção da `main`.

Para reproduzir a perna do piso localmente, monte um ambiente à parte a partir do lock e troque só o pandas e o numpy: `UV_PROJECT_ENVIRONMENT=<pasta> uv sync --frozen --extra dev -p 3.11`, depois `VIRTUAL_ENV=<pasta> uv pip install "pandas==2.0.*" "numpy<2"`, e rode com `UV_PROJECT_ENVIRONMENT=<pasta> uv run --no-sync pytest <testes afetados>`. Instalar o projeto com `uv pip install -e .[dev]` fora do lock traz outras versões dos plugins do pytest (o `pytest-asyncio` novo quebra a coleta), e os testes afetados bastam (segundos, contra uns 3 minutos da suíte inteira nessa perna).

As dependências do CI vêm do `uv.lock` versionado. Os workflows que instalam o projeto usam `uv sync --frozen`, e os que rodam `uv run` definem `UV_FROZEN=1` para o workflow inteiro, porque sem isso um `uv run` refaz a resolução quando o `pyproject.toml` muda sem o lock e instala fora dele. O `Lint` reprova com `uv lock --check` quando o lock não acompanha o `pyproject.toml`. Depois de mudar uma dependência, rodar `uv lock` e commitar o `uv.lock` junto. O `publish.yml` só faz `uv build`. A versão do `uv` vem do `setup-uv` de cada workflow, e a imagem do runner é sempre a mais recente; como `filterwarnings = ["error"]` transforma aviso em falha, uma imagem nova ainda pode deixar o workflow vermelho sem mudança no repositório.

A perna marcada com `cobertura` na matriz mede a cobertura, publica o total e a tabela por arquivo no resumo da execução e reprova abaixo do `fail_under` de `[tool.coverage.report]`, no `pyproject.toml`: 94%, um ponto abaixo dos 95% medidos quando o workflow chegou (#101). O resumo é publicado também quando o piso reprova. Para conferir localmente, rodar a suíte inteira com `uv run pytest --cov`; num subconjunto, a cobertura total fica baixa e o piso reprova, então ali vale `--cov-fail-under=0`.

### Pirâmide de testes

| Camada | Sufixo do arquivo | Marker | Quando construir |
|---|---|---|---|
| **Contrato** — API publica via `responses` + samples | `test_*_contract.py` | nenhum | Antes da refatoracao #84 |
| **Granular** — funcao pura testada direto | `test_*_granular.py` | nenhum | Apos cada fase da #84 |
| **Cassete** — fluxo multi-step com `pytest-recording` | `test_*_cassette.py` | `vcr` | Caso a caso (TJPE, TJRR, JusBR) |
| **Integracao** — scraper contra tribunal real | `test_*_integration.py` | `integration` | Todo endpoint público (ver **Estado-alvo da integração e definição de pronto**) |

### Marker `anti_bot` — bloqueio anti-bot esperado (refs #292)

A consulta pública PJe de TRF3 e TRF5 fica atrás do bot manager Akamai (a do TRF1 ficava até a troca para a API JSON, em novembro de 2026), e a de 2º grau do TRF1 fica atrás do Cloudflare, que responde 403 com o cabeçalho `cf-mitigated: challenge` a cliente sem TLS de navegador. De IPs de datacenter/CI o portal devolve `HTTP 403 Access Denied` (ou o desafio do Cloudflare), que o scraper detecta como `BotChallengeBlockedError` (bloqueio session-wide); o `cpopg` encerra o lote, registra as linhas com `motivo_falha` `bloqueio_anti_bot` e emite `BloqueioAntiBotWarning` (subclasse de `UserWarning`). Isso é **falha ambiental** — depende do IP do cliente, passa de IP residencial — e não regressão de código. O marker `anti_bot` distingue os dois casos sem esconder regressão real.

O `tests/conftest.py` registra um hook (`pytest_runtest_makereport`, `wrapper=True`) que, **apenas** para testes marcados `anti_bot`, converte em `xfail` o `BotChallengeBlockedError` e o `BloqueioAntiBotWarning`, que o `filterwarnings = error` da suíte promove a exceção. O hook reconhece o aviso pela categoria, não pelo texto, que cita só as primeiras falhas. Qualquer outra exceção — parser quebrado, schema rejeitando input antes válido, coluna renomeada — continua falhando vermelho, e de IP residencial (sem bloqueio) o teste passa normal. Diferente do `xfail(strict=False)` cego de TJAP (Turnstile) e TJRR (PrimeFaces), que são bloqueios *permanentes*: o Akamai é *condicional ao IP*, então o teste só vira xfail quando o bloqueio de fato acontece.

Aplicar com `pytestmark = pytest.mark.anti_bot` no topo do arquivo de integração (cobre todos os testes do arquivo, que batem no mesmo backend protegido). Comandos:

```bash
pytest -m "integration and anti_bot"        # IP residencial: cobertura real dos TRFs
pytest -m "integration and not anti_bot"    # CI/datacenter: pula os anti-bot por completo
pytest -m integration                        # roda tudo; bloqueio Akamai vira xfail, regressao real falha
```

O hook é coberto por `tests/test_anti_bot_marker.py` (offline, via `pytester`), que reusa a implementação real e afirma os três casos: bloqueio+marker → xfail; regressão real → fail; bloqueio sem marker → fail.

### Ferramentas

- **`responses`** (getsentry) — padrao para mockar `requests.Session` em testes de contrato. Usar `@responses.activate` ou context manager. Validar payload enviado com matchers (`urlencoded_params_matcher`, `json_params_matcher`).
- **`pytest-mock`** — para mockar `time.sleep`, file I/O, `datetime` etc. via fixture `mocker`. Em testes novos, prefira `mocker.patch(...)` em vez de `from unittest.mock import patch`.
- **`pytest-recording`** (vcr.py): para fluxos com estado (ViewState, JWT, sessão crypto). Adotar caso a caso e medir o peso agregado antes de generalizar; limite indicativo de 20 MB de cassetes no repositório.
- **`unittest.mock`** — continua disponivel; helpers existentes (`tests/tjsp/test_utils.py`) seguem funcionando ate migrarem oportunisticamente.

### Convergência com a refatoração #84

Antes de refatorar um tribunal pela #84, ele precisa ter contratos passando. A camada de contrato valida só a API pública e sobrevive à mudança estrutural; serve como rede de segurança da refatoração. Granulares vêm depois, na estrutura já refatorada. **TJSP refatora por último** (mais usado, mais complexo).

### Notebooks como sanity check (`pytest --nbmake`)

Os notebooks de exemplo em `docs/notebooks/<tribunal>.ipynb` exercitam o fluxo público de cada raspador (cjsg, cjpg, cpopg, cposg, listar_processos) com chamadas reais ao tribunal. Servem ao mesmo tempo como documentação executável (build do site Quarto) e como **canário de regressão pós-refactor** — pegam quebras visíveis ao usuário (parser quebrado, schema rejeitando input antes válido, coluna renomeada sem migração) que um teste granular pode mascarar. A execução local é o ambiente de referência; compatibilidade com o Google Colab ou outro provedor de notebooks em nuvem não integra os critérios de aceitação do projeto.

Comando padrão (rodar localmente antes de release ou após refactor amplo):

```bash
pytest --nbmake docs/notebooks/ \
  --ignore=docs/notebooks/jusbr.ipynb \
  --ignore=docs/notebooks/pdpj.ipynb \
  --ignore=docs/notebooks/tjmg.ipynb \
  --nbmake-timeout=300 \
  -n auto
```

Notas:

- **Não rodar em `pre-commit`.** São dezenas de notebooks contra rede real (~10-30 min com `pytest-xdist`). Rodam localmente, como os testes de integração (ver **Integração local**).
- Falhas de conexão no Google Colab ou em outro ambiente de nuvem devem ser reproduzidas localmente antes de motivar mudanças em timeout, retry ou no scraper. Um `ConnectTimeout` sem resposta HTTP pode indicar bloqueio de IP compartilhado ou problema de rota; isoladamente, não demonstra regressão do `juscraper` nem bloqueio intencional pelo tribunal.
- `jusbr.ipynb` e `pdpj.ipynb` são excluídos porque dependem de credencial do gov.br (`JUSBR_ACCESS_TOKEN` e `PDPJ_TOKEN`); `tjmg.ipynb` depende do extra `[captcha]` instalado (`txtcaptcha`; o extra `[tjmg]` é alias dele). Os três rodam sob demanda quando as condições estão presentes. O workflow `Integração`, no disparo manual, instala o extra `[captcha]` e roda o `tjmg.ipynb`.
- O extra `[captcha]` (e o alias `[tjmg]`) não instala no Python 3.15: o `txtcaptcha` depende do `torch`, que ainda não publica wheel para essa versão. Para rodar o TJMG ou o TRF6 localmente, recriar o `.venv` com o 3.14: `uv sync --python 3.14 --extra dev --extra docs --extra captcha`. Para voltar ao 3.15, `uv sync --python 3.15 --extra dev`. O workflow `Integração` fixa a própria versão do Python e não é afetado.
- Falha 5xx em um único notebook normalmente é instabilidade do tribunal — re-rodar o notebook isolado antes de reportar regressão (`pytest --nbmake docs/notebooks/<tribunal>.ipynb`).
- No DataJud, o mesmo vale para `ColetaParcialError` com HTTP 429 (`es_rejected_execution_exception`), timeout ou resposta parcial de shards: é a fila de busca do cluster cheia. Em 15/11/2026, a busca de um único CNJ levou de 30 a 60 s, o índice do TJSP respondeu 429 e o do TJRJ contou 1 processo e devolveu a página vazia, com um shard rejeitado.
- Os notebooks ficam no repositório **com os outputs gravados**: são a documentação que o site Quarto mostra, e um notebook sem output mostra só o código. Quando o resultado real divergir do output gravado (ex.: coluna nova ou renomeada, ementa em formato diferente), reexecutar o notebook localmente, de IP residencial (ver **Integração local**), e fazer commit com os outputs novos. Antes do commit, tirar o ruído da execução com `scripts/limpar_notebooks.py`:

  ```bash
  uv sync --extra dev --extra docs
  uv run jupyter nbconvert --to notebook --execute --inplace docs/notebooks/<tribunal>.ipynb
  uv run python scripts/limpar_notebooks.py docs/notebooks/<tribunal>.ipynb
  ```

  O script tira os carimbos de horário das células e as atualizações intermediárias das barras do tqdm; o resto do notebook fica como está. Detalhes e a opção `--check` estão na docstring do script.
- Se o portal bloquear a reexecução e a mudança for só de nome (ex.: coluna renomeada), é aceitável editar o nome nos outputs gravados sem reexecutar, desde que a descrição do PR diga que o notebook não foi reexecutado, como no #719. Mudança de conteúdo (linhas, valores, formato da ementa) exige reexecução.

### Rodar os testes localmente

- Em worktree nova, `uv sync --extra dev` antes de qualquer `uv run`. Começar por `uv run pre-commit` cria um ambiente sem o extra, e o `uv run pytest` seguinte falha com "Failed to spawn: pytest".
- Com mais de um diretório de `tests/`, passar `-n 4`: o `pytest-xdist` está no extra `dev`, mas o `addopts` não liga o paralelismo. Não acrescentar `-q`: o `addopts` já o tem, e `-qq` esconde a linha final "N passed".
- O teste de um módulo de `src/juscraper/utils/` fica em `tests/utils/`, que `tests/utils` roda: o `__all__` de `utils/params.py` é conferido em `tests/utils/test_params_normalizacao.py`. Mudança em `utils/` ou em docstring ainda inclui dois arquivos da raiz de `tests/`, que varrem o pacote inteiro e ficam fora de `tests/utils tests/core tests/<sigla>`: `tests/test_deprecacao.py` (os reexports e os aliases deprecados) e `tests/test_docstring_griffe.py` (as seções da docstring contra a anotação de retorno). No PR #896, um alias novo passou em 3.938 testes locais e reprovou no CI no `__all__` e no griffe; no #950, o `__all__`, então na raiz, custou outra rodada de CI. A alternativa é a suíte inteira com `-n 4`, cerca de 2 minutos.
- Fixture com escopo maior que `function` num mixin de teste vai como `@pytest.fixture(scope="class")` sobre `@classmethod`, lendo os atributos por `cls`, como em `tests/_cjsg_integracao.py`. Como método de instância, o pytest 9 emite `PytestRemovedIn10Warning`, que o `filterwarnings = ["error"]` transforma em ERROR no setup de todos os testes da classe. Só aparece com `-m integration`, porque os testes offline não usam a fixture: rodar um arquivo `-m integration` antes da rodada completa.
- Com várias sessões na mesma máquina, olhar o `uptime` antes da suíte inteira. Com carga alta, rodar localmente só os testes afetados e ler a cobertura no job `pytest (py3.13)` do CI, passo "Rodar a suíte offline com cobertura", que já impõe o mínimo de 94%. O log de um job sai em segundos com `gh api --allow-escape-sequences repos/jtrecenti/juscraper/actions/jobs/<job_id>/logs`; o `<job_id>` é o número no fim da URL do `gh pr checks`.

### Integração local

Os testes marcados `integration` e os notebooks rodam localmente, de IP residencial no Brasil, que é o ambiente de referência. Os tribunais bloqueiam com frequência os IPs dos runners do GitHub: a conexão não se completa, a leitura não termina, o portal devolve uma página de desafio no lugar do JSON ou responde HTTP 403. No #519, por exemplo, os testes do TJMT deram `ConnectTimeout` no runner e passaram localmente. Por isso o workflow `Integração` não roda sozinho em PR nem por agendamento (ver **Workflow `Integração` (disparo manual)**), e a conferência de rotina é local.

Ao mexer num tribunal ou agregador, rodar antes do PR os testes de integração, o notebook e o teste `release` dele:

```bash
uv sync --extra dev --extra docs --extra waf --extra tls  # TJMG e TRF6: ver a nota do extra [captcha] em Notebooks; tls: TRF3 e cposg do TRF1
uv run playwright install chromium               # navegador do extra waf (STF, TJPE)
uv run pytest tests/<nome> -m integration
uv run pytest --nbmake docs/notebooks/<nome>.ipynb --nbmake-timeout=300
uv run pytest tests/test_release_date_filter.py -m release -k <nome>
```

`<nome>` é o diretório do tribunal em `tests/`. Uma mudança no código de uma família (`_esaj`, `_trf`, `_pdpj_sso`) vale para todo tribunal que a importa, direta ou indiretamente (por outra família). Um módulo de `core/` ou de `utils/` vale para os tribunais que o importam, pelas famílias também, enquanto eles forem no máximo metade dos tribunais; acima disso (`core/http.py`), a verificação é a execução completa do workflow `Integração`. O subcomando `alvo-pr` do script do relatório lista os tribunais que os commits de uma branch tocam (o que ainda não foi commitado fica de fora):

```bash
git fetch origin
uv run python scripts/integration_report.py alvo-pr --base-ref origin/main   # na raiz do repositório
```

No TJTO, esperar 15 minutos entre um comando e o seguinte. O AWS WAF do portal desafia quem volta a buscar logo depois de uma sequência de buscas: de IP residencial, em 16/11/2026, os três comandos passaram com 600 s e com 900 s entre eles, e com 300 s o primeiro POST do comando seguinte já recebeu o desafio (`BotChallengeBlockedError`). Os 900 s deixam folga sobre o menor valor que passou; de IP de datacenter o cooldown não foi medido. O workflow `Integração` faz a mesma espera (`PAUSA_TJTO`) antes dos notebooks e antes do teste `release` quando o TJTO está no alvo. O desafio vem depois de 6 ou 7 requisições (buscas ou GETs de ementa) em uns 10 minutos: em 27/11/2026, de IP residencial, com 90 s entre as buscas a 7ª recebeu o desafio, e com 120 s duas sequências de 14 buscas passaram. Por isso o script de captura (`tests/fixtures/capture/tjto.py`) espera 120 s entre uma requisição e a seguinte (`--pausa`).

Antes de rodar vários tribunais, sondar cada portal com `curl -s -o /dev/null -w "%{http_code}" -m 15 <url>` e rodar só os que respondem, um tribunal por comando e em segundo plano. Com o portal fora do ar, cada teste espera o timeout em todas as tentativas: em 26/11/2026, com o TRF3 fora, uma rodada de 9 tribunais levou 12m45s. Exceções à sonda:

- TRF3: o Akamai só responde a TLS de navegador, e o `curl` comum dá `HTTP/2 INTERNAL_ERROR` (código 000) mesmo com o portal no ar. O `cpopg` exige o extra `tls`; sem ele, `tests/trf3/test_cpopg_integration.py` falha na hora com `ExtraAusenteError`, de propósito. O `cjsg` usa o `curl_cffi` quando ele está instalado; sem ele, a integração do `cjsg` não falha na hora, e cada teste estoura em `ReadTimeout` depois de 60 s (em 02/12/2026, os 7 testes levaram 14 min para falhar; com o extra, 35 s para passar). Para não mexer no ambiente: `uv run --with curl_cffi pytest -m integration tests/trf3`.
- TRF1 `cposg`: o 2º grau (`pje2g-consultapublica.trf1.jus.br`) fica atrás do Cloudflare, que responde ao `curl` comum com 403 e o desafio `cf-mitigated: challenge` mesmo com o portal no ar. Como no TRF3, o `cposg` exige o extra `tls` (sem ele, `ExtraAusenteError`; `uv run --with curl_cffi pytest -m integration tests/trf1/test_cposg_integration.py`). O 1º grau responde ao `curl` comum.
- TJTO: o `curl` na raiz devolve 403 mesmo sem bloqueio. Disparar a integração em segundo plano logo que os testes offline passarem e fazer a revisão enquanto ela roda; se vier `BotChallengeBlockedError`, a espera de 15 minutos fica sobreposta a outro trabalho.
- Falcão: o IP é bloqueado por horas depois de poucas chamadas, e o perfil `listagem` retenta. Sondar com `jus.scraper("falcao", politica={"listagem": {"max_retries": 1, "timeout": 20}})` ou com `curl -m 20` no `SEARCH_URL` de `falcao/download.py`. O HTTP 400 com `Request execution cancelled` no corpo é falha passageira do backend, que o raspador repete até 20 vezes por página, fora do `max_retries` do perfil, e não recusa da busca (**HTTP 400 passageiro do Falcão**); para um pedido só, sondar com `curl`.

Medição ao vivo demorada roda em segundo plano desde o início, com `python -u` e a saída num arquivo, sem `| tail`, que segura a saída até o fim. Em 29/11/2026, uma requisição ao STM levou cerca de 3 minutos, mesmo com `rows=1`, e o DataJud recusou buscas por mais de 40 minutos (`es_rejected_execution_exception`, 429).

Código comum, como `core/` e `utils/`, não aponta tribunal; nesse caso, e antes de versão ou depois de refatoração ampla, rodar a execução completa: `uv run pytest tests -m "integration and not release"` e os notebooks pelo comando de **Notebooks como sanity check**.

De IP residencial os testes `anti_bot` também passam, então `-m integration` os inclui; um bloqueio Akamai ainda vira `xfail` (ver **Marker `anti_bot`**). Uma falha que já existia na `main` aparece também na branch: para saber se a quebra veio da mudança, rodar o mesmo comando na `main` e comparar. Rodar as duas ao mesmo tempo, uma vez cada (dois comandos em segundo plano, cada um na sua worktree), e não em sequência: com o Akamai do TRF3 segurando as requisições, cada rodada do `cpopg` leva minutos em timeouts e novas tentativas, e o resultado varia entre rodadas (em 01/12/2026, três rodadas seguidas da branch e da `main` levaram 15 min e deram `xfail` e `timeout` alternados nos dois lados).

### Workflow `Integração` (disparo manual)

O workflow `Integração` (`.github/workflows/integration.yml`) só roda por disparo manual. Sem `tribunal`, roda os testes marcados `integration`, sem os `anti_bot` e sem os `release`, e em seguida os notebooks de `docs/notebooks/`, exceto os que exigem credencial do gov.br. Os extras instalados e a lista de notebooks excluídos estão no próprio arquivo.

```bash
gh workflow run integration.yml --ref <branch> -f tribunal=tjsp
```

O valor de `tribunal` é o nome do diretório em `tests/`, ou vários separados por espaço. Com `tribunal`, a execução dirigida roda também o teste `release` dos tribunais escolhidos e fica vermelha quando um teste falha. Na execução completa, teste que falha não derruba o workflow, porque tribunal fora do ar é esperado; o workflow fica vermelho quando algo além de um teste quebra: o pytest sai com código 2 ou maior (erro de coleta, interrupção, nada coletado), um passo estoura o tempo, a instalação falha, o `tribunal` não existe ou uma chamada ao `gh` falha.

Os tribunais que falharam no runner numa medição comparada com IP residencial estão na variável `FORA_DO_CI` do workflow, e a execução completa ignora os testes e os notebooks deles. A execução dirigida ignora a lista. Como os IPs dos runners mudam a cada execução, um tribunal fora da lista também pode falhar só no runner; antes de tratar a falha como regressão, reproduzi-la localmente.

A execução completa disparada da `main` com `-f atualizar_issue=true` reescreve uma única issue, com a label `tribunal-quebrado`. Editar o corpo não notifica ninguém. O workflow comenta na issue, e portanto notifica, só quando a lista de testes que falham muda de uma execução para a outra. Essa lista fica gravada num comentário HTML no fim do corpo, e é contra ela que a execução seguinte compara; por isso o corpo não deve ser editado à mão. Quando o job dos testes não termina bem, a issue não é tocada, porque o retrato daquela execução está incompleto. A issue só muda nesse disparo: a data no corpo diz qual execução ela retrata, e uma falha ali pode já ter sido corrigida. As outras execuções deixam o resultado só no resumo da execução. A montagem do corpo e a comparação ficam em `scripts/integration_report.py`, coberto por `tests/integration_report/`.

### Estado-alvo da integração e definição de pronto

O estado-alvo é todo endpoint público com teste ao vivo. Endpoint público é o método que a tabela de cobertura lista para um raspador registrado em `jus.scraper()` (`scripts/tabela_cobertura.py`): método de consulta, sem os auxiliares (`auth`, `set_*`, `listar_classes` e os outros catálogos de filtros), sem as etapas `*_download`/`*_parse` e sem stub. A área está pronta quando:

- cada endpoint público é chamado por um teste `integration` em `tests/<nome>/`, com poucas requisições: uma página, filtro estreito e `paginas` explícito, como em `tests/comunica_cnj/test_listar_comunicacoes_integration.py`;
- o endpoint sem teste ao vivo está em `SEM_INTEGRACAO`, em `tests/test_integracao_por_endpoint.py`, com o motivo; a chave vale para um método (`"tjto.cjsg_ementa"`) ou para o raspador inteiro (`"jusbr"`);
- `tests/test_integracao_por_endpoint.py` passa. Ele roda na suíte offline e reprova o endpoint novo sem teste ao vivo e fora da lista, e também a exceção de endpoint que saiu ou que ganhou teste ao vivo.

O teste ao vivo conta quando chama o método por atributo (`scraper.cjsg(...)`) num teste marcado `integration` (no teste, na classe ou no `pytestmark` do módulo), numa fixture ou função auxiliar do diretório que esse teste usa, ou numa classe-base dos módulos auxiliares da raiz de `tests/`, como `CJSGComum`. A guarda lê a árvore sintática: não contam o nome numa docstring, a referência sem chamada, o teste offline e o teste desligado por `xfail` ou `skip`, que roda sem dar sinal de regressão; o endpoint cujo único teste ao vivo está desligado entra em `SEM_INTEGRACAO`. As etapas (`cjsg_download` + `cjsg_parse`) não contam pelo método público, que tem validação e embrulho próprios, e o método de uma linha e o de lote (`baixar_acordao` e `baixar_acordaos`) contam separados.

Falha externa aparece como falha. A sobrecarga do DataJud (HTTP 429 com `es_rejected_execution_exception`, timeout ou shards rejeitados) reprova `tests/datajud/test_datajud_integration.py`, sem `xfail`, e a execução completa do workflow `Integração` a registra na issue `tribunal-quebrado`. O `xfail` condicional fica para o bloqueio que depende do IP do cliente (marker `anti_bot`). Antes de tratar a falha do DataJud como regressão, conferir o cluster com `curl` direto no `_search` do índice: em 01/12/2026, o `curl` nos índices do TJRR e do TJAC recebeu 429, e o teste rodado numa cópia da `main` falhou do mesmo jeito.

#### Limites conhecidos

- Os endpoints sem teste ao vivo que conte, com o motivo de cada um, estão em `SEM_INTEGRACAO`: hoje o JusBR inteiro (o token sai do login no gov.br, com uma pessoa), o `cjsg` do TJAP e do TJGO (Cloudflare Turnstile; os testes seguem em `xfail`, que avisa quando a coleta voltar) e o `cjsg_ementa` do TJTO (o WAF do portal deixa passar só as 4 requisições que a integração do TJTO já faz).
- PDPJ: os testes ao vivo pulam sem `JUSCRAPER_PDPJ_TOKEN`, que o workflow `Integração` não recebe; rodam só localmente, com o token de quem roda.
- A guarda confere que o endpoint é chamado ao vivo, não o que o teste afirma sobre o resultado; a força da asserção fica com a revisão.
- A guarda imita o pytest pela árvore sintática, sem coletar os testes. Ficam de fora a fixture do `tests/conftest.py` da raiz, a classe-base importada de módulo que não seja `tests/_*.py`, a marca dada por `pytest.param(..., marks=...)` e a marca acrescentada por hook; o teste ao vivo escrito assim não conta, e a guarda pede a exceção. Coletar com o pytest cobriria esses casos, ao custo de um pytest dentro do teste.
- O workflow `Integração` dirigido a `jusbr` sai com o código 5 (nada coletado).

### Teste de mutação

Cobertura diz que a linha rodou; o teste de mutação diz se algum teste repara quando ela muda. O `mutmut` altera o código de propósito (troca `<` por `<=`, inverte uma condição, troca um valor, apaga uma chamada) e roda os testes que passam por aquela função. O mutante **morto** (algum teste falhou) mostra comportamento protegido; o **sobrevivente** mostra código que nenhum teste confere de verdade.

A rodada é por área, com os módulos mutados, os testes e os testes deixados de fora em `AREAS`, no `scripts/mutacao.py`; para uma área nova, acrescente uma entrada ali. Da raiz do repositório, em segundo plano e com o log em arquivo:

```bash
uv run --with mutmut==3.9.0 python -u scripts/mutacao.py utils-core run --max-children 2 > mutacao.log 2>&1
uv run --with mutmut==3.9.0 python scripts/mutacao.py utils-core results --all true   # um mutante por linha, com o estado
uv run --with mutmut==3.9.0 python scripts/mutacao.py utils-core sobreviventes > sobreviventes.txt  # linhas trocadas de todos os sobreviventes
uv run --with mutmut==3.9.0 python scripts/mutacao.py utils-core show <nome do mutante>  # diff de um mutante
```

- O mutmut copia `src/`, `tests/` e `docs/` (o script acrescenta `docs/`, que alguns testes leem) para `mutants/` (no `.gitignore`) e roda os testes lá dentro, com `mutants/src` à frente do `sys.path` no lugar do `src/` da instalação editável. A cada `run`, ele recopia os módulos e refaz só os mutantes das funções que mudaram; trocar de área na mesma pasta refaz a coleta de quais testes passam por qual função.
- Com máquina compartilhada, `--max-children 2`; sem a opção, o mutmut abre um processo por núcleo.
- Uma área por vez na máquina: antes de disparar, `ps -Ao command | grep mutacao.py` mostra se outra sessão já roda uma. Na área `esaj` (30/11/2026), com quatro áreas ao mesmo tempo, cada mutante do cjsg levou cerca de 1 minuto e 1086 ficaram sem rodar.
- Para completar uma rodada ou medir o efeito de testes novos, passe ao `run` só os mutantes que interessam, por nome ou por padrão (`'juscraper.courts._esaj.download.x_download_cjsg_pages__mutmut_*'`); o mutmut roda só esses. No zsh, o padrão vai entre aspas, senão o shell tenta expandi-lo e para com "no matches found".
- Antes de confiar no número de uma área nova, conferir a montagem: escolher um mutante morto e um sobrevivente, aplicar cada um à mão no `src/` (a mudança que o `show` mostra; desfazer depois com `git checkout src/`) e rodar o `pytest` da área. Com o morto, a suíte tem de falhar; com o sobrevivente, passar. Se tudo sobrevive ou tudo morre, os testes estão importando o código original. O `mutmut apply` serve para isso, exceto em função com `@overload`: na 3.9.0 ele escreve a função mutada no lugar da primeira assinatura, e a definição original, que vem depois, prevalece.
- Teste que falha com o código reescrito, antes de qualquer mutante, impede a rodada (`failed to collect stats`) e vai para `fora`, com o motivo. Na área `utils-core` foram dois tipos: o que lê o fonte ou lista as funções do pacote ou os métodos das classes (o mutmut acrescenta cópias `x_<função>__mutmut_<n>`, e na área `esaj` foi o `test_endpoint_publico_tem_schema`) e o que confere o arquivo apontado por um aviso (o trampolim é um quadro a mais na pilha, e o `stacklevel` aponta para ele). Os mutantes que só esses testes matariam aparecem como sobreviventes; por isso, o teste que confere o `stacklevel` fica separado do que confere o resto do aviso, e só ele vai para `fora`.
- Código que roda na importação não é conferido contra o mutante: o mutmut importa os testes e o pacote antes de ativar cada mutante, e a classe criada no corpo do módulo de teste passa pelo `__init_subclass__` original. Para o teste de mutação enxergar esse código, a classe é criada dentro do teste (ex.: `test_embrulho_vale_para_a_classe_criada_depois_da_importacao`, em `tests/core/test_saida_tabular.py`).
- O script desliga o escape de não-ASCII nos ids de teste: o pytest guarda o id escapado na marca `parametrize` e, na segunda coleta do mesmo processo, escapa de novo; o mutmut não acha o teste e marca o mutante como `suspicious`. Com o escape desligado, o pytest não monta id a partir de `bytes`: parâmetro `bytes` em `parametrize` precisa de `ids=` explícito.
- O script também troca a trava do `tqdm` por uma de threads: a de multiprocessing é herdada pelos filhos forkados, e um filho que morre com ela na mão trava os seguintes, que saem como `timeout` falso.

- Uma área por vez. Com quatro rodadas ao mesmo tempo (load de 30 a 46), cada mutante do `cjsg` do eSAJ levou cerca de 1 minuto. O mutmut roda primeiro os mutantes rápidos, então o caminho mais usado fica para o fim e pode não caber no prazo; dá para passar os nomes das funções principais ao `run` primeiro.
- Mudar `pytest_add_cli_args` ou `pytest_add_cli_args_test_selection` depois de uma rodada zera todos os resultados (o mutmut guarda uma impressão digital da configuração). Mudar os testes zera os mutantes ligados a eles; para medir o "depois", gravar antes um retrato dos estados e rodar só os sobreviventes-alvo, pelo nome.
- Na triagem, não rodar `show` num laço, que abre um processo por mutante (7 minutos para 606). Ler os `.meta` num processo só, com `SourceFileMutationData` e `mutmut.__main__.get_diff_for_mutant`. No `.meta`, 0 é sobrevivente; 35, -24 e -11 são `suspicious`, `timeout` e `segfault`, não sobreviventes. Para refazer só os `timeout` e `suspicious`, pôr `exit_code` `None` neles e rodar de novo.
- Para conferir um teste novo contra um mutante já gerado, sem nova rodada: copiar o teste para `mutants/tests/<mesmo caminho>` e, de dentro de `mutants/`, rodar `MUTANT_UNDER_TEST=<nome> PYTHONPATH=src <venv>/bin/python -m pytest -x <arquivo>` (falha = morto). Leva segundos.

**Como ler.** Para cada sobrevivente:

1. Comportamento que importa e não tem teste: escrever o teste que o mata, de preferência contra resposta real (sample) e não contra detalhe de implementação. O teste novo tem de falhar com o mutante aplicado e passar sem ele.
2. Mutante equivalente ou irrelevante (texto de log, mensagem cosmética, default que não muda o resultado): só anotar no PR.
3. Código morto revelado pelo mutante: remover.

`no tests` é função que nenhum teste da área executa; `timeout` em geral é laço que o mutante tornou infinito e conta como morto.

**Remover teste.** Só com evidência das duas coisas: o teste não mata nenhum mutante que outro teste não mate, e o comportamento que ele descreve já está coberto por outro teste. Os testes de regra do repositório ficam mesmo assim (paridade docstring/schema, política de lint, complexidade, gates de `tests/schemas`, `_conferencia.py`, contratos de colunas): parecem testar texto, mas são deliberados. Na dúvida, não remova; liste no PR como candidato.

A mutação não roda no CI: é rotina manual, por área, quando uma área ganha muitos testes novos ou antes de uma refatoração. Os tempos medidos por área ficam registrados no PR de cada rodada.

## Política de lint e adoção gradual

O Ruff aplica a régua estrita a `src/`, `tests/` e `scripts/`, exceto às amostras em `tests/*/samples/` e aos notebooks (`*.ipynb`), que são páginas da documentação. `pyproject.toml` define as regras, as opções e as dispensas permanentes de testes e de `scripts/` (CLIs de manutenção, em que o `print` é a saída e o `subprocess` chama git, uv e o próprio Python); `src/` e `scripts/` não têm dispensa temporária, e o controle recusa no `ruff.toml` qualquer caminho fora de `tests/`. `ruff.toml` estende essa configuração e concentra as dispensas temporárias dos testes, por arquivo e código completo, como `ARG001`, sem padrões de diretório ou famílias inteiras. As configurações aninhadas dos agregadores foram incorporadas à política central. Refs [#367](https://github.com/jtrecenti/juscraper/issues/367).

A versão do Ruff é fixa no extra `[dev]`, no pre-commit e em `tool.ruff.required-version`. Uma atualização de versão precisa manter esses pontos alinhados e revalidar a lista de dispensas. O gate não mede complexidade cognitiva ou ciclomática; essa adoção continua na [#307](https://github.com/jtrecenti/juscraper/issues/307).

### Alcance das dispensas

Uma dispensa vale para todas as ocorrências daquela regra naquele arquivo. Portanto, uma função nova em arquivo dispensado também pode violar a regra dispensada. O gate não limita a contagem de ocorrências nem confere apenas as linhas do diff. Arquivos novos entram sem dispensas, e regras não dispensadas continuam exigidas nos arquivos antigos.

O controle confere apenas a lista de `ruff.toml`. Uma mudança em `ignore`, `per-file-ignores` ou `extend-exclude` no `pyproject.toml` altera a régua inteira e depende de revisão do diff.

Um comentário `# noqa` silencia a regra só naquela linha, sem passar pela lista. Ele é aceito para exceções deliberadas, não para dívida: cite o código completo e justifique na própria linha ou no comentário acima (`except Exception as exc:  # noqa: BLE001 - resiliência por item`). Dois controles do Ruff valem para ele: `PGH004` rejeita `# noqa` sem código, que silenciaria todas as regras da linha, e `RUF100` rejeita o `# noqa` obsoleto, que não silencia mais nada, como a dispensa obsoleta em `ruff.toml`. Os códigos do pycodestyle e do pyflakes (como `E231` e `F401`) e a ordem dos imports (`I`) também são do Ruff, que substituiu o flake8 e o isort, e o `RUF100` confere os `# noqa` deles. Enquanto `ruff.toml` dispensa uma regra num arquivo, um `# noqa` dela nesse arquivo é redundante e o `RUF100` o acusa; a exceção deliberada entra quando a dispensa sair. A justificativa e o uso de `# noqa` no lugar de correção dependem de revisão do diff. Decidido na [#401](https://github.com/jtrecenti/juscraper/issues/401).

Os testes têm uma política permanente própria: aceitam `assert`, dispensam anotações de tipo e não exigem docstrings. Uma docstring existente continua sujeita às regras de formato selecionadas. A tabela correspondente em `pyproject.toml` é a fonte dessa política.

### Estado-alvo de `src/` e definição de pronto

O estado-alvo de `src/` é nenhuma entrada em `ruff.toml`: o código do pacote cumpre a régua inteira, e o que fica de fora dela é exceção deliberada, escrita na própria linha. Esse estado foi alcançado em 01/12/2026, e o `lint-policy` passou a recusar caminho de `src/` no `ruff.toml` (a base de uma branch anterior ainda pode tê-los, e retirá-los passa). A área se mantém pronta quando:

- `ruff.toml` não tem nenhum caminho de `src/`;
- cada exceção restante é um `# noqa: CÓDIGO - justificativa` na linha que viola a regra, como o `# noqa: PLR0913 - laço comum; ...` de `baixar_paginas_pedidas` em `utils/pagination/laco.py`;
- cada regra que tem exceção recorrente segue o critério abaixo, e o que não valeu a pena corrigir está em **Limites conhecidos**.

Critérios por regra:

- **Docstrings (`D1xx`, `D2xx`, `D4xx`):** corrigir sempre, inclusive no `__init__` público, na forma de "Docstrings de métodos públicos com kwargs".
- **`ANN401`:** `Any` só em `*args` e `**kwargs` (`allow-star-arg-any`). Validador pydantic `mode="before"` recebe e devolve `object`, como o `_coerce_int` do TJRJ.
- **`FBT001`/`FBT002`:** booleano em função interna e nas funções de `download.py`/`parse.py` fora de `docs/_quarto.yml` vira keyword-only (depois de `*`), com as chamadas atualizadas. Nos métodos públicos, o `*` também vai antes do primeiro booleano, e o método leva `@posicionais_deprecados` (`utils/deprecacao.py`), que ainda aceita esses argumentos por posição com `DeprecationWarning` durante o ciclo de deprecação (política em **Política de deprecação**).
- **`PLR0913`:** função interna agrupa argumentos em estrutura que já existe (o `inp` pydantic do endpoint, uma dataclass do pacote, o próprio raspador para URL base, pausa e cabeçalhos) em vez de repassar filtros soltos, como `campos_comuns_cjsg(inp)` e `download_cjsg_pages(scraper=..., inp=...)` no eSAJ. Método público cujos filtros nomeados são a assinatura da API leva `# noqa: PLR0913 - filtros da API pública`. As exceções aceitas em função interna, sem estrutura existente que sirva, são estas:
  - helper que espelha `requests.Session.request` (`_request_with_retry` e `_send_once` em `core/http.py`);
  - helper de `utils/params.py` chamado por todos os raspadores, cujas opções vão por palavra-chave com default (`validate_intervalo_datas`, `run_chunked_search`, `apply_input_pipeline_search`): mudar a assinatura obrigaria a mexer em todos os chamadores;
  - template da busca eSAJ (`_run_search` e `run_auto_chunk` em `_esaj/base.py`), que recebe a chamada antes do schema, quando ainda não há `inp`;
  - download do cpopg do TJSP (`cpopg_download.py`). Em `cpopg_download_html` e `cpopg_download_html_single`, o raspador agruparia sessão, URL base e pausa, mas os testes de caracterização (`test_cpopg_download_single_granular.py`, `test_path_traversal_contract.py`) injetam sessão e extrator de links como `Mock` e conferem as chamadas; passar o raspador exigiria reescrevê-los. Em `_baixar_documentos` e `_completar_documento`, mesmo com o raspador sobram mais de cinco argumentos (a busca lida, a pasta, o processo e o estado da tentativa), e agrupá-los pediria estrutura nova.
- **Demais regras** (`DTZ`, `TRY`, `ERA001`, `PLC0415`, `SLF001` e avulsas): corrigir no código. `# noqa` só quando a correção mudaria o comportamento em execução, com o motivo na justificativa. Data lida sem hora leva `.replace(tzinfo=UTC)`, que não muda o dia nem as comparações; hora local sai de `datetime.now().astimezone()`. As exceções aceitas são estas:
  - `SLF001` na chamada de `scraper._request_with_retry` por código do pacote, que é API interna (#201);
  - `PLC0415` no import de extra opcional (`playwright`, `txtcaptcha`) e de módulo que só existe em Unix (`fcntl`);
  - `TRY004` onde o `ValueError` é o contrato: validador pydantic, que só converte `ValueError` em `ValidationError`, e validação de `politica=`;
  - `TRY400` no erro por item que já vai para o registro de falhas, em que o traceback de cada item poluiria a saída.
  - `ARG002`/`ARG004` no override que ignora um argumento, mas mantém a assinatura do método-base.

#### Limites conhecidos

Nenhum até aqui.

### Comandos locais e pre-commit

```bash
uv sync --extra dev
git fetch origin
uv run ruff check --config ruff.toml src tests
uv run python scripts/check_lint_policy.py
uv run pytest tests/lint_policy -q
uv run pre-commit install
```

O hook Ruff mantém o autofix seguro nos arquivos Python alterados. O hook `lint-policy` roda em todo commit, inclusive quando só a configuração muda, e confere todo o código de `src/` e `tests/`. O script usa `origin/main` como referência local e compara com o ancestral comum de `HEAD` e dessa referência. Para outra base, executar `uv run python scripts/check_lint_policy.py --base-ref <referência>`. No CI, o PR é comparado com a ponta atual da branch de destino (`origin/<branch>`), e não com o `pull_request.base.sha` do evento, que só muda quando o PR é aberto ou troca de destino e atribuiria ao PR as dispensas que o destino ganhou depois. O script nunca faz fetch; uma referência ausente faz o gate falhar com orientação para atualizá-la. O script usa `tomllib`, então o pre-commit precisa rodar em Python 3.11 ou mais recente; `uv run pre-commit` usa o ambiente do projeto e atende a isso. Os hooks não rodam a suíte de testes; ela roda no workflow `Testes` de cada PR.

O Ruff usa o `max-args` padrão, 5, contando `self` e os parâmetros keyword-only; o `max-args = 10` do `pyproject.toml` é do pylint. Helper compartilhado novo com mais de 5 parâmetros já nasce agrupando-os (uma `NamedTuple`, ou uma dataclass que guarda estado, como `PaginaEsperada` e `ConferenciaDePaginas`). `# noqa: PLR0913` só vale, com justificativa, para assinatura que já existia. Rodar `uv run pre-commit run --files <arquivo>` logo depois do primeiro rascunho, e não só no fim.

No zsh, `F=$(git diff --name-only); uv run pre-commit run --files $F` passa um argumento só, com as quebras de linha, e os hooks respondem "(no files to check) Skipped": parece verde, mas nada foi conferido. Usar `git diff --name-only | xargs uv run pre-commit run --files`. O `--all-files` só vê arquivos que o git rastreia: arquivo novo sem `git add` passa por ele e só reprova no commit (`git add -N` nos novos antes da rodada final).

### Retirada de dispensas

Depois de corrigir uma regra, retirar seu código da entrada do arquivo em `ruff.toml`. Se não restar código dispensado, retirar a entrada inteira. O gate rejeita dispensas obsoletas, inclusive as de arquivos excluídos, e rejeita qualquer par arquivo/regra que não existia na base. Trocar uma dispensa entre arquivos também é acréscimo, mesmo que o total não mude. Ao renomear um arquivo dispensado, corrigir as violações antes de retirar sua entrada antiga.

Para ver as pendências de um arquivo sem a lista temporária:

```bash
uv run ruff check --config pyproject.toml src/juscraper/courts/tjsp/client.py
```

As correções automáticas desse comando exigem revisão antes de salvar; sem `--fix`, ele só informa os achados. A lista não deve ser regenerada para acomodar código novo. Uma mudança de política exige revisão explícita da configuração e do gate.

### CI

O workflow `Lint` roda em todo PR e em pushes para `main`, sem coletar dados externos. Ele confere o `uv.lock` e executa Ruff, o controle de dispensas e os testes do próprio gate, comparando o PR com a ponta da branch de destino e o push com o SHA anterior, com histórico Git completo. O job `pre-commit` do mesmo workflow roda todos os hooks em todos os arquivos (`pre-commit run --all-files`), o que leva Ruff, mypy, pylint e bandit ao PR; `lint-policy`, `complexity` e `pytest` ficam de fora dele: os dois primeiros têm passo próprio, com a base de cada evento, e a suíte offline do `pytest` já roda no workflow `Testes`, em todas as versões. Os hooks rodam nas versões fixadas no `.pre-commit-config.yaml`, em ambientes próprios; as dependências adicionais deles têm a versão do `uv.lock`, e o ambiente do hook `mypy` está descrito em **Gate de tipos**. Com o `responses` tipado, `request.url` (`str | None`), `request.body` (`bytes | str | None`) e os atributos que ele acrescenta em tempo de execução (`params`, `req_kwargs`) reprovam no hook quando lidos direto de `responses.calls`; nesses casos, os testes leem a requisição enviada pelos helpers de `tests/_helpers.py` (`url_enviada`, `corpo_json_enviado`, `params_enviados` e afins). Como nenhum hook do job usa o ambiente do projeto, o job não instala o extra `dev`: roda o pre-commit com `uvx`, restrito pelo `uv export` às versões do `uv.lock`, as mesmas de quem roda os hooks localmente. O job guarda em cache os ambientes dos hooks (`~/.cache/pre-commit`) e o cache incremental do mypy (`.mypy_cache`, salvo só em push para a `main` e restaurado nos PRs); com `restore-keys`, uma mudança no `.pre-commit-config.yaml` reinstala só os hooks que mudaram, e o `pre-commit gc` ao fim tira do cache os ambientes que o config não usa mais. O `check-added-large-files` só olha arquivo acrescentado no commit, então não confere nada nesse job. O job precisa ser selecionado nas regras de proteção da branch para que uma falha impeça o merge; adicionar o workflow não altera essas regras do GitHub.

A comparação usa a lista de `ruff.toml` versionada na base. Uma base sem `ruff.toml` é anterior à adoção da régua ([#396](https://github.com/jtrecenti/juscraper/pull/396)): a referência local está desatualizada ou a branch ainda não integrou a `main`. Nesse caso o gate falha e orienta a atualizar a referência e integrar a `main`.

### Gate de tipos

O typecheck que reprova é o hook `mypy` do pre-commit (`uv run pre-commit run mypy --all-files`), o mesmo que o job `pre-commit` roda no CI. `uv run mypy src` usa o ambiente do projeto, com outras bibliotecas instaladas, e não é gate. O gate está pronto quando os itens abaixo valem; mudar o hook fora deles (outra flag, outra regra de versões) é mudança de política, a decidir no PR, e não ajuste de rotina.

1. **O hook instala toda biblioteca tipada que o código importa.** O ambiente do hook é próprio, e o que não está em `additional_dependencies` não existe para o mypy. Hoje: os stubs `types-requests`, `types-PyYAML`, `types-tqdm` e `pandas-stubs` (com as bibliotecas deles, `requests`, `tqdm` e `pandas`, que o hook do pylint usa e o mypy deixa em favor dos stubs), e as bibliotecas com tipos próprios (`py.typed`) `responses`, `beautifulsoup4`, `pydantic`, `numpy`, `pytest`, `pyjwt`, `griffe`, `packaging`, `nbformat`, `playwright`, `curl_cffi`, `urllib3` e `certifi`. A dependência transitiva que o código importa direto (`urllib3`, `certifi`) também entra, porque sem isso a versão dela no hook muda com cada release. O juscraper entra pelo `mypy_path = "src"` de `[tool.mypy]`, mesmo quando o hook recebe só arquivos de `tests/`.
2. **Sem `--ignore-missing-imports`.** O hook declara `args: []`, porque os args padrão do `mirrors-mypy` trazem a flag e valem quando o config não os troca. Import de biblioteca que o hook não instala reprova (`import-not-found` ou `import-untyped`) em vez de virar `Any` sem aviso. Biblioteca sem tipos (sem `py.typed` e sem stubs no typeshed) entra nos `[[tool.mypy.overrides]]` com `ignore_missing_imports` do `pyproject.toml`: hoje `browser_cookie3`, `nbconvert` e `txtcaptcha`. Ao importar uma biblioteca nova, a tipada vai para o hook (e para o extra `dev`, item 3) e a sem tipos, para o override. Medição de 29/11/2026: tirar a flag sem mudar o hook dava 352 erros de import em 15 módulos (294 do `pytest`); com as bibliotecas tipadas no hook, sobraram 24 erros de tipo, corrigidos no mesmo PR.
3. **Versões = `uv.lock`.** Todo pacote de `additional_dependencies`, de qualquer hook, está no `uv.lock` (pelo extra `dev`, se preciso) e fixado com `==` na versão do lock. Quando o lock tem mais de uma versão (o numpy tem uma para Python 3.11 e outra para 3.12+), vale a do `python_version` de `[tool.mypy]`, o Python contra o qual o mypy confere o código. O `pandas-stubs` segue a série do pandas do lock: stubs de outra série descrevem outra API, e o piso (pandas 2.0) é conferido em execução pela perna `piso do pandas` do workflow `Testes`. O `rev` de todo repo de hook cuja ferramenta está no lock também é o do lock, para que `uv run <ferramenta>` rode a versão do hook; repo novo fora do lock reprova até entrar no extra `dev` ou, de propósito, na exceção do teste (hoje só o `pre-commit-hooks`). A régua de cada ferramenta tem uma fonte só, o `pyproject.toml` (o Ruff lê o `ruff.toml`, que o estende), e `uv run <ferramenta>` dá o mesmo resultado que o hook:
   - hook de ferramenta sem args de régua (tamanho de linha, `ignore`, `select`) e com `args` declarados, mesmo vazios (o Ruff leva só `--fix`), para os args padrão do manifesto do repo não valerem;
   - o hook do Ruff não filtra arquivos, como o `uv run ruff check` sem caminhos; o que fica de fora sai pelo `extend-exclude`;
   - o hook do pylint instala a mesma lista do mypy (âncora YAML `bibliotecas_do_projeto`), porque a inferência do pylint muda sem as bibliotecas do projeto (campos de modelo pydantic, por exemplo); a lista fixa também as dependências do próprio pylint no `uv.lock` (`astroid`, `isort`...), que o hook instalaria na versão mais nova (em 01/12/2026, com o astroid 4.4.0 no hook e o 4.3.4 no lock, a mesma supressão era necessária num e inútil no outro); o par é `uv run pylint src scripts`;
   - as regras de espaço e linha em branco do pycodestyle (`E1`, `E2`, `E3`, `E502` e `W391`) ainda são preview no Ruff e entram pelo código exato, com `explicit-preview-rules`. O preview liga também o comportamento preview das regras estáveis; no Ruff 0.15.12 a contagem por regra é a mesma com e sem ele, e ao subir o Ruff essa conta se refaz. Ficam de fora as que o flake8 também não conferia: `E203`, que briga com a formatação de fatias, e `E226`, `E241` e `E242`, fora por padrão no pycodestyle. O `E231`, que o flake8 dispensava pelos falsos positivos em f-string no Python 3.12, entra.

   Limites conhecidos:
   - a versão do Python: o `uv run` usa o Python do `.venv`, o hook usa o do pre-commit, e o job `pre-commit` do CI usa o 3.12; mensagem que depende da versão (como `redefined-builtin` para um nome que vira builtin numa versão nova, caso do `sentinel` no 3.15) pode divergir entre máquinas; a saída é mudar o código (renomear), não suprimir;
   - o pylint reprova supressão inútil (`fail-on = ["useless-suppression"]` em `[tool.pylint.main]`): `# pylint: disable` que não suprime nada sai do código. Isso depende de todo subpacote de `src/juscraper/` ter `__init__.py`: sem ele, o pylint dá ao módulo que recebe sozinho, como no pre-commit, o nome do arquivo (o `core/http.py` virava o `http` da biblioteca padrão, com falsos positivos do astroid), e a supressão passa a ser necessária ou inútil conforme os arquivos que caem no mesmo processo.

   Confere: `tests/ci_workflows/test_workflows.py`, que aponta o hook a atualizar quando o lock sobe e reprova régua nos args e hook do pylint sem as bibliotecas do mypy.
4. **`# type: ignore` só com código e motivo.** O mypy exige o código (`ignore-without-code`, como em `# type: ignore[arg-type]`) e reprova o ignore que sobrou (`warn_unused_ignores`). Em `src/`, o motivo vai num comentário na linha de cima (ou logo depois do ignore, quando curto), e os casos aceitos são a lacuna de stub externo (item 5) e o desvio deliberado do próprio tipo: campo de schema que alarga o tipo herdado, entrada fora do tipo de propósito, atributo que as classes declaram sem base comum. Em `tests/`, o dublê no lugar do tipo real e a entrada inválida de propósito; o motivo fica implícito quando o `pytest.raises` ou o dublê o mostram. Tipo público mais estreito que a execução não é motivo de ignore: a anotação é que se corrige (item 6).
5. **Limites conhecidos dos stubs do pandas** (`pandas-stubs` 3.0), cada um com ignore e motivo no código (`git grep "type: ignore" src/`):
   - `None` numa lista de valores de coluna em `assign` (`core/lote.py`, `courts/tjsp/client.py`);
   - coluna de listas em `df[coluna] = [...]` (`courts/_trf/base.py`, `courts/trf3/client.py`);
   - `DataFrame.isetitem` com `Series` (`core/base.py`);
   - `pd.to_datetime` com `object` (`courts/tjmt/parse.py`).

   Ao subir o `pandas-stubs`, o `warn_unused_ignores` acusa o limite que deixou de existir. Fora do pandas, o único limite é o `verify` do `curl_cffi`, tipado só como `bool`, que recebe também o caminho de um bundle de CA (`core/tls_navegador.py`).
6. **Os tipos públicos aceitam o inteiro do numpy que a execução aceita.** O parâmetro que recebe inteiro do numpy por contrato (validado com `numbers.Integral`, como em `exigir_inteiro_positivo`, ou com teste de `np.int64`) é anotado `int | np.integer`: `paginas`, `RequestPolicy.max_retries`, os limites de captcha do TRF6, `max_renovacoes_falhas_seguidas` (TRFs e TJPE) e os códigos de decisão do TSE, que aceitam também o `float` de valor inteiro. `SupportsIndex` aceitaria `bool`, que esses parâmetros recusam. O parâmetro `float` já aceita `np.float64`, subclasse de `float`. Limites: o inteiro do numpy num parâmetro `float` (`timeout`, `base_backoff`) passa em execução, mas não no mypy, que promove `int` a `float` e não `np.integer` (converter com `float()`); e o campo validado só pelo pydantic, que no modo lax também converte `np.int64`, `"3"` e `3.0`, mantém o tipo canônico na assinatura.

**Iterar rápido.** O hook `mypy` em todos os arquivos leva cerca de 2 minutos; com dezenas de erros a corrigir, rodar no laço o `mypy` do próprio ambiente do hook (em `~/.cache/pre-commit/`), com `git ls-files '*.py' '*.pyi' | grep -v '^tests/.*/samples/'` e o `.mypy_cache` quente, que leva cerca de 6 s por rodada. O `pre-commit run mypy --all-files` fica para a conferência final e para depois de cada merge da `main`. Para não rodar o mypy duas vezes, `SKIP=mypy uv run pre-commit run --files <arquivos>` e depois `uv run pre-commit run mypy --all-files`.

## Complexidade de código (lizard + complexipy)

Complexidade é um eixo que o stack de lint do projeto (Ruff, pylint, mypy) **não cobre** — esses veem estilo e tipos. Medimos duas métricas **complementares**, porque elas pegam coisas diferentes e divergem na prática (ver tabela abaixo). Ambas entram no extra `[dev]`. Refs #307.

- **Complexidade ciclomática** (`lizard`, métrica CCN): conta caminhos independentes — começa em 1 e soma +1 por ponto de decisão (`if`, `for`, `while`, `except`, `and`, `or`, …). É um proxy de *testabilidade* (quantos casos cobrir). Não conta linhas nem aninhamento.
- **Complexidade cognitiva** (`complexipy`, métrica do SonarSource): conta o quão difícil é *entender* o código, com **penalidade por aninhamento** — um `if` dentro de `for` dentro de `if` custa mais que três `if` rasos.

Por que as duas: elas concordam nos extremos, mas divergem no meio. Código **plano com muitos ramos**, como uma sequência de tentativas encadeadas com `or` ou um `match/case`, é ciclomático-alto mas cognitivo-baixo, e continua legível. Uma cascata de `if/elif` não entra nesse caso: cada `elif` custa +1 nas duas métricas. Código **aninhado com poucos ramos** é o oposto. Os dois exemplos abaixo foram escritos para esta documentação e não vêm do `src`, para que os números não mudem a cada refatoração.

**(a) Plano com muitos ramos**, uma sequência de tentativas no mesmo nível:

```python
import re


def extrair_total_resultados(texto):
    """Tenta, em ordem, os formatos de contagem que cada tribunal usa."""
    achado = (
        re.search(r"(\d+) resultados? encontrados?", texto)
        or re.search(r"Total de registros: (\d+)", texto)
        or re.search(r"Exibindo \d+ a \d+ de (\d+)", texto)
        or re.search(r"Foram encontrados (\d+) documentos", texto)
        or re.search(r"(\d+) acórdãos", texto)
        or re.search(r"(\d+) decisões", texto)
        or re.search(r"Resultados: (\d+)", texto)
        or re.search(r"de um total de (\d+)", texto)
        or re.search(r"Quantidade: (\d+)", texto)
        or re.search(r"(\d+) processos", texto)
        or re.search(r"(\d+) itens", texto)
        or re.search(r"(\d+) registros", texto)
        or re.search(r"(\d+) julgados", texto)
        or re.search(r"(\d+) ementas", texto)
        or re.search(r"(\d+) sentenças", texto)
    )
    if achado is None:
        raise ValueError("nenhum formato de contagem reconhecido")
    return int(achado.group(1))
```

**(b) Aninhado com poucos ramos**, três pares de `for` e `if`, cada um dentro do anterior:

```python
def advogados_do_polo(processos, polo):
    """Lista os pares (processo, OAB) dos advogados de um polo."""
    oabs = []
    for processo in processos:
        if processo.get("partes"):
            for parte in processo["partes"]:
                if parte["polo"] == polo:
                    for advogado in parte.get("advogados", []):
                        if advogado.get("oab"):
                            oabs.append((processo["id_cnj"], advogado["oab"]))
    return oabs
```

| Exemplo | CCN (lizard) | Cognitivo (complexipy) | Leitura |
|---|---:|---:|---|
| (a) `extrair_total_resultados` | 16 | 2 | sequência plana, legível apesar do CCN; só o lizard pega |
| (b) `advogados_do_polo` | 7 | 21 | aninhada, só o cognitivo pega |

Números medidos com as versões fixadas no extra `[dev]`, lizard 1.23.0 e complexipy 6.0.1. Em (a), o lizard soma +1 por `or` e +1 pelo `if`, enquanto o complexipy conta a sequência de `or` uma vez só. Em (b), cada estrutura paga +1 mais a profundidade em que está: o `if` mais interno custa 6 sozinho, embora a função tenha só seis pontos de decisão.

### Diagnóstico sob demanda

```bash
uv run lizard src               # ciclomático (CCN) + NLOC + tokens + nº de params, por função
uv run complexipy -i -s desc src  # cognitivo por função, ordenado do maior para o menor
```

São as ferramentas a rodar antes de mexer num parser, para ver onde a dívida está concentrada — cada uma por uma lente.

### Gate de complexidade

```bash
uv run python scripts/check_complexity.py                   # contra origin/main
uv run python scripts/check_complexity.py --base-ref <ref>  # contra outra base
```

O gate roda no pre-commit, nos commits que tocam `src/`, e no workflow `Qualidade`, em todo PR e em push para a `main`. Ele aplica duas regras, com teto 15:

- **Ciclomática absoluta.** `lizard -C 15 -w src`: nenhuma função de `src/` passa de CCN 15. Não há lista de exceções: o gate passa ao Lizard uma lista branca vazia, para que um `whitelizard.txt` não valha, e reprova qualquer `#lizard forgive` em `src/`, porque o Lizard não tem opção que desligue essa diretiva.
- **Cognitiva por catraca.** `complexipy src -mx 15 --diff <base> --ratchet --no-ignore`: falha a função nova acima de 15 e a que passa de 15 ao mudar; a que já estava acima de 15 pode ficar igual ou melhorar, mas não piorar. `--no-ignore` desconsidera `# noqa: complexipy`. A dívida anterior ao gate continua aceita; a lista dela está no fechamento da #307.

A base é o ancestral comum de `HEAD` e da referência, como no gate de lint: num ramo atrás da `main`, comparar com a ponta dela atribuiria ao ramo, como piora, as melhorias que a `main` ganhou depois. No CI, o PR é comparado com `origin/<branch de destino>`, e o push para a `main`, com a ponta anterior. Arquivos de `src/` fora do Git ficam fora da medição, para que um rascunho local não reprove o pre-commit; um arquivo novo entra assim que vai para o índice.

O que o gate não distingue ou não mede:

- **Renomear ou mover função acima de 15 conta como função nova.** O Complexipy identifica a função pelo arquivo e pelo nome, então a renomeação aparece como remoção mais função nova com a mesma nota. A saída é trazê-la para até 15 no mesmo PR.
- **Funções de mesmo nome no mesmo arquivo se confundem no diff**, como o getter e o setter de uma property. `BaseScraper::download_path` é um caso: a saída de toda falha traz a linha `REGRESSED src/juscraper/core/base.py::BaseScraper::download_path 0 → 6`, que não indica piora. Se o getter de uma property passar de 15, o gate pode reprovar um PR que não a tocou.
- **Código fora de função não é medido** pelas duas ferramentas: o nível do módulo, o corpo de classe e um `lambda` no nível do módulo. O Complexipy 6.0.1 também não mede métodos de classe aninhada dentro de outra classe.

As versões do Lizard e do Complexipy são fixas no extra `[dev]` e no hook do pre-commit, e `tests/complexity_gate` reprova se as duas divergirem. Refs #101, #307.

### Semgrep

O job `semgrep` do workflow `Qualidade` roda as regras `p/python` e `p/security-audit` com `--baseline-commit`, contra a mesma base do gate de complexidade. Ele analisa só os arquivos que mudaram desde a base e reprova o achado que não encontra nela. Os 6 achados que já estão em `src/` ficam aceitos: 1 `jwt-none-alg` e 1 `unverified-jwt-decode` em `core/auth.py`, e 4 `logger-credential-disclosure`. A triagem de junho, na #101, contou 6 desses tipos; os 2 de log a mais estão em `_pdpj_sso/mixin.py`, código de 30/09, e registram a exceção e o caminho do cache, e não o token. O `ler_exp` de `_pdpj_sso/credencial.py` lê o JWT sem conferir a assinatura de propósito (só o `exp`, para decidir quando renovar) e leva `# nosemgrep` na linha do `options=`, onde o Semgrep aponta o achado, com a regra e o motivo no comentário acima (o id da regra não cabe na linha de 120 colunas, e na linha de cima o Ruff lê o `nosemgrep: <regra>` como código comentado, `ERA001`): a #926 tirou dele o `algorithms` sem efeito, que era o segundo `jwt-none-alg`, e a linha mudada voltou a ser achado novo. `# nosemgrep` vale só para exceção deliberada como essa, com o código da regra e o motivo.

O Semgrep reconhece um achado da base pelo trecho de código, e não pelo que ele faz. Por isso mover para outro arquivo uma função que já tinha achado, ou só quebrar em várias linhas o trecho de um achado antigo, aparece como achado novo e reprova. No sentido contrário, uma mudança que passa a levar um segredo para dentro de uma linha de log antiga, sem alterar a linha, não aparece. A versão do Semgrep é fixa no workflow, e `--metrics=off` não manda métricas de uso. Para rodar localmente:

```bash
uvx --python 3.12 semgrep==1.180.0 scan --config p/python --config p/security-audit --metrics=off --error --baseline-commit "$(git merge-base HEAD origin/main)" src
```

## Adding a new tribunal

Todo raspador novo em `src/juscraper/courts/<xx>/` ou `src/juscraper/aggregators/<xx>/` deve entrar acompanhado de **pelo menos um teste de contrato** por método público (`cjsg`, `cjpg`, `cpopg`, `cposg`, `listar_processos`, etc.). O PR fica bloqueado sem isso.

Checklist obrigatória para o PR que adiciona o raspador:

1. **Script de captura** em `tests/fixtures/capture/<xx>.py` que **sempre** exercita o scraper contra o backend real do tribunal e salva as respostas cruas em `tests/<xx>/samples/<endpoint>/<cenario>.<ext>`. Nunca sintetizar samples a mão — o shape do backend é a fonte da verdade do contrato, não adivinhação. Se o backend estiver indisponível no momento, documentar e abrir issue separada em vez de mockar campos. Mínimo de 3 cenários por endpoint: typical, sem resultados, página única. Saneamento pós-captura (truncar Base64, remover highlights de Elasticsearch, etc.) é OK e fica dentro do próprio script — ver `tests/fixtures/capture/tjrs.py` como referência.
2. **Samples commitados** em `tests/<xx>/samples/<endpoint>/`. Convenção: `results_normal.html`, `single_page.html`, `no_results.html`, `results_normal_page_NN.html` para multi-página.
3. **Teste de contrato** em `tests/<xx>/test_<endpoint>_contract.py` seguindo o padrão:
   - `@responses.activate` decorator.
   - `mocker.patch("time.sleep")` em toda função/classe com paginação.
   - `responses.add(..., body=load_sample_bytes("<xx>", "<endpoint>/<cenario>.<ext>"))` para cada request esperado.
   - Matcher de payload sempre que possível:
     - `urlencoded_params_matcher(..., allow_blank=True)` para POST form (eSAJ manda campos vazios).
     - `json_params_matcher(...)` para POST JSON/GraphQL.
     - `query_param_matcher(...)` para GETs. Filtrar `None` antes de passar (requests remove Nones do URL).
   - Assertiva de schema via **subset**: `{"col_a", "col_b"} <= set(df.columns)`. Nunca igualdade.
   - Pelo menos 3 cenários: typical, empty (quando o parser aceita), edge (paginação).
4. **Pydantic schema** de Input em `src/juscraper/courts/<xx>/schemas.py` ou no diretório compartilhado da família, com `extra="forbid"`. Escolher a base pelo tipo de endpoint em **Schemas pydantic** e declarar apenas filtros aceitos pelo método público.
5. **Teste de schema** em `tests/<xx>/test_<endpoint>_schema_contract.py` ou em `tests/schemas/`: validar parâmetros documentados, defaults e rejeição de valores fora do domínio. A instanciação direta do modelo rejeita kwargs desconhecidos com `ValidationError`; o contrato do método público deve conferir a conversão para `TypeError` quando todos os erros são `extra_forbidden`.
6. **Teste de propagação de filtros** em `tests/<xx>/test_<endpoint>_filters_contract.py`: chama o método público passando **todos** os filtros simultaneamente e o matcher (`urlencoded_params_matcher`/`json_params_matcher`/`query_param_matcher`) confirma que cada filtro chegou no body/params. Fecha o gap onde o happy-path com filtros vazios não detecta uma quebra de propagação.
7. **Nomes antigos recusados** no `test_<endpoint>_filters_contract.py`: os aliases de busca e de data removidos na 0.7.0 (`query`, `termo`, `data_inicio`, `data_fim`, `data_julgamento_de`/`_ate`, `data_publicacao_de`/`_ate`) levantam `TypeError` pelo schema: um teste por método público passa todos de uma vez, `assert_unknown_kwarg_raises(metodo, [*ALIASES_REMOVIDOS, ...])` (`tests/_helpers.py`), como em `tests/tjrn/test_cjsg_filters_contract.py`. Parâmetro só nomeado entra em `_METODOS_SO_NOMEADOS` de `tests/test_deprecacao.py`. Alias deprecado próprio do endpoint, enquanto existir, leva um teste do `DeprecationWarning` e de que o valor chega ao body/params como o canônico.
8. **Sem `@pytest.mark.integration`** no contrato. O teste ao vivo de cada endpoint público vai em `tests/<xx>/test_<endpoint>_integration.py`, ou o endpoint entra em `SEM_INTEGRACAO` com o motivo (ver **Estado-alvo da integração e definição de pronto**).
9. **Sem dependência de rede, relógio ou TLS real**. Adapter TLS custom: testar só montagem (`isinstance`).
10. **Fluxos multi-step com ordem obrigatória** usam `responses.registries.OrderedRegistry`.
11. **Captchas, tokens dinâmicos e libs externas** (`txtcaptcha`, `browser_cookie3`) são **mockados** — nunca invocados. O `txtcaptcha` vem da fixture `txtcaptcha_falso` (`tests/conftest.py`); para os demais lazy imports ausentes das deps, injetar fakes via `mocker.patch.dict(sys.modules, ...)`.
12. **Entry no CHANGELOG** em `[Unreleased]/Added`, sob o `####` da família do raspador (ou em `Demais tribunais`, `Núcleo`), consolidando o mesmo efeito numa só entrada. O workflow `Changelog` reprova o PR que muda `src/juscraper/` sem tocar o `CHANGELOG.md`. Mudança sem efeito público (refatoração interna, teste, tooling) passa com a etiqueta `sem-changelog`; em PR de fork, quem aplica a etiqueta é um mantenedor.
13. **Payload builders públicos** em `courts/<xx>/download.py` sempre que o script de captura precisar reusar o dict/body enviado ao backend. Extrair como função de nome público (`build_<endpoint>_payload` — **sem underscore inicial**) + constante da URL base (`BASE_URL`, `RESULTS_PER_PAGE`, etc.). O script em `tests/fixtures/capture/<xx>.py` importa esses helpers em vez de redefinir o payload inline — qualquer mudança no scraper quebra a captura, evitando drift silencioso. `tests/test_capture_drift.py` reprova o script que não importa do pacote do raspador (ou de uma família que ele herda), não chama `jus.scraper("<sigla>")` nem usa um helper de captura de `_util` (`capture_*`, `make_*`, `fetch_*`), e o script cujo nome não é `<sigla>.py` ou `<sigla>_<endpoint>.py`. Helpers privados (`_`) em módulos de download ficam reservados para lógica interna não reusada pelo capture script.
14. **Base recomendada: `juscraper.core.http.HTTPScraper`** (em vez de `BaseScraper` direto) para raspadores **novos**. Ela cria `self.session = requests.Session()`, expõe o hook `_configure_session(session)` (mesmo contrato do `EsajSearchScraper`), oferece `_request_with_retry(method, url, *, session=None, max_retries=3)` com backoff exponencial para 429/5xx + respeito a `Retry-After` numérico, e centraliza a validação de `session=` (resolve #185). Tribunais existentes ainda em `BaseScraper` migram pelas Fases 1-4 do refactor #194 — tribunais novos já podem (e devem) herdar de `HTTPScraper`.
15. **Tabela de cobertura** do `README.md` e de `docs/index.qmd`: rodar `uv run python scripts/tabela_cobertura.py`, que a deriva de `juscraper._SCRAPERS` e dos métodos de cada classe. Vale também quando um endpoint passa de stub a implementado, ou o contrário; `tests/test_tabela_cobertura.py` reprova enquanto a tabela divergir do código.
16. **Página na referência da API**: incluir a classe na seção de raspadores de `quartodoc.sections` em `docs/_quarto.yml`. As duas seções de raspadores declaram `include_inherited: true` nas `options`, para que a página traga também o que a classe herda de outra classe do pacote (a família `_esaj/` ou `_trf/`, um mixin como o de `_pdpj_sso/`); sem isso, a página omite os herdados e o `quartodoc build` passa assim mesmo. `tests/test_docs_referencia.py` reprova raspador de `juscraper._SCRAPERS` sem página ou com herdados omitidos; os métodos de `juscraper.core` o teste não exige.

## Falhas HTTP, falhas por linha e coleta parcial

O comportamento visível a quem usa a biblioteca está em `docs/api-conventions.qmd` > **Per-row failures** e **Rate limiting and retry behaviour**. O contrato de cada peça está nas docstrings de `RequestPolicy` e `RETRYABLE_STATUSES` (`src/juscraper/core/http.py`), de `src/juscraper/core/failures.py` e de `ColetaParcialError` (`src/juscraper/core/exceptions.py`). Esta seção reúne as regras para quem escreve ou altera um raspador.

### Política HTTP por perfil

- Declarar timeout, tentativas, backoff, `Retry-After`, status retentáveis e exigência de JSON em `RequestPolicy`, nos `perfis_http` do raspador, quando mais de um endpoint da família compartilha o comportamento; as chamadas escolhem o perfil com `perfil=`. O core limita as esperas (`max_backoff` e `max_retry_after`).
- **Retry de rede** (`retry_on_timeout`/`retry_on_connection_error`): desligado no padrão do core. Ligar por perfil só no raspador cujo portal derruba conexões ou trava respostas, com contrato que simule a falha (ex.: `FALHAS_DE_REDE` em `tests/tjmg/_helpers.py`). O motivo está na docstring de `RequestPolicy`.
- **Conexão keep-alive fechada pelo servidor:** o `HTTPScraper._send_once` já repete uma vez, na hora e sem gastar tentativa, o GET ou HEAD que cai porque o servidor fechou a conexão reaproveitada (formato reconhecido em `core/http.py::conexao_fechada_pelo_servidor`). Não ligar `retry_on_connection_error` só por essa queda em perfil de GET. POST não é repetido (#440): o perfil de POST cujo portal derruba a conexão reaproveitada liga `retry_on_connection_error`, como o `cjsg` do TJSC. Contratos em `tests/core/test_http.py` (`test_corrida_do_keep_alive_real_e_repetida_na_hora` e vizinhos); em teste de raspador, simular a queda com `tests/_helpers.py::queda_do_keep_alive`, porque `requests.ConnectionError("...")` só com texto não ganha a repetição.
- O core inclui o 403 entre os status retentáveis por causa do WAF intermitente do eSAJ. PDPJ e JusBR o retiram dos perfis porque lá o 403 pode negar acesso a um recurso.
- `expect_json=True` só vale para resposta de sucesso que obrigatoriamente contém JSON. JusBR retenta 200 vazio ou inválido no perfil `listagem`; PDPJ valida a forma no endpoint e falha na primeira resposta inválida, preservando `InvalidJSONResponseError`, porque seus documentos podem ser texto ou binário. Os perfis que já exigem JSON aparecem numa busca por `expect_json=True` em `src/`.

### Corpo JSON

Área fechada em 01/12/2026, depois de #843, #844, #851, #936 e do PR que distinguiu o JSON fora da forma. Mudança nela confere a lista abaixo, e cada item diz o que o confere. O que não está na lista nem em **Limites conhecidos do corpo JSON** não é pendência da área, e a revisão não abre sessão nova nela, salvo por bug.

1. **Leitura só pelos helpers** de `core/parse_utils.py`, nunca com `.json()` cru, que solta `requests.JSONDecodeError` sem URL nem corpo quando um 200 traz HTML (manutenção, proxy, WAF), nem com `json.loads(resp.text)` ou comparação do texto do corpo. Confere: `test_json_cru_so_nos_helpers` (`tests/core/test_leitura_json.py`, gate de AST, com a lista `PERMITIDOS`).
   - `exigir_json(resp, forma, url=...)`: o corpo que precisa ser JSON, sem nova tentativa. `forma` (`dict`, `list`, `bool`) é o tipo exigido do topo; sem ela, qualquer JSON passa.
   - `corpo_json(resp)`: devolve `None` no lugar do que não é JSON. Serve à conferência da página por `exigir_pagina`, que levanta `PaginaInesperadaError` com tribunal, página e URL, e ao corpo opcional, como a mensagem de um 403 ou de um 404.
2. **Dois tipos de falha, o mesmo erro.** Os dois saem `InvalidJSONResponseError`, com `url`, `status_code`, `attempts`, `content_type` e `snippet` (os primeiros `TRECHO_DO_CORPO` caracteres do corpo), e a mensagem diz qual dos dois aconteceu. Confere: `tests/core/test_exceptions.py` (as duas mensagens), `tests/core/test_leitura_json.py` (`exigir_json` nos dois casos) e, nos raspadores, `tests/test_contrato_corpo_nao_json.py`, `tests/pdpj/test_pdpj_failure_contract.py` e `tests/jusbr/test_download_granular.py`.
   - **O corpo não é JSON** (HTML, vazio, texto): "Resposta sem JSON válido em {url} após N tentativa(s) (status ..., content-type ...). Início do corpo: ...", com `forma_errada=False`. Sai do `expect_json` e de `exigir_json`, que encadeia o `JSONDecodeError` em `__cause__`, ambos por `InvalidJSONResponseError.da_resposta(resp)`.
   - **O corpo é JSON, mas fora da forma que o endpoint usa** (lista no lugar de objeto, objeto sem a chave esperada, item que não é objeto, escalar fora do domínio): "Resposta JSON fora da forma esperada em {url} ...", com o mesmo contexto e `forma_errada=True`. Quem lê procura a mudança de contrato da API, e não um corpo quebrado. Sai de `exigir_json(resp, forma)`, quando o topo é de outro tipo, e de `InvalidJSONResponseError.fora_da_forma(resp)`, que o raspador chama para a forma interna depois de ler o corpo.
3. **`da_resposta` só no núcleo.** O raspador lê o corpo com `exigir_json`, que já cuida do que não é JSON; o erro que ele levanta vem depois, sobre o JSON decodificado, e sai de `fora_da_forma`. `da_resposta` fica com o `expect_json` e com `exigir_json`. O raspador não chama o construtor com os argumentos posicionais, salvo a subclasse refeita do item 5. Confere: `test_da_resposta_so_no_nucleo` (gate de AST).
4. **`expect_json` contra `exigir_json`.** O perfil com `expect_json=True` retenta o 200 sem JSON e lê o corpo duas vezes, então convém onde a falha é transitória e o corpo é pequeno (buscas paginadas). Depois dele, ler com `exigir_json`, que confere a forma. Onde um 200 sem JSON não é transitório, ou o corpo é grande, basta `exigir_json`. O `expect_json` não confere a forma: o JSON fora da forma não é retentado. Confere: `test_corpo_que_nao_e_json_retenta_e_levanta_com_a_url` e `test_sem_expect_json_levanta_com_a_url_na_primeira` (`tests/test_contrato_corpo_nao_json.py`).
5. **Subclasse de tribunal com tipo publicado.** Só o tribunal que já publicou um tipo próprio de erro de resposta ganha subclasse, que herda dos dois tipos: `TJMTJSONInvalidoError(TJMTResponseError, InvalidJSONResponseError)`, em `courts/tjmt/download.py`. Ela é refeita do erro original com todos os atributos, inclusive `forma_errada=exc.forma_errada`, e com `from exc`; mensagem e pickle vêm de `InvalidJSONResponseError`. Confere: `tests/tjmt/test_cjsg_resposta_invalida_contract.py` (HTML e lista no topo, com os atributos e a mensagem iguais aos do erro original), o caso `tjmt` da lista no topo em `tests/test_contrato_corpo_nao_json.py` e os casos `tjmt-json` de `tests/core/test_exceptions.py`.
6. **Herança, cópia e `motivo_falha`.** `InvalidJSONResponseError` herda de `HTTPSemanticError` e de `ValueError`, como o `requests.JSONDecodeError` que substitui, e vira `json_invalido` em `motivo_falha` nos dois tipos de falha. Pickle e `copy` passam por `_RecriaSemInit`, sem o `__init__`; `forma_errada` tem default de classe `False`, para o pickle de antes do atributo. Confere: `test_erro_com_init_proprio_sobrevive_a_pickle_e_copy` e `test_json_invalido_de_pickle_antigo_nao_e_forma_errada` (`tests/core/test_exceptions.py`) e `tests/core/test_failures.py`.

#### Limites conhecidos do corpo JSON

O que fica fora da definição de pronto por decisão, com o motivo. A revisão não o reabre sem fato novo.

- **Página de busca fora da forma.** A página conferida por `exigir_pagina` (com `RespostaJson` ou o reconhecedor do raspador) que não tem a forma esperada sai `PaginaInesperadaError` (`resposta_inesperada`), e o envelope do TJMT sem `value.resultados` sai `TJMTResponseError`; não `InvalidJSONResponseError`. É a conferência de **Contagem de páginas e resultados em HTML** > **Conferência de cada resposta**, e juntá-las mudaria o `motivo_falha` publicado dessas buscas.
- **A mensagem não diz a forma esperada.** O começo do corpo mostra a forma que chegou, e o `Raises` da docstring do endpoint diz a esperada. Dizê-la na mensagem pediria um argumento a mais em cada chamada.
- **Cópia à mão no TJMT.** `TJMTJSONInvalidoError` repassa os atributos um a um, com o construtor conferido pelo mypy; atributo novo em `InvalidJSONResponseError` precisa entrar ali também, e o teste do item 5, que compara os atributos com os do erro original, reprova o que faltar.

### Falha por linha

- Nos lotes cujo contrato devolve uma linha por entrada, capturar `core.failures.EXCECOES_DE_FALHA_POR_LINHA`, preencher `motivo_falha` e emitir aviso agregado, mantendo as linhas anteriores no retorno normal. `ChunkedEncodingError` é falha de conexão; `ContentDecodingError` é resposta inesperada.
- Falha fora dessa lista e autenticação inválida propagam o erro. No HTTP 401 ou na falha de renovação SSO, PDPJ e JusBR anotam as falhas anteriores no erro, mas não oferecem nele as linhas já coletadas.
- O bloqueio anti-bot reconhecido pode virar linha de falha se o lote continuar. Não transformar JSON válido com envelope de erro, captcha ou página ausente em busca vazia.
- O aviso agregado explica o `nao_encontrado` pelo parâmetro `sinal_nao_encontrado` de `core/failures.py::avisar_falhas` (no lote de `core/lote.py`, o campo de mesmo nome de `DownloadEmLote`): o chamador passa o sinal da fonte que leu, sem ponto final, e o helper acrescenta `nao_encontrado: <sinal>.` logo depois da lista de falhas, antes da consequência, quando alguma falha termina nesse motivo. O raspador não monta essa frase nem recalcula os motivos para ela. O sinal do eSAJ, o mesmo no `cpopg` e no `cposg` do TJSP e no acórdão por processo, é `_esaj/processo.py::SINAL_NAO_ENCONTRADO`. Confere: `test_avisar_falhas_explica_o_nao_encontrado_com_o_sinal_do_chamador` e os contratos de aviso do TJSP, do TJMG, da PDPJ e do TJAC.
- O motivo de uma exceção sai só de `core/failures.py::motivo_falha_ou_inesperada`, que o lote chama em vez de testar o tipo do erro. Ela conhece, nesta ordem, a `ErroComMotivo` (`core/failures.py`), pelo atributo de classe `motivo`; o `CaptchaEsgotadoError`; e as `EXCECOES_DE_FALHA_POR_LINHA`. O resto sai `resposta_inesperada`, inclusive o que `motivo_falha` recusa. Herdam a `ErroComMotivo` o `ErroDeGravacaoError` (`erro_de_gravacao`) e as exceções de domínio dos raspadores: as indisponibilidades do acórdão e da pasta do eSAJ, o inteiro teor do TSE e o aviso de consultas simultâneas do TJSP. Exceção nova com motivo próprio herda a `ErroComMotivo` junto com a base que já tem (`ValueError`, `RuntimeError`) e define `motivo` com valor do vocabulário. A base de uma família (`AcordaoIndisponivelError`) deixa o `motivo` para cada subclasse e não é levantada; se for, sai o `resposta_inesperada` da `ErroComMotivo`, sem derrubar o lote. Os lotes de `core/lote.py` capturam toda `ErroComMotivo` em `_FALHAS_DA_LINHA`, sem lista por lote. Confere: `tests/test_falhas_fonte_unica.py` (o gate de AST, que reprova `isinstance(..., ErroDeGravacaoError)`, `except ErroDeGravacaoError` e a leitura de `motivo` do erro capturado fora de `core/failures.py`, e os gates da base), `tests/test_docs_motivos_falha.py` e `tests/core/test_lote.py`.
- **Peças baixadas com a consulta** (`download_pecas=True` no `cpopg` do TRF5 e do TJPE, família `_trf`, no `cpopg` e no `cposg` do TRF1 e do TRF3, família `_pje_api`). As duas famílias usam `core/pecas.py`: o resultado de cada CNJ é `ConsultaComPecas` (o `bruto` é o HTML do detalhe no `_trf` e os envelopes JSON no `_pje_api`); o laço das peças de um processo é `baixar_pecas`, a que a família passa, para cada peça, o id e a função que a pede (o caminho e o conteúdo, ou a falha da peça pulada); o erro ao pedir uma peça fica só nela, com o motivo da exceção; o bloqueio anti-bot e o erro ao gravar uma peça param as peças do processo por `encerrar_pecas`, que tira o motivo da exceção por `motivo_falha_ou_inesperada` (`bloqueio_anti_bot` ou `erro_de_gravacao`, o `ErroDeGravacaoError` de `gravar_arquivo`), e o aviso das peças que falharam sozinhas é `avisar_falhas_de_pecas`. Família nova com peças usa `baixar_pecas` e `avisar_falhas_de_pecas`, sem `try` próprio em volta do pedido da peça. Confere: os contratos de disco cheio e de pasta que não pode ser criada (`tests/trf1/test_cpopg_contract.py`, `tests/trf3/test_cpopg_pecas_contract.py`, `tests/tjpe/test_cpopg_contract.py`), `tests/core/test_pecas.py` e, em `tests/test_falhas_fonte_unica.py`, os gates de AST `test_erro_de_disco_sem_motivo_escrito_no_except` (nenhum `except` de `OSError`, de suas subclasses de arquivo ou de `ErroDeGravacaoError` escreve `MOTIVO_*` ou o literal de um motivo) e `test_pecas_encerradas_so_por_encerrar_pecas` (nenhuma função `*encerrar_pecas` nem `encerradas`, nomeado ou posicional, fora de `core/pecas.py`).
- **Colunas da linha não lida.** A linha de um CNJ que não foi lido (download que falhou, bruto que o parser recusa) ganha em `None` as colunas do detalhe por `core/failures.py::linha_com_colunas`, aplicada às linhas de `linhas_de_processos` (`_trf`, `_pje_api` e TRF6): sem isso, um lote sem nenhuma linha lida sairia sem as colunas (#442). O PDPJ usa a mesma função na linha de `cpopg` sem tramitação. Confere: `test_linha_nao_lida_preenchida_so_por_linha_com_colunas` (`tests/test_falhas_fonte_unica.py`, gate de AST que reprova `{**dict.fromkeys(...), ...}` fora de `core/failures.py`).
- O status de um `HTTPError` capturado se lê por `e_status(exc, *status)` de `core/failures.py`, ou por `status_http(exc)` quando o número entra na mensagem (o `e_token_invalido` é o caso do 401; um conjunto entra desempacotado, `e_status(exc, *RETRYABLE_STATUSES)`), e não por `exc.response.status_code` escrito à mão, que repete o teste da resposta ausente. Confere: `test_status_do_http_error_so_por_e_status` (`tests/test_falhas_fonte_unica.py`, gate de AST, que reprova fora de `core/failures.py` a leitura de `<x>.response.status_code` e de `getattr(getattr(<x>, "response"), "status_code")`).
- O `except` por linha do lote e o `except` por arquivo da leitura nomeiam uma constante, em vez de uma tupla escrita à mão: `_FALHAS_DA_LINHA` em `core/lote.py`, `FALHAS_DO_PROCESSO` no download do TJSP e `FALHAS_DE_LEITURA` (`_esaj/parse.py`: `OSError`, `ValueError` e `AttributeError`) na leitura do `cjsg` e do `cjpg` do eSAJ e do `cpopg` e do `cposg` do TJSP, e `FALHAS_DA_CONSULTA` (`tjmg/cposg_download.py`) no `cposg` do TJMG. Leitura por arquivo nova da família usa a mesma constante. Confere: `test_except_do_lote_usa_constante_e_nao_tupla_escrita_a_mao` (`tests/test_falhas_fonte_unica.py`, gate de AST); módulo novo de lote ou de leitura entra em `MODULOS_DO_EXCEPT_POR_LINHA`.

### Coleta de páginas

- Todo raspador do laço comum preserva as páginas já baixadas em `ColetaParcialError.resultado` pelo `ler_parcial=` de `baixar_paginas_pedidas`, obrigatório (**Seleção de páginas**). `ler_parcial` devolve o mesmo DataFrame que o método público devolveria com aquelas páginas: o parse do módulo e, quando o `cjsg` faz mais que parsear (TJDFT e TJMT montam a tabela; o TJPB filtra `data_julgamento`), a mesma etapa, numa função compartilhada ou aplicada a `.resultado` antes de relançar. O PDPJ, de cursor próprio, faz o mesmo no `_paginar`. O TJMG converte também a falha de uma lista da busca categorizada quando as anteriores já trouxeram páginas, e o TJTO acrescenta à mensagem o aviso do bloqueio do WAF.
- **A mesma regra com e sem divisão por data.** Com página já baixada, a falha vira `ColetaParcialError`, tenha a busca sido dividida por data ou não; sem página baixada, sobe como veio. `baixar_dividindo_por_data` (`_Coleta.levantar_parcial`) decide por haver página baixada, e não por `coleta.dividiu`: o portal sem índice de listas (TJBA, TJMT, TJPA, TJPB, TJRO pelo `baixar_com_teto`; ComunicaCNJ e Falcão direto) passa por ela também com a busca que cabe no teto, e antes perdia ali as páginas baixadas, enquanto o laço comum as guardava. A busca não dividida dá a mensagem do laço comum (`mensagem_de_coleta_parcial`, as páginas para `paginas=`) e `falhas=[(None, None, exc)]`; a dividida, o intervalo de datas que falta e a janela em `.falhas`. As duas passam por `levantar_coleta_parcial` (`utils/pagination/laco.py`), a mesma de `baixar_paginas_pedidas`: o parse do parcial que falha deixa subir a falha da página, com uma nota. Confere: `test_falha_na_busca_que_nao_foi_dividida_levanta_coleta_parcial_como_o_laco_comum` (`tests/utils/test_divisao_por_data.py`), `test_busca_abaixo_do_teto_com_auto_chunk_guarda_as_paginas_como_o_laco_comum` (`tests/test_contrato_paginas_explicitas.py` e ComunicaCNJ) e os contratos de `auto_chunk` do TJMT e do Falcão.
- `ColetaParcialError.resultado` é sempre um `DataFrame`, nos dois tipos de laço. No laço tabular (auto-chunk, divisão por data, aliases do DataJud), é a junção das tabelas das partes que passaram. No laço de páginas (`baixar_paginas_pedidas`, os laços próprios e os `*_download`, que no retorno completo devolvem as páginas brutas), é o que `ler_parcial` ou o parse do raspador leu nas páginas baixadas. Página bruta não vai no erro; a anotação de `ColetaParcialError.__init__` e de `ler_parcial` faz o hook do mypy reprovar outra coisa.
- **Erro original na mensagem.** A mensagem que cita a exceção de uma página, janela, lista ou busca (no `ColetaParcialError` ou numa nota do erro relançado) a descreve por `core/failures.py::descrever_erro(exc)`, o `repr` seguido das notas e sem o ponto final (a frase de quem chama o fecha), e não por `{exc!r}`, `repr(exc)` ou `{exc}`, que não mostram `__notes__`; a mensagem que repete outro `ColetaParcialError` pelo texto dele usa `texto_do_erro(parcial)` (TJPE, DataJud). As notas trazem o que o usuário precisa para continuar: a pasta que ficou com as páginas baixadas, as falhas anteriores ao 401 ou ao SSO, o item que o parse não leu. `resumir_falhas` recebe as entradas já formatadas e não muda. Confere: `test_excecao_na_mensagem_so_por_descrever_erro` (`tests/test_falhas_fonte_unica.py`, gate de AST, que reprova fora de `core/failures.py` o `!r` e o `repr` do nome de um `except ... as <erro>`, de um parâmetro anotado como exceção ou de `exc`, `erro`, `err`, `error`, `excecao` ou `erro_*` desempacotado num laço; o `{exc}` sem conversão não é conferido, porque o pacote o usa em `ValueError` de entrada inválida).
- **Leitura de diretório.** O arquivo baixado que o parser não lê não some em silêncio. No `cjsg` e no `cjpg` do eSAJ, uma página traz várias decisões e não há linha onde marcar a perdida: `_esaj/parse.py::ler_diretorio` lê todos os arquivos, levanta `ColetaParcialError` com as páginas lidas em `.resultado` e cada página perdida na mensagem e em `.falhas`, e `ValueError` quando nenhuma é lida. No `cpopg` e no `cposg` do TJSP, o arquivo perdido vira linha com `motivo_falha` (**Download cpopg e cposg do TJSP**). Leitor novo da família, de arquivo ou de pasta, usa `ler_arquivo_ou_diretorio` (que chama `ler_diretorio`), parametrizada pelo parser de um arquivo e pelas colunas da busca vazia. Confere: `TestCJSGParseManager` (`tests/_esaj/test_parse_granular.py`) e `tests/tjsp/test_cjpg_manager_granular.py`.
- **Pasta mantida na leitura que falha.** O método que baixa, lê e apaga a pasta de uma vez só a apaga depois da leitura que passa. Se a leitura levanta, a pasta fica, e o erro diz o caminho absoluto dela: sem isso, a mensagem citaria arquivos que não existem mais. No `cjsg` e no `cjpg` do eSAJ, o caminho vem da própria mensagem de `ler_diretorio`, que o auto-chunk repete por janela; `_esaj/base.py::_ler_e_apagar_pasta` só o põe numa nota (`add_note`) no erro que não o cita, e a interrupção da leitura (`KeyboardInterrupt`), que não perde página baixada, ainda apaga a pasta. O download que para depois de gravar alguma página, inclusive por interrupção, também deixa a pasta, com o caminho numa nota (`pasta_da_chamada` é um gerenciador de contexto): as páginas custaram pedidos ao portal. A pasta vazia sai. O auto-chunk põe as notas nos exemplos do resumo, por `descrever_erro` (**Erro original na mensagem**); a janela além dos três exemplos tem a nota em `.falhas`. A página é conferida antes de gravada, para a pasta mantida não guardar a página recusada. Para não ler nem apagar a pasta de outra chamada, cada chamada baixa numa pasta própria (`_esaj/download.py::pasta_da_chamada`, um `mkdtemp` dentro de `download_path`), como o `cpopg` e o `cposg` compostos do TJSP. Confere: `tests/_esaj/test_pasta_de_download.py`.
- O auto-chunk do eSAJ pode seguir após falhas múltiplas e registra cada uma em `.falhas`; ele e o DataJud podem levantar `ColetaParcialError` com resultado vazio.
- Só extrair laços de coleta para código comum quando dois portais tiverem o mesmo contrato de parada, ordem e dados parciais. O laço de páginas comum é `baixar_paginas_pedidas`; o laço próprio lê a seleção pelos helpers de **Seleção de páginas**.
- Toda página baixada passa pela conferência de **Contagem de páginas e resultados em HTML** > **Conferência de cada resposta** antes de entrar no resultado. O `PaginaInesperadaError` de `ConferenciaDePaginas.conferir` ou `exigir_pagina` é uma falha como a HTTP: no laço comum com `ler_parcial=` e no laço próprio, vai para o `ColetaParcialError` com as páginas anteriores, sem contrato novo.
- `PaginaInesperadaError` (`core/exceptions.py`) é a resposta 200 que não é a página esperada ou contradiz a contagem. Herda de `HTTPSemanticError`, `ValueError` e `RuntimeError`, os erros que esses caminhos levantavam antes, e vira `resposta_inesperada` em `motivo_falha`. Não entra em `EXCECOES_DE_FALHA_POR_LINHA`: quem converte em linha de falha usa `motivo_falha_ou_inesperada`.

### Recusa e bloqueio do portal

Regra: **a recusa e o bloqueio do portal chegam a quem usa a biblioteca com a mensagem do portal, e a recusa previsível sai antes da rede.** Sem ela, a busca recusada vira "página inesperada", "captcha expirado" ou busca vazia, e a página de bloqueio é repetida contra o WAF.

- **Critério exigido.** O portal que recusa a busca sem termo ou sem campo (formulário de volta com a mensagem de validação, envelope de erro, página só com a moldura, "nenhum documento" para a busca sem critério) tem a exigência conferida no `model_validator` do schema, por `exigir_algum_criterio(rotulo, exigencia, **criterios)` de `utils/params.py`. O `ValueError` sai como `ValidationError`, antes de qualquer requisição, com os parâmetros que bastam e o que o portal diz ou faz sem eles. Conta como critério só o que a sondagem mostrou bastar sozinho, e texto só com espaços conta como ausente (`informado`). Parâmetro não medido conta, para não recusar busca que o portal aceita (as datas no TJPE). O comentário do validador traz a data da sondagem.
- **Recusa que chega mesmo assim.** Reconhecer a página de recusa pela marca do tribunal (o seletor ou a chave da mensagem fica no módulo dele) e levantar `BuscaRecusadaError(mensagem_do_portal, tribunal=, etapa=)`, de `core/exceptions.py`, antes da conferência genérica, que diria só que a página é inesperada. A classe herda de `PaginaInesperadaError` e segue o mesmo caminho na coleta. A recusa que vem com status de erro e envelope JSON (Falcão, 403 e 400 com `userMessage`; STF, 403 com `detail`) é reconhecida no `on_response=` da requisição; quando o erro de antes era `requests.HTTPError`, a subclasse herda também dele e guarda a resposta em `.response` (`BuscaRecusadaPeloBackendError` do Falcão), para o `except` de quem já o capturava continuar valendo. Ficam fora da mensagem os textos internos do servidor, como a pilha de chamadas que o TJAP manda em `detalhe`, que continua no atributo. O wrapper que relança a página inesperada com outra mensagem (o `cjpg` do eSAJ, que grava o HTML de depuração) deixa a recusa passar como veio. Portal que devolve o formulário sem mensagem (TJRJ, cujo aviso só existe no JavaScript do navegador) fica só com a conferência do schema.
- **Bloqueio.** A página de bloqueio do WAF ou do bot manager servida com HTTP 200 ("Página Bloqueada" do TJRO, "Request Rejected" do STM) é reconhecida no `on_response=` da requisição e levanta `BotChallengeBlockedError` com o texto da página e a referência que ela mostra, sem nova tentativa: o perfil com `expect_json=True` repetiria o pedido ao WAF. O 403 da Akamai (`Access Denied` e a página do sensor de bot) e os cabeçalhos de navegador que ela exige ficam em `core/anti_bot.py` (`check_bot_challenge`, `guarda_akamai`, `BROWSER_HEADERS`), e o desafio do AWS WAF em `core/waf.py`. A detecção que mais de uma família ou tribunal usa vai para o `core/`: nenhum raspador importa nome privado de outra família ou tribunal (`tests/test_imports_entre_raspadores.py`).
- **Parse.** O `*_parse` público levanta sobre a página de recusa, bloqueio ou erro o mesmo erro que o download (no `cpopg`, falha da linha com aviso), com a marca no `parse.py` do tribunal, que o download importa; a amostra fica em `Leitura.ignorar` com o motivo `PARSER_LEVANTA`, que `test_pagina_de_erro_levanta_no_parser` confere, ou diz por que não chega ao parser.
- **Sample.** Cada página de recusa ou de bloqueio é gravada pelo script de captura do tribunal, que a confere como o raspador antes de gravar, e entra em `Leitura.ignorar` de `tests/schemas/test_output_columns.py`. Quando o schema recusa a busca, a captura chama a função de download do módulo.
- **Guarda.** `tests/test_busca_sem_criterio.py` chama cada endpoint de busca com `pesquisa` (os `Input*` de `tests/schemas/_registro.py`) só com espaços, sem outro critério e com a rede bloqueada, e exige `ValueError` sem requisição. Ficam de fora os endpoints de `ACEITA_SEM_CRITERIO`, com a sondagem que mostrou o portal buscando sem critério, e os de `SEM_SONDAGEM`, com o motivo. Endpoint novo que vai à rede reprova até ser classificado.

### Sessão validada por captcha ou token

Regra: **o endpoint que depende de sessão validada trata a expiração no próprio pedido.** Sem isso, a expiração no meio do lote vira falha de cada linha seguinte ou página perdida, e o raspador parece quebrado só em parte do dia.

- **TJMG.** Os dois portais validam o mesmo captcha (`captcha.svl` e a ação DWR `ValidacaoCaptchaAction.isCaptchaValid`) e respondem HTTP 401 quando a validação expirou ou ainda não foi feita. O pedido passa por `tjmg/captcha.py::repetir_revalidando`, que no 401 resolve o captcha de novo e repete, até duas vezes; depois, o 401 propaga como o erro HTTP que é. O que muda entre os portais fica em `PortalCaptcha`: o `cjsg` (`www5`, DWR 2, `httpSessionId` no corpo) e o `cposg` (`www4`, DWR 3, `instanceId` no corpo, captcha só em parte do dia). No `cposg`, o captcha recusado nas três tentativas (`CaptchaEsgotadoError`) é falha do número, como as de transporte. Confere: `test_cjsg_revalida_captcha_quando_sessao_expira` e os testes de captcha de `tests/tjmg/test_cposg_contract.py`.
- **Captcha que falha sempre para o lote.** A validação vale para a sessão inteira, então falhas seguidas são pane geral (OCR errando sempre, corpo do DWR mudado, portal que ignora a validação), e cada página seguinte pagaria uma rodada completa em vão (no `cposg`, até 7 requisições: o 401, 3 imagens e 3 POSTs DWR). O lote para depois de 3 falhas seguidas, e o que falta sai sem requisição, com o mesmo aviso de falha dizendo que o lote parou. No `cjsg` do TJMG, o primeiro `CaptchaEsgotadoError` já interrompe a busca. No `cposg`, contam as páginas (resultado e partes, porque a validação não é por número), e conta como falha o captcha recusado e o 401 que persiste depois de captcha aceito; qualquer outro resultado zera a contagem (`cposg_download.py::_Lote`, limite em `MAX_FALHAS_DE_CAPTCHA_SEGUIDAS`, sem parâmetro). No TRF6, contam os CNJs com `captcha_esgotado`, e o limite é o parâmetro `max_captcha_esgotado_seguidos` (`trf6/client.py::_captcha_errando_sempre`). Os dois não dividem helper: o TRF6 percorre o lote por `consultar_em_lote` com um `motivo` por CNJ, e o `cposg` conta páginas, não números; nos dois, o que ficou sem consulta sai `captcha_esgotado`. Confere: os testes do disjuntor em `tests/tjmg/test_cposg_contract.py` e `tests/trf6/`.
- **Endpoint novo com sessão de captcha do TJMG** usa `repetir_revalidando` com o seu `PortalCaptcha` e ganha contrato com 401 seguido de sucesso, captcha recusado e 401 que persiste.
- **Limites conhecidos** (levantamento de 01/12/2026). O helper fica no pacote do TJMG porque nenhum outro tribunal repete "revalidar no 401":
  - TRF6 `cpopg` resolve o captcha a cada CNJ, numa busca nova, e não reaproveita sessão: não há o que expirar.
  - PDPJ renova o token pelo SSO antes de vencer (`_pdpj_sso/renovacao.py`), e JusBR não tem como renová-lo: nos dois, o 401 é token inválido e interrompe o lote (**Falha por linha**).
  - TJGO (Turnstile), TSE (token de captcha) e os portais com reCAPTCHA desligado no servidor (TJRJ, TJPE, TRF5) não têm sessão de captcha que o raspador valide.
  - A página do 401 do `cposg` não tem sample: o portal só pede o captcha em parte do dia (o 401 foi às 10h40 de 01/12/2026, e às 20h30 a consulta respondia sem captcha). `tests/fixtures/capture/tjmg_cposg.py` a grava em `resultado_nao_validado.html` quando roda nesse horário (e o arquivo entra então em `Leitura.ignorar`); o raspador lê só o status.
  - Sem o `txtcaptcha`, a `TxtcaptchaAusenteError` do `cposg` interrompe o lote quando o portal passa a pedir o captcha, e as linhas já baixadas se perdem, como no TRF6 e no 401 do PDPJ: nenhum número seguinte passaria, e o erro diz o que instalar.
- **Captcha de imagem** (em qualquer tribunal, com ou sem sessão) se lê por `decifrar_captcha(png, tribunal="TJMG", **opcoes)` de `core/captcha.py`, que grava a imagem num arquivo temporário seguro (#271) e o apaga depois. Sem o `txtcaptcha` (extra `[captcha]`), sai `TxtcaptchaAusenteError`, a mesma em todo tribunal e subclasse de `ExtraAusenteError` (**Extra opcional ausente**); quem precisa falhar antes de pedir a imagem chama antes `exigir_txtcaptcha(tribunal)`, como o TJMG. A leitura vazia sai `""`, que o raspador trata como código errado (regra na docstring de `decifrar_captcha`). Nos testes, o `txtcaptcha` falso é a fixture `txtcaptcha_falso`. Confere: `tests/core/test_captcha.py` (com o gate de AST que reprova importar o `txtcaptcha` fora de `core/captcha.py`).

### Extra opcional ausente

Regra: **o extra opcional ausente sai `ExtraAusenteError` (`core/exceptions.py`), com uma mensagem só.** Sem ela, cada import tardio escrevia o próprio `ImportError`, cada um num formato, e os lotes deixavam propagar qualquer `ImportError`.

- O import tardio do extra fica dentro de `with importando_extra(ExtraAusenteError(pacote, extra, uso=..., tribunal=..., complemento=...)):` (`core/exceptions.py`), a regra única entre extra ausente e instalação quebrada (`falta_o_pacote`): só a falta do pacote (`ModuleNotFoundError` dele ou de um submódulo) vira o `ExtraAusenteError`, com o original encadeado; o pacote instalado que não carrega sobe com o `ImportError` original, porque a mensagem mandaria instalar o que já está instalado. A mensagem diz quem precisou do pacote e o que instalar (`pip install 'juscraper[<extra>]'`); `complemento` acrescenta um passo da instalação (`playwright install chromium`) ou outro caminho sem o extra. A exceção é `ImportError`, com `name` igual ao pacote, então o `except ImportError` de quem a capturava continua valendo. Extra de um uso com tipo próprio publicado ganha subclasse, como `TxtcaptchaAusenteError` (que também é `RuntimeError`, o erro antigo do TJMG).
- O extra ausente não vira falha da linha: nenhuma consulta seguinte passaria. O lote (`consultar_processo`, as peças do TRF) o deixa propagar por `except ExtraAusenteError`; o `ImportError` que não é de extra segue as regras de **Falha por linha** (no PDPJ, que só registra como linha as `EXCECOES_DE_FALHA_POR_LINHA`, ele interrompe o lote). O WAF (`requisitar_com_renovacao`) deixa subir qualquer `ImportError` de `renovar`, por `except ImportError: raise`: nem o extra ausente nem a instalação quebrada são bloqueio do portal, e não viram `WafChallengeError`. A retomada (`_NAO_RESOLVE_REPETINDO`, em `utils/pagination/retomada.py`) trata o `ImportError` que interrompe a coleta como falha que repetir a chamada não resolve. Quem só pergunta se o extra carrega, para seguir sem ele (`tls_navegador_disponivel`, no `cjsg` do TRF3), usa `falta_o_pacote` e responde `False` também com a instalação quebrada, com um aviso que nomeia o erro.
- O extra serve a um recurso, não a um tribunal: o nome dele diz o que traz (`waf`, `tls`, `captcha`, `govbr`, `firefox`), e o extra antigo com nome de tribunal fica como alias (`stf = ["juscraper[waf]"]`, `tjmg = ["juscraper[captcha]"]`).
- Nos testes, o extra ausente se simula com a fixture `extra_ausente("playwright.sync_api")` (`tests/_extra_ausente.py`), e não com `None` posto à mão em `sys.modules`; no `txtcaptcha`, com `txtcaptcha_falso.ausente()`, que usa o mesmo helper. A instalação quebrada se simula com `simular_extra_quebrado(monkeypatch, "playwright")`, do mesmo arquivo.
- Confere: `tests/core/test_extra_ausente.py`. O gate de AST reprova em `src/` o `raise ImportError` escrito à mão e o `except ImportError` que não envolve um import, que não só repassa o erro ou que levanta o extra ausente fora de `importando_extra`. A tabela `PONTOS_DE_IMPORT` lista cada `with importando_extra` de `src/` e roda cada um com a dependência quebrada (sobe o `ImportError` original) e com o pacote ausente (sai `ExtraAusenteError`).

Definição de pronto da área (conferida em 07/12/2026):

- [x] Todo import tardio de extra opcional em `src/` passa por `importando_extra`: Playwright do WAF (`core/waf.py`) e do login gov.br (`aggregators/_pdpj_sso/login.py`), `curl_cffi` (`core/tls_navegador.py`) e `txtcaptcha` (`core/captcha.py`).
- [x] Nenhum `except ImportError` de `src/` troca o tipo do erro fora de `importando_extra`. Os demais repassam (WAF), acrescentam nota e relançam (`pyarrow` da retomada) ou respondem `False` com aviso (`tls_navegador_disponivel`).
- [x] A instalação quebrada sobe com o `ImportError` original em cada ponto de import, inclusive pelo WAF e pela retomada.
- [x] O CHANGELOG `[Unreleased]` descreve esse comportamento.

Limites conhecidos:

- O `auth_firefox` do JusBR (extra `[firefox]`) ainda levanta o `ImportError` antigo, à mão, e fica fora do gate; o PR #386 o reescreve.
- Um submódulo do próprio pacote que falta numa instalação corrompida (`ModuleNotFoundError` com `name` `playwright._impl...`) sai como extra ausente, com a mensagem de instalação; reinstalar o extra resolve, e o original fica em `__cause__`.
- Nos lotes do TRF1, TRF3, TRF5, TRF6 e TJPE e nas peças, a instalação quebrada vira `resposta_inesperada` em cada linha (ou peça), como as demais falhas inesperadas, em vez de interromper o lote; o motivo real fica no log. No TJPE, cada CNJ seguinte volta ao portal, recebe o desafio do WAF e tenta de novo o import (antes, o `WafChallengeError` encerrava o lote no primeiro). Essas linhas também levam a nota da retomada que manda repetir a chamada. Interromper o lote em qualquer `ImportError` mudaria a política de **Falha por linha** e fica para decisão própria.

### Download de PDF

Regra: **todo download de PDF passa pelos helpers de `core/download.py` e `core/lote.py`, sem checagem própria.** Sem ela, cada raspador tinha o seu prefixo (`%PDF` no eSAJ e no TSE, `%PDF-` no STM), os seus erros sem base comum e o seu rótulo de linha, que escrevia "nan" no aviso do lote do eSAJ.

- **Pedido e gravação.** `baixar_pdf(destino, pedir)`: o PDF que já está no destino (`pdf_ja_baixado`, o arquivo começa com `%PDF-`) volta sem chamar `pedir`, sem pedido nem espera; o vazio ou o que não começa com `%PDF-` (uma página HTML) é baixado de novo e gravado por `gravar_arquivo`. A espera entre pedidos (`IntervaloEntrePedidos`, `sleep_time`) fica dentro de `pedir`. Quando o destino só se conhece no meio do fluxo (o acórdão pela movimentação do eSAJ, cujo nome traz o documento escolhido), conferir `pdf_ja_baixado` antes dos pedidos da pasta e do PDF.
- **Conferência do corpo.** Só `tem_cabecalho_pdf(conteudo, inicio=0)` lê o cabeçalho (`INICIO_DO_PDF = b"%PDF-"`); o envelope do TSE passa a posição do PDF em `inicio`. A mensagem de erro (título da página, início do corpo) continua com o raspador.
- **Erros.** A resposta sem PDF é subclasse de `RespostaSemPdfError` (`core/download.py`, motivo `nao_pdf`) e o valor de entrada que não serve, de `EntradaInvalidaError` (`core/failures.py`, `ValueError`, motivo `entrada_invalida`). O raspador mantém o nome público dele como subclasse (`DocumentoNaoPdfError`, `InteiroTeorIndisponivelError`, `CodigoInvalidoError`), e `except` com o nome antigo continua valendo. A subclasse pode ter motivo próprio (a recusa passageira do TSE, `LimiteDeRequisicoesError`, sai `limite_de_requisicoes`): quem decide se pede de novo lê o `motivo`, e não a classe.
- **Rótulo da linha.** O `DownloadEmLote.rotulo` usa `rotulo_da_linha(linha, *colunas)` (`core/lote.py`), que pula a célula `None`, `NaN` ou vazia e escreve o `float` inteiro sem `.0`, em vez de `str(linha.coluna)`.
- **`diretorio`** é `str | Path | None` no método e no schema `Input*` (a `retomada=` valida o schema). Vale para todo método público que recebe `diretorio`, não só os de PDF: o schema herda `DiretorioMixin` (`juscraper.schemas`), sem redeclarar o campo, e `tests/schemas/test_diretorio_aceita_path.py` reprova o schema ou a assinatura que não aceitar `Path`.
- **Samples.** O PDF real e a resposta real sem PDF de cada raspador entram em `PDFS_REAIS` e `RESPOSTAS_SEM_PDF` de `tests/core/test_download.py`, gravados pelo script de captura do tribunal (escolher um PDF pequeno).
- Confere: `tests/core/test_download.py::test_nenhum_raspador_confere_o_pdf_por_conta_propria`, gate de AST que reprova a constante `b"%PDF..."` em outro módulo de `src/`; os scripts de captura também usam `tem_cabecalho_pdf`. Ficam de fora as peças do `cpopg`/`cposg` do `_pje_api` e do `_trf` (`core/pecas.py`), que conferem o `Content-Type` e gravam sem conferir o destino.

### Download cpopg e cposg do TJSP

Área fechada em 30/11/2026, depois de #835, #846, #849, #870, #880 e #883. Mudança nela confere a lista abaixo, e cada item diz o que o confere. O que não está na lista nem em **Limites conhecidos do download cpopg e cposg** não é pendência da área, e a revisão não abre sessão nova por item que já está lá.

1. **Um laço, o mesmo nos dois graus.** `cpopg_download_html` e `cposg_download_html` percorrem o lote por `tjsp/_falhas.py::baixar_processos` e refazem cada processo por `tjsp/_tentativas.py::com_novas_tentativas`. Confere: `tests/tjsp/test_download_processo_politica_contract.py`, em que cada caso roda nos dois graus.
2. **O que repete.** Até `TENTATIVAS` (5, em `_esaj/prazos.py`) tentativas por processo, cada uma com a busca refeita, porque é ela que reabre o processo na sessão do eSAJ. Repete o que `falha_passageira` aceita: status de `RETRYABLE_STATUSES` (403, 429, 500, 502, 503 e 504), `ConnectionError`, `Timeout`, `ChunkedEncodingError`, o aviso de consultas simultâneas (`ConsultaBloqueadaError`) e a página de outro tipo com HTTP 200 (`PaginaInesperadaError` da conferência da busca, do `show.do` e das movimentações). Confere: o contrato do item 1.
3. **Espera.** `sleep_time` entre as tentativas; depois do aviso de consultas simultâneas, `max(sleep_time, 1) * 2 ** n` (1, 2, 4 e 8 s com o default). Nenhuma espera depois da última tentativa. Fora dela, o cpopg pausa `sleep_time` antes da busca de cada processo que ainda não está na pasta, e o cposg, depois de cada processo, também do que falhou. Confere: os testes de pausa do contrato do item 1 e de `test_cposg_contract.py`.
4. **O que falha na hora.** Os demais status 4xx, `TooManyRedirects`, URL inválida e `ContentDecodingError`; a `MarcacaoInesperadaError` (`_esaj/processo.py`), página do tipo certo com marcação que o código não lê (busca sem link, link sem `processo.codigo`, listagem ou modal vazios, processo sem `cdProcesso`, cursor de movimentações que não avança); o `ValueError` do código impróprio para nome de arquivo; e o `OSError` de disco. Os documentos de um processo são gravados juntos, por `core/download.py::gravar_textos`, nos dois graus: o erro de disco não deixa parte deles na pasta. A busca "Não existem informações disponíveis" sai `nao_encontrado` sem nova tentativa. Confere: o contrato do item 1 e `tests/tjsp/test_cpopg_download_single_granular.py`.
5. **Exceção e `motivo_falha`.** `motivo_do_processo` lê o último erro (`__cause__` do `TentativasEsgotadasError`) quando as tentativas se esgotam e tira dele o motivo por `motivo_falha_ou_inesperada` (**Falha por linha**). Confere: o contrato do item 1.

   | Exceção | `motivo_falha` |
   | --- | --- |
   | `requests.HTTPError` | `http_<status>` |
   | `ConnectionError`, `ChunkedEncodingError` | `conexao` |
   | `Timeout` | `timeout` |
   | `ConsultaBloqueadaError` | `limite_de_requisicoes` |
   | `PaginaInesperadaError` (com a `MarcacaoInesperadaError`), outro `ValueError`, `ContentDecodingError`, `TooManyRedirects` e os demais `RequestException` | `resposta_inesperada` |
   | `ErroDeGravacaoError` (`core/download.py`), da gravação do processo ou de um PDF | `erro_de_gravacao` |
   | outro `OSError` que não é de `requests` (a leitura de um arquivo já salvo) | `resposta_inesperada` |
   | CNJ que não é texto com 20 dígitos | `entrada_invalida`, sem pedido |
   | busca sem informações | `nao_encontrado` |

6. **`except` por linha único.** O lote dos dois graus captura `FALHAS_DO_PROCESSO` (`OSError`, que inclui todo erro de `requests`, `ValueError` e `TentativasEsgotadasError`), mais larga que `EXCECOES_DE_FALHA_POR_LINHA` porque toda falha de pedido vira linha, como em `FALHAS_DE_TRANSPORTE`. O resto (`AttributeError`, `KeyError`, `TypeError`) é erro do raspador: propaga, depois de `registrar_falhas` gravar as falhas dos CNJs já tentados. A leitura dos dois graus captura `FALHAS_DE_LEITURA`, a mesma do `cjsg` e do `cjpg` do eSAJ. Confere: `test_except_do_lote_usa_constante_e_nao_tupla_escrita_a_mao` (gate de AST, em `tests/test_falhas_fonte_unica.py`) e `test_erro_do_raspador_propaga_depois_de_registrar_as_falhas`.
7. **Documento completo não é refeito.** A tentativa seguinte não pede de novo o documento que já saiu inteiro: no cpopg, o `show.do`, as movimentações e os PDFs; no cposg, as movimentações. Confere: `test_falha_parcial_repete_busca_sem_refazer_o_documento_completo` e `test_processo_refeito_nao_pede_de_novo_o_documento_do_incidente_ja_baixado`.
8. **Família eSAJ.** O critério de transporte (`_esaj/prazos.py::falha_de_transporte_passageira`) é o mesmo no cpopg, no cposg e no `cjpg` do eSAJ (TJSP e TJMS), que dá a página como perdida na primeira falha que não passa. Confere: `test_cjpg_pagina_com_falha_que_nao_passa_desiste_na_primeira_tentativa`.

#### Limites conhecidos do download cpopg e cposg

O que fica fora da definição de pronto por decisão, com o motivo. A revisão não o reabre sem fato novo, como um portal que muda ou um defeito medido.

- **`show.do` do cposg.** A nova tentativa do cposg pede de novo o `show.do` de cada incidente, porque `processos_da_busca` (compartilhada com o acórdão por processo do TJAC e do TJSP) busca e abre os processos numa chamada só. Só as movimentações já baixadas ficam.
- **Página de erro que não passa.** O eSAJ usa a mesma marcação (o formulário com `#mensagemRetorno`) para o erro passageiro ("Não foi possível executar esta operação") e para o permanente ("O tipo de pesquisa informado é inválido"), e os dois repetem cinco vezes. O raspador não envia o pedido que provoca o segundo; distinguir pelo texto quebraria na primeira mudança de redação.
- **Erro de disco.** Sai `erro_de_gravacao` e o lote segue, ao contrário de `core/lote.py`, que encerra o lote. Cada processo seguinte faz os pedidos e falha de novo ao gravar. Encerrar o lote exigiria marcar os CNJs restantes sem pedido, e o registro de falhas também é gravado em disco.
- **Leitura.** `FALHAS_DE_LEITURA` (`_esaj/parse.py`, a mesma de `ler_diretorio`, que lê as pastas do `cjsg` e do `cjpg` do eSAJ) mantém o `AttributeError`, o sinal usual da marcação que o parser do BeautifulSoup não lê, e deixa o `KeyError` e o `TypeError` propagarem; o arquivo que levanta uma delas no `cjsg` ou no `cjpg` vai para o `ColetaParcialError` (**Coleta de páginas** > **Leitura de diretório**).
- **`open.do` do cposg.** O status da página inicial não é conferido; só a falha de rede dela conta como tentativa.
- **Erro de TLS e de proxy.** `SSLError` e `ProxyError` herdam de `ConnectionError` e repetem como ela. O certificado recusado e o proxy mal configurado não passam, mas a conexão cortada no meio do handshake ("EOF occurred in violation of protocol") costuma passar, e o tipo não separa os casos.
- **Ritmo do eSAJ.** A espera fixa e o recuo do aviso de consultas simultâneas não se ajustam ao limite real do portal, que segue em aberto em #687.

### Consulta cposg do TJMG

Área fechada em 02/12/2026, depois de #947 (captcha no HTTP 401), #951 (o lote para pelo captcha) e da coluna `motivo_falha` com o aviso resumido. Mudança nela confere a lista abaixo, e cada item diz o que o confere (os testes estão em `tests/tjmg/test_cposg_contract.py`, salvo indicação). O que não está na lista nem em **Limites conhecidos do cposg do TJMG** não é pendência da área.

1. **Uma linha por número, com motivo.** O número sem recurso sai numa linha só com `id_cnj` e `motivo_falha`; o recurso lido, com `motivo_falha=None`. Confere: `test_cposg_single_returns_partes_and_advogados`, `test_cposg_not_found_keeps_id_cnj_row` e `test_cposg_warns_when_retries_exhausted`.
2. **Motivo da página.** A falha de cada página (`FALHAS_DA_CONSULTA`: as `FALHAS_DE_TRANSPORTE` e o `CaptchaEsgotadoError`) sai com o motivo de `motivo_falha_ou_inesperada`, e o lote segue. Confere, por motivo: `timeout` em `test_cposg_warns_when_retries_exhausted`; `retry_esgotado_500` em `test_cposg_500_persistente_no_resultado_nao_aborta_lote`; `captcha_esgotado` em `test_cposg_captcha_recusado_vira_falha_do_numero_sem_abortar_lote`; `http_401` (captcha aceito e 401 de novo) em `test_cposg_401_que_persiste_apos_revalidar_vira_falha_do_numero`.
3. **Página de resultado sem recurso.** Recurso é o bloco da página de resultado com a numeração única (`cposg_parse.py::_blocos_de_recurso`), a mesma regra no download e no parse, também para o link de partes que o download segue (`extract_partes_ids`). `motivo_do_resultado` lê a página que respondeu: "Nenhum processo encontrado" sai `nao_encontrado`; a página sem esse aviso e sem recurso, `resposta_inesperada`, sem pedido de partes. Antes, as duas saíam como número ausente, sem aviso. Confere: `test_cposg_not_found_keeps_id_cnj_row` e `test_cposg_resultado_sem_recurso_sai_resposta_inesperada` (o resultado real sem a numeração única, e o formulário real do `cjsg` no lugar do resultado).
4. **Página de partes.** A falha dela fica no recurso: `partes=None` e o motivo em `motivo_falha`, com os dados do recurso mantidos. `partes=None` com `motivo_falha=None` é recurso em segredo de justiça (`segredo_justica=True`), sem pedido de partes. Confere: `test_cposg_500_persistente_nas_partes_mantem_recurso` e `test_cposg_segredo_skips_partes_request`.
5. **Disjuntor do captcha.** Com o captcha falhando em `MAX_FALHAS_DE_CAPTCHA_SEGUIDAS` (3) páginas seguidas, o lote para, e cada página que falta, de resultado ou de partes, sai `captcha_esgotado` sem requisição, como no TRF6 (**Sessão validada por captcha ou token**). Confere: `test_cposg_falha_de_captcha_em_paginas_seguidas_para_o_lote`, `test_cposg_falhas_de_captcha_seguidas_contam_paginas_de_partes` e os dois testes de contagem zerada.
6. **Aviso.** Um único `UserWarning` no fim, por `core/failures.py::avisar_falhas`, aberto pelo método público (`TJMGScraper.cposg` ou `TJMGScraper.cposg_download`), atribuído ao código de quem chamou: a contagem, os `EXEMPLOS_NO_AVISO` primeiros (`processo <número>: <motivo>` ou `partes do recurso <número TJMG>: <motivo>`) e "e mais N". Quando o disjuntor dispara, diz que o lote parou e quantas páginas ficaram sem consulta. Com `nao_encontrado`, diz que o portal não tem o número (pelo `sinal_nao_encontrado` de **Falha por linha**), e só manda rodar de novo quando há outro motivo. Confere: `test_cposg_aviso_do_lote_que_parou_resume_os_numeros`, `test_cposg_not_found_keeps_id_cnj_row` e `test_cposg_aviso_de_falha_aponta_para_quem_chamou`.
7. **Do download ao parse.** Cada item do `cposg_download` traz `motivo_falha` (da página de resultado, também `nao_encontrado` e `resposta_inesperada`) e `motivo_falha_partes` (`{número TJMG: motivo}`, com as chaves de `partes`), além de `id_cnj`, `resultado` e `partes`, que não mudaram. O `cposg_parse` lê os dois e não avisa; com a página de resultado, o motivo sai dela (também no item gravado antes dessas chaves). Confere: `test_cposg_download_leva_os_motivos_e_o_parse_os_le` e `test_cposg_parse_le_item_sem_motivo_pela_pagina`.
8. **Schema e `except`.** `OutputCPOSGTJMG` declara `motivo_falha` (`tests/schemas/test_output_parity.py` e `test_output_columns.py`); o `except` por página nomeia `FALHAS_DA_CONSULTA` (`test_except_do_lote_usa_constante_e_nao_tupla_escrita_a_mao`, em `tests/test_falhas_fonte_unica.py`).

#### Limites conhecidos do cposg do TJMG

O que fica fora da definição de pronto por decisão, com o motivo. A revisão não o reabre sem fato novo.

- **Falha de transporte do captcha não para o lote.** A imagem (`captcha.svl`) ou a validação DWR que falham por transporte (5xx ou 403/429 até o fim das tentativas, timeout, conexão) saem com o motivo dessa falha (`retry_esgotado_<status>`, `timeout`, `conexao`), não contam para o disjuntor e zeram a contagem. Segue a regra das falhas de transporte, que não interrompem o lote (decisão de 02/12/2026): o disjuntor é para o captcha que o portal recusa, e o portal fora do ar já cobra as tentativas do perfil `"cposg"` em cada página. Confere: `test_cposg_falha_de_transporte_do_captcha_nao_para_o_lote`.
- **Bloqueio por 403 ou 429.** Sai `retry_esgotado_403`/`retry_esgotado_429` em cada página, e o lote segue até o fim, avisando só no fim, como as demais falhas de transporte.
- **Uma coluna de motivo por recurso.** Com o resultado lido, a linha do recurso guarda só o motivo da página de partes; não há página por recurso além dela.
- **Página de partes inesperada.** A página de partes que responde, mas não é a lista de partes, sai `partes=[]` e `motivo_falha=None`: não há sample de página de partes fora do formato, e recurso sem parte nenhuma não foi observado para servir de marca.
- **Sem `txtcaptcha`.** A `TxtcaptchaAusenteError` interrompe o lote, sem linhas (**Sessão validada por captcha ou token** > **Limites conhecidos**).

### Área STM

Área fechada em 07/12/2026, depois de #963, #985, #986, #988, #989, #990 e #992 e do PR de fechamento ("STM: fechar a área"). Cobre os métodos públicos de `STMScraper` (`src/juscraper/courts/stm/`): `cjsg` (com `cjsg_download` e `cjsg_parse`), `baixar_modais`, `baixar_inteiro_teor` e `baixar_inteiros_teores`, `listar_processos`, `movimentacoes`, `listar_sessoes` e `pautas` (cada um com `*_download` e `*_parse`). Mudança na área confere a lista abaixo, e cada item diz o que o confere (as guardas da área inteira estão em `tests/stm/test_area_guardas.py`). O que não está na lista nem em **Limites conhecidos do STM** não é pendência da área.

1. **Um caminho de pedido por destino.** Todo pedido à Consulta Judicial Unificada (as abas de jurisprudência e de processos e os modais) passa por `stm/download.py::baixar_pagina`, que confere a página do WAF no `on_response=` (antes da política de novas tentativas) e lê o corpo em UTF-8, que o modal não declara. O eproc de 2º grau, que não fica atrás do WAF, passa por `stm/sessoes_download.py::pedir_datatables`, com `exigir_json`. O PDF do inteiro teor, binário, passa por `STMScraper.baixar_inteiro_teor`. A query string de um modal sai de `download.py::build_modal_params(aba, uuid, doc_type)`. O portal da Consulta Judicial Unificada fecha a conexão ociosa perto de 5 s (medido em 07/12/2026). Os perfis dela (`cjsg`, `modais`, `processos` e `movimentacoes`, todos GET) não ligam `retry_on_connection_error`: a queda é coberta pelo core (ver **Conexão keep-alive fechada pelo servidor**; contrato `test_conexao_derrubada_pelo_portal_e_pedida_de_novo`). `PAUSA_ANTES_DA_SEGUNDA_RODADA` é de 10 s, longe desse limite. Confere: `test_todo_pedido_do_stm_passa_pelas_funcoes_de_pedido` (gate de AST).
2. **Páginas pelo laço comum.** `cjsg`, `listar_processos` e `listar_sessoes` paginam por `baixar_paginas_pedidas`, e cada página passa pela conferência de **Conferência de cada resposta**: a contagem das abas sai de `download.py::total_de_documentos` (o contador ou o aviso de busca vazia), a do eproc de `recordsTotal`. Confere: `test_cjsg_contract.py`, `test_processos_contract.py` e `test_sessoes_contract.py`.
3. **Lotes por item pelo laço comum.** `baixar_modais`, `movimentacoes` e `pautas` pedem um item por vez por `consultar_em_lote`; `baixar_inteiros_teores`, por `baixar_em_lote`. A falha de um item vai para o `motivo_falha` dele e para um único `UserWarning` no fim, e o lote segue; o bloqueio do WAF encerra o lote (os itens seguintes saem `bloqueio_anti_bot`, sem pedido; com `retomada=`, `ColetaParcialError`). Confere: os contratos de cada método.
4. **Entrada dos lotes.** O lote recebe um id ou uma coleção (a coluna do método de origem), e a célula vazia (`None`, `NaN`, `pd.NA`) vira `None`. O id fora da forma sai numa linha `entrada_invalida`, sem pedido: 32 dígitos hexadecimais, em minúsculas, no `id_documento` e no `id_processo` (`stm/lote.py::id_do_portal_valido`; o portal responde vazio ao id em maiúsculas), 30 dígitos no `id_sessao` (`id_sessao_valido`, no mesmo módulo). Só a entrada que não dá para ler (o DataFrame sem a coluna `id_documento`, `tipos` vazio ou desconhecido, kwarg desconhecido, o que não é id nem coleção) levanta, antes de qualquer pedido. Confere: `test_id_invalido_vira_linha_entrada_invalida_sem_pedido`.
5. **Resposta vazia em duas rodadas.** O portal responde vazio tanto ao item sem conteúdo (o modal vazio, o processo sem movimentação, a sessão sem pauta) quanto a uma falha passageira. Os três lotes (`baixar_modais`, `movimentacoes` e `pautas`) pedem em duas rodadas por `stm/lote.py::consultar_em_duas_rodadas`: a segunda, depois de `PAUSA_ANTES_DA_SEGUNDA_RODADA`, pede de novo o que veio vazio ou falhou por motivo passageiro, e recebe a consulta da primeira, para decidir com as duas respostas (o modal sem corpo nas duas sai `nao_encontrado`; o que veio com corpo numa delas existe e sai `vazio=True`). O motivo interno do vazio é `stm/lote.py::MOTIVO_RESPOSTA_VAZIA`, único lugar com o texto: vai só para o índice da pasta de `retomada`, que pede o item de novo na chamada seguinte; na tabela, o vazio sai sem `motivo_falha` (`vazio=True` nos modais e nas movimentações, sem linha nas pautas), num aviso à parte do das falhas. Confere: `test_resposta_vazia_so_tem_o_motivo_comum`, `test_resposta_vazia_e_pedida_de_novo_na_segunda_rodada` e `test_resposta_vazia_fica_na_pasta_para_a_retomada_pedir_de_novo`, parametrizados pelos três lotes.
6. **Retomada.** Todo método aceita `retomada=`. A unidade é a página em `cjsg`, `listar_processos` e `listar_sessoes`, e o item (o modal, o processo, a sessão, a linha do `cjsg`) nos lotes. A pasta guarda a impressão (sha256) da lista de ids (`id_processo` e `id_sessao` levam a marca `ImpressaoNaIdentidade`, e `baixar_modais` passa em `identidade=` a impressão dos pares `[id_documento, modais]`, por `impressao_dos_itens`) ou das linhas da tabela (`impressao_das_linhas`), e não a lista. Confere: `test_retomada_guarda_a_impressao_dos_ids_e_nao_a_lista` e os testes de retomada de cada método.
7. **Texto como o portal o mostra.** As aspas e os travessões que o portal põe no texto com os códigos do windows-1252, como controles C1 (`\x93`, `\x94`, `\x96`), saem como caracteres (`traduzir_c1_cp1252`) no `cjsg`, no `texto` dos modais, em `listar_processos` e nas movimentações. Nos dois últimos, o texto passa por `stm/parse.py::desfazer_windows_1252`, que desfaz antes o mojibake da origem (`desfazer_mojibake`), porque o controle C1 cru pode ser o segundo byte de um par (`GALVÃ\x83O`). O `html` dos modais fica como veio. O JSON do eproc não tem nem um nem outro (coleta de 05/12/2026). Confere: `test_nenhum_controle_c1_sai_nas_tabelas_dos_samples`, que lê todos os samples de todos os métodos pelas leituras de `tests/schemas/test_output_columns.py::LEITURAS` (sample novo cadastrado lá entra na guarda).
8. **Datas.** `DD/MM/AAAA` com a regra estrita de **Schemas pydantic** > **`BACKEND_DATE_FORMAT` é só formato de saída**: `ler_data_br` e `coerce_br_date_columns` para a data, `ler_data_hora_br` para a data com hora (`data_autuacao` dos processos, `data` das movimentações, `hora_prevista` e `hora_inicio` das sessões). As duas funções leem por `_data_e_hora_br`, uma cópia só. Confere: `tests/core/test_datas_br.py`.
9. **Página inesperada.** A página "Request Rejected" do WAF levanta `BotChallengeBlockedError` no download e no `*_parse` sobre página salva; o modal que vem como página inteira e o fragmento de movimentações fora da forma (o processo inteiro, e não parte dele) saem `resposta_inesperada`. Confere: os contratos de cada método.
10. **Samples, schemas e integração.** Cada formato lido tem sample real gravado por `tests/fixtures/capture/stm.py`, com o cenário descrito no `README.md` da pasta; cada método público tem `Input*` (e `Output*`) em `stm/schemas.py`, registrado em `tests/schemas/_registro.py`, e teste `integration` em `tests/stm/test_*_integration.py`.
11. **`outros_campos` sempre dicionário.** O que o portal traz sem coluna própria vai para `outros_campos`, e não some: em `listar_processos`, o rótulo novo da capa com a lista dos valores (`dict[str, list[str]]`, o rótulo repetido com todos); em `listar_sessoes` e `pautas`, as chaves novas do JSON com o valor como veio. Sem nada novo, e na linha de falha das pautas, é `{}`, nunca `None`. Confere: `test_rotulo_novo_da_capa_vai_para_outros_campos`, `test_processo_sem_rotulo_novo_tem_outros_campos_vazio`, `test_chave_nova_do_eproc_vai_para_outros_campos` e `test_erro_em_xml_na_pauta_vira_motivo`.

#### Limites conhecidos do STM

O que fica fora da definição de pronto por decisão, com o motivo. A revisão não o reabre sem fato novo.

- **Controles C1 sem caractere.** 0x81, 0x8D, 0x8F, 0x90 e 0x9D não têm caractere no windows-1252 e ficam como vieram (nas movimentações da coleta de 05/12/2026, cinco ocorrências, de `\x9d` e `\x81`).
- **Pausa sem pedido.** O laço comum espera `sleep_time` antes de cada item, também depois de um `entrada_invalida`, que não fez pedido (`core/failures.py::consultar_em_lote`, que vale para todos os raspadores).
- **Inteiro teor.** O PDF do inteiro teor (`stm/inteiro_teor.py`, `diretorio`, `conteudo_pdf`) segue a base comum de downloads de PDF, fora desta área.

## Seleção de páginas (`paginas`)

O contrato de `paginas` explícito: a página repetida é baixada uma vez só, na posição em que aparece primeiro, e o passo do `range` é respeitado. Quando o portal informa o total, a página além dele também não é pedida e sai num aviso só no logger do tribunal (`juscraper.<sigla>`), e o `range` não é percorrido (`paginas=range(1, 10**7)` custa o mesmo que `range(1, 8)`). Sem o total (TJAP) ou com cursor que só avança (PDPJ e DataJud, que devolvem só as páginas pedidas), a seleção é percorrida até a maior página pedida, sem esse aviso. No portal com teto de resultados (TJBA, TJMT, TJPA, TJPB, TJRO e Falcão), a página pedida além do teto levanta `ValueError` antes de qualquer requisição.

O raspador recebe a seleção de `PaginasMixin.paginas_normalizadas` como `Paginas | None` (`src/juscraper/utils/pagination/selecao.py`). `Paginas` é opaca: não tem `__iter__`, `__len__`, índice nem `in`, e o laço, `max`, `list` ou `.start` escritos à mão são erro no mypy e `TypeError` ao rodar, que os contratos com `paginas` explícito pegam. O contrato mora nos helpers do pacote `utils/pagination/`, que leem o interior só por `selecao.py`; os raspadores importam tudo de `juscraper.utils.pagination`:

- `baixar_paginas_pedidas(paginas, buscar, contagem, tribunal=...)`: o laço comum. Pede a menor página, lê nela os totais (`contagem(primeira)` devolve uma `Contagem(n_pags=, n_resultados=)`) e baixa as demais, com `sleep_time` antes de cada requisição. `teto=` recusa a página além do teto e, com `paginas=None`, avisa e corta nele. O portal que informa o total inteiro e filtra por data (TJBA, TJMT, TJPB e TJRO) só chega a esse corte com `auto_chunk=False`: com `paginas=None` e `auto_chunk=True`, a busca acima do teto é dividida por data (`baixar_dividindo_por_data`, em `utils/divisao_por_data.py`). Esses raspadores declaram a busca uma vez numa `BuscaComTeto` (no portal JSON, `BuscaComTeto(**leitores_json(_RESPOSTA), ...)` lê contagem, itens e chave nos caminhos da `RespostaJson`) e chamam `baixar_com_teto(busca, paginas, inicio, fim, auto_chunk=)`, que escolhe entre a divisão e o laço comum com os mesmos ganchos (contagem, `itens_da_pagina`, teto, `ler_parcial`). O TJPA, cuja contagem para no teto (`teto_da_contagem=MAX_RESULTS`, igual a `teto`, com `excedeuLimiteTecnico` na resposta), também passa por `baixar_com_teto`, que no laço comum avisa com `BuscaComTeto.avisar_contagem_no_teto` quando a contagem chega ao teto. O ComunicaCNJ, que lê a página 1 só para a contagem quando a pedida passa do teto, e o Falcão, com checkpoint, montam a `BuscaComTeto` e chamam `baixar_dividindo_por_data` direto, com laço próprio para a busca sem divisão. O portal cuja busca responde com um **índice de listas** (a busca categorizada do TJMG, uma lista por categoria; a escolha do tipo de decisão do TJPE) declara `listas_da_janela` na `BuscaComTeto` e passa por `baixar_com_teto`, como os demais: a escolha entre a divisão e o laço comum fica no helper, e não no raspador. O gancho lê na primeira página as listas a pedir (`ListaDoIndice(nome, pedir)` dá o nome das mensagens), `None` quando a página já é a lista e `[]` quando não há lista a pedir, e então a janela não faz outro pedido nem espera o intervalo. O índice decide o teto e a divisão (`contar_resultados`): com `paginas=None` e `auto_chunk=True`, só a busca cujo índice passa do teto vai à divisão, e a que cabe vai ao laço comum. Cada lista é contada e conferida na página 1 dela, e no laço comum `paginas` vale para cada lista, com a falha numa lista levantando `ColetaParcialError` com as anteriores (`recusas=` lista as exceções que sobem como vieram da página 1 de uma lista). O portal que abre a busca antes (formulário, captcha, escolha) passa a página 1 em `primeira=`, que não é pedida de novo. O gate `test_indice_de_listas_pelo_ponto_de_entrada_comum` (`tests/test_conferencia_de_paginas_gates.py`) reprova o módulo com `listas_da_janela` que chama `baixar_dividindo_por_data` ou `baixar_paginas_pedidas`. O TJMG, cujo portal não lista nada acima do teto (só a contagem, "muitos resultados (N)"), declara também `lista_acima_do_teto=False`: o dia acima do teto não é baixado, o laço comum não tem teto de páginas, e a página de recusa ("muitos resultados") levanta `ValueError` no gancho `listas_da_janela`. A janela acima do teto com o total real é cortada de uma vez em `busca.partes_do_corte(total)` partes de mesmo tamanho em dias (`partir_em`, cada parte com cerca de 80% do alcance, até oito), e a parte que ainda passa do teto é cortada de novo pela contagem dela; com a contagem parada (`busca.contagem_parou`: TJPA, TJPE, ComunicaCNJ, e o Falcão em 10000), o total real é desconhecido, e a janela é partida ao meio (`partir_ao_meio`, que é `partir_em` com duas partes). Medido em 05/12/2026 com teto 200 e 10 por página (o Falcão), o corte proporcional poupa de 1,3% a 7% dos pedidos da coleta (3,9% em média) e nunca pede mais que o corte ao meio; com teto 10000, no máximo 0,1%. O máximo de oito partes é o que segura a busca sem data inicial: fechada no piso (1900 no Falcão), ela espalhava as partes por décadas vazias e, sem o máximo, chegava a pedir 1% a mais que o corte ao meio. `baixar_dividindo_por_data(..., corte_proporcional=False)` parte tudo ao meio, para o checkpoint do Falcão dividido antes da regra; com `retomada`, a regra vem da pasta (`Retomada.corte_proporcional`). A coleta integral do STF (`stf/_coleta.py`) mantém divisão própria, porque exige contagem exata em cada janela, conclui cada janela só depois de contá-la de novo (e grava cada uma numa parte da pasta da retomada), cobre o residual sem data e recusa o dia acima do teto em vez de cortá-lo; ela parte a janela por `partir_ao_meio`, e recebe os limites do usuário como `IntervaloDeDatas` (`utils/params.py`), o tipo das janelas da divisão. Configuração e token da busca (TJMT, TJPB) são lidos antes, uma vez só, e não em `buscar`. `ler_parcial=`, obrigatório, faz a falha com página pedida já baixada levantar `ColetaParcialError`, com as baixadas lidas em `.resultado` e as que faltam na mensagem (`mensagem_parcial=` troca o texto, como no índice de listas de `baixar_com_teto` e no TJPR; o TJTO acrescenta o aviso do WAF). Toda resposta sai de `buscar`, e é ali que entra a conferência do tipo da página (`exigir_pagina`); `itens_da_pagina=` confere itens e repetição em cada página dentro do total (**Contagem de páginas e resultados em HTML** > **Conferência de cada resposta**), e a página reprovada numa delas é uma falha como a HTTP para `ler_parcial`. O portal que abre a busca numa página fixa (a página 1 em TJGO, TJMG, TJPE, TJRJ, TJRR e TRF3) a baixa antes e a passa em `pagina_1=`, com o gancho da contagem ou a `Contagem` já lida nela: o laço corta a seleção ao total antes de chamar `buscar`, que só baixa as demais, e devolve a 1 quando ela é pedida. O eSAJ, que sem `retomada` grava cada página em disco ao baixá-la, e o Falcão, com checkpoint por página, mantêm laço próprio.
- `paginas_no_intervalo(paginas, n_pags, tribunal=...)`: o total já é conhecido e o laço é próprio (checkpoint, janelas de data). Devolve as páginas a baixar, na ordem pedida.
- `menor_pagina`, `maior_pagina` e `pagina_pedida`: a página a pedir primeiro, até onde ir antes de ler o total e se uma página está na seleção (cursor que só avança).
- `paginas_unicas`: o portal não informa o total no pedido explícito, ou a seleção vai para a identidade de um checkpoint (a pasta antiga do STF). Tira só as repetidas.
- `recusar_alem_do_teto`: o teto, para o laço próprio (Falcão) ou antes de uma requisição que não é página (token do TJPB).
- `BuscaComTeto.avisar_contagem_no_teto(paginas, n_resultados, n_pags)`: o portal cuja contagem para no teto (`teto_da_contagem == teto`: ComunicaCNJ, TJPA e TJPE). No teto, o total real é desconhecido e o número de páginas fecha na última do teto, então o `teto=` do laço comum, que só avisa quando o total passa dele, não dispara. O método avisa com `paginas=None` e com a seleção que passa da última página do teto, sugere o filtro de data que divide a busca e não faz nada nos demais portais. Sai da mesma busca em todo caminho: no laço comum de `baixar_com_teto` e no laço próprio sem divisão, que monta a busca pela mesma fábrica da divisão (`_busca_com_teto` no ComunicaCNJ).

Caso novo que os helpers não cobrem entra no módulo do assunto em `utils/pagination/` (`contagem`, `selecao`, `conferencia`, `teto` ou `laco`), com teste em `tests/utils/test_pagination_util.py`, e não no raspador; gancho novo no laço comum só com duas ocorrências concretas (**Regra de generalização**). O contrato de cada portal fica em `tests/test_contrato_paginas_explicitas.py`, quando a busca é de uma URL só, ou no `test_cjsg_contract.py` do tribunal.

### Definição de pronto da paginação

A área está pronta quando cada item abaixo vale para todo raspador de `courts/` e `aggregators/`. A divisão por data e o checkpoint do Falcão têm lista própria, na seção seguinte. Cada item diz o que o confere; o que não está na lista nem em **Limites conhecidos da paginação** não é pendência da área. A revisão de um PR de paginação confere o diff contra esta lista e não abre sessão nova por item que já está aqui como limite.

1. **Um laço só.** Toda busca paginada por `paginas` passa por `baixar_paginas_pedidas`, direto ou por `baixar_com_teto`. Laço próprio só nos casos de **Limites conhecidos da paginação**, cada um com o motivo. Confere: a revisão, por esta lista.
2. **Seleção opaca.** O raspador lê `paginas` só pelos helpers de `utils/pagination/`. Confere: o mypy (`Paginas` não tem `__iter__` nem `__len__`) e os contratos com `paginas` explícito.
3. **Coleta parcial.** Todo laço comum passa `ler_parcial=`, e o laço próprio levanta `ColetaParcialError` com as páginas já baixadas. Confere: a assinatura de `baixar_paginas_pedidas`, em que o argumento é obrigatório.
4. **Contagem lida uma vez, sem default.** O gancho `contagem` lê os dois totais numa leitura só da primeira resposta e devolve `Contagem(n_pags=, n_resultados=)`, em geral por `contagem_pelos_resultados`. A contagem ausente vai como `None` e levanta. `n_resultados=None` só no TJRR. Confere: `test_contagem_sem_default` e `test_contagem_com_n_resultados` (gate de AST) e o gate de comportamento.
5. **Cada página conferida.** Todo `baixar_paginas_pedidas` passa `itens_da_pagina=`, que devolve `(n_itens, chaves)` numa leitura só da página, e todo laço próprio confere cada página com `ConferenciaDePaginas`. Confere: `test_baixar_paginas_pedidas_com_itens_da_pagina` e os casos de `tests/<sigla>/_conferencia.py`.
6. **Portal JSON pela `RespostaJson`.** O portal JSON que publica a contagem e a lista de itens em caminhos fixos declara uma `RespostaJson` (regra e uso em **Contagem de páginas e resultados em HTML** > **Conferência de cada resposta**) e lê contagem, itens e chaves só por ela: `.contagem`, `.itens_da_pagina`, `BuscaComTeto(**leitores_json(...))` e `.tem_lista` na `PaginaEsperada`. A declaração fica no módulo que baixa, como `_RESPOSTA`. Quando o parse ou o checkpoint também a leem, ela vai para `parse.py` como `RESPOSTA` (ComunicaCNJ e Falcão). Quando o tipo de consulta muda o caminho da contagem, há uma por tipo, num dicionário (`_RESPOSTAS` no TJMT). Confere: `test_portal_json_le_pela_resposta` (o que ele não vê está na docstring do gate) e as exceções de `EXCECOES_LEITURA_JSON`, que são o TJRO e o `pageInfo` do TRF3, em **Limites conhecidos da paginação**.
7. **Portal HTML sem parse duplo.** Contagem, itens e chaves da página saem de regex no HTML bruto ou de um parse só, e o gancho de itens não parseia de novo o que a contagem já parseou. Confere: a revisão. A exceção é o TJTO, em **Limites conhecidos da paginação**.
8. **Teto e divisão por data.** O portal com teto de resultados que filtra por data (TJBA, TJMT, TJPA, TJPB e TJRO) declara uma `BuscaComTeto` e chama `baixar_com_teto`. Onde a contagem do portal para fica num campo só, `teto_da_contagem`: igual a `teto` quando ela para no teto (ComunicaCNJ, TJPA e TJPE; o alcance é então o próprio teto, porque o portal serve a última página parcial), acima dele no Falcão, que entrega 200 documentos e conta até 10000, e `None` quando ela traz o total inteiro. O TJMG, que só dá a contagem acima do teto e responde com o índice da busca categorizada, e o TJPE, cuja escolha do tipo de decisão é o índice, também chamam `baixar_com_teto`. ComunicaCNJ e Falcão chamam `baixar_dividindo_por_data` e têm laço próprio para a busca sem divisão. Os avisos da divisão são comuns: o da primeira divisão termina com a dica de `retomada`, que todo método que divide aceita (`tests/test_retomada_gates.py`), e `nota_da_divisao` só acrescenta o que é do portal (o bloqueio de IP do Falcão); os dias que sozinhos passam do teto saem num aviso só, ao fim da coleta, também da parcial (até 10 dias, e "e mais N"). O portal que sinaliza o teto na resposta (TJPA: `excedeuLimiteTecnico`/`limiteMaximo`) confere o sinal, e o teto diferente do declarado levanta. Confere: os contratos de `auto_chunk` de cada tribunal e a lista abaixo.

   Estado-alvo do teto de resultados (área fechada em 06/12/2026, depois de #977, #981 e #987, que apagou `ContagemComTeto`). Mudança na área confere cada item; o que não está aqui nem em **Limites conhecidos da paginação** não é pendência dela.

   - [x] Um tipo só descreve o teto: a `BuscaComTeto` (`utils/busca_com_teto.py`), com `tribunal`, `rotulo`, `teto`, `por_pagina` e `teto_da_contagem`. Não há tipo à parte que repita esses campos. Confere: `test_sem_tipo_a_parte_para_a_contagem_no_teto` (`tests/test_teto_gates.py`).
   - [x] Onde a contagem para é o campo `teto_da_contagem`, e `contagem_para_no_teto` é derivado dele (`teto_da_contagem == teto`). Confere: `test_teto_da_contagem_diz_onde_a_contagem_para_no_teto_ou_acima_dele` (`tests/utils/test_divisao_por_data.py`).
   - [x] O aviso da contagem parada no teto sai de `BuscaComTeto.avisar_contagem_no_teto`, com ou sem divisão: no laço comum (`_LacoComum._contagem`, TJPA e TJPE, uma vez por busca mesmo com várias listas no índice) e no laço próprio sem divisão do ComunicaCNJ, que monta a busca pela fábrica da divisão para avisar. Confere: `test_contagem_no_teto_avisa_com_todas_e_com_selecao_alem_da_ultima_pagina` e `test_contagem_no_teto_sem_aviso`, os contratos de teto de `tests/comunica_cnj/` e `tests/tjpe/test_cjsg_teto_contract.py`.
   - [x] A última página do teto é `BuscaComTeto.ultima_pagina`, no laço comum, no ComunicaCNJ e no TJPE, que monta a busca antes da primeira requisição para recusar a página além dela. Confere: `test_ultima_pagina_dentro_do_teto` e as recusas de página além do teto nos contratos.
   - [x] "pelo menos N" sai de `BuscaComTeto.descrever` ou, no laço próprio que avisa sem montar a busca (o `_avisar_alcance` do Falcão), de `descrever_contagem(total, teto_da_contagem)`, com o mesmo `teto_da_contagem` que o raspador passa à busca. Confere: `test_pelo_menos_sai_da_busca_com_teto` (`tests/test_teto_gates.py`, com a exceção do DataJud em `EXCECOES_PELO_MENOS`) e `test_descrever_contagem_e_o_texto_da_busca`.
   - [x] O corte "e mais N" das listas separadas por vírgula (páginas fora do intervalo, arquivos alheios na pasta de retomada, dias acima do teto) sai de `listar_com_resto` (`core/avisos.py`); cada mensagem escolhe quantos lista (5, 5 e 10). Confere: os testes dessas mensagens, que não mudaram de texto.
9. **Casos de comportamento.** Cada raspador tem `tests/<sigla>/_conferencia.py`, ou o motivo em `EXCECOES` de `tests/test_conferencia_de_paginas_comportamento.py`. Confere: `test_todo_raspador_tem_casos_ou_excecao`.
10. **Página cheia.** O raspador que divide a contagem por um tamanho de página confere, numa busca de várias páginas, que a página 1 traz exatamente esse número de itens (regra em **Contagem de páginas e resultados em HTML** > **Conferência de cada resposta**). No laço comum, a conferência sai da `Contagem` de `contagem_pelos_resultados`, sem chamada no raspador; o laço próprio passa `resultados_por_pagina=` à `ConferenciaDePaginas` ou, no Falcão, chama `exigir_pagina_cheia` na página 1 recebida. Confere: o caso `pagina_cheia=True` de cada `tests/<sigla>/_conferencia.py` (a página 1 real de uma busca de várias páginas como veio passa, o que prova que o sample vem cheio no tamanho do raspador; com um item a menos, levanta pela regra) e `test_todo_raspador_que_divide_a_contagem_confere_a_pagina_cheia`, com o motivo de cada exceção em `EXCECOES_PAGINA_CHEIA`.

### Limites conhecidos da paginação

O que fica fora da definição de pronto por decisão, com o motivo. Não é pendência, e a revisão não o reabre sem fato novo, como um portal que muda ou um defeito medido.

- **Laços próprios.** eSAJ (`cjsg` e `cjpg`), sem `retomada`: grava cada página em disco ao baixá-la (com `retomada`, passa ao laço comum). Falcão: checkpoint por página, com retomada que confere as páginas gravadas. STF: laço por janela de data, que grava pelo motor comum da retomada (`stf/_coleta.py`). TJAP: o portal não informa o total, e a seleção é percorrida até a maior página pedida. PDPJ e DataJud: cursor que só avança, e o DataJud tem a contagem própria `contagem_da_resposta`. Detalhe do processo no TRF3 e na família `_trf`: tabelas de um processo (movimentações, documentos), sem seleção `paginas`; a página que falha derruba o processo.
- **Busca do TRF3 (`trf3/cjsg_download.py`).** A conferência fica em `buscar`, com o total de documentos e a URL na mensagem, e por isso o laço comum vai sem `itens_da_pagina=` (`EXCECOES_ITENS_DA_PAGINA`).
- **TJRO.** Item 6: a contagem vem em duas formas, o inteiro ou o objeto do Elasticsearch 7 (`hits.total.value`), lidas por `_total`; itens e chave saem da `RespostaJson`. Uma `RespostaJson` com caminhos alternativos teria um uso só (**Regra de generalização**).
- **Detalhe do processo no TRF3.** Item 6: `size` e `last` do `pageInfo` (o tamanho da página e a última página, conferidos com a contagem) são lidos com `contagem_json`. Não são a contagem nem a lista de itens, que saem da `RespostaJson`.
- **TJAP.** O envelope da busca vazia não traz `dados`, e não há total: a `RespostaJson`, que exige o caminho da contagem, não serve, e a lista é lida por `_n_itens` e `_ids`.
- **TJTO.** A página 1 é parseada duas vezes, uma para a contagem da aba (`_get_total_results`) e outra para os ids (`ids_dos_documentos`). Juntar os dois parses exige um gancho de contagem que receba a página já parseada, só para este caso.
- **Parse do tribunal.** O parse de cada tribunal relê a lista de itens à mão (`.get("docs", [])`). As páginas que ele recebe já passaram pela conferência, que recusa a página sem a lista, e o default ali não esconde página. Trocar a leitura pela `RespostaJson` mexeria em uma dezena de parsers sem defeito.
- **Página cheia (item 10).** Só a página 1 é conferida, e só quando ela é baixada: com `paginas` sem a 1 (e sem `pagina_1`), a contagem é lida numa página que pode ser a última e vir curta, e o tamanho não é conferido. Ficam fora: TJAP, que não informa o total; TJRR, cujo total de páginas vem do paginador ("(1 of N)") e não de uma divisão; STF, cujo laço próprio já exige de cada página o número exato de itens (`min(size, total - from)`); e DataJud e PDPJ, de cursor. O motivo de cada um está em `EXCECOES_PAGINA_CHEIA`. No portal em que o tamanho de página vem do usuário (`tamanho_pagina` do TJMT, TJDFT, TRF3 e Falcão, `itens_por_pagina` do ComunicaCNJ), a conferência usa o tamanho pedido, e o portal que o corta levanta.
- **Fragilidades dos gates.** Estão na docstring de `tests/test_conferencia_de_paginas_gates.py`. As do gate do teto, na de `tests/test_teto_gates.py`.
- **Teto: laços próprios sem divisão.** ComunicaCNJ e Falcão mantêm o laço próprio da busca sem divisão (o ComunicaCNJ lê a página 1 só para a contagem quando a pedida passa do teto e não recusa a página além dele; o Falcão grava checkpoint por página). O aviso do teto sai da `BuscaComTeto` neles, mas o laço não passa por `baixar_com_teto`: trocar mudaria a recusa da página além do teto no ComunicaCNJ.
- **Teto: o aviso de alcance do Falcão.** `_avisar_alcance` tem texto próprio ("o backend só entrega os 200 primeiros ao usuário não autenticado") e não monta a `BuscaComTeto`, que depende do checkpoint e do destino das páginas; o número sai de `descrever_contagem`. O corte do total acima do teto no laço comum (`limitar_ao_teto`, "a busca tem N páginas") também tem texto próprio, em páginas.
- **Teto: o "pelo menos" do DataJud.** A falha de paginação do DataJud diz "pelo menos N" pela `relation` `gte` do `hits.total` do Elasticsearch, não por um teto declarado; o DataJud não tem `BuscaComTeto` (cursor que só avança). Fica em `EXCECOES_PELO_MENOS`.
- **Corte "e mais N" das falhas.** `core.failures.exemplos_do_aviso` lista 3 falhas separadas por ponto e vírgula ("a; b; c; e mais 2") e devolve a lista, para quem junta com outro separador (DataJud, TRF6). Passar por `listar_com_resto` mudaria o texto desses avisos.

### Divisão por data e checkpoint do Falcão

Área fechada em 29/11/2026, depois de #406, #845, #856, #697 e #867, e de novo em 05/12/2026, depois de #964, #971, #973 e do limite de 200 documentos. Mudança nela confere a lista abaixo; cada item tem a guarda em `tests/falcao/` (`test_falcao_divisao_contract.py`, `test_falcao_divisao_checkpoint_contract.py`, `test_falcao_checkpoint_contract.py` e `test_falcao_contract.py`). Item novo entra aqui com o seu contrato.

Estado-alvo (definição de pronto):

- [x] Dois limites em `client.py`: o backend entrega ao usuário não autenticado os 200 primeiros documentos (`_ALCANCE`) e conta até 10000 (`_TETO_DA_CONTAGEM`). Com `paginas=None` e `auto_chunk=True`, a busca que passa de 200 pela contagem é dividida por `data_juntada` pelo helper comum (`baixar_dividindo_por_data`, com `teto=_ALCANCE` e `teto_da_contagem=_TETO_DA_CONTAGEM`: abaixo de 10000 a contagem é o total real, e só a contagem parada diz "pelo menos" e dispensa a conferência da soma das janelas), da janela mais recente para a mais antiga, até cada uma ter no máximo 200 (abaixo de 10000, cortada de uma vez na proporção da contagem; na contagem parada, ao meio), a partir de `DATA_INICIO_PISO` (01/01/1900) quando a busca não tem data. `precedentes`, sem data de juntada, não divide (`test_busca_no_teto_e_dividida_por_data_juntada_e_baixada_inteira`, `test_busca_acima_de_200_documentos_e_dividida_com_os_limites_do_backend`, `test_busca_sem_data_divide_a_partir_do_piso`, `test_precedentes_nao_divide`, e o gancho em `tests/utils/test_divisao_por_data.py`, `test_contagem_que_para_acima_do_teto_divide_e_diz_pelo_menos_so_quando_parou`).
- [x] Nenhum caminho pede a página além do 200º documento. A seleção explícita além dele levanta `ValueError` antes da rede (`recusar_alem_do_teto`), e a coleta integral que não divide (`precedentes`, `auto_chunk=False`) baixa os 200 primeiros com `UserWarning` (`_avisar_alcance`), que diz o que fazer em cada caso. Os mocks dos contratos respondem o 403 real (`erro_403_alem_de_200_documentos.json`) à página além do alcance, e um pedido indevido aparece como `BuscaRecusadaError` (`test_pagina_alem_do_200o_documento_levanta_antes_de_requisitar`, `test_coleta_integral_sem_divisao_para_no_200o_documento_e_avisa`, com `acordaos` e `auto_chunk=False` e com `precedentes`).
- [x] O `UserWarning` da divisão dá o número de requisições ("cerca de" pela contagem real, "pelo menos" com ela parada) e termina com o bloqueio de IP de horas (#350; `BuscaComTeto.nota_da_divisao`, `NOTA_DO_BLOQUEIO` em `download.py`) e a dica de `retomada`, comum a todo portal que divide (`test_busca_acima_de_200_documentos_e_dividida_com_os_limites_do_backend`). Com o alcance de 200, um termo amplo tem muitos dias acima dele: eles saem num aviso só, ao fim da coleta (`test_varios_dias_acima_do_teto_dao_um_aviso_so_ao_fim` e `test_dias_acima_do_teto_com_a_contagem_parada_dizem_pelo_menos`, em `tests/utils/test_divisao_por_data.py`).
- [x] Sem `ordenacao`, a coleta integral e a com `retomada` pedem `menos_recente`, salvo em `precedentes`, que segue na relevância com o aviso de ordem instável (`test_precedentes_sem_ordenacao_segue_a_relevancia_e_avisa`, `test_retomada_sem_ordenacao_e_a_mesma_busca_de_menos_recente`).
- [x] A página 1 da busca, que diz que ela passa do teto, não é pedida duas vezes: sem checkpoint ela sai do disco na divisão, e com checkpoint vai para a pasta da primeira janela, também sem `data_juntada_fim` (a divisão só lê nela a contagem). A exceção é a janela de um dia só (`data_juntada_inicio` igual a hoje, ou depois), que não é partida e baixaria o conteúdo da página pedida sem o fim (`test_checkpoint_divide_a_busca_no_teto_e_baixa_inteira`, `test_retomada_em_outro_dia_refaz_as_mesmas_janelas`, `test_checkpoint_sem_fim_de_um_dia_so_pede_a_pagina_1_com_o_fim`).
- [x] O checkpoint dividido fixa o fim das janelas em `divisao` no `manifest.json`, fora da identidade da busca; a retomada, em qualquer dia, refaz as mesmas janelas de `janelas/{inicio}_{fim}/` e só requisita o que falta, e a página lida do disco não espera `sleep_time` (`test_retomada_da_divisao_requisita_so_o_que_falta`, `test_retomada_em_outro_dia_refaz_as_mesmas_janelas`, `test_so_a_requisicao_espera_o_sleep_time`).
- [x] O `UserWarning` da divisão sai uma vez por coleta: a retomada de checkpoint dividido não o repete (`BuscaComTeto.anunciar_divisao=False`), porque o número seria o da busca inteira (`test_retomada_da_divisao_requisita_so_o_que_falta`).
- [x] A data de hoje e o fechamento da janela têm fonte única, `utils.divisao_por_data` (`hoje` e `fechar_janela`): o checkpoint fixa o fim e decide se a página 1 serve à primeira janela pela mesma regra com que a divisão parte as janelas, e os testes trocam `hoje` num lugar só.
- [x] A página reprovada na divisão com checkpoint (documento de fora da janela, contagem desatualizada) apaga a janela inteira, e a retomada a baixa de novo (`test_pagina_reprovada_na_divisao_e_requisitada_de_novo_na_retomada`, `test_janela_com_contagem_desatualizada_e_baixada_de_novo`).
- [x] O checkpoint dividido só retoma com `paginas=None` e `auto_chunk=True`, e o que tem páginas de coleta sem divisão segue sem dividir, até os 200 primeiros, com o aviso de usar outra pasta (`test_checkpoint_dividido_so_retoma_dividindo`, `test_checkpoint_com_paginas_de_coleta_sem_divisao_segue_sem_dividir`).
- [x] As pastas gravadas antes do limite de 200 continuam retomáveis: na dividida, a janela que passa de 200 é partida de novo, lendo do disco as contagens e as páginas que servem; a sem divisão e completa volta sem requisição e sem aviso (`test_pasta_dividida_antes_do_limite_parte_de_novo_a_janela_acima_dele`, `test_pasta_completa_de_antes_do_limite_retoma_sem_requisitar_nem_avisar`).
- [x] A falha depois de uma página baixada levanta `ColetaParcialError` com o resultado e preserva as páginas recebidas, com a busca dividida ou não (o dia único acima de 200, que não se divide, dá as páginas que faltam para `paginas=`), pela regra de **Coleta de páginas** (`test_falha_depois_da_divisao_preserva_as_paginas_baixadas`, `test_falha_no_dia_unico_acima_do_alcance_que_nao_se_divide_guarda_as_paginas_baixadas`, `test_interrupcao_na_divisao_preserva_as_paginas_recebidas`).
- [x] A docstring de `listar_decisoes` e `docs/api-conventions.qmd` > "Result caps" descrevem esses comportamentos.

Limites conhecidos (não são defeito a corrigir sem fato novo):

- `menos_recente` em `precedentes` é instável, e a coleção segue na relevância (`_SEM_DATA_DE_JUNTADA` em `client.py`). Medido em 05/12/2026, com "dano moral" (528 resultados): os documentos não têm `dataJuntada`, a página 1 abre com documentos sem nenhuma data, e o desempate entre eles varia. Com 10 por página, as páginas 1 e 2 vieram iguais em três rodadas ao longo de 15 minutos, mas com 5 por página a página 2 veio em duas versões em três pedidos seguidos (`IRDR-34`, `IRDR-3`, `IRDR-4`... e `IRDR-34`, `IRDR-8`, `IRDR-9`...), e a primeira deixa de fora dois documentos que a outra traz; em duas coletas seguidas com `retomada` (páginas 1 e 2, 5 por página), a página 2 veio numa terceira ordem (`IRDR-8` primeiro). `mais_recente` veio igual em duas rodadas com 10 por página, e não foi medida nas coleções com data. Tirar a exceção só com fato novo: o mesmo pedido, com 5 e 10 por página, repetido várias vezes, sem nenhuma diferença.
- **Limite de 200 documentos (05/12/2026).** O backend recusa, ao usuário não autenticado, a página que começa depois do 200º documento: HTTP 403 JSON com `userMessage` "Seu usuário não tem autorização para ir além da página 20! Adicione mais filtros para melhorar a busca." (com 10 por página, a 21ª; com 5, a 41ª, e a mensagem diz "página 40"). Medido em `acordaos` e `precedentes`; o corpo real está em `tests/falcao/samples/pesquisa/erro_403_alem_de_200_documentos.json`. A coleta segue o limite (`_ALCANCE`, itens acima), e o 403 só chega a quem chama, como `BuscaRecusadaError`, se o backend o baixar. `precedentes`, sem data, não passa dele: só outro filtro alcança os demais. A divisão até 200 por janela faz muito mais pedidos que a de antes (um por página, mais um por janela partida), e o bloqueio de IP de horas pesa mais: a coleta grande depende da `retomada`.
- A contagem para em 10000: com ela parada, o aviso da divisão dá o mínimo de requisições, e a retomada não diz quantas faltam, porque a contagem de cada janela só se conhece ao visitá-la.
- O que foi juntado depois do fim fixado no manifesto fica de fora; o registro sem data de juntada, ou fora de 01/01/1900 a esse fim, não entra em janela nenhuma, e, quando a contagem da busca parou em 10000, as janelas quase sempre somam mais que ela, e o registro sai sem o aviso de diferença.
- Mudança do índice entre sessões que conserva a contagem não é detectada, e não há trava contra duas execuções na mesma pasta de `retomada`.
- A retomada de uma pasta dividida antes do limite e não concluída parte de novo as janelas acima de 200 sem repetir o aviso da divisão, que saiu na primeira sessão: o número de pedidos que falta não é anunciado. A pasta sem divisão de antes do limite com páginas além da 20ª (de `paginas` explícitas) só retoma com `paginas=None` ou com páginas dentro do alcance (as demais levantam `ValueError` antes de abrir a pasta); o resultado traz todas as páginas da pasta.
- O dia que sozinho passa de 200 vem até 200 documentos, com um `UserWarning` por dia: num termo amplo, que passa de 200 em muitos dias, são muitos avisos, um por dia cortado.

### HTTP 400 passageiro do Falcão

Investigado em 05/12/2026, depois de um teste ao vivo em que toda busca com `ordenacao` explícita e data de juntada recebia HTTP 400. Antes de suspeitar dos parâmetros de novo, confira o corpo do 400 (`developerMessage`).

- **Causa.** O backend responde ao acaso HTTP 400 com `developerMessage: "Request execution cancelled"` (`FALHA_PASSAGEIRA` em `falcao/download.py`; corpo real em `tests/falcao/samples/pesquisa/erro_400_passageiro.json`), em menos de 0,1 s, a qualquer busca. Os pedidos caem em nós diferentes atrás do balanceador (cada resposta traz um `JSESSIONID` novo e um `x-rate-limit-remaining` próprio), e a mensagem é a do cliente Elasticsearch de um nó que cancelou a consulta. O mesmo pedido repetido passa. A combinação de `ordenacao` com data não tem nada a ver: o teste de antes caiu no 400 por acaso nos pedidos com `ordenacao` e passou no pedido sem ela.
- **Requisição do site.** O `main.js` do site público (chunks `333.*.js` e `941.*.js`, conferidos em 05/12/2026) monta a busca com os mesmos nomes e valores do juscraper: `ordenacao` com `mais_relevante`, `mais_recente` ou `menos_recente`, `dataInicio` e `dataFim` em `yyyy-MM-dd`, e `colecao`, `page`, `size` e `sessionId`. Ele manda também `latitude`, `longitude`, `cidade`, `estado` e `pais`, que o backend não exige.
- **Matriz medida** (05/12/2026, `texto="dano moral"`, `size` 5 ou 10, pausas de 1 a 4 s): 15 dos 32 pedidos receberam o 400 passageiro, com no máximo 3 seguidos, e todas as combinações abaixo passaram, depois de repetidas quando preciso:
  - `acordaos`: sem `ordenacao` e sem filtro; `menos_recente`, `mais_recente` e `mais_relevante` com `dataInicio`/`dataFim` de março de 2024 (as datas vêm em ordem crescente com `menos_recente` e decrescente com `mais_recente`); só `dataInicio`; `menos_recente` sem data; `menos_recente` com data e `tribunais="TRT2"`.
  - `sentencas`, `decisoesmonocraticas` e `recursorevista`: `menos_recente` com data de março de 2024; `sentencas` também sem `ordenacao` e sem filtro.
  - `precedentes`: com e sem `menos_recente`, sem data (os documentos não têm `dataJuntada`).
  - A busca simples sem filtro repetida 6 vezes: 2 vezes 400 e 4 vezes 200, sem padrão.
- **Tratamento.** `verificar_resposta` levanta `FalhaPassageiraDoBackendError` (subclasse de `requests.HTTPError`) no 400 passageiro, e `FalcaoScraper._pedir_repetindo_a_falha_passageira`, por onde passa todo pedido de página (página única, coleta integral, divisão, retomada e download), repete o pedido até `_TENTATIVAS_NA_FALHA_PASSAGEIRA` (20) vezes. A repetição `n` espera `min(n, 5)` segundos, ou `sleep_time` se maior: com `sleep_time=0`, 20 pedidos seguidos gastariam a cota de um backend que bloqueia o IP por horas, e no pior caso a página espera 85 s antes de levantar. O orçamento é próprio, e não o `max_retries` do perfil `listagem`, porque 20 tentativas no perfil fariam cada 5xx esperar o backoff exponencial 19 vezes; por isso `politica` não limita essas repetições. Cada repetição sai no log em INFO. Os demais 400 JSON com `userMessage` são recusa da busca e levantam na hora, sem repetição (**Recusa e bloqueio do portal**). A exceção é exportada em `juscraper.aggregators.falcao`. Contratos em `tests/falcao/test_falcao_falha_passageira_contract.py`, que injeta o 400 antes de cada pedido de cada caminho. O script de captura grava o corpo do 400 quando ele aparece e repete o pedido.

## Retomada (`retomada=`)

Uma regra para todos: **todo método público que faz mais de uma requisição aceita `retomada="pasta"`**, com o mesmo comportamento:

- pasta ausente ou vazia: começa a coleta;
- mesma busca: continua, sem pedir o que já está gravado;
- outra busca, pasta corrompida, de outro formato ou com arquivos alheios: `PastaRecusadaError` (subclasse de `ValueError`) antes de requisitar, sem apagar nada;
- total diferente do da sessão anterior: `UserWarning`, e a coleta segue;
- em todos: a mesma trava, as mesmas mensagens, `ColetaParcialError.resultado` com o que está na pasta, `*_parse(pasta)` lendo a pasta e `*_download` devolvendo a pasta.

A exceção (uma requisição só, login) fica registrada com o motivo em `SEM_RETOMADA`, em `tests/test_retomada_gates.py`, que reprova o endpoint do registro de schemas sem o campo `retomada`, o laço comum chamado sem `retomada=` e o raspador com pasta própria.

### Como ligar

A coleta longa (a base inteira de um tribunal leva de horas a dias) retoma de onde parou com `retomada=<pasta>`. O mecanismo é um só e mora em `utils/pagination/retomada.py`; o laço comum de páginas (`baixar_paginas_pedidas`), a divisão por data (`baixar_com_teto`, `baixar_dividindo_por_data`, inclusive com índice de listas, `BuscaComTeto.listas_da_janela`) e o laço de itens (`consultar_em_lote`) o recebem, e o raspador só o liga:

- o schema de entrada herda `RetomadaMixin`, e a docstring do método público traz o bullet ``retomada``;
- o `*_download` devolve `baixar_com_retomada(inp, tribunal=..., metodo=..., baixar=lambda retomada: ...)` (com `unidade="item"` ou `"cursor"` quando não é página, e `identidade=` para o que a busca tem fora do schema, como as chaves de uma tabela de entrada), que abre a pasta e devolve as páginas de `baixar` ou, com `retomada`, a pasta; `baixar` passa `retomada=` ao laço (direto, por `baixar_com_teto` ou por `baixar_dividindo_por_data`), e o que muda entre raspadores fica nele (o TJPR troca o `ler_parcial` quando há pasta; o TJTO passa o `metodo` da chamada). Abrir a pasta à mão (`abrir_retomada`, `Retomada(...)`) num raspador reprova em `tests/test_retomada_gates.py`;
- o campo do schema que recebe uma lista de ids (`id_cnj`, `id_processo`, `numero_processo`), que vai a dezenas de milhares, leva a marca `ImpressaoNaIdentidade` (`Annotated[str | list[str], ImpressaoNaIdentidade()]`, de `juscraper.utils.pagination`): `identidade_da_busca` grava no manifesto o sha256 da lista (`impressao_dos_itens`; o id só, como a lista dele), e não a lista. A marca vale no lugar do `identidade=` à mão; este fica para o que a busca tem fora do schema ou numa forma que a marca não dá (os pares `[id_documento, modais]` do `baixar_modais` do STM). O campo de lista de um schema com `RetomadaMixin` sem a marca nem `exclude` reprova em `tests/schemas/test_retomada_identidade.py`, salvo o filtro de busca com poucos valores (`classe`, `relator`, `assunto`), listado ali em `FILTROS_DE_BUSCA`; o mesmo arquivo confere, em cada endpoint do registro com campo marcado, que o `manifest.json` traz o sha256 e nenhum id;
- o `*_parse` devolve `tabela_da_retomada(brutos, <parse das páginas brutas>)`, que lê a pasta quando recebe o caminho;
- a coleta feita de várias buscas, cada uma com o seu laço ou a sua divisão (os meios de tramitação do TJPE, as duas divisões de `tipo_decisao="todos"`), passa a cada uma a sua parte da pasta, `retomada.parte(nome)`: os totais, as páginas e as janelas de uma parte não se misturam com os da outra, e a pasta é lida inteira, as partes na ordem em que apareceram.

### Estado-alvo e definição de pronto

Cada item tem a guarda indicada; mudança na área confere a lista, e item novo entra com o seu teste.

- [x] **O que se grava.** Cada página conferida vai para a pasta como `ler_parcial([pagina])` (na divisão, `busca.parse([pagina])`), em Parquet, e a linha do `indice.jsonl` com os itens e as chaves dela vem depois da tabela: a queda entre os dois passos faz a retomada pedir a página de novo. Por isso, com `retomada`, o `ler_parcial` tem de ser a tabela do método público; o raspador cujo parcial é mais leve passa o parse completo quando há retomada (TJPR, que busca as ementas truncadas). Confere: `tests/utils/test_retomada.py` e o contrato de retomada de cada tipo de portal (`tests/stm/`, HTML; `tests/tjdft/`, JSON; `tests/tjba/`, divisão por data; `tests/tjgo/`, `pagina_1`).
- [x] **Retomada sem repetir.** A página gravada não é pedida de novo nem espera `sleep_time`, e as chaves dela entram na conferência de repetição (`ConferenciaDePaginas.registrar`): a página nova que repete uma gravada levanta. Com os totais gravados dizendo que nada falta, nada é requisitado. Confere: `test_interrupcao_e_retomada_sem_repetir_pagina`, `test_coleta_completa_nao_requisita`, `test_pagina_nova_que_repete_uma_gravada_levanta`.
- [x] **Busca diferente.** A identidade (`identidade_da_busca`: tribunal, método e os parâmetros validados, com `paginas` na forma canônica) fica no `manifest.json`, e a pasta com outra busca levanta `PastaRecusadaError` (subclasse de `ValueError`) com os campos que diferem, antes de qualquer requisição. A pasta não é apagada nem sobrescrita. A pasta sem página nem janela gravada aceita outra busca. O `*_fim` que o pipeline preenche com hoje (busca só com início) fica no manifesto (`fins_abertos`), e o pipeline da retomada o repõe no lugar de hoje (`fins_abertos_da_pasta`): a sessão de outro dia é a mesma busca, inclusive nas janelas da divisão. Confere: `test_parametros_diferentes_levantam_antes_de_requisitar`, `test_fim_aberto_retoma_em_outro_dia_com_o_fim_da_primeira_sessao`, `test_pasta_sem_pagina_aceita_outra_busca`.
- [x] **Total que muda.** A retomada pede de novo a menor página pedida, só para ler o total de agora (pedir a primeira que falta pouparia uma requisição, mas, com o total encolhido, ela pode estar além do fim, e toda retomada falharia); se ele mudou, `UserWarning`, e as páginas gravadas ficam. A versão do juscraper diferente da que gravou também avisa. Confere: `test_total_que_muda_avisa_e_segue`, `test_total_que_encolheu_nao_prende_a_retomada`, `test_versao_diferente_avisa`.
- [x] **Divisão por data.** A busca vai ao portal como pedida; o fim que fecha a janela aberta ao parti-la fica fixado no manifesto (`Retomada.fixar_fim`), com a regra de corte (`"corte": "proporcional"` em `divisao`), o total de cada janela visitada vai para o índice, e a retomada parte as janelas por ele, sem requisitá-las. A pasta dividida antes do corte proporcional não tem a regra e segue partindo ao meio (`Retomada.corte_proporcional`), com as mesmas janelas; a regra que a versão não conhece recusa a pasta ao abri-la. O checkpoint do Falcão grava a regra do mesmo jeito, no `divisao` do manifesto dele. Os itens repetidos de janelas anteriores saem de cada página antes da gravação, como em `_sem_repetidos`. O aviso da divisão sai só na sessão que a decide. Confere: os testes de retomada de `tests/utils/test_divisao_por_data.py` e `tests/tjba/test_cjsg_retomada_contract.py`.
- [x] **Índice de listas.** Com `listas_da_janela`, cada lista grava na sua parte da pasta, pelo nome da `ListaDoIndice` (ou pela posição no índice), em ASCII (`chave_da_parte`: o HFS+ grava o nome acentuado em outra forma Unicode, e o índice não o acharia). No laço comum, cada lista tem os seus totais, e a lista completa não é pedida, nem a página 1 dela (`coleta_completa`). Na divisão, as listas que o índice da janela ofereceu vão para o `indice.jsonl` com a janela, e cada lista, com o total dela: a janela cujas listas estão todas completas não é pedida de novo, nem o índice dela; a lista que falta pede a página 1 (o TJMG manda nas seguintes o total lido nela, e o TJPE abre a lista por ela). A lista recontada e o índice relido com outras listas substituem o registro (`registrar_janela` e `registrar_listas` valem pelo último): a lista que cresceu é baixada e julgada completa pelo total de agora, e a lista nova no índice entra na conferência da janela. Os itens repetidos saem entre janelas, e não entre as listas de uma janela, como sem retomada; as chaves vazias (`None`, `""`) não contam como repetidas, também nas listas lidas da pasta. Confere: `test_total_e_listas_da_janela_valem_pelo_ultimo_registro`, `test_divisao_com_indice_retomada_mantem_os_itens_sem_chave`, os testes de retomada com índice de `tests/utils/test_divisao_por_data.py` (`_PortalComIndice`), `test_partes_separam_paginas_e_totais_e_a_tabela_as_junta_na_ordem` e os contratos `tests/tjmg/test_cjsg_retomada_contract.py` (busca categorizada e divisão) e `tests/tjpe/test_cjsg_retomada_contract.py` (meios e divisão).
- [x] **Caminho fixo.** A escolha entre a divisão e o laço comum, que `baixar_com_teto` com índice faz pelo total de agora, fica a da primeira sessão de cada parte (`Retomada.manter_divisao`, em `caminhos` no manifesto): a busca dividida segue dividida, pelos totais gravados das janelas, e a do laço comum que agora passa do teto levanta `ValueError` se já tem item gravado, porque a divisão gravaria tudo de novo em outras partes e a pasta juntaria as duas. Confere: `test_manter_divisao_fica_com_o_caminho_da_primeira_sessao`, `test_laco_comum_com_indice_que_passa_do_teto_na_retomada_levanta_sem_baixar_de_novo`, `test_divisao_com_indice_que_cabe_no_teto_na_retomada_segue_dividida` e `test_busca_que_passa_do_teto_na_retomada_levanta_sem_dividir` (TJPE).
- [x] **Coleta parcial.** A falha com página gravada, desta sessão ou de outra, levanta `ColetaParcialError` com todas as tabelas da pasta em `.resultado` e a mensagem da retomada (repetir a mesma chamada), no lugar de `mensagem_parcial`; sem página gravada, a falha da página sobe com uma nota. A recusa da pasta (`PastaRecusadaError`, subclasse de `ValueError`: outra busca, arquivos alheios, outro formato, caminho que mudou) nunca vira coleta parcial, porque repetir a chamada não a resolve; quem converte a falha em coleta parcial chama `Retomada.levantar_parcial`, que deixa passar essa recusa e o `ColetaParcialError` já levantado (`test_pasta_recusada_no_meio_da_coleta_nao_vira_coleta_parcial`). As tabelas são lidas no primeiro acesso a `.resultado`, e não na falha: o erro de uma pasta de dezenas de milhares de páginas sobe sem esperar a leitura. A falha dessa leitura sobe no acesso, com uma nota, e a da página continua no erro (`__cause__`). Quem relança o erro com o parcial ajustado (a normalização da saída em `core/base.py`, o filtro de data do TJPB) usa `ColetaParcialError.ajustar_resultado`, que não lê a pasta antes do acesso; `erro.resultado = f(erro.resultado)` reprova em `tests/test_retomada_gates.py`. Confere: `test_falha_da_primeira_requisicao_com_paginas_de_outra_sessao_e_coleta_parcial`, `test_falha_sem_pagina_gravada_relanca_com_nota_da_pasta`, `test_resultado_le_a_pasta_so_no_acesso`, `test_falha_ao_ler_a_pasta_nao_esconde_a_da_pagina`.
- [x] **Trava única.** A pasta é travada por `travar_pasta` (`.lock`, por `fcntl` ou `msvcrt`, que o sistema libera também quando o processo morre) contra duas execuções; a segunda levanta `PastaRecusadaError`. Nenhum raspador trava pasta nem grava manifesto por conta própria (`test_nenhum_raspador_tem_pasta_propria`). Confere: `test_pasta_em_uso_levanta`, `test_parte_divide_o_estado_e_so_a_pasta_aberta_libera_a_trava`.
- [x] **Pasta livre.** Pasta ausente, vazia ou só com o que uma coleta derrubada antes do primeiro manifesto deixa (a trava e o temporário do manifesto, `core.download.temporario`) começa a coleta; com outro arquivo, `PastaRecusadaError` com os nomes que atrapalham, antes de requisitar e sem apagar nada (`arquivos_alheios`). Confere: `test_manifesto_temporario_que_sobrou_nao_prende_a_pasta`, `test_pasta_com_arquivos_alheios_levanta_com_os_nomes`.
- [x] **pyarrow obrigatório.** O pyarrow (`>=23.0.1`, fora da faixa do PYSEC-2026-113) é dependência do pacote (o extra `retomada`, que nunca saiu em versão, deixou de existir). Da 23.0.1 à 25 ele carrega com o numpy 1 do piso do pandas (2.0); a 26 exige o numpy 2 sem declará-lo, e a perna do piso do pandas instala `pyarrow<26` (medido em 05/12/2026 com pandas 2.0.3 e numpy 1.26.4: 21, 22, 23.0.1, 24 e 25.0.1 gravam e leem Parquet; a 26.0.1 levanta `ImportError` no import). O pacote não carrega o pyarrow no import: só a pasta aberta o usa (`utils/pagination/_parquet.py`), e a abertura o carrega antes de criar a pasta e de requisitar; o `ImportError` sobe com uma nota sobre o `pyarrow<26`, aqui e na leitura da pasta (`retomada._parquet`). Confere: `test_pyarrow_que_nao_carrega_levanta_antes_de_criar_a_pasta`.
- [x] **Unidades.** O motor é um só, com a unidade de progresso como gancho (`UNIDADES`, no manifesto): `pagina` (o laço comum e a divisão por data), `item` (a posição do processo ou documento na lista, pelo laço de itens comum `consultar_em_lote(..., retomada=, tabela_do_item=)`, com o motivo da consulta no índice) e `cursor` (a busca por cursor, gravada com o cursor da seguinte; `Retomada.retomar_cursor` diz de onde a sessão seguinte continua, e `Retomada.concluir` marca a parte que chegou ao fim, que não é pedida de novo). O laço de cada busca por cursor fica no raspador e guarda cada unidade por `ColetaPorCursor` (`utils/pagination/cursor.py`), que a põe na memória sem `retomada` e na pasta com ela, e diz de onde o cursor começa. O item gravado sem falha ou com falha definitiva (`MOTIVOS_DEFINITIVOS`: não encontrado, sem acórdão, entrada inválida) não é pedido de novo; o de falha passageira é, e a gravação nova vale. O motivo gravado é o da tabela do item (o primeiro da coluna `motivo_falha`, `_motivo_do_item`), e não só o da consulta: o bruto que o parse recusa sai `resposta_inesperada` e é pedido de novo. O lote que o encerramento (bloqueio, `encerrar`) parou com itens sem consulta levanta, com `retomada`, `ColetaParcialError` com causa `LoteEncerradoError` e o que está na pasta; os itens sem consulta não vão para a pasta, e a retomada os pede. O item que vira várias linhas (os documentos de um processo) passa por `core/lote.py::coletar_linhas_por_item`, e o lote de documentos de uma tabela de entrada, por `baixar_em_lote(..., inp=)`; os dois recebem a entrada validada (`inp=`), de onde tiram a pasta, e o gate `LACOS` confere o argumento. A unidade fica no manifesto, e a pasta de outra unidade é recusada. Confere: `tests/utils/test_retomada_unidades.py` e `tests/utils/test_retomada_itens.py`.
- [x] **Tentativa que recomeça.** A coleta que confere cada parte no fim (o STF, janela a janela) conta de novo, na retomada, a parte incompleta; com o total de antes, ela continua de onde parou; com outro, `Retomada.descartar` põe no `indice.jsonl` a linha que tira da parte as unidades gravadas (do índice, de `gravadas`, da tabela e da coleta parcial), sem apagar arquivos, e a parte recomeça na primeira unidade, com `UserWarning`. A linha vale no ponto em que está: as unidades gravadas depois dela são as da nova tentativa, que grava por cima dos arquivos de mesmo número, e a queda entre o arquivo novo e a linha dele faz a retomada pedir a unidade de novo. O total, as listas e a conclusão da parte (`concluir`) não mudam. Confere: `test_descartar_tira_as_unidades_da_parte_da_leitura_sem_apagar_arquivos`, `test_descartar_com_queda_antes_da_linha_da_unidade_nova_pede_a_unidade_de_novo` e `tests/stf/test_listar_decisoes_retomada_contract.py` (`test_contagem_que_muda_recomeca_a_janela_na_retomada_com_aviso`).
- [x] **Falha fora do laço.** A falha que o laço não converte (a abertura da busca, o login, o captcha) sai de `abrir_retomada` como `ColetaParcialError` com o que está na pasta, se houver unidade gravada; a interrupção manual sobe como veio, com uma nota da pasta, e o `ExtraAusenteError`, que repetir a chamada não resolve, sobe como veio, sem a nota (`_NAO_RESOLVE_REPETINDO`). Confere: `test_falha_fora_do_laco_com_unidade_gravada_vira_coleta_parcial`, `test_interrupcao_manual_sobe_como_veio_com_a_pasta`, `test_extra_ausente_nao_vira_coleta_parcial`.

### Inventário

O estado de cada método público que faz mais de uma requisição (refeito por código em 05/12/2026, série do #9). Os pendentes estão em `SEM_RETOMADA` (ou em `PASTA_PROPRIA`), com o PR da série que os liga.

- [x] Página, laço comum ou divisão: `cjsg` de STM, TJBA, TJDFT, TJES, TJGO, TJMG, TJMT, TJPA, TJPB, TJPE, TJPI, TJPR, TJRJ, TJRN, TJRO, TJRR, TJRS, TJSC, TJTO e TRF3; `cjpg` de TJES e TJTO; ComunicaCNJ `listar_comunicacoes`.
- [x] Página, eSAJ e TJAP: `cjsg` do eSAJ (TJSP, TJMS, TJAC, TJAL, TJAM, TJCE) e `cjpg` do eSAJ (TJSP, TJMS), que com `retomada` passam ao laço comum, com a página 1 já lida (`pagina_1`), e gravam cada janela do auto-chunk na sua parte da pasta (`_esaj/retomada.py::JanelasNaRetomada`); TJAP `cjsg`, que mantém o laço próprio (não há total) e grava cada página pelo motor.
- [x] Item, lista de documentos: STM `baixar_modais`, um item por par acórdão × modal, pelo `consultar_em_lote(..., retomada=, tabela_do_item=)`.
- [x] Item, lista de processos: `cpopg` de TJPE, TRF1, TRF3, TRF5, TRF6, JusBR e PDPJ; `cposg` de TJMG, TRF1 e TRF3; PDPJ `documentos`, `movimentos`, `partes` e `existe`. Cada CNJ vai para a pasta como as linhas que o método público devolve para ele; o `*_download` devolve a pasta, e o `*_parse(pasta)` a lê.
- [ ] Item, lista de processos do TJSP: `cpopg` e `cposg`, que ficam para um PR próprio (o `cpopg` devolve quatro tabelas por CNJ, e os dois baixam num laço em disco com registro próprio de falhas).
- [x] Item, documentos: eSAJ `baixar_acordaos` (TJSP, TJMS, TJCE), `baixar_acordaos_por_processo` (TJSP, TJAC), `baixar_sentencas` (TJSP, TJMS); TSE e STM `baixar_inteiros_teores`; JusBR e PDPJ `download_documents` (um item por processo da tabela de entrada, com os documentos dele).
- [x] Cursor: DataJud `listar_processos` (cada alias numa parte da pasta) e PDPJ `pesquisa`. Confere: `tests/datajud/test_listar_processos_retomada_contract.py` e `tests/pdpj/test_pesquisa_retomada_contract.py`.
- [x] Janelas conferidas: STF `listar_decisoes`, com cada janela de datas da coleta integral numa parte da pasta (`stf/_coleta.py`): o total contado ao abri-la (`registrar_janela`), as filhas da janela partida (`registrar_listas`, com as chaves delas, também as que a agregação de limites descobriu), as páginas com os IDs como chaves e a conclusão (`concluir`), só depois da conferência. A pasta antiga do STF (manifesto `version` 1, com `root`) continua lida e retomada pelo código antigo (`stf/_checkpoint.py` e `stf/_collection.py`), com `DeprecationWarning`, até a 0.8.0, quando ele sai; a trava é a do motor. Confere: `tests/stf/test_listar_decisoes_retomada_contract.py` e `tests/stf/test_pasta_antiga_contract.py`.
- [ ] Pasta própria a migrar para o motor comum, com leitura da pasta antiga até a 0.8.0: Falcão `listar_decisoes`.

Fora da regra, com o motivo em `SEM_RETOMADA`: STF `contar_decisoes`, TJTO `cjsg_ementa` e PDPJ `contar` (uma requisição), DataJud `contar_processos` (um número por alias, sem tabela a guardar), `auth*` de JusBR e PDPJ (login).

### Limites conhecidos da retomada

Não são defeito a corrigir sem fato novo.

- **Fora do mecanismo comum, por ora.** Os pendentes do **Inventário**. O Falcão aceita `retomada` com pasta própria (o JSON de cada página), fora do formato Parquet comum. No STF e no Falcão, `checkpoint_dir` é alias deprecado de `retomada`, e `resume` é deprecado e ignorado (`utils/deprecacao.py::resolver_checkpoint_deprecado`).
- **STF.** A janela concluída não é pedida nem contada de novo: fica como a observação da sessão que a concluiu, e a pasta não diz se o índice mudou nas datas dela depois. A janela incompleta com o mesmo total continua de onde parou: a troca de documentos que conserva o total, entre as sessões, junta páginas de antes e de depois (o STF já não garantia snapshot dentro da sessão). Se as páginas gravadas não fecham com as de agora (um documento passou de uma página a outra sem mudar o total), a conferência da janela (`_JanelaQueNaoFecha`) faz as páginas saírem (`descartar`), e a janela recomeça na página 1, uma vez, na mesma sessão, com `UserWarning`: sem isso, toda retomada pararia ali. A janela incompleta com outro total recomeça, e as páginas da tentativa anterior saem da leitura, mas o arquivo de mesmo número é regravado pela tentativa nova (a pasta antiga guardava as tentativas abandonadas). Dentro da sessão, a contagem que muda levanta `ValueError`, e com `retomada` sai como `ColetaParcialError` com o que está na pasta (o `ValueError` em `__cause__`); a janela partida numa sessão anterior cujo total, na conferência final, não fecha com o daquela sessão ou com a soma das filhas avisa (`UserWarning`) e é concluída. Os IDs duplicados entre janelas concluídas levantam `ValueError` na sessão que as conclui e `PastaRecusadaError`, antes de requisitar, nas seguintes. As tabelas das páginas só são lidas no fim (o motor não confere o conteúdo do Parquet ao abrir a pasta): o arquivo danificado no disco sai na leitura, e não antes de requisitar, como o checksum da pasta antiga. A janela partida retomada não é contada ao abrir, e a conferência final dela avisa em vez de levantar também quando o total mudou durante a sessão. O instante de referência do decaimento do score vale por sessão e não vai para a pasta: a coleta integral ordena só por `id`, e ele não muda o que ela recebe.
- **TJAP sem total.** A API não publica o total: a busca acaba na primeira página curta, e a página curta gravada encerra a retomada sem nova requisição. Sem total, não há aviso de total que mudou, e o item novo no portal só entra se cair numa página ainda não gravada.
- **Janelas do eSAJ.** Com `retomada`, o auto-chunk do `cjsg` e do `cjpg` do eSAJ para na primeira janela que falha, em vez de seguir para as outras e juntar as falhas em `.falhas`: a retomada pede de novo só o que falta, e a janela completa não é aberta (`coleta_completa`). Os acórdãos repetidos entre janelas saem depois da leitura da pasta, no resultado e no parcial do `ColetaParcialError` (`_esaj/retomada.py::JanelasNaRetomada`, por `utils/params.py::sem_repetidos`, a mesma regra de `run_chunked_search`), e não antes da gravação, como na divisão do laço comum; o `*_parse(pasta)` chamado à mão devolve as linhas todas. A retomada sem divisão com os totais gravados dizendo que nada falta não abre a busca (`baixar_no_esaj`, por `coleta_completa`). Cada janela é baixada pelo download interno do endpoint (`_cjsg_baixar`, `_cjpg_baixar`), com a entrada validada e a parte da pasta, sem passar de novo pelo pipeline público. Cada janela é uma parte da pasta, pela chave `chave_da_janela`; com `paginas` explícito e a busca dividida, `ValueError` antes de requisitar (`recusar_paginas_na_divisao`).
- **Mudança do índice entre sessões.** A ordem do portal pode deslocar itens entre páginas gravadas em sessões diferentes; o aviso só sai quando o total muda. O que entra no portal depois do fim fixado da divisão fica de fora.
- **Abertura da busca no TJMG e no TJPE.** A retomada abre a busca para ler o total de agora, também quando a pasta está completa: no TJMG, a sessão do captcha e a página 1; no TJPE, três requisições por meio (consulta, busca e escolha do tipo). O caminho já fica gravado (`manter_divisao`), e a pasta completa poderia pular a abertura, mas perderia o aviso de total que mudou.
- **Janela que passa do teto entre sessões.** A janela visitada não é contada de novo: a divisão a parte pelo total gravado. Se ela ficou incompleta e o portal passou a ter, nas datas dela, mais que o teto, o índice relido no TJMG é a página de "muitos resultados", e toda retomada para nessa janela; a saída é outra pasta. Partir de novo a janela já gravada deixaria as páginas dela repetidas nas janelas filhas.
- **Lista renomeada.** A lista do índice que o portal renomeia entre sessões vai para outra parte da pasta e é baixada de novo; a pasta junta as duas.
- **Mensagem do raspador.** Com `retomada`, o `ColetaParcialError` leva a mensagem da retomada, e o gancho `mensagem_parcial` não entra: no TJTO, perde-se o conselho de esperar 10 minutos depois do bloqueio do WAF. Um gancho de mensagem para a retomada só com 2 ou mais raspadores que precisem dele.
- **Cursor do DataJud.** A unidade é a busca ao `_search`, e não a página: depois do fallback de 504, a página vem em pedaços, cada um gravado com o estado do cursor (`search_after`, processos percorridos). A sessão seguinte volta ao `size` de `tamanho_pagina`, e o primeiro pedaço fecha a página em que a anterior parou; a busca com resposta parcial (shards que falharam), ou que encerra o cursor antes do total, não vai para a pasta e é pedida de novo, e os hits válidos dela, que sem retomada vêm no `resultado` do `ColetaParcialError`, ficam de fora do da retomada. A busca não pedida (`paginas`) vai para a pasta sem linhas, só pelo cursor. O alias concluído não é pedido de novo, e por isso não avisa se o total dele mudou.
- **Cursor do PDPJ.** A busca concluída não é pedida de novo, e não avisa se o total mudou; a incompleta compara o total da primeira página da sessão com o gravado.
- **Lista de itens.** A pasta vale para a lista de itens da primeira chamada, na mesma ordem (`id_cnj`, códigos, ou as chaves das linhas da tabela de entrada em `download_documents`, por `impressao_das_linhas`); outra lista ou outra ordem é outra busca, e a pasta a recusa. Com `retomada`, o `existe` do PDPJ exige uma lista de CNJs (`TypeError` com um CNJ só, que devolve `bool`), e o `baixar_em_lote` devolve a tabela com índice novo (`0..n-1`), não o da tabela de entrada.
- **Processo repetido no `download_documents` do JusBR.** O item é cada sequência de linhas seguidas do mesmo processo (a saída mantém a ordem intercalada da tabela de entrada). O processo repetido em linhas afastadas vira dois itens, e na retomada o contador de `max_docs_per_process` não conta os documentos do item já gravado: se a coleta parou entre os dois, o processo pode passar do limite. O PDPJ agrupa todas as linhas do processo num item só.
- **Um Parquet por item.** Cada item é um arquivo da pasta: num lote de dezenas de milhares de CNJs, são dezenas de milhares de arquivos pequenos, lidos de uma vez no fim.
- **Avisos lidos da pasta.** Com `retomada`, o aviso de falhas sai da tabela lida da pasta (as colunas `motivo_falha` e, no `cpopg` com peças, `pecas_falhas`; `core/pecas.py::consultas_da_tabela`), e não das consultas da sessão: perde detalhe que a tabela não guarda (no `download_documents` do JusBR e do PDPJ, o motivo vem por documento, sem dizer se faltou o texto ou o binário).
- **Tipos no Parquet.** A tabela volta da pasta com os tipos do Parquet; a data ausente volta `NaT`, como no parse (`_parquet._para_pandas`), também na página que não traz a coluna de data de outras (`_parquet.juntar`; no TJPE, `data_publicacao` dos eletrônicos). A coluna de listas ou dicionários e a de tipos misturados (número e texto) vão em JSON e voltam valor a valor como eram (`_parquet.em_parquet`); outra combinação que o JSON não representa (objeto arbitrário) volta como texto.

### `cjsg` do TJPE

Área fechada em 02/12/2026, depois de #738, #746, #807, #832, #860, #938, #940 e #950. Mudança no `cjsg` do TJPE (`courts/tjpe/download.py`, `parse.py`, `schemas.py` e o `cjsg` de `client.py`) confere a lista abaixo; cada item tem a guarda em `tests/tjpe/`. Item novo entra aqui com o seu contrato.

Estado-alvo (definição de pronto):

- [x] **Critério exigido.** Sem `pesquisa`, `relator`, `classe`, `assunto` nem data de julgamento, levanta `ValidationError` antes da requisição; `meio_tramitacao` sozinho não basta (`test_cjsg_schema.py`).
- [x] **Cada etapa do fluxo JSF conferida.** O formulário (passo 1), a resposta da busca (escolha do tipo ou aviso de busca vazia), a lista depois da escolha e cada página da paginação passam por `exigir_pagina`; a sessão expirada, que devolve outra etapa com HTTP 200, levanta `PaginaInesperadaError` (`test_cjsg_passo_1_sem_o_formulario_levanta`, `test_cjsg_passo_3_que_devolve_a_escolha_de_novo_levanta`, `test_cjsg_pagina_2_sem_a_lista_levanta_com_a_pagina_1`, `test_cjsg_pagina_desconhecida_levanta_erro`).
- [x] **Recusa do portal.** O formulário de volta com a mensagem de validação (relator fora do dropdown) levanta `BuscaRecusadaError` com a mensagem, no download e no `cjsg_parse`; a mensagem do JSF ao lado da lista não é recusa (`test_cjsg_recusa_do_formulario_traz_a_mensagem_do_portal`, `test_cjsg_parse_da_recusa_do_formulario_levanta_como_o_download`, `test_cjsg_parse_mensagem_do_jsf_na_pagina_de_resultados_nao_e_recusa`).
- [x] **Os dois tipos na escolha.** Toda busca marca acórdãos e monocráticas e escolhe o tipo pedido na página de escolha, a única que dá a contagem de cada um. A contagem lê o ponto de milhar ("1.000") e o singular ("1 documento encontrado"), e o aviso "Nenhum documento encontrado" conta zero; a linha de tipo sem contagem levanta (`test_cjsg_qualquer_tipo_decisao_marca_os_dois_tipos`, `test_contagens_da_escolha`, `test_escolha_so_com_o_singular_e_escolha`, `test_cjsg_todos_com_linha_de_acordaos_fora_do_formato_levanta_erro`, `test_escolha_granular.py`).
- [x] **Os dois meios.** Sem `meio_tramitacao` (ou em branco), o raspador busca `FISICO` e depois `ELETRONICO`, nunca a opção "Ambos", que perde processos; o aviso de busca vazia sai só quando os dois meios voltam vazios; a falha do segundo meio levanta `ColetaParcialError` com o primeiro em `.resultado` e o meio a refazer na mensagem (`test_cjsg_meios_contract.py`).
- [x] **Laço comum abaixo do teto.** A contagem "Documentos encontrados: N" é lida sem default; a página 1 de uma busca de várias vem cheia (5); cada página é conferida pelos documentos lidos (o bloco com o rótulo `Processo` em cada célula da tabela), e a página vazia ou repetida levanta; a página repetida em `paginas` é baixada uma vez (`test_cjsg_resultado_sem_contagem_levanta_erro`, `test_cjsg_pagina_que_repete_outra_levanta`, `test_cjsg_pagina_repetida_uma_vez_e_alem_do_total_no_log` e os casos de `tests/tjpe/_conferencia.py`).
- [x] **Teto de 1000 documentos.** O portal entrega no máximo 1000 documentos por busca, somados os dois tipos, e corta antes de separá-los. Com `paginas=None` e `auto_chunk=True` (padrão), a busca cuja escolha soma 1000 é dividida por `data_julgamento`, a partir de 01/01/1979 quando não tem data inicial. A escolha entre dividir e paginar fica em `baixar_com_teto`: a página de escolha é o índice (`teto_da_contagem=MAX_RESULTS` e o gancho `listas_da_janela`), e cada tipo pedido com documento nela é uma `ListaDoIndice`; o tipo zerado não vira lista, nem pedido, nem pausa (`test_janela_sem_documento_do_tipo_nao_pausa_nem_pede_a_lista`). Com `auto_chunk=False` ou `paginas` explícito, a coleta para no teto com `UserWarning`, e o tipo zerado na escolha no teto não é "Nenhum documento encontrado". A página além da 200 levanta `ValueError` antes da requisição (`test_cjsg_teto_contract.py`).
- [x] **Divisão conferida.** Cada janela abre a sua sessão; a lista do tipo pedido é contada e conferida como uma janela, inclusive a data de julgamento dos acórdãos da primeira página; o documento que reaparece noutra janela sai uma vez; a falha depois do corte levanta `ColetaParcialError` com o intervalo que falta; o aviso de que as janelas somam menos que a busca separa a contagem da escolha (os dois tipos) da soma das listas baixadas (`test_busca_no_teto_e_dividida_por_data`, `test_lista_com_documento_fora_da_janela_interrompe`, `test_documento_repetido_em_outra_janela_sai_uma_vez`, `test_falha_depois_da_divisao_levanta_coleta_parcial`).
- [x] **Cada página da lista lida uma vez no download.** Na divisão, documentos, índices e total saem de uma árvore só (`documentos_da_pagina`, `_Pagina.da_lista`), e a página só é relida para retirar o documento repetido (`test_divisao_le_cada_pagina_da_lista_uma_vez`).
- [x] **Cada campo do seu documento.** Os campos e o link "Íntegra do Acórdão" de cada decisão saem das células com o índice dela no id (`:resultadoDataTable:N:`), sem parear por posição; o bloco com o rótulo `Processo` fora dessas células, como o do formulário de busca, levanta `PaginaInesperadaError` (`test_url_do_inteiro_teor_pelo_indice_do_documento`, `test_bloco_fora_da_tabela_de_resultados_levanta`).
- [x] **Colunas.** As colunas saem dos rótulos de cada bloco: as monocráticas trazem `decisao` e não trazem `orgao_julgador`, `data_julgamento` nem `acordao`; `ementa` existe sempre. A célula em branco e o "-" que o portal escreve no campo sem valor saem `None`, e a coluna existe sempre que o bloco traz o rótulo. A busca vazia traz as colunas do tipo pedido (`test_cjsg_parse_granular.py`, `test_cjsg_busca_vazia_traz_as_colunas_do_tipo_pedido`).
- [x] **`tipo_decisao="todos"` traz os dois tipos.** Cada busca (cada meio, cada janela da divisão) baixa a lista dos acórdãos e depois a das monocráticas, na mesma sessão, com a segunda escolha feita com o ViewState da página de escolha; `paginas` vale para cada tipo; o tipo zerado na escolha não é pedido. A lista de um tipo que traz blocos do outro, na escolha ou na paginação, levanta `PaginaInesperadaError` (pelo rótulo `Acórdão` ou `Decisão` dos blocos); na busca no teto, o tipo zerado na escolha fica fora com `UserWarning`, e o aviso de teto sai uma vez por busca; a lista das monocráticas que falha depois da dos acórdãos levanta `ColetaParcialError` com os acórdãos em `.resultado` (`test_cjsg_escolha_typical`, `test_cjsg_todos_escolhe_o_tipo_com_documentos`, `test_cjsg_todos_monocraticas_que_falham_guardam_os_acordaos`, `test_todos_no_teto_baixa_os_dois_tipos_de_cada_janela`, `test_cjsg_pagina_da_lista_com_blocos_do_outro_tipo_levanta`, `test_todos_no_teto_com_um_tipo_zerado_avisa_do_tipo_que_fica_fora`, `test_todos_no_teto_sem_divisao_avisa_do_teto_uma_vez`). A segunda escolha na mesma sessão, com o ViewState da página de escolha, é conferida ao vivo pelo cenário `todos` de `tests/fixtures/capture/tjpe.py`.

Limites conhecidos (não são defeito a corrigir sem fato novo):

- **Pesquisa fora do ar.** O portal responde "Nenhum documento encontrado" a buscas com resultado quando a pesquisa cai: de madrugada (01 e 02/12/2026) e também de dia (02/12/2026, por volta das 13h40, até a busca de "dano moral" sem data), às vezes só para as monocráticas (#860) ou só para as buscas com data. O raspador não distingue a queda da busca vazia e avisa com `UserWarning`. Antes de tratar a falha da integração como regressão, compare com a `origin/main` e com o navegador.
- **O dia que sozinho chega ao teto** vem até 1000 documentos, com `UserWarning`. A contagem para no teto, e o aviso da divisão dá o mínimo de requisições.
- **Datas que o portal não publica.** As monocráticas não trazem data de julgamento, e os processos eletrônicos não trazem data de publicação (célula em branco nos acórdãos, "-" nas monocráticas, conferido nos samples `eletronico_resultado.html` e `um_documento_resultado.html`): as monocráticas eletrônicas saem sem data nenhuma. Por isso a conferência da data na janela da divisão só vale para os acórdãos.
- **`processo` traz a classe junto.** O campo "Processo" do portal traz o número CNJ e a classe ("APELAÇÃO CÍVEL 0060954-14.2019.8.17.2001" nos eletrônicos, "0004906-10.2008.8.17.0000 Embargos Infringentes 148046-2/01" nos físicos), e o raspador o entrega como veio (P8).
- **Uma requisição a mais por busca.** A escolha é pedida sempre, inclusive abaixo do teto, e cada janela da divisão abre uma sessão nova (duas requisições a mais que a paginação). O conjunto de acórdãos da escolha contém alguns que a busca só de acórdãos perdia.
- **Duas leituras por página.** O `cjsg_download` devolve o HTML bruto, e o `cjsg_parse` lê de novo cada página: uma leitura na divisão e uma no parse.
- **Retomada pelo caminho comum.** Com `retomada=`, a lista de cada tipo grava na sua parte da pasta (o nome da `ListaDoIndice`, dentro da parte do meio), como em todo índice de listas (`test_cjsg_retomada_contract.py`).
- **Repetição dentro de uma janela.** O documento repetido numa mesma janela é do portal e fica como veio, como em toda divisão por data.

## Intervalo de datas enviado ao backend

Regra: **o intervalo pedido em dias (`data_*_inicio`/`data_*_fim`) é fechado e cobre os dias inteiros no backend.** O início vale desde a meia-noite do primeiro dia e o fim inclui o último instante do último dia, na precisão (segundo, milissegundo, 100 ns) e no fuso em que o backend guarda e compara a data. A busca dividida por data depende disso: duas janelas vizinhas não podem perder nem repetir um dia.

- **Data sem hora** (`DD/MM/AAAA` ou `AAAA-MM-DD` no campo do formulário ou da API, como no eSAJ, TJGO, TJMG, TJRS, TJSC, TJPR, TJPA, TJPI, TJRO, TJDFT, TRF3, ComunicaCNJ e Falcão): quem fecha o dia é o backend, do mesmo jeito que no portal, e o raspador só repassa a data.
- **Limite montado no código** (hora como `T23:59:59` ou `235959`, `lte` de `range` do Elasticsearch, recorte de fuso): mede-se ao vivo antes, e a medição fica num comentário ao lado do código, com a data. O que se mede:
  - **Soma dos dias:** com um dia útil movimentado `D`, o total de `D..D` mais o de `D+1..D+1` é igual ao de `D..D+1`, e nenhum deles é zero.
  - **Precisão:** o instante guardado (segundo inteiro, milissegundo) e se há documento no último segundo, ou na última fração, do dia. Foi o que pegou o TJMT: o fim em `T23:59:59` perdia o publicado depois desse instante (#858).
  - **Fuso:** se o instante guardado está em UTC ou na hora de Brasília, e se o dia em que o documento cai bate com a data que o portal mostra. Um documento guardado entre 00:00 e 03:00 UTC mostra se a data sem hora fica à meia-noite UTC ou se é um ato da noite anterior em Brasília.
- **Guarda:** `tests/core/test_intervalo_datas_backend.py` reprova, em `src/juscraper`, a hora de limite num literal fora de docstring (`T00:00`, `T23:59:59.9999999`, `000000`, `235959`, `||/d`) e o `lte`/`lt` como chave de dicionário, salvo nos pontos de `PERMITIDOS`, cada um com a referência da medição. Ponto novo entra na lista junto com a medição, e o que deixa de montar limite sai dela.
- **Pronto:** cada limite montado no código tem comentário com a medição da soma dos dias, da precisão e do fuso, e o ponto está em `PERMITIDOS`. Na correção, um teste de contrato confere o corpo ou a query enviada (falha antes e passa depois) e o `CHANGELOG.md` registra o efeito.

Medições registradas:

| Backend | Como vai o limite | Medição |
| --- | --- | --- |
| TJMT | `periodoDataAte` em `T23:59:59.9999999` | Compara até a fração de segundo (`_to_end_of_day`, #858) |
| STM | `[<dia>T00:00:00.000Z TO <dia>T23:59:59.000Z]`, recorte em UTC igual ao do formulário do portal | Instantes em segundos inteiros e UTC; a data sem hora fica à meia-noite UTC e bate com a data mostrada (`montar_consulta_avancada`, #865 e 29/11/2026) |
| TJBA | `dataInicial`/`dataFinal` em `T03:00:00.000Z`, como o portal | Guarda só a data, sempre em `T03:00:00Z`; soma dos dias exata (`_to_iso`, 29/11/2026) |
| STF | `range` com `format: ddMMyyyy` e `lte` | O Elasticsearch completa o fim do dia; soma dos dias exata nos dois campos (`_adicionar_filtro_data`, 29/11/2026) |
| DataJud | `range` de `dataAjuizamento` em ISO (`lte` só com a data) ou na forma compacta (`235959`) | O Elasticsearch completa o fim do dia no ISO, e o compacto vai em segundos inteiros; soma dos dias exata no TJAC (os dois formatos) e no TRF4 (`_build_query_amigavel`, 29/11/2026) |

Limites conhecidos:

- **STM:** o dia é recortado em UTC, como no portal. Um ato com hora entre 21:00 e 23:59 de Brasília cairia no dia UTC seguinte. Em 29/11/2026, nos 40 dias medidos, nenhum documento tinha hora nessa faixa: os que caem entre 00:00 e 03:00 UTC estão à meia-noite UTC, que é como a data sem hora é guardada. O recorte fica igual ao do formulário, para a busca devolver o mesmo que o portal.
- **PDPJ:** `data_atualizacao_*` e `data_primeiro_ajuizamento_*` são instantes (`yyyy-MM-dd'T'HH:mm:ss.SSS`) passados pelo usuário e vão à API como vieram. Quem pede um dia inteiro precisa mandar a hora do fim.

## Contagem de páginas e resultados em HTML

Ao alterar contagens, usar seleção e extração em cascata para os formatos observados nos samples. Consultar `src/juscraper/courts/_esaj/parse.py::cjsg_n_results` para eSAJ e `src/juscraper/utils/pagination/contagem.py::extract_count_with_cascade` para o helper compartilhado. Cada formato suportado precisa de sample e teste.

- Ler o número na célula cujo texto inteiro é o resumo ("Resultados 1 a 10 de 25", com `fullmatch`), e não na primeira que contém uma palavra-chave nem só pelo tamanho do texto: a célula de layout que envolve a página também contém "Resultados" e termina nos links de paginação, e no `cjpg` do eSAJ um `\d+$` lia ali o link "1".
- Procurar os marcadores de busca vazia ("não foram encontrados", "nenhum resultado") fora das linhas de resultado. Ementas e sentenças citam essas frases, e uma contagem 0 faz o download parar na primeira página sem aviso. No helper, `aviso_vazio` (`AvisoVazio(seletores, marcadores)`) só vale depois da cascata, quando nenhum seletor nem regex acha a contagem, e só no texto dos elementos dos seletores dele, o contêiner do aviso que os samples `no_results*` mostram. Fora da contagem, checar o aviso com `AvisoVazio.presente(html)`, nunca com a frase no texto da página. `tests/utils/test_aviso_vazio_so_no_conteiner.py` reprova a frase de busca vazia em literal de `src/juscraper/courts/` e `aggregators/` fora de `AvisoVazio(...)` (docstrings, inclusive as de atributo, e mensagens de `raise`, `avisar`, `PaginaEsperada` e `logger` não contam) e o acesso a `.marcadores`; as exceções ficam em `EXCECOES`, com o motivo.
- Não rodar regex de contagem no HTML inteiro, onde estão as ementas: com seletores, o helper não cai no HTML bruto quando nenhum casa, e o caller decide o default (ou levanta). `fallback_html=True` só quando todas as regex exigem as palavras do rótulo do resumo ("Documentos encontrados: N", "N registro(s) encontrado(s)", "N documentos encontrados"), nunca com regex de número solto: `de\s+(\d+)\)` no HTML bruto do TJRR leu "(fevereiro de 2009)" de uma ementa como 2009 páginas. No HTML bruto, a regex roda antes de `aviso_vazio`, e por isso ela não pode casar com o aviso de busca vazia.
- Conferir a contagem em samples reais de uma página só e de página cheia: no layout do eSAJ, a página cheia acertava por acaso.
- Conferir também a busca com 1 resultado, num sample real. Há portal que põe o texto da contagem no singular e há portal que não põe: a escolha do tipo do TJPE escreve "1 documento encontrado", e o raspador, que só lia "N documentos encontrados", deu a busca como vazia (01/12/2026, `tests/tjpe/samples/cjsg/um_documento_escolha.html`); o detalhe do PJe escreve "1 resultados encontrados" (`tests/_trf/samples/cpopg/detail_normal.html`), e o STM, "de 1 documentos" (`tests/stm/samples/cjsg/single_page.html`, com tags entre as palavras). Com o singular, a regex aceita as duas formas (`documentos?\s+encontrados?`) e exige o número, para não casar com o aviso "Nenhum documento encontrado".

### Conferência de cada resposta

Regra: **toda resposta é conferida como a página esperada antes de se ler algo dela; contagem ausente levanta; página pedida dentro do total traz ao menos um item e não repete outra.** Sem ela, a página de erro com HTTP 200 vira busca vazia, e a página que falha no meio da paginação vira coleta menor, os dois sem erro. Os helpers ficam em `src/juscraper/utils/pagination/conferencia.py` e levantam `PaginaInesperadaError`; o reconhecimento de cada página (seletor, URL, chave) fica no tribunal, nunca num `if tribunal == "X"` do helper.

- Tipo da página: declarar no módulo do tribunal `_LISTA = PaginaEsperada(tribunal, etapa, reconhece, descricao, motivo)`, como o `AvisoVazio`, e chamar `exigir_pagina(resposta, _LISTA, pagina=, url=)`, que devolve a resposta quando `reconhece` a aceita e levanta quando não. Vale para cada etapa de um fluxo (escolha de tipo, ViewState, sessão expirada) e para a página de resultados.
- Contagem: nunca `or 0`, `or 1`, `.get("total", 0)` ou `n if n is not None else 0`. A contagem ausente vai como `None` para `resolve_total_pages`, que levanta; no JSON, ler com `contagem_json(dados, "hits", "total")`, que devolve `None` para chave ausente ou valor que não é inteiro >= 0, e a lista de itens com `itens_json`, que devolve `None` sem a lista (nunca `.get("docs", [])`). O portal JSON declara uma vez no módulo `_RESPOSTA = RespostaJson(caminho_da_contagem, caminho_dos_itens, campo_do_id)`, e a contagem (`_RESPOSTA.contagem`) e o gancho abaixo (`_RESPOSTA.itens_da_pagina`) saem dos mesmos caminhos. Com as linhas da página lida em `n_linhas=`, `resolve_total_pages` levanta também quando elas passam da contagem (contagem 0 numa página com linhas).
- Página cheia: o raspador que divide a contagem por um tamanho de página confere esse tamanho na página 1. Numa busca de várias páginas, a página 1 tem de trazer exatamente `resultados_por_pagina` itens; com outro tamanho, a conta pede páginas vazias ou perde resultados, sem erro (o TJAM serve 10 acórdãos por página e o TJMS 100, e o eSAJ dividia os dois por 20). Só vale para a página 1: a última vem curta, e a página lida além do total também. Quem confere é `exigir_pagina_cheia(n_pags, n_linhas, resultados_por_pagina=, tribunal=)`, chamada pela `ConferenciaDePaginas` criada com `resultados_por_pagina=` quando ela confere a página 1. No laço comum, isso vem da `Contagem`: `contagem_pelos_resultados` (e `RespostaJson.contagem`, que a chama) guarda nela o tamanho com que dividiu (`Contagem.resultados_por_pagina`), e `baixar_paginas_pedidas` o passa à conferência. Por isso a regra só vale quando a página 1 é conferida: quando ela é a menor pedida, ou a `pagina_1` de quem abre a busca nela. Com `paginas=range(3, 6)`, a contagem é lida na página 3, que pode ser a última, e a página cheia não é conferida. O laço próprio passa `resultados_por_pagina=` à sua `ConferenciaDePaginas` (eSAJ em `paginas_da_busca`, `_trf` em `paginacao_da_tabela`, a janela da divisão por data e a busca do TRF3); a chamada direta de `exigir_pagina_cheia` fica para quem não confere a página 1 só quando ela chega. É o Falcão: a conferência dele passa também pelas páginas do checkpoint, conferidas quando chegaram, com o total de então, e a retomada de uma busca que cresceu recusaria a página 1 gravada curta. A `Contagem` montada à mão leva o tamanho só quando o total de páginas é uma divisão.
- Itens e repetição: `baixar_paginas_pedidas(..., itens_da_pagina=)` confere cada página dentro do total. `itens_da_pagina(pagina)` lê a página uma vez e devolve `(n_itens, chaves)`: quantos itens ela traz e os identificadores deles (número do processo, id do documento), `(0, [])` no aviso de busca vazia e `None` na página que não é de resultados nem o aviso. `None` levanta, e `0` itens levanta numa página dentro do total. Exigir ao menos um item, e não a página cheia, mantém válidas a última página e as tabelas que paginam em ritmos diferentes. A página com o mesmo conjunto de chaves de uma anterior levanta; chave `None` ou `""` (item sem o identificador) não conta. O número de itens não precisa ser `len(chaves)`: o portal em que o item e o id são achados por marcadores diferentes (STM, TJGO, TJMG, TJPI, TJRR) conta um e lê o outro na mesma função, sem ler a página duas vezes nem guardar cache. O laço próprio cria uma `ConferenciaDePaginas(tribunal, n_pags=, n_resultados=, itens=)` por busca e chama `.conferir(pagina, n_itens, chaves=, url=)` a cada página; com `n_resultados`, a regra vale também para a página 1 de uma busca de página única. No laço comum, os dois totais saem de uma leitura só da primeira resposta, na `Contagem(n_pags=, n_resultados=)` que o gancho `contagem` devolve: quem publica o total de resultados usa `contagem_pelos_resultados(n_resultados, resultados_por_pagina=, tribunal=, totais_links=, n_linhas=)`, que deriva o de páginas por `resolve_total_pages`, sem ler a página duas vezes nem guardar cache. `n_resultados` é obrigatório, e o mypy reprova a `Contagem` sem ele; `n_resultados=None` só no portal que não o publica (TJRR, que mostra só o total de páginas de cada tabela), com o motivo num comentário e em `EXCECOES_N_RESULTADOS`. Com `pagina_1`, o gancho pode ser a `Contagem` já lida nela, e só então. A busca dividida por data (`BuscaComTeto` em `utils/divisao_por_data.py`) confere cada janela assim: `contar_resultados` devolve `None` sem a contagem, e `itens`, `None` na página que não é de resultados.
- Cursor: o laço que segue um cursor (`search_after` do Elasticsearch, `searchAfter` do PDPJ) não conhece o total nem o número da página que o portal entrega, e o portal que ignora o cursor devolve a mesma página sem fim. A cada resposta, antes de guardar as linhas, chamar `exigir_avanco_do_cursor(cursor_enviado, cursor_devolvido, tribunal=, pagina=)`, que levanta quando o cursor devolvido é o enviado (a página vazia, que encerra o laço, vai com `None`); com `crescente=True`, quando o raspador manda ordenar pelo próprio cursor em ordem crescente, levanta também quando ele vem antes do enviado (a requisição de `size` menor que recomeça do início). Comparar só com o cursor da requisição não guarda nada da coleta, ao contrário das `chaves` de `ConferenciaDePaginas`, que crescem com o total. Usam: DataJud (cada busca, inclusive os pedaços de uma página depois do fallback de 504, com `crescente`) e PDPJ.

`tests/test_conferencia_de_paginas_gates.py` reprova, em `courts/` e `aggregators/`, a contagem com default 0 ou 1, o `baixar_paginas_pedidas` sem `itens_da_pagina=`, a `Contagem` com `n_resultados=None` e a resposta JSON lida à mão, fora da `RespostaJson` (**Seleção de páginas** > **Definição de pronto da paginação**). Os achados anteriores à regra ficam nas listas `EXCECOES_*` do teste, com quantos são e a sessão de adoção que os retira; a fragilidade de cada gate está na docstring.

O gate de comportamento (`tests/test_conferencia_de_paginas_comportamento.py`) pega o que o AST não vê (`max(n, 1)`, `try/except` que devolve 1, `getattr(r, "total", 0)`, `or default`). Cada raspador de `courts/` e `aggregators/` declara em `tests/<sigla>/_conferencia.py` a tupla `CASOS` de `CasoDeConferencia` (`tests/_conferencia.py`): um sample real, uma mutação em memória que tira a contagem ou troca a lista de itens por página de erro, e a função de contagem ou o download (com `responder(*respostas)` no lugar do `request_fn`). O sample como veio passa; a mutação levanta `PaginaInesperadaError` (no `ColetaParcialError`, como causa). Raspador novo, ou que passa a paginar, entra com ao menos o caso da contagem e o da página seguinte sem a lista; raspador sem casos reprova, salvo em `EXCECOES` do teste, com o motivo.

## Schemas pydantic

### Onde ficam os modelos

- `src/juscraper/schemas/cjsg.py`: `SearchBase` para busca textual e `OutputCJSGBase` para o resultado. `SearchBase` herda paginação e não inclui filtros de data, pois nem todo tribunal os suporta.
- `src/juscraper/schemas/mixins.py`: contratos compartilhados de paginação, datas e relatoria. Compor apenas os mixins aplicáveis ao endpoint; filtros não suportados devem ser rejeitados por `extra="forbid"`, e não por `NotImplementedError` no downloader, que `tests/test_notimplemented_so_em_stub.py` só aceita em stub.
- `src/juscraper/schemas/consulta.py` — `CnjInputBase` (`id_cnj: str | list[str]`), `OutputCnjConsultaBase` para cpopg/cposg/JusBR.
- `src/juscraper/courts/_<familia>/schemas.py`: schemas compartilhados pela família, sujeitos à **Regra de generalização** em `CLAUDE.md` > **Arquitetura**.
- `src/juscraper/courts/<xx>/schemas.py` / `aggregators/<yy>/schemas.py` — um arquivo por tribunal/agregador com Input/Output de todos os endpoints.

### Campos comuns entre endpoints da mesma família

Quando dois endpoints da mesma família aceitam os mesmos filtros (`listar`/`contar`, `cjsg`/`cjpg`, eSAJ puro/TJSP), os filtros e os validators que valem para os dois ficam numa base comum, e cada schema concreto declara só o que é dele. A base fica no `schemas.py` do pacote quando os dois endpoints são do mesmo tribunal ou agregador (`_InputFiltrosDataJud`, `_InputFiltrosSTF`, `_InputFiltrosTJTO`), ou em `_<familia>/schemas.py` quando atravessa tribunais (`InputCJSGEsajBase`). Isso aplica a **Regra de generalização**: dois schemas que repetem o bloco já são as 2 ocorrências concretas.

`tests/schemas/test_campos_repetidos.py` cobra a regra; a docstring dele diz o que conta como família, repetição e exceção.

### Registro, paridade e wiring

`tests/schemas/_registro.py` mantém os registros de endpoints: `EXPECTED_COURT_SCHEMAS` e `EXPECTED_AGGREGATOR_SCHEMAS` para os modelos Input, `EXPECTED_COURT_OUTPUT_SCHEMAS` e `EXPECTED_AGGREGATOR_OUTPUT_SCHEMAS` para os Output. Os testes de `tests/schemas/` derivam os casos desses mapas e dos helpers do mesmo módulo, que falham alto quando um raspador não importa ou um schema não resolve. `tests/schemas/test_schema_coverage.py` reprova método público implementado sem entrada e entrada sem método. Os candidatos saem das próprias classes: todo método público do raspador que não vem de `juscraper.core` precisa de entrada, salvo os `<endpoint>_download`/`_parse` e os nomes de `FORA_DO_REGISTRO` (tabelas de códigos, download de documento de uma linha, configuração), cada um com o motivo. O mesmo arquivo reprova atributo `INPUT_<ENDPOINT>` que diverge do mapa e `Input*`/`Output*` público que não está mapeado nem é base de um mapeado. `tests/schemas/test_output_parity.py` exige Output mapeado para todo endpoint mapeado cujo retorno anotado contém `pd.DataFrame`, e só para eles. No download em lote (`juscraper.core.lote.baixar_em_lote`), o Output declara a coluna do caminho e `motivo_falha` e, quando a entrada é o DataFrame de outro endpoint (`cjsg`, `cjpg`), herda o Output dele; a paridade confere só o que o lote acrescenta, contra o `DownloadEmLote` que o método usa. Métodos stub com `NotImplementedError` ficam fora desse contrato.

`tests/schemas/test_signature_parity.py` compara campos e parâmetros explícitos, descontando só `self` e `diretorio` (infraestrutura). Em métodos com `**kwargs`, verifica se os parâmetros explícitos estão no schema, permitindo filtros adicionais no modelo. Vale também para endpoints que validam pelo atributo `INPUT_<ENDPOINT>`. A presença no registro não comprova wiring: conferir o método e seus contratos de validação.

`tests/schemas/test_signature_types.py` compara a anotação de cada parâmetro explícito com a do campo no schema. A assinatura só difere quando o pipeline converte o valor antes do pydantic; essas diferenças ficam nas regras por categoria do arquivo (`REGRAS`) e, campo a campo, em `AMPLIADOS` e `ESPECIFICAS`, cada uma com o motivo. Ao divergir, usar na assinatura o tipo do schema; regra ou exceção nova só quando o runtime aceita mais do que o schema declara.

Para decidir quando conectar o schema ao método, seguir `CLAUDE.md` > **Testes**, que separa o PR de contratos da mudança de runtime.

### Nomes e tipos canônicos

As bases e os mixins em `src/juscraper/schemas/` definem os tipos compartilhados. `tests/schemas/test_canonical_types.py::DEPRECATED_SYNONYMS` mapeia os nomes substituídos; `TYPE_GRACE_PERIOD` registra exceções com justificativa. Consultar essas fontes ao criar campos, sem copiar suas listas para documentação.

O Output reflete o shape real do parser e usa `extra="allow"` para campos auxiliares do backend. Renomear chaves brutas para os nomes canônicos antes de construir o DataFrame; não preencher lacunas com valores provisórios. Campos específicos, como texto integral ou datas próprias do tribunal, continuam no schema concreto quando não representam o mesmo conceito de um campo compartilhado.

### Colunas entregues

`extra="allow"` deixa passar qualquer coluna, inclusive um sinônimo que o parser gera sem declarar: assim escaparam `relatora` no `cjsg` do eSAJ (#717) e `magistrado` no `cjpg`. `tests/schemas/test_output_columns.py` roda o parser público de cada endpoint de `EXPECTED_*_OUTPUT_SCHEMAS` sobre os samples de `tests/<sigla>/samples/` e confere as colunas efetivamente entregues:

1. Nenhuma coluna tem nome de `DEPRECATED_SYNONYMS`, em todos os endpoints.
2. Toda coluna está declarada no `Output*` do endpoint. Ficam só com a conferência 1 os endpoints de `SO_NOMES_DEPRECADOS`, que repassam o JSON do backend ou cujo Output cobre só o pivot.

Quando o teste reprovar:

- Coluna com nome canônico (conteúdo para quem usa o DataFrame): declarar o campo no `Output*`.
- Sinônimo de um nome canônico: renomear no parser, como breaking change no `CHANGELOG.md`. Se a renomeação vier em outro PR, ou se o nome tiver outro sentido naquela saída (como `assuntos`, a lista de assuntos do processo, ao lado do `assunto` em texto), registrar `(tribunal, endpoint, coluna)` em `SINONIMOS_TOLERADOS` com o PR ou o motivo.
- Código interno do backend, ao lado de um nome já declarado: registrar em `AUXILIARES_NAO_DECLARADAS` com o motivo.
- Sample novo que não é página de resultado (formulário, captcha, script, README, erro que o parser levanta de propósito) ou que foi escrito à mão com rótulos inventados: pôr em `Leitura.ignorar` com o motivo. O teste lê todo arquivo da pasta, qualquer que seja a extensão; arquivo que o parser não lê e não está ali reprova o teste.
- Endpoint novo em `EXPECTED_*_OUTPUT_SCHEMAS`: incluir em `LEITURAS` ou, sem sample que o parser leia sozinho, em `SEM_LEITURA` com o motivo.

Exceção cuja coluna sumiu dos samples reprova `test_excecoes_ainda_sao_necessarias`: remover a entrada no PR que faz a correção.

A busca sem resultados traz as colunas da busca com resultados, na mesma ordem, para que `df["processo"]` não levante `KeyError`. Parser de colunas fixas monta o DataFrame com a lista delas (`pd.DataFrame(linhas, columns=_COLUNAS)`); o que monta as colunas pelos rótulos do portal devolve essa lista só quando não há linha; o que repassa as chaves do backend devolve, sem linha, as colunas canônicas que garante (`core.parse_utils.tabela`). `tests/test_contrato_colunas_busca_vazia.py` confere sobre os samples de `LEITURAS`: todo sample lido sem linhas é uma busca vazia. Endpoint sem sample assim vai em `SEM_BUSCA_VAZIA` com o motivo; quando o `*_parse` devolve lista de dicts, `Leitura.parser` aponta a função que monta o DataFrame do método público.

### Modelos são irmãos de `SearchBase`

Modelos de endpoints diferentes herdam da base apropriada e de mixins, não de outro modelo concreto. Por exemplo, `InputCJSGEsajPuro` e `InputCJSGTJSP` são irmãos porque suas APIs divergem. Para extrair campos compartilhados, aplicar a **Regra de generalização** em `CLAUDE.md` > **Arquitetura**.

### `paginas`: contrato único, redeclaração é drift

`PaginasMixin` em `src/juscraper/schemas/mixins.py` declara o campo e seus validadores; `SearchBase` o herda. Schemas concretos herdam esse contrato sem redeclarar `paginas`, evitando divergências de tipo, default e validação. `tests/schemas/test_paginas_acceptance.py` verifica as formas aceitas em todo schema mapeado com `PaginasMixin` e exige que o método exponha `paginas` se e somente se o schema herda o mixin; limitações de runtime devem ser tratadas no contrato do endpoint.

### Tratamento de divergências de nome

- **Output**: divergências são corrigidas no parser via renomeação. Isso é **breaking change** declarado em `CHANGELOG.md`. Output bate o nome canônico após a renomeação.
- **Input**: divergências viram **alias deprecado** via `pop_deprecated_alias` (`src/juscraper/utils/deprecacao.py`), emitindo `DeprecationWarning`. O campo canônico não é removido do Input ao deprecar um alias.

### Pipeline canônico (wiring)

Usar `juscraper.utils.params.apply_input_pipeline_search` como referência para buscas: resolver aliases e validações específicas antes de instanciar o pydantic; construir o payload a partir do modelo validado. Essa ordem preserva os avisos de deprecação e as exceções específicas, em vez de transformá-los em erros genéricos do schema. `raise_on_extra_kwargs` converte a exceção em `TypeError` apenas quando todos os erros são `extra_forbidden`; nos demais casos, o chamador relança o `ValidationError` original. Os contratos de filtros de eSAJ exercitam essa ordem. Para limites de janela e coerção de datas, consultar a implementação do pipeline e a configuração do scraper.

### A validação de entrada fica no schema

O client, o download e os builders de payload recebem o `inp` já validado pelo método público e não conferem a entrada de novo: validação de entrada fica só no schema. Tipo, faixa (`Field(ge=..., le=...)`), domínio (`Literal` ou `field_validator`) e regra entre campos (`model_validator`) vão no modelo, e a recusa sai como `ValidationError`, subclasse de `ValueError`. A recusa que já era `TypeError` continua `TypeError`: o validator `mode="before"` a levanta, e o pydantic não a converte em `ValidationError` (`incluir_corte_idh` do TJPR, `codigos_decisao` do TSE). A exceção pública própria, subclasse de `ValueError`, também fica com o tipo: o validator a levanta, e o `__init__` do modelo a tira do `ValidationError` (`_PesquisaAte120` em `courts/tjsp/schemas.py`, com o `QueryTooLongError` dos 120 caracteres de `pesquisa` do TJSP). O `model_validate` não passa pelo `__init__` e devolve o `ValidationError`, com a exceção em `ctx["error"]`. A mensagem que orienta (o `cjpg` para quem pede `core="pje1g"` no TJES) vai no próprio validator, com `mode="before"` quando precisa vir antes do erro de tipo; entre validadores do mesmo modelo, o que diz o que falta num caso específico vem antes do genérico (no DataJud, `query` sem `tribunal` antes de "informe `tribunal` ou `numero_processo`"). O client só lê os kwargs, monta o `inp` e despacha; o download só leva o valor validado à forma do portal (maiúsculas, código da API, data no formato do backend).

Ficam fora do schema, cada um com o motivo:

- **Resposta do portal:** envelope com erro, opção que o formulário não tem, nome ambíguo entre as opções lidas (TRF3), o teto de páginas da paginação (`recusar_alem_do_teto`) e o limite de registros por busca da API do STF. São erros da resposta ou do portal, não da entrada.
- **Argumento que o método não aceita:** `TypeError` de nome desconhecido com dica de onde o argumento vale, como `incluir_corte_idh` em `TJPRScraper.cjsg_download`, `diretorio` em `FalcaoScraper.listar_decisoes` e `recusar_kwargs_sem_efeito`. Segue a regra do kwarg desconhecido.
- **Argumento sem schema:** construtor (`timeout`, `max_captcha_*`, `politica`), setter (`TJSPScraper.set_method`), método de parse (`htmls` e `id_cnj_list` do mesmo tamanho, `incluir_corte_idh` em `TJPRScraper.cjsg_parse`, que chama a mesma função do validator do schema), catálogo sem schema (`tribunal` dos catálogos do TSE, `tree_key` das árvores do eSAJ).
- **Estado do raspador ou do disco:** checkpoint gravado com a busca dividida no Falcão, `retomada` com `diretorio` no Falcão (o `diretorio` é destino do download, fora do schema, como o `session=`).
- **Colunas da tabela dos downloads em lote:** `baixar_em_lote` confere a tabela contra `DownloadEmLote.colunas`, a lista que também identifica as linhas na pasta da retomada. O mesmo schema serve rotas que leem colunas diferentes (`InputBaixarAcordaosEsaj`, de `baixar_acordaos` e `baixar_acordaos_por_processo`), e a lista no schema seria uma segunda cópia.
- **Datas do usuário:** o caminho de `converter_intervalo_usuario` e `validate_intervalo_datas`, inclusive a conferência antes de o auto-chunk do eSAJ dividir a busca (ver **`BACKEND_DATE_FORMAT` é só formato de saída**).

Pendente, ainda fora do estado-alvo:

- **TJSP `cpopg`/`cposg`:** `InputCPOPGTJSP` e `InputCPOSGTJSP` não estão ligados aos métodos, e `download_pecas` sem `baixar_movimentacoes` (`validar_download_pecas`) e sem `diretorio` ficam no client. O wiring precisa manter a falha por linha do CNJ inválido, que o `id_cnj: str | list[str]` do schema recusaria no lote inteiro.
- **STM:** `_clausula_do_termo`, tratado no PR do campo `tudo` (#702).

Pronto, para cada regra de entrada nova ou movida:

1. A regra está num validator do schema, e nenhum `raise ValueError` ou `raise TypeError` do client ou do download a repete.
2. `tests/<sigla>/test_<endpoint>_schema.py` testa a recusa e a aceitação pelo schema.
3. O contrato do tribunal testa a recusa pelo método público sem rede: `_request_with_retry` trocado por mock e `assert_not_called()`, ou `len(responses.calls) == 0`.
4. A troca de tipo de exceção ou de mensagem visível está no `CHANGELOG.md`, em `[Unreleased]` > **Changed**.

Duas guardas seguram a regra. `tests/test_entrada_validada_no_schema.py` reprova, em `courts/` e `aggregators/`, o `if` que lê `inp.<campo>` (ou um nome atribuído a partir dele, também na função aninhada) e levanta `ValueError` ou `TypeError`; o valor que volta de uma requisição não conta como derivado do `inp`, e a exceção deliberada fica em `PERMITIDOS`, com o motivo. Escapam dela a regra sobre o argumento cru, antes do schema (o `core` do TJES e o `tribunal` do DataJud eram assim), e o ajudante que recebe o campo com outro nome; a revisão cobre esses casos.

`tests/test_download_confia_no_schema.py` reprova o teste que monta o `inp` com `model_construct` (que pula o schema) e espera `TypeError`, `ValueError` ou `ValidationError`: essa recusa o usuário nunca alcança, e o teste mantinha viva a validação duplicada no download (TJMT, até o PR que trouxe esta regra). `model_construct` continua válido para montar payload sem validação ou para provocar erro do portal com outro tipo de exceção; o erro que o download levanta com `ValueError` (teto de páginas, opção ambígua) se testa com o `inp` montado pelo construtor, que valida. Limites das duas guardas estão nas docstrings delas.

### `session=` fica fora do schema pydantic (decisão #185)

Métodos públicos que aceitam `session: requests.Session | None = None` (caminho de transporte para reuso de cookies/TLS) **não declaram esse parâmetro no schema pydantic**. O parâmetro é detalhe de transporte, não filtro de backend, e a validação `isinstance(session, requests.Session)` fica centralizada em `juscraper.core.http.HTTPScraper._request_with_retry` — que levanta `TypeError` na fronteira quando recebe valor inválido. Tribunais ainda não migrados para `HTTPScraper` chamam essa mesma validação assim que migrarem (Fases 1-4 do refactor #194). Resolve #185.

### `BACKEND_DATE_FORMAT` é só formato de saída

Cada `Input*` declara um `BACKEND_DATE_FORMAT: ClassVar[str]` (default `"%d/%m/%Y"` para eSAJ; tribunais com backend ISO declaram `"%Y-%m-%d"`). Esse formato governa **apenas** o que sai para o backend — o que o pydantic guarda no campo e o que `validate_intervalo_datas` usa para parsear. Na **entrada** (kwargs vindos do usuário), o pipeline aceita as quatro variações de string (`DD/MM/AAAA`, `DD-MM-AAAA`, `AAAA-MM-DD`, `AAAA/MM/DD`) e também `datetime.date` / `datetime.datetime`, e coage para `BACKEND_DATE_FORMAT` antes da validação (refs #173). O autor de schema só precisa escolher o formato de saída e declarar; a tolerância de entrada é gratuita.

A data do usuário segue um caminho só, em `juscraper.utils.params`:

- **Conversão:** `coerce_brazilian_date` (ou `to_br_date`, que a embrulha para `DD/MM/AAAA`) para texto no formato do backend; `ler_data_usuario` quando o raspador precisa de `date` (pós-filtro local, como no TJPB e no TJMT).
- **Validação:** `validate_intervalo_datas`, que confere o formato de cada limite informado, também do limite sozinho, e, com os dois, a ordem e a janela. O valor ilegível levanta `ValueError` antes da requisição, em vez de ir ao backend.
- **Par de datas:** `converter_intervalo_usuario(datas, rotulo, BACKEND_DATE_FORMAT)` converte e confere o par sem completar o limite aberto; o limite ilegível levanta `ValueError` com os formatos aceitos na mensagem. Devolve os limites lidos, `(inicio, fim)` em `date`, para quem divide o intervalo sem reler o texto convertido (STF). Chamam-no o método que não passa por `apply_input_pipeline_search` (ComunicaCNJ, Falcão, STF), o próprio pipeline e o auto-chunk do eSAJ (`_normalize_auto_chunk_dates`), os dois antes de completar o limite aberto e só nos pares que o schema declara; o par que o schema não declara sai como `TypeError` de campo desconhecido.
- **Sem reconversão:** depois do pipeline, a data já está no `BACKEND_DATE_FORMAT`, e o cliente a repassa como está; `to_br_date(inp.x)` ou `coerce_brazilian_date(inp.x, ...)` sobre ela não faz nada e esconde de quem lê qual é o formato do portal. Se o portal recebe outro formato, o schema declara esse formato (TJGO, TJRN com `"%d-%m-%Y"`, TJTO). A exceção é o raspador com divisão por data (`baixar_com_teto` lê os limites em `AAAA-MM-DD`): o schema fica em ISO e o payload converte, como no `build_cjsg_payload` do TJPB.
- **Validador de schema:** o schema que recebe a data direto do usuário, sem o pipeline, a converte num `model_validator(mode="before")` que chama `converter_intervalo_usuario` com o `BACKEND_DATE_FORMAT` dele (DataJud, `data_ajuizamento_*`); o `ValueError` sai como `ValidationError`, subclasse dele.
- **Guarda:** `tests/core/test_datas_usuario.py` reprova, em `courts/` e `aggregators/` (validadores de schema incluídos), `strftime("%d/%m/%Y")` e a reescrita de `AAAA-MM-DD` por fatias, toda leitura de data com `strptime` ou `fromisoformat`, o conversor aplicado a um campo de `inp` (a reconversão) e a função que chama `coerce_brazilian_date` e `validate_intervalo_datas` juntas. A data do usuário é lida por `ler_data_usuario` ou `converter_intervalo_usuario`, e a do portal, por `ler_data_br` (parágrafo abaixo). Ficam em `PERMITIDOS`, com a justificativa, só as leituras que não são da data do usuário: a data ISO de resposta (TRF3, ComunicaCNJ, a agregação do STF), o instante de referência da pasta antiga do STF e os limites das janelas que a coleta do STF gravou na pasta (`Janela.da_chave`). As janelas da divisão do STF guardam `date` (na pasta, pela chave `AAAA-MM-DD_AAAA-MM-DD`; na pasta antiga, o pydantic as grava e lê como `AAAA-MM-DD`), e o limite do usuário chega a elas em `date`, devolvido por `converter_intervalo_usuario`.
- **Pronto:** a data nova do usuário entra pelo pipeline ou por `converter_intervalo_usuario`, e um teste de contrato confere que o limite sozinho ilegível levanta sem requisição.
- **Limites conhecidos:** instantes com hora passados pelo usuário (PDPJ, `data_atualizacao_*`) não passam por esse caminho e vão à API como vieram (ver **Intervalo de datas enviado ao backend**). A guarda só vê a reconversão escrita sobre `inp.<campo>`; um conversor próprio do raspador sobre a data do schema escapa dela.

Na **saída** (datas `DD/MM/AAAA` lidas do portal), a leitura é estrita e passa por `ler_data_br` (valor solto, com `com_hora=True` para aceitar `DD/MM/AAAA HH:MM[:SS]` e descartar a hora), `ler_data_hora_br` (a data com hora, que guarda a hora: a autuação e as movimentações do STM) ou `coerce_br_date_columns` (colunas do DataFrame), de `juscraper.core.parse_utils`: dia e mês com dois dígitos, ano com quatro e data possível. `strptime` ou `pd.to_datetime` com `"%d/%m/%Y"` escrito na chamada, tupla de formatos com ele e `dayfirst=True` fora deles reprovam (o formato passado por constante escapa da guarda, mas segue a mesma regra) em `tests/core/test_datas_br.py`; a coerção da entrada do usuário em `utils/params.py` é a exceção. A trava de documento fora da janela (`data_do_item` em `utils/divisao_por_data.py`) depende dessa leitura.

### Checklist ao adicionar um tribunal novo

1. Criar `courts/<xx>/schemas.py` com Input+Output para cada método **implementado**.
2. Herdar `SearchBase` + mixins aplicáveis; Output herda `OutputCJSGBase` + `OutputRelatoriaMixin`/`OutputDataPublicacaoMixin` conforme o parser entregue. Campos não-herdados do Output são declarados Optional.
3. Se o parser usa nomes divergentes do canônico (`classe_cnj`, `magistrado`, `nr_processo`, ...), renomear no parser antes de commitar — Output fica com o nome canônico.
4. Registrar em `tests/schemas/_registro.py`, em `EXPECTED_COURT_SCHEMAS` **e** `EXPECTED_COURT_OUTPUT_SCHEMAS`, e rodar `pytest tests/schemas/`.
5. Se já refatorado, wirar o schema no método público seguindo o pipeline canônico de `_esaj/base.py`.

## Docstrings de métodos públicos com kwargs

Métodos públicos que recebem filtros em `**kwargs` precisam documentá-los, pois `inspect.signature` não mostra os campos aceitos pelo schema. Escrever docstrings em português, no estilo Google (`Args:`, `Returns:`, `Raises:`), seguindo o método `EsajSearchScraper.cjsg` em `src/juscraper/courts/_esaj/base.py`. Para override com schema próprio, usar `TJSPScraper.cjsg` como referência.

Toda docstring do pacote segue o estilo Google, inclusive em funções de módulo e métodos sem filtros em `**kwargs`. O estilo numpy, com o título da seção sublinhado por traços (`Parameters` seguido de `----------` e entradas como `orgao : str`), sai quebrado na referência: o quartodoc lê as docstrings com o parser Google do griffe (`parser: google` em `docs/_quarto.yml`), que não reconhece essas seções e as publica como texto corrido, sem a tabela de parâmetros e com o tipo escrito à mão no lugar da anotação. O `quartodoc build` passa assim mesmo. O Ruff, configurado com `convention = "google"`, acusa `Returns` e `Raises` sublinhados como D416, por falta dos dois-pontos, mas não `Parameters` nem `Notes`, que não são nomes de seção do estilo Google; a correção é converter a docstring, não dispensar a regra. Quem reprova é `tests/test_docstring_griffe.py`, que recusa, em qualquer docstring do pacote, uma linha de texto seguida de uma linha só de `-` (três ou mais), inclusive com título próprio, como `Aliases deprecados`, e título em Markdown sublinhado.

O nome das seções que o estilo Google reconhece fica em inglês, porque é por ele que o griffe, parser usado pelo quartodoc, identifica a seção; `tests/test_docstring_secoes.py` reprova o nome traduzido, como `Argumentos:` ou `Retorno:`. Na seção de exemplos, escrever `Examples: Exemplo`: `Examples` faz o griffe ler as linhas `>>>` como código, e `Exemplo`, depois dos dois-pontos, é o título que a referência publica. Escrita só como `Exemplo:`, a seção vira texto livre, o Pandoc lê cada `>>>` como três citações aninhadas e o código sai colado num parágrafo, com aspas tipográficas. `tests/test_docstring_examples.py` reprova linha `>>>` fora dessa seção.

Em `Args:` e `Raises:`, a primeira linha de cada entrada traz o nome inteiro até os dois-pontos; nessas seções e em `Returns:`, as linhas de continuação levam recuo a mais. Em `Raises:`, uma exceção por entrada, repetindo a descrição quando ela for a mesma: numa entrada só, várias exceções separadas por vírgula viram um tipo único e, partidas em duas linhas, se perdem: o griffe guarda só a última ou descarta a seção inteira. Em `Returns:`, cada linha no recuo do item vira um retorno novo, e um único `pd.DataFrame` sai na referência como tabela de várias linhas; mais de um item só cabe em função que devolve `tuple`, um por elemento.

A entrada de `Returns:` traz só a descrição: o tipo vem da anotação de retorno da assinatura. Escrito antes dos dois-pontos, como em `pd.DataFrame: ...` ou `str: ...`, ele sai repetido na tabela. Só quando a assinatura não anota o retorno, escrever o tipo entre parênteses, como em `(dict[str, str]): ...`; numa função anotada, os parênteses sobrepõem a anotação. Sem anotação e sem parênteses, a referência sai sem tipo.

Em `Args:`, o parâmetro anotado na assinatura leva só o nome e a descrição, como em `pesquisa: Termo de busca livre.`: a referência mostra o tipo da anotação. Escrito entre parênteses, como em `pesquisa (str): ...`, ele se sobrepõe à anotação e passa a divergir dela na primeira mudança da assinatura. O tipo entre parênteses fica só para parâmetro sem anotação. Parâmetros anotados não se agrupam numa entrada (`inicio, fim: ...`): o griffe não acha o nome agrupado na assinatura e a referência sai sem tipo; escrever uma entrada para cada um. A descrição continua citando os valores aceitos, inclusive os deprecados, porque a anotação de um `Literal` aparece pelo nome do alias (`TipoDecisao`).

O `quartodoc build` passa em todos esses casos; quem reprova é `tests/test_docstring_griffe.py`.

Na API publicada (as classes de `quartodoc.sections` e os métodos públicos que a página delas mostra), todo parâmetro da assinatura tem entrada em `Args:`, inclusive `*args` e `**kwargs`, e todo retorno anotado, exceto `None`, tem seção `Returns:`: sem eles, a tabela da referência sai sem a linha, e o `quartodoc build` não avisa. O método com `**kwargs` também lista `TypeError` em `Raises:`, porque o schema recusa o nome desconhecido. Todo método principal publicado (fora stub, `*_download` e `*_parse`, que remetem a ele) traz `Examples: Exemplo`, com uma chamada curta e plausível, pelos nomes canônicos e sem depender de rede para fazer sentido (CNJ de exemplo como `"0000000-00.0000.0.00.0000"`, token como `"eyJhbGciOi..."`). Ficam de fora o stub (corpo só com a docstring e `raise NotImplementedError`) e o `*_download` com método principal, que remete a ele com `:meth:` (ver "Métodos de download"): neste, o `TypeError` e os parâmetros que a docstring do principal documenta, numa entrada de `Args:` ou num bullet de `**kwargs`, ficam documentados lá. Quem reprova é `tests/test_docs_secoes_publicadas.py`, que lê o pacote pelo griffe, como o quartodoc; o helper `tests/_api_publicada.py` diz o que a referência publica.

Na API publicada, a docstring é em português e com acento, inclusive a da classe (`"""Raspador do Tribunal de Justiça do Acre, ..."""`). `tests/test_docs_lingua.py` olha o texto corrido, fora de código entre crases, papel Sphinx, valor entre aspas, `Literal[...]`, nome de entrada de `Args:` e linhas `>>>`, e reprova palavra em inglês (`the`, `and`, `with`...), palavra que sem acento não existe em português (`nao`, `pagina`, `decisao`, a lista `SEM_ACENTO`, e todo final `-ao`, `-aos` e `-oes`) e alguns contextos de palavra que existe com e sem acento (`não e`, `não esta`, `API publica`). A lista é heurística: palavra nova que aparecer sem acento entra em `SEM_ACENTO`. Para acentuar em lote, partir das exclusões do próprio teste (`texto_corrido`, `_IDENTIFICADOR`): a primeira passada da acentuação de 28/11/2026 (#415) mudou nomes de parâmetro e valores de `Literal`. Também ficam de fora hosts (`jurisprudencia.tjpi.jus.br`), siglas com duas maiúsculas (`TREs` virou "Três") e ênclise (`conferi-la` virou "conferi-lá"); antes do regex, trocar `"""` por um marcador, senão o padrão de valor entre aspas engole a docstring de uma linha. Palavra que existe com e sem acento (`e`/`é`, `esta`, `publica`, `tem`/`têm`) só se decide pelo contexto, à mão. Rodar `tests/schemas/test_docstring_parity.py` logo depois do script. O stub publicado diz no resumo que o endpoint não está implementado e lista o `NotImplementedError` em `Raises:`:

```text
"""Consulta processual de primeiro grau: não implementada para o TJAP.

Raises:
    NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
"""
```

As docstrings fora da API publicada (módulos internos, funções de `parse.py` e `download.py`) ainda não seguem essa regra, e o teste não as cobre (#415).

### Filtros e aliases

- Listar em `**kwargs` os filtros do schema correspondente, com os mesmos nomes e tipos (ver "Tipo dos filtros em `**kwargs`" abaixo); citar o schema em `See Also:`, com A maiúsculo, porque é o nome de seção que a regra D405 do Ruff aceita e arquivo novo não tem dispensa dela. Mudanças de campos e docstring devem entrar juntas.
- Acrescentar a semântica que o modelo não expressa: interpretação do filtro, formato exigido pelo backend e exemplo de uso. Indicar nomes de campos do backend quando isso explicar por que um filtro exige IDs internos.
- Documentar defaults não óbvios e o significado de `None` para cada filtro; não presumir que todo campo seja opcional.
- Enquanto um endpoint aceitar alias deprecado (`pop_deprecated_alias`, `resolve_deprecated_alias`), listá-lo em seção própria, informando o `DeprecationWarning` sem remover o campo canônico da documentação.

Estrutura para o método principal, adaptando parâmetros explícitos, filtros e exceções ao endpoint:

```text
"""Pesquisa jurisprudência de segundo grau do tribunal.

<Efeitos específicos, como delegação e limpeza de downloads.>

Args:
    pesquisa: <Semântica e restrições da busca; o tipo vem da assinatura.>
    paginas: Páginas 1-based; None busca todas.
    **kwargs: Filtros aceitos por :class:`<InputDoEndpoint>`:

        * ``<campo_do_schema>`` (<tipo>): <Semântica do filtro.>

Raises:
    TypeError: Quando todos os erros são kwargs desconhecidos.
    ValidationError: Para os demais erros de validação do schema.
    <ExcecaoEspecifica>: <Condição validada antes do pydantic.>

Avisos:
    ``<CategoriaDoAviso>``: <Condição em que o método emite o aviso.>

Returns:
    <Colunas principais e significado do resultado, sem o tipo, que vem
        da assinatura; a continuação leva recuo a mais.>

Examples: Exemplo
    >>> <Chamada pública válida, usando nomes canônicos.>

See Also:
    :class:`<InputDoEndpoint>`: fonte dos filtros aceitos.
"""
```

Avisos que o método emite com `warnings.warn` vão em `Avisos:`, em texto livre e só quando houver o que documentar. Não usar `Warns:`, a seção do estilo Google para isso: o quartodoc, até a 0.11.1, não a renderiza, o `quartodoc build` termina em `NotImplementedError: Unsupported type: ...DocstringSectionWarns` e o site deixa de ser publicado. `Avisos:` sai na referência como cabeçalho seguido do texto da seção, como `Aliases deprecados:`. Para conferir antes do PR: `uv sync --extra dev --extra docs` e `cd docs && uv run quartodoc build`. O `quarto render` local não serve para conferir: em 28/11/2026 (Quarto 1.10.18) terminou em menos de 1 s, sem gerar `_site/`, e acrescentou `**/*.quarto_ipynb` ao `docs/.gitignore`. Ler os `.qmd` gerados em `docs/reference/` (os papéis Sphinx aparecem crus ali, porque o `sphinx_roles.lua` só roda no render; apagar antes os que sobraram de outras branches, ignorados pelo git) e, para o HTML final, o site publicado, que o workflow `Docs - Publish` refaz a cada push na `main`.

Uma lista em Markdown (itens com `*` ou `-`) só sai como lista se tiver linha em branco antes ou abrir uma seção que o griffe reconhece; colada a uma linha de texto, o Pandoc a junta ao parágrafo, com os `*` no meio da frase. Por isso o título da seção de aliases é exatamente `Aliases deprecados:`, sozinho na linha e sem linha em branco logo abaixo (com ela, o griffe também não abre a seção): com texto a mais, como `Aliases deprecados (popados com DeprecationWarning):`, o griffe não o reconhece e a lista de aliases sai como texto corrido. Pelo mesmo motivo de título publicado, a seção de remissões é `See Also:`, com A maiúsculo: o título da página copia o da docstring, e `See also:` sairia diferente das demais. `tests/test_docstring_griffe.py` reprova a lista colada ao texto, em texto livre e em seção como `Aliases deprecados:` e `Avisos:`, e qualquer título `Nome:` que o griffe deixa de abrir como seção por causa de linha em branco abaixo dele ou da falta dela acima (o griffe registra o caso em DEBUG como "Possible section skipped" ou "Possible admonition skipped"); `tests/test_docs_interlinks.py` reprova `See also:`. Ainda sai como texto corrido a lista de filtros dentro da entrada `**kwargs:` de `Args:`, porque o quartodoc publica cada parâmetro numa célula de tabela, que não comporta lista; a forma de corrigir isso está em aberto.

Em `See Also:`, o quartodoc transforma cada papel Sphinx, como `` :class:`InputCJSGTJMG` ``, em link Markdown, e quem resolve esse link é o filtro `interlinks`, guardado em `docs/_extensions/interlinks/` e declarado em `docs/_quarto.yml` depois de `quarto`. Com o nome curto, que é a convenção, o papel sai na referência como código, sem link, exceto `:meth:`, descrito abaixo. Um nome com dígito, como `InputCJSGTRF5`, fica fora da conversão do quartodoc e passa pelo `docs/sphinx_roles.lua`, descrito abaixo, com o mesmo resultado. O título `See Also:` ocupa a linha sozinho, com linha em branco acima e o conteúdo recuado logo abaixo; fora disso o griffe lê o bloco como texto e a seção não aparece na referência. `tests/test_docs_interlinks.py` reprova o título fora do formato e o `docs/_quarto.yml` sem o filtro; o CI roda esses testes no workflow `Testes`.

Fora de `See Also:`, e dentro dela quando o nome tem dígito, o quartodoc deixa o papel como está, e o Markdown o publicaria cru, `:meth:` seguido do nome em código. É o caso da linha `**kwargs: Filtros aceitos por` do modelo acima, da referência ao método principal nos pares de download e do texto livre. Quem converte esses papéis é `docs/sphinx_roles.lua`, filtro do projeto declarado em `docs/_quarto.yml` entre `quarto` e `interlinks`: ele escreve o mesmo link que o quartodoc escreve em See Also, então as duas seções saem iguais, e aceita nome com dígito. O filtro reconhece só os papéis da tabela `ROLES` dele, sem letra ASCII, dígito ou sublinhado colado antes; fora disso o papel sai cru. O nome também não pode ter título explícito, como `` :meth:`texto <alvo>` ``, nem dois-pontos, porque o `interlinks` não os interpreta e a página mostra código com o texto errado ou vazio. `tests/test_docs_papeis_sphinx.py` reprova esses casos em qualquer docstring do pacote, de módulo, classe, função ou atributo, e o `docs/_quarto.yml` sem o filtro ou com ele fora de ordem. O CI roda esse gate sem o Quarto, e aí o teste que executa o filtro real é pulado; quem alterar `docs/sphinx_roles.lua` roda `uv run pytest tests/test_docs_papeis_sphinx.py` com o Quarto instalado antes do PR.

O `:meth:` com nome curto, como `` :meth:`cjsg` ``, vira link para o método da classe que a página documenta, nas duas seções, porque o filtro qualifica o nome pela classe antes de o `interlinks` procurá-lo. Isso só funciona quando o método é público e definido na própria classe, que é o que o quartodoc documenta; herdado ou privado sai como código, sem aviso no build, e `tests/test_docs_papeis_sphinx.py` reprova esse caso nas classes publicadas. O nome curto é, então, a forma certa de citar outro método da mesma classe, inclusive o método principal num par `*_download`. Método de outra classe pede o caminho completo, `` :meth:`juscraper.courts.tjsp.client.TJSPScraper.cjsg` ``, e só vira link se a classe estiver na referência (com `~` na frente, o texto do link mostra só o nome do método); nome com ponto mas sem o caminho completo, como `` :meth:`EsajSearchScraper.cjsg` ``, sai como código.

### Tipo dos filtros em `**kwargs`

Os filtros em `**kwargs` não têm anotação, então o tipo entre parênteses de cada bullet é o que a referência mostra, e ele copia o que o schema aceita:

- a anotação do campo, com `| None` quando o campo aceita `None` (`str | None`, `bool`, `Literal["T", "R"]`);
- o `json_schema_input_type` do `BeforeValidator`, quando o campo o declara: em `IdFiltro`, `int | str | list[int | str] | None`;
- `str | date | None` nos campos de data que o cliente converte de `date` antes do pydantic: os de `DATE_CANONICAL` (`src/juscraper/utils/params.py`) e, no Falcão, `data_juntada_*` (`datetime` é subclasse de `date`; a descrição cita os dois).

`Literal` curto vai por extenso, em aspas duplas: `Literal["ementa", "inteiro_teor"]`. Quando ele não cabe na linha do bullet, escrever o nome do alias definido no módulo do schema ou do scraper, como `BaseCJSGTRF3` no TRF3 ou `CompetenciaAceita | None` no TJRJ, e listar os valores na descrição: a referência mostra o nome como texto, sem link nem valores. Valores deprecados não entram no tipo.

Campo que aceita mais do que a anotação por um `field_validator(mode="before")` ou por conversão no cliente, como o `int` que o TJRJ converte em `str`, entra em `AMPLIADOS` de `tests/schemas/test_docstring_parity.py`, com o tipo aceito e o motivo, pela classe que declara o validador.

### Métodos de download

Exemplos e a lista de filtros ficam no método principal, como `cjsg` ou `cjpg`. O par `*_download` descreve somente suas diferenças, como `diretorio` e o retorno do caminho, e remete ao principal sempre com a mesma frase, em geral logo depois do resumo:

```text
Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a lista completa.
```

Isso evita manter uma segunda lista que pode divergir do schema, e a remissão se lê igual em todas as páginas. Diferença do download vem na frase seguinte, como "Levanta nos mesmos casos de :meth:`cjsg`.". A frase só vale quando o principal tem a lista que ela promete, numa seção `Aliases deprecados:` ou em bullets de filtros na entrada `**kwargs`. O `cpopg_download` do PJe (TRF1, TRF5, TJPE), do TRF3 e do TRF6 e o `cposg_download` do TRF3 e do TJMG não têm essa lista no principal e recusam parâmetros dele (`download_pecas`, `diretorio`): documentam os próprios parâmetros em `Args:` e citam o principal com `:meth:`. Eles ficam em `DOWNLOAD_SEM_FRASE`, em `tests/schemas/test_docstring_parity.py`, cada um com o motivo. O `*_parse` diz de onde vem a entrada citando o `*_download` irmão com `:meth:`, em geral na entrada de `Args:` (`resultados_brutos: Lista devolvida por :meth:`cjsg_download`.`).

### Cobertura de paridade

`tests/schemas/test_docstring_parity.py::test_docstring_lists_schema_fields` confere, nos endpoints de `CASES`, que cada campo do schema está documentado: o parâmetro explícito da assinatura numa entrada de `Args:`, o filtro de `**kwargs` num bullet com o mesmo nome, sem bullet a mais.

`CASES` não é escrito à mão: sai dos mapas `EXPECTED_COURT_SCHEMAS` e `EXPECTED_AGGREGATOR_SCHEMAS` de `tests/schemas/_registro.py`, um caso por método com `**kwargs`, na classe que o define. `test_metodo_publico_com_kwargs_tem_paridade_registrada` reprova método público com `**kwargs` de qualquer classe na hierarquia de um raspador registrado em `juscraper._SCRAPERS` (inclusive base e mixin) que não esteja em `CASES` nem em `SEM_PARIDADE`. Método novo com schema entra no mapa; `SEM_PARIDADE` é só para quem não tem filtros a conferir, com o motivo. Stubs e `*_download` ficam de fora (estes, com o teste de remissão, abaixo).

`test_docstring_declares_schema_types` aplica aos mesmos casos as regras de "Tipo dos filtros em `**kwargs`".

`test_download_docstring_references_toplevel` exige, em todo método público `*_download` cujo método principal (o mesmo nome sem `_download`) recebe `**kwargs`, a frase de remissão acima, com o texto corrido (a quebra de linha não conta); nos de `DOWNLOAD_SEM_FRASE`, só o `:meth:` para o principal. `test_download_sem_frase_nao_tem_entrada_obsoleta` reprova entrada de `DOWNLOAD_SEM_FRASE` que deixou de ser par. Os pares saem do próprio pacote, em `DOWNLOAD_REFERENCE_CASES`, sem registro manual. `test_parse_cita_o_download` exige, em todo `*_parse` público com `*_download` irmão, o `:meth:` para ele. Se houver necessidade de listar filtros também em um download, justificar a exceção no PR e estender `_casos` para que a lista tenha cobertura de paridade.

Executar `uv run pytest tests/schemas/test_docstring_parity.py` após alterar esses contratos.

## Adding an eSAJ tribunal

A família eSAJ (TJAC/TJAL/TJAM/TJCE/TJMS/TJSP) compartilha a infra em `src/juscraper/courts/_esaj/`. Para adicionar um novo tribunal eSAJ:

### 1. Caso típico (5 eSAJ-puros) — ~8 linhas

```python
# src/juscraper/courts/tjXX/client.py
from .._esaj.base import EsajSearchScraper

class TJXXScraper(EsajSearchScraper):
    BASE_URL = "https://esaj.tjXX.jus.br/"
    TRIBUNAL_NAME = "TJXX"
```

O scraper herda `cjsg`, `cjsg_download`, `cjsg_parse`, validação via `InputCJSGEsajPuro`, retry/paginação/latin-1, e `OutputCJSGEsaj`.

### 2. Customização pontual (TJCE — TLS)

```python
class TJXXScraper(EsajSearchScraper):
    BASE_URL = "..."
    TRIBUNAL_NAME = "..."

    def _configure_session(self, session: requests.Session) -> None:
        session.mount("https://", CustomTLSAdapter())
```

O adaptador herda de `juscraper.core.tls.ContextoTLSAdapter` e define só o contexto. A base o aplica na conexão direta (`init_poolmanager`) e na conexão via proxy (`proxy_manager_for`): com `HTTPS_PROXY` definido, o `requests` não usa o pool de `init_poolmanager`, e um adaptador que sobrescreva só esse método perde o contexto atrás de proxy.

```python
import ssl

from urllib3.util.ssl_ import create_urllib3_context

from juscraper.core.tls import ContextoTLSAdapter


class CustomTLSAdapter(ContextoTLSAdapter):
    def contexto_ssl(self) -> ssl.SSLContext:
        ctx = create_urllib3_context()
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
        return ctx
```

O teste do adaptador confere o contexto nos dois caminhos, como `tests/tjce/test_tls_granular.py`.

### 3. API divergente (TJSP)

```python
class TJXXScraper(EsajSearchScraper):
    BASE_URL = "..."
    TRIBUNAL_NAME = "..."
    INPUT_CJSG = InputCJSGTJXX        # pydantic próprio quando a API diverge
    CJSG_CHROME_UA = True              # quando o eSAJ precisa de UA browser

    def _build_cjsg_body(self, inp: BaseModel) -> dict:
        # sobrescrever quando o form body tem shape diferente
        ...
```

### 4. Hooks disponíveis

- `_configure_session(session)` — montar adapters HTTP customizados (TLS, cookies, etc.)
- Atributo de classe `CJSG_CHROME_UA` (default `False`)
- `_build_cjsg_body(inp)` — trocar o builder do form body quando diverge do default `build_cjsg_form_body`
- Atributos de classe `INPUT_CJSG` e `INPUT_CJPG`: o schema do tribunal, onde fica a regra de entrada dele (TJSP: limite de 120 caracteres de `pesquisa`). O auto-chunk monta o schema antes de dividir a busca em janelas, e a recusa chega ao usuário em vez de virar falha de janela

**Não adicionar `if tribunal == "X"` no código compartilhado.** Se a particularidade não encaixar via hook/atributo, prefira um scraper próprio fora da família em vez de vazar a diferença na base.

### 5. Quando generalizar algo para `_esaj/` (regra de promoção sob demanda)

Aplicar a **Regra de generalização** em `CLAUDE.md` > **Arquitetura**. Validators, exceções e helpers específicos permanecem no diretório do tribunal enquanto não houver evidência para compartilhá-los. Os hooks de `EsajSearchScraper` permitem essas diferenças sem condicionar o código comum ao nome do tribunal.

## Política de deprecação

Ao alterar uma API pública, aplicar esta política, definida a partir da [issue #150](https://github.com/jtrecenti/juscraper/issues/150) e dos [estágios do lifecycle do tidyverse](https://lifecycle.r-lib.org/articles/stages.html). O juscraper adota os estágios, mas usa transições curtas, proporcionais ao uso e ao custo de manter compatibilidade em uma biblioteca de raspagem. Não há prazo mínimo em meses ou anos.

### Estágios

O estágio pode se aplicar a um endpoint, parâmetro ou valor aceito. Registrar exceções na docstring e na documentação da API; `stable` é o padrão quando não houver indicação explícita.

| Estágio | Contrato |
| --- | --- |
| `experimental` | Interface em avaliação, identificada como tal na documentação. Pode mudar ou desaparecer sem ciclo prévio de aviso; registrar a quebra e a migração no changelog. |
| `stable` | Interface recomendada. Quebras deliberadas passam pelo fluxo de deprecação abaixo. A estabilidade da API não garante disponibilidade do portal do tribunal. |
| `superseded` | Há alternativa recomendada, mas a API continua suportada, sem aviso e sem retirada prevista. Recebe correções críticas, sem novas funcionalidades. Para retirá-la, passar antes a `deprecated`. |
| `deprecated` | Retirada prevista. O uso ainda funciona e emite `DeprecationWarning` com a alternativa, quando existir. |

### Fluxo de mudança

1. No PR que inicia a deprecação, justificar a quebra, identificar os endpoints afetados e registrar a versão de início e a versão-alvo de remoção em `CHANGELOG.md`, na categoria `Deprecated` de `[Unreleased]`. Para aliases, incluir a tabela nome antigo → nome canônico. Descrever a migração em `docs/api-conventions.qmd` ou na documentação do endpoint; se não houver substituto, dizer isso explicitamente.
2. Enquanto houver compatibilidade, emitir `DeprecationWarning` e testar tanto o aviso quanto o resultado ou payload equivalente ao uso canônico. Para aliases, reutilizar `pop_deprecated_alias` ou `resolve_deprecated_alias`, conforme o caso. Para um valor deprecado de parâmetro (o nome continua, o valor muda), usar `resolve_deprecated_value` (`src/juscraper/utils/deprecacao.py`). Emitir o aviso por `juscraper.core.avisos.avisar`, que o atribui ao código de quem chamou a biblioteca sem `stacklevel` contado à mão; `warnings.warn` direto reprova em `tests/core/test_avisos.py`. O aviso deve orientar a migração; o changelog é a fonte das versões. O Python pode ocultar essa categoria por padrão: conferir a migração com `uv run python -W default::DeprecationWarning script.py`.
3. Como regra, publicar o aviso em pelo menos uma versão antes da remoção. Antes da 1.0, a próxima versão menor pode encerrar a transição; a partir da 1.0, reservar remoções de API estável para versões maiores. Exceções ao aviso prévio ficam restritas a APIs experimentais ou mudanças externas que tornem impossível manter o comportamento anterior, com motivo e impacto registrados no PR e no changelog. Correções de bugs não exigem preservar o comportamento incorreto.
4. No PR de remoção, conferir a versão anunciada, excluir a compatibilidade e atualizar testes, docstrings e guia de migração juntos. Testar que o uso antigo falha, sem ser ignorado pelos helpers que consomem `**kwargs`, e que a alternativa continua funcionando. Registrar em `Removed` de `[Unreleased]`, preservando entradas de versões já publicadas. Usar uma etapa `defunct`, com erro explicativo e indicação do substituto, somente quando a mensagem ajudar a migração; não manter wrappers sem prazo apenas para adiar a remoção.

### Limpeza da 0.7.0

Na 0.7.0, todos os aliases, valores e atalhos posicionais deprecados até então saíram de uma vez, inclusive os deprecados na 0.6.0 e os que tinham a 1.0 como alvo, por decisão do mantenedor: com a base de usuários ainda pequena, manter as duas formas custava mais que a migração. A lista está em `Removed` da 0.7.0, no `CHANGELOG.md`. Deprecações novas seguem o fluxo acima.

## Changelog

- Registrar apenas efeitos para quem usa a API pública: funcionalidades, filtros, correções observáveis, breaking changes e deprecações. Deprecações incluem a tabela de aliases. Correção de docstring que orientava o usuário incorretamente também entra.
- Refatorações internas, testes, tooling e documentação sem efeito público não precisam de entrada. O workflow `Changelog` (`.github/workflows/changelog.yml`) reprova o PR que muda `src/juscraper/` sem tocar o `CHANGELOG.md`; quando a mudança não tem efeito público, a etiqueta `sem-changelog` dispensa a entrada.
- Seguir as categorias de Keep a Changelog já usadas no arquivo. Novas entradas ficam em `[Unreleased]`, acima das versões publicadas, que são imutáveis.
- Consolidar o mesmo efeito em uma entrada com a lista de tribunais afetados, inclusive em PRs com vários commits. Separar apenas quando o efeito divergir entre tribunais.
