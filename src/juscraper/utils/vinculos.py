"""A tabela de ``vinculos``: o que liga um processo aos recursos, cumprimentos de sentença e outros dele.

Cada família lê os vínculos nas páginas do seu portal e monta as linhas com as funções daqui, que dão a mesma
tabela (:class:`~juscraper.schemas.consulta.OutputVinculos`) em todos os tribunais. Nada é inferido por
semelhança de partes ou de assunto: a linha ``vinculado`` só existe quando a fonte aponta o outro processo.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

from juscraper.common.celula import celula_vazia
from juscraper.common.cnj import cnj_formatado, numero_de_processo_valido
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import chave_de_comparacao
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError, causa_original
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    avisar_falhas,
    descrever_erro,
    falha_de_processo,
    linha_com_colunas,
    motivo_falha_ou_inesperada,
)
from juscraper.core.tabelas import coerce_br_date_columns, esvaziar_data_ausente, juntar_tabelas
from juscraper.schemas.consulta import InputVinculos, OutputVinculos

from .consulta_em_lote import LoteDeItens, consultar_processo
from .lote import ColetaPorItem, LinhasDoItem, coletar_linhas_por_item
from .pagination import Chamada, e_pasta_de_retomada, levantar_coleta_parcial

COLUNAS_VINCULOS: tuple[str, ...] = tuple(OutputVinculos.model_fields)

CLASSES_DE_CUMPRIMENTO: frozenset[str] = frozenset({
    "cumprimento de sentenca",
    "cumprimento de sentenca contra a fazenda publica",
    "cumprimento de sentenca de acoes coletivas",
    "cumprimento de sentenca de obrigacao de prestar alimentos",
    "cumprimento provisorio de decisao",
    "cumprimento provisorio de sentenca",
    "cumprimento provisorio de sentenca de obrigacao de prestar alimentos",
})
"""As classes que saem com ``tipo`` ``cumprimento``, sem acento e em minúsculas."""

CLASSES_DE_RECURSO: frozenset[str] = frozenset({
    "agravo de execucao penal",
    "agravo de instrumento",
    "agravo de instrumento em recurso especial",
    "agravo de instrumento em recurso extraordinario",
    "agravo em execucao penal",
    "agravo em recurso especial",
    "agravo em recurso extraordinario",
    "agravo interno",
    "agravo interno civel",
    "agravo interno criminal",
    "agravo regimental",
    "agravo regimental civel",
    "agravo regimental criminal",
    "apelacao",
    "apelacao / reexame necessario",
    "apelacao / remessa necessaria",
    "apelacao civel",
    "apelacao criminal",
    "embargos de declaracao",
    "embargos de declaracao civel",
    "embargos de declaracao criminal",
    "embargos de divergencia",
    "embargos infringentes",
    "embargos infringentes e de nulidade",
    "embargos infringentes na execucao fiscal",
    "recurso em sentido estrito",
    "recurso especial",
    "recurso extraordinario",
    "recurso inominado",
    "recurso inominado civel",
    "recurso ordinario",
})
"""As classes que saem com ``tipo`` ``recurso``, sem acento e em minúsculas."""

_NUMERO_DO_INCIDENTE = re.compile(r"\s*-\s*\d+$")


def tipo_da_classe(classe: str | None) -> str:
    """``cumprimento``, ``recurso`` ou ``outro``, só pelo nome da classe, sem o número do incidente ("- 50000").

    As listas são fechadas: a classe fora delas, e o vínculo de que a fonte não diz a classe, saem ``outro``.
    """
    nome = chave_de_comparacao(_NUMERO_DO_INCIDENTE.sub("", classe or ""))
    if nome in CLASSES_DE_CUMPRIMENTO:
        return "cumprimento"
    return "recurso" if nome in CLASSES_DE_RECURSO else "outro"


def linhas_do_processo(
    consulta: dict[str, Any], vinculos: list[dict[str, Any]], *, sem_vinculo: bool,
    falha: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """As linhas de um processo numa fonte: uma por vínculo ou, sem nenhum, a que diz se a fonte o informa.

    Args:
        consulta: ``id_cnj``, ``tribunal`` e ``fonte`` da consulta.
        vinculos: As colunas do outro processo de cada vínculo, na ordem de preferência: o processo que a
            fonte cita de novo (o mesmo ``id_vinculado`` ou, sem ele em um dos dois, o mesmo número) fica com a
            primeira.
        sem_vinculo: A fonte declara que não há vínculo.
        falha: A :func:`linha_sem_informacao` do que não foi lido do processo: sai depois dos vínculos ou, sem
            nenhum, no lugar do ``sem_vinculo``.
    """
    falhas = [] if falha is None else [falha]
    if falhas and not vinculos:
        return falhas
    if not vinculos:
        return [{**consulta, "situacao": "sem_vinculo"} if sem_vinculo else linha_sem_informacao(consulta)]
    return [_linha_do_vinculo(consulta, vinculo) for vinculo in _sem_citacao_repetida(vinculos)] + falhas


def _linha_do_vinculo(consulta: dict[str, Any], vinculo: dict[str, Any]) -> dict[str, Any]:
    return {**consulta, "situacao": "vinculado", "tipo": tipo_da_classe(vinculo.get("classe")), **vinculo}


def linha_sem_informacao(consulta: dict[str, Any], motivo: str | None = None) -> dict[str, Any]:
    """A linha do processo de que não se sabe se há vínculo, com o ``motivo`` da falha, se houve."""
    return {**consulta, "situacao": "nao_informado", COLUNA_MOTIVO_FALHA: motivo}


def _sem_citacao_repetida(vinculos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Os ``vinculos`` sem o processo já citado antes, que só recebe da nova citação o código e a classe que faltem."""
    unicos: list[dict[str, Any]] = []
    for vinculo in vinculos:
        anterior = next((unico for unico in unicos if _mesmo_processo(unico, vinculo)), None)
        if anterior is None:
            unicos.append(dict(vinculo))
            continue
        for coluna in ("id_vinculado", "classe"):
            anterior[coluna] = anterior.get(coluna) or vinculo.get(coluna)
    return unicos


