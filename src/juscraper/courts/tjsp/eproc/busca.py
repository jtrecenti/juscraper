"""O pedido à busca de jurisprudência do eproc do TJSP: endereço, corpo do formulário e origens.

A busca é um ``POST`` do formulário ao ``listar_resultados``, sem login nem
página anterior: a resposta abre a sessão (``PHPSESSID``). O portal recusa a
conexão com o ``User-Agent`` de navegador e responde ao da sessão do
juscraper (conferido em 16/12/2026). Cada resposta traz até 100 decisões
(``selTamanhoPagina``), e só a primeira página é usada: a única ordem é "mais
recentes", que empata as decisões do mesmo dia, e a página 2 repete parte da
página 1 (16 das 100 numa busca de 1.998, em 16/12/2026).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, NamedTuple

from ....common.datas import to_br_date
from ....core.exceptions import BotChallengeBlockedError

if TYPE_CHECKING:
    import requests

URL = (
    "https://eproc-consulta.tjsp.jus.br/consulta_1g/externo_controlador.php"
    "?acao=jurisprudencia@jurisprudencia/listar_resultados"
)

RESULTADOS_POR_PAGINA = 100
"""Decisões por resposta: o maior ``selTamanhoPagina`` do formulário, e o que a coleta pede."""

ORIGEM_PRIMEIRO_GRAU = "4"
ORIGEM_SEGUNDO_GRAU = "5"
ORIGEM_COLEGIO_RECURSAL = "3"

TIPO_ACORDAO = "1"
TIPO_MONOCRATICA = "2"
TIPO_SENTENCA = "5"
"""Os ``selTipoDocumento``: acórdão e monocrática no 2º grau e no Colégio Recursal; sentença e monocrática no 1º."""

INTERVALO_MINIMO_DO_EPROC = 3.0
"""Segundos entre dois pedidos ao eproc, mesmo com ``sleep_time`` menor.

Um piso, e não um ritmo seguro: o firewall do portal também bloqueou uma coleta com 20 s entre os pedidos
(26/12/2026; as medições estão em ``docs/pedidos-aos-portais.md``)."""

ESPERA_DEPOIS_DA_RECUSA = 300.0
"""Segundos entre a recusa do firewall (HTTP 403) e a única repetição do pedido.

