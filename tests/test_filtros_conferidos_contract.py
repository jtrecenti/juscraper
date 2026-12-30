"""Os filtros pelo nome, conferidos na lista de opções do portal antes da busca, nos tribunais e agregadores.

As listas são as dos portais (samples de 26/12/2026 e anteriores). A regra está em "Filtros pelo nome da opção",
em ``docs/api-conventions.md``.
"""
from __future__ import annotations

import warnings
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import parse_qsl

import pytest
import requests
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.aggregators.cnj.atos_parse import ATOS_URL as URL_DOS_ATOS_DO_CNJ
from juscraper.aggregators.comunica_cnj.download import BASE_URL as URL_DO_COMUNICA
from juscraper.aggregators.falcao.download import SEARCH_URL as URL_DO_FALCAO
from juscraper.common.identidade import identidade_da_busca
from juscraper.common.opcoes import Opcao, Opcoes
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.stm.download import BASE_URL as URL_DO_STM
from juscraper.courts.tjba.download import GRAPHQL_URL as URL_DO_TJBA
from juscraper.courts.tjes.download import BASE_URL as URL_DO_TJES
from juscraper.courts.tjpa.download import BASE_URL as URL_DO_TJPA
from juscraper.courts.tjpb.download import SEARCH_URL as URL_DO_TJPB
from juscraper.courts.tjpe.download import SEARCH_URL as URL_DO_TJPE
from juscraper.courts.tjpi.download import BASE_URL as URL_DO_TJPI
from juscraper.courts.tjpi.download import TERMO_DO_CATALOGO
from juscraper.courts.tjrn.download import BASE_URL as URL_DO_TJRN
from juscraper.courts.tjro.download import BASE_URL as URL_DO_TJRO
from juscraper.courts.tjro.schemas import InputCJSGTJRO
from juscraper.courts.tjrs.download import BASE_URL as URL_DO_TJRS
from juscraper.utils.catalogo import conferir_nomes, opcoes_do_portal
from tests._eproc.trf import url_da_pagina
from tests._helpers import (
    corpo_enviado,
    corpo_form_enviado,
    corpo_json_enviado,
    load_sample,
    load_sample_bytes,
    params_enviados,
)
from tests._listas_de_opcoes import buscas_feitas, registrar_listas
from tests.tjes._cjsg_contract import _clausula
from tests.tjpe._helpers import registrar_busca, sample


@dataclass(frozen=True)
class Busca:
    """Uma busca com filtros pelo nome: como responder a ela e onde o pedido leva o filtro."""

    tribunal: str
    url: str
    vazia: str  # o sample da busca sem resultado
    enviado: Callable[[requests.PreparedRequest], dict[str, Any]]
    metodo: str = "cjsg"
    verbo: str = responses.GET
    argumentos: dict[str, Any] = field(default_factory=dict)
    codificacao: str = "utf-8"

    def registrar(self) -> None:
        registrar_listas(self.tribunal)
        if self.tribunal == "tjpe":  # o sample dele guarda também o cabeçalho, que traz a contagem
            registrar_busca(sample("no_results"))
            return
        tipo = "application/json" if self.vazia.endswith("json") else f"text/html; charset={self.codificacao}"
        responses.add(self.verbo, self.url, body=load_sample_bytes(self.tribunal, self.vazia), content_type=tipo)

    def fazer(self, raspador: Any = None, **filtros: Any) -> None:
        raspador = raspador or jus.scraper(self.tribunal, sleep_time=0)
        getattr(raspador, self.metodo)(**{"paginas": 1, **self.argumentos, **filtros})


