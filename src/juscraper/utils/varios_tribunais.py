"""A mesma busca em vários tribunais numa chamada só, por trás de ``jus.cjsg`` e ``jus.cjpg``.

O raspador de cada sigla vem da fábrica que a fachada passa (``jus.scraper``), e as siglas de ``"todos"``
também: a orquestração não conhece o registro dos raspadores, que mora na fachada.
"""
from __future__ import annotations

import warnings
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Literal, NamedTuple

import pandas as pd
from pydantic import BaseModel

from juscraper.common.avisos import avisar
from juscraper.core.base import _texto_ausente_como_none
from juscraper.core.exceptions import ColetaParcialError, causa_original
from juscraper.core.failures import descrever_erro, repetir_resolve
from juscraper.core.tabelas import COLUNA_DE_DATA, juntar_tabelas
from juscraper.utils.params import apply_input_pipeline_search

Metodo = Literal["cjsg", "cjpg"]
"""A busca que ``jus.cjsg`` e ``jus.cjpg`` fazem em cada tribunal: o método do raspador com esse nome."""

COLUNAS_COMUNS: dict[Metodo, tuple[str, ...]] = {
    "cjsg": (
        "tribunal",
        "processo",
        "data_julgamento",
        "data_publicacao",
        "classe",
        "assunto",
        "orgao_julgador",
        "relator",
        "ementa",
    ),
    "cjpg": (
        "tribunal",
        "processo",
        "data_julgamento",
        "classe",
        "assunto",
        "orgao_julgador",
        "relator",
        "comarca",
        "inteiro_teor",
    ),
}
"""As colunas que abrem a tabela de cada método, nesta ordem, presentes mesmo quando nenhum tribunal as traz."""

TODOS = "todos"
"""O valor de ``tribunais`` que pede todos os raspadores com o método."""


class Registro(NamedTuple):
    """Os raspadores da fachada: a fábrica (``jus.scraper``), as siglas de todos e a classe de cada sigla."""

    fabrica: Callable[[str], Any]
    siglas: tuple[str, ...]
    classe: Callable[[str], type]


_Tabela = tuple[str, pd.DataFrame | ColetaParcialError]
"""A tabela de um tribunal pela sigla; a do tribunal que falhou no meio é o erro, lido em ``.resultado``."""

_Falha = tuple[str, str, Exception]
"""A falha de um tribunal: a sigla, a descrição do erro para a mensagem e o erro."""


def buscar_em_varios(
    metodo: Metodo,
    registro: Registro,
    tribunais: str | Iterable[str],
    pesquisa: str,
    retomada: str | Path | None,
    **filtros: object,
) -> pd.DataFrame:
    """O corpo de ``jus.cjsg`` e ``jus.cjpg``, que documentam o comportamento.

    ``filtros`` são os filtros comuns informados (``paginas`` e as datas), repassados ao ``metodo`` de
    cada tribunal; ``retomada`` vai a cada um como a subpasta com a sigla dele. A chamada é conferida
    pelas classes, e o raspador de cada tribunal só é criado na vez dele.
    """
    todos = isinstance(tribunais, str) and tribunais.strip().lower() == TODOS
    classes = _todas(metodo, registro) if todos else _classes(metodo, registro.classe, tribunais)
    _filtros_que_faltam(metodo, classes, filtros, todos=todos)
    recusas = _conferir_nos_schemas(metodo, classes, pesquisa, retomada, filtros)
    _recusas_dos_schemas(metodo, recusas, classes, todos=todos)

    tabelas: list[_Tabela] = []
    falhas: list[_Falha] = []
    for sigla in classes:
        raspador = None
        try:
            raspador = registro.fabrica(sigla.lower())
            tabelas.append((sigla, getattr(raspador, metodo)(pesquisa, **filtros, **_pasta(retomada, sigla))))
        except Exception as erro:  # noqa: BLE001 - a falha de um tribunal não descarta os outros; sobe no fim
            falhas.append((sigla, descrever_erro(erro), erro))
            erro.add_note(f"jus.{metodo}(): falha no {sigla}.")
            if isinstance(erro, ColetaParcialError):
                tabelas.append((sigla, erro))
        finally:
            # O raspador que abre o Chrome da máquina (TJGO, TSE) o guarda até ``close()``: fecha na vez seguinte.
            if callable(fechar := getattr(raspador, "close", None)):
                fechar()
    if not falhas:
        return _juntar(metodo, tabelas)
    raise _falha_parcial(metodo, tabelas, falhas, retomada) from falhas[0][2]


def _pasta(retomada: str | Path | None, sigla: str) -> dict[str, Path]:
    """O ``retomada`` do tribunal: a subpasta com a sigla dele, ou nada sem ``retomada``."""
    return {"retomada": Path(retomada) / sigla.lower()} if retomada is not None else {}


def _tem(classe: type, metodo: Metodo) -> bool:
    return callable(getattr(classe, metodo, None))


