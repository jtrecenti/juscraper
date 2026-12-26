"""Linhas e tabelas de :meth:`JusbrScraper.cpopg` e :meth:`JusbrScraper.download_documents`, sem pedido HTTP.

Só o :mod:`juscraper.aggregators.jusbr.client` as usa.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Hashable, Mapping, Sequence
from itertools import chain, groupby
from typing import Any

from juscraper.common.sob_demanda import pd

from ...common.celula import texto_da_celula
from ...common.cnj import clean_cnj, cnj_formatado
from ...common.texto import clean_document_text
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_NAO_ENCONTRADO,
    falhas_de_documentos,
    nao_encontrado_pelo_status,
)
from ...core.tabelas import colunas_na_ordem
from .parse import documentos_do_detalhe, uuid_do_documento

logger = logging.getLogger(__name__)

_STATUS_NAO_ENCONTRADO = 'Nao encontrado na lista inicial'

_COLUNAS_DOCUMENTO = (
    'processo', 'grau', 'idDocumento', 'idCodex', 'sequencia', 'descricao', 'nome',
    'tipoDocumento', 'tipo', 'dataHoraJuntada', 'dataJuntada', 'nivelSigilo',
    'hrefTexto', 'hrefBinario', 'texto', '_raw_text_api', '_raw_binary_api', COLUNA_MOTIVO_FALHA,
)
"""As colunas fixas de ``download_documents``, na ordem da saída; as do metadado da peça vêm depois."""


def linha_cpopg(cnj: object, status_consulta: str, motivo: str | None = None, **extras: Any) -> dict[str, Any]:
    """A linha do CNJ sem os detalhes do processo: a da falha ou :func:`linha_nao_encontrada`.

    ``extras`` entram entre ``processo_pesquisado`` e ``status_consulta``. ``processo`` sai no formato
    CNJ; ``processo_pesquisado``, como foi pedido (só os dígitos, ou a entrada inválida como veio).
    """
    return {
        'processo': cnj_formatado(cnj), 'processo_pesquisado': cnj, **extras,
        'status_consulta': status_consulta, COLUNA_MOTIVO_FALHA: motivo,
    }


def linha_nao_encontrada(cnj: str) -> dict[str, Any]:
    """A linha do CNJ que a listagem não achou."""
    return linha_cpopg(cnj, _STATUS_NAO_ENCONTRADO, MOTIVO_NAO_ENCONTRADO)


def sem_detalhes(tabela: pd.DataFrame) -> bool:
    """Se nenhuma linha do CNJ tem os detalhes de um processo: só a de :func:`linha_cpopg` tem ``status_consulta``.

    É o ``sem_dados`` de :class:`~juscraper.utils.consulta_em_lote.LoteDeItens` do ``cpopg``.
    """
    return "status_consulta" in tabela.columns and bool(tabela["status_consulta"].notna().all())


def tabela_cpopg(linhas: list[dict[str, Any]] | pd.DataFrame) -> pd.DataFrame:
    """O DataFrame do ``cpopg``, com ``processo_pesquisado`` na primeira coluna; sem linha, ``processo`` e o motivo."""
    if len(linhas) == 0:
        # As colunas que toda linha traz, de sucesso ou de fallback.
        return pd.DataFrame(columns=['processo', COLUNA_MOTIVO_FALHA])
    return colunas_na_ordem(pd.DataFrame(linhas), ['processo_pesquisado'])


def tabela_cpopg_da_pasta(lida: pd.DataFrame) -> pd.DataFrame:
    """A tabela da pasta da retomada; o processo ausente que a 0.7.0 gravou sem motivo sai ``nao_encontrado``."""
    return nao_encontrado_pelo_status(tabela_cpopg(lida), _STATUS_NAO_ENCONTRADO)


def tabela_documentos(rows: list[dict[str, Any]] | pd.DataFrame) -> pd.DataFrame:
    """O DataFrame de ``download_documents``: as colunas fixas, depois as do metadado em ordem alfabética.

    A ordem é a mesma com ou sem linhas.
    """
    if len(rows) == 0:
        logger.info("Nenhum documento foi baixado ou processado.")
    dataframe = pd.DataFrame(rows)
    for column in _COLUNAS_DOCUMENTO:
        if column not in dataframe.columns:
            dataframe[column] = None
    extras = sorted(set(dataframe.columns).difference(_COLUNAS_DOCUMENTO))
    dataframe = dataframe[[*_COLUNAS_DOCUMENTO, *extras]]
    logger.info("Download de documentos finalizado. Total de linhas de documentos: %d.", len(dataframe))
    return dataframe


def linha_documento(
    metadado: dict[str, Any],
    numero_processo: str,
    *,
    raw_text: str | None = None,
    raw_binary: bytes | None = None,
    motivo: str | None = None,
) -> dict[str, Any]:
    """Linha de ``download_documents``: o metadado, o número no formato CNJ, os textos, o binário e o motivo."""
    return {
        **metadado,
        'processo': cnj_formatado(numero_processo),
        'texto': clean_document_text(raw_text),
        '_raw_text_api': raw_text,
        '_raw_binary_api': raw_binary,
        COLUNA_MOTIVO_FALHA: motivo,
    }


def coluna_que_falta(linha: Mapping[str, Any] | pd.Series) -> str | None:
    """A coluna sem a qual ``download_documents`` pula a linha de ``base_df``; ``None`` na linha que serve."""
    if not texto_da_celula(linha.get('numeroProcesso')):
        return 'numeroProcesso'
    return None if isinstance(linha.get('detalhes'), dict) else 'detalhes'


def processo_da_linha(row: pd.Series) -> str | None:
    """O ``numeroProcesso`` limpo de uma linha de ``download_documents``, que junta as linhas seguidas do processo."""
    numero_processo = texto_da_celula(row.get('numeroProcesso'))
    return clean_cnj(numero_processo) if numero_processo else None


def falhas_do_download(linhas: pd.DataFrame | Sequence[Mapping[str, Any]]) -> list[str]:
    """As entradas do aviso de ``download_documents`` lidas da tabela (a da pasta da retomada) ou das linhas.

    As linhas são as dos documentos sem pedido, que entram na lista montada
    durante o laço. O documento sai como na entrada do documento consultado
    (:func:`~juscraper.core.failures.falhas_de_documentos`).
    """
    return falhas_de_documentos(linhas, lambda linha: linha.get('processo'), uuid_do_documento)


DocumentosDoProcesso = list[tuple[str, dict[str, Any]]]
"""O item do lote de ``download_documents``: o ``numeroProcesso`` e o metadado de cada documento a baixar."""


def documentos_da_linha(index: Hashable, row: pd.Series) -> DocumentosDoProcesso:
    """Os documentos com uuid da linha; a linha sem ``numeroProcesso`` ou sem ``detalhes`` não dá documento."""
    numero_processo = texto_da_celula(row.get('numeroProcesso'))
    coluna = coluna_que_falta(row)
    if coluna or not numero_processo:
        logger.info("Linha %s de base_df sem '%s' utilizável: pulada.", index, coluna)
        return []
    documentos: DocumentosDoProcesso = []
    for metadado in documentos_do_detalhe(row['detalhes'], numero_processo):
        if uuid_do_documento(metadado):
            documentos.append((numero_processo, metadado))
        else:
            logger.warning(
                "Documento sem UUID extraível em hrefTexto nem hrefBinario para o processo %s. Metadados: %s",
                numero_processo, str(metadado)[:200],
            )
    return documentos


def documentos_por_processo(base_df: pd.DataFrame, max_docs_per_process: int | None) -> list[DocumentosDoProcesso]:
    """Os documentos a baixar de cada processo, um item por grupo de linhas seguidas dele, com o limite aplicado.

    Escolhidos antes do primeiro pedido, são os mesmos no processo consultado e no que o encerramento do lote
    deixou sem pedido, e o limite conta também os do processo que a pasta da retomada já tem. O processo que
    aparece em mais de uma linha tem cada documento uma vez.
    """
    escolhidos: defaultdict[str | None, set[str | None]] = defaultdict(set)
    itens: list[DocumentosDoProcesso] = []
    for processo, grupo in groupby(base_df.iterrows(), key=lambda par: processo_da_linha(par[1])):
        uuids = escolhidos[processo]
        item: DocumentosDoProcesso = []
        for numero_processo, metadado in chain.from_iterable(documentos_da_linha(*par) for par in grupo):
            uuid = uuid_do_documento(metadado)
            if uuid in uuids:
                continue
            if max_docs_per_process is not None and len(uuids) >= max_docs_per_process:
                logger.info("Limite de %d documentos atingido para o processo %s.", max_docs_per_process, processo)
                break
            uuids.add(uuid)
            item.append((numero_processo, metadado))
        itens.append(item)
    return itens


def documentos_sem_pedido(item: DocumentosDoProcesso, motivo: str | None) -> list[dict[str, Any]]:
    """As linhas dos documentos do processo que o encerramento do lote deixou sem pedido, com o motivo.

    A peça sem ``arquivo``, que não seria pedida, sai sem motivo, como no processo consultado.
    """
    return [
        linha_documento(metadado, numero_processo, motivo=motivo if metadado.get('arquivo') else None)
        for numero_processo, metadado in item
    ]