_TJRN = Busca(
    "tjrn", URL_DO_TJRN, "cjsg/no_results.json", lambda r: corpo_json_enviado(r)["jurisprudencia"],
    verbo=responses.POST, argumentos={"pesquisa": "dano moral"},
)
_TJES = Busca(
    "tjes", f"{URL_DO_TJES}/search", "cjsg/no_results.json", params_enviados, argumentos={"pesquisa": ""}
)
_TJES_1G = Busca(
    "tjes", f"{URL_DO_TJES}/search", "cjpg/no_results.json", params_enviados, "cjpg", argumentos={"pesquisa": ""}
)
_TJPI = Busca("tjpi", URL_DO_TJPI, "cjsg/no_results.html", params_enviados, argumentos={"pesquisa": "dano moral"})
_TJRO = Busca(
    "tjro", URL_DO_TJRO, "cjsg/no_results.json", lambda r: corpo_json_enviado(r)["fields"],
    verbo=responses.POST, argumentos={"pesquisa": "dano moral"},
)
_STM = Busca("stm", URL_DO_STM, "cjsg/no_results.html", params_enviados, argumentos={"pesquisa": "dano moral"})
_STM_PROCESSOS = Busca("stm", URL_DO_STM, "processos/no_results.html", params_enviados, "listar_processos")
_FALCAO = Busca(
    "falcao", URL_DO_FALCAO, "pesquisa/acordaos_vazio.json", params_enviados, "listar_decisoes",
    argumentos={"pesquisa": "dano moral"},
)
_CNJ = Busca("cnj", URL_DOS_ATOS_DO_CNJ, "listar_atos/no_results.html", params_enviados, "listar_atos")
_COMUNICA = Busca(
    "comunica_cnj", URL_DO_COMUNICA, "listar_comunicacoes/no_results.json", params_enviados, "listar_comunicacoes",
    argumentos={"pesquisa": "liminar"},
)
_TJBA = Busca(
    "tjba", URL_DO_TJBA, "cjsg/no_results.json", lambda r: corpo_json_enviado(r)["variables"]["decisaoFilter"],
    verbo=responses.POST, argumentos={"pesquisa": "dano moral"},
)
_TJPA = Busca(
    "tjpa", URL_DO_TJPA, "cjsg/no_results.json", corpo_json_enviado,
    verbo=responses.POST, argumentos={"pesquisa": "dano moral"},
)
_TJPB = Busca(
    "tjpb", URL_DO_TJPB, "cjsg/no_results.json", lambda r: corpo_json_enviado(r)["jurisprudencia"],
    verbo=responses.POST, argumentos={"pesquisa": "dano moral"},
)
_TJPE = Busca("tjpe", URL_DO_TJPE, "cjsg/no_results.json", params_enviados, argumentos={"pesquisa": "dano moral"})
_TJRS = Busca(
    "tjrs", URL_DO_TJRS, "cjsg/no_results.json", lambda r: dict(parse_qsl(corpo_form_enviado(r)["parametros"])),
    verbo=responses.POST, argumentos={"pesquisa": "dano moral"},
)
_TRF2 = Busca(
    "trf2", url_da_pagina("trf2", 1), "cjsg/no_results.html", lambda r: dict(parse_qsl(corpo_enviado(r))),
    verbo=responses.POST, argumentos={"pesquisa": "dano moral"}, codificacao="iso-8859-1",
)
_TRF4 = replace(_TRF2, tribunal="trf4", url=url_da_pagina("trf4", 1))