def _mesmo_processo(um: dict[str, Any], outro: dict[str, Any]) -> bool:
    """O mesmo código ou, se um dos dois veio sem ele, o mesmo número."""
    if um.get("id_vinculado") and outro.get("id_vinculado"):
        return bool(um["id_vinculado"] == outro["id_vinculado"])
    numero = um.get("processo_vinculado")
    return numero is not None and numero == outro.get("processo_vinculado")


def tabela_de_vinculos(linhas: list[dict[str, Any]], data_ausente: date | None = None) -> pd.DataFrame:
    """As ``linhas`` com todas as :data:`COLUNAS_VINCULOS`, na ordem, e a ``data`` (``DD/MM/AAAA``) em ``date``."""
    # Em ``object``: a célula vazia fica ``None``, e não ``NaN``.
    dados = pd.DataFrame(
        [linha_com_colunas(linha, COLUNAS_VINCULOS) for linha in linhas],
        columns=list(COLUNAS_VINCULOS),
        dtype=object,
    )
    if data_ausente is not None:
        esvaziar_data_ausente(dados, ["data"], data_ausente)
    return coerce_br_date_columns(dados, ["data"])


class VinculosLidos(NamedTuple):
    """O que uma fonte disse de um número, com um item por processo ligado.

    ``incompletos`` quando ela mostrou só parte deles; ``motivo`` quando uma parte da consulta falhou
    ou a fonte não tem o número (``nao_encontrado``). ``passageira`` é o motivo que a pasta de ``retomada``
    guarda no lugar dele, para pedir o número de novo: o ``nao_encontrado`` de quem só consultou parte da fonte.
    """

    vinculos: list[dict[str, Any]]
    incompletos: bool = False
    motivo: str | None = None
    passageira: str | None = None


class FonteDeVinculos(NamedTuple):
    """Uma consulta que diz os vínculos de um número e nunca declara que não há (o PJe).

    Attributes:
        tribunal: A sigla, na coluna ``tribunal`` e na pasta da ``retomada``.
        fonte: ``"cpopg"`` ou ``"cposg"``.
        ler: Consulta um número, no formato CNJ; a falha é uma exceção ou o ``motivo`` do que voltou.
        logger: O do tribunal.
    """

    tribunal: str
    fonte: str
    ler: Callable[[str], VinculosLidos]
    logger: logging.Logger


