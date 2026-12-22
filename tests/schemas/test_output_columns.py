"""Colunas que os parsers entregam sobre os samples reais (#12, #717).

:mod:`tests.schemas.test_canonical_types` e :mod:`tests.schemas.test_output_parity`
olham só os campos **declarados** nos ``Output*`` e o código-fonte do parser.
Como os ``Output*`` têm ``extra="allow"``, uma coluna que o parser entrega sem
declarar passa pelos dois: foi assim que ``relatora`` (``cjsg`` do eSAJ, #717)
e ``magistrado`` (``cjpg`` do eSAJ) escaparam, embora ``magistrado`` já
estivesse em :data:`DEPRECATED_SYNONYMS`. Os parsers que montam a chave a
partir do rótulo do HTML (eSAJ) ou repassam o JSON da API nem passam pela
conferência por substring de ``test_output_parity``.

Aqui, o parser público de cada endpoint de
:data:`tests.schemas._registro.OUTPUT_SCHEMAS` roda sobre os arquivos de
``tests/<sigla>/samples/<pasta>/``, e as colunas **efetivamente entregues**
passam por três conferências:

1. Nenhuma coluna tem nome de :data:`DEPRECATED_SYNONYMS` (todos os endpoints).
2. Toda coluna está declarada no ``Output*`` do endpoint, ou em
   :data:`AUXILIARES_NAO_DECLARADAS` com motivo. Coluna com ``_`` inicial
   (``_raw``, ``_version_``) fica de fora: o pydantic nao aceita campo assim, e
   ela so guarda o item bruto do backend. Os endpoints de
   :data:`SO_NOMES_DEPRECADOS`, que repassam o JSON do backend, ficam só com a
   conferência 1: lá ``extra="allow"`` é o contrato e declarar cada chave da API
   não traria garantia.
3. Todo campo obrigatório do ``Output*`` sai em algum sample (todos os
   endpoints). Nos de :data:`SO_NOMES_DEPRECADOS`, é a conferência do pivot:
   o ``Output`` do ``cpopg`` do eSAJ e do ``cposg`` do TJSP declarava
   ``id_cnj``, que nenhum dos dois entrega.

A conferência 2 pega o sinônimo que ainda não está na lista: um rótulo novo
do portal que vira coluna nova falha o teste até alguém declará-la ou
renomeá-la para o nome canônico.

Todo arquivo da pasta é lido, qualquer que seja a extensão, e sample novo entra
sozinho. Arquivo que não é página de resultado (formulário, captcha, script,
resposta de outro endpoint) ou que foi escrito à mão com rótulos inventados vai
em ``Leitura.ignorar`` com motivo; arquivo que o parser não lê e não está ali
reprova o teste.

Página de recusa, bloqueio ou erro do portal fica em ``Leitura.ignorar`` com
motivo que termina em :data:`PARSER_LEVANTA`, e
``test_pagina_de_erro_levanta_no_parser`` confere que o parser público levanta
sobre ela (ou, nos endpoints com uma linha por processo, a marca como falha da
linha, com aviso) em vez de devolver busca vazia. A que nunca chega ao parser
diz por quê ("não chega ao parser").

Sinônimo deprecado que ainda sai do parser fica em :data:`SINONIMOS_TOLERADOS`,
com o PR que o renomeia ou a decisão de API pendente; o teste de órfãos cobra
a remoção da entrada quando a coluna some dos samples.
"""
from __future__ import annotations

import fnmatch
import json
import re
import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.aggregators.comunica_cnj.client import _comunicacoes
from juscraper.aggregators.datajud.parse import parse_datajud_api_response
from juscraper.aggregators.falcao.parse import COLUNAS_GARANTIDAS, parse_documentos
from juscraper.aggregators.jusbr.parse import parse_process_details_response
from juscraper.aggregators.pdpj.parse import (
    build_documento_rows,
    build_movimento_rows,
    build_parte_rows,
    build_processo_row,
    parse_pesquisa_response,
)
from juscraper.core.failures import MOTIVOS_FALHA
from juscraper.core.parse_utils import tabela
from juscraper.courts.stf.parse import COLUNAS_BUSCA_VAZIA as COLUNAS_STF
from juscraper.courts.stf.parse import parse_contagem, parse_decisoes
from juscraper.courts.stm.modais import TIPOS_MODAL, ConsultaDeModal, PedidoDeModal, tabela_de_modais
from juscraper.courts.stm.movimentacoes_parse import ConsultaDeMovimentacoes
from juscraper.courts.stm.pautas_parse import ConsultaDePauta
from juscraper.courts.tjdft.parse import cjsg_tabela as tabela_tjdft
from juscraper.courts.tjmt.parse import cjsg_tabela as tabela_tjmt
from tests import _pje_api
from tests.schemas._registro import OUTPUT_SCHEMAS, lote_do_endpoint, raspadores, resolve
from tests.schemas.test_canonical_types import DEPRECATED_SYNONYMS
from tests.tjpr._helpers import add_ementa_completa

TESTS = Path(__file__).resolve().parent.parent
CNJ_FICTICIO = "0000000-00.0000.0.00.0000"


def _texto(arquivo: Path) -> str:
    """Samples em UTF-8 ou, como os portais que servem ISO-8859-1 os gravam, em latin-1."""
    bruto = arquivo.read_bytes()
    try:
        return bruto.decode("utf-8")
    except UnicodeDecodeError:
        return bruto.decode("iso-8859-1")


def _json(arquivo: Path) -> Any:
    return json.loads(_texto(arquivo))


def _caminho(arquivo: Path) -> tuple:
    """``(path,)``: o eSAJ e o ``cpopg``/``cposg`` do TJSP leem o arquivo baixado."""
    return (str(arquivo),)