#: Busca, filtro, nome digitado em outra caixa, sem acento ou com espaço a mais, campo do pedido e o que ele leva.
_CASOS = [
    # As listas do TJRN não têm todos os nomes do SAJ: o nome digitado vai junto.
    (_TJRN, "classe", "deposito", "id_classe_judicial", ["deposito", "DEPÓSITO", "Depósito"]),
    (_TJRN, "orgao_julgador", "6ª vara criminal da comarca de natal", "id_orgao_julgador",
     ["6ª vara criminal da comarca de natal", "6ª Vara Criminal da Comarca de Natal"]),
    (_TJRN, "relator", "Damiana  Maria da Silva", "id_relator", ["Damiana  Maria da Silva", "DAMIANA MARIA DA SILVA"]),
    (_TJRN, "colegiado", "PRIMEIRA CAMARA CIVEL", "id_colegiado", ["PRIMEIRA CAMARA CIVEL", "Primeira Câmara Cível"]),
    (_TJES, "classe", "apelacao civel", "q", _clausula("classe_judicial", "APELAÇÃO CÍVEL")),
    (_TJES, "orgao_julgador", "1ª CAMARA CIVEL", "q", _clausula("orgao_julgador", "1ª Câmara Cível")),
    # As listas do TJES com 100 nomes estão cortadas: o nome digitado vai junto.
    (_TJES, "relator", "Paulo Abiguenem Abib", "q", _clausula(
        "magistrado", "Paulo Abiguenem Abib", "PAULO ABIGUENEM ABIB"
    )),
    (_TJES, "assunto", "indenizacao por dano moral", "q", _clausula(
        "lista_assunto", "indenizacao por dano moral", "Indenização por Dano Moral"
    )),
    (_TJES_1G, "comarca", "VITORIA", "q", _clausula("comarca", "Vitória")),
    (_TJPI, "relator", "Agrimar  Rodrigues de Araújo", "relator", "AGRIMAR RODRIGUES DE ARAUJO"),
    (_TJPI, "classe", "apelacao civel", "classe", "APELAÇÃO CÍVEL"),
    (_TJPI, "orgao", "1ª CAMARA ESPECIALIZADA CIVEL", "orgao", "1ª Câmara Especializada Cível"),
    (_TJRO, "relator", "José Torres Ferreira", "ds_nome.raw", "JOSE TORRES FERREIRA"),
    (_TJRO, "classe", "apelacao civel", "ds_classe_judicial.raw", ["APELACAO CIVEL", "APELAÇÃO CÍVEL"]),
    (_TJRO, "orgao_julgador", "1ª turma recursal -  gabinete 02", "ds_orgao_julgador.raw",
     "1ª Turma Recursal - Gabinete 02"),
    (_TJRO, "orgao_julgador_colegiado", "1ª CAMARA CIVEL", "ds_orgao_julgador_colegiado.raw", "1ª Câmara Cível"),
    (_STM, "classe", "apelacao", "fq_classe", "APELAÇÃO"),
    (_STM, "relator", "Alvaro Luiz  Pinto", "fq_ministro_relator", "ALVARO LUIZ PINTO"),
    (_STM, "relator_acordao", "aldo da silva fagundes", "fq_ministro_relator_acordao", "ALDO DA SILVA FAGUNDES"),
    (_STM, "revisor", "alvaro luiz pinto", "fq_ministro_revisor", "ALVARO LUIZ PINTO"),
    (_STM, "assunto", '"lavagem" ou ocultacao de bens', "fq_assunto_pesquisa",
     '\\"LAVAGEM\\" OU OCULTAÇÃO DE BENS'),
    (_STM_PROCESSOS, "cjm", "10ª circunscricao judiciaria militar - ce", "fq_cjm",
     "10ª CIRCUNSCRIÇÃO JUDICIÁRIA MILITAR - CE"),
    (_STM_PROCESSOS, "orgao", "1ª auditoria da 1ª cjm", "fq_orgao", "1ª AUDITORIA DA 1ª CJM"),
    (_STM_PROCESSOS, "conselho", "conselho especial de justica - aeronautica", "fq_conselho",
     "CONSELHO ESPECIAL DE JUSTIÇA - AERONÁUTICA"),
    (_STM_PROCESSOS, "classe", "acordo de nao persecucao penal", "fq_classe", "ACORDO DE NÃO PERSECUÇÃO PENAL"),
    (_STM_PROCESSOS, "assunto", '"lavagem" ou ocultacao de bens', "fq_assunto_pesquisa",
     '\\"LAVAGEM\\" OU OCULTAÇÃO DE BENS'),
    (_STM_PROCESSOS, "situacao", "aguardando  baixa", "fq_situacao", "AGUARDANDO BAIXA"),
    (_FALCAO, "classe", "rot", "classeProcesso", "ROT"),
    (_FALCAO, "orgao_julgador", "orgao especial", "orgaoJulgador", "Orgao Especial,Órgão Especial"),
    # As listas de relatores e de prioridades do Falcão estão cortadas: o nome digitado vai junto.
    (_FALCAO, "relator", "Alexandre Teixeira de Freitas Bastos Cunha", "nomeRelator",
     "Alexandre Teixeira de Freitas Bastos Cunha,ALEXANDRE TEIXEIRA DE FREITAS BASTOS CUNHA"),
    (_FALCAO, "prioridade", "assedio moral ou sexual", "prioridade",
     "assedio moral ou sexual,Assédio Moral ou Sexual"),
    (_COMUNICA, "sigla_tribunal", "tre-sp", "siglaTribunal", "TRE-SP"),
    (_TJBA, "relatores", "Vera  Lúcia Freire de Carvalho", "relatores", ["VERA LUCIA FREIRE DE CARVALHO"]),
    (_TJPA, "relator", "ezilda pastana mutran", "relator", "EZILDA PASTANA MUTRAN"),
    (_TJPE, "relator", "EURICO  BRANDAO DE BARROS CORREIA", "relator.equals", "Eurico Brandão de Barros Correia"),
    (_TJRS, "relator", "eduardo delgado", "filtroRelator", "510"),
    (_TJPB, "id_orgao_julgador", "1ª CAMARA  CIVEL", "id_orgao_julgador", "6"),
    (_TJPB, "id_relator", "joas de brito pereira filho", "id_relator", "9"),
]


