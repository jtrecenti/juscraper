"""A busca de jurisprudência em vários tribunais numa chamada só, por trás de ``jus.cjsg``.

O raspador de cada sigla vem da fábrica que ``jus.cjsg`` passa (``jus.scraper``): a orquestração não
conhece o registro dos raspadores, que mora na fachada.
"""
from __future__ import annotations

import warnings
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, TypeVar, cast

import pandas as pd

from juscraper.core.base import _texto_ausente_como_none
from juscraper.core.exceptions import ColetaParcialError, causa_original
from juscraper.core.failures import descrever_erro, repetir_resolve
from juscraper.core.tabelas import COLUNA_DE_DATA, juntar_tabelas
from juscraper.utils.params import apply_input_pipeline_search

COLUNAS_COMUNS: tuple[str, ...] = (
    "tribunal",
    "processo",
    "data_julgamento",
    "data_publicacao",
    "classe",
    "assunto",
    "orgao_julgador",
    "relator",
    "ementa",
)
"""As colunas que abrem a tabela de ``jus.cjsg``, nesta ordem, presentes mesmo quando nenhum tribunal as traz."""

_T = TypeVar("_T")

Resultado = tuple[str, object]
"""O resultado de um tribunal pela sigla; o do que falhou no meio é o ``ColetaParcialError``, lido em ``.resultado``."""

Falha = tuple[str, str, Exception]
"""A falha de um tribunal: a sigla, a descrição do erro para a mensagem e o erro."""


def cjsg_em_varios(
    fabrica: Callable[[str], Any],
    tribunais: str | Iterable[str],
    pesquisa: str,
    retomada: str | Path | None,
    **filtros: object,
) -> pd.DataFrame:
    """O corpo de ``jus.cjsg``, que documenta o comportamento.

    ``filtros`` são os filtros comuns informados (``paginas`` e as datas), repassados ao
    ``cjsg`` de cada tribunal; ``retomada`` vai a cada um como a subpasta com a sigla dele.
    """
    raspadores = _raspadores(fabrica, tribunais)
    _recusar_filtros_que_faltam(raspadores, filtros)
    _conferir_nos_schemas(raspadores, pesquisa, retomada, filtros)

    tabelas, falhas = um_tribunal_por_vez(
        "jus.cjsg()", raspadores, lambda sigla, raspador: raspador.cjsg(pesquisa, **filtros, **pasta(retomada, sigla))
    )
    if not falhas:
        return _juntar(tabelas)
    raise falha_parcial("jus.cjsg()", tabelas, falhas, retomada, lambda: _juntar(tabelas)) from falhas[0][2]


def um_tribunal_por_vez(
    rotulo: str, raspadores: dict[str, Any], coletar: Callable[[str, Any], object]
) -> tuple[list[Resultado], list[Falha]]:
    """Chama ``coletar(sigla, raspador)`` de cada tribunal, na ordem, e guarda o que cada um deu.

    A falha de um tribunal não descarta os outros: vai para a lista das falhas, com
    a sigla numa nota, e o ``ColetaParcialError`` entra também nos resultados, com o parcial.
    """
    resultados: list[Resultado] = []
    falhas: list[Falha] = []
    for sigla, raspador in raspadores.items():
        try:
            resultados.append((sigla, coletar(sigla, raspador)))
        except Exception as erro:  # noqa: BLE001 - a falha de um tribunal não descarta os outros; sobe no fim
            falhas.append((sigla, descrever_erro(erro), erro))
            erro.add_note(f"{rotulo}: falha no {sigla}.")
            if isinstance(erro, ColetaParcialError):
                resultados.append((sigla, erro))
        finally:
            fechar(raspador)
    return resultados, falhas


def fechar(raspador: object) -> None:
    """Fecha o raspador (a sessão; o Chrome da máquina, que o TJGO e o TSE guardam até ``close()``)."""
    if callable(fecha := getattr(raspador, "close", None)):
        fecha()