def _paginas(arquivo: Path) -> tuple:
    """``([pagina],)``: HTML como texto, JSON decodificado."""
    if arquivo.suffix != ".json":
        return ([_texto(arquivo)],)
    return ([_json(arquivo)],)


def _json_solto(arquivo: Path) -> tuple:
    return (_json(arquivo),)


def _xhr_tjrj(arquivo: Path) -> tuple:
    """O download do TJRJ desembrulha o ``d`` do JSON do ASP.NET antes do parser."""
    return ([_json(arquivo)["d"]],)


def _detalhe_com_cnj(arquivo: Path) -> tuple:
    """``([html], [cnj])`` do ``cpopg_parse`` do PJe (TRF1, TRF5, TJPE) e do eproc (TRF6)."""
    return ([_texto(arquivo)], [CNJ_FICTICIO])


def _processo_pje_api(arquivo: Path) -> tuple:
    """``([bruto], [cnj])`` do ``cpopg_parse``/``cposg_parse`` da API do PJe (TRF1, TRF3).

    O bruto é o que o download junta para o cenário do ``<cenario>_dados.json``:
    a busca, o ``/dados`` e as páginas de cada recurso.
    """
    return ([_pje_api.bruto_do_cenario(arquivo.parent, arquivo.name.removesuffix("_dados.json"))], [CNJ_FICTICIO])


def _movimentacoes_stm(arquivo: Path) -> tuple:
    """A consulta de um processo, como o ``movimentacoes_download`` a entrega ao parse."""
    return ([ConsultaDeMovimentacoes("0" * 32, _texto(arquivo), None)],)


def _pagina_json(arquivo: Path) -> tuple:
    """A página JSON como a única do download; o XML de erro do eproc chega como texto."""
    return ([_json(arquivo) if arquivo.suffix == ".json" else _texto(arquivo)],)


def _pauta_stm(arquivo: Path) -> tuple:
    """A pauta de uma sessão, como o ``pautas_download`` a entrega ao parse."""
    pagina = _json(arquivo)
    return ([ConsultaDePauta("0" * 30, [pagina] if pagina["data"] else [], None)],)


def _busca_tjpe(arquivo: Path) -> tuple:
    """A página como o download do TJPE a monta: a lista de decisões do corpo, sob ``jurisprudencias``."""
    return ([{"jurisprudencias": _json(arquivo)["corpo"]}],)


def _registros_tjdft(arquivo: Path) -> tuple:
    """O download do TJDFT entrega a lista ``registros`` de cada página ao parser."""
    return (_json(arquivo)["registros"],)


def _resultado_tjmg(arquivo: Path) -> tuple:
    """Só a página de resultado; as de partes viram a coluna ``partes``, que fica ``None``."""
    return ([{"id_cnj": CNJ_FICTICIO, "resultado": _texto(arquivo)}],)


def _colecao_falcao(arquivo: Path) -> tuple:
    """O prefixo do nome do sample é a coleção consultada (``acordaos_normal.json``)."""
    return (_json(arquivo), arquivo.stem.split("_")[0])


def _resposta_comunica_cnj(arquivo: Path) -> tuple:
    return (_json(arquivo),)


def _comunicacoes_da_resposta(dados: Any) -> pd.DataFrame:
    """A tabela do ``listar_comunicacoes`` a partir de uma resposta decodificada."""
    return _comunicacoes([dados])


def _documentos_falcao(dados: dict[str, Any], colecao: str) -> pd.DataFrame:
    """As linhas como o ``listar_decisoes_parse`` as junta."""
    return tabela(parse_documentos(dados, colecao), COLUNAS_GARANTIDAS)


def _detalhes_jusbr(arquivo: Path) -> tuple:
    return (_json(arquivo), CNJ_FICTICIO)


def _linha_jusbr(dados: Any, cnj: str) -> list[dict]:
    return [parse_process_details_response(dados, cnj)]


def _linhas_pdpj(dados: list[dict[str, Any]], cnj: str) -> list[dict]:
    return [build_processo_row(detalhe, cnj) for detalhe in dados]


def _linhas_pesquisa_pdpj(resposta: dict[str, Any]) -> list[dict[str, Any]]:
    return parse_pesquisa_response(resposta)[0]


def _decisoes_stf(resposta: dict[str, Any]) -> pd.DataFrame:
    """As linhas como o ``listar_decisoes`` as junta."""
    return tabela(parse_decisoes([resposta]), COLUNAS_STF)


def _modal_stm(arquivo: Path) -> tuple:
    """O tipo do modal do STM sai do começo do nome do sample (``notas_vazio.html``); o corpo é o fragmento."""
    tipo = next(t for t in TIPOS_MODAL if arquivo.stem.startswith(t))
    return (PedidoDeModal("id_do_sample", tipo), _texto(arquivo))


def _tabela_modal_stm(pedido: PedidoDeModal, html: str) -> pd.DataFrame:
    """A linha que ``baixar_modais`` monta para o modal baixado."""
    return tabela_de_modais([pedido], [ConsultaDeModal(html, None)])


@responses.activate
def _cjsg_tjpr(paginas: list[str]) -> pd.DataFrame:
    """O ``cjsg_parse`` público do TJPR, com a ementa completa das linhas truncadas servida pelo sample."""
    add_ementa_completa()
    return jus.scraper("tjpr").cjsg_parse(paginas)