Em 26/12/2026, dois pedidos recusados funcionaram uns 5 minutos depois; no bloqueio, a repetição também foi recusada."""

PISO = date(2025, 1, 1)
"""O início da busca sem data inicial: o eproc do TJSP começou a decidir em 31/03/2025."""


@dataclass(frozen=True)
class FiltroDeFacetas:
    """O filtro de faceta que quem usa pediu, já com os valores como o portal os escreve.

    Attributes:
        valores: Valores por campo (``assunto_principal``...); vários no mesmo
            campo se somam, e campos diferentes se combinam.
        esperado: O máximo de decisões que o filtro pode deixar, pelas
            facetas da busca sem ele; ``None`` quando não há o que conferir:
            elas não foram lidas nesta sessão, ou a busca veio vazia.
    """

    valores: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    esperado: int | None = None


@dataclass(frozen=True)
class BuscaNoEproc:
    """Os critérios da busca que valem para todos os pedidos de uma coleta.

    Attributes:
        origens: ``selOrigem[]``: 1º grau, 2º grau ou Colégio Recursal; com mais de uma, o portal soma
            ("dano moral" em 02/12/2026: 297 no 2º grau, 122 no Colégio Recursal e 419 nos dois).
        pesquisa: Termo livre (``txtPesquisa``), buscado em todo o documento.
        processo: Número CNJ, com ou sem máscara (``txtProcesso``).
        tipo_documento: ``selTipoDocumento[]``; ``None`` busca todos os tipos.
        filtro: O filtro de faceta pedido, que vai em todos os pedidos da coleta.
    """

    origens: tuple[str, ...]
    pesquisa: str = ""
    processo: str = ""
    tipo_documento: str | None = None
    filtro: FiltroDeFacetas = field(default_factory=FiltroDeFacetas)


class Periodo(NamedTuple):
    """O intervalo de julgamento de um pedido; ``None`` deixa o campo do formulário vazio."""

    inicio: date | None = None
    fim: date | None = None


def _data(dia: date | None) -> str:
    return "" if dia is None else to_br_date(dia.isoformat()) or ""


def corpo_da_busca(
    busca: BuscaNoEproc,
    periodo: Periodo,
    filtros: Mapping[str, Sequence[str]] | None = None,
    *,
    pagina: int = 1,
    tamanho: int = RESULTADOS_POR_PAGINA,
) -> list[tuple[str, str]]:
    """O corpo do ``POST``, como pares, porque os filtros repetem o nome (``ckbFiltro<campo>[]``).

    Args:
        busca: Os critérios da coleta.
        periodo: Primeiro e último dia do julgamento; ``None`` deixa o campo vazio.
        filtros: Valores de faceta por campo (``des_orgao``, ``classe_processo_facet``,
            ``assunto_principal``, ``relator``), como a página os escreve no ``value``. São os
            do pedaço da divisão, e no mesmo campo valem no lugar dos de ``busca.filtro``, de
            que são parte.
        pagina: Página pedida (``hdnPaginaAtual``).
        tamanho: Decisões por página (``selTamanhoPagina``).

    Returns:
        Os pares ``(nome, valor)`` do formulário.
    """
    corpo = [
        ("txtPesquisa", busca.pesquisa),
        ("rdoCampo", "I"),
        *(("selOrigem[]", origem) for origem in busca.origens),
        ("dtDecisaoInicio", _data(periodo.inicio)),
        ("hdnDecisaoInicio", _data(periodo.inicio)),
        ("dtDecisaoFim", _data(periodo.fim)),
        ("hdnDecisaoFim", _data(periodo.fim)),
        ("dtPublicacaoInicio", ""),
        ("hdnPublicacaoInicio", ""),
        ("dtPublicacaoFim", ""),
        ("hdnPublicacaoFim", ""),
        ("txtProcesso", busca.processo),
        ("selTamanhoPagina", str(tamanho)),
        ("hdnPaginaAtual", str(pagina)),
        ("selOrdenacao", "1"),
    ]
    if busca.tipo_documento is not None:
        corpo.append(("selTipoDocumento[]", busca.tipo_documento))
    for campo, valores in {**busca.filtro.valores, **(filtros or {})}.items():
        corpo += [(f"ckbFiltro{campo}[]", valor) for valor in valores]
    return corpo


_MARCA_DO_BLOQUEIO = b"avi vantage"
"""O nome do balanceador do portal, que assina a página do HTTP 403."""


def conferir_bloqueio(resp: requests.Response) -> None:
    """Levanta :class:`BotChallengeBlockedError` no HTTP 403 do balanceador do portal (Avi Vantage).

    Vai no ``on_response`` do pedido, que se repete uma vez depois de :data:`ESPERA_DEPOIS_DA_RECUSA`: a mensagem é a
    da segunda recusa. O 403 com outro corpo segue como erro HTTP comum.
    """
    if resp.status_code != 403 or _MARCA_DO_BLOQUEIO not in resp.content.lower():
        return
    raise BotChallengeBlockedError(
        "TJSP", resp.url, bot_manager="Avi Vantage",
        mensagem=(
            f"O firewall do eproc do TJSP (Avi Vantage) recusou duas vezes a requisição a {resp.url} (HTTP 403), com "
            f"{ESPERA_DEPOIS_DA_RECUSA / 60:.0f} minutos entre elas. O bloqueio dura horas: espere até o dia seguinte "
            "e repita com um sleep_time maior e com retomada=, que não repete o que já foi baixado."
        ),
    )
