"""Leitura dos espelhos de acórdãos e do catálogo dos dados abertos do STJ."""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from juscraper.common.datas import ler_data_br, ler_data_iso
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import normalizar_texto
from juscraper.core.tabelas import tabela

# Os campos do espelho que passam com outro nome e sem outra mudança. ``numeroDocumento`` e ``classePadronizada``,
# que só os arquivos reeditados em 2026 trazem, vêm sempre vazios e ficam de fora.
_RENOMEAR = {
    "numeroRegistro": "numero_registro",
    "ementa": "ementa",
    "decisao": "decisao",
    "informacoesComplementares": "informacoes_complementares",
    "termosAuxiliares": "termos_auxiliares",
    "teseJuridica": "tese_juridica",
    "tema": "tema",
    "notas": "notas",
    "jurisprudenciaCitada": "jurisprudencia_citada",
    "referenciasLegislativas": "referencias_legislativas",
    "acordaosSimilares": "acordaos_similares",
    "dataPublicacao": "publicacao",
}

COLUNAS = [
    "processo", "classe", "numero_registro", "relator", "orgao_julgador", "data_julgamento", "data_publicacao",
    "tipo_decisao", "ementa", "decisao", "informacoes_complementares", "termos_auxiliares", "tese_juridica", "tema",
    "notas", "jurisprudencia_citada", "referencias_legislativas", "acordaos_similares", "descricao_classe",
    "publicacao", "id_espelho",
]

CAMPOS_DA_PESQUISA = (
    "ementa", "decisao", "informacoes_complementares", "termos_auxiliares", "tese_juridica", "tema", "notas",
    "jurisprudencia_citada",
)
"""As colunas em que ``pesquisa`` procura."""

# "DJE        DATA:12/06/2020"; "REPDJE     DATA:01/02/2010\nDJE        DATA:03/12/2009", com a republicação.
_PUBLICACAO = re.compile(r"^\s*(\w+)\s+DATA:(\d{2}/\d{2}/\d{4})", re.MULTILINE)


def _em_linha(texto: str | None) -> str | None:
    """O nome sem o fim de linha e os espaços dobrados que parte dos arquivos traz."""
    return " ".join(texto.split()) or None if texto else None


def _data_publicacao(publicacao: str | None) -> object:
    """A data da publicação original (``DJ``, ``DJE`` ou ``DJEN``) ou, sem ela, a da republicação."""
    datas = _PUBLICACAO.findall(publicacao or "")
    originais = [data for diario, data in datas if not diario.upper().startswith("REP")]
    achada = next(iter(originais or [data for _, data in datas]), None)
    return ler_data_br(achada)


def linha_do_espelho(espelho: dict[str, Any]) -> dict[str, Any]:
    """Uma linha de :data:`COLUNAS` para o registro do arquivo do STJ."""
    classe, dia = _em_linha(espelho["siglaClasse"]), str(espelho.get("dataDecisao") or "")
    return {
        **{coluna: espelho.get(campo) for campo, coluna in _RENOMEAR.items()},
        "processo": _em_linha(f"{classe or ''} {espelho['numeroProcesso'] or ''}"),
        "classe": classe,
        "descricao_classe": _em_linha(espelho.get("descricaoClasse")),
        "relator": _em_linha(espelho.get("ministroRelator")),
        "orgao_julgador": _em_linha(espelho.get("nomeOrgaoJulgador")),
        "data_julgamento": ler_data_iso(f"{dia[:4]}-{dia[4:6]}-{dia[6:]}"),
        "data_publicacao": _data_publicacao(espelho.get("dataPublicacao")),
        "tipo_decisao": "acordao" if espelho.get("tipoDeDecisao") == "ACÓRDÃO" else None,
        # Uns arquivos preenchem o id com zeros à esquerda ("000350478"), outros não.
        "id_espelho": str(espelho["id"]).lstrip("0"),
    }


def texto_da_pesquisa(linha: dict[str, Any]) -> str:
    """O texto da linha em que ``pesquisa`` procura, sem os caracteres invisíveis que partem palavras."""
    return normalizar_texto("\n".join(filter(None, (linha[campo] for campo in CAMPOS_DA_PESQUISA))))


def tabela_de_espelhos(espelhos: Iterable[dict[str, Any]]) -> pd.DataFrame:
    """A tabela do ``listar_decisoes``, do julgamento mais recente ao mais antigo."""
    linhas = sorted(
        map(linha_do_espelho, espelhos),
        key=lambda linha: (str(linha["data_julgamento"] or ""), int(linha["id_espelho"])),
        reverse=True,
    )
    return tabela(linhas, COLUNAS)[COLUNAS]
