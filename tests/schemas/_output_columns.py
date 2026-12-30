"""O registro das leituras de samples (``LEITURAS``): o parser de cada endpoint sobre os samples dele.

Lido por ``test_output_columns.py`` e pelos contratos de saída da raiz de ``tests/``.
"""

from __future__ import annotations

import fnmatch
import json
import shutil
import tempfile
import warnings
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from numbers import Number
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.aggregators.cnj.atos_parse import ler_ato, tabela_de_atos, tabela_dos_detalhes
from juscraper.aggregators.cnj.justica_em_numeros import ler_base, ler_indicadores
from juscraper.aggregators.cnj.schemas import InputListarJusticaEmNumerosCNJ
from juscraper.aggregators.comunica_cnj.parse import tabela_de_comunicacoes
from juscraper.aggregators.datajud.parse import parse_datajud_api_response
from juscraper.aggregators.falcao.download import ler_contagem
from juscraper.aggregators.falcao.parse import parse_documentos, tabela_de_documentos
from juscraper.aggregators.jusbr.parse import parse_process_details_response
from juscraper.aggregators.pdpj.parse import (
    build_documento_rows,
    build_movimento_rows,
    build_parte_rows,
    build_processo_row,
    parse_pesquisa_response,
)
from juscraper.common.cnj import clean_cnj
from juscraper.core.tabelas import tabela
from juscraper.courts.stf.audiencias import parse_audiencias, tabela_de_audiencias
from juscraper.courts.stf.estatisticas import COLUNAS_ESTATISTICAS, parse_estatisticas
from juscraper.courts.stf.informativos import parse_informativos
from juscraper.courts.stf.noticias import tabela_de_noticias
from juscraper.courts.stf.parse import com_decisoes_da_linha, parse_decisoes, parse_facetas, tabela_de_decisoes
from juscraper.courts.stf.pecas import COLUNAS_PECAS, parse_pecas
from juscraper.courts.stf.processos import ler_processo, parse_cabecalho, tabelas_dos_processos
from juscraper.courts.stm.modais import TIPOS_MODAL, ConsultaDeModal, PedidoDeModal, tabela_de_modais
from juscraper.courts.stm.movimentacoes_parse import ConsultaDeMovimentacoes
from juscraper.courts.stm.pautas_parse import ConsultaDePauta
from juscraper.courts.tjdft.parse import cjsg_tabela as tabela_tjdft
from juscraper.courts.tjmt.parse import cjsg_tabela as tabela_tjmt
from juscraper.courts.tjsc.diario import tabela_do_diario
from tests import _pje_api
from tests._saidas_guardadas import saida_guardada
from tests.schemas._registro import OUTPUT_SCHEMAS, lote_do_endpoint, raspadores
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


def _registros_tse(arquivo: Path) -> tuple:
    """O download do TSE entrega ao parser a lista ``content`` das respostas da API."""
    return (_json(arquivo)["content"],)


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
    return tabela_de_comunicacoes([dados])


def _documentos_falcao(dados: dict[str, Any], colecao: str) -> pd.DataFrame:
    """As linhas como o ``listar_decisoes_parse`` as junta."""
    return tabela_de_documentos(parse_documentos(dados, colecao))


def _detalhes_jusbr(arquivo: Path) -> tuple:
    """O CNJ como o ``cpopg`` o consulta, só com os dígitos: o parser põe a máscara em ``processo``."""
    return (_json(arquivo), clean_cnj(CNJ_FICTICIO))


def _detalhes_pdpj(arquivo: Path) -> tuple:
    """O CNJ como o ``PdpjScraper`` o passa ao parser, já com a máscara que sai em ``processo``."""
    return (_json(arquivo), CNJ_FICTICIO)


def _linha_jusbr(dados: Any, cnj: str) -> list[dict]:
    return [parse_process_details_response(dados, cnj)]


def _linhas_pdpj(dados: list[dict[str, Any]], cnj: str) -> list[dict]:
    return [build_processo_row(detalhe, cnj) for detalhe in dados]