@dataclass(frozen=True)
class Leitura:
    """Como o parser de um endpoint lê um arquivo de sample.

    ``entrada(arquivo)`` monta os argumentos posicionais de ``parser``; sem
    ``parser``, vale o público ``<endpoint>_parse`` do raspador. O resultado é
    DataFrame, lista de dicts ou dict de DataFrames (o ``cpopg`` do TJSP).
    ``ignorar`` mapeia padrões ``fnmatch`` do nome do arquivo ao motivo de
    ficarem de fora.
    """

    entrada: Callable[[Path], tuple] = _paginas
    parser: Callable[..., Any] | None = None
    pasta: str | None = None
    ignorar: Mapping[str, str] = field(default_factory=dict)


#: Fim do motivo da página de recusa, bloqueio ou erro que o parser levanta
#: (docs/_dev/recusa-e-sessao.md > Recusa e bloqueio do portal).
PARSER_LEVANTA = "que o parser levanta de propósito"
_RECUSA_SEM_CRITERIO = f"recusa do portal à busca sem critério, {PARSER_LEVANTA}"

_ESAJ_CJSG = Leitura(_caminho)
_PAGINAS = Leitura()
_MOTIVO_PJE_PIVOT = "o Output cobre só o pivot (id_cnj); o detalhe do PJe vem descrito no docstring"
_PJE_CPOPG_BUSCA = {
    "form_initial.html": "formulário de busca, não chega ao parser",
    "search_*.html": "lista de busca, lida no download para achar o detalhe",
}
_PJE_ACESSO_NEGADO = {"detail_acesso_negado.html": f'página "Acesso negado!" no lugar do detalhe, {PARSER_LEVANTA}'}
_PJE_CPOPG = Leitura(
    _detalhe_com_cnj,
    ignorar={
        **_PJE_CPOPG_BUSCA,
        "movs_page_*.html": "página extra de movimentações, juntada ao detalhe no download",
    },
)

_PJE_API_BRUTO = {
    "*_busca.json": "busca do cenário, juntada ao bruto do <cenario>_dados.json",
    "*_page_*.json": "página de um recurso do cenário, juntada ao bruto do <cenario>_dados.json",
}


def _leitura_pje_api(ignorar: Mapping[str, str] | None = None) -> Leitura:
    """O ``cpopg``/``cposg`` da API do PJe, com os arquivos do bruto e ``ignorar`` de fora."""
    return Leitura(_processo_pje_api, ignorar={**_PJE_API_BRUTO, **(ignorar or {})})


