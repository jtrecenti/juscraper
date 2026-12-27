"""As páginas da pesquisa de jurisprudência do eproc: o endereço, os documentos de cada uma e a coleta inteira."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from typing import Any, Protocol, Self, TypeVar

from juscraper.common.datas import data_usuario_iso, to_br_date
from juscraper.common.sob_demanda import pd
from juscraper.core.http import RequestFn
from juscraper.schemas.types import PaginasNormalizadas
from juscraper.utils.divisao import BuscaComTeto, OpcoesDaColeta, baixar_com_teto
from juscraper.utils.pagination import Retomada, extract_count_with_cascade

_ACAO = "jurisprudencia@jurisprudencia"

#: Perfil HTTP da busca, declarado em ``perfis_http`` de cada raspador.
PERFIL_BUSCA = "cjsg"


def endereco(controlador: str, acao: str) -> str:
    """O endereço de uma ação da pesquisa de jurisprudência, como ``listar_resultados``."""
    return f"{controlador}?acao={_ACAO}/{acao}"


def endereco_da_pagina(controlador: str, pagina: int) -> str:
    """O endereço da busca para a página (1-based): a 1 abre a busca, as seguintes vão pelo AJAX."""
    return endereco(controlador, "ajax_paginar_resultado" if pagina > 1 else "listar_resultados")


# A contagem do ``h2`` acima dos resultados, lida no HTML bruto: o rótulo
# "N documentos encontrados" inteiro é o que a regex exige.
_CONTAGEM_RE = re.compile(r"(\d+)\s*documentos?\s*encontrados?", re.IGNORECASE)

# Cada documento é um ``div.resultadoItem`` (o seletor do parser) com
# ``id="resultado<id do documento>"``, em qualquer ordem de atributos. O que vier
# sem o id conta como documento, com a chave ``None``, que o repasse nunca tira.
_DOCUMENTO = re.compile(r'<div\b(?=[^>]*\bclass="[^"]*\bresultadoItem\b)(?=[^>]*\bid="resultado(\d+)")?')


@dataclass
class Pagina:
    """O HTML de uma página, partido no começo de cada documento, para o repasse tirar os que já vieram.

    Attributes:
        topo: Do começo da página ao primeiro documento, com a contagem da busca.
        documentos: O HTML de cada documento, na ordem; o último leva também o fim da página.
    """

    topo: str
    documentos: list[str]

    @classmethod
    def ler(cls, html: str) -> Pagina:
        """Parte o HTML da página no começo de cada documento."""
        inicios = [achado.start() for achado in _DOCUMENTO.finditer(html)]
        documentos = [html[inicio:fim] for inicio, fim in pairwise([*inicios, len(html)])]
        return cls(html[: inicios[0]] if inicios else html, documentos)

    def html(self) -> str:
        """A página de novo num texto só, com os documentos que ficaram."""
        return "".join([self.topo, *self.documentos])


def _documentos(pagina: Pagina) -> list[str] | None:
    """Os documentos da página; ``None`` quando ela não traz "N documentos encontrados".

    Toda página de resultados traz a contagem, inclusive a busca vazia ("0
    documentos encontrados"); sem ela, a resposta é de outro tipo.
    """
    return None if total_da_busca(pagina) is None else pagina.documentos


def _id_do_documento(documento: str) -> str | None:
    """O id do documento, pelo começo do HTML dele (:data:`_DOCUMENTO`)."""
    achado = _DOCUMENTO.match(documento)
    return achado and achado[1]


def total_da_busca(pagina: Pagina) -> int | None:
    """O total de documentos da busca, pela contagem "N documentos encontrados"; ``None`` sem ela.

    Toda página a traz no ``h2`` acima dos resultados, inclusive as da
    paginação AJAX. A regex roda no HTML bruto, sem parsear a página, que
    passa de 5 MB.
    """
    return extract_count_with_cascade(pagina.topo, regex_patterns=(_CONTAGEM_RE,), fallback_html=True)


class EntradaDaBusca(Protocol):
    """O que a coleta lê da entrada validada, com as datas em ``DD/MM/AAAA``."""

    pesquisa: str
    processo: str | None
    data_julgamento_inicio: str | None
    data_julgamento_fim: str | None
    data_publicacao_inicio: str | None
    data_publicacao_fim: str | None

    @property
    def paginas_normalizadas(self) -> PaginasNormalizadas:
        """As páginas pedidas."""

    def model_copy(self, *, update: Mapping[str, Any] | None = None) -> Self:
        """A entrada com os campos de ``update`` trocados; a de cada janela troca a data de julgamento."""


_Entrada = TypeVar("_Entrada", bound=EntradaDaBusca)


def campos_comuns(inp: EntradaDaBusca, pagina: int, por_pagina: int) -> dict[str, str]:
    """Os campos que o formulário de todo portal tem; o filtro ausente vai vazio.

    Args:
        inp: Entrada validada. A data de julgamento vai nos campos ``dtDecisao*``.
        pagina: Página pedida (``hdnPaginaAtual``), 1-based.
        por_pagina: Documentos por página (``selTamanhoPagina``).
    """
    return {
        "txtPesquisa": inp.pesquisa,
        "txtProcesso": inp.processo or "",
        "dtDecisaoInicio": inp.data_julgamento_inicio or "",
        "dtDecisaoFim": inp.data_julgamento_fim or "",
        "dtPublicacaoInicio": inp.data_publicacao_inicio or "",
        "dtPublicacaoFim": inp.data_publicacao_fim or "",
        "hdnPaginaAtual": str(pagina),
        "selTamanhoPagina": str(por_pagina),
    }


@dataclass(frozen=True)
class PortalDoEproc:
    """O que a coleta precisa saber de um portal do eproc.

    Attributes:
        tribunal: Sigla, para as mensagens e a barra de progresso.
        controlador: Endereço do ``externo_controlador.php``.
        por_pagina: Documentos por página (``selTamanhoPagina``).
        limite_da_janela: Acima disto, a busca inteira se divide por data de julgamento, para o repasse pedir de novo
            só a janela com falta.
        piso: Início das janelas; o que é de antes, ou não tem data, sai das últimas páginas da busca.
        repassadas: Passadas extras de cada janela, no máximo.
        parse: Lê as páginas numa tabela, para o resultado parcial e a ``retomada``.
        dividir: Se a busca acima de ``limite_da_janela`` se divide por data; sem isso, o repasse é da busca toda.
    """

    tribunal: str
    controlador: str
    por_pagina: int
    limite_da_janela: int
    piso: date
    repassadas: int
    parse: Callable[[Iterable[str]], pd.DataFrame]
    dividir: bool = True

    def baixar(
        self,
        inp: _Entrada,
        corpo: Callable[[_Entrada, int], dict],
        *,
        request_fn: RequestFn,
        sleep_time: float,
        retomada: Retomada | None,
    ) -> list[str]:
        """Baixa as páginas pedidas, uma string HTML por página.

        Na busca inteira (``paginas=None``), tira os documentos que já vieram noutra
        página e, se os distintos não somam o total, pede as páginas de novo, até
        completá-lo ou até ``repassadas`` vezes; as das passadas extras vêm depois
        das primeiras, só com os documentos que faltavam. Acima de
        ``limite_da_janela`` documentos, isso vale para cada janela de data de
        julgamento, da mais recente à mais antiga, e, no fim, para as últimas páginas
        da busca, com os que nenhuma janela alcança. Com ``paginas``, cada página vem
        como o portal a serve.

        Args:
            inp: Entrada validada da busca, com as páginas pedidas.
            corpo: O corpo do formulário para a entrada, já com a data de julgamento da janela, e a página (1-based).
            request_fn: Função HTTP com retentativa e ``raise_for_status``.
            sleep_time: Pausa, em segundos, entre páginas.
            retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
                pasta e o retorno é vazio.

        Raises:
            PaginaInesperadaError: Página sem "N documentos encontrados", ou, dentro
                do total, vazia ou repetida.
            RuntimeError: O portal redireciona a busca.
        """
        def _buscar(inicio: str | None, fim: str | None, pagina_1based: int) -> Pagina:
            url = endereco_da_pagina(self.controlador, pagina_1based)
            janela = {"data_julgamento_inicio": to_br_date(inicio), "data_julgamento_fim": to_br_date(fim)}
            dados = corpo(inp.model_copy(update=janela), pagina_1based)
            # Seguir um redirecionamento transformaria o POST em GET sem o
            # formulário: a busca voltaria sem termo nem filtros, sem erro (#495).
            resp = request_fn("POST", url, data=dados, allow_redirects=False, perfil=PERFIL_BUSCA)
            if 300 <= resp.status_code < 400:
                raise RuntimeError(
                    f"{self.tribunal}: busca redirecionada (HTTP {resp.status_code}) para "
                    f"{resp.headers.get('Location')!r}; o portal mudou de endereço."
                )
            # O portal declara ISO-8859-1 em todas as páginas. O palpite de
            # ``apparent_encoding`` dava windows-1250 nas da paginação AJAX e
            # trocava "ã" por "ă" ("Apelaçăo").
            resp.encoding = "ISO-8859-1"
            return Pagina.ler(resp.text)

        busca: BuscaComTeto[Pagina] = BuscaComTeto(
            tribunal=self.tribunal,
            rotulo="data_julgamento",
            teto=self.limite_da_janela,
            acima_do_teto="tudo",
            por_pagina=self.por_pagina,
            piso=self.piso,
            buscar=_buscar,
            contar_resultados=total_da_busca,
            itens=_documentos,
            chave=_id_do_documento,
            parse=lambda baixadas: self.parse(pagina.html() for pagina in baixadas),
            sleep_time=sleep_time,
            nome_dos_itens="documentos",
            repassadas=self.repassadas,
        )
        paginas = baixar_com_teto(
            busca,
            inp.paginas_normalizadas,
            data_usuario_iso(inp.data_julgamento_inicio),
            data_usuario_iso(inp.data_julgamento_fim),
            OpcoesDaColeta(auto_chunk=self.dividir, retomada=retomada),
        )
        # Cada página sai da lista ao ser juntada: as duas cópias de todas dobrariam a memória da coleta.
        paginas.reverse()
        return [paginas.pop().html() for _ in range(len(paginas))]