def pasta(retomada: str | Path | None, sigla: str) -> dict[str, Path]:
    """O ``retomada`` do tribunal: a subpasta com a sigla dele, ou nada sem ``retomada``."""
    return {"retomada": Path(retomada) / sigla.lower()} if retomada is not None else {}


def _raspadores(fabrica: Callable[[str], Any], tribunais: str | Iterable[str]) -> dict[str, Any]:
    """Os raspadores das siglas, pela sigla em maiúsculas, sem repetição e na ordem pedida."""
    siglas = [tribunais] if isinstance(tribunais, str) else list(tribunais)
    if not siglas:
        raise TypeError("jus.cjsg(): informe ao menos um tribunal em 'tribunais'.")
    if not all(isinstance(sigla, str) for sigla in siglas):
        raise TypeError(f"jus.cjsg(): 'tribunais' recebe siglas em texto, como 'tjsp', não {siglas!r}.")
    raspadores: dict[str, Any] = {}
    erros: list[str] = []
    for sigla in dict.fromkeys(sigla.strip().lower() for sigla in siglas):
        try:
            raspador = fabrica(sigla)
        except ValueError as erro:
            erros.append(str(erro))
            continue
        if not callable(getattr(raspador, "cjsg", None)):
            alternativa = (
                f" A busca de jurisprudência dele é jus.scraper({sigla!r}).listar_decisoes()."
                if hasattr(raspador, "listar_decisoes")
                else ""
            )
            erros.append(f"{sigla.upper()} não tem cjsg.{alternativa}")
            continue
        raspadores[sigla.upper()] = raspador
    if erros:
        raise ValueError("jus.cjsg(): " + " ".join(erros))
    return raspadores


def _recusar_filtros_que_faltam(raspadores: dict[str, Any], filtros: dict[str, object]) -> None:
    """``ValueError`` com os tribunais cujo schema do ``cjsg`` não tem algum dos ``filtros``."""
    faltas = []
    for nome in filtros:
        sem = [sigla for sigla, raspador in raspadores.items() if nome not in type(raspador).INPUT_CJSG.model_fields]
        if sem:
            faltas.append(f"{nome} ({', '.join(sem)})")
    if faltas:
        raise ValueError(
            "jus.cjsg(): filtro que algum tribunal pedido não tem: "
            + "; ".join(faltas)
            + ". Tire o filtro ou esses tribunais da lista; nenhum pedido foi feito."
        )


def _conferir_nos_schemas(
    raspadores: dict[str, Any], pesquisa: str, retomada: str | Path | None, filtros: dict[str, object]
) -> None:
    """Valida a chamada pelo schema do ``cjsg`` de cada tribunal e junta as recusas num ``ValueError``.

    Os avisos do schema ficam para a chamada de cada tribunal, que os repete.
    """
    recusas = []
    datas = {nome: valor for nome, valor in filtros.items() if nome != "paginas"}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for sigla, raspador in raspadores.items():
            try:
                apply_input_pipeline_search(
                    type(raspador).INPUT_CJSG,
                    f"jus.cjsg() no {sigla}",
                    pesquisa=pesquisa,
                    paginas=filtros.get("paginas"),
                    kwargs={**datas, **pasta(retomada, sigla)},
                    conferir_pesquisa=True,
                )
            except (TypeError, ValueError) as erro:
                recusas.append(f"- {sigla}: {erro}")
    if recusas:
        raise ValueError("jus.cjsg(): a chamada foi recusada antes de qualquer pedido:\n" + "\n".join(recusas))


def com_tribunal(tabela: pd.DataFrame, sigla: str) -> pd.DataFrame:
    """A tabela com a coluna ``tribunal``, reservada à sigla, na frente, no lugar da que a tabela traga."""
    tabela = tabela.drop(columns="tribunal", errors="ignore")
    tabela.insert(0, "tribunal", sigla)
    return tabela