def coletar_vinculos(
    inp: InputVinculos,
    fonte: FonteDeVinculos,
    *,
    sleep_time: float,
    encerrar: Callable[[list[LinhasDoItem]], bool] | None = None,
    segue: Callable[[], bool] | None = None,
) -> pd.DataFrame:
    """A tabela dos vínculos de cada número de ``inp`` numa fonte, com a pasta de ``inp.retomada``, se houver.

    O número repetido na entrada é consultado uma vez. A falha de um número vira a linha ``nao_informado``
    com o motivo, sem aviso (:func:`avisar_falhas_dos_vinculos`). ``sleep_time``, ``encerrar`` e ``segue`` são os de
    :class:`~juscraper.utils.consulta_em_lote.LoteDeItens`.

    Raises:
        ColetaParcialError: Com ``retomada``, o lote que para com números sem consulta.
    """
    def consulta(numero: str) -> dict[str, Any]:
        return {"id_cnj": numero, "tribunal": fonte.tribunal, "fonte": fonte.fonte}

    def sem_consulta(numero: str, motivo: str | None) -> LinhasDoItem:
        motivo = motivo or MOTIVO_RESPOSTA_INESPERADA
        return LinhasDoItem([linha_sem_informacao(consulta(numero), motivo)], motivo)

    def consultar(numero: str) -> LinhasDoItem:
        lidos, motivo = consultar_processo(fonte.ler, numero, tribunal=fonte.tribunal, logger=fonte.logger)
        if lidos is None:
            return sem_consulta(numero, motivo)
        # Sem tirar repetidos: cada item é um processo, e dois recursos do mesmo número podem ter a mesma classe.
        linhas = [_linha_do_vinculo(consulta(numero), vinculo) for vinculo in lidos.vinculos]
        if not linhas or lidos.incompletos or lidos.motivo:
            linhas.append(linha_sem_informacao(consulta(numero), lidos.motivo))
        return LinhasDoItem(linhas, lidos.passageira or lidos.motivo)

    return coletar_linhas_por_item(
        list(dict.fromkeys(cnj_formatado(numero) for numero in inp.processos)),
        ColetaPorItem(
            LoteDeItens(
                consultar,
                sem_consulta,
                sleep_time=sleep_time,
                encerrar=encerrar,
                segue=segue,
                valido=numero_de_processo_valido,
            ),
            tabela_de_vinculos,
            chamada=Chamada(fonte.tribunal, "vinculos"),
            identidade={"fonte": fonte.fonte},
        ),
        inp=inp,
    )


def avisar_falhas_dos_vinculos(
    tabela: pd.DataFrame, metodo: str, *, sinal_nao_encontrado: str | None = None
) -> None:
    """Um ``UserWarning`` com os números que falharam; o que falhou só numa das fontes sai com o nome dela.

    O ``nao_encontrado`` numa das duas fontes fica de fora: o agravo não está no 1º grau, nem o processo sem
    recurso, no 2º. ``sinal_nao_encontrado`` é como em
    :func:`~juscraper.core.failures.avisar_falhas_de_processos`.
    """
    fontes = set(tabela["fonte"])
    motivos: dict[str | None, dict[str, str]] = {}
    com_motivo = tabela[tabela[COLUNA_MOTIVO_FALHA].notna()]
    for numero, fonte, motivo in com_motivo[["id_cnj", "fonte", COLUNA_MOTIVO_FALHA]].itertuples(index=False):
        motivos.setdefault(numero, {})[fonte] = motivo
    falhas = []
    for numero, por_fonte in motivos.items():
        if set(por_fonte) == fontes and len(set(por_fonte.values())) == 1:
            falhas.append(falha_de_processo(numero, next(iter(por_fonte.values()))))
        else:
            falhas += [
                falha_de_processo(f"{numero} ({fonte})", motivo)
                for fonte, motivo in por_fonte.items()
                if motivo != MOTIVO_NAO_ENCONTRADO
            ]
    avisar_falhas(
        falhas, metodo, "consulta(s) de processo", "Eles saem com uma linha nao_informado.",
        sinal_nao_encontrado=sinal_nao_encontrado
        or "a consulta pública não mostra o número, que pode não existir ou estar em segredo de justiça",
    )


GRAUS = ("cpopg", "cposg")
"""As consultas do ``vinculos`` que lê os dois graus, nos valores de ``fonte`` e nas subpastas da ``retomada``."""


