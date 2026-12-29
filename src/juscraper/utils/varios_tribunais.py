"""A mesma busca em vários tribunais numa chamada só, por trás de ``jus.cjsg`` e ``jus.cjpg``.

A classe de cada sigla e as siglas de ``"todos"`` vêm do :class:`Registro` que a fachada passa: a
orquestração não conhece o registro dos raspadores, que mora na fachada. O laço de um tribunal por vez
(:func:`um_tribunal_por_vez`), a leitura do parcial e o ``ColetaParcialError`` do fim servem também a
``jus.cpopg``, ``jus.cposg`` e ``jus.vinculos`` (:mod:`juscraper.utils.processos_em_varios`).
"""
from __future__ import annotations

import contextlib
import functools
import warnings
from collections.abc import Callable, Container, Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any, Literal, NamedTuple, TypeVar, cast

from juscraper.common.avisos import avisar
from juscraper.common.contagem_previa import TotalDeResultados, avisar_dos_ignorados
from juscraper.common.exceptions import ContagemInexataWarning, EscoposDiferentesWarning
from juscraper.common.sob_demanda import pd
from juscraper.core.base import _texto_ausente_como_none
from juscraper.core.exceptions import ColetaParcialError, causa_original
from juscraper.core.failures import descrever_erro, repetir_resolve
from juscraper.core.tabelas import COLUNA_DE_DATA, juntar_tabelas
from juscraper.core.token_no_navegador import TokenNoNavegadorMixin
from juscraper.schemas.cjsg import EscopoDoCjsg, SearchBase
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
        "instancia",
        "tipo_decisao",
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

COLUNAS_DA_CONTAGEM = ("tribunal", "total", "limite", "ressalva")
"""As colunas da tabela de ``count_only=True``, uma linha por tribunal."""

TODOS = "todos"
"""O valor de ``tribunais`` que pede todos os raspadores com o método."""


class Registro(NamedTuple):
    """Os raspadores da fachada: as siglas de todos e a classe de cada sigla, que levanta para a desconhecida."""

    siglas: tuple[str, ...]
    classe: Callable[[str], type]


class _Recusa(NamedTuple):
    """Os tribunais que recusam a chamada: o ``ValueError`` da lista explícita e o aviso de ``"todos"``."""

    siglas: set[str]
    erro: str
    aviso: str


_T = TypeVar("_T")

Resultado = tuple[str, object]
"""O resultado de um tribunal pela sigla; o do que falhou no meio é o ``ColetaParcialError``, lido em ``.resultado``."""

Falha = tuple[str, str, Exception]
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
    cada tribunal, e o ``count_only``, com que cada um só conta; ``retomada`` vai a cada um como a subpasta
    com a sigla dele. A chamada é conferida pelas classes, e o raspador de cada tribunal só é criado na vez dele.
    """
    count_only = filtros.pop("count_only", False)
    if not isinstance(count_only, bool):
        raise TypeError(f"jus.{metodo}(): 'count_only' recebe True ou False, não {count_only!r}.")
    if count_only:
        avisar_dos_ignorados(paginas=filtros.pop("paginas", None), retomada=retomada)
        retomada = None
    todos = isinstance(tribunais, str) and tribunais.strip().lower() == TODOS
    classes = _todas(metodo, registro) if todos else _classes(metodo, registro.classe, tribunais)
    _recusar_ou_tirar(metodo, classes, _filtros_que_faltam(metodo, classes, filtros), todos=todos)
    _recusar_ou_tirar(metodo, classes, _conferir_nos_schemas(metodo, classes, pesquisa, retomada, filtros), todos=todos)

    if metodo == "cjsg":
        com_termo, com_julgamento = bool(pesquisa.strip()), any(nome.startswith("data_julgamento") for nome in filtros)
        _avisar_dos_escopos({
            sigla: classe.ESCOPO_CJSG.na_busca(com_termo=com_termo, com_julgamento=com_julgamento)
            for sigla, classe in classes.items()
        })

    rotulo = f"jus.{metodo}(count_only=True)" if count_only else f"jus.{metodo}()"
    juntar = _tabela_das_contagens if count_only else functools.partial(_juntar, metodo)
    opcao = {"count_only": True} if count_only else {}

    def coletar(sigla: str, raspador: object) -> object:
        do_tribunal = _filtros_do_tribunal(_schema(metodo, classes[sigla]), filtros)
        return getattr(raspador, metodo)(pesquisa, **opcao, **do_tribunal, **pasta(retomada, sigla))

    with _sem_o_aviso_do_inexato() if count_only else contextlib.nullcontext():
        resultados, falhas = um_tribunal_por_vez(rotulo, classes, lambda sigla: classes[sigla](), coletar)
    if not falhas:
        return juntar(resultados)
    raise falha_parcial(rotulo, resultados, falhas, retomada, lambda: juntar(resultados)) from falhas[0][2]


@contextlib.contextmanager
def _sem_o_aviso_do_inexato() -> Iterator[None]:
    """Cala o aviso do total que não é exato: a tabela das contagens já o traz, em ``limite`` e ``ressalva``."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ContagemInexataWarning)
        yield


