"""Leitura das respostas do ComunicaCNJ."""
from __future__ import annotations

from typing import Any

from juscraper.common.sob_demanda import pd

from ...common.cnj import format_cnj
from ...common.texto import normalizar_texto
from ...core.corpo_json import RespostaComJson, corpo_json
from ...core.tabelas import coerce_iso_date_columns, tabela
from ...utils.pagination import RespostaJson

#: Onde a resposta decodificada por :func:`ler_resposta` traz a contagem, as comunicações e o ``id`` de cada uma.
RESPOSTA = RespostaJson(("count",), ("items",), "id")


def ler_resposta(response: RespostaComJson) -> object:
    """Decodifica o corpo JSON, com o ``itens`` antigo lido como ``items``; ``None`` se o corpo não é JSON."""
    dados = corpo_json(response)
    if isinstance(dados, dict) and dados.get("items") is None and "itens" in dados:
        return {**dados, "items": dados["itens"]}
    return dados


def parse_items(dados: object) -> list[dict[str, Any]]:
    """As comunicações da resposta, lidas por :func:`_comunicacao` em cópias: ``dados`` não muda."""
    return [_comunicacao(item) for item in RESPOSTA.lista(dados) or []]


#: Chaves da API que saem com o nome das buscas dos tribunais, para a junção (#12). Os códigos
#: (``codigoClasse``, ``idOrgao``) e as demais chaves passam como vieram.
_RENOMEAR = {"numero_processo": "processo", "nomeClasse": "classe", "nomeOrgao": "orgao_julgador"}


def _comunicacao(item: dict[str, Any]) -> dict[str, Any]:
    """O item com o ``texto`` normalizado e as chaves de :data:`_RENOMEAR` renomeadas, o número no formato CNJ.

    A API manda só os 20 dígitos; o número que não tem 20 dígitos sai como veio.
    """
    linha = {_RENOMEAR.get(chave, chave): valor for chave, valor in item.items()}
    if "processo" in linha:
        linha["processo"] = format_cnj(linha["processo"], strict=False)
    if "texto" in linha:
        linha["texto"] = normalizar_texto(linha["texto"])
    return linha


#: Colunas da busca sem resultado: a coluna garantida de ``OutputListarComunicacoesComunicaCNJ``.
COLUNAS_BUSCA_VAZIA = ["processo"]


def tabela_de_comunicacoes(respostas: list[object]) -> pd.DataFrame:
    """Uma linha por comunicação, na ordem das páginas; sem resultado, as colunas de :data:`COLUNAS_BUSCA_VAZIA`.

    ``data_disponibilizacao`` (``AAAA-MM-DD`` na API) sai em ``date``.
    """
    linhas = tabela([item for dados in respostas for item in parse_items(dados)], COLUNAS_BUSCA_VAZIA)
    return coerce_iso_date_columns(linhas, ["data_disponibilizacao"])
