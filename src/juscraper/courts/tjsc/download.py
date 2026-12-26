"""Baixa a pesquisa de jurisprudência do TJSC, no eproc."""
from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import pairwise

from juscraper.core.http import RequestFn
from juscraper.utils.pagination import (
    Contagem,
    Retomada,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    extract_count_with_cascade,
)

from ...utils.pagination.laco import OpcoesDoLaco
from ...utils.pagination.repasse import Repasse
from .parse import cjsg_parse_manager
from .schemas import TIPOS_DOCUMENTO, InputCJSGTJSC

# Host novo; o antigo, eproc1g.tjsc.jus.br/eproc, redireciona para cá (#495).
CONTROLADOR_URL = "https://eprocwebcon.tjsc.jus.br/consulta1g/externo_controlador.php"
SEARCH_URL = f"{CONTROLADOR_URL}?acao=jurisprudencia@jurisprudencia/listar_resultados"
AJAX_URL = f"{CONTROLADOR_URL}?acao=jurisprudencia@jurisprudencia/ajax_paginar_resultado"
# O maior ``selTamanhoPagina`` do formulário (10, 25, 50 ou 100). Medido em 26/12/2026: 100 documentos do inteiro teor
# vieram em 3,4 s, com 5,5 MB. O campo ``numResultadosPorPagina``, que ia no lugar deste, o portal ignora.
RESULTS_PER_PAGE = 100
# Passadas extras da busca inteira. A única ordem é a da data, "mais recentes" ou "mais antigos", e as decisões do mesmo
# dia empatam: em 25/12/2026, "dano moral" julgado em 11/03/2025 (171 documentos, 10 por página) trouxe 51 distintos nas
# 60 primeiras linhas; com 100 por página, em 26/12/2026, os 171. Como no TJBA e no TSE, duas passadas seguidas sem
# documento novo encerram o repasse antes do máximo.
REPASSADAS = 4
#: Perfil HTTP da busca, declarado em ``TJSCScraper.perfis_http``.
PERFIL_CJSG = "cjsg"
#: ``buscar_em`` -> valor de ``rdoCampo`` no formulário do portal.
RDO_CAMPO = {"ementa": "E", "inteiro_teor": "I"}


def build_cjsg_form_body(inp: InputCJSGTJSC, page: int = 1) -> dict:
    """Monta o corpo do formulário da busca; o filtro ausente vai vazio, e ``tipo_documento`` não vai.

    Args:
        inp: Entrada validada, com as datas já em ``DD/MM/AAAA``. A data de
            julgamento vai nos campos ``dtDecisao*``.
        page: Página pedida (``hdnPaginaAtual``), 1-based.
    """
    corpo: dict[str, str | list[str]] = {
        "txtPesquisa": inp.pesquisa,
        "rdoCampo": RDO_CAMPO[inp.buscar_em],
        "txtProcesso": inp.processo or "",
        "dtDecisaoInicio": inp.data_julgamento_inicio or "",
        "dtDecisaoFim": inp.data_julgamento_fim or "",
        "dtPublicacaoInicio": inp.data_publicacao_inicio or "",
        "dtPublicacaoFim": inp.data_publicacao_fim or "",
        "hdnPaginaAtual": str(page),
        "selTamanhoPagina": str(RESULTS_PER_PAGE),
    }
    if inp.tipo_documento:
        corpo["selTipoDocumento[]"] = [TIPOS_DOCUMENTO[tipo] for tipo in inp.tipo_documento]
    return corpo


def cjsg_url_for_page(page: int) -> str:
    """O endereço da busca para a página (1-based): a 1 abre a busca, as seguintes vão pelo AJAX."""
    return AJAX_URL if page > 1 else SEARCH_URL


# A contagem do ``h2`` acima dos resultados, lida no HTML bruto: o rótulo
# "N documentos encontrados" inteiro é o que a regex exige.
_CONTAGEM_RE = re.compile(r"(\d+)\s*documentos?\s*encontrados?", re.IGNORECASE)


# Cada documento é um ``div.resultadoItem`` (o seletor do parser) com
# ``id="resultado<id do documento>"``, em qualquer ordem de atributos. O que vier
# sem o id conta como documento, com a chave ``None``, que o repasse nunca tira.
_DOCUMENTO = re.compile(r'<div\b(?=[^>]*\bclass="[^"]*\bresultadoItem\b)(?=[^>]*\bid="resultado(\d+)")?')


