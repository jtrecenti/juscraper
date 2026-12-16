# CLAUDE.md

juscraper é uma biblioteca Python para coletar dados de tribunais e agregadores brasileiros. A entrada pública é `juscraper.scraper()`; as implementações ficam em `src/juscraper/courts/` (famílias compartilhadas em pacotes com `_`, como `_esaj/` e `_trf/`) e `src/juscraper/aggregators/`. As regras abaixo valem para qualquer mudança; o detalhe está em `CONTRIBUTING.md` > **Internal Dev Guide**.

## Desenvolvimento

```bash
uv sync --extra dev                         # ambiente + instalação editável
uv run pre-commit install                   # hooks de lint e typecheck
uv run pytest -n 4 tests/<área afetada> tests/test_*.py  # afetados + gates da raiz; a suíte inteira roda no CI
uv run pre-commit run --files <arquivos>    # antes de concluir uma alteração
```

- Em mudança de API ou schema, incluir `tests/schemas/` nos testes afetados, além do `tests/<sigla>/` do tribunal (as regras de um tribunal só ficam em `tests/<sigla>/test_cjsg_schema.py`).
- Testes importam o pacote instalado, sem alterar `sys.path`.
- O typecheck que reprova é o hook `mypy` do pre-commit (`uv run pre-commit run mypy --all-files`); `uv run mypy src` usa outro ambiente e não é gate (regras em `CONTRIBUTING.md` > **Gate de tipos**).
- `# noqa` só para exceção deliberada, com código completo e justificativa. Dívida de lint se corrige no código, não em `# noqa` nem em `ruff.toml`.

## Arquitetura

- **Regra de generalização:** mover para `_<familia>/` ou criar mixin/base só com **2+ ocorrências concretas**. Duplicar com 1 caso é mais barato que abstrair errado.
- Nas famílias, acomodar diferenças por hooks/atributos ou manter scraper próprio; nunca `if tribunal == "X"` no código compartilhado.
- A seleção `paginas` chega ao raspador como `Paginas` (opaca, sem laço nem `len`) e só é lida pelos helpers do pacote `utils/pagination/`; o laço de páginas comum é `baixar_paginas_pedidas`, e o que muda entre portais entra nele como gancho (`CONTRIBUTING.md` > **Seleção de páginas**).

## Testes

- Mudança em parser exige sample de resposta real e teste do formato afetado. Formato que aparece em mais de um tribunal da família precisa de sample de cada um: procurar antes nos samples existentes e gravar o que faltar pelo script de `tests/fixtures/capture/<sigla>.py`.
- Teste que acessa rede leva o marker `integration`. Todo endpoint público tem teste `integration` ou está em `SEM_INTEGRACAO` (`tests/test_integracao_por_endpoint.py`), com o motivo. Ao mexer num tribunal, rodar a integração dele localmente antes do PR.
- Antes de refatorar um tribunal, seus contratos devem passar. Wiring de schema vai em PR separado do PR de contratos; se a issue de contratos deixar o wiring em aberto, abrir follow-up.

## Antes de mexer em

