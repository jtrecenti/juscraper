"""Lê as respostas da pesquisa de jurisprudência do TJPB."""
import pandas as pd

from juscraper.common.texto import normalizar_texto
from juscraper.core.tabelas import coerce_br_date_columns

# O nome do campo no registro do documento. A busca não o traz: quem o põe em cada item é o download.
DATA_DO_DOCUMENTO = "dt_teor"


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """O DataFrame do ``cjsg``, uma linha por decisão das respostas da API.

    Args:
        resultados_brutos: As respostas JSON da API, uma por página.
    """
    registros: list[dict] = []
    for response in resultados_brutos:
        hits = response.get("hits", [])
        registros.extend(
            {
                "processo": hit.get("numero_processo"),
                "ementa": normalizar_texto(hit.get("ementa")),
                "data_julgamento": hit.get("dt_ementa"),
                "data_documento": hit.get(DATA_DO_DOCUMENTO),
                "id_documento": hit.get("_id"),
            }
            for hit in hits
        )

    df = pd.DataFrame(registros, columns=["processo", "ementa", "data_julgamento", "data_documento", "id_documento"])
    return coerce_br_date_columns(df, ["data_julgamento", "data_documento"])
