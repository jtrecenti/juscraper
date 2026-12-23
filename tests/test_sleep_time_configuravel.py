"""O ``sleep_time`` do construtor chega a quem faz as requisições (refs #250, #801 e #847).

TJBA, TJES, TJMT, TJPA, TJPB e TJPE fixavam 1 s no download, TJTO, TJRO,
TJPI, TJSC, TJRR e TJRN tinham ``time.sleep(1)`` literal no laço de páginas, e
TJPR, TJRS e TJDFT não pausavam. Aqui ficam a pausa do ``cjsg`` de cada
portal, com os cenários de :mod:`tests.test_cjsg_samples_contract`, e as
regras que valem para todos os raspadores: o TJPE criava a consulta pública do
``cpopg`` sem repassar o ``sleep_time``, e o TJDFT nem o aceitava. O padrão
de cada raspador fica em :func:`test_default_do_sleep_time`. Ficam nos
contratos deles a pausa dos meios do TJPE
(``tests/tjpe/test_cjsg_meios_contract.py``), a do lote de inteiros teores do
STM e a contagem de pausas do TJPA com a página 1 fora de ordem.
"""
import ast
import inspect
from functools import partial
from typing import Any

import pytest
import responses

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.core.http import HTTPScraper
from tests._ast_do_pacote import arvores_do_pacote, nome_de, nos_da_arvore
from tests._cjsg_samples_contract import PORTAIS, rodar
from tests._contrato_paginas_explicitas import registrar_busca
from tests._helpers import classe_da_sigla, subclasses
from tests.tjmt._cjsg_contract import TAMANHO_DOS_SAMPLES
from tests.tjmt._cjsg_contract import _add_page as _add_pagina_tjmt
from tests.tjrr._cjsg_contract import add_post_initial
from tests.tjrr._helpers import add_get_initial, add_page_2_ajax
from tests.trf3._cjsg_contract import SEMESTRE, _semestre
from tests.trf3._cjsg_mock import add_page, add_search

SLEEP_TIME = 0.25