def _tabela_das_contagens(totais: list[Resultado]) -> pd.DataFrame:
    """Uma linha por tribunal contado (:data:`COLUNAS_DA_CONTAGEM`)."""
    contados = [(sigla, total) for sigla, total in totais if isinstance(total, TotalDeResultados)]
    linhas = [(sigla, int(total), total.limite, total.ressalva or None) for sigla, total in contados]
    return _texto_ausente_como_none(pd.DataFrame(linhas, columns=list(COLUNAS_DA_CONTAGEM)))


def _grupos(escopos: Mapping[str, EscopoDoCjsg], campo: str, rotulos: Mapping[object, str]) -> str:
    """Os tribunais por valor de ``campo``, como ``"entram em TJPR; não entram em TJSP"``; vazio se não diferem."""
    por_valor = {
        rotulo: [sigla for sigla, escopo in escopos.items() if getattr(escopo, campo) == valor]
        for valor, rotulo in rotulos.items()
    }
    partes = [f"{rotulo} {', '.join(siglas)}" for rotulo, siglas in por_valor.items() if siglas]
    return "; ".join(partes) if len(partes) > 1 else ""


def _avisar_dos_escopos(escopos: Mapping[str, EscopoDoCjsg]) -> None:
    """Avisa que as contagens não são comparáveis, com o que muda entre os escopos; sem diferença, não avisa."""
    diferencas = {
        "Monocráticas": _grupos(
            escopos, "monocraticas", {True: "entram em", False: "ficam de fora em", None: "não se sabe em"}
        ),
        "Turmas recursais": _grupos(
            escopos, "turmas_recursais", {True: "entram em", False: "ficam de fora em", None: "não existem em"}
        ),
        "O termo é procurado": _grupos(
            escopos, "procura", {"ementa": "na ementa em", "inteiro teor": "no inteiro teor em", None: "não se sabe em"}
        ),
        "Com mais de uma palavra, a busca exige": _grupos(
            escopos, "palavras", {"todas": "todas em", "qualquer": "qualquer uma em", None: "não se sabe em"}
        ),
        "A mesma decisão": _grupos(
            escopos, "uma_linha_por_decisao", {True: "sai numa linha só em", False: "pode sair em duas linhas em"}
        ),
    }
    lista = " ".join(f"{assunto}: {grupos}." for assunto, grupos in diferencas.items() if grupos)
    if not lista:
        return
    avisar(
        "jus.cjsg(): as contagens por tribunal não são comparáveis, porque cada portal busca um conjunto diferente de "
        f"decisões. {lista} Ver https://jtrecenti.github.io/juscraper/varios-tribunais.html.",
        EscoposDiferentesWarning,
    )


