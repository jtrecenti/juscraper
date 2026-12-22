# Política de lint e adoção gradual

Parte do guia de desenvolvimento. O índice das áreas está em `CONTRIBUTING.md` > **Antes de mexer em**.

O Ruff aplica a régua estrita a `src/`, `tests/` e `scripts/`, exceto às amostras em `tests/*/samples/` e aos notebooks (`*.ipynb`), que são páginas da documentação. `pyproject.toml` define as regras, as opções e as dispensas permanentes de testes e de `scripts/` (CLIs de manutenção, em que o `print` é a saída e o `subprocess` chama git, uv e o próprio Python); `src/` e `scripts/` não têm dispensa temporária, e o controle recusa no `ruff.toml` qualquer caminho fora de `tests/`. `ruff.toml` estende essa configuração e concentra as dispensas temporárias dos testes, por arquivo e código completo, como `ARG001`, sem padrões de diretório ou famílias inteiras. As configurações aninhadas dos agregadores foram incorporadas à política central. Refs [#367](https://github.com/jtrecenti/juscraper/issues/367).

A versão do Ruff é fixa no extra `[dev]`, no pre-commit e em `tool.ruff.required-version`. Uma atualização de versão precisa manter esses pontos alinhados e revalidar a lista de dispensas. O gate não mede complexidade cognitiva ou ciclomática; essa adoção continua na [#307](https://github.com/jtrecenti/juscraper/issues/307).

## Alcance das dispensas

Uma dispensa vale para todas as ocorrências daquela regra naquele arquivo. Portanto, uma função nova em arquivo dispensado também pode violar a regra dispensada. O gate não limita a contagem de ocorrências nem confere apenas as linhas do diff. Arquivos novos entram sem dispensas, e regras não dispensadas continuam exigidas nos arquivos antigos.

O controle de dispensas confere a lista de `ruff.toml`, e o de `# noqa`, a de `scripts/noqa_aceitos.toml` (só `src/`). Uma mudança em `ignore`, `per-file-ignores` ou `extend-exclude` no `pyproject.toml` altera a régua inteira e depende de revisão do diff.

Um comentário `# noqa` silencia a regra só naquela linha, sem passar pela lista. Ele é aceito para exceções deliberadas, não para dívida: cite o código completo e justifique na própria linha ou no comentário acima (`except Exception as exc:  # noqa: BLE001 - resiliência por item`). Dois controles do Ruff valem para ele: `PGH004` rejeita `# noqa` sem código, que silenciaria todas as regras da linha, e `RUF100` rejeita o `# noqa` obsoleto, que não silencia mais nada, como a dispensa obsoleta em `ruff.toml`. Os códigos do pycodestyle e do pyflakes (como `E231` e `F401`) e a ordem dos imports (`I`) também são do Ruff, que substituiu o flake8 e o isort, e o `RUF100` confere os `# noqa` deles. Enquanto `ruff.toml` dispensa uma regra num arquivo, um `# noqa` dela nesse arquivo é redundante e o `RUF100` o acusa; a exceção deliberada entra quando a dispensa sair. Em `src/`, o `lint-policy` confere cada `# noqa: CÓDIGO` contra `scripts/noqa_aceitos.toml` e exige ` - motivo` na linha (ver **Estado-alvo de `src/`**); em `tests/` e `scripts/`, o uso de `# noqa` no lugar de correção depende de revisão do diff. Decidido na [#401](https://github.com/jtrecenti/juscraper/issues/401).

Os testes têm uma política permanente própria: aceitam `assert`, dispensam anotações de tipo e não exigem docstrings. Uma docstring existente continua sujeita às regras de formato selecionadas. A tabela correspondente em `pyproject.toml` é a fonte dessa política.

## Estado-alvo de `src/` e definição de pronto

O estado-alvo de `src/` é nenhuma entrada em `ruff.toml`: o código do pacote cumpre a régua inteira, e o que fica de fora dela é exceção deliberada, escrita na própria linha. Esse estado foi alcançado em 01/12/2026, e o `lint-policy` passou a recusar caminho de `src/` no `ruff.toml` (a base de uma branch anterior ainda pode tê-los, e retirá-los passa). A área se mantém pronta quando:

- `ruff.toml` não tem nenhum caminho de `src/`;
- cada exceção restante é um `# noqa: CÓDIGO - justificativa` na linha que viola a regra e consta de `scripts/noqa_aceitos.toml`, com o critério que a aceita (`arquivo`, `codigo`, `criterio`). O `lint-policy` reprova o `# noqa` de `src/` que não está na lista, o que não tem justificativa na linha (` - motivo`) e a entrada da lista sem `# noqa` no arquivo. A lista só cresce com revisão do critério: dívida se corrige no código;
- cada regra que tem exceção recorrente segue o critério abaixo, e o que não valeu a pena corrigir está em **Limites conhecidos**.

Critérios por regra:

- **Docstrings (`D1xx`, `D2xx`, `D4xx`):** corrigir sempre, inclusive no `__init__` público, na forma de "Docstrings de métodos públicos com kwargs".
- **`ANN401`:** `Any` só em `*args` e `**kwargs` (`allow-star-arg-any`). Validador pydantic `mode="before"` recebe e devolve `object`, como o `_coerce_int` do TJRJ. O retorno `Any` do overload `scraper(sigla: str)` é a exceção aceita (`__init__.py`).
- **`FBT001`/`FBT002`:** booleano em função interna e nas funções de `download.py`/`parse.py` fora de `docs/_quarto.yml` vira keyword-only (depois de `*`), com as chamadas atualizadas. Nos métodos públicos, o `*` também vai antes do primeiro booleano. Se o método já aceitar esses argumentos por posição, manter esse uso com `DeprecationWarning` durante o ciclo de deprecação (política em `CONTRIBUTING.md` > **Política de deprecação**).
- **`PLR0913`:** função interna agrupa argumentos em estrutura que já existe (o `inp` pydantic do endpoint, uma dataclass do pacote, o próprio raspador para URL base, pausa e cabeçalhos) em vez de repassar filtros soltos, como `campos_comuns_cjsg(inp)` e `download_cjsg_pages(scraper=..., inp=...)` no eSAJ (o `cjpg_download(scraper, inp)` e o `cpopg_download_html(raspador, inp, pasta)` seguem o mesmo molde). Método público cujos filtros nomeados são a assinatura da API leva `# noqa: PLR0913 - filtros da API pública`. Opções com default, quando a função é chamada por muitos raspadores, vão numa `@dataclass(frozen=True, kw_only=True)` recebida como um parâmetro só (`OpcoesDoLaco` em `baixar_paginas_pedidas`, `OpcoesDoIntervalo` em `validate_intervalo_datas`): o padrão de cada opção fica no campo, a documentação na docstring da classe, e o construtor recusa o nome errado e a obrigatória ausente (`TypeError`). `**opcoes: Unpack[TypedDict]` não serve (o gate `tests/test_sem_unpack_nas_opcoes.py` o reprova em `src/`; a exceção, com o motivo, entra em `EXCECOES` dele, e só vale para `**kwargs` repassados a API de terceiros que o pacote não controla): o `inspect.signature` deixa de mostrar as opções, o padrão se repete em três lugares e a checagem de nome em execução tem de ser escrita à mão. Lote de itens e laço de páginas usam a estrutura do pacote (`LoteDeItens`, `ColetaPorItem`, `Chamada`, `PortalDaBusca`, `WafDoPortal`); a estrutura nova que acrescenta algo ao laço de itens guarda um `LoteDeItens` (`falhas.md` > **Estruturas do laço de itens**). As exceções aceitas, sem estrutura que sirva, são estas:
  - helper que espelha `requests.Session.request` (`_request_with_retry` e `_send_once` em `core/http.py`);
  - `apply_input_pipeline_search` em `utils/params.py`, que já recebe os filtros do tribunal por `**canonical_filters` (uma função não tem dois `**kwargs`) e é chamada por todos os raspadores de busca;
  - construtor publicado de exceção (`core/exceptions.py`) e método ou construtor público cujos filtros nomeados são a assinatura da API (`cpopg` e `cpopg_download` do TJSP, `cjpg` e `cjpg_download` do TJTO, `TRF6Scraper.__init__`).
- **Demais regras** (`DTZ`, `TRY`, `ERA001`, `PLC0415`, `SLF001` e avulsas): corrigir no código. `# noqa` só quando a correção mudaria o comportamento em execução, com o motivo na justificativa. Data lida sem hora leva `.replace(tzinfo=UTC)`, que não muda o dia nem as comparações; hora local sai de `datetime.now().astimezone()`. As exceções aceitas são estas:
  - `BLE001` no `except` que precisa pegar tudo: a cópia do resultado para o pickle (`core/exceptions.py`) e o `BaseException` repassado entre threads (`thread_interrompivel.py`). A captura por item dos laços passa por `capturar_falha_do_item` (`core/failures.py`), que guarda a falha em `falha.exc` e `falha.motivo` (a que propaga sobe) e devolve o controle ao laço; o código depois do `with` só roda quando o bloco falhou;
  - `SLF001` no `_content` do `requests`, que não tem API para gravá-lo; em `requisitar_pelo_raspador` (`core/http.py`), o único acesso de módulo do pacote a `_request_with_retry` (#201); e em `Paginas`, opaca de propósito (`utils/pagination/selecao.py`);
  - `PLC0415` no import de extra opcional (`playwright`, `txtcaptcha`). Módulo que só existe numa plataforma (`msvcrt`, `fcntl`) entra no topo, sob `if sys.platform == ...`. Import que o pacote já carrega (pandas, numpy) também fica no topo;
  - `S603` no `Popen` do navegador do login (`_pdpj_sso/login.py`): lista sem shell e executável de `localizar_navegador`;
  - `TRY004` onde o `ValueError` é o contrato: validador pydantic, que só converte `ValueError` em `ValidationError`, e validação de `politica=`;
  - `ARG002`/`ARG004`: o argumento que o override ignora, mas a assinatura do método-base exige, leva `_` no nome (`_info`), e não `# noqa`.
  - O que o `S105` acusa em nome de constante (`token` em `URL_EMISSAO`) se resolve renomeando: o nome da constante diz o que ela é (a URL que emite o token), não uma senha.

### Limites conhecidos

Nenhum até aqui.

## Concatenação implícita de strings

O Python junta duas strings vizinhas sem operador (`"a" "b"` vale `"ab"`). Numa lista, a vírgula esquecida entre dois itens junta os dois sem erro nenhum. No [#1173](https://github.com/jtrecenti/juscraper/pull/1173), a simplificação de `tests/test_isolamento_git.py` levou a vírgula junto com um argumento:

```python
[sys.executable, "-m", "pytest", "-p", "no:cacheprovider"
 "tests/lint_policy/test_policy.py::test_codigo_antigo_passa_com_a_dispensa_existente"],
```

O `-p` recebeu `no:cacheprovidertests/...`, o pytest do subprocesso rodou a suíte inteira e estourou o prazo de 300 s.

As regras `ISC` (flake8-implicit-str-concat) estão no `select` e pegam isto:

- `ISC001`: duas strings vizinhas na mesma linha (`["a" "b", "c"]`);
- `ISC002`: strings vizinhas em linhas unidas por barra invertida;
- `ISC003`: `+` explícito entre strings literais em linhas diferentes, onde bastaria a concatenação entre parênteses;
- `ISC004`: concatenação implícita sem parênteses dentro de lista, tupla ou conjunto, numa linha só ou em várias. É a regra que pega o caso do #1173.

O `ISC004` é preview no Ruff 0.15 e, com `explicit-preview-rules`, o `"ISC"` do `select` não o liga: ele entra pelo código exato, como as regras de espaço do pycodestyle (**Gate de tipos**, item 3). Sem `preview = true`, ele para de rodar sem aviso. Ao subir o Ruff, se ele sair do preview, o código exato fica redundante e pode sair.

O `ISC` está em `unfixable`. O conserto do `ISC001` é seguro e cola as duas strings numa só, e o hook do Ruff no pre-commit roda com `--fix`: a vírgula esquecida na mesma linha sumiria no commit em vez de ser acusada. O conserto do `ISC004` (inseguro) põe as strings entre parênteses, o que marca a vírgula esquecida como junção intencional. Cada caso se decide à mão: vírgula, se eram dois itens; parênteses, se é uma string só. Confere: `test_concatenacao_implicita_em_lista_falha_sem_conserto` (`tests/lint_policy/test_policy.py`).

A string longa partida de propósito dentro de uma coleção vai entre parênteses, o que diz ao leitor e ao Ruff que a junção é intencional:

```python
frases = [
    ("Cada uma sai com o motivo em coluna_motivo: o número numa linha só, "
    "a página de partes no recurso, com partes=None."),
]
```

Limites conhecidos: o `ISC004` não olha valor de dicionário (`{"a": "x"\n "y"}`) nem argumento de chamada (`f("a", "b"\n "c")`), em que a vírgula esquecida continua passando.

## Comandos locais e pre-commit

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

## Retirada de dispensas

Depois de corrigir uma regra, retirar seu código da entrada do arquivo em `ruff.toml`. Se não restar código dispensado, retirar a entrada inteira. O gate rejeita dispensas obsoletas, inclusive as de arquivos excluídos, e rejeita qualquer par arquivo/regra que não existia na base. Trocar uma dispensa entre arquivos também é acréscimo, mesmo que o total não mude. Ao renomear um arquivo dispensado, corrigir as violações antes de retirar sua entrada antiga.

Para ver as pendências de um arquivo sem a lista temporária:

```bash
uv run ruff check --config pyproject.toml src/juscraper/courts/tjsp/client.py
```

As correções automáticas desse comando exigem revisão antes de salvar; sem `--fix`, ele só informa os achados. A lista não deve ser regenerada para acomodar código novo. Uma mudança de política exige revisão explícita da configuração e do gate.

## CI

O workflow `Lint` roda em todo PR e em pushes para `main`, sem coletar dados externos. Ele confere o `uv.lock` e executa Ruff, o controle de dispensas e os testes do próprio gate, comparando o PR com a ponta da branch de destino e o push com o SHA anterior, com histórico Git completo. O job `pre-commit` do mesmo workflow roda todos os hooks em todos os arquivos (`pre-commit run --all-files`), o que leva Ruff, mypy, pylint e bandit ao PR; `lint-policy`, `complexity` e `pytest` ficam de fora dele: os dois primeiros têm passo próprio, com a base de cada evento, e a suíte offline do `pytest` já roda no workflow `Testes`, em todas as versões. Os hooks rodam nas versões fixadas no `.pre-commit-config.yaml`, em ambientes próprios; as dependências adicionais deles têm a versão do `uv.lock`, e o ambiente do hook `mypy` está descrito em **Gate de tipos**. Com o `responses` tipado, `request.url` (`str | None`), `request.body` (`bytes | str | None`) e os atributos que ele acrescenta em tempo de execução (`params`, `req_kwargs`) reprovam no hook quando lidos direto de `responses.calls`; nesses casos, os testes leem a requisição enviada pelos helpers de `tests/_helpers.py` (`url_enviada`, `corpo_json_enviado`, `params_enviados` e afins). Como nenhum hook do job usa o ambiente do projeto, o job não instala o extra `dev`: roda o pre-commit com `uvx`, restrito pelo `uv export` às versões do `uv.lock`, as mesmas de quem roda os hooks localmente. O job guarda em cache os ambientes dos hooks (`~/.cache/pre-commit`) e o cache incremental do mypy (`.mypy_cache`, salvo só em push para a `main` e restaurado nos PRs); com `restore-keys`, uma mudança no `.pre-commit-config.yaml` reinstala só os hooks que mudaram, e o `pre-commit gc` ao fim tira do cache os ambientes que o config não usa mais. O `check-added-large-files` só olha arquivo acrescentado no commit, então não confere nada nesse job. O job precisa ser selecionado nas regras de proteção da branch para que uma falha impeça o merge; adicionar o workflow não altera essas regras do GitHub.

A comparação usa a lista de `ruff.toml` versionada na base. Uma base sem `ruff.toml` é anterior à adoção da régua ([#396](https://github.com/jtrecenti/juscraper/pull/396)): a referência local está desatualizada ou a branch ainda não integrou a `main`. Nesse caso o gate falha e orienta a atualizar a referência e integrar a `main`.

## Gate de tipos

O typecheck que reprova é o hook `mypy` do pre-commit (`uv run pre-commit run mypy --all-files`), o mesmo que o job `pre-commit` roda no CI. `uv run mypy src` usa o ambiente do projeto, com outras bibliotecas instaladas, e não é gate. O gate está pronto quando os itens abaixo valem; mudar o hook fora deles (outra flag, outra regra de versões) é mudança de política, a decidir no PR, e não ajuste de rotina.

1. **O hook instala toda biblioteca tipada que o código importa.** O ambiente do hook é próprio, e o que não está em `additional_dependencies` não existe para o mypy. Hoje: os stubs `types-requests`, `types-PyYAML`, `types-tqdm` e `pandas-stubs` (com as bibliotecas deles, `requests`, `tqdm` e `pandas`, que o hook do pylint usa e o mypy deixa em favor dos stubs), e as bibliotecas com tipos próprios (`py.typed`) `responses`, `beautifulsoup4`, `pydantic`, `numpy`, `pytest`, `pyjwt`, `griffe`, `packaging`, `nbformat`, `playwright`, `curl_cffi`, `h2`, `urllib3` e `certifi`. A dependência transitiva que o código importa direto (`urllib3`, `certifi`) também entra, porque sem isso a versão dela no hook muda com cada release. O juscraper entra pelo `mypy_path = "src"` de `[tool.mypy]`, mesmo quando o hook recebe só arquivos de `tests/`.
2. **Sem `--ignore-missing-imports`.** O hook declara `args: []`, porque os args padrão do `mirrors-mypy` trazem a flag e valem quando o config não os troca. Import de biblioteca que o hook não instala reprova (`import-not-found` ou `import-untyped`) em vez de virar `Any` sem aviso. Biblioteca sem tipos (sem `py.typed` e sem stubs no typeshed) entra nos `[[tool.mypy.overrides]]` com `ignore_missing_imports` do `pyproject.toml`: hoje `nbconvert` e `txtcaptcha`. Ao importar uma biblioteca nova, a tipada vai para o hook (e para o extra `dev`, item 3) e a sem tipos, para o override. Medição de 29/11/2026: tirar a flag sem mudar o hook dava 352 erros de import em 15 módulos (294 do `pytest`); com as bibliotecas tipadas no hook, sobraram 24 erros de tipo, corrigidos no mesmo PR.
3. **Versões = `uv.lock`.** Todo pacote de `additional_dependencies`, de qualquer hook, está no `uv.lock` (pelo extra `dev`, se preciso) e fixado com `==` na versão do lock. Quando o lock tem mais de uma versão (o numpy tem uma para Python 3.11 e outra para 3.12+), vale a do `python_version` de `[tool.mypy]`, o Python contra o qual o mypy confere o código. O `pandas-stubs` segue a série do pandas do lock: stubs de outra série descrevem outra API, e o piso (pandas 2.0) é conferido em execução pela perna `pisos das dependências` do workflow `Testes`. O `rev` de todo repo de hook cuja ferramenta está no lock também é o do lock, para que `uv run <ferramenta>` rode a versão do hook; repo novo fora do lock reprova até entrar no extra `dev` ou, de propósito, na exceção do teste (hoje só o `pre-commit-hooks`). A régua de cada ferramenta tem uma fonte só, o `pyproject.toml` (o Ruff lê o `ruff.toml`, que o estende), e `uv run <ferramenta>` dá o mesmo resultado que o hook:
   - hook de ferramenta sem args de régua (tamanho de linha, `ignore`, `select`) e com `args` declarados, mesmo vazios (o Ruff leva só `--fix`), para os args padrão do manifesto do repo não valerem;
   - o hook do Ruff não filtra arquivos, como o `uv run ruff check` sem caminhos; o que fica de fora sai pelo `extend-exclude`;
   - o hook do pylint instala a mesma lista do mypy (âncora YAML `bibliotecas_do_projeto`), porque a inferência do pylint muda sem as bibliotecas do projeto (campos de modelo pydantic, por exemplo); a lista fixa também as dependências do próprio pylint no `uv.lock` (`astroid`, `isort`...), que o hook instalaria na versão mais nova (em 01/12/2026, com o astroid 4.4.0 no hook e o 4.3.4 no lock, a mesma supressão era necessária num e inútil no outro); o par é `uv run pylint src scripts`;
   - as regras de espaço e linha em branco do pycodestyle (`E1`, `E2`, `E3`, `E502` e `W391`) ainda são preview no Ruff e entram pelo código exato, com `explicit-preview-rules`, como o `ISC004` (**Concatenação implícita de strings**). O preview liga também o comportamento preview das regras estáveis; no Ruff 0.15.12 a contagem por regra é a mesma com e sem ele, e ao subir o Ruff essa conta se refaz. Ficam de fora as que o flake8 também não conferia: `E203`, que briga com a formatação de fatias, e `E226`, `E241` e `E242`, fora por padrão no pycodestyle. O `E231`, que o flake8 dispensava pelos falsos positivos em f-string no Python 3.12, entra.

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
