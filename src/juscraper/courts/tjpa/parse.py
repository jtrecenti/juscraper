"""Parse raw results from the TJPA jurisprudence search."""
import pandas as pd

from juscraper.core.parse_utils import coerce_date_columns
from juscraper.utils.pagination import RespostaJson

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "tipo", "classe", "assunto", "relator", "orgao_julgador_colegiado",
    "data_julgamento", "data_publicacao", "ementa", "id", "area", "origem",
    "id_classe", "id_assunto", "orgao_julgador", "competencia", "data_documento",
    "sentido_decisao", "especie", "sistema_origem", "hash_storage",
]


def _extract_nested(value: object, key: str = "nome") -> object:
    """Extract a value from a nested dict, or return the value as-is."""
    if isinstance(value, dict):
        return value.get(key)
    return value


def _extract_assuntos(assuntos: object) -> object:
    """Extract assunto names from the list of assunto dicts."""
    if not assuntos:
        return None
    if isinstance(assuntos, list):
        nomes = [a.get("nome", "") for a in assuntos if isinstance(a, dict)]
        return "; ".join(nomes) if nomes else None
    return assuntos


#: Como o índice do portal grava a data que falta: a época Unix. A mesma ausência vem também como ``null``
#: (18/12/2026), e o filtro de data conta as duas em 01/01/1970. Nenhuma decisão do índice é de 1970.
DATA_AUSENTE = "1970-01-01"
#: Onde a resposta do BFF traz a contagem, os itens e o id de cada item (download e subdivisão do dia).
RESPOSTA = RespostaJson(("data", "totalElements"), ("data", "content"), "id")


def _data(item: dict, campo: str) -> object:
    """A data do ``campo``; ``None`` quando ela falta, venha ``null`` ou :data:`DATA_AUSENTE`."""
    valor = item.get(campo)
    return None if isinstance(valor, str) and valor.startswith(DATA_AUSENTE) else valor


def _ementa(item: dict) -> str | None:
    """Ementa em texto puro; a decisão monocrática sem ementa vem com ``""`` e sai ``None``."""
    ementa = item.get("ementatextopuro")
    return ementa if ementa and ementa.strip() else None


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Extracts relevant data from the raw TJPA API responses.

    Returns a DataFrame with the decisions. ``data_julgamento`` e
    ``data_publicacao`` vêm vazias (``NaT``) quando o índice não tem a data,
    gravada por ele como 01/01/1970 ou ``null`` (:data:`DATA_AUSENTE`);
    ``data_documento``, que nas 1.000 decisões de 01/01/1970 sondadas em
    18/12/2026 nunca veio assim, passa como vem.

    Args:
        resultados_brutos: List of raw JSON responses from the TJPA API.
    """
    registros = []
    for response in resultados_brutos:
        content = response.get("data", {}).get("content", [])
        for item in content:
            registro = {
                "id": item.get("id"),
                "processo": item.get("numeroprocesso"),
                "tipo": item.get("tipo"),
                "area": item.get("area"),
                "origem": item.get("origem"),
                "classe": _extract_nested(item.get("classe")),
                "id_classe": _extract_nested(item.get("classe"), "codigo"),
                "assunto": _extract_assuntos(item.get("assuntos")),
                "id_assunto": item.get("idassunto"),
                "orgao_julgador": _extract_nested(item.get("orgaojulgador")),
                "orgao_julgador_colegiado": _extract_nested(item.get("orgaojulgadorcolegiado")),
                "competencia": _extract_nested(item.get("competencia")),
                "relator": (item.get("pessoas") or [None])[0],
                "data_julgamento": _data(item, "datajulgamento"),
                "data_documento": item.get("datadocumento"),
                "data_publicacao": _data(item, "datapublicacao"),
                "ementa": _ementa(item),
                "sentido_decisao": item.get("sentidodecisao"),
                "especie": item.get("especie"),
                "sistema_origem": _extract_nested(item.get("sistemaorigem")),
                "hash_storage": item.get("hashstorage"),
            }
            registros.append(registro)

    df = pd.DataFrame(registros, columns=_COLUNAS)
    coerce_date_columns(
        df,
        ["data_julgamento", "data_documento", "data_publicacao"],
        date_format="%Y-%m-%d",
    )
    return df