@dataclass
class _Pagina:
    """O HTML de uma página, partido no começo de cada documento, para o repasse tirar os que já vieram.

    Attributes:
        topo: Do começo da página ao primeiro documento, com a contagem da busca.
        documentos: O HTML de cada documento, na ordem; o último leva também o fim da página.
    """

    topo: str
    documentos: list[str]

    @classmethod
    def ler(cls, html: str) -> _Pagina:
        inicios = [achado.start() for achado in _DOCUMENTO.finditer(html)]
        documentos = [html[inicio:fim] for inicio, fim in pairwise([*inicios, len(html)])]
        return cls(html[: inicios[0]] if inicios else html, documentos)

    def html(self) -> str:
        """A página de novo num texto só, com os documentos que ficaram."""
        return "".join([self.topo, *self.documentos])


def _documentos(pagina: _Pagina) -> tuple[int, list[str | None]] | None:
    """Documentos da página e os ids deles, na ordem; ``None`` quando ela não traz "N documentos encontrados".

    Toda página de resultados traz a contagem, inclusive a busca vazia ("0
    documentos encontrados"); sem ela, a resposta é de outro tipo. A regex
    roda no HTML bruto, como em :func:`_contagem`: a página passa de 5 MB,
    e parseá-la só para conferir custaria mais que a requisição.
    """
    if _CONTAGEM_RE.search(pagina.topo) is None:
        return None
    ids = [achado[1] for documento in pagina.documentos if (achado := _DOCUMENTO.match(documento))]
    return len(ids), ids


def _contagem(html: str) -> Contagem:
    """Totais de documentos e de páginas pela contagem "N documentos encontrados".

    A regex roda no HTML bruto, sem parsear a página: a primeira ocorrência é
    a do ``h2`` acima dos resultados. A busca vazia traz "0 documentos
    encontrados" e dá 1 página; sem a contagem (markup novo, página de erro),
    :func:`resolve_total_pages` levanta.
    """
    n_documentos = extract_count_with_cascade(html, regex_patterns=(_CONTAGEM_RE,), fallback_html=True)
    return contagem_pelos_resultados(n_documentos, resultados_por_pagina=RESULTS_PER_PAGE, tribunal="TJSC")


def cjsg_download_manager(
    inp: InputCJSGTJSC,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Baixa as páginas pedidas, uma string HTML por página.

    Na busca inteira (``paginas=None``), tira os documentos que já vieram noutra
    página e, se os distintos não somam o total, pede as páginas de novo, até
    :data:`REPASSADAS` vezes; as das passadas extras vêm depois das primeiras, só
    com os documentos que faltavam. Com ``paginas``, cada página vem como o
    portal a serve.

    Args:
        inp: Entrada validada da busca, com as páginas pedidas.
        request_fn: Função HTTP com retentativa e ``raise_for_status``.
        sleep_time: Pausa, em segundos, entre páginas.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.

    Raises:
        PaginaInesperadaError: Página sem "N documentos encontrados", ou, dentro
            do total, vazia ou repetida.
    """
    def _get_page(pagina_1based: int) -> _Pagina:
        data = build_cjsg_form_body(inp, page=pagina_1based)
        url = cjsg_url_for_page(pagina_1based)
        # Seguir um redirecionamento transformaria o POST em GET sem o
        # formulário: a busca voltaria sem termo nem filtros, sem erro (#495).
        resp = request_fn(
            "POST", url, data=data, allow_redirects=False, perfil=PERFIL_CJSG,
        )
        if 300 <= resp.status_code < 400:
            raise RuntimeError(
                f"TJSC: busca redirecionada (HTTP {resp.status_code}) para "
                f"{resp.headers.get('Location')!r}; o portal mudou de endereço."
            )
        # O portal declara ISO-8859-1 em todas as páginas. O palpite de
        # ``apparent_encoding`` dava windows-1250 nas da paginação AJAX e
        # trocava "ã" por "ă" ("Apelaçăo").
        resp.encoding = "ISO-8859-1"
        return _Pagina.ler(resp.text)

    # Toda página traz o total no cabeçalho, inclusive as da paginação AJAX.
    paginas = baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        _get_page,
        lambda pagina: _contagem(pagina.topo),
        OpcoesDoLaco[_Pagina](
            tribunal="TJSC",
            ler_parcial=lambda baixadas: cjsg_parse_manager([pagina.html() for pagina in baixadas]),
            sleep_time=sleep_time,
            itens_da_pagina=_documentos,
            itens="documentos",
            retomada=retomada,
            repasse=Repasse(REPASSADAS, lambda pagina: pagina.documentos),
        ),
    )
    # Cada página sai da lista ao ser juntada: as duas cópias de todas dobrariam a memória da coleta.
    paginas.reverse()
    return [paginas.pop().html() for _ in range(len(paginas))]
