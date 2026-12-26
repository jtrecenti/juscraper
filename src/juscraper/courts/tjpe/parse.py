"""Lê as páginas da pesquisa de jurisprudência do TJPE (+Jurisprudência) em DataFrame."""
from __future__ import annotations

import html
from datetime import date

from juscraper.common.datas import ler_data_e_hora_iso, ler_data_iso
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import clean_document_text, sem_acento
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.schemas.cjsg import Instancia, instancia_do_orgao

COLUNAS = [
    "processo",
    "numero_antigo",
    "classe",
    "assunto",
    "relator",
    "orgao_julgador",
    "instancia",
    "data_julgamento",
    "data_publicacao",
    "data_hora_julgamento",
    "data_hora_publicacao",
    "ementa",
    "acordao",
    "decisao",
    "meio_tramitacao",
    "tipo_decisao",
    "id_documento",
]

# ``tipoSentenca`` da API; outro valor sai como veio.
_TIPO_DECISAO = {"A": "acordao", "D": "monocratica"}


def _texto(valor: object) -> str | None:
    """O texto sem as entidades HTML com que a API o entrega (``Justi&ccedil;a``); ``None`` vazio ou ausente.

    Sai também a marca de destaque da busca (``<mark>danos</mark>``), a única
    tag dos textos (18/12/2026): é da busca, não do documento, e a mesma
    decisão viria marcada de outro jeito com outro termo. As quebras de linha
    ficam (:func:`~juscraper.common.texto.clean_document_text`).
    """
    if not isinstance(valor, str):
        return None
    sem_marca = valor.replace("<mark>", "").replace("</mark>", "")
    return clean_document_text(html.unescape(sem_marca))


def data_julgamento(item: dict) -> date | None:
    """A data de julgamento de uma decisão da API, que a divisão por data confere com a janela."""
    return ler_data_iso(item.get("dataJulgamentoString"), com_hora=True)


def _instancia(orgao: str | None) -> Instancia | None:
    """De quem é a decisão, pelo órgão; as "Turmas Extraordinárias" são dos juizados, sem o "Recursal" no nome."""
    # Em 26/12/2026, 49 dos 300 recursos inominados vistos eram delas ("3º Gabinete da 2ª Turma Extraordinária"). No
    # 2º grau, as turmas são de câmara ("1ª Câmara Regional de Caruaru - 2ª Turma") ou de núcleo.
    if orgao is not None and "TURMA EXTRAORDINARIA" in sem_acento(orgao).upper():
        return "turma_recursal"
    return instancia_do_orgao(orgao)


def _linha(item: dict) -> dict:
    """Uma decisão da API nas colunas de :data:`COLUNAS`."""
    tipo = item.get("tipoSentenca")
    # ``AAAA-MM-DD``, com ou sem a hora: o dia em ``data_*`` e, com a hora, ``data_hora_*``.
    julgamento, hora_do_julgamento = ler_data_e_hora_iso(item.get("dataJulgamentoString"))
    publicacao, hora_da_publicacao = ler_data_e_hora_iso(item.get("dataPublicacaoString"))
    orgao_julgador = _texto(item.get("nomeOrgaoJulgador"))
    return {
        # O processo físico antigo pode não ter NPU: fica o número antigo.
        "processo": item.get("npu") or item.get("numAntigo"),
        "numero_antigo": item.get("numAntigo"),
        "classe": _texto(item.get("descrClasseCNJ")),
        "assunto": _texto(item.get("descrAssuntoCNJ")),
        "relator": _texto(item.get("relator")),
        "orgao_julgador": orgao_julgador,
        "instancia": _instancia(orgao_julgador),
        "data_julgamento": julgamento,
        "data_publicacao": publicacao,
        "data_hora_julgamento": hora_do_julgamento,
        "data_hora_publicacao": hora_da_publicacao,
        "ementa": _texto(item.get("textoEmenta")),
        "acordao": _texto(item.get("textoAcordao")),
        "decisao": _texto(item.get("textoDecisao")),
        "meio_tramitacao": item.get("origem"),
        "tipo_decisao": _TIPO_DECISAO.get(tipo, tipo) if isinstance(tipo, str) else None,
        "id_documento": item.get("chave"),
    }


def cjsg_parse(raw_pages: list[dict]) -> pd.DataFrame:
    """Lê as páginas de :func:`juscraper.courts.tjpe.download.cjsg_download` em DataFrame.

    Uma linha por decisão, com as colunas de :data:`COLUNAS`, também na busca
    vazia. Os textos saem sem as entidades HTML com que a API os entrega; as
    datas, como ``date``, e a hora, quando a API a grava junto da data, em
    ``data_hora_julgamento`` e ``data_hora_publicacao`` (``datetime``).

    Raises:
        PaginaInesperadaError: Uma página sem a lista ``jurisprudencias``.
    """
    linhas: list[dict] = []
    for pagina in raw_pages:
        itens = pagina.get("jurisprudencias") if isinstance(pagina, dict) else None
        if not isinstance(itens, list):
            raise PaginaInesperadaError(
                "TJPE cjsg_parse: a página não traz a lista de decisões (jurisprudencias).",
                tribunal="TJPE",
                etapa="cjsg_parse",
            )
        linhas.extend(_linha(item) for item in itens)
    return pd.DataFrame(linhas, columns=COLUNAS)