def _tjmt(**construtor: Any) -> None:
    _add_pagina_tjmt("dano moral", 1, "cjsg/results_normal_page_01.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)
    _add_pagina_tjmt("dano moral", 2, "cjsg/single_page.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)
    jus.scraper("tjmt", **construtor).cjsg("dano moral", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)


def _tjrr(**construtor: Any) -> None:
    add_get_initial()
    add_post_initial("cjsg/step_02_search.html")
    add_page_2_ajax()
    jus.scraper("tjrr", **construtor).cjsg("dano moral", paginas=range(1, 3))


def _trf3(**construtor: Any) -> None:
    add_search(_semestre("medicamento"), "results_normal_page_01.html")
    add_page(2, "results_normal_page_02.html")
    jus.scraper("trf3", **construtor).cjsg("medicamento", paginas=range(1, 3), **SEMESTRE)


# Busca de duas páginas no ``cjsg`` de cada portal, e quantas pausas ela faz.
# No TJMT, uma antes do GET da página 2 (a API responde a página 1 sem token
# nem visita prévia); no TJRR, uma antes de cada POST AJAX da página 2, o de
# acórdãos e o de monocráticas (#319); no TRF3, uma antes da página 2.
BUSCAS = {sigla: (partial(rodar, sigla, "paginado"), portal.pausas) for sigla, portal in PORTAIS.items()} | {
    "tjmt": (_tjmt, 1),
    "tjrr": (_tjrr, 2),
    "trf3": (_trf3, 1),
}


@pytest.mark.parametrize("sigla", list(BUSCAS))
@pytest.mark.usefixtures("txtcaptcha_falso")  # o TJMG resolve um captcha antes da busca
@responses.activate
def test_cjsg_pausa_o_sleep_time_entre_os_pedidos(sigla, pausas):
    """Toda pausa é o ``sleep_time`` do construtor: sobra de literal ou pausa a menos falham."""
    buscar, n_pausas = BUSCAS[sigla]

    buscar(sleep_time=SLEEP_TIME)

    assert pausas == [SLEEP_TIME] * n_pausas


@pytest.mark.parametrize("sigla", list(BUSCAS))
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cjsg_com_sleep_time_zero_nao_pausa(sigla, pausas):
    buscar, _ = BUSCAS[sigla]

    buscar(sleep_time=0)

    assert pausas == []


@pytest.mark.parametrize("sigla", ["tjba", "tjes", "tjpa", "tjpb", "tjrs"])
@responses.activate
def test_cjsg_download_sem_a_pagina_1_pausa_so_entre_os_pedidos(sigla, pausas):
    """``paginas=[2, 3]``: uma pausa, entre os dois pedidos, e nenhuma antes do primeiro.

    Antes, 1 s fixo no download (TJRS: nenhuma pausa) (refs #801).
    """
    registrar_busca(sigla)

    jus.scraper(sigla, sleep_time=SLEEP_TIME).cjsg_download("dano moral", paginas=[2, 3])

    assert pausas == [SLEEP_TIME]


# O ``sleep_time`` padrão dos raspadores que não usam 1 s.
SLEEP_TIME_PADRAO = {"tjsp": 0.5, "tse": 10.0, "datajud": 0.5, "jusbr": 0.5, "pdpj": 0.5, "comunica_cnj": 0.5}


@pytest.mark.parametrize("sigla", list(_SCRAPERS))
def test_default_do_sleep_time(sigla):
    """Com :func:`test_cjsg_pausa_o_sleep_time_entre_os_pedidos`, a pausa padrão de cada portal."""
    assert jus.scraper(sigla).sleep_time == SLEEP_TIME_PADRAO.get(sigla, 1.0)


@pytest.mark.parametrize("sigla", list(_SCRAPERS))
def test_sleep_time_chega_aos_raspadores_internos(sigla):
    """O raspador e os raspadores guardados nele, como a consulta pública do TJPE, ficam com o ``sleep_time`` dado.

    Antes, o TJPE criava a consulta pública com o default de 1 s, e o TJDFT
    recusava ``sleep_time``. Quem delega cria o raspador interno no
    construtor: criado na primeira consulta, ele escaparia desta checagem.
    """
    scraper = jus.scraper(sigla, sleep_time=SLEEP_TIME)
    internos = [v for v in vars(scraper).values() if isinstance(v, HTTPScraper)]

    assert [s.sleep_time for s in (scraper, *internos)] == [SLEEP_TIME] * (1 + len(internos))


# Onde cada função ou classe que aceita ``sleep_time`` o recebe: a posição entre
# os argumentos posicionais (sem ``self``) ou ``None``, quando só por nome.
Alvos = dict[str, int | None]


def _registrar(alvos: Alvos, nome: str, posicionais: list[str], por_nome: list[str]) -> None:
    """Põe ``nome`` em ``alvos`` se ``sleep_time`` está entre os parâmetros."""
    posicionais = [p for p in posicionais if p not in ("self", "cls")]
    if "sleep_time" in posicionais:
        alvos[nome] = posicionais.index("sleep_time")
    elif "sleep_time" in por_nome:
        alvos[nome] = None


def _recebe_sleep_time(chamada: ast.Call, posicao: int | None) -> bool:
    if any(k.arg in ("sleep_time", None) for k in chamada.keywords):
        return True
    if any(isinstance(a, ast.Starred) for a in chamada.args):
        return True
    return posicao is not None and len(chamada.args) > posicao


def _nome_chamado(chamada: ast.Call) -> str | None:
    """Nome da função ou classe chamada, sem método de instância (``self.x(...)``)."""
    alvo = chamada.func
    if isinstance(alvo, ast.Attribute) and isinstance(alvo.value, ast.Name) and alvo.value.id in ("self", "cls"):
        return None
    return nome_de(alvo)


def _classes_http() -> Alvos:
    """Cada raspador HTTP do pacote cujo construtor aceita ``sleep_time``."""
    for sigla in _SCRAPERS:
        classe_da_sigla(sigla)  # importa o módulo de cada raspador registrado
    alvos: Alvos = {}
    for cls in subclasses(HTTPScraper):
        parametros = inspect.signature(cls).parameters.values()
        posicionais = [p.name for p in parametros if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        _registrar(alvos, cls.__name__, posicionais, [p.name for p in parametros if p.kind == p.KEYWORD_ONLY])
    return alvos


def _funcoes_e_dataclasses(arvore: ast.Module) -> Alvos:
    """Funções fora de classe com parâmetro ``sleep_time`` e classes com campo ``sleep_time``.

    O campo anotado no corpo da classe é o parâmetro do ``__init__`` de uma
    dataclass, como ``BuscaComTeto``.
    """
    metodos = {id(m) for c in nos_da_arvore(arvore) if isinstance(c, ast.ClassDef) for m in c.body}
    alvos: Alvos = {}
    for no in nos_da_arvore(arvore):
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)) and id(no) not in metodos:
            args = no.args
            posicionais = [a.arg for a in (*args.posonlyargs, *args.args)]
            _registrar(alvos, no.name, posicionais, [a.arg for a in args.kwonlyargs])
        elif isinstance(no, ast.ClassDef):
            campos = [c.target.id for c in no.body if isinstance(c, ast.AnnAssign) and isinstance(c.target, ast.Name)]
            _registrar(alvos, no.name, campos, [])
    return alvos


def _apelidos(arvore: ast.Module) -> dict[str, str]:
    """``{apelido: nome}`` de cada ``from ... import nome as apelido`` do módulo."""
    return {
        a.asname: a.name for no in nos_da_arvore(arvore) if isinstance(no, ast.ImportFrom) for a in no.names if a.asname
    }


def test_funcoes_e_raspadores_internos_recebem_o_sleep_time_de_quem_chama():
    """Toda chamada, em ``src/juscraper``, a função de módulo ou raspador que aceita ``sleep_time`` o passa.

    Sem isso, vale o default da função ou do raspador interno, e não o
    ``sleep_time`` que o usuário deu ao construtor. Só vê o parâmetro com esse
    nome (uma pausa com outro nome, como o ``intervalo`` do STF, fica de fora),
    e a busca é pelo nome da função: uma homônima, em outro módulo, também
    precisa passar ``sleep_time``.
    """
    arvores = arvores_do_pacote()
    alvos = _classes_http()
    for arvore in arvores.values():
        alvos.update(_funcoes_e_dataclasses(arvore))

    sem_sleep_time = []
    for rel, arvore in arvores.items():
        apelidos = _apelidos(arvore)
        for no in nos_da_arvore(arvore):
            if not isinstance(no, ast.Call) or (nome := _nome_chamado(no)) is None:
                continue
            nome = apelidos.get(nome, nome)
            if nome in alvos and not _recebe_sleep_time(no, alvos[nome]):
                sem_sleep_time.append(f"{rel}:{no.lineno} {nome}(...)")

    assert sem_sleep_time == []


def test_time_sleep_sem_literal():
    """A pausa vem do ``sleep_time``, não de um número fixo no código.

    Tropeço, não garantia: a constante nomeada passa, e serve para a espera
    que não é requisição ao portal, como a leitura de arquivo local no login
    do PDPJ. Onde o ``time.sleep`` pode aparecer está no gate de
    ``tests/core/test_pausa_entre_pedidos.py``; este confere só o literal.
    """
    literais = [
        f"{rel}:{no.lineno}"
        for rel, arvore in arvores_do_pacote().items()
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.Call)
        and isinstance(no.func, ast.Attribute)
        and no.func.attr == "sleep"
        and no.args
        and isinstance(no.args[0], ast.Constant)
    ]

    assert literais == []