def _guarda_o_chrome(classe: type) -> bool:
    """O raspador que pode guardar o Chrome da máquina tem ``close()`` (TJGO, TSE, TJMS)."""
    return callable(getattr(classe, "close", None))


def _todas(metodo: Metodo, registro: Registro) -> dict[str, type]:
    """As classes do registro com o ``metodo``, pela sigla em maiúsculas.

    Na ordem do registro, com as que podem abrir o Chrome no fim: numa coleta longa, a janela que pede
    atenção não segura os outros tribunais.
    """
    classes = {sigla.upper(): registro.classe(sigla) for sigla in registro.siglas}
    com_o_metodo = [sigla for sigla, classe in classes.items() if _tem(classe, metodo)]
    return {sigla: classes[sigla] for sigla in sorted(com_o_metodo, key=lambda sigla: _guarda_o_chrome(classes[sigla]))}


def _classes(metodo: Metodo, classe: Callable[[str], type], tribunais: str | Iterable[str]) -> dict[str, type]:
    """As classes das siglas, pela sigla em maiúsculas, sem repetição e na ordem pedida."""
    siglas = [tribunais] if isinstance(tribunais, str) else list(tribunais)
    if not siglas:
        raise TypeError(f"jus.{metodo}(): informe ao menos um tribunal em 'tribunais'.")
    if not all(isinstance(sigla, str) for sigla in siglas):
        raise TypeError(f"jus.{metodo}(): 'tribunais' recebe siglas em texto, como 'tjsp', não {siglas!r}.")
    classes: dict[str, type] = {}
    erros: list[str] = []
    for sigla in dict.fromkeys(sigla.strip().lower() for sigla in siglas):
        try:
            classes[sigla.upper()] = _classe(metodo, classe, sigla)
        except ValueError as erro:
            erros.append(str(erro))
    if erros:
        raise ValueError(f"jus.{metodo}(): " + " ".join(erros))
    return classes


def _classe(metodo: Metodo, classe: Callable[[str], type], sigla: str) -> type:
    """A classe da sigla, ou ``ValueError`` com o motivo: sigla desconhecida, ``"todos"`` na lista ou sem o método."""
    if sigla == TODOS:
        raise ValueError(f"'{TODOS}' vale sozinho, em texto: jus.{metodo}('{TODOS}', ...).")
    encontrada = classe(sigla)
    if not _tem(encontrada, metodo):
        alternativa = (
            f" A busca de jurisprudência dele é jus.scraper({sigla!r}).listar_decisoes()."
            if metodo == "cjsg" and hasattr(encontrada, "listar_decisoes")
            else ""
        )
        raise ValueError(f"{sigla.upper()} não tem {metodo}.{alternativa}")
    return encontrada


def _schema(metodo: Metodo, classe: type) -> type[BaseModel]:
    """O schema de entrada do ``metodo`` no raspador: ``INPUT_CJSG`` ou ``INPUT_CJPG``."""
    schema: type[BaseModel] = getattr(classe, f"INPUT_{metodo.upper()}")
    return schema


def _tirar_com_aviso(metodo: Metodo, classes: dict[str, type], siglas: Iterable[str], motivo: str) -> None:
    """Com ``"todos"``, tira de ``classes`` os tribunais que recusam a chamada e diz quais e por quê."""
    for sigla in set(siglas):
        del classes[sigla]
    avisar(f"jus.{metodo}('{TODOS}'): ficam de fora {motivo}")


def _filtros_que_faltam(metodo: Metodo, classes: dict[str, type], filtros: dict[str, object], *, todos: bool) -> None:
    """Os tribunais cujo schema não tem algum dos ``filtros``: ``ValueError`` na lista, aviso com ``"todos"``.

    Com ``"todos"``, eles saem de ``classes``, e um ``UserWarning`` diz quais e por quê; o ``ValueError``
    vale também com ``"todos"`` quando nenhum tribunal tem os filtros.
    """
    faltas: dict[str, list[str]] = {}
    for nome in filtros:
        for sigla, classe in classes.items():
            if nome not in _schema(metodo, classe).model_fields:
                faltas.setdefault(nome, []).append(sigla)
    if not faltas:
        return
    descricao = "; ".join(f"{nome} ({', '.join(siglas)})" for nome, siglas in faltas.items())
    sem = {sigla for siglas in faltas.values() for sigla in siglas}
    if not todos or sem == set(classes):
        raise ValueError(
            f"jus.{metodo}(): filtro que algum tribunal pedido não tem: {descricao}. "
            "Tire o filtro ou esses tribunais da lista; nenhum pedido foi feito."
        )
    _tirar_com_aviso(metodo, classes, sem, f"os tribunais sem o filtro: {descricao}.")