def _id(valor: Any) -> str:
    return f"{valor.tribunal}-{valor.metodo}" if isinstance(valor, Busca) else ""


@pytest.mark.parametrize(
    ("busca", "filtro", "digitado", "campo", "esperado"), _CASOS, ids=[f"{_id(c[0])}-{c[1]}" for c in _CASOS]
)
@responses.activate
def test_o_nome_vai_como_o_portal_o_escreve(busca, filtro, digitado, campo, esperado):
    busca.registrar()

    busca.fazer(**{filtro: digitado})

    [pedido] = buscas_feitas()
    assert busca.enviado(pedido)[campo] == esperado


_COMPLETAS = [
    (busca, filtro) for busca, filtro, _, _, esperado in _CASOS
    if not isinstance(esperado, list) and (busca, filtro) not in (
        (_TJES, "relator"), (_TJES, "assunto"), (_FALCAO, "relator"), (_FALCAO, "prioridade")
    )
] + [(_TJRO, "tipo"), (_TJBA, "relatores"), (_TJBA, "orgaos"), (_TJBA, "classe"), (_TJPE, "classe")]


@pytest.mark.parametrize(("busca", "filtro"), _COMPLETAS, ids=[f"{_id(c[0])}-{c[1]}" for c in _COMPLETAS])
@responses.activate
def test_nome_que_nao_existe_levanta_antes_da_busca(busca, filtro):
    busca.registrar()

    with pytest.raises(ValueError, match=r"(?is)nome que não existe.*parecid"):
        busca.fazer(**{filtro: "nome que não existe"})

    assert not buscas_feitas()


_INCOMPLETAS = [
    (_TJRN, "classe", "AGRAVO INTERNO EM APELACAO"),
    (_TJES, "relator", "PAULO ABIGUENEM"),
    (_TJES_1G, "classe", "PROCEDIMENTO COMUM CIVIL"),
    (_TJRO, "classe", "APELACAO CIVIL"),
    (_FALCAO, "relator", "ALEXANDRE TEIXEIRA DE FREITAS"),
]


@pytest.mark.parametrize(("busca", "filtro", "nome"), _INCOMPLETAS, ids=[f"{_id(c[0])}-{c[1]}" for c in _INCOMPLETAS])
@responses.activate
def test_nome_fora_de_lista_incompleta_vai_como_veio_e_a_busca_vazia_avisa(busca, filtro, nome):
    """O portal também filtra por nomes que a lista não traz: ele não é recusado, e o zero sai com aviso."""
    busca.registrar()

    with pytest.warns(UserWarning, match=f"a busca não trouxe nada, e {filtro} '{nome}' não está.*parecidos: \\['"):
        busca.fazer(**{filtro: nome})

    [pedido] = buscas_feitas()
    assert nome in str(busca.enviado(pedido))


@responses.activate
def test_classe_da_turma_recursal_do_tjes_nao_tem_lista():
    """``/facets`` não traz as classes deste core: a classe vai como veio, sem pedido à toa, e o zero avisa."""
    _TJES.registrar()

    with pytest.warns(UserWarning, match="classe 'Classe Nova' não está na lista do formulário"):
        _TJES.fazer(core="turma_recursal_legado", classe="Classe Nova")

    assert len(responses.calls) == 1