def juntar_com_colunas(tabelas: Iterable[pd.DataFrame], comuns: Iterable[str]) -> pd.DataFrame:
    """Junta as tabelas com ``comuns`` na frente, presentes mesmo quando nenhuma tabela as traz.

    Seguem as demais colunas, na ordem em que aparecem, vazias nas linhas das tabelas sem elas.
    """
    tabelas = list(tabelas)
    colunas = list(dict.fromkeys([*comuns, *(coluna for tabela in tabelas for coluna in tabela.columns)]))
    junta = juntar_tabelas(tabelas, pd.DataFrame())
    for coluna in colunas:
        if coluna not in junta.columns:
            # Coluna que só as tabelas vazias trazem: o ausente da de datas é ``NaT`` ("Datas na saída").
            vazio = pd.NaT if COLUNA_DE_DATA.fullmatch(coluna) else None
            junta[coluna] = pd.Series([vazio] * len(junta), index=junta.index, dtype=object)
    return _texto_ausente_como_none(junta[colunas])


def _juntar(tabelas: list[Resultado]) -> pd.DataFrame:
    """Junta as tabelas com a coluna ``tribunal`` e :data:`COLUNAS_COMUNS` na frente, presentes mesmo vazias."""
    return juntar_com_colunas(
        (com_tribunal(lido("jus.cjsg()", tabela, pd.DataFrame), sigla) for sigla, tabela in tabelas), COLUNAS_COMUNS
    )


def lido(rotulo: str, resultado: object, vazio: Callable[[], _T]) -> _T:
    """O resultado de um tribunal; no que falhou no meio (o ``ColetaParcialError``), o parcial dele.

    A leitura do parcial que falha (a pasta da retomada apagada) dá ``vazio()``: a falha da leitura de um
    tribunal não leva os resultados dos outros; ela fica numa nota do erro dele.
    """
    if not isinstance(resultado, ColetaParcialError):
        return cast("_T", resultado)
    try:
        return cast("_T", resultado.resultado)
    except Exception as falha:  # noqa: BLE001 - a leitura do parcial de um tribunal não derruba os outros
        resultado.add_note(f"{rotulo}: o parcial deste tribunal não pôde ser lido: {descrever_erro(falha)}.")
        return vazio()


def falha_parcial(
    rotulo: str,
    resultados: list[Resultado],
    falhas: list[Falha],
    retomada: str | Path | None,
    juntar: Callable[[], pd.DataFrame],
) -> ColetaParcialError:
    """O ``ColetaParcialError`` com a junção do coletado (``juntar()``), lida no primeiro acesso a ``resultado``."""
    falharam = "; ".join(f"{sigla}: {descricao}" for sigla, descricao, _ in falhas)
    deram_certo = [sigla for sigla, resultado in resultados if not isinstance(resultado, ColetaParcialError)]
    parciais = [sigla for sigla, resultado in resultados if isinstance(resultado, ColetaParcialError)]
    partes = [f"completos: {', '.join(deram_certo)}"] if deram_certo else []
    if parciais:
        partes.append(f"o parcial de {', '.join(parciais)}")
    traz = f".resultado traz {' e '.join(partes)}" if partes else "nenhum tribunal deu dados a .resultado"
    definitivas = [sigla for sigla, _, erro in falhas if not repetir_resolve(causa_original(erro))]
    dicas = []
    if retomada is not None and len(definitivas) < len(falhas):
        dicas.append("Repetida com a mesma retomada, a chamada baixa só o que falta.")
    if definitivas:
        dicas.append(f"A falha de {', '.join(definitivas)} não se resolve repetindo a mesma chamada.")
    return ColetaParcialError(
        " ".join([f"{rotulo}: falhou {falharam}. {traz}.", *dicas]),
        resultado=juntar,
        falhas=[(None, None, erro) for _, _, erro in falhas],
    )
