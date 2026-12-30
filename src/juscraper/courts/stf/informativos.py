"""Leitura da planilha dos Informativos do STF."""
from __future__ import annotations

from typing import TYPE_CHECKING

from juscraper.common.sob_demanda import pd
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.planilha import Celula, data_do_serial, ler_xlsx

if TYPE_CHECKING:
    from datetime import date

INFORMATIVOS_URL = (
    "https://www.stf.jus.br/arquivo/cms/informativoSTF/anexo/Informativo_Dados/Dados_InformativosSTF.xlsx"
)

_ABA = "dados"
# O cabeçalho da planilha e o nome da coluna na tabela. A coluna nova do STF sai com o nome dele.
_COLUNAS = {
    "Informativo": "informativo",
    "Classe Processo": "classe",
    "Número Processo": "numero",
    "Incidente Julgamento": "incidente_julgamento",
    "UF": "uf",
    "Observação": "observacao",
    "Data Julgamento": "data_julgamento",
    "Relator": "relator",
    "Redator Acórdão": "relator_acordao",
    "Órgão Julgador": "orgao_julgador",
    "Tipo Julgamento": "tipo_julgamento",
    "Situação Julgamento": "situacao_julgamento",
    "Título": "titulo",
    "Tese Julgado": "tese",
    "Resumo": "resumo",
    "Notícia": "noticia",
    "Ramo Direito": "ramo_direito",
    "Matéria": "materia",
    "Repercussão Geral": "repercussao_geral",
    "Tema RG": "tema_repercussao_geral",
    "Legislação": "legislacao",
    "ODS ONU 2030": "ods",
    "Covid-19": "covid_19",
    "Notícia completa": "noticia_completa",
}


def _data(valor: Celula) -> date | None:
    """O dia do julgamento: a planilha grava a meia-noite de Brasília em UTC (02:00 ou 03:00 do mesmo dia)."""
    return None if valor is None else data_do_serial(float(valor)).date()


def parse_informativos(conteudo: bytes) -> pd.DataFrame:
    """Uma linha por julgado, na ordem da planilha, com as colunas de :data:`_COLUNAS` e ``processo``.

    Raises:
        PaginaInesperadaError: A planilha veio sem a aba, sem linhas ou sem alguma das colunas.
        ValueError: O arquivo não é uma planilha inteira, ou um valor não é do tipo da coluna.
    """
    linhas = ler_xlsx(conteudo).get(_ABA) or [[]]
    cabecalho = [str(nome) for nome in linhas[0]]
    faltam = [nome for nome in _COLUNAS if nome not in cabecalho]
    if faltam or len(linhas) == 1:
        o_que = f"sem as colunas {', '.join(faltam)}" if faltam else "sem nenhum julgado"
        raise PaginaInesperadaError(
            f"STF: a planilha dos informativos veio {o_que}; o STF pode ter mudado o arquivo.",
            tribunal="STF", etapa="informativos", url=INFORMATIVOS_URL,
        )
    nomes = [_COLUNAS.get(nome, nome) for nome in cabecalho]
    # A linha acaba na última célula preenchida: completa com ``None``.
    julgados = [
        dict(zip(nomes, [*linha, *[None] * (len(nomes) - len(linha))], strict=True)) for linha in linhas[1:]
    ]
    processos = [
        None if None in (julgado["classe"], julgado["numero"]) else f"{julgado['classe']} {julgado['numero']}"
        for julgado in julgados
    ]
    datas = [_data(julgado["data_julgamento"]) or pd.NaT for julgado in julgados]
    df = pd.DataFrame(julgados, columns=nomes)
    df["data_julgamento"] = pd.Series(datas, index=df.index, dtype="object")
    # Sem o ``Int64``, a coluna com vazios sairia em ``float`` (o tema ``304.0``).
    df["tema_repercussao_geral"] = df["tema_repercussao_geral"].astype("Int64")
    df["numero"] = df["numero"].astype("Int64")
    df.insert(1, "processo", processos)
    return df