@responses.activate
def test_busca_com_resultado_nao_avisa_do_nome_fora_da_lista():
    registrar_listas("tjrn")
    responses.add(
        responses.POST, URL_DO_TJRN, body=load_sample("tjrn", "cjsg/sistema_saj.json"), content_type="application/json"
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        jus.scraper("tjrn", sleep_time=0).cjsg_download(
            "dano moral", paginas=1, classe="Agravo Interno em Apelação Cível", decisoes="Acórdão"
        )

    assert corpo_json_enviado(buscas_feitas()[0])["jurisprudencia"]["id_classe_judicial"] == [
        "Agravo Interno em Apelação Cível"
    ]


_UM_POR_TRIBUNAL = [
    (_TJRN, {"classe": "DEPÓSITO"}),
    (_TJES, {"classe": "APELAÇÃO CÍVEL"}),
    (_TJPI, {"classe": "APELAÇÃO CÍVEL"}),
    (_TJRO, {"relator": "JOSE TORRES FERREIRA"}),
    (_STM, {"classe": "APELAÇÃO"}),
    (_STM_PROCESSOS, {"classe": "ACORDO DE NÃO PERSECUÇÃO PENAL"}),
    (_FALCAO, {"classe": "ROT"}),
    (_CNJ, {"tipo": "Resolução"}),
    (_COMUNICA, {"sigla_tribunal": "TJSP"}),
    (_TJBA, {"relatores": "VERA LUCIA FREIRE DE CARVALHO"}),
    (_TJPA, {"relator": "EZILDA PASTANA MUTRAN"}),
    (_TJPE, {"relator": "Eurico Brandão de Barros Correia"}),
    (_TJRS, {"relator": "Eduardo Delgado"}),
    (_TRF2, {"classe": "Apelação Cível"}),
    (_TRF4, {"classe": "Apelação Cível"}),
]
_IDS = [_id(busca) for busca, _ in _UM_POR_TRIBUNAL]


@pytest.mark.parametrize(("busca", "filtros"), _UM_POR_TRIBUNAL, ids=_IDS)
@responses.activate
def test_a_lista_e_lida_uma_vez_por_raspador(busca, filtros):
    raspador = jus.scraper(busca.tribunal, sleep_time=0)
    for _ in range(2):
        busca.registrar()
        busca.fazer(raspador, **filtros)

    assert len(buscas_feitas()) == 2
    assert len(responses.calls) == 3

    busca.registrar()
    busca.fazer(**filtros)
    assert len(responses.calls) == 5  # outro raspador a lê de novo


@pytest.mark.parametrize("busca", [busca for busca, _ in _UM_POR_TRIBUNAL], ids=_IDS)
@responses.activate
def test_busca_sem_filtro_pelo_nome_nao_pede_a_lista(busca):
    busca.registrar()

    busca.fazer(**({"pesquisa": "0000002-80.2014.7.10.0010"} if busca is _STM_PROCESSOS else {}))

    assert len(responses.calls) == len(buscas_feitas()) == 1


@pytest.mark.parametrize(("busca", "filtros"), _UM_POR_TRIBUNAL, ids=_IDS)
@responses.activate
def test_retomada_completa_nao_pede_a_lista(busca, filtros, tmp_path):
    busca.registrar()
    busca.fazer(**filtros, retomada=tmp_path)
    feitos = len(responses.calls)

    busca.fazer(**filtros, retomada=tmp_path)

    assert len(responses.calls) == feitos == 2


@pytest.mark.parametrize(
    ("busca", "classe", "relator"),
    [(_TJPI, "APELAÇÃO CÍVEL", "agrimar rodrigues de araujo"), (_TJPA, "ação rescisória", "ezilda pastana mutran")],
    ids=["tjpi", "tjpa"],
)
@responses.activate
def test_as_listas_do_mesmo_pedido_servem_ao_outro_filtro(busca, classe, relator):
    """O portal manda relator, classe e órgão juntos: a busca seguinte, com outro filtro, não pede de novo."""
    raspador = jus.scraper(busca.tribunal, sleep_time=0)
    busca.registrar()
    busca.fazer(raspador, classe=classe)
    busca.fazer(raspador, relator=relator)

    assert len(responses.calls) == 3


@responses.activate
def test_grafias_do_mesmo_nome_na_lista_completa():
    """O ``pje2g`` guarda a classe em duas grafias: a exata vai só, e a outra leva as duas."""
    _TJES.registrar()

    _TJES.fazer(classe="recurso inominado civel")
    _TJES.fazer(classe="Recurso Inominado Cível")

    as_duas, exata = (params_enviados(pedido)["q"] for pedido in buscas_feitas())
    assert as_duas in {
        _clausula("classe_judicial", *grafias)
        for grafias in (
            ("RECURSO INOMINADO CÍVEL", "Recurso Inominado Cível"),
            ("Recurso Inominado Cível", "RECURSO INOMINADO CÍVEL"),
        )
    }
    assert exata == _clausula("classe_judicial", "Recurso Inominado Cível")


@responses.activate
def test_classe_do_tjrn_leva_tambem_a_grafia_do_saj():
    """A lista só tem a do PJe: sem a do SAJ, a classe em minúsculas perdia mais da metade das decisões, sem aviso."""
    _TJRN.registrar()

    _TJRN.fazer(classe="agravo de instrumento")
    _TJRN.fazer(classe="AGRAVO DE INSTRUMENTO")

    digitada, exata = (corpo_json_enviado(p)["jurisprudencia"]["id_classe_judicial"] for p in buscas_feitas())
    assert digitada == ["agravo de instrumento", "AGRAVO DE INSTRUMENTO", "Agravo de Instrumento"]
    assert exata == ["AGRAVO DE INSTRUMENTO"]


@responses.activate
def test_id_do_orgao_do_tjro_e_conferido():
    _TJRO.registrar()

    with pytest.raises(ValueError, match="id de orgao_julgador '999999' não está na lista do formulário"):
        _TJRO.fazer(orgao_julgador=999999)
    _TJRO.fazer(orgao_julgador=12)

    [pedido] = buscas_feitas()
    assert corpo_json_enviado(pedido)["fields"]["id_orgao_julgador"] == "12"


@responses.activate
def test_lista_vazia_levanta_em_vez_de_recusar_o_nome():
    """A página trocada (sem o ``select``) não vira "nome que não existe"."""
    responses.add(responses.GET, URL_DO_TJPI, body=load_sample("tjpi", "cjsg/documento_inexistente.html"))

    with pytest.raises(PaginaInesperadaError, match=r"a lista de opções de relator .* veio vazia"):
        _TJPI.fazer(relator="AGRIMAR RODRIGUES DE ARAUJO")


def test_lista_incompleta_com_grafias_repetidas_manda_todas():
    """O nome digitado pode ser a terceira grafia, válida, que a lista não traz: a ambiguidade não o recusa."""
    opcoes = opcoes_do_portal(["JOÃO SÁ", "JOAO SA"], rotulo="X", filtro="relator", onde="na lista", completa=False)

    assert conferir_nomes({"relator": "João Sá"}, lambda _: opcoes, varios=True).nomes == {
        "relator": ["João Sá", "JOÃO SÁ", "JOAO SA"]
    }
    assert conferir_nomes({"relator": "JOAO SA"}, lambda _: opcoes, varios=True).nomes == {"relator": ["JOAO SA"]}


def test_grafias_de_lista_sem_o_nome():
    assert Opcoes([Opcao("A", 1)], rotulo="X", filtro="f", onde="na lista").grafias("B") == []


@responses.activate
def test_relator_do_tjro_em_duas_grafias_leva_as_duas():
    """A lista tem ``ALVARO`` e ``ÁLVARO KALIX FERRO``: em minúsculas, o nome não passa por grafia exata de uma."""
    _TJRO.registrar()

    _TJRO.fazer(relator="álvaro kalix ferro")
    _TJRO.fazer(relator="ÁLVARO KALIX FERRO")

    as_duas, exata = (corpo_json_enviado(pedido)["fields"]["ds_nome.raw"] for pedido in buscas_feitas())
    assert sorted(as_duas) == ["ALVARO KALIX FERRO", "ÁLVARO KALIX FERRO"]
    assert exata == "ÁLVARO KALIX FERRO"


def test_pasta_antiga_do_tjro_continua_a_mesma_busca():
    """A identidade da ``retomada`` guarda ``classe`` e ``relator`` em maiúsculas, como nas pastas já gravadas."""
    inp = InputCJSGTJRO(pesquisa="x", classe="apelação  cível", relator="álvaro kalix ferro")

    busca = identidade_da_busca(inp, tribunal="TJRO", metodo="cjsg")["busca"]
    assert (busca["classe"], busca["relator"]) == ("APELAÇÃO CÍVEL", "ÁLVARO KALIX FERRO")


@responses.activate
def test_nome_do_tjro_com_minuscula_na_lista_vai_como_esta_nela():
    _TJRO.registrar()

    _TJRO.fazer(relator="pje - usuario de remessa")

    [pedido] = buscas_feitas()
    assert corpo_json_enviado(pedido)["fields"]["ds_nome.raw"] == "PJe - Usuário de Remessa"


@responses.activate
def test_so_digitos_em_filtro_sem_id_do_tjro_tambem_e_conferido():
    _TJRO.registrar()

    with pytest.raises(ValueError, match="relator '123' não está"):
        _TJRO.fazer(relator="123")
    with pytest.warns(UserWarning, match="classe '123' não está"):
        _TJRO.fazer(classe="123")


def test_instancia_do_tjro_com_espaco_levanta():
    with pytest.raises(ValueError, match="instancia é 1 ou 2"):
        InputCJSGTJRO(pesquisa="x", instancia=[" 2 "])


@pytest.mark.parametrize("digitado", ["CELSO LUIZ NAZARETH", "celso luiz nazareth"])
@responses.activate
def test_nome_do_stm_guardado_tambem_com_espaco_vai_sem_ele_e_avisa(digitado):
    _STM.registrar()

    with pytest.warns(UserWarning, match=r"também como \['CELSO LUIZ NAZARETH '\]"):
        _STM.fazer(relator_acordao=digitado)

    [pedido] = buscas_feitas()
    assert params_enviados(pedido)["fq_ministro_relator_acordao"] == "CELSO LUIZ NAZARETH"


@pytest.mark.filterwarnings("error:STM. o portal guarda:UserWarning")
@responses.activate
def test_nome_do_stm_com_o_espaco_da_lista_traz_os_documentos_dele():
    _STM.registrar()

    _STM.fazer(relator_acordao="CELSO LUIZ NAZARETH ")

    [pedido] = buscas_feitas()
    assert params_enviados(pedido)["fq_ministro_relator_acordao"] == "CELSO LUIZ NAZARETH "


@pytest.mark.parametrize(
    ("busca", "filtro", "campo"),
    [(_STM, "classe", "fq_classe"), (_STM_PROCESSOS, "classe", "fq_classe"), (_TJPI, "classe", "classe")],
    ids=["stm-cjsg", "stm-listar_processos", "tjpi-cjsg"],
)
@responses.activate
def test_filtro_so_com_espacos_e_busca_sem_filtro(busca, filtro, campo):
    busca.registrar()

    busca.fazer(**{"pesquisa": "0000002-80.2014.7.10.0010", filtro: "   "})

    [chamada] = responses.calls
    assert campo not in params_enviados(chamada.request)


@responses.activate
def test_lista_vazia_de_outro_filtro_nao_derruba_a_busca():
    pagina = load_sample("tjpi", "cjsg/opcoes.html").replace('name="orgao"', 'name="outro"')
    responses.add(responses.GET, URL_DO_TJPI, body=pagina, match=[query_param_matcher({"q": TERMO_DO_CATALOGO})])
    _TJPI.registrar()

    _TJPI.fazer(classe="apelacao civel")

    [pedido] = buscas_feitas()
    assert params_enviados(pedido)["classe"] == "APELAÇÃO CÍVEL"


_COM_PAUSA: list[tuple[Busca, dict[str, Any]]] = [
    *_UM_POR_TRIBUNAL,
    # Várias listas numa busca só; no TJPB, a das classes vem no pedido do token, que toda busca faz.
    (_TJBA, {"relatores": "VERA LUCIA FREIRE DE CARVALHO", "orgaos": 6, "classe": 198}),
    (_TJPE, {"relator": "Eurico Brandão de Barros Correia", "classe": "198", "assunto": "6226"}),
    (_TJRS, {"orgao_julgador": "Primeira Turma Recursal Cível", "tipo_processo": "Apelação Cível"}),
    (_TJPB, {"id_relator": "18"}),
]


@pytest.mark.parametrize(("busca", "filtros"), _COM_PAUSA, ids=[f"{_id(b)}-{len(f)}" for b, f in _COM_PAUSA])
@responses.activate
def test_a_lista_e_a_busca_respeitam_a_pausa(busca, filtros, pausas):
    """Entre dois pedidos, de lista ou de busca, passa o ``sleep_time``, como entre duas páginas."""
    busca.registrar()

    busca.fazer(jus.scraper(busca.tribunal, sleep_time=7), **filtros)

    assert len(responses.calls) > len(buscas_feitas()) == 1
    assert pausas == [7] * (len(responses.calls) - 1)


def test_todo_raspador_que_guarda_listas_tem_a_pausa_conferida():
    com_listas = {sigla for sigla in _SCRAPERS if hasattr(jus.scraper(sigla), "_catalogos")}

    # O TSE tem pausa própria na busca e precisa do Chrome falso: ``tests/tse/test_cjsg_contract.py``. No TJRJ, a lista
    # sai do formulário, que toda busca abre: ``tests/tjrj/test_cjsg_filters_contract.py``.
    assert com_listas == {busca.tribunal for busca, _ in _COM_PAUSA} | {"tse", "tjrj"}


@responses.activate
def test_varios_nomes_do_falcao_sao_conferidos_num_erro_so():
    _FALCAO.registrar()

    with pytest.raises(ValueError, match=r"classe \['Recurso Ordinário', 'XPTO'\] não estão.*pela sigla"):
        _FALCAO.fazer(classe=["rot", "Recurso Ordinário", "XPTO"])
    _FALCAO.fazer(classe="rot, ap")

    [pedido] = buscas_feitas()
    assert params_enviados(pedido)["classeProcesso"] == "ROT,AP"


@responses.activate
def test_nome_errado_entre_varios_do_falcao_avisa_mesmo_com_resultado():
    """O total não mostra a falta: as decisões que vêm são as dos outros nomes."""
    registrar_listas("falcao")
    responses.add(responses.GET, URL_DO_FALCAO, body=load_sample("falcao", "pesquisa/acordaos_normal.json"))
    existe = "ALEXANDRE TEIXEIRA DE FREITAS BASTOS CUNHA"

    with pytest.warns(UserWarning, match="relator 'ALEXANDRE TEIXEIRA' não está.*só tem os dos outros nomes"):
        jus.scraper("falcao", sleep_time=0).listar_decisoes_download(
            "x", paginas=1, tamanho_pagina=5, relator=[existe, "ALEXANDRE TEIXEIRA"]
        )

    [pedido] = buscas_feitas()
    assert params_enviados(pedido)["nomeRelator"] == f"{existe},ALEXANDRE TEIXEIRA"


@pytest.mark.parametrize(
    ("busca", "filtros"), [(_FALCAO, {"classe": "XPTO"}), (_COMUNICA, {"sigla_tribunal": "XPTO"})], ids=_id
)
@responses.activate
def test_nome_recusado_nao_deixa_pasta_de_retomada(busca, filtros, tmp_path):
    busca.registrar()

    with pytest.raises(ValueError, match="'XPTO' não está"):
        busca.fazer(**filtros, retomada=tmp_path / "pasta")

    assert not (tmp_path / "pasta").exists()


@responses.activate
def test_nome_recusado_do_falcao_nao_deixa_pasta(tmp_path):
    _FALCAO.registrar()

    with pytest.raises(ValueError, match="'XPTO' não está"):
        jus.scraper("falcao", sleep_time=0).listar_decisoes_download("x", diretorio=tmp_path / "saida", classe="XPTO")

    assert not (tmp_path / "saida").exists()


@pytest.mark.parametrize("busca_inteira", [False, True], ids=["pagina-1", "todas"])
@responses.activate
def test_zero_do_falcao_com_nome_fora_da_lista_avisa_uma_vez(busca_inteira, tmp_path):
    """Na coleta de todas as páginas, com a pasta de ``retomada``, o zero vem da busca dividida por data."""
    _FALCAO.registrar()
    argumentos = {"paginas": None, "retomada": tmp_path} if busca_inteira else {}

    with pytest.warns(UserWarning, match="a busca não trouxe nada, e prioridade 'Puérpera'") as avisos:
        _FALCAO.fazer(prioridade="Puérpera", **argumentos)

    assert sum("a busca não trouxe nada" in str(aviso.message) for aviso in avisos) == 1


@responses.activate
def test_cada_colecao_do_falcao_tem_a_sua_lista():
    """Em ``recursorevista`` as prioridades são 29, sem corte: a que não está na lista é recusada."""
    raspador = jus.scraper("falcao", sleep_time=0)
    _FALCAO.registrar()
    _FALCAO.fazer(raspador, prioridade="Idoso")

    with pytest.raises(ValueError, match="'Puérpera' não está na lista do site para recursorevista"):
        _FALCAO.fazer(raspador, colecao="recursorevista", prioridade="Puérpera")

    assert len(buscas_feitas()) == 1
    assert len(responses.calls) == 3