LEITURAS: dict[tuple[str, str], Leitura] = {
    ("tjac", "cjsg"): _ESAJ_CJSG,
    ("tjal", "cjsg"): _ESAJ_CJSG,
    ("tjam", "cjsg"): _ESAJ_CJSG,
    ("tjce", "cjsg"): _ESAJ_CJSG,
    ("tjms", "cjsg"): _ESAJ_CJSG,
    ("tjsp", "cjsg"): _ESAJ_CJSG,
    ("tjsp", "cjpg"): Leitura(
        _caminho,
        ignorar={
            "results_normal_expected.json": "colunas esperadas escritas à mão, não é resposta do portal",
            "sem_campo.html": _RECUSA_SEM_CRITERIO,
        },
    ),
    ("tjms", "cjpg"): Leitura(
        _caminho,
        ignorar={
            "pasta_*.html": "pasta digital de um processo, lida por outro endpoint",
            "redirecionamentos.json": "links do documento de cada sentença, gravados pela captura",
            "sem_campo.html": _RECUSA_SEM_CRITERIO,
        },
    ),
    ("tjsp", "cpopg"): Leitura(
        _caminho,
        ignorar={
            "search*.html": "lista de busca, lida no download para achar o processo",
            "movimentacoes_pagina_*.html": "página extra de movimentações, juntada no download",
        },
    ),
    **dict.fromkeys(
        [("tjac", "cpopg"), ("tjal", "cpopg"), ("tjam", "cpopg")],
        Leitura(
            _caminho,
            ignorar={"search_sem_informacoes.html": "busca sem processo, lida no download (nao_encontrado)"},
        ),
    ),
    ("tjce", "cpopg"): Leitura(
        _caminho,
        ignorar={
            "search_sem_informacoes.html": "busca sem processo, lida no download (nao_encontrado)",
            "search_pede_senha.html": "lista de busca, lida no download para achar o processo",
            "show_pede_senha.html": "página que pede a senha, recusada no download (nao_encontrado)",
        },
    ),
    ("tjsp", "cposg"): Leitura(
        _caminho,
        ignorar={
            "search*.html": "lista de busca, lida no download para achar o processo",
            "open.html": "redirecionamento do eSAJ, lido no download",
            "movimentacoes_pagina_*.html": "página extra de movimentações, juntada no download",
        },
    ),
    ("tjba", "cjsg"): _PAGINAS,
    ("tjdft", "cjsg"): Leitura(_registros_tjdft, tabela_tjdft),
    ("tjes", "cjsg"): _PAGINAS,
    ("tjes", "cjpg"): _PAGINAS,
    ("tjmg", "cjsg"): Leitura(
        ignorar={
            "categorizada.html": f"busca categorizada, {PARSER_LEVANTA}",
            "erro_ora.html": f"erro do portal, {PARSER_LEVANTA}",
            "muitos_resultados.html": f"aviso de muitos resultados, {PARSER_LEVANTA}",
            "sem_palavras.html": f"formulário com a recusa do portal, {PARSER_LEVANTA}",
            "teto_recusada.html": f"aviso de muitos resultados (5.090, logo acima do teto), {PARSER_LEVANTA}",
            "form_acordao.html": "formulário de busca, não chega ao parser",
            "captcha.png": "imagem do captcha, resolvida no download",
            "dwr_validate.txt": "resposta DWR da validação do captcha, lida no download",
        },
    ),
    ("tjmg", "cposg"): Leitura(
        _resultado_tjmg,
        ignorar={
            "partes_*.html": "página de partes, lida junto com o resultado (coluna partes)",
            "captcha.png": "imagem do captcha, resolvida no download",
            "dwr_validate.txt": "resposta DWR 3 da validação do captcha, lida no download",
        },
    ),
    ("tjmt", "cjsg"): Leitura(parser=tabela_tjmt),
    ("tjpa", "cjsg"): _PAGINAS,
    ("tjpb", "cjsg"): _PAGINAS,
    ("tjpe", "cjsg"): Leitura(
        _busca_tjpe,
        ignorar=dict.fromkeys(
            ("relatores.json", "classes.json", "assuntos.json"),
            "lista de opções do formulário, lida no download para conferir o filtro",
        ),
    ),
    ("tjpi", "cjsg"): _PAGINAS,
    ("stm", "cjsg"): Leitura(
        ignorar={
            "waf_rejected.html": f"recusa do WAF, {PARSER_LEVANTA}",
            "README.md": "descrição dos samples",
        },
    ),
    ("stm", "baixar_modais"): Leitura(
        _modal_stm,
        _tabela_modal_stm,
        pasta="modais",
        ignorar={"README.md": "descrição dos samples"},
    ),
    ("stm", "listar_processos"): Leitura(pasta="processos", ignorar={"README.md": "descrição dos samples"}),
    ("stm", "movimentacoes"): Leitura(
        _movimentacoes_stm, pasta="movimentacoes", ignorar={"README.md": "descrição dos samples"}
    ),
    ("stm", "listar_sessoes"): Leitura(
        _pagina_json,
        pasta="sessoes",
        ignorar={"README.md": "descrição dos samples", "erro_data.xml": f"XML de erro do eproc, {PARSER_LEVANTA}"},
    ),
    ("stm", "pautas"): Leitura(_pauta_stm, pasta="pautas", ignorar={"README.md": "descrição dos samples"}),
    ("tjpr", "cjsg"): Leitura(
        parser=_cjsg_tjpr,
        ignorar={
            "home.html": "página inicial, não chega ao parser",
            "pagina_intranet.html": f"página da intranet no lugar dos resultados, {PARSER_LEVANTA}",
            "ementa_completa*.html": "texto completo de uma ementa, lido por get_ementa_completa",
        },
    ),
    ("tjrj", "cjsg"): Leitura(
        _xhr_tjrj,
        ignorar={
            "post_initial.html": "formulário ASP.NET, lido no download para montar o postback",
            "postback_*.html": "postback do formulário ASP.NET, lido no download",
        },
    ),
    ("tjrn", "cjsg"): _PAGINAS,
    ("tjro", "cjsg"): Leitura(
        ignorar={
            "bloqueio_robotizacao.html": (
                "página de bloqueio do WAF em HTML, que não chega ao parser: o download a levanta "
                "antes de decodificar o JSON, a única entrada do parser"
            ),
            "desafio_f5.html": (
                "desafio em JavaScript do F5 em HTML, que não chega ao parser: o download o levanta "
                "antes de decodificar o JSON, a única entrada do parser"
            ),
        },
    ),
    ("tjrr", "cjsg"): Leitura(
        ignorar={
            "step_01_consulta.html": "formulário de busca, não chega ao parser",
        },
    ),
    ("tjrs", "cjsg"): Leitura(
        ignorar={"erro_solr.json": f"erro do Solr, {PARSER_LEVANTA}"},
    ),
    ("tjsc", "cjsg"): _PAGINAS,
    ("tjto", "cjsg"): Leitura(ignorar={"ementa_*.json": "resposta do cjsg_ementa, outro endpoint"}),
    ("tjto", "cjpg"): _PAGINAS,
    ("trf5", "cpopg"): Leitura(_detalhe_com_cnj, ignorar={**_PJE_CPOPG.ignorar, **_PJE_ACESSO_NEGADO}),
    ("tjpe", "cpopg"): Leitura(
        _detalhe_com_cnj,
        ignorar={
            **_PJE_CPOPG_BUSCA,
            **_PJE_ACESSO_NEGADO,
            "waf_challenge.html": f"desafio do AWS WAF no lugar do detalhe, {PARSER_LEVANTA}",
        },
    ),
    ("trf6", "cpopg"): Leitura(
        _detalhe_com_cnj,
        ignorar={
            "form_initial.html": "formulário de busca, não chega ao parser",
            "form_desafio_f5.html": f"desafio do F5 no lugar da página, {PARSER_LEVANTA}",
            "search_bad_captcha.html": f"formulário com o captcha recusado, {PARSER_LEVANTA}",
            "search_no_results.html": "formulário de volta (CNJ não achado), lido no download",
        },
    ),
    ("trf3", "cjsg"): Leitura(
        ignorar={"index_*.html": "página inicial da pesquisa, não chega ao parser"},
    ),
    ("trf1", "cpopg"): _leitura_pje_api(
        {"*.html": "página do portal JSF antigo, que a consulta pela API não pede, não chega ao parser"},
    ),
    ("trf1", "cposg"): _leitura_pje_api(),
    ("trf3", "cpopg"): _leitura_pje_api(
        {"akamai_403.html": "bloqueio do Akamai lido pelos testes do cjsg, não chega ao parser"},
    ),
    ("trf3", "cposg"): _leitura_pje_api(),
    ("stf", "listar_decisoes"): Leitura(
        _json_solto, _decisoes_stf,
        ignorar={"recusa_limite_por_consulta.json": "corpo do HTTP 403 com que a API recusa a busca; levanta "
                                                    "BuscaRecusadaError no download e não chega ao parser"},
    ),
    ("stf", "contar_decisoes"): Leitura(_json_solto, parse_contagem),
    ("datajud", "listar_processos"): Leitura(
        _json_solto, parse_datajud_api_response,
        ignorar={"chave_invalidada_401.json": "corpo do HTTP 401 da chave que o CNJ invalidou; levanta "
                                              "HTTPError no download e não chega ao parser"},
    ),
    ("comunica_cnj", "listar_comunicacoes"): Leitura(_resposta_comunica_cnj, _comunicacoes_da_resposta),
    ("jusbr", "cpopg"): Leitura(
        _detalhes_jusbr,
        _linha_jusbr,
        ignorar={
            "list_*.json": "listagem, lida no download para achar o processo",
            "typical_single.json": "listagem, lida no download para achar o processo",
        },
    ),
    ("falcao", "listar_decisoes"): Leitura(
        _colecao_falcao, _documentos_falcao, pasta="pesquisa",
        ignorar={
            "erro_400_passageiro.json": "corpo do HTTP 400 passageiro do backend, que levanta (ou é repetido) "
                                        "no download e não chega ao parser",
            "erro_403_alem_de_200_documentos.json": "corpo do HTTP 403 com que o backend recusa a busca; levanta "
                                                    "BuscaRecusadaError no download e não chega ao parser",
        },
    ),
    ("pdpj", "cpopg"): Leitura(
        _detalhes_jusbr,
        _linhas_pdpj,
        ignorar={"processo_nao_encontrado.json": "lista vazia; a linha de 'Nao encontrado' sai do client"},
    ),
    ("pdpj", "pesquisa"): Leitura(_json_solto, _linhas_pesquisa_pdpj),
    ("pdpj", "documentos"): Leitura(
        _detalhes_jusbr,
        build_documento_rows,
        ignorar={"texto_normal.txt": "texto de um documento, conteúdo do download_documents"},
    ),
    ("pdpj", "movimentos"): Leitura(_detalhes_jusbr, build_movimento_rows),
    ("pdpj", "partes"): Leitura(_detalhes_jusbr, build_parte_rows),
}


