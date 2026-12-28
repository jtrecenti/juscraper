"""Tabelas feitas do que ``listar_processos(mostrar_movs=True)`` já baixou, sem pedido novo."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from juscraper.common.sob_demanda import np, pd

from ...common.datas import ler_data_e_hora_iso
from .arvore_tpu import LUGARES, LugarNaArvore
from .movimentos import MOVIMENTOS_DE_JULGAMENTO
from .resultados import SEM_RESULTADO_PROPRIO, resultado_do_movimento

#: As colunas de :meth:`~.client.DatajudScraper.tabela_movimentos`, presentes também na tabela vazia.
COLUNAS_MOVIMENTOS = (
    "processo", "tribunal", "grau", "id", "data", "data_hora", "codigo", "movimento", "complementos",
    "orgao_julgador", "agente", "ramo",
)

#: As colunas de :meth:`~.client.DatajudScraper.tabela_resultados`, presentes também na tabela vazia.
COLUNAS_RESULTADOS = (
    "processo", "tribunal", "grau", "id", "resultado", "codigo", "movimento", "data", "data_hora",
    "orgao_julgador", "demais_resultados",
)

_FORA_DA_TABELA = LugarNaArvore()


def movimentos_de(processos: pd.DataFrame) -> Iterator[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """Cada linha de ``listar_processos``: o que identifica o registro e os movimentos dele, em ordem de data.

    Raises:
        ValueError: A tabela com processos e sem a coluna ``movimentos``.
        TypeError: ``movimentos`` em texto, como volta de um CSV.
    """
    if processos.empty:
        return
    if "movimentos" not in processos.columns:
        raise ValueError("A tabela não tem a coluna 'movimentos': use listar_processos(..., mostrar_movs=True).")
    chaves = [coluna for coluna in ("processo", "tribunal", "grau", "id") if coluna in processos.columns]
    registros = processos[chaves].to_dict("records")
    for registro, celula in zip(registros, processos["movimentos"].tolist(), strict=True):
        if isinstance(celula, str):
            raise TypeError(
                "A coluna 'movimentos' está em texto, como volta de um CSV ou do Excel. Use a tabela de "
                "listar_processos direto, ou guarde-a em pickle ou parquet."
            )
        # A célula sem movimentos vem vazia (``None`` ou ``NaN``); a do parquet, em ``ndarray``.
        movimentos = list(celula) if isinstance(celula, (list, np.ndarray)) else []
        # A API não os manda em ordem; o texto ISO, num formato só, ordena pelo instante. Os sem data vão para o fim,
        # e o código desempata os do mesmo instante, para a mesma coleta dar sempre a mesma tabela.
        yield (
            {str(chave): valor for chave, valor in registro.items()},
            sorted(movimentos, key=lambda m: (str(m.get("dataHora") or "9999"), m.get("codigo") or 0)),
        )


def _data_e_hora(movimento: dict[str, Any]) -> dict[str, Any]:
    """``data`` e ``data_hora`` do movimento, como o DataJud as grava.

    O ``Z`` do fim diz UTC, mas em 28/12/2026 323 de 324 julgamentos do TJES tinham a hora de Brasília que o
    portal mostra. Convertê-la tiraria três horas de todos e jogaria os da madrugada para a véspera.
    """
    texto = movimento.get("dataHora")
    dia, instante = ler_data_e_hora_iso(texto.removesuffix("Z") if isinstance(texto, str) else None)
    return {"data": dia, "data_hora": instante}


def _complementos(movimento: dict[str, Any]) -> str | None:
    """Os complementos num texto só (``"tipo_de_conclusao: para despacho"``), separados por ponto e vírgula."""
    itens = movimento.get("complementosTabelados")
    if itens is None:  # ``ndarray``, do parquet, não tem valor lógico
        return None
    return "; ".join(f"{item.get('descricao')}: {item.get('nome')}" for item in itens) or None


def linha_do_movimento(movimento: dict[str, Any]) -> dict[str, Any]:
    """As colunas do movimento; o nome vem da API e, na falta dele, da tabela do CNJ."""
    codigo: Any = movimento.get("codigo")
    lugar = LUGARES.get(codigo, _FORA_DA_TABELA)
    return {
        **_data_e_hora(movimento),
        "codigo": codigo,
        "movimento": (movimento.get("nome") or "").strip() or lugar.nome,
        "complementos": _complementos(movimento),
        "orgao_julgador": (movimento.get("orgaoJulgador") or {}).get("nome"),
        "agente": lugar.agente,
        "ramo": lugar.ramo,
    }


def tabela_movimentos(processos: pd.DataFrame) -> pd.DataFrame:
    """A tabela de :meth:`~.client.DatajudScraper.tabela_movimentos`."""
    # Uma lista por coluna, e não um ``dict`` por linha: são milhões de movimentos, e a memória cai à metade.
    colunas: dict[str, list[Any]] = {coluna: [] for coluna in COLUNAS_MOVIMENTOS}
    for registro, movimentos in movimentos_de(processos):
        for movimento in movimentos:
            linha = {**registro, **linha_do_movimento(movimento)}
            for coluna, valores in colunas.items():
                valores.append(linha.get(coluna))
    # ``Int64``: o movimento sem código faria os dos outros virarem ``float``.
    return pd.DataFrame(colunas).astype({"codigo": "Int64"})


def _principal(julgamentos: list[dict[str, Any]]) -> dict[str, Any]:
    """O julgamento que dá o resultado: o primeiro com categoria ou, sem nenhum, o primeiro que sobra."""
    candidatos = [julgamento for julgamento in julgamentos if julgamento["codigo"] not in SEM_RESULTADO_PROPRIO]
    com_categoria = (julgamento for julgamento in candidatos if resultado_do_movimento(julgamento["codigo"]))
    return next(com_categoria, candidatos[0] if candidatos else {})


def _resultado_do_registro(movimentos: list[dict[str, Any]]) -> dict[str, Any]:
    """O resultado de um registro e, em texto, os outros julgamentos dele; vazio sem movimento de julgamento."""
    julgamentos = [linha_do_movimento(m) for m in movimentos if m.get("codigo") in MOVIMENTOS_DE_JULGAMENTO]
    principal = _principal(julgamentos)
    demais = [
        f"{julgamento['data'] or 'sem data'} {julgamento['movimento']} ({julgamento['codigo']})"
        for julgamento in julgamentos
        if julgamento is not principal
    ]
    return {
        **principal,
        "resultado": resultado_do_movimento(principal.get("codigo")),
        "demais_resultados": "; ".join(demais) or None,
    }


def tabela_resultados(processos: pd.DataFrame) -> pd.DataFrame:
    """A tabela de :meth:`~.client.DatajudScraper.tabela_resultados`."""
    linhas = [
        {**registro, **_resultado_do_registro(movimentos)} for registro, movimentos in movimentos_de(processos)
    ]
    return pd.DataFrame(linhas, columns=list(COLUNAS_RESULTADOS)).astype({"codigo": "Int64"})