def um_tribunal_por_vez(
    rotulo: str, siglas: Iterable[str], abrir: Callable[[str], Any], coletar: Callable[[str, Any], object]
) -> tuple[list[Resultado], list[Falha]]:
    """Abre o raspador de cada sigla na vez dele (``abrir``), chama ``coletar(sigla, raspador)`` e o fecha.

    A falha de um tribunal não descarta os outros: vai para a lista das falhas, com
    a sigla numa nota, e o ``ColetaParcialError`` entra também nos resultados, com o parcial.
    """
    resultados: list[Resultado] = []
    falhas: list[Falha] = []
    for sigla in siglas:
        raspador = None
        try:
            raspador = abrir(sigla)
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


def _tem(classe: type, metodo: Metodo) -> bool:
    return callable(getattr(classe, metodo, None))


def _todas(metodo: Metodo, registro: Registro) -> dict[str, type[Any]]:
    """As classes do registro com o ``metodo``, pela sigla em maiúsculas.

    Na ordem do registro, com as que podem abrir o Chrome da máquina (TJGO, TSE, TJMS) no fim: numa coleta
    longa, a janela que pede atenção não segura os outros tribunais.
    """
    classes = [(sigla.upper(), registro.classe(sigla)) for sigla in registro.siglas]
    com_o_metodo = sorted(
        ((sigla, classe) for sigla, classe in classes if _tem(classe, metodo)),
        key=lambda item: issubclass(item[1], TokenNoNavegadorMixin),
    )
    return dict(com_o_metodo)


def _classes(metodo: Metodo, classe: Callable[[str], type], tribunais: str | Iterable[str]) -> dict[str, type[Any]]:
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


def _schema(metodo: Metodo, classe: type) -> type[SearchBase]:
    """O schema de entrada do ``metodo`` no raspador: ``INPUT_CJSG`` ou ``INPUT_CJPG``."""
    schema: type[SearchBase] = getattr(classe, f"INPUT_{metodo.upper()}")
    return schema


def _filtros_do_tribunal(schema: type[SearchBase], filtros: Mapping[str, object]) -> dict[str, object]:
    """Os ``filtros`` com o período de ``jus.cjpg`` na data que o portal filtra: no eSAJ, a da disponibilização."""
    no_tribunal = _periodo_no_tribunal(schema)
    return {no_tribunal.get(nome, nome): valor for nome, valor in filtros.items()}


def _periodo_no_tribunal(schema: type[SearchBase]) -> dict[str, str]:
    """O nome de ``data_inicio`` e ``data_fim``, o período de ``jus.cjpg``, no tribunal (``FILTRO_DE_DATA``)."""
    return {f"data_{lado}": f"{schema.FILTRO_DE_DATA}_{lado}" for lado in ("inicio", "fim")}


def _com_o_nome_da_chamada(mensagem: str, schema: type[SearchBase], filtros: Container[str]) -> str:
    """A ``mensagem``, que cita o filtro do tribunal, com o nome do período que a chamada recebeu."""
    periodo = _periodo_no_tribunal(schema)
    if any(nome in filtros for nome in periodo):
        for nome, no_tribunal in periodo.items():
            mensagem = mensagem.replace(no_tribunal, nome)
    return mensagem


def _recusar_ou_tirar(metodo: Metodo, classes: dict[str, type], recusa: _Recusa, *, todos: bool) -> None:
    """``ValueError`` com a recusa; com ``"todos"``, os tribunais que recusam saem, com aviso, se algum aceita."""
    if not recusa.siglas:
        return
    if not todos or recusa.siglas == set(classes):
        raise ValueError(f"jus.{metodo}(): {recusa.erro}")
    for sigla in recusa.siglas:
        del classes[sigla]
    avisar(f"jus.{metodo}('{TODOS}'): ficam de fora {recusa.aviso}")


def faltas(nomes: Iterable[str], aceitos: Mapping[str, Container[str]]) -> tuple[set[str], str]:
    """As siglas que não aceitam algum dos ``nomes``, e a descrição delas agrupadas pelo nome que falta."""
    sem = {nome: [sigla for sigla, do_tribunal in aceitos.items() if nome not in do_tribunal] for nome in nomes}
    descricao = "; ".join(f"{nome} ({', '.join(siglas)})" for nome, siglas in sem.items() if siglas)
    return {sigla for siglas in sem.values() for sigla in siglas}, descricao


