"""Contrato offline da subdivisão do dia que sozinho passa do teto do BFF do TJPA (01/01/1970).

O portal de mentira responde com as 50 decisões reais de
``dia_1970_julgamento_{texto,nulo}.json``, todas de 01/01/1970 para o filtro
(a data ``null`` conta nesse dia, como medido ao vivo em 18/12/2026). Ele
aplica os filtros do corpo como o BFF (``origem``, ``tipo``, ``relator``,
``orgaoJulgadorColegiado``, ``classe`` e as datas de julgamento), para na
contagem no teto e calcula as facetas sobre todas as decisões da busca, como
a agregação do Elasticsearch: relatores, órgãos e as classes mais frequentes
em ``"<código> - <nome em minúsculas>"``. Só o teto é do teste.
"""
import functools
import json
import warnings
from collections import Counter
from datetime import date

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjpa import download
from juscraper.courts.tjpa.schemas import InputCJSGTJPA
from juscraper.courts.tjpa.subdivisao import Pedaco, marca_das_facetas, pedacos_do_dia, subdivisor
from juscraper.utils.busca_com_teto import ForaDasListas, JanelaDaColeta, ListaDoIndice, SubdivisaoAnotada
from juscraper.utils.facetas import FacetaQueNaoFechaError
from tests._helpers import PortalComTeto, load_sample

HOJE = "2026-12-18"
_DIA = "1970-01-01"
_TJ, _TR = "tribunal de justiça do estado do pará", "turmas recursais dos juizados especiais"

# O aviso da divisão tem teste próprio em tests/tjpa/test_cjsg_auto_chunk_contract.py; aqui é esperado.
pytestmark = pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning")


@functools.cache
def _decisoes() -> tuple[dict, ...]:
    paginas = [json.loads(load_sample("tjpa", f"cjsg/dia_1970_julgamento_{n}.json")) for n in ("texto", "nulo")]
    return tuple(item for pagina in paginas for item in pagina["data"]["content"])


def _classe(item: dict) -> str:
    return f"{item['classe']['codigo']} - {item['classe']['nome'].lower()}"


def _atende(item: dict, payload: dict) -> bool:
    dia = item["datajulgamento"] or _DIA  # o ``null`` conta em 01/01/1970
    filtros = [
        item["origem"].lower() in payload["origem"],
        item["tipo"].lower() in payload["tipo"],
        payload.get("dataJulgamentoInicio", "0000") <= dia <= payload.get("dataJulgamentoFim", "9999"),
        "relator" not in payload or payload["relator"] in item["pessoas"],
        "orgaoJulgadorColegiado" not in payload
        or payload["orgaoJulgadorColegiado"] == item["orgaojulgadorcolegiado"]["nome"],
        "classe" not in payload or payload["classe"] == item["classe"]["nome"].lower(),
    ]
    return all(filtros)


def _faceta(valores: list[str], limite: int) -> list[dict]:
    return [{"value": valor, "count": n} for valor, n in Counter(valores).most_common(limite)]


