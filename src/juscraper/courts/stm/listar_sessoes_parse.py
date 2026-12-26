"""Leitura das sessões de julgamento do STM na consulta pública do eproc de 2º grau.

Cada página é o JSON do DataTables (``listar_datatables``): ``recordsTotal``,
o total da busca, e ``data``, as sessões da página. As chaves do eproc viram
colunas em ``snake_case``; a chave nova, que não tem coluna, vai para
``outros_campos``, em vez de sumir.
"""
from __future__ import annotations

import html
import re
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import quote, urljoin

from juscraper.common.sob_demanda import pd

from ...common.datas import ler_data_br, ler_data_hora_br
from ...common.texto import clean_document_text
from ...core.exceptions import PaginaInesperadaError

EPROC_URL = "https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php"

#: Colunas de :meth:`~juscraper.courts.stm.client.STMScraper.listar_sessoes`, na ordem.
COLUNAS = [
    "id_sessao",
    "data_sessao",
    "hora_prevista",
    "hora_inicio",
    "orgao",
    "sigla_orgao",
    "tipo",
    "virtual",
    "cod_status",
    "sala",
    "local",
    "presidente",
    "participantes",
    "url_pauta",
    "url_ata",
    "id_orgao_julgador",
    "outros_campos",
]

# Chave do eproc -> coluna; o valor sai como veio (texto), salvo as conversões de ``_linha``.
_COLUNA_DA_CHAVE = {
    "IdSessaoJulgamento": "id_sessao",
    "SessaoJulgamento": "data_sessao",
    "HoraPrevista": "hora_prevista",
    "HoraInicio": "hora_inicio",
    "DesOrgao": "orgao",
    "SiglaOrgao": "sigla_orgao",
    "DesTipoSessaoJulgamento": "tipo",
    "SinTipoSessaoJulgamentoVirtual": "virtual",
    "CodStatusSessaoJulgamento": "cod_status",
    "DesSalaSessaoJulgamento": "sala",
    "InformacaoSalaSessaoJulgamento": "local",
    "NomePresidenteQuorum": "presidente",
    "NomesParticipantesQuorum": "participantes",
    "LinkRelatorioPauta": "url_pauta",
    "LinkRelatorioAta": "url_ata",
    "IdOrgaoJulgador": "id_orgao_julgador",
}
# Chaves de controle do DataTables e códigos que repetem uma descrição já em coluna.
_IGNORADAS = frozenset(
    {
        "DT_RowId",
        "col_acoes",
        "col_checkbox",
        "col_detalhes",
        "CodTipoSessaoJulgamento",
        "CodSalaSessaoJulgamento",
        "CodOrgaoSecretaria",
        "SiglaOrgaoSecretaria",
    }
)
_LINK = re.compile(r"window\.open\('([^']+)'")


def _texto(valor: object) -> object:
    """``None`` no texto vazio; o resto como veio."""
    if isinstance(valor, str):
        return clean_document_text(valor)
    return valor


def url_do_link(valor: object) -> str | None:
    """O endereço absoluto do ``window.open`` do link do eproc (pauta, ata); ``None`` sem link."""
    if not isinstance(valor, str) or not valor.strip():
        return None
    achado = _LINK.search(valor)
    if achado is None:
        return None
    return quote(urljoin(EPROC_URL, html.unescape(achado.group(1))), safe="!#$%&'()*+,/:;=?@[]~")


def registros_da_pagina(pagina: object, *, etapa: str) -> tuple[int, list[dict[str, Any]]]:
    """``(recordsTotal, data)`` de uma página do DataTables do eproc.

    Raises:
        PaginaInesperadaError: A resposta não tem ``recordsTotal`` inteiro e
            ``data`` como lista de objetos (a página de erro do eproc, outro
            JSON).
    """
    if isinstance(pagina, Mapping):
        total, dados = pagina.get("recordsTotal"), pagina.get("data")
        if (
            isinstance(total, (int, str))
            and str(total).isdigit()
            and isinstance(dados, list)
            and all(isinstance(registro, Mapping) for registro in dados)
        ):
            return int(total), [dict(registro) for registro in dados]
    raise PaginaInesperadaError(
        f"STM {etapa}: a resposta do eproc não é a lista do DataTables (recordsTotal e data): {str(pagina)[:200]!r}.",
        tribunal="STM",
        etapa=etapa,
    )


def linha_do_registro(
    registro: Mapping[str, Any], colunas: list[str], coluna_da_chave: Mapping[str, str], ignoradas: frozenset[str]
) -> dict[str, Any]:
    """A linha de um registro do DataTables: cada chave na sua coluna (texto vazio vira ``None``).

    A chave sem coluna e fora de ``ignoradas`` vai para ``outros_campos``, em vez de sumir.
    """
    linha: dict[str, Any] = dict.fromkeys(colunas)
    outros = {}
    for chave, valor in registro.items():
        coluna = coluna_da_chave.get(chave)
        if coluna is not None:
            linha[coluna] = _texto(valor)
        elif chave not in ignoradas:
            outros[chave] = valor
    linha["outros_campos"] = outros
    return linha


def _linha(registro: Mapping[str, Any]) -> dict[str, Any]:
    linha = linha_do_registro(registro, COLUNAS, _COLUNA_DA_CHAVE, _IGNORADAS)
    linha["data_sessao"] = ler_data_br(linha["data_sessao"])
    linha["hora_prevista"] = ler_data_hora_br(linha["hora_prevista"])
    linha["hora_inicio"] = ler_data_hora_br(linha["hora_inicio"])
    linha["virtual"] = {"S": True, "N": False}.get(linha["virtual"])
    linha["participantes"] = list(linha["participantes"] or [])
    linha["url_pauta"] = url_do_link(linha["url_pauta"])
    linha["url_ata"] = url_do_link(linha["url_ata"])
    return linha


def sessoes_parse_manager(paginas: Iterable[object]) -> pd.DataFrame:
    """A tabela das sessões (:data:`COLUNAS`), uma linha por sessão, na ordem do eproc (da mais antiga).

    ``data_sessao`` sai ``date``; ``hora_prevista`` e ``hora_inicio``,
    ``datetime`` (``NaT`` na sessão que não começou); ``virtual``, booleano;
    ``participantes``, a lista dos nomes do quórum.

    Raises:
        PaginaInesperadaError: Uma página não é a lista do DataTables.
    """
    linhas = [_linha(r) for pagina in paginas for r in registros_da_pagina(pagina, etapa="sessões")[1]]
    tabela = pd.DataFrame(linhas, columns=COLUNAS)
    for coluna in ("hora_prevista", "hora_inicio"):
        tabela[coluna] = pd.to_datetime(tabela[coluna])
    return tabela