| Área | Ler |
| --- | --- |
| Novo raspador | `CONTRIBUTING.md` > **Adding a new tribunal** (e **Adding an eSAJ tribunal**) |
| Parâmetros, aliases, datas, paginação | `docs/api-conventions.qmd` e `CONTRIBUTING.md` > **Política de deprecação** |
| Schemas pydantic | `CONTRIBUTING.md` > **Schemas pydantic** |
| Docstrings com filtros em `**kwargs` | `CONTRIBUTING.md` > **Docstrings de métodos públicos com kwargs** |
| HTTP, retry, falhas por linha, coleta parcial | `CONTRIBUTING.md` > **Falhas HTTP, falhas por linha e coleta parcial** |
| Pausa de `sleep_time` entre pedidos (`IntervaloEntrePedidos`) | `CONTRIBUTING.md` > **Falhas HTTP, falhas por linha e coleta parcial** > **Pausa entre pedidos** |
| Extra opcional (import tardio, mensagem de instalação, extra ausente nos testes) | `CONTRIBUTING.md` > **Falhas HTTP, falhas por linha e coleta parcial** > **Extra opcional ausente** |
| Thread worker, Playwright síncrono, Ctrl-C na espera pelo navegador (`rodar_em_thread_interrompivel`, `ctrl_c_na_espera`) | `CONTRIBUTING.md` > **Falhas HTTP, falhas por linha e coleta parcial** > **Espera interrompível pelo navegador** |
| Busca que o portal recusa (sem termo ou campo) ou página de bloqueio | `CONTRIBUTING.md` > **Falhas HTTP, falhas por linha e coleta parcial** > **Recusa e bloqueio do portal** |
| Laço de páginas, `paginas` explícito | `CONTRIBUTING.md` > **Seleção de páginas** |
| Intervalo de data enviado ao backend (hora no limite, `range`, fuso) | `CONTRIBUTING.md` > **Intervalo de datas enviado ao backend** |
| Leitura de HTML (`lxml.html`, `juscraper.core.html`, armadilhas de `.tail`/`is not None`) | `CONTRIBUTING.md` > **Leitura de HTML (`lxml.html` e `juscraper.core.html`)** |
| Contagem de páginas/resultados em HTML | `CONTRIBUTING.md` > **Contagem de páginas e resultados em HTML** |
| Conferir resposta antes de ler (tipo da página, contagem ausente, página vazia ou repetida) | `CONTRIBUTING.md` > **Contagem de páginas e resultados em HTML** > **Conferência de cada resposta** |
| Raspador novo ou que passa a paginar: casos em `tests/<sigla>/_conferencia.py` | `CONTRIBUTING.md` > **Conferência de cada resposta** (gate de comportamento) |
| Comportamento de portal ou API que entrega dado incompleto, trocado ou fora do filtro sem erro (descoberto, medido ou contornado) | `CONTRIBUTING.md` > **Condutas dos sistemas**: o caso entra em `docs/condutas-dos-sistemas.qmd` no mesmo PR |
| Samples, integração, CI, rodar testes localmente | `CONTRIBUTING.md` > **Tests** (com **Rodar os testes localmente** e **Integração local**) |
| Gravar, regravar ou editar sample; script de captura; nome em teste (pseudonimização, `tests/fixtures/capture/_pseudonimizar.py`) | `CONTRIBUTING.md` > **Tests** > **Dados pessoais nos samples** |
| `cjsg` do TJPE (área fechada) | `CONTRIBUTING.md` > **`cjsg` do TJPE** |
| Peças do `_trf` (`download_pecas` no TRF5 e no TJPE) | `CONTRIBUTING.md` > **Peças baixadas com a consulta** > **Estado-alvo das peças do `_trf`** |
| TLS de navegador (`core/tls_navegador.py`, `TLSNavegadorAdapter`) | `CONTRIBUTING.md` > **TLS de navegador (`core/tls_navegador.py`)** (estado-alvo, definição de pronto e limites conhecidos) |
| STM (qualquer método de `courts/stm/`) | `CONTRIBUTING.md` > **Área STM** (estado-alvo, definição de pronto e limites conhecidos) |
| Seção Contribuidores do README, `.mailmap`, `contribuidores.toml`, crédito no CHANGELOG | `CONTRIBUTING.md` > **Contribuidores** e **Changelog** |
| Lint, tipos e complexidade | `CONTRIBUTING.md` > **Política de lint e adoção gradual** (com **Gate de tipos**) e **Complexidade de código (lizard + complexipy)** |

## API pública e changelog

- Preservar nomes canônicos e aliases deprecados. Quebra deliberada segue `CONTRIBUTING.md` > **Política de deprecação**.
- `CHANGELOG.md` registra só efeitos para quem usa a API pública, em `[Unreleased]` (regras em `CONTRIBUTING.md` > **Changelog**). PR que muda `src/juscraper/` sem efeito público leva a etiqueta `sem-changelog`.

## Worktree e GitHub

- Trabalhar em branch de feature e worktree dedicada: reutilizar a da sessão, se houver; senão, criar a partir da branch do PR ou de `origin/main`, preservando o checkout existente. Remover só a worktree criada pela própria sessão, sem trabalho pendente e sem vínculo com a ferramenta que gerencia a sessão.
- Nunca enviar commits para `main`: push na branch e PR. Merge autorizado: `gh pr merge <n> --merge --delete-branch`. Nota de revisão no próprio PR: `gh pr review --comment`.
- Commits, PRs, comentários de issue, revisões, docstrings de `src/` e arquivos de `docs/` em português. As páginas e os notebooks de `docs/` ainda em inglês são traduzidos pelos lotes da #415; página nova ou reescrita já sai em português. Commits e PRs levam a área no início (`TJMT: ...`, `fix(tjro): ...`).