def coletar_nos_graus(inp: InputVinculos, coletar: Callable[[InputVinculos, str], pd.DataFrame]) -> pd.DataFrame:
    """As linhas de ``coletar(inp, grau)`` nos dois graus, juntas por número, na ordem da entrada.

    A ``retomada`` tem uma subpasta por grau. O lote que para num grau não impede a consulta do outro: o
    ``ColetaParcialError`` sobe depois dela, com as linhas dos dois em ``resultado``. O erro inesperado na
    primeira consulta (a de 2º grau) sobe como veio; na segunda, vira ``ColetaParcialError`` com as linhas da
    primeira.

    Raises:
        PastaRecusadaError: A pasta de ``inp.retomada`` guarda outra coleta.
        ColetaParcialError: O lote de um grau parou com números sem consulta, ou a segunda consulta parou.
        Exception: O erro inesperado da primeira consulta, como veio.
    """
    if inp.retomada is not None and e_pasta_de_retomada(inp.retomada):
        raise PastaRecusadaError(
            f"A pasta de retomada {inp.retomada} guarda outra coleta. O vinculos usa as subpastas 'cpopg' e 'cposg'; "
            "use outra pasta. Nada foi apagado."
        )
    tabelas: dict[str, pd.DataFrame] = {}
    parciais = []
    motivos: dict[str, str] = {}
    # O 2º grau antes: no TRF1 só ele exige o extra ``tls``, e a falta dele aparece no primeiro pedido.
    for grau in reversed(GRAUS):
        pasta = None if inp.retomada is None else Path(inp.retomada) / grau
        try:
            tabelas[grau] = coletar(inp.model_copy(update={"retomada": pasta}), grau)
        except ColetaParcialError as erro:
            motivos[grau] = motivo_falha_ou_inesperada(causa_original(erro))
            tabelas[grau] = erro.resultado
            parciais.append(erro)
        except Exception as exc:
            motivos[grau] = motivo_falha_ou_inesperada(exc)
            try:
                levantar_coleta_parcial(
                    lambda lidas: _por_numero(lidas, inp.processos), list(tabelas.values()), exc,
                    partial(_grau_que_parou, grau, exc),
                    [*(falha for parcial in parciais for falha in parcial.falhas), (None, None, exc)],
                )
            except ColetaParcialError as erro:
                vars(erro)[_MOTIVOS_DOS_GRAUS] = motivos
                raise
            raise
    tabela = _por_numero([tabelas[grau] for grau in GRAUS], inp.processos)
    if parciais:
        parcial = _num_so(parciais, tabela)
        vars(parcial)[_MOTIVOS_DOS_GRAUS] = motivos
        raise parcial
    return tabela


def _num_so(parciais: list[ColetaParcialError], tabela: pd.DataFrame) -> ColetaParcialError:
    """O erro do primeiro grau que parou, com a ``tabela`` dos dois e as falhas e a mensagem do outro."""
    primeiro, *outros = parciais
    primeiro.ajustar_resultado(lambda _: tabela)
    for outro in outros:
        primeiro.falhas.extend(outro.falhas)
        primeiro.add_note(str(outro))
    return primeiro


_MOTIVOS_DOS_GRAUS = "_motivos_dos_graus"


def motivos_dos_graus_parados(erro: ColetaParcialError) -> dict[str, str]:
    """O motivo de cada grau que parou no :func:`coletar_nos_graus` que levantou ``erro``; vazio no erro de outro."""
    motivos: dict[str, str] = vars(erro).get(_MOTIVOS_DOS_GRAUS, {})
    return motivos


def _grau_que_parou(grau: str, exc: Exception) -> str:
    """A mensagem do ``ColetaParcialError`` da segunda consulta que parou."""
    return (
        f"vinculos: a consulta do {grau} parou ({descrever_erro(exc)}). As linhas do outro grau vão no "
        "atributo .resultado; com retomada=, a repetição consulta só o que falta."
    )


def _por_numero(tabelas: list[pd.DataFrame], numeros: list[Any]) -> pd.DataFrame:
    """As ``tabelas`` juntas, com as linhas de cada número lado a lado, na ordem de ``numeros``."""
    tabela = juntar_tabelas(tabelas, tabela_de_vinculos([]))
    # O número vazio da entrada volta ``None`` ou ``NaN``, conforme a tabela.

    def chave(numero: object) -> object:
        return None if celula_vazia(numero) else str(numero)

    ordem = {numero: posicao for posicao, numero in enumerate(dict.fromkeys(map(chave, map(cnj_formatado, numeros))))}
    posicoes = tabela["id_cnj"].map(lambda numero: ordem[chave(numero)])
    return tabela.loc[posicoes.sort_values(kind="stable").index].reset_index(drop=True)
