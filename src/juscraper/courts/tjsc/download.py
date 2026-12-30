"""Baixa a pesquisa de jurisprudência do TJSC, no eproc."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from juscraper.common.contagem_previa import tamanho_da_pagina
from juscraper.common.datas import data_usuario_iso, to_br_date
from juscraper.core.http import RequestFn
from juscraper.utils.divisao import BuscaComTeto, OpcoesDaColeta, baixar_com_teto
from juscraper.utils.pagination import Retomada, extract_count_with_cascade

from .parse import cjsg_parse_manager
from .schemas import TIPOS_DOCUMENTO, InputCJSGTJSC

# Host novo; o antigo, eproc1g.tjsc.jus.br/eproc, redireciona para cá (#495).
CONTROLADOR_URL = "https://eprocwebcon.tjsc.jus.br/consulta1g/externo_controlador.php"
SEARCH_URL = f"{CONTROLADOR_URL}?acao=jurisprudencia@jurisprudencia/listar_resultados"
AJAX_URL = f"{CONTROLADOR_URL}?acao=jurisprudencia@jurisprudencia/ajax_paginar_resultado"
# O maior ``selTamanhoPagina`` do formulário (10, 25, 50 ou 100). Medido em 26/12/2026: 100 documentos do inteiro teor
# vieram em 3,4 s, com 5,5 MB. O campo ``numResultadosPorPagina``, que ia no lugar deste, o portal ignora.
RESULTS_PER_PAGE = 100
# Acima disto, a busca inteira se divide por data de julgamento, para o repasse pedir de novo só a janela com falta: o
# portal não corta a busca (a página 2.343 de "dano moral" veio, em 26/12/2026). Simulação de 26/12/2026, com as
# decisões por ano desse termo e troca de ordem em 30% das viradas de página dentro de um dia (2 das 7 medidas entre 10
# e 21/03/2025): as 234 mil saem com 11.700 pedidos sem dividir, 4.700 com janelas de até 500, 4.700 com 300 e 5.600
# com 1.000. Entre 500 e 1.000 decisões espalhadas por décadas, dividir custa uns 4 pedidos a mais, ou de 8 a 13 se
# todas são dos últimos anos e a busca não tem data inicial; em duas semanas ou um mês, com data, poupa de 4 a 15.
LIMITE_DA_JANELA = 500
# Início das janelas. As decisões de antes (uma dúzia por década, mais as gravadas em 01/01/1900) e as sem data de
# julgamento, que nenhum filtro de data alcança (95 das 234.289 de "dano moral"; 340.772 das 3.966.815 de "direito" no
# inteiro teor), estão nas últimas páginas da busca, e saem de lá.
PISO_DATA_JULGAMENTO = date(1990, 1, 1)
# Passadas extras de cada janela. A única ordem é a da data, "mais recentes" ou "mais antigos", e as decisões do mesmo
# dia empatam: em 25/12/2026, "dano moral" julgado em 11/03/2025 (171 documentos, 10 por página) trouxe 51 distintos nas
# 60 primeiras linhas; com 100 por página, em 26/12/2026, os 171. Como no TJBA e no TSE, duas passadas seguidas sem
# documento novo encerram o repasse antes do máximo.
REPASSADAS = 4
#: Perfil HTTP da busca, declarado em ``TJSCScraper.perfis_http``.
PERFIL_CJSG = "cjsg"
#: ``buscar_em`` -> valor de ``rdoCampo`` no formulário do portal.
RDO_CAMPO = {"ementa": "E", "inteiro_teor": "I"}


def build_cjsg_form_body(inp: InputCJSGTJSC, page: int = 1) -> dict:
    """Monta o corpo do formulário da busca; o filtro ausente vai vazio, e a lista de tipos não vai.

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
        "selTamanhoPagina": str(tamanho_da_pagina(RESULTS_PER_PAGE, menor=10)),
    }
    if inp.tipos:
        corpo["selTipoDocumento[]"] = [TIPOS_DOCUMENTO[tipo] for tipo in inp.tipos]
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


def _documentos(pagina: _Pagina) -> list[str] | None:
    """Os documentos da página; ``None`` quando ela não traz "N documentos encontrados".

    Toda página de resultados traz a contagem, inclusive a busca vazia ("0
    documentos encontrados"); sem ela, a resposta é de outro tipo.
    """
    return None if _total(pagina) is None else pagina.documentos


def _id_do_documento(documento: str) -> str | None:
    """O id do documento, pelo começo do HTML dele (:data:`_DOCUMENTO`)."""
    achado = _DOCUMENTO.match(documento)
    return achado and achado[1]


def _total(pagina: _Pagina) -> int | None:
    """O total de documentos da busca, pela contagem "N documentos encontrados"; ``None`` sem ela.

    Toda página a traz no ``h2`` acima dos resultados, inclusive as da
    paginação AJAX. A regex roda no HTML bruto, sem parsear a página, que
    passa de 5 MB.
    """
    return extract_count_with_cascade(pagina.topo, regex_patterns=(_CONTAGEM_RE,), fallback_html=True)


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
    completá-lo ou até :data:`REPASSADAS` vezes; as das passadas extras vêm depois
    das primeiras, só com os documentos que faltavam. Acima de
    :data:`LIMITE_DA_JANELA` documentos, isso vale para cada janela de data de
    julgamento, da mais recente à mais antiga, e, no fim, para as últimas páginas
    da busca, com os que nenhuma janela alcança. Com ``paginas``, cada página vem
    como o portal a serve.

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
    def _buscar(inicio: str | None, fim: str | None, pagina_1based: int) -> _Pagina:
        janela = inp.model_copy(
            update={"data_julgamento_inicio": to_br_date(inicio), "data_julgamento_fim": to_br_date(fim)}
        )
        data = build_cjsg_form_body(janela, page=pagina_1based)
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

    busca: BuscaComTeto[_Pagina] = BuscaComTeto(
        tribunal="TJSC",
        rotulo="data_julgamento",
        teto=LIMITE_DA_JANELA,
        acima_do_teto="tudo",
        por_pagina=RESULTS_PER_PAGE,
        piso=PISO_DATA_JULGAMENTO,
        buscar=_buscar,
        contar_resultados=_total,
        itens=_documentos,
        chave=_id_do_documento,
        parse=lambda baixadas: cjsg_parse_manager([pagina.html() for pagina in baixadas]),
        sleep_time=sleep_time,
        nome_dos_itens="documentos",
        repassadas=REPASSADAS,
    )
    paginas = baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        data_usuario_iso(inp.data_julgamento_inicio),
        data_usuario_iso(inp.data_julgamento_fim),
        OpcoesDaColeta(auto_chunk=True, retomada=retomada),
    )
    # Cada página sai da lista ao ser juntada: as duas cópias de todas dobrariam a memória da coleta.
    paginas.reverse()
    return [paginas.pop().html() for _ in range(len(paginas))]