def _conferir_nos_schemas(
    metodo: Metodo,
    classes: dict[str, type],
    pesquisa: str,
    retomada: str | Path | None,
    filtros: dict[str, object],
) -> dict[str, str]:
    """Valida a chamada pelo schema do ``metodo`` de cada tribunal e devolve as recusas, pela sigla.

    Os avisos do schema ficam para a chamada de cada tribunal, que os repete.
    """
    recusas: dict[str, str] = {}
    datas = {nome: valor for nome, valor in filtros.items() if nome != "paginas"}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for sigla, classe in classes.items():
            try:
                apply_input_pipeline_search(
                    _schema(metodo, classe),
                    f"jus.{metodo}() no {sigla}",
                    pesquisa=pesquisa,
                    paginas=filtros.get("paginas"),
                    kwargs={**datas, **_pasta(retomada, sigla)},
                    conferir_pesquisa=True,
                )
            except (TypeError, ValueError) as erro:
                recusas[sigla] = f"- {sigla}: {erro}"
    return recusas


def _recusas_dos_schemas(metodo: Metodo, recusas: dict[str, str], classes: dict[str, type], *, todos: bool) -> None:
    """``ValueError`` com as recusas; com ``"todos"``, o tribunal que recusa sai, com aviso, se algum aceita."""
    if not recusas:
        return
    lista = "\n".join(recusas.values())
    if not todos or set(recusas) == set(classes):
        raise ValueError(f"jus.{metodo}(): a chamada foi recusada antes de qualquer pedido:\n{lista}")
    _tirar_com_aviso(metodo, classes, recusas, f"os tribunais que recusam a chamada:\n{lista}")


def _com_tribunal(tabela: pd.DataFrame, sigla: str) -> pd.DataFrame:
    """A tabela com a coluna ``tribunal``, reservada à sigla, na frente, no lugar da que a tabela traga."""
    tabela = tabela.drop(columns="tribunal", errors="ignore")
    tabela.insert(0, "tribunal", sigla)
    return tabela


def _juntar(metodo: Metodo, tabelas: list[_Tabela]) -> pd.DataFrame:
    """Junta as tabelas com a coluna ``tribunal`` e :data:`COLUNAS_COMUNS` na frente, presentes mesmo vazias."""
    lidas = [
        _com_tribunal(_parcial(metodo, tabela) if isinstance(tabela, ColetaParcialError) else tabela, sigla)
        for sigla, tabela in tabelas
    ]
    colunas = list(dict.fromkeys([*COLUNAS_COMUNS[metodo], *(coluna for tabela in lidas for coluna in tabela.columns)]))
    junta = juntar_tabelas(lidas, pd.DataFrame())
    for coluna in colunas:
        if coluna not in junta.columns:
            # Coluna que só as tabelas vazias trazem: o ausente da de datas é ``NaT`` ("Datas na saída").
            vazio = pd.NaT if COLUNA_DE_DATA.fullmatch(coluna) else None
            junta[coluna] = pd.Series([vazio] * len(junta), index=junta.index, dtype=object)
    return _texto_ausente_como_none(junta[colunas])


def _parcial(metodo: Metodo, erro: ColetaParcialError) -> pd.DataFrame:
    """O que o tribunal que falhou no meio coletou; a leitura que falha (a pasta da retomada apagada) dá tabela vazia.

    Assim a falha da leitura de um tribunal não leva as tabelas dos outros; ela fica numa nota do erro dele.
    """
    try:
        return erro.resultado
    except Exception as falha:  # noqa: BLE001 - a leitura do parcial de um tribunal não derruba os outros
        erro.add_note(f"jus.{metodo}(): o parcial deste tribunal não pôde ser lido: {descrever_erro(falha)}.")
        return pd.DataFrame()


def _falha_parcial(
    metodo: Metodo, tabelas: list[_Tabela], falhas: list[_Falha], retomada: str | Path | None
) -> ColetaParcialError:
    """O ``ColetaParcialError`` com a tabela do que foi coletado, lida no primeiro acesso a ``resultado``."""
    falharam = "; ".join(f"{sigla}: {descricao}" for sigla, descricao, _ in falhas)
    deram_certo = [sigla for sigla, tabela in tabelas if not isinstance(tabela, ColetaParcialError)]
    parciais = [sigla for sigla, tabela in tabelas if isinstance(tabela, ColetaParcialError)]
    partes = [f"completos: {', '.join(deram_certo)}"] if deram_certo else []
    if parciais:
        partes.append(f"o parcial de {', '.join(parciais)}")
    traz = f".resultado traz {' e '.join(partes)}" if partes else ".resultado vem vazio"
    definitivas = [sigla for sigla, _, erro in falhas if not repetir_resolve(causa_original(erro))]
    dicas = []
    if retomada is not None and len(definitivas) < len(falhas):
        dicas.append("Repetida com a mesma retomada, a chamada baixa só o que falta.")
    if definitivas:
        dicas.append(f"A falha de {', '.join(definitivas)} não se resolve repetindo a mesma chamada.")
    return ColetaParcialError(
        " ".join([f"jus.{metodo}(): falhou {falharam}. {traz}.", *dicas]),
        resultado=lambda: _juntar(metodo, tabelas),
        falhas=[(None, None, erro) for _, _, erro in falhas],
    )