class _Bff:
    def __init__(self, teto: int, classes: int = 10):
        self.teto = teto
        self.classes = classes

    def corpo(self, payload: dict) -> dict:
        achados = [item for item in _decisoes() if _atende(item, payload)]
        excedeu = len(achados) > self.teto
        servidos = achados[:self.teto]
        corte = payload["page"] * payload["size"]
        return {
            "message": "Sucesso",
            "data": {
                "totalElements": len(servidos),
                "totalPages": -(-len(servidos) // payload["size"]),
                "content": servidos[corte:corte + payload["size"]],
                "excedeuLimiteTecnico": True if excedeu else None,
                "limiteMaximo": self.teto if excedeu else None,
                "facets": {
                    "relatores": _faceta([pessoa for item in achados for pessoa in item["pessoas"]], 100),
                    "orgaosJulgadores": _faceta([item["orgaojulgadorcolegiado"]["nome"] for item in achados], 250),
                    "classes": _faceta([_classe(item) for item in achados], self.classes),
                },
            },
        }


@pytest.fixture
def portal(mocker, request):
    teto, classes = getattr(request, "param", (8, 10))
    estado = PortalComTeto(mocker, download, teto, HOJE)
    bff = _Bff(teto, classes)

    def responder(chamada):
        payload = json.loads(chamada.body)
        estado.receber(payload)
        return (200, {"Content-Type": "application/json"}, json.dumps(bff.corpo(payload)))

    with responses.RequestsMock() as rsps:
        rsps.add_callback(responses.POST, download.BASE_URL, callback=responder)
        yield estado


def _da_origem(*origens: str) -> list[dict]:
    return [item for item in _decisoes() if item["origem"].lower() in origens]


def test_busca_sem_termo_baixa_o_dia_1970_inteiro_pelas_subdivisoes(portal, recwarn):
    df = jus.scraper("tjpa").cjsg("")

    assert sorted(df["id"]) == sorted(item["id"] for item in _da_origem(_TJ))
    assert df["data_julgamento"].isna().all()
    assert not [aviso for aviso in recwarn.list if "contagem chega" in str(aviso.message)]
    relatores = {pedido.get("relator") for pedido in portal.pedidos if pedido.get("dataJulgamentoInicio") == _DIA}
    assert len(relatores - {None}) > 5
    # O dia inteiro é pedido uma vez só, para contá-lo; as listas pedem as páginas dela.
    dia_inteiro = [
        pedido for pedido in portal.pedidos
        if pedido.get("dataJulgamentoInicio") == _DIA and pedido.get("dataJulgamentoFim") == _DIA
        and "relator" not in pedido
    ]
    assert [pedido["page"] for pedido in dia_inteiro] == [0]


def test_duas_origens_sao_contadas_a_parte_e_o_relator_acima_do_teto_vai_ao_orgao_e_a_classe(portal):
    """Com as duas origens, o relator de 10 decisões (acima do teto de 8) é partido por órgão e classe."""
    df = jus.scraper("tjpa").cjsg("", origem=[_TJ, _TR])

    assert sorted(df["id"]) == sorted(item["id"] for item in _decisoes())
    no_dia = [pedido for pedido in portal.pedidos if pedido.get("dataJulgamentoInicio") == _DIA]
    assert {tuple(pedido["origem"]) for pedido in no_dia} >= {(_TJ,), (_TR,)}
    # Os 10 da relatora estão num órgão só: a subdivisão passa direto à classe (6 e 4).
    da_relatora = [pedido for pedido in no_dia if pedido.get("relator") == "ANA ANGELICA ABDULMASSIH OLEGARIO"]
    classes = {pedido.get("classe") for pedido in da_relatora}
    assert classes == {None, "recurso inominado cível", "agravo de instrumento"}
    assert not any("orgaoJulgadorColegiado" in pedido for pedido in da_relatora)


@pytest.mark.parametrize("portal", [(5, 10)], indirect=True)
def test_pedaco_que_nenhum_filtro_parte_vem_ate_o_teto_e_entra_no_aviso(portal):
    """Os 7 do mesmo relator, órgão e classe não se partem: saem 5, e o aviso dá o nome da lista."""
    with pytest.warns(UserWarning, match=r"na lista 'relator=VANDERLEY DE OLIVEIRA SILVA' \(pelo menos 5\)"):
        df = jus.scraper("tjpa").cjsg("")

    do_relator = [item for item in _da_origem(_TJ) if item["pessoas"] == ["VANDERLEY DE OLIVEIRA SILVA"]]
    assert len(do_relator) == 7
    assert any(pedido.get("relator") == "VANDERLEY DE OLIVEIRA SILVA" for pedido in portal.pedidos)
    assert (df["relator"] == "VANDERLEY DE OLIVEIRA SILVA").sum() == 5
    assert len(df) == len(_da_origem(_TJ)) - 2


def _pagina(total: int, **facetas: list[tuple[str, int]]) -> dict:
    return {"data": {"totalElements": total, "content": [], "facets": {
        nome: [{"value": valor, "count": n} for valor, n in valores] for nome, valores in facetas.items()
    }}}


def test_classes_que_a_faceta_nao_traz_ficam_fora_das_listas_com_o_numero():
    """A faceta de classes traz só as 10 mais frequentes: o que fica fora dela vai, com o número, para o aviso do fim.

    Classes de códigos diferentes com o mesmo nome viram um pedaço só, com as contagens somadas: o filtro
    compara o nome.
    """
    primeira = _pagina(10, relatores=[("X", 12), ("Y", 3)])
    do_relator = _pagina(
        10, relatores=[("X", 12)], orgaosJulgadores=[("O", 12)], classes=[("1 - a", 4), ("3 - a", 2), ("2 - b", 5)]
    )
    pedidos: list[InputCJSGTJPA] = []

    def pedir(filtros: InputCJSGTJPA) -> dict:
        pedidos.append(filtros)
        return do_relator

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        pedacos = pedacos_do_dia(InputCJSGTJPA(pesquisa=""), date(1970, 1, 1), primeira, pedir=pedir, teto=10)

    assert pedacos[0] == ForaDasListas("relator=X", 1)
    assert [
        (pedaco.filtros.relator, pedaco.filtros.classe, pedaco.contagem)
        for pedaco in pedacos[1:] if isinstance(pedaco, Pedaco)
    ] == [
        ("X", "a", 6), ("X", "b", 5), ("Y", None, 3)
    ]
    assert [filtros.relator for filtros in pedidos] == ["X"]


def test_lista_que_o_portal_nao_filtra_levanta():
    """Se o portal ignorar o filtro, a lista contada pela faceta volta com o dia inteiro: a coleta levanta."""
    primeira = _pagina(10, relatores=[("X", 6), ("Y", 4)])
    dia_inteiro = _pagina(10)

    def pedir_pagina(_filtros: InputCJSGTJPA, _pagina_1based: int) -> dict:
        return dia_inteiro

    listas_da_janela = subdivisor(InputCJSGTJPA(pesquisa=""), pedir_pagina, 10)
    listas = listas_da_janela(primeira, JanelaDaColeta(date(1970, 1, 1), lambda buscar, pagina: buscar(pagina)))

    assert listas is not None
    with pytest.raises(FacetaQueNaoFechaError, match=r"contou 6 decisões para 'relator=X'.*trouxe 10"):
        listas.listas[0](1)


def test_lista_remontada_acima_do_teto_nao_e_conferida():
    """O pedaço que nenhum critério parte, contado acima do teto, volta no teto quando a retomada o remonta.

    Na sessão que o contou, a página 1 dele vem guardada e não é conferida; remontado pela descrição, sem ela, a
    página pedida para no teto, e a conferência não pode tomá-la pelo filtro ignorado.
    """
    inp = InputCJSGTJPA(pesquisa="")
    dia = date(1970, 1, 1)
    filtros = {"relator": "X", "orgao_julgador_colegiado": "O", "classe": "c"}
    pedaco = Pedaco(inp.model_copy(update={"data_julgamento_inicio": _DIA, "data_julgamento_fim": _DIA, **filtros}), 15)
    no_teto = _pagina(10)

    listas_da_janela = subdivisor(inp, lambda _filtros, _pagina_1based: no_teto, 10)
    primeira = _pagina(10)
    anotada = SubdivisaoAnotada([pedaco.descrever(inp, marca_das_facetas(primeira))], [])
    listas = listas_da_janela(primeira, JanelaDaColeta(dia, lambda buscar, pagina: buscar(pagina), anotada))

    assert listas is not None
    assert listas.listas[0](1) is no_teto


def test_sem_facetas_o_dia_fica_inteiro_sem_pedido():
    """Se o portal deixar de mandar as facetas, o dia fica como uma lista só, cortada no teto com o aviso de antes."""
    primeira = {"data": {"totalElements": 10_000, "content": []}}

    def nao_pede(_filtros: InputCJSGTJPA) -> dict:
        raise AssertionError("a subdivisão sem facetas não pede nada")

    pedacos = pedacos_do_dia(InputCJSGTJPA(pesquisa=""), date(1970, 1, 1), primeira, pedir=nao_pede, teto=10_000)

    assert len(pedacos) == 1
    pedaco = pedacos[0]
    assert isinstance(pedaco, Pedaco)
    assert pedaco.pagina is primeira
    assert pedaco.filtros.data_julgamento_inicio == pedaco.filtros.data_julgamento_fim == _DIA


def _contagens_da_subdivisao(pedidos: list[dict]) -> list[dict]:
    """Os pedidos que só contam um pedaço do dia que a subdivisão parte: uma origem inteira, ou a relatora de 10."""
    return [
        pedido for pedido in pedidos
        if pedido.get("dataJulgamentoInicio") == _DIA and pedido["page"] == 0 and (
            ("relator" not in pedido and len(pedido["origem"]) == 1)
            or (pedido.get("relator") == "ANA ANGELICA ABDULMASSIH OLEGARIO" and "classe" not in pedido)
        )
    ]


def test_retomada_do_dia_subdividido_nao_conta_o_dia_de_novo(portal, tmp_path):
    """A pasta guarda os filtros de cada lista: a sessão que retoma o dia remonta as listas sem recontá-lo.

    Antes, ela refazia a árvore de contagens (medido em 18/12/2026 no dia 01/01/1970: 5 pedidos só com o Tribunal de
    Justiça, 11 com as duas origens); agora pede só a página 1 do dia, para conferir o total, e as listas que faltam.
    """
    pasta = tmp_path / "coleta"
    # Cai a primeira lista da relatora partida por classe, depois de contadas as origens e ela.
    portal.falhar = lambda pedido: (
        pedido.get("relator") == "ANA ANGELICA ABDULMASSIH OLEGARIO" and "classe" in pedido and pedido["page"] == 0
    )
    with pytest.raises(ColetaParcialError):
        jus.scraper("tjpa").cjsg("", origem=[_TJ, _TR], retomada=str(pasta))
    assert len(_contagens_da_subdivisao(portal.pedidos)) == 3  # as duas origens e a relatora acima do teto

    portal.falhar = None
    portal.pedidos.clear()
    df = jus.scraper("tjpa").cjsg("", origem=[_TJ, _TR], retomada=str(pasta))

    assert sorted(df["id"]) == sorted(item["id"] for item in _decisoes())
    assert _contagens_da_subdivisao(portal.pedidos) == []
    dia_inteiro = [
        pedido for pedido in portal.pedidos
        if pedido.get("dataJulgamentoInicio") == _DIA and len(pedido["origem"]) == 2
    ]
    assert len(dia_inteiro) == 1


def _remontar_com(primeira: dict, anotada: SubdivisaoAnotada, resposta: dict) -> tuple[list, list[InputCJSGTJPA]]:
    """As listas que o gancho devolve na retomada do dia com ``anotada``, e os pedidos de contagem que ele fez."""
    contados: list[InputCJSGTJPA] = []

    def pedir_pagina(filtros: InputCJSGTJPA, _pagina_1based: int) -> dict:
        contados.append(filtros)
        return resposta

    janela: JanelaDaColeta[dict] = JanelaDaColeta(date(1970, 1, 1), lambda buscar, pagina: buscar(pagina), anotada)
    listas = subdivisor(InputCJSGTJPA(pesquisa=""), pedir_pagina, 10)(primeira, janela)
    assert listas is not None
    return list(listas.listas), contados


def test_retomada_com_as_facetas_do_dia_mudadas_conta_o_dia_de_novo():
    """A contagem do dia para no teto e não muda; as facetas, sim: com outras, os pedaços gravados não valem."""
    inp = InputCJSGTJPA(pesquisa="")
    antes = _pagina(10, relatores=[("X", 6), ("Y", 4)])
    agora = _pagina(10, relatores=[("X", 6), ("Y", 4), ("Z", 3)])
    gravados = [
        Pedaco(inp.model_copy(update={"data_julgamento_inicio": _DIA, "data_julgamento_fim": _DIA, "relator": r}), n)
        for r, n in (("X", 6), ("Y", 4))
    ]
    anotada = SubdivisaoAnotada([pedaco.descrever(inp, marca_das_facetas(antes)) for pedaco in gravados], [])

    listas, _ = _remontar_com(antes, anotada, _pagina(4))
    assert [lista.nome for lista in listas] == ["relator=X", "relator=Y"]
    listas, _ = _remontar_com(agora, anotada, _pagina(4))
    assert [lista.nome for lista in listas] == ["relator=X", "relator=Y", "relator=Z"]


def test_pedaco_contado_pela_propria_pagina_e_conferido_quando_remontado():
    """A origem contada pela página 1 dela grava essa contagem: remontada, a lista com o dia inteiro levanta."""
    inp = InputCJSGTJPA(pesquisa="", origem=[_TJ, _TR])
    primeira = _pagina(10)
    do_dia = {"data_julgamento_inicio": _DIA, "data_julgamento_fim": _DIA}
    origem = Pedaco(inp.model_copy(update={**do_dia, "origem": [_TR]}), pagina=_pagina(4))
    anotada = SubdivisaoAnotada([origem.descrever(inp, marca_das_facetas(primeira))], [])

    janela: JanelaDaColeta[dict] = JanelaDaColeta(date(1970, 1, 1), lambda buscar, pagina: buscar(pagina), anotada)
    listas = subdivisor(inp, lambda _filtros, _pagina_1based: _pagina(10), 10)(primeira, janela)

    assert listas is not None
    with pytest.raises(FacetaQueNaoFechaError, match=r"contou 4 decisões para 'origem=turmas"):
        listas.listas[0](1)


def _janela(anotada: SubdivisaoAnotada | None = None) -> JanelaDaColeta[dict]:
    return JanelaDaColeta(date(1970, 1, 1), lambda buscar, pagina: buscar(pagina), anotada)


def _so_pedacos(itens: list[Pedaco | ForaDasListas]) -> list[Pedaco]:
    pedacos = [item for item in itens if isinstance(item, Pedaco)]
    assert len(pedacos) == len(itens)
    return pedacos


def _do_dia(inp: InputCJSGTJPA, **filtros: str) -> InputCJSGTJPA:
    return inp.model_copy(update={"data_julgamento_inicio": _DIA, "data_julgamento_fim": _DIA, **filtros})


def test_faceta_que_chega_ao_limite_de_valores_cede_a_vez_a_completa():
    """Na página real do dia 01/01/1970, a faceta de órgãos (completa) parte o dia antes da de relatores.

    A de relatores traz 100 valores, o limite: pode ter deixado outros de fora. A de órgãos traz 24, abaixo de 250.
    """
    primeira = json.loads(load_sample("tjpa", "cjsg/dia_1970_julgamento_texto.json"))
    assert len(primeira["data"]["facets"]["relatores"]) == 100

    itens = pedacos_do_dia(
        InputCJSGTJPA(pesquisa=""), date(1970, 1, 1), primeira, pedir=lambda _filtros: _pagina(5), teto=10_000
    )
    pedacos = _so_pedacos(itens)

    orgaos = [item["value"] for item in primeira["data"]["facets"]["orgaosJulgadores"]]
    assert [pedaco.filtros.orgao_julgador_colegiado for pedaco in pedacos] == orgaos
    assert {pedaco.filtros.relator for pedaco in pedacos} == {None}


def test_cada_origem_guarda_a_pagina_que_a_contou():
    """Com as duas origens, a página 1 que conta cada uma fica no pedaço: a lista não a pede de novo."""
    respostas = {_TJ: _pagina(4), _TR: _pagina(3)}

    def da_origem(filtros: InputCJSGTJPA) -> dict:
        assert filtros.origem is not None
        return respostas[filtros.origem[0]]

    itens = pedacos_do_dia(
        InputCJSGTJPA(pesquisa="", origem=[_TJ, _TR]), date(1970, 1, 1), _pagina(10), pedir=da_origem, teto=10,
    )
    pedacos = _so_pedacos(itens)

    assert [(pedaco.filtros.origem, pedaco.pagina) for pedaco in pedacos] == [
        ([_TJ], respostas[_TJ]), ([_TR], respostas[_TR])
    ]
    assert all(pedaco.pagina is da_origem(pedaco.filtros) for pedaco in pedacos)


def test_lista_devolve_a_pagina_1_guardada_sem_pedir_e_pede_as_outras():
    primeira = _pagina(10)
    pedidos: list[int] = []

    def pedir_pagina(_filtros: InputCJSGTJPA, pagina_1based: int) -> dict:
        pedidos.append(pagina_1based)
        return _pagina(10)

    listas = subdivisor(InputCJSGTJPA(pesquisa=""), pedir_pagina, 10)(primeira, _janela())

    assert listas is not None
    assert listas.listas[0](1) is primeira
    assert pedidos == []
    listas.listas[0](2)
    assert pedidos == [2]


def test_indice_que_muda_no_meio_da_coleta_nao_reprova_a_lista():
    """A faceta foi contada antes da coleta longa: a lista com outro número abaixo do teto passa."""
    primeira = _pagina(10, relatores=[("X", 6), ("Y", 4)])
    outra_contagem = _pagina(5)

    listas = subdivisor(InputCJSGTJPA(pesquisa=""), lambda _filtros, _pagina_1based: outra_contagem, 10)(
        primeira, _janela()
    )

    assert listas is not None
    assert listas.listas[0](1) is outra_contagem


def test_lista_que_o_portal_nao_filtra_levanta_com_o_tribunal():
    primeira = _pagina(10, relatores=[("X", 6), ("Y", 4)])

    listas = subdivisor(InputCJSGTJPA(pesquisa=""), lambda _filtros, _pagina_1based: _pagina(10), 10)(
        primeira, _janela()
    )

    assert listas is not None
    with pytest.raises(FacetaQueNaoFechaError, match=r"^TJPA: a faceta contou 6 decisões") as erro:
        listas.listas[0](1)
    assert erro.value.tribunal == "TJPA"


def test_o_que_fica_fora_das_listas_sai_com_elas_contadas_ou_remontadas():
    """O ``ForaDasListas`` do pedaço que a faceta não cobre vai com as listas, e a retomada o devolve."""
    inp = InputCJSGTJPA(pesquisa="")
    primeira = _pagina(10, relatores=[("X", 12), ("Y", 3)])
    do_relator = _pagina(10, relatores=[("X", 12)], orgaosJulgadores=[("O", 7), ("P", 4)])

    listas = subdivisor(inp, lambda _filtros, _pagina_1based: do_relator, 10)(primeira, _janela())

    assert listas is not None
    assert listas.fora == [ForaDasListas("relator=X", 1)]
    nomeadas = [lista for lista in listas.listas if isinstance(lista, ListaDoIndice)]
    assert [lista.nome for lista in nomeadas] == [
        "relator=X, orgao_julgador_colegiado=O", "relator=X, orgao_julgador_colegiado=P", "relator=Y"
    ]

    anotada = SubdivisaoAnotada([lista.descricao or "" for lista in nomeadas], listas.fora)
    remontadas = subdivisor(inp, lambda _filtros, _pagina_1based: _pagina(3), 10)(primeira, _janela(anotada))

    assert remontadas is not None
    assert remontadas.fora == [ForaDasListas("relator=X", 1)]


def test_pedaco_contado_pela_faceta_e_conferido_quando_remontado():
    """A contagem da faceta vai para a descrição: remontada, a lista que volta com o dia inteiro levanta."""
    inp = InputCJSGTJPA(pesquisa="")
    primeira = _pagina(10)
    pedaco = Pedaco(_do_dia(inp, relator="X"), 6)
    anotada = SubdivisaoAnotada([pedaco.descrever(inp, marca_das_facetas(primeira))], [])

    listas = subdivisor(inp, lambda _filtros, _pagina_1based: _pagina(10), 10)(primeira, _janela(anotada))

    assert listas is not None
    with pytest.raises(FacetaQueNaoFechaError, match=r"contou 6 decisões para 'relator=X'"):
        listas.listas[0](1)


def test_descricao_com_contagem_que_nao_e_numero_nao_se_remonta():
    inp = InputCJSGTJPA(pesquisa="")
    marca = marca_das_facetas(_pagina(10))
    descricao = Pedaco(_do_dia(inp, relator="X"), 6).descrever(inp, marca)

    assert Pedaco.ler(_do_dia(inp), descricao, marca) == Pedaco(_do_dia(inp, relator="X"), 6)
    assert Pedaco.ler(_do_dia(inp), descricao.replace('"contagem": 6', '"contagem": "6"'), marca) is None


def test_pagina_que_conta_o_pedaco_sem_a_contagem_levanta():
    sem_contagem: dict = {"data": {"content": []}}

    with pytest.raises(PaginaInesperadaError) as erro:
        pedacos_do_dia(
            InputCJSGTJPA(pesquisa="", origem=[_TJ, _TR]), date(1970, 1, 1), _pagina(10),
            pedir=lambda _filtros: sem_contagem, teto=10,
        )

    assert str(erro.value) == (
        "TJPA: a página que conta um pedaço do dia subdividido não traz a contagem de resultados."
    )
    assert (erro.value.tribunal, erro.value.etapa, erro.value.pagina) == ("TJPA", "contagem", 1)