#: Download em lote cujo método de um documento não sai de tirar o "s" da segunda palavra.
_SINGULAR_IRREGULAR = {"baixar_inteiros_teores": "baixar_inteiro_teor"}


def _lote(tribunal: str, origem: str, metodo: str) -> Leitura:
    """O download em lote ``metodo`` sobre as linhas que o ``origem`` (cjsg, cjpg) lê dos samples dele.

    Só o download de cada documento (``metodo`` com o substantivo no singular:
    ``baixar_acordaos_por_processo`` vira ``baixar_acordao_por_processo``) é
    trocado por um caminho fixo: as colunas saem do método público, com a tabela de entrada,
    o caminho e ``motivo_falha``. Página que o ``origem`` lê sem linhas
    (busca vazia, formulário) chega ao lote como tabela ``(0, 0)`` e sai só com essas duas colunas.
    """
    leitura = LEITURAS[(tribunal, origem)]

    def baixar(*entrada: Any) -> pd.DataFrame:
        raspador = jus.scraper(tribunal)
        tabela = pd.DataFrame((leitura.parser or getattr(raspador, f"{origem}_parse"))(*entrada))
        verbo, plural, *resto = metodo.split("_")
        singular = _SINGULAR_IRREGULAR.get(metodo, "_".join([verbo, plural.removesuffix("s"), *resto]))
        setattr(raspador, singular, lambda *_args, **_kwargs: "documento.pdf")
        lote: pd.DataFrame = getattr(raspador, metodo)(tabela)
        return lote

    return Leitura(leitura.entrada, baixar, pasta=origem, ignorar=leitura.ignorar)


# Download em lote cuja tabela de entrada sai de um endpoint lido aqui (cjsg,
# cjpg); o de lista de códigos (TSE) fica em SEM_LEITURA.
LEITURAS |= {
    (sigla, endpoint): _lote(sigla, lote.origem, endpoint)
    for sigla, endpoint in OUTPUT_SCHEMAS
    if (lote := lote_do_endpoint(raspadores()[sigla], endpoint)) and (sigla, lote.origem) in LEITURAS
}

# Endpoints sem sample que o parser leia sozinho. Motivo obrigatório.
SEM_LEITURA: dict[tuple[str, str], str] = {
    ("jusbr", "download_documents"): "devolve texto/binário de documento, sem samples de DataFrame",
    ("pdpj", "download_documents"): "devolve texto/binário de documento, sem samples de DataFrame",
    ("pdpj", "existe"): "a linha sai do client com o booleano da resposta, sem parser; colunas fixas em pdpj/client.py",
    ("tse", "baixar_inteiros_teores"): (
        "a tabela sai da lista de códigos, sem sample de DataFrame; colunas fixas em tse/client.py, "
        "conferidas por test_output_parity e por tests/tse/test_inteiro_teor_contract.py"
    ),
    ("datajud", "contar_processos"): (
        "a linha da contagem sai do client a partir de hits.total, sem parser; colunas fixas "
        "em datajud/client.py, conferidas por test_output_parity"
    ),
}

