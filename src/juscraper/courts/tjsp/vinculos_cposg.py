"""Leitura dos vínculos nas páginas do ``cposg``, para o ``vinculos`` do TJSP.

A busca de um número no 2º grau traz os recursos dele, com o mesmo número (a apelação) ou com número próprio (o
agravo de instrumento), ou a página do próprio processo, quando o número é de um que começou no tribunal. A página
aponta outros processos em quatro lugares: "Números de 1ª Instância", o link "Processo Principal" do incidente,
"Subprocessos e Recursos" e "Apensos / Vinculados".
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, NamedTuple

import pandas as pd

from ...common.cnj import split_cnj
from ...core.failures import COLUNA_MOTIVO_FALHA, MOTIVO_NAO_ENCONTRADO, MOTIVO_RESPOSTA_INESPERADA
from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ...core.tabelas import juntar_tabelas
from ...utils.vinculos import linha_sem_informacao, linhas_do_processo
from .._esaj.cpopg_parse import codigo_do_link, registros_da_tabela
from .._esaj.falhas_processo import chave_do_registro, cnjs_unicos
from .._esaj.secoes import tabela_da_secao, texto_da_celula
from .._esaj.vinculos_parse import RESULTADO_DA_BUSCA, cnj_do_texto, diz_que_nao_ha, ler_paginas
from .cposg_parse import cabecalho_da_pagina, linhas_da_primeira_instancia, tabelas_de_detalhe

GRAUS = ("cpopg", "cposg")
"""As consultas do ``vinculos`` do TJSP, nos valores de ``fonte``."""

_ORIGENS = "Números de 1ª Instância"
_SUBPROCESSOS = "Subprocessos e Recursos"
_APENSOS = "Apensos / Vinculados"
_LINK_DO_PROCESSO = "a[href*='processo.codigo=']"

_MARCA_DE_PRINCIPAL = "(Principal)"
# O número do TJSP antes do CNJ, com o foro, o ano e o sequencial (páginas de 25/12/2026): 071.01.2010.010815-1 é
# o 0010815-91.2010.8.26.0071; 009.09.003747-0, o 0003747-19.2009.8.26.0009; e 583.00.2009.133836-6, do Foro
# Central, o 0133836-51.2009.8.26.0100.
_NUMERO_ANTIGO = re.compile(r"(?P<foro>\d{3}\.(?:\d{2}\.)?)(?P<ano>\d{4}|\d{2})\.(?P<num>\d{6})\b")
_FORO_CENTRAL_ANTIGO, _FORO_CENTRAL = "583.00.", "0100"

_Vinculos = list[dict[str, Any]]


class _Origem(NamedTuple):
    """Uma linha de "Números de 1ª Instância": o CNJ, ou o número antigo como a página o escreve."""

    numero: str
    codigo: str | None
    marcada: bool


class _Pagina(NamedTuple):
    """A página de um processo que a busca trouxe; ``principais`` tem ``(CNJ, código)`` de "Processo Principal"."""

    doc: HtmlElement
    arquivo: Path
    numero: str | None
    classe: str | None
    principais: list[tuple[str | None, str | None]]
    origens: list[_Origem]


def juntar_graus(processos: list, cpopg: pd.DataFrame, cposg: pd.DataFrame) -> pd.DataFrame:
    """As linhas dos dois graus na ordem de ``processos``, as do ``cpopg`` antes das do ``cposg`` em cada número."""
    ordem = {chave_do_registro(numero): posicao for posicao, numero in enumerate(cnjs_unicos(processos))}
    tabela = juntar_tabelas([cpopg, cposg], cpopg)
    return tabela.sort_values(
        "id_cnj", key=lambda numeros: numeros.map(chave_do_registro).map(ordem), kind="stable", ignore_index=True,
    )


def falhas_dos_graus(tabela: pd.DataFrame) -> dict[str, str]:
    """``{número: motivo}`` das falhas a avisar, com o grau ao lado do número quando só ele falhou assim.

    O ``nao_encontrado`` num grau só fica de fora: o agravo não está no 1º grau, nem o processo sem recurso, no 2º.
    """
    por_numero: dict[str, dict[str, str]] = {}
    com_motivo = tabela[tabela[COLUNA_MOTIVO_FALHA].notna()]
    for numero, fonte, motivo in com_motivo[["id_cnj", "fonte", COLUNA_MOTIVO_FALHA]].itertuples(index=False):
        por_numero.setdefault(chave_do_registro(numero), {})[fonte] = motivo
    falhas = {}
    for numero, motivos in por_numero.items():
        if len(motivos) == len(GRAUS) and len(set(motivos.values())) == 1:
            falhas[numero] = next(iter(motivos.values()))
            continue
        falhas.update({
            f"{numero} ({fonte})": motivo for fonte, motivo in motivos.items() if motivo != MOTIVO_NAO_ENCONTRADO
        })
    return falhas


def linhas_das_paginas(arquivos: list[Path], consulta: dict[str, Any]) -> list[dict[str, Any]]:
    """As linhas de um número, das páginas que a busca do ``cposg`` trouxe, para ``vinculos_do_processo``."""
    paginas, recusadas = ler_paginas(arquivos, _ler_pagina)
    vinculos = _vinculos_das_paginas(paginas, consulta["id_cnj"])
    nao_ha = not vinculos and all(_declara_que_nao_ha(pagina.doc) for pagina in paginas)
    falha = linha_sem_informacao(consulta, MOTIVO_RESPOSTA_INESPERADA) if recusadas else None
    return linhas_do_processo(consulta, vinculos, sem_vinculo=nao_ha, falha=falha)


def _ler_pagina(arquivo: Path) -> _Pagina:
    doc = parse_html(arquivo.read_text(encoding="utf-8"))
    cabecalho = cabecalho_da_pagina(doc)
    links = css_select(doc, "a.processoPrinc")
    return _Pagina(
        doc,
        arquivo,
        numero=cnj_do_texto(cabecalho.get("processo")),
        classe=cabecalho.get("classe"),
        principais=[(cnj_do_texto(element_text(link)), codigo_do_link(link)) for link in links],
        origens=_origens(doc),
    )


def _origens(doc: HtmlElement) -> list[_Origem]:
    origens = []
    for celula, *_ in linhas_da_primeira_instancia(tabelas_de_detalhe(doc)):
        texto = texto_da_celula(celula)
        numero = _numero_da_celula(texto)
        if numero:
            codigo = codigo_do_link(css_first(celula, _LINK_DO_PROCESSO))
            origens.append(_Origem(numero, codigo, _MARCA_DE_PRINCIPAL in texto))
    return origens


def _numero_da_celula(texto: str) -> str:
    """O CNJ de ``texto`` ou, sem ele, o número antigo como a página o escreve; vazio sem nenhum."""
    return cnj_do_texto(texto) or texto.replace(_MARCA_DE_PRINCIPAL, "").strip(" -")


def _vinculos_das_paginas(paginas: list[_Pagina], id_cnj: str) -> _Vinculos:
    """Os recursos da busca e o que as páginas de mesmo número apontam.

    Os incidentes da busca vêm por último: o que "Subprocessos e Recursos" também cita fica com a data dela.
    """
    da_busca = [pagina for pagina in paginas if not _e_o_pedido(pagina, id_cnj)]
    return [
        *(_da_busca(pagina, id_cnj) for pagina in da_busca if not pagina.principais),
        # O que a página do agravo aponta é do agravo, e não do principal pedido: um nível só.
        *(vinculo for pagina in paginas if pagina.numero == id_cnj for vinculo in _apontados(pagina, id_cnj)),
        *(_da_busca(pagina, id_cnj) for pagina in da_busca if pagina.principais),
    ]


def _e_o_pedido(pagina: _Pagina, id_cnj: str) -> bool:
    """Se a página é a do próprio processo pedido, e não a de um recurso com o número dele."""
    return (
        pagina.numero == id_cnj
        and _comecou_no_tribunal(id_cnj)
        and id_cnj not in {numero for numero, _ in pagina.principais}
    )


def _comecou_no_tribunal(id_cnj: str) -> bool:
    """Se o número é de processo que começou no tribunal (unidade ``0000``) ou na turma recursal (``9...``).

    É a regra da Resolução CNJ 65/2008 para o campo OOOO. O número dado no 1º grau acompanha o processo no recurso.
    """
    orgao: str = split_cnj(id_cnj)["orgao"]
    return orgao == "0000" or orgao.startswith("9")


def _da_busca(pagina: _Pagina, id_cnj: str) -> dict[str, Any]:
    """O recurso que a busca do número trouxe."""
    return {
        "sentido": "derivado" if pagina.numero == id_cnj or _aponta(pagina, id_cnj) else "relacionado",
        "processo_vinculado": pagina.numero,
        # O nome do arquivo é ``<cnj limpo>_cd_processo_<cdProcesso>.html``.
        "id_vinculado": pagina.arquivo.stem.partition("_cd_processo_")[2] or None,
        "classe": pagina.classe,
        "relacao": RESULTADO_DA_BUSCA,
    }


def _aponta(pagina: _Pagina, id_cnj: str) -> bool:
    """Se a página dá ``id_cnj`` como o principal dela."""
    principais = {numero for numero, _ in pagina.principais} - {None}
    if principais:
        # O incidente de outro recurso (os embargos de um agravo) é dele, mesmo com o pedido na 1ª instância.
        return id_cnj in principais
    return any(
        _mesmo_numero(origem.numero, id_cnj) and _e_a_principal(origem, pagina.origens) for origem in pagina.origens
    )


def _e_a_principal(origem: _Origem, origens: list[_Origem]) -> bool:
    """Se a página diz que ``origem`` é o principal: a marcada "(Principal)" ou a única."""
    return origem.marcada or len({outra.numero for outra in origens}) == 1


def _mesmo_numero(numero: str, id_cnj: str) -> bool:
    """Se ``numero`` é o ``id_cnj``, ou o número antigo de que ele saiu; na dúvida, não é, e a linha fica."""
    antigo = _NUMERO_ANTIGO.match(numero)
    if antigo is None:
        return numero == id_cnj
    partes = split_cnj(id_cnj)
    foro = _FORO_CENTRAL if antigo["foro"] == _FORO_CENTRAL_ANTIGO else f"0{antigo['foro'][:3]}"
    return (
        foro == partes["orgao"]
        and str(partes["ano"]).endswith(antigo["ano"])
        and int(antigo["num"]) == int(partes["num"])
    )


def _apontados(pagina: _Pagina, id_cnj: str) -> _Vinculos:
    """O que a página com o número pedido aponta."""
    return [
        *(
            {
                "sentido": "principal",
                "processo_vinculado": numero,
                "id_vinculado": codigo,
                "relacao": "Processo Principal",
            }
            for numero, codigo in pagina.principais
            if numero not in (None, id_cnj)
        ),
        *(
            {
                # O número dado no 1º grau é o principal do recurso; os outros que a página lista ao lado dele, não.
                "sentido": (
                    "principal" if _comecou_no_tribunal(id_cnj) and _e_a_principal(origem, pagina.origens)
                    else "relacionado"
                ),
                "processo_vinculado": origem.numero,
                "id_vinculado": origem.codigo,
                "relacao": _ORIGENS,
            }
            for origem in pagina.origens
            if not _mesmo_numero(origem.numero, id_cnj)
        ),
        *_subprocessos(pagina),
        *_apensos(pagina, id_cnj),
    ]


def _subprocessos(pagina: _Pagina) -> _Vinculos:
    """Os recursos dentro do recurso ("Embargos de Declaração Cível - 50000"), que só têm o código."""
    tabela = tabela_da_secao(pagina.doc, _SUBPROCESSOS)
    registros = registros_da_tabela(tabela, str(pagina.arquivo), "subprocessos", ("file_path", "data", "classe"))
    return [
        {
            "sentido": "derivado",
            "id_vinculado": codigo_do_link(css_first(linha, _LINK_DO_PROCESSO)),
            "classe": registro.get("classe") or None,
            "relacao": _SUBPROCESSOS,
            "data": registro.get("data"),
        }
        for registro, linha in registros
    ]


def _apensos(pagina: _Pagina, id_cnj: str) -> _Vinculos:
    """Os processos da seção dos apensos, com uma linha por volume na página; o número pode ser antigo."""
    colunas = ("file_path", "n_processo", "av", "volume", "folhas", "classe", "obs")
    registros = registros_da_tabela(tabela_da_secao(pagina.doc, _APENSOS), str(pagina.arquivo), "apensos", colunas)
    vinculos = []
    for registro, linha in registros:
        numero = _numero_da_celula(registro.get("n_processo") or "")
        if numero and not _mesmo_numero(numero, id_cnj):
            vinculos.append({
                "sentido": "relacionado",
                "processo_vinculado": numero,
                "id_vinculado": codigo_do_link(css_first(linha, _LINK_DO_PROCESSO)),
                "classe": (registro.get("classe") or "").strip(" -") or None,
                "relacao": _APENSOS,
            })
    return vinculos


def _declara_que_nao_ha(doc: HtmlElement) -> bool:
    """Se as três seções da página dizem por escrito que não há nada nelas; a que falta não conta."""
    return all(diz_que_nao_ha(tabela_da_secao(doc, titulo)) for titulo in (_ORIGENS, _SUBPROCESSOS, _APENSOS))
