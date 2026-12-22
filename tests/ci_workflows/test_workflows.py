"""Prende nos workflows as decisões de CI registradas na #101."""

import functools
import json
import re
import tomllib
from collections import defaultdict
from pathlib import Path

import pytest
import yaml
from packaging.markers import Marker
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from tests._ast_do_pacote import RAIZ_PACOTE, arquivos_do_pacote
from tests._docs_readme_index import EXTRAS_INTERNOS
from tests._docs_referencia import EXIGE_SITE
from tests._extras_reais import EXIGE_EXTRAS, MODULO_DO_EXTRA

RAIZ = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((RAIZ / ".github/workflows").glob("*.yml"))
# Workflows cujo resultado barra o PR; o de integração tolera falha de
# tribunal de propósito e fica fora da regra de não silenciar.
BLOQUEANTES = ("changelog.yml", "lint.yml", "quality.yml", "tests.yml")
# A suíte offline sem os testes ``gate``, que rodam só na perna de cobertura (CONTRIBUTING.md, Testes e CI).
SUITE_SEM_GATES = 'pytest -n auto -m "not integration and not gate"'
BASE_DO_EVENTO = (
    "${{ github.event_name == 'pull_request' && format('origin/{0}', github.base_ref) || github.event.before }}"
)


# Escolha do Python fora do `python-version` do setup-uv. O `-p` só conta logo
# depois do comando do uv e das opções dele (o `-p` do pytest é outra coisa).
PYTHON_FORA_DO_SETUP_UV = re.compile(r"uv python install|UV_PYTHON|--python\b|\b(uvx|uv \w+)( --?[\w-]+(=\S+)?)* -p\b")


# Repo de hooks genéricos, sem ferramenta configurada no pyproject.toml nem pacote no uv.lock.
PRE_COMMIT_HOOKS = "https://github.com/pre-commit/pre-commit-hooks"


@functools.cache
def pyproject():
    return tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))


def extras_de_usuario():
    """Os extras do pyproject.toml fora os internos (``dev``, ``docs``)."""
    return sorted(nome for nome in pyproject()["project"]["optional-dependencies"] if nome not in EXTRAS_INTERNOS)


# A única instalação fora do lock: a perna dos pisos troca as dependências da
# instalação padrão e dos extras de usuário pelo piso declarado no
# pyproject.toml (receita local no comentário do job `pytest-pisos`, em tests.yml).
INSTALACAO_DOS_PISOS = (
    "uv pip install --upgrade --resolution lowest-direct -r pyproject.toml "
    + "".join(f"--extra {extra} " for extra in extras_de_usuario())
    + '"numpy==1.24.4"'
)


def linhas(nome):
    return [linha.strip() for linha in (RAIZ / ".github/workflows" / nome).read_text(encoding="utf-8").splitlines()]


def linhas_de_codigo():
    """Cada linha que não é comentário de cada workflow, como ``"<workflow>: <linha>"``."""
    return [
        f"{caminho.name}: {linha}"
        for caminho in WORKFLOWS
        for linha in linhas(caminho.name)
        if not linha.startswith("#")
    ]


def test_toda_instalacao_usa_o_lock():
    instalacoes = [linha for linha in linhas_de_codigo() if "uv sync" in linha]
    assert len(instalacoes) >= 5
    assert [instalacao for instalacao in instalacoes if "--frozen" not in instalacao] == []