def _filtros_que_faltam(metodo: Metodo, classes: dict[str, type], filtros: dict[str, object]) -> _Recusa:
    """Os tribunais cujo schema não tem algum dos ``filtros``, agrupados pelo filtro."""
    aceitos = {}
    for sigla, classe in classes.items():
        schema = _schema(metodo, classe)
        no_tribunal = zip(filtros, _filtros_do_tribunal(schema, filtros), strict=True)
        aceitos[sigla] = {nome for nome, campo in no_tribunal if campo in schema.model_fields}
    siglas, descricao = faltas(filtros, aceitos)
    return _Recusa(
        siglas,
        f"filtro que algum tribunal pedido não tem: {descricao}. "
        "Tire o filtro ou esses tribunais da lista; nenhum pedido foi feito.",
        f"os tribunais sem o filtro: {descricao}.",
    )


def _conferir_nos_schemas(
    metodo: Metodo,
    classes: dict[str, type],
    pesquisa: str,
    retomada: str | Path | None,
    filtros: dict[str, object],
) -> _Recusa:
    """Valida a chamada pelo schema do ``metodo`` de cada tribunal e junta as recusas.

    Os avisos do schema ficam para a chamada de cada tribunal, que os repete.
    """
    recusas: dict[str, str] = {}
    datas = {nome: valor for nome, valor in filtros.items() if nome != "paginas"}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for sigla, classe in classes.items():
            schema = _schema(metodo, classe)
            try:
                apply_input_pipeline_search(
                    schema,
                    f"jus.{metodo}() no {sigla}",
                    pesquisa=pesquisa,
                    paginas=filtros.get("paginas"),
                    kwargs={**_filtros_do_tribunal(schema, datas), **pasta(retomada, sigla)},
                    conferir_pesquisa=True,
                )
            except (TypeError, ValueError) as erro:
                recusas[sigla] = f"- {sigla}: {_com_o_nome_da_chamada(str(erro), schema, datas)}"
    lista = "\n".join(recusas.values())
    return _Recusa(
        set(recusas),
        f"a chamada foi recusada antes de qualquer pedido:\n{lista}",
        f"os tribunais que recusam a chamada:\n{lista}",
    )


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


def _juntar(metodo: Metodo, tabelas: list[Resultado]) -> pd.DataFrame:
    """Junta as tabelas com a coluna ``tribunal`` e :data:`COLUNAS_COMUNS` na frente, presentes mesmo vazias."""
    return juntar_com_colunas(
        (com_tribunal(lido(f"jus.{metodo}()", tabela, pd.DataFrame), sigla) for sigla, tabela in tabelas),
        COLUNAS_COMUNS[metodo],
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


def _o_que_o_resultado_traz(resultados: list[Resultado], falhas: list[Falha]) -> str:
    """A frase da mensagem que separa os tribunais completos dos que deram só uma parte."""
    # O tribunal consultado em mais de um lote pode ter um que deu certo e outro que falhou.
    com_falha = {sigla for sigla, _, _ in falhas}
    siglas = dict.fromkeys(sigla for sigla, _ in resultados)
    deram_certo = [sigla for sigla in siglas if sigla not in com_falha]
    parciais = [sigla for sigla in siglas if sigla in com_falha]
    partes = [f"completos: {', '.join(deram_certo)}"] if deram_certo else []
    if parciais:
        partes.append(f"o parcial de {', '.join(parciais)}")
    return f".resultado traz {' e '.join(partes)}" if partes else "nenhum tribunal deu dados a .resultado"


def falha_parcial(
    rotulo: str,
    resultados: list[Resultado],
    falhas: list[Falha],
    retomada: str | Path | None,
    juntar: Callable[[], pd.DataFrame],
) -> ColetaParcialError:
    """O ``ColetaParcialError`` com a junção do coletado (``juntar()``), lida no primeiro acesso a ``resultado``."""
    falharam = "; ".join(f"{sigla}: {descricao}" for sigla, descricao, _ in falhas)
    traz = _o_que_o_resultado_traz(resultados, falhas)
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