# Sem a conferência 2 (toda coluna declarada). Motivo obrigatório.
SO_NOMES_DEPRECADOS: dict[tuple[str, str], str] = {
    ("tjdft", "cjsg"): "repassa cada registro do JSON da API com 4 chaves renomeadas; extra='allow' é o contrato",
    ("stf", "listar_decisoes"): "repassa o _source da API com 6 chaves renomeadas; extra='allow' é o contrato",
    ("datajud", "listar_processos"): "repassa o _source do Elasticsearch; extra='allow' é o contrato",
    ("comunica_cnj", "listar_comunicacoes"): "repassa os itens do JSON da API; extra='allow' é o contrato",
    ("jusbr", "cpopg"): "repassa os detalhes do PDPJ-CNJ; extra='allow' é o contrato",
    ("falcao", "listar_decisoes"): "garante as colunas canônicas e repassa os campos brutos de cada coleção",
    **dict.fromkeys(
        [("tjsp", "cpopg"), ("tjac", "cpopg"), ("tjal", "cpopg"), ("tjam", "cpopg"), ("tjce", "cpopg")],
        "devolve 8 tabelas; o Output cobre só o pivot (id_processo, em basicos)",
    ),
    ("tjsp", "cposg"): "devolve as tabelas do processo em colunas aninhadas; o Output cobre só o pivot (processo)",
    ("trf5", "cpopg"): _MOTIVO_PJE_PIVOT,
    ("tjpe", "cpopg"): _MOTIVO_PJE_PIVOT,
    ("trf6", "cpopg"): "o Output cobre só o pivot (id_cnj); o detalhe do eproc vem descrito no Returns: do cpopg",
}

# Colunas entregues e deliberadamente fora do Output, por endpoint. Motivo obrigatório.
_CODIGOS_TJES = "código interno do backend do TJES, ao lado do nome já declarado"
_CODIGOS_TJRS = "código interno do Solr do TJRS, ao lado do nome já declarado (docstring do Output)"
_COLUNAS_CODIGO_TJES = (
    "cd_assunto_principal", "cd_classe_judicial", "id_assunto_principal", "id_bin",
    "id_cargo_julgador", "id_classe_judicial", "id_jurisdicao", "id_localizacao",
)
_COLUNAS_CODIGO_TJRS = (
    "cod_assunto_cnj", "cod_classe_cnj", "cod_ementa", "cod_org_julg", "cod_recurso",
    "cod_redator", "cod_relator", "cod_tipo_documento", "cod_tribunal",
)
AUXILIARES_NAO_DECLARADAS: dict[tuple[str, str], dict[str, str]] = {
    ("tjes", "cjsg"): dict.fromkeys(_COLUNAS_CODIGO_TJES, _CODIGOS_TJES),
    ("tjes", "cjpg"): dict.fromkeys((*_COLUNAS_CODIGO_TJES, "id_comarca"), _CODIGOS_TJES),
    ("tjrs", "cjsg"): dict.fromkeys(_COLUNAS_CODIGO_TJRS, _CODIGOS_TJRS),
}

# Sinônimo deprecado ainda entregue: o PR que o renomeia ou o motivo de a
# exceção ser permanente. Remover a entrada junto com a correção;
# ``test_excecoes_ainda_sao_necessarias`` cobra isso.
_LISTA_DE_ASSUNTOS = "lista de assuntos do processo, não o assunto único em texto; plural deliberado"
SINONIMOS_TOLERADOS: dict[tuple[str, str, str], str] = {
    # Exceção permanente: ``assuntos`` aqui é a lista de assuntos do processo
    # (código, descrição, principal), não o filtro de busca que o #232 passou
    # ao singular nem o ``assunto`` em texto das outras saídas.
    ("trf6", "cpopg", "assuntos"): _LISTA_DE_ASSUNTOS,
    ("datajud", "listar_processos", "assuntos"): _LISTA_DE_ASSUNTOS,
    ("falcao", "listar_decisoes", "assuntos"): _LISTA_DE_ASSUNTOS,
}


def _pasta(tribunal: str, endpoint: str, leitura: Leitura) -> Path:
    return TESTS / tribunal / "samples" / (leitura.pasta or endpoint)


def _arquivos(tribunal: str, endpoint: str, leitura: Leitura) -> list[Path]:
    return sorted(
        arquivo for arquivo in _pasta(tribunal, endpoint, leitura).iterdir()
        if arquivo.is_file()
        and not arquivo.name.startswith(".")
        and not any(fnmatch.fnmatch(arquivo.name, padrao) for padrao in leitura.ignorar)
    )


def _colunas(resultado: Any) -> set[str]:
    if isinstance(resultado, pd.DataFrame):
        return set(resultado.columns)
    if isinstance(resultado, dict):
        return set().union(*(_colunas(parte) for parte in resultado.values()))
    if isinstance(resultado, list):
        return set().union(*(set(linha) for linha in resultado))
    raise TypeError(f"parser devolveu {type(resultado).__name__}, sem colunas")


def _parser(tribunal: str, endpoint: str, leitura: Leitura) -> Callable[..., Any]:
    """O parser da leitura ou, sem ele, o ``<endpoint>_parse`` público do raspador."""
    return leitura.parser or getattr(jus.scraper(tribunal), f"{endpoint}_parse")


@cache
def resultados_lidos(tribunal: str, endpoint: str) -> dict[str, Any]:
    """Arquivo de sample -> o que o parser do endpoint devolve para ele.

    Também lido por ``tests/test_contrato_colunas_busca_vazia.py``.
    """
    leitura = LEITURAS[(tribunal, endpoint)]
    parser = _parser(tribunal, endpoint, leitura)
    resultados = {}
    for arquivo in _arquivos(tribunal, endpoint, leitura):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                resultado = parser(*leitura.entrada(arquivo))
            except Exception as erro:  # noqa: BLE001 - a mensagem pede ignorar com motivo ou corrigir a leitura
                pytest.fail(
                    f"{tribunal}.{endpoint}: o parser não leu {arquivo.relative_to(TESTS)} "
                    f"({type(erro).__name__}: {erro}). Se o arquivo não é página de resultado "
                    "ou foi escrito à mão, ponha-o em Leitura.ignorar com o motivo."
                )
        resultados[arquivo.name] = resultado
    return resultados


