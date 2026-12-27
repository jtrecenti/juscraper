"""Lê as respostas da pesquisa de jurisprudência do TJPA."""

from __future__ import annotations

from datetime import date

from juscraper.common.sob_demanda import pd
from juscraper.core.tabelas import coerce_iso_date_columns, esvaziar_data_ausente
from juscraper.schemas.cjsg import TipoDaDecisao
from juscraper.utils.pagination import RespostaJson

from .schemas import ORIGEM_DA_INSTANCIA

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "tipo", "tipo_decisao", "classe", "assunto", "relator", "orgao_julgador_colegiado",
    "data_julgamento", "data_publicacao", "ementa", "id", "area", "origem", "instancia",
    "id_classe", "id_assunto", "orgao_julgador", "competencia", "data_documento",
    "sentido_decisao", "especie", "sistema_origem", "hash_storage",
]


def _extract_nested(value: object, key: str = "nome") -> object:
    """O ``key`` do dicionário aninhado, ou o valor como veio."""
    if isinstance(value, dict):
        return value.get(key)
    return value


def _extract_assuntos(assuntos: object) -> object:
    """Os nomes dos assuntos, separados por ``"; "``."""
    if not assuntos:
        return None
    if isinstance(assuntos, list):
        nomes = [a.get("nome", "") for a in assuntos if isinstance(a, dict)]
        return "; ".join(nomes) if nomes else None
    return assuntos


#: Como o índice do portal grava a data que falta: a época Unix. A mesma ausência vem também como ``null``
#: (18/12/2026), e o filtro de data conta as duas em 01/01/1970. Nenhuma decisão do índice é de 1970.
DATA_AUSENTE = date(1970, 1, 1)
#: Onde a resposta do BFF traz a contagem, os itens e o id de cada item (download e subdivisão do dia).
RESPOSTA = RespostaJson(("data", "totalElements"), ("data", "content"), "id")

# O portal escreve a origem com maiúsculas na resposta e sem elas no filtro.
_INSTANCIA_DA_ORIGEM = {origem: instancia for instancia, origem in ORIGEM_DA_INSTANCIA.items()}


_TIPO_DO_ROTULO: dict[object, TipoDaDecisao] = {"Acórdão": "acordao", "Decisão Monocrática": "monocratica"}


def _ementa(item: dict) -> str | None:
    """Ementa em texto puro; a decisão monocrática sem ementa vem com ``""`` e sai ``None``."""
    ementa = item.get("ementatextopuro")
    return ementa if ementa and ementa.strip() else None


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """O DataFrame do ``cjsg``, uma linha por decisão das respostas do BFF.

    ``data_julgamento`` e ``data_publicacao`` saem vazias (``NaT``) quando vêm
    :data:`DATA_AUSENTE` ou ``null``; ``data_documento``, que nunca veio em
    1970 nas sondagens (1.000 decisões de 01/01/1970, em 18/12/2026), passa como vem.

    Args:
        resultados_brutos: As respostas JSON do BFF, uma por página.
    """
    registros = []
    for response in resultados_brutos:
        content = response.get("data", {}).get("content", [])
        for item in content:
            registro = {
                "id": item.get("id"),
                "processo": item.get("numeroprocesso"),
                "tipo": item.get("tipo"),
                "tipo_decisao": _TIPO_DO_ROTULO.get(item.get("tipo")),
                "area": item.get("area"),
                "origem": item.get("origem"),
                "instancia": _INSTANCIA_DA_ORIGEM.get(str(item.get("origem")).lower()),
                "classe": _extract_nested(item.get("classe")),
                "id_classe": _extract_nested(item.get("classe"), "codigo"),
                "assunto": _extract_assuntos(item.get("assuntos")),
                "id_assunto": item.get("idassunto"),
                "orgao_julgador": _extract_nested(item.get("orgaojulgador")),
                "orgao_julgador_colegiado": _extract_nested(item.get("orgaojulgadorcolegiado")),
                "competencia": _extract_nested(item.get("competencia")),
                "relator": (item.get("pessoas") or [None])[0],
                "data_julgamento": item.get("datajulgamento"),
                "data_documento": item.get("datadocumento"),
                "data_publicacao": item.get("datapublicacao"),
                "ementa": _ementa(item),
                "sentido_decisao": item.get("sentidodecisao"),
                "especie": item.get("especie"),
                "sistema_origem": _extract_nested(item.get("sistemaorigem")),
                "hash_storage": item.get("hashstorage"),
            }
            registros.append(registro)

    df = pd.DataFrame(registros, columns=_COLUNAS)
    esvaziar_data_ausente(df, ["data_julgamento", "data_publicacao"], DATA_AUSENTE)
    coerce_iso_date_columns(df, ["data_julgamento", "data_documento", "data_publicacao"])
    return df