def _linhas_pesquisa_pdpj(resposta: dict[str, Any]) -> list[dict[str, Any]]:
    return parse_pesquisa_response(resposta)[0]


def _decisoes_stf(resposta: dict[str, Any]) -> pd.DataFrame:
    """As linhas como o ``listar_decisoes`` as junta."""
    return com_decisoes_da_linha(tabela_de_decisoes(parse_decisoes([resposta])))


def _pagina_stf(arquivo: Path) -> tuple:
    """A página do processo e o nome dela, do fim do nome do sample (``adi_4_partes.html``)."""
    return (_texto(arquivo), arquivo.stem.rpartition("_")[2])


def _processo_stf(html: str, nome: str) -> dict[str, pd.DataFrame]:
    """As tabelas do ``consultar_processos`` com só essa página; a aba vai com um cabeçalho qualquer."""
    if nome == "cabecalho":
        return tabelas_dos_processos([ler_processo(parse_cabecalho(html, "1480210"), {})], [])
    cabecalho = {"processo": "ADI 4", "incidente": "1480210"}
    return tabelas_dos_processos([ler_processo(cabecalho, {nome: html})], [nome])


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
    return jus.scraper("tjpr", sleep_time=0).cjsg_parse(paginas)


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
#: (o ``*_parse`` público levanta sobre a página de recusa o mesmo erro que o download).
PARSER_LEVANTA = "que o parser levanta de propósito"

_RECUSA_SEM_CRITERIO = f"recusa do portal à busca sem critério, {PARSER_LEVANTA}"


def _cposg_esaj(arquivo: str) -> pd.DataFrame:
    """``cposg_parse`` do eSAJ, o mesmo nos seis tribunais, numa pasta só com o sample.

    Ele lê a pasta do download, e com um arquivo sai vazio.
    """
    with tempfile.TemporaryDirectory() as pasta:
        shutil.copy(arquivo, pasta)
        tabela: pd.DataFrame = jus.scraper("tjsp").cposg_parse(pasta)
        return tabela


_CPOSG_SEM_PROCESSO = {
    "search.html": "lista de busca, lida no download para achar os processos",
    "search_sem_informacoes.html": "busca sem processo, lida no download (nao_encontrado)",
}
_CPOSG_MOVIMENTACOES = {"movimentacoes_*.html": "página extra de movimentações, juntada no download"}


def _cposg_de_acordao(cenario: str) -> Leitura:
    """As páginas de 2º grau que o download do acórdão já gravou, das quais ``show_*.html`` são os processos."""
    return Leitura(
        _caminho,
        parser=_cposg_esaj,
        pasta=f"acordao/{cenario}",
        ignorar={
            "search.html": _CPOSG_SEM_PROCESSO["search.html"],
            "pasta_*.html": "pasta digital do acórdão, lida pelo baixar_acordaos_por_processo",
            "verificar_acesso_*.html": "acesso a um documento, lido pelo baixar_acordaos_por_processo",
        },
    )


_ESAJ_CJSG = Leitura(_caminho)

_LISTA_DE_OPCOES = "lista de opções do portal, lida no download para conferir o filtro"
_OPCOES = {"opcoes*": _LISTA_DE_OPCOES}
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


_PAGINA_DA_BASE = {"pagina.html": "a página que liga o ZIP, lida antes dele"}