@cache
def colunas_entregues(tribunal: str, endpoint: str) -> dict[str, frozenset[str]]:
    """Coluna -> arquivos de sample em que ela aparece."""
    onde: dict[str, set[str]] = {}
    for nome, resultado in resultados_lidos(tribunal, endpoint).items():
        for coluna in _colunas(resultado):
            onde.setdefault(coluna, set()).add(nome)
    return {coluna: frozenset(arquivos) for coluna, arquivos in onde.items()}


CASOS = [pytest.param(tribunal, endpoint, id=f"{tribunal}.{endpoint}") for tribunal, endpoint in LEITURAS]


def _onde(entregues: Mapping[str, frozenset[str]], coluna: str) -> str:
    return ", ".join(sorted(entregues[coluna])[:3])


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_samples_entregam_colunas(tribunal, endpoint):
    """Algum sample lido produz colunas; senão a conferência não confere nada."""
    assert colunas_entregues(tribunal, endpoint), (
        f"{tribunal}.{endpoint}: nenhum sample lido produziu colunas."
    )


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_colunas_entregues_sem_nome_deprecado(tribunal, endpoint):
    entregues = colunas_entregues(tribunal, endpoint)
    proibidas = [
        f"{coluna} (use {DEPRECATED_SYNONYMS[coluna]}; em {_onde(entregues, coluna)})"
        for coluna in sorted(entregues)
        if coluna in DEPRECATED_SYNONYMS and (tribunal, endpoint, coluna) not in SINONIMOS_TOLERADOS
    ]
    assert not proibidas, (
        f"{tribunal}.{endpoint} entrega coluna com nome deprecado:\n * "
        + "\n * ".join(proibidas)
        + "\nRenomeie no parser (breaking change, com entrada no CHANGELOG). "
        "docs/_dev/schemas.md > Colunas entregues."
    )


def _nao_declaradas(tribunal: str, endpoint: str) -> list[str]:
    """Colunas entregues fora do Output, de AUXILIARES_NAO_DECLARADAS e de SINONIMOS_TOLERADOS.

    Coluna com ``_`` inicial nao conta: o pydantic nao aceita campo assim.
    """
    declaradas = set(resolve(*OUTPUT_SCHEMAS[(tribunal, endpoint)]).model_fields)
    auxiliares = AUXILIARES_NAO_DECLARADAS.get((tribunal, endpoint), {})
    return [
        coluna
        for coluna in sorted(colunas_entregues(tribunal, endpoint))
        if not coluna.startswith("_")
        and coluna not in declaradas
        and coluna not in auxiliares
        and (tribunal, endpoint, coluna) not in SINONIMOS_TOLERADOS
    ]


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_colunas_entregues_estao_declaradas(tribunal, endpoint):
    if (tribunal, endpoint) in SO_NOMES_DEPRECADOS:
        pytest.skip(SO_NOMES_DEPRECADOS[(tribunal, endpoint)])
    class_name = OUTPUT_SCHEMAS[(tribunal, endpoint)][1]
    entregues = colunas_entregues(tribunal, endpoint)
    fora = [
        f"{coluna} (em {_onde(entregues, coluna)})" for coluna in _nao_declaradas(tribunal, endpoint)
    ]
    assert not fora, (
        f"{tribunal}.{endpoint} entrega colunas que {class_name} não declara:\n * "
        + "\n * ".join(fora)
        + "\nSe o nome é canônico, declare o campo no Output; se é sinônimo de um "
        "nome canônico, renomeie no parser; se é auxiliar do backend, registre em "
        "AUXILIARES_NAO_DECLARADAS com o motivo. docs/_dev/schemas.md > "
        "Colunas entregues."
    )


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_campos_obrigatorios_do_output_sao_entregues(tribunal, endpoint):
    """Conferência 3: o campo obrigatório do Output sai em algum sample, também nos de SO_NOMES_DEPRECADOS."""
    output = resolve(*OUTPUT_SCHEMAS[(tribunal, endpoint)])
    entregues = colunas_entregues(tribunal, endpoint)
    faltam = [nome for nome, campo in output.model_fields.items() if campo.is_required() and nome not in entregues]
    assert not faltam, (
        f"{tribunal}.{endpoint}: {output.__name__} declara {faltam}, que nenhum sample entrega. "
        "Declare a coluna com o nome que o parser entrega ou, se o nome do Output é o certo, "
        "renomeie no parser (breaking change, com entrada no CHANGELOG). docs/_dev/schemas.md > "
        "Colunas entregues."
    )


def test_registro_cobre_todos_os_outputs():
    """Todo endpoint com Output tem leitura de samples ou motivo para não ter."""
    lidos, sem = set(LEITURAS), set(SEM_LEITURA)
    assert not lidos & sem, f"Endpoint com leitura e em SEM_LEITURA: {sorted(lidos & sem)}"
    assert lidos | sem == set(OUTPUT_SCHEMAS), (
        f"Sem leitura nem motivo: {sorted(set(OUTPUT_SCHEMAS) - lidos - sem)}; "
        f"fora de EXPECTED_*_OUTPUT_SCHEMAS: {sorted((lidos | sem) - set(OUTPUT_SCHEMAS))}"
    )