def test_lock_versionado_e_conferido():
    assert (RAIZ / "uv.lock").is_file()
    ignorados = [linha.strip() for linha in (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()]
    assert "uv.lock" not in ignorados
    assert "run: uv lock --check" in linhas("lint.yml")


def test_piso_de_cobertura():
    projeto = pyproject()
    assert projeto["tool"]["coverage"]["report"]["fail_under"] == 94
    # sys.monitoring: a perna de cobertura mais rápida, com o mesmo total (motivo no pyproject.toml).
    assert projeto["tool"]["coverage"]["run"]["core"] == "sysmon"


def test_pre_commit_no_ci_pula_so_o_que_roda_em_outro_passo():
    lint = linhas("lint.yml")
    assert 'uv export --extra dev --no-hashes --no-emit-project --quiet -o "$RUNNER_TEMP/restricoes.txt"' in lint
    assert (
        'uvx --constraints "$RUNNER_TEMP/restricoes.txt" '
        "pre-commit run --all-files --show-diff-on-failure"
    ) in lint
    assert [linha for linha in lint if linha.startswith("SKIP:")] == ["SKIP: lint-policy,complexity"]


def test_job_pre_commit_reaproveita_os_caches_entre_execucoes():
    # Sem restore-keys, mudar um hook reinstala todos; sem o .mypy_cache, o
    # hook mypy relê os stubs do numpy e do pandas a cada PR.
    passos = yaml.safe_load((RAIZ / ".github/workflows/lint.yml").read_text(encoding="utf-8"))["jobs"]["pre-commit"]
    caches = {
        passo["uses"].split("@")[0]: passo for passo in passos["steps"] if "actions/cache" in passo.get("uses", "")
    }
    assert caches["actions/cache"]["with"]["restore-keys"] == "pre-commit-"
    mypy = caches["actions/cache/restore"]["with"]
    assert mypy["path"] == ".mypy_cache"
    assert mypy["restore-keys"].split()[-1] == "mypy-"
    # Só a main salva; o PR restaura o cache dela.
    assert caches["actions/cache/save"]["with"]["key"] == "${{ steps.cache-mypy.outputs.cache-primary-key }}"
    assert caches["actions/cache/save"]["if"] == "github.event_name == 'push'"


def test_job_pre_commit_pula_os_hooks_que_usam_o_ambiente_do_projeto():
    # O job roda o pre-commit pelo uvx, sem o extra dev: um hook que roda fora
    # do ambiente próprio montado pelo pre-commit não acharia o projeto.
    fora_do_ambiente_proprio = {
        hook["id"]
        for _, hook in hooks_do_pre_commit()
        if hook.get("language") in {"system", "script", "unsupported", "unsupported_script"}
    }
    (skip,) = [linha.split(":", 1)[1].strip() for linha in linhas("lint.yml") if linha.startswith("SKIP:")]
    assert fora_do_ambiente_proprio <= set(skip.split(","))


def test_semgrep_reprova_so_achado_novo():
    qualidade = linhas("quality.yml")
    bases = [linha.split(":", 1)[1].strip() for linha in qualidade if linha.startswith("SEMGREP_BASE:")]
    assert bases == [BASE_DO_EVENTO]
    assert 'base="$(git merge-base HEAD "$SEMGREP_BASE")"' in qualidade
    varreduras = [linha for linha in qualidade if "semgrep==" in linha]
    assert len(varreduras) == 1
    for opcao in ("--config p/python", "--config p/security-audit", "--metrics=off", "--error"):
        assert opcao in varreduras[0]
    assert varreduras[0].endswith('--baseline-commit "$base" src')


def test_uv_run_nao_refaz_a_resolucao():
    for workflow in WORKFLOWS:
        texto = workflow.read_text(encoding="utf-8")
        if "uv run" not in texto:
            continue
        topo = re.search(r"^env:\n((?:(?:  .*)?\n)+)", texto, re.MULTILINE)
        assert topo, f"{workflow.name} sem env de topo"
        assert '  UV_FROZEN: "1"' in topo.group(1).splitlines(), workflow.name


def test_nenhum_workflow_instala_fora_do_lock():
    proibidos = ("uv pip", "uv add", "pip install", "uv tool install")
    achados = [linha for linha in linhas_de_codigo() if any(comando in linha for comando in proibidos)]
    assert achados == [f"tests.yml: run: {INSTALACAO_DOS_PISOS}"]


def test_toda_dependencia_de_usuario_declara_piso():
    # Sem piso, o --resolution lowest-direct da perna dos pisos instalaria a
    # primeira versão publicada do pacote (o numpy sem piso ia ao 1.3.0).
    projeto = pyproject()["project"]
    deps = projeto["dependencies"] + [
        dep for extra in extras_de_usuario() for dep in projeto["optional-dependencies"][extra]
    ]
    sem_piso = [dep for dep in deps if not any(spec.operator == ">=" for spec in Requirement(dep).specifier)]
    assert sem_piso == []


def test_extras_de_usuario_sao_distintos_e_sem_alias():
    # Um extra por recurso (o nome diz o que traz: navegador, tls, captcha): o alias
    # (``juscraper[outro]``) e o par de extras que instalam a mesma coisa
    # confundem quem escolhe o que instalar.
    extras = pyproject()["project"]["optional-dependencies"]
    pacotes = {nome: frozenset(Requirement(dep).name for dep in extras[nome]) for nome in extras_de_usuario()}
    assert [nome for nome, nomes in pacotes.items() if "juscraper" in nomes] == []
    assert len(set(pacotes.values())) == len(pacotes), pacotes


def test_todo_extra_de_usuario_tem_teste_com_o_pacote_real():
    # Sem o teste, a perna instalaria o extra no piso e a suíte, que o simula, passaria igual.
    assert sorted(MODULO_DO_EXTRA) == extras_de_usuario()


def test_perna_dos_pisos_roda_os_pisos_do_pyproject():
    projeto = pyproject()
    jobs = workflow("tests.yml")["jobs"]
    passos = jobs["pytest-pisos"]["steps"]
    # A perna roda no menor Python suportado (o motivo está no tests.yml).
    python_minimo = re.fullmatch(r">=\s*(\d+\.\d+)(?:\.\d+)?", projeto["project"]["requires-python"])
    assert python_minimo, projeto["project"]["requires-python"]
    pythons = [passo["with"]["python-version"] for passo in passos if "setup-uv" in passo.get("uses", "")]
    assert pythons == [python_minimo.group(1)]
    runs = [passo.get("run") for passo in passos]
    # Sem --no-sync, o uv run devolveria as versões do lock antes do pytest.
    assert runs[-3:] == ["uv sync --frozen --extra dev", INSTALACAO_DOS_PISOS, f"uv run --no-sync {SUITE_SEM_GATES}"]
    # Lá, o extra que falta reprova os testes de tests/test_extras_reais.py em vez de pulá-los.
    assert passos[-1].get("env") == {EXIGE_EXTRAS: "1"}
    assert set(jobs["obrigatorios"]["needs"]) == {"pytest", "pytest-pisos", "site", "caminhos", "pytest-windows"}
    # A receita para rodar a perna localmente é o mesmo comando.
    texto_do_workflow = (RAIZ / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    assert f"VIRTUAL_ENV=<pasta> {INSTALACAO_DOS_PISOS}" in texto_do_workflow


def gerar_site(nome, job):
    """O comando que gera o site no job ``job`` do workflow ``nome``."""
    (comando,) = [
        passo["run"] for passo in workflow(nome)["jobs"][job]["steps"] if "sphinx-build" in passo.get("run", "")
    ]
    return comando


def test_perna_do_site_reprova_aviso_e_confere_o_html_sem_pular():
    # Motivo no tests.yml. O site do PR é gerado como o do docs.yml, que publica.
    assert gerar_site("tests.yml", "site") == "uv run sphinx-build -W --keep-going -b html docs docs/_build/html"
    assert gerar_site("docs.yml", "docs-publish") == gerar_site("tests.yml", "site")
    passos = workflow("tests.yml")["jobs"]["site"]["steps"]
    (rodar,) = [passo for passo in passos if "pytest" in passo.get("run", "")]
    assert rodar["run"].startswith("uv run pytest tests/test_docs_referencia.py")
    assert rodar["env"] == {EXIGE_SITE: "1"}


def test_teste_preso_estoura_o_prazo_antes_do_limite_do_job():
    """O teste preso reprova pelo ``pytest-timeout`` e diz qual é, sem esperar o ``timeout-minutes`` do job.

    Fica o método ``signal`` do ``pytest-timeout``: o ``thread`` encerra o worker do xdist e a pilha que ele imprime
    se perde.
    """
    opcoes = pyproject()["tool"]["pytest"]["ini_options"]
    prazo = opcoes["timeout"]
    assert prazo > 0
    # O `thread` encerra o worker do xdist e a pilha que ele imprime se perde.
    assert opcoes.get("timeout_method", "signal") == "signal"
    for nome, job in workflow("tests.yml")["jobs"].items():
        for passo in job["steps"]:
            # O `uv run` separa o pytest da suíte do `echo "pytest: ..."` do job `obrigatorios`.
            if re.search(r"\buv run\b.*\bpytest\b", passo.get("run", "")):
                assert prazo < job["timeout-minutes"] * 60, nome
                assert "--timeout" not in passo["run"], nome


def test_workflows_bloqueantes_nao_silenciam_falha():
    achados = []
    for nome in BLOQUEANTES:
        for linha in linhas(nome):
            if linha.startswith("#"):
                continue
            if "continue-on-error" in linha or "|| true" in linha or "|| :" in linha:
                achados.append(f"{nome}: {linha}")
            if "pytest" in linha and "fail-under" in linha:
                achados.append(f"{nome}: {linha}")
    assert achados == []


def test_perna_de_cobertura_existe_e_roda_o_piso():
    testes = linhas("tests.yml")
    assert "cobertura: true" in testes
    passo = testes.index("run: uv run pytest -n auto --cov --cov-report=")
    assert testes[passo - 1] == "if: ${{ matrix.cobertura }}"


def test_gates_rodam_so_na_perna_de_cobertura():
    """Os testes ``gate`` rodam só na perna de cobertura; as demais pernas da suíte os deixam de fora.

    O ``-m`` da linha de comando substitui o do ``addopts``: sem repetir o ``not integration``, as pernas rodariam a
    integração ao vivo.
    """
    opcoes = pyproject()["tool"]["pytest"]["ini_options"]
    assert "-m 'not integration'" in opcoes["addopts"]
    assert any(marcador.startswith("gate:") for marcador in opcoes["markers"])
    suites = sorted(
        (nome, passo.get("if", ""), passo["run"])
        for nome, job in workflow("tests.yml")["jobs"].items()
        for passo in job["steps"]
        if re.search(r"\bpytest -n auto\b", passo.get("run", ""))
    )
    assert suites == [
        ("pytest", "${{ !matrix.cobertura }}", f"uv run {SUITE_SEM_GATES}"),
        ("pytest", "${{ matrix.cobertura }}", "uv run pytest -n auto --cov --cov-report="),
        ("pytest-pisos", "", f"uv run --no-sync {SUITE_SEM_GATES}"),
        ("pytest-windows", "", f"uv run {SUITE_SEM_GATES}"),
    ]


def versoes_da_matriz():
    """As versões de Python da matriz ``pytest`` em push na main e em PR, nessa ordem."""
    expressao = workflow("tests.yml")["jobs"]["pytest"]["strategy"]["matrix"]["python"]
    padrao = r"\$\{\{ github\.event_name == 'push' && fromJSON\('(\[.*?\])'\) \|\| fromJSON\('(\[.*?\])'\) \}\}"
    casou = re.fullmatch(padrao, expressao)
    assert casou, expressao
    return json.loads(casou.group(1)), json.loads(casou.group(2))


def test_pr_roda_as_pontas_e_a_cobertura_e_a_main_todas_as_versoes():
    # Motivo no tests.yml: nenhuma falha de 13/10 a 22/12/2026 foi só da 3.12 ou da 3.14.
    na_main, no_pr = versoes_da_matriz()
    classificadores = [
        classificador.removeprefix("Programming Language :: Python :: ")
        for classificador in pyproject()["project"]["classifiers"]
        if re.fullmatch(r"Programming Language :: Python :: 3\.\d+", classificador)
    ]
    assert na_main == classificadores
    cobertura = workflow("tests.yml")["jobs"]["pytest"]["strategy"]["matrix"]["include"]
    assert no_pr == [na_main[0], cobertura[0]["python"], na_main[-1]]


def test_windows_no_pr_so_quando_o_job_caminhos_pede():
    # Motivo e lista de caminhos no tests.yml; o passo roda em tests/ci_workflows/test_passos.py.
    jobs = workflow("tests.yml")["jobs"]
    assert jobs["pytest-windows"]["needs"] == "caminhos"
    assert jobs["pytest-windows"]["if"] == "needs.caminhos.outputs.windows == 'true'"
    assert jobs["caminhos"]["outputs"] == {"windows": "${{ steps.decidir.outputs.windows }}"}
    # O diff contra o primeiro pai do commit de merge precisa dele no checkout.
    (checkout,) = [passo for passo in jobs["caminhos"]["steps"] if passo.get("uses", "").startswith("actions/checkout")]
    assert checkout["with"]["fetch-depth"] == 2


def repos_do_pre_commit():
    return yaml.safe_load((RAIZ / ".pre-commit-config.yaml").read_text(encoding="utf-8"))["repos"]


def hooks_do_pre_commit():
    return [(repo, hook) for repo in repos_do_pre_commit() for hook in repo["hooks"]]


@functools.cache
def pacotes_do_lock():
    pacotes = defaultdict(list)
    for pacote in tomllib.loads((RAIZ / "uv.lock").read_text(encoding="utf-8"))["package"]:
        pacotes[pacote["name"]].append(pacote)
    return pacotes


def versao_travada(nome):
    """A versão de ``nome`` no uv.lock para o ``python_version`` do ``[tool.mypy]``.

    O lock pode ter mais de uma versão por pacote, uma por faixa de Python (o
    numpy tem uma para 3.11 e outra para 3.12+). O hook mypy confere o código
    como o Python do ``[tool.mypy]``, e vale a versão que o lock instala nele.
    """
    python = pyproject()["tool"]["mypy"]["python_version"]
    # Última correção da série, a que o CI instala: o lock só cobre 3.11.5+
    # (``environments`` do ``[tool.uv]``), e ``3.11.0`` ficaria fora dele.
    ambiente = {"python_version": python, "python_full_version": f"{python}.99", "sys_platform": "linux"}
    candidatos = pacotes_do_lock().get(canonicalize_name(nome), [])
    versoes = [
        pacote["version"]
        for pacote in candidatos
        if len(candidatos) == 1 or any(Marker(m).evaluate(ambiente) for m in pacote["resolution-markers"])
    ]
    assert len(versoes) <= 1, (nome, versoes)
    return versoes[0] if versoes else None


def test_dependencias_adicionais_dos_hooks_seguem_o_uv_lock():
    # Hook que checa contra outra versão do pacote que os testes usam passa ou
    # reprova por motivo que não existe no projeto (ex.: tipos do responses ou
    # stubs velhos do pandas no mypy). Por isso todo pacote do hook está no
    # extra dev, e o uv.lock é a fonte das versões.
    fixadas = [
        (hook["id"], dependencia)
        for _, hook in hooks_do_pre_commit()
        for dependencia in hook.get("additional_dependencies", [])
    ]
    assert len(fixadas) >= 10
    divergentes = []
    for hook, dependencia in fixadas:
        nome, separador, versao = dependencia.partition("==")
        travada = versao_travada(nome)
        if not separador or travada != versao:
            divergentes.append(f"{hook}: {dependencia} (uv.lock: {travada})")
    assert divergentes == []


def pacote_do_repo(url):
    """O pacote que o repo de hook instala: ``.../mirrors-mypy`` é o mypy."""
    return url.rstrip("/").rsplit("/", 1)[-1].removeprefix("mirrors-").removesuffix("-pre-commit")


def test_hooks_de_ferramenta_do_lock_seguem_o_uv_lock():
    # Quem roda a ferramenta pelo ambiente do projeto (uv run pylint) tem de ter
    # a versão do hook. Todo repo remoto cujo pacote está no lock segue a versão
    # do lock; repo novo fora do lock entra na exceção abaixo de propósito.
    revs = {repo["repo"]: repo["rev"] for repo in repos_do_pre_commit() if repo["repo"] not in ("local", "meta")}
    travadas = {url: versao_travada(pacote_do_repo(url)) for url in revs}
    fora_do_lock = [url for url, travada in travadas.items() if travada is None]
    assert fora_do_lock == [PRE_COMMIT_HOOKS], (
        "repo sem pacote no uv.lock (ou nome que pacote_do_repo não deriva)"
    )
    divergentes = [
        f"{url}: {revs[url]} (uv.lock: {travada})"
        for url, travada in travadas.items()
        if travada and revs[url].removeprefix("v") != travada
    ]
    assert divergentes == []


def hooks_de_ferramenta():
    """Os hooks de repo remoto que rodam uma ferramenta configurada no pyproject.toml."""
    return {
        hook["id"]: hook
        for repo, hook in hooks_do_pre_commit()
        if repo["repo"] not in ("local", "meta", PRE_COMMIT_HOOKS)
    }


def test_hooks_de_ferramenta_leem_a_regua_so_da_configuracao():
    # O `uv run <ferramenta>` só lê o pyproject.toml (e o ruff.toml, que o
    # estende); régua nos args do hook (tamanho de linha, ignore, select) faz o
    # hook e o uv run divergirem. Os args ficam declarados mesmo vazios, para os
    # padrão do manifesto do repo não valerem (o mirrors-mypy traz
    # --ignore-missing-imports).
    hooks = hooks_de_ferramenta()
    assert set(hooks) == {"ruff-check", "mypy", "pylint", "bandit"}
    fora_da_regra = {
        hook_id: hook.get("args")
        for hook_id, hook in hooks.items()
        if "args" not in hook or set(hook["args"]) - {"--fix"}
    }
    assert fora_da_regra == {}, "hook sem args declarados (None) ou com args de régua"
    # O `uv run ruff check` não recebe caminhos: o hook também não filtra
    # arquivos, e o que fica de fora sai pelo extend-exclude do pyproject.toml.
    assert not {"files", "exclude"} & set(hooks["ruff-check"])
    raiz = {caminho.name for caminho in RAIZ.iterdir()}
    outras_fontes = {"setup.cfg", "tox.ini", ".flake8", ".isort.cfg", ".pylintrc", "pylintrc", "mypy.ini",
                     ".mypy.ini", ".ruff.toml", ".bandit"}
    assert raiz & outras_fontes == set()


def test_ruff_substitui_isort_e_flake8():
    # pycodestyle (E/W), pyflakes (F) e isort (I) são do Ruff; com eles no
    # select, o RUF100 confere também as supressões em linha desses códigos.
    projeto = pyproject()
    lint = projeto["tool"]["ruff"]["lint"]
    assert {"E", "W", "F", "I"} <= set(lint["select"])
    assert "external" not in lint
    assert lint["isort"]["known-first-party"] == ["juscraper"]
    assert not {"isort", "flake8"} & set(projeto["tool"])
    dev = projeto["project"]["optional-dependencies"]["dev"]
    assert not {"isort", "flake8", "flake8-docstrings"} & {canonicalize_name(Requirement(r).name) for r in dev}


def test_pylint_do_hook_tem_as_bibliotecas_do_projeto():
    # Sem as bibliotecas que o projeto importa, a inferência do pylint muda
    # (ex.: campos de modelo pydantic) e o hook diverge do `uv run pylint`.
    hooks = hooks_de_ferramenta()
    assert hooks["pylint"]["additional_dependencies"] == hooks["mypy"]["additional_dependencies"]
    instaladas = {canonicalize_name(dependencia.partition("==")[0])
                  for dependencia in hooks["pylint"]["additional_dependencies"]}
    assert {"pandas", "pydantic", "requests", "tqdm", "lxml", "cssselect"} <= instaladas
    # As dependências do pylint (astroid, isort...) também: soltas, seguem a versão mais nova.
    (pylint,) = pacotes_do_lock()["pylint"]
    do_pylint = {dependencia["name"] for dependencia in pylint["dependencies"] if "marker" not in dependencia}
    assert do_pylint <= instaladas


def test_todo_subpacote_do_codigo_tem_init():
    # Sem __init__.py, o pylint dá ao módulo que recebe sozinho o nome do arquivo (core/http.py virava o `http` da
    # biblioteca padrão), e a supressão passa a ser necessária ou inútil conforme os arquivos que caem no mesmo
    # processo.
    sem_init = sorted({
        arquivo.parent.relative_to(RAIZ_PACOTE).as_posix()
        for arquivo, _ in arquivos_do_pacote()
        if not (arquivo.parent / "__init__.py").exists()
    })
    assert sem_init == []


def test_pandas_stubs_segue_a_serie_do_pandas_do_lock():
    # Stubs de outra série descrevem outra API (#875).
    serie = ".".join(versao_travada("pandas").split(".")[:2])
    assert versao_travada("pandas-stubs").startswith(f"{serie}.")


def test_changelog_reprova_codigo_sem_entrada_e_aceita_a_etiqueta():
    changelog = linhas("changelog.yml")
    assert "types: [opened, synchronize, reopened, labeled, unlabeled]" in changelog
    assert "DISPENSADO: ${{ contains(github.event.pull_request.labels.*.name, 'sem-changelog') }}" in changelog
    # O escape documentado é o mesmo que o workflow lê.
    assert "etiqueta `sem-changelog`" in (RAIZ / "CONTRIBUTING.md").read_text(encoding="utf-8")


def test_so_quem_pede_para_reescrever_a_issue_divide_a_trava_do_relatorio():
    # Num grupo de concorrência, um job pendente cancela o pendente anterior:
    # com o grupo fixo, disparos de tribunais diferentes cancelariam o
    # relatório um do outro.
    integracao = linhas("integration.yml")
    grupos = [linha for linha in integracao if linha.startswith("group:")]
    assert grupos == [
        ("group: ${{ inputs.atualizar_issue && 'integracao-issue' "
        "|| format('integracao-relatorio-{0}', github.run_id) }}"),
    ]
    assert (
        "ATUALIZAR_ISSUE: ${{ inputs.atualizar_issue && inputs.tribunal == '' && github.ref == 'refs/heads/main' }}"
    ) in integracao


def test_integracao_so_roda_por_disparo_manual():
    # Decisão de 14/11/2026: os tribunais bloqueiam os IPs dos runners, então
    # a integração ao vivo não roda sozinha em PR nem por agendamento; a
    # conferência de rotina é local, de IP residencial.
    texto = (RAIZ / ".github/workflows/integration.yml").read_text(encoding="utf-8")
    # O YAML 1.1 lê a chave `on` como o booleano True.
    assert list(yaml.safe_load(texto)[True]) == ["workflow_dispatch"]


def test_filtros_de_caminho_apontam_para_arquivos_existentes():
    # Um filtro `paths` com caminho inexistente nunca casa e deixa de disparar
    # o workflow em silêncio (o docs.yml já apontou para um docs-publish.yml).
    eventos = [yaml.safe_load(workflow.read_text(encoding="utf-8"))[True] for workflow in WORKFLOWS]
    padroes = [
        padrao.removeprefix("!")
        for evento in eventos
        if isinstance(evento, dict)
        for config in evento.values()
        if isinstance(config, dict)
        for padrao in config.get("paths", []) + config.get("paths-ignore", [])
    ]
    assert padroes
    assert [padrao for padrao in padroes if not any(RAIZ.glob(padrao))] == []


@functools.cache
def workflow(nome):
    return yaml.safe_load((RAIZ / ".github/workflows" / nome).read_text(encoding="utf-8"))


def passos_com_action():
    """Cada passo com ``uses:``, como ``(workflow, repo da action, versão, with)``.

    O repo é ``dono/nome``: ``actions/cache/save`` e ``actions/cache`` são a
    mesma action e andam na mesma versão.
    """
    for caminho in WORKFLOWS:
        for job in workflow(caminho.name)["jobs"].values():
            for passo in job.get("steps", []):
                if "uses" in passo:
                    action, _, versao = passo["uses"].partition("@")
                    yield caminho.name, "/".join(action.split("/")[:2]), versao, passo.get("with") or {}


def test_cada_action_tem_uma_so_versao_em_todos_os_workflows():
    # Um workflow que fica para trás na versão de uma action roda com outro
    # comportamento e passa despercebido (docs.yml e publish.yml ficaram no
    # checkout@v4 e no setup-uv@v3 enquanto os demais subiam).
    versoes = defaultdict(set)
    for _, action, versao, _ in passos_com_action():
        versoes[action].add(versao)
    assert {action: sorted(vs) for action, vs in versoes.items() if len(vs) > 1} == {}


def test_versao_do_uv_vem_da_mesma_regra_em_todos_os_workflows():
    # Sem `version` nem `version-file`, o setup-uv escolhe o uv do mesmo jeito
    # em todo workflow; fixar a versão num só deixa esse workflow com outro uv.
    fixadas = [
        f"{nome}: {com}"
        for nome, action, _, com in passos_com_action()
        if action == "astral-sh/setup-uv" and {"version", "version-file"} & set(com)
    ]
    assert fixadas == []


def test_python_vem_do_setup_uv_em_todos_os_workflows():
    # O `python-version` do setup-uv define o UV_PYTHON, que o uv sync, o uv
    # run, o uv build e o uvx seguem; qualquer outro jeito de escolher o
    # Python faria o job rodar outro Python que o declarado.
    fora_da_regra = [
        nome
        for nome, action, _, com in passos_com_action()
        if action == "actions/setup-python" or (action == "astral-sh/setup-uv" and "python-version" not in com)
    ]
    assert fora_da_regra == []
    assert [linha for linha in linhas_de_codigo() if PYTHON_FORA_DO_SETUP_UV.search(linha)] == []


def test_dependabot_sobe_as_actions():
    atualizacoes = yaml.safe_load((RAIZ / ".github/dependabot.yml").read_text(encoding="utf-8"))["updates"]
    assert "github-actions" in [atualizacao["package-ecosystem"] for atualizacao in atualizacoes]


@pytest.mark.parametrize(
    ("nome", "prefixo"), [("tests.yml", "testes"), ("lint.yml", "lint"), ("quality.yml", "qualidade")],
)
def test_push_novo_no_pr_cancela_a_execucao_anterior(nome, prefixo):
    # O grupo é o número do PR; em push na main, o commit, e nada se cancela.
    assert workflow(nome)["concurrency"] == {
        "group": f"{prefixo}-${{{{ github.event.pull_request.number || github.sha }}}}",
        "cancel-in-progress": True,
    }


def test_documentacao_publica_so_da_main_e_um_run_de_cada_vez():
    # Motivo no próprio docs.yml (run 48627258601, 10/12/2026).
    docs = workflow("docs.yml")
    assert docs["concurrency"] == {"group": "docs-${{ github.ref }}", "cancel-in-progress": False}
    (publicar,) = [passo for passo in docs["jobs"]["docs-publish"]["steps"] if "gh-pages" in passo.get("uses", "")]
    assert publicar["if"] == "github.ref == 'refs/heads/main'"
    # Publica o HTML já gerado pelo sphinx-build, sem gerar o site de novo.
    assert publicar["with"]["publish_dir"] == "docs/_build/html"


def test_perna_do_windows_mostra_a_libxml2():
    # Motivo no tests.yml.
    job = workflow("tests.yml")["jobs"]["pytest-windows"]
    assert job["runs-on"] == "windows-latest"
    runs = [passo.get("run", "") for passo in job["steps"]]
    assert any("etree.LIBXML_VERSION" in run for run in runs)
    assert runs[-1] == f"uv run {SUITE_SEM_GATES}"


def test_suite_inteira_com_historico_completo():
    """Perna que roda a suíte inteira faz checkout com ``fetch-depth: 0``.

    O gate de ``tests/test_contribuidores.py`` lê o ``git log`` inteiro; com o
    checkout raso padrão, faltariam os autores (CONTRIBUTING.md > Contribuidores).
    """
    pernas = []
    for nome, job in workflow("tests.yml")["jobs"].items():
        runs = [passo.get("run", "") for passo in job.get("steps", [])]
        # A suíte inteira: pytest sem caminho de teste (a perna do site roda um arquivo só).
        if any(re.search(r"\buv run\b.*\bpytest -n auto\b(?!.*\btests/)", run) for run in runs):
            (checkout,) = [passo for passo in job["steps"] if passo.get("uses", "").startswith("actions/checkout@")]
            assert checkout.get("with", {}).get("fetch-depth") == 0, nome
            pernas.append(nome)
    assert sorted(pernas) == ["pytest", "pytest-pisos", "pytest-windows"]