LEITURAS: dict[tuple[str, str], Leitura] = {
    ("tjac", "cjsg"): _ESAJ_CJSG,
    ("tjal", "cjsg"): _ESAJ_CJSG,
    ("tjam", "cjsg"): _ESAJ_CJSG,
    ("tjce", "cjsg"): _ESAJ_CJSG,
    ("tjms", "cjsg"): _ESAJ_CJSG,
    ("tjsp", "cjsg"): _ESAJ_CJSG,
    ("tjsp", "cjpg"): Leitura(_caminho, ignorar={"sem_campo.html": _RECUSA_SEM_CRITERIO}),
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
    ("tjms", "cpopg"): Leitura(
        _caminho,
        ignorar={
            "search_sem_informacoes.html": "busca sem processo, lida no download (nao_encontrado)",
            "search_recusada.html": "formulário da busca cujo token o reCAPTCHA recusou, refeita no download",
        },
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
        parser=_cposg_esaj,
        ignorar={
            "show.html": f"mensagem de erro do eSAJ na busca, que não é processo, {PARSER_LEVANTA}",
            "search*.html": "lista de busca, lida no download para achar o processo",
            "open.html": "redirecionamento do eSAJ, lido no download",
            "movimentacoes_pagina_*.html": "página extra de movimentações, juntada no download",
        },
    ),
    ("tjac", "cposg"): _cposg_de_acordao("monocratica_e_acordao"),
    ("tjam", "cposg"): _cposg_de_acordao("modal_incidentes"),
    ("tjal", "cposg"): Leitura(_caminho, parser=_cposg_esaj, ignorar=_CPOSG_SEM_PROCESSO | _CPOSG_MOVIMENTACOES),
    ("tjce", "cposg"): Leitura(_caminho, parser=_cposg_esaj, ignorar=_CPOSG_SEM_PROCESSO),
    ("tjms", "cposg"): Leitura(
        _caminho,
        parser=_cposg_esaj,
        # Aqui a busca abre o processo.
        ignorar={
            "search_sem_informacoes.html": _CPOSG_SEM_PROCESSO["search_sem_informacoes.html"], **_CPOSG_MOVIMENTACOES,
        },
    ),
    ("tjba", "cjsg"): Leitura(
        ignorar={
            "documento_*.html": "inteiro teor de uma decisão, que o baixar_acordaos grava como veio",
            **dict.fromkeys(("relatores.json", "orgaos.json", "classes.json"), _LISTA_DE_OPCOES),
        }
    ),
    ("tjdft", "cjsg"): Leitura(_registros_tjdft, tabela_tjdft),
    ("tse", "cjsg"): Leitura(
        _registros_tse,
        ignorar={
            "falha_antirrobo.json": "resposta da verificação antirrobô recusada; o download repete com outro token "
            "ou levanta e ela não chega ao parser",
            "limite_paginacao.json": "resposta além das 10.000 decisões; o download não pede página depois do teto",
        },
    ),
    ("tjes", "cjsg"): Leitura(ignorar=_OPCOES),
    ("tjes", "cjpg"): Leitura(ignorar=_OPCOES),
    ("tjgo", "cjsg"): Leitura(
        ignorar={
            "recusada.html": "a recusa do token, que o download repete com outro token e não chega ao parser",
            "consulta_jurisprudencia.js": "script do formulário do portal, não chega ao parser",
        },
    ),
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
            "espelho_acordao.html": "página de um acórdão, com o botão que leva ao PDF de baixar_acordaos",
            "acordao_nao_encontrado.html": "resposta de baixar_acordaos à chave que o portal não conhece",
            "form_turmas_recursais.html": "formulário de busca, não chega ao parser",
        },
    ),
    ("tjmg", "cjpg"): Leitura(ignorar={"dwr_varas.txt": "resposta DWR com os órgãos de uma comarca, lida no download"}),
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
    ("tjpb", "cjsg"): Leitura(ignorar={"lista_*.json": _LISTA_DE_OPCOES}),
    ("tjpe", "cjsg"): Leitura(
        _busca_tjpe,
        ignorar=dict.fromkeys(
            ("relatores.json", "classes.json", "assuntos.json"),
            _LISTA_DE_OPCOES,
        ),
    ),
    ("tjpi", "cjsg"): Leitura(ignorar=_OPCOES),
    ("stm", "cjsg"): Leitura(
        ignorar=_OPCOES | {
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
    ("stm", "listar_processos"): Leitura(
        pasta="processos", ignorar=_OPCOES | {"README.md": "descrição dos samples"}
    ),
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
            "ementas_das_selecionadas.html": "ementas completas de várias decisões, lidas por completar_pagina",
            "selecionadas_do_inteiro_teor.html": "ementas e textos de várias decisões, lidos por completar_pagina",
            "inteiro_teor_completo.html": "texto das decisões selecionadas, lido por ler_textos",
            "decisao_*.html": "página de uma decisão, de onde baixar_acordaos lê o link do arquivo",
        },
    ),
    ("tjrj", "cjsg"): Leitura(
        _xhr_tjrj,
        ignorar={
            "post_initial.html": "formulário ASP.NET, lido no download para montar o postback",
            "postback_*.html": "postback do formulário ASP.NET, lido no download",
        },
    ),
    ("tjrn", "cjsg"): Leitura(ignorar=_OPCOES),
    ("tjro", "cjsg"): Leitura(
        ignorar=_OPCOES | {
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
        ignorar={"erro_solr.json": f"erro do Solr, {PARSER_LEVANTA}", "lista_*.json": _LISTA_DE_OPCOES},
    ),
    ("tjsc", "cjsg"): _PAGINAS,
    ("tjsc", "listar_diario"): Leitura(_pagina_json, tabela_do_diario),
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
    **{
        (sigla, "cjsg"): Leitura(
            ignorar={
                "listas.json": _LISTA_DE_OPCOES,
                "documento_*.html": "inteiro teor, do baixar_acordaos",
            },
        )
        for sigla in ("trf2", "trf4")
    },
    ("trf4", "cjpg"): _PAGINAS,
    ("trf3", "cjsg"): Leitura(
        ignorar={
            "index_*.html": "página inicial da pesquisa, não chega ao parser",
            "acordao_*.html": "lista de acórdãos ou documento do baixar_acordaos, não chega ao parser",
        },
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
        _json_solto,
        _decisoes_stf,
        ignorar={
            "recusa_limite_por_consulta.json": "corpo do HTTP 403 com que a API recusa a busca; levanta "
            "BuscaRecusadaError no download e não chega ao parser"
        },
    ),
    ("stf", "listar_facetas"): Leitura(_json_solto, parse_facetas),
    ("stf", "listar_estatisticas"): Leitura(
        lambda arquivo: (arquivo.read_bytes(), arquivo.stem),
        lambda conteudo, serie: tabela(parse_estatisticas(conteudo, serie), COLUNAS_ESTATISTICAS),
    ),
    ("stf", "listar_informativos"): Leitura(lambda arquivo: (arquivo.read_bytes(),), parse_informativos),
    ("stf", "listar_noticias"): Leitura(
        _json_solto, lambda lista: tabela_de_noticias([{"noticias": lista}]),
    ),
    ("stf", "listar_pecas"): Leitura(
        lambda arquivo: (_texto(arquivo), "2224694"),
        lambda html, incidente: tabela(parse_pecas(html, incidente), COLUNAS_PECAS),
        ignorar={
            "nao_localizado.html": f"incidente que não existe, {PARSER_LEVANTA}",
            "busca_nao_encontrado.html": "busca do portal por classe e número, lida antes do visualizador",
        },
    ),
    ("stf", "listar_audiencias"): Leitura(
        lambda arquivo: (_texto(arquivo),), lambda html: tabela_de_audiencias(parse_audiencias(html))
    ),
    ("stf", "consultar_processos"): Leitura(
        _pagina_stf,
        _processo_stf,
        ignorar={"inexistente_cabecalho.html": f"incidente que não existe, {PARSER_LEVANTA}"},
    ),
    ("datajud", "listar_processos"): Leitura(
        _json_solto,
        parse_datajud_api_response,
        ignorar={
            "chave_invalidada_401.json": "corpo do HTTP 401 da chave que o CNJ invalidou; levanta "
            "HTTPError no download e não chega ao parser"
        },
    ),
    ("cnj", "listar_justica_em_numeros"): Leitura(
        lambda arquivo: (arquivo,),
        lambda arquivo: ler_base(arquivo, InputListarJusticaEmNumerosCNJ(totais=True)),
        ignorar=_PAGINA_DA_BASE,
    ),
    ("cnj", "listar_indicadores"): Leitura(
        lambda arquivo: (arquivo,), ler_indicadores, pasta="listar_justica_em_numeros", ignorar=_PAGINA_DA_BASE,
    ),
    ("cnj", "listar_atos"): Leitura(parser=tabela_de_atos),
    ("cnj", "detalhar_atos"): Leitura(
        lambda arquivo: (_texto(arquivo), arquivo.stem),
        lambda pagina, id_ato: tabela_dos_detalhes([ler_ato(pagina, id_ato)]),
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
    ("falcao", "contar_por_tribunal"): Leitura(_colecao_falcao, ler_contagem),
    ("falcao", "listar_decisoes"): Leitura(
        _colecao_falcao,
        _documentos_falcao,
        pasta="pesquisa",
        ignorar={
            "erro_400_passageiro.json": "corpo do HTTP 400 passageiro do backend, que levanta (ou é repetido) "
            "no download e não chega ao parser",
            "erro_403_alem_de_200_documentos.json": "corpo do HTTP 403 com que o backend recusa a busca; levanta "
            "BuscaRecusadaError no download e não chega ao parser",
        },
    ),
    ("pdpj", "cpopg"): Leitura(
        _detalhes_pdpj,
        _linhas_pdpj,
        ignorar={"processo_nao_encontrado.json": "lista vazia; a linha de 'Nao encontrado' sai do client"},
    ),
    ("pdpj", "pesquisa"): Leitura(_json_solto, _linhas_pesquisa_pdpj),
    ("pdpj", "documentos"): Leitura(
        _detalhes_pdpj,
        build_documento_rows,
        ignorar={"texto_normal.txt": "texto de um documento, conteúdo do download_documents"},
    ),
    ("pdpj", "movimentos"): Leitura(_detalhes_pdpj, build_movimento_rows),
    ("pdpj", "partes"): Leitura(_detalhes_pdpj, build_parte_rows),
}


#: O download de um documento em cada raspador, interno: a API pública só tem o lote.
_DOWNLOADS_DE_UM = ("_baixar_acordao", "_baixar_acordao_eproc", "_baixar_acordao_por_processo",
                    "_baixar_inteiro_teor", "_baixar_peca", "_baixar_sentenca", "_baixar_documento_audiencia")


def _lote(tribunal: str, origem: str, metodo: str) -> Leitura:
    """O download em lote ``metodo`` sobre as linhas que o ``origem`` (cjsg, cjpg) lê dos samples dele.

    Só o download de cada documento (:data:`_DOWNLOADS_DE_UM`) é
    trocado por um caminho fixo: as colunas saem do método público, com a tabela de entrada,
    o caminho e ``motivo_falha``. Página que o ``origem`` lê sem linhas
    (busca vazia, formulário) chega ao lote como tabela ``(0, 0)`` e sai só com essas duas colunas.
    """
    leitura = LEITURAS[(tribunal, origem)]

    def baixar(*entrada: Any) -> pd.DataFrame:
        raspador = jus.scraper(tribunal)
        tabela = pd.DataFrame(_parser(tribunal, origem, leitura)(*entrada))
        for nome in _DOWNLOADS_DE_UM:
            setattr(raspador, nome, lambda *_args, **_kwargs: "documento.pdf")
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

_SEM_ACORDAO = "decisão com o texto já na busca: a linha sai com sem_acordao e um aviso"
_TJMG_ACORDAOS = LEITURAS[("tjmg", "baixar_acordaos")]
LEITURAS[("tjmg", "baixar_acordaos")] = replace(
    _TJMG_ACORDAOS,
    ignorar={
        **_TJMG_ACORDAOS.ignorar, "monocraticas.html": _SEM_ACORDAO, "vice_presidencia.html": _SEM_ACORDAO,
    },
)

# Sem a conferência 2 (toda coluna declarada). Motivo obrigatório.
SO_NOMES_DEPRECADOS: dict[tuple[str, str], str] = {
    ("tjdft", "cjsg"): "repassa cada registro do JSON da API com 5 chaves renomeadas; extra='allow' é o contrato",
    ("tse", "cjsg"): "repassa cada registro do JSON da API com 7 chaves renomeadas; extra='allow' é o contrato",
    ("stf", "listar_decisoes"): "repassa o _source da API com 6 chaves renomeadas; extra='allow' é o contrato",
    ("stf", "baixar_acordaos"): "repassa a tabela do listar_decisoes, com o _source da API; extra='allow' é o contrato",
    ("datajud", "listar_processos"): "repassa o _source do Elasticsearch; extra='allow' é o contrato",
    ("comunica_cnj", "listar_comunicacoes"): "repassa os itens do JSON da API; extra='allow' é o contrato",
    ("cnj", "listar_justica_em_numeros"): "uma coluna por indicador da base, mais de 1.300; extra='allow' é o contrato",
    ("jusbr", "cpopg"): "repassa os detalhes do PDPJ-CNJ; extra='allow' é o contrato",
    ("falcao", "listar_decisoes"): "garante as colunas canônicas e repassa os campos brutos de cada coleção",
    **dict.fromkeys(
        [(sigla, "cpopg") for sigla in ("tjsp", "tjac", "tjal", "tjam", "tjce", "tjms")],
        "devolve 8 tabelas; o Output cobre só o pivot (processo, em basicos)",
    ),
    **dict.fromkeys(
        [(sigla, "cposg") for sigla in ("tjsp", "tjac", "tjal", "tjam", "tjce", "tjms")],
        "devolve as tabelas do processo em colunas aninhadas; o Output cobre só o pivot (processo)",
    ),
    ("trf5", "cpopg"): _MOTIVO_PJE_PIVOT,
    ("tjpe", "cpopg"): _MOTIVO_PJE_PIVOT,
    ("stf", "consultar_processos"): "devolve uma tabela por aba; o Output cobre só a de processos",
    ("trf6", "cpopg"): "o Output cobre só o pivot (id_cnj); o detalhe do eproc vem descrito no Returns: do cpopg",
}


def _pasta(tribunal: str, endpoint: str, leitura: Leitura) -> Path:
    return TESTS / tribunal / "samples" / (leitura.pasta or endpoint)


def _arquivos(tribunal: str, endpoint: str, leitura: Leitura) -> list[Path]:
    return sorted(
        arquivo
        for arquivo in _pasta(tribunal, endpoint, leitura).iterdir()
        if arquivo.is_file()
        and not arquivo.name.startswith(".")
        and not any(fnmatch.fnmatch(arquivo.name, padrao) for padrao in leitura.ignorar)
    )


def _parser(tribunal: str, endpoint: str, leitura: Leitura) -> Callable[..., Any]:
    """O parser da leitura ou, sem ele, o ``<endpoint>_parse`` público do raspador."""
    return leitura.parser or getattr(jus.scraper(tribunal), f"{endpoint}_parse")


#: Troca o texto da entrada do parser, a tupla de argumentos que a leitura monta do sample.
Troca = Callable[[tuple], tuple]


def resultados_lidos(tribunal: str, endpoint: str, *, trocar: Troca | None = None) -> dict[str, Any]:
    """Arquivo de sample -> o que o parser do endpoint devolve para ele, com a entrada por ``trocar``, se houver.

    Sem ``trocar``, a saída é lida uma vez por sessão do pytest (:func:`~tests._saidas_guardadas.saida_guardada`), e
    cada chamada recebe a própria cópia.
    """
    arquivos = _arquivos(tribunal, endpoint, LEITURAS[(tribunal, endpoint)])

    def ler() -> dict[str, Any]:
        return {arquivo.name: resultado_lido(tribunal, endpoint, arquivo, trocar=trocar) for arquivo in arquivos}

    return ler() if trocar else saida_guardada(f"{tribunal}.{endpoint}", ler)


def resultado_lido(tribunal: str, endpoint: str, arquivo: Path | str, *, trocar: Troca | None = None) -> Any:
    """O que o parser do endpoint devolve para um sample, pelo caminho ou pelo nome do arquivo na pasta."""
    leitura = LEITURAS[(tribunal, endpoint)]
    arquivo = _pasta(tribunal, endpoint, leitura) / arquivo
    with warnings.catch_warnings():
        # Avisos que os samples dão de propósito: o do lote com falha guardada (cpopg do TJPE e do TRF5 e os
        # downloads em lote das linhas do eproc, sem link) e o da página do eSAJ sem as movimentações (cpopg do
        # TJSP). Outro aviso vira erro (filterwarnings) e reprova a leitura.
        warnings.filterwarnings("ignore", r".*\(s\) (de \w+ )?falharam", UserWarning)
        warnings.filterwarnings("ignore", r".*não traz as movimentações", UserWarning)
        try:
            entrada = leitura.entrada(arquivo)
            return _parser(tribunal, endpoint, leitura)(*(trocar(entrada) if trocar else entrada))
        except Exception as erro:  # noqa: BLE001 - a mensagem pede ignorar com motivo ou corrigir a leitura
            pytest.fail(
                f"{tribunal}.{endpoint}: o parser não leu {arquivo.relative_to(TESTS)} "
                f"({type(erro).__name__}: {erro}). Se o arquivo não é página de resultado "
                "ou foi escrito à mão, ponha-o em Leitura.ignorar com o motivo."
            )


def celulas(resultado: Any, caminho: str = "") -> Iterator[tuple[str, Any]]:
    """``(coluna, valor)`` de cada célula de um resultado de :func:`resultados_lidos`, também nas tabelas aninhadas.

    O caminho junta a tabela, a coluna e a chave: ``movimentacoes.data`` no dict de tabelas, ``movimentacoes[].data``
    na lista de dicionários de uma célula. A lista de linhas do parser conta como tabela.
    """
    if not caminho and isinstance(resultado, list):
        resultado = pd.DataFrame(resultado)
    if isinstance(resultado, pd.DataFrame):
        for nome in resultado.columns:
            coluna = f"{caminho}.{nome}".lstrip(".")
            for valor in resultado[nome].tolist():
                yield from celulas(valor, coluna)
    elif isinstance(resultado, dict):
        for chave, valor in resultado.items():
            yield from celulas(valor, f"{caminho}.{chave}".lstrip("."))
    elif isinstance(resultado, (list, tuple)):
        for item in resultado:
            yield from celulas(item, f"{caminho}[]")
    else:
        yield caminho, resultado


def tabelas_do_resultado(resultado: Any) -> dict[str, pd.DataFrame]:
    """As tabelas de um resultado de :func:`resultados_lidos`, pelo nome.

    O DataFrame e a lista de linhas do parser dão uma tabela, de nome ``""``; o dict de tabelas (o ``cpopg`` do eSAJ),
    as tabelas dele, pela chave.
    """
    if isinstance(resultado, list):
        resultado = pd.DataFrame(resultado)
    if isinstance(resultado, pd.DataFrame):
        return {"": resultado}
    if isinstance(resultado, dict):
        return {nome: tabela for nome, tabela in resultado.items() if isinstance(tabela, pd.DataFrame)}
    return {}


def tipo_da_celula(valor: Any) -> str | None:
    """O tipo do valor de uma célula, ``None`` na vazia (``None``, ``NaN``, ``NaT``, ``pd.NA``).

    Número inteiro e decimal contam juntos: o ``NaN`` da célula vazia faz a coluna de ``int`` virar ``float``.
    """
    if pd.api.types.is_scalar(valor) and pd.isna(valor):
        return None
    if isinstance(valor, bool):
        return "bool"
    if isinstance(valor, Number):
        return "número"
    return type(valor).__name__


CASOS = [pytest.param(tribunal, endpoint, id=f"{tribunal}.{endpoint}") for tribunal, endpoint in LEITURAS]