def test_excecoes_ainda_sao_necessarias():
    """Exceção que já não faz diferença nos samples é órfã: remover.

    Vale para coluna auxiliar ou sinônimo que sumiu dos samples, endpoint de
    :data:`SO_NOMES_DEPRECADOS` que já declara toda coluna entregue e padrão de
    ``Leitura.ignorar`` que não casa com nenhum arquivo da pasta.
    """
    orfas = [
        f"SO_NOMES_DEPRECADOS: {chave}" for chave in SO_NOMES_DEPRECADOS if chave not in LEITURAS
    ]
    orfas += [
        f"SO_NOMES_DEPRECADOS: {tribunal}.{endpoint} (toda coluna entregue já está declarada)"
        for tribunal, endpoint in SO_NOMES_DEPRECADOS
        if (tribunal, endpoint) in LEITURAS and not _nao_declaradas(tribunal, endpoint)
    ]
    for (tribunal, endpoint), leitura in LEITURAS.items():
        nomes = [arquivo.name for arquivo in _pasta(tribunal, endpoint, leitura).iterdir()]
        orfas += [
            f"Leitura.ignorar: {tribunal}.{endpoint} {padrao!r} (nenhum arquivo da pasta)"
            for padrao in leitura.ignorar
            if not fnmatch.filter(nomes, padrao)
        ]
    for (tribunal, endpoint), colunas in AUXILIARES_NAO_DECLARADAS.items():
        entregues = colunas_entregues(tribunal, endpoint)
        orfas += [
            f"AUXILIARES_NAO_DECLARADAS: {tribunal}.{endpoint}.{coluna}"
            for coluna in colunas if coluna not in entregues
        ]
    for tribunal, endpoint, coluna in SINONIMOS_TOLERADOS:
        if coluna not in colunas_entregues(tribunal, endpoint):
            orfas.append(f"SINONIMOS_TOLERADOS: {tribunal}.{endpoint}.{coluna}")
    assert not orfas, (
        "Exceções que já não fazem diferença nos samples (a correção provavelmente entrou; "
        "remover a entrada):\n * " + "\n * ".join(orfas)
    )


# Erro que a página de erro provoca no código ou na leitura, e não a recusa deliberada do parser.
_ERROS_DE_PROGRAMACAO = (
    AttributeError, IndexError, KeyError, NameError, TypeError, json.JSONDecodeError, OSError, UnicodeDecodeError,
)
_MOTIVOS_NA_LINHA = tuple(motivo.split("<", 1)[0] for motivo in MOTIVOS_FALHA)

PAGINAS_DE_ERRO = [
    pytest.param(tribunal, endpoint, padrao, id=f"{tribunal}.{endpoint}:{padrao}")
    for (tribunal, endpoint), leitura in LEITURAS.items()
    for padrao, motivo in leitura.ignorar.items()
    if motivo.endswith(PARSER_LEVANTA)
]


def _falha_alto(parser: Callable[..., Any], entrada: tuple) -> str | None:
    """``None`` se ``parser`` levanta de propósito ou marca a linha como falha, com aviso; senão, o que fez."""
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        try:
            resultado = parser(*entrada)
        except _ERROS_DE_PROGRAMACAO as erro:
            return f"levantou {type(erro).__name__} ({erro}), erro do código e não a recusa da página"
        except Exception:  # noqa: BLE001 - qualquer erro deliberado serve
            return None
    if any(motivo in str(aviso.message) for aviso in avisos for motivo in _MOTIVOS_NA_LINHA):
        return None  # endpoint com uma linha por processo: a falha fica na linha, com aviso
    return f"devolveu {type(resultado).__name__} sem erro nem aviso de falha"


@pytest.mark.parametrize(("tribunal", "endpoint", "padrao"), PAGINAS_DE_ERRO)
def test_pagina_de_erro_levanta_no_parser(tribunal, endpoint, padrao):
    """A página de recusa, bloqueio ou erro não vira busca vazia no parser público.

    O download do raspador já a reconhece; o parser, chamado sozinho sobre o
    que se salvou, tem de levantar também (docs/_dev/recusa-e-sessao.md > Recusa e bloqueio
    do portal).
    """
    leitura = LEITURAS[(tribunal, endpoint)]
    parser = _parser(tribunal, endpoint, leitura)
    arquivos = sorted(_pasta(tribunal, endpoint, leitura).glob(padrao))
    assert arquivos, f"{tribunal}.{endpoint}: {padrao!r} não casa com nenhum sample"
    falhas = [
        f"{arquivo.name}: {problema}"
        for arquivo in arquivos
        if (problema := _falha_alto(parser, leitura.entrada(arquivo)))
    ]
    assert not falhas, (
        f"{tribunal}.{endpoint}: o parser não levanta sobre a página de erro:\n * " + "\n * ".join(falhas)
        + "\nReconheça a página no parser com a marca que o download usa e levante o mesmo erro."
    )


def test_motivo_de_pagina_de_erro_diz_quem_levanta():
    """Página de erro em ``Leitura.ignorar`` ou o parser levanta, ou não chega a ele.

    "que o download levanta" sozinho é o motivo que deixava o parser ler a
    recusa como busca vazia; "levanta/recusa de propósito" sem o texto exato
    de :data:`PARSER_LEVANTA` escaparia de ``test_pagina_de_erro_levanta_no_parser``.
    """
    errados = [
        f"{tribunal}.{endpoint} {padrao!r}: {motivo!r}"
        for (tribunal, endpoint), leitura in LEITURAS.items()
        for padrao, motivo in leitura.ignorar.items()
        if re.search(r"\b(levanta|recusa)\b", motivo)
        and not (motivo.endswith(PARSER_LEVANTA) or "não chega ao parser" in motivo)
    ]
    assert not errados, (
        "Motivo de página de erro fora da regra; use PARSER_LEVANTA (e faça o parser levantar) "
        "ou diga por que a página não chega ao parser:\n * " + "\n * ".join(errados)
    )
