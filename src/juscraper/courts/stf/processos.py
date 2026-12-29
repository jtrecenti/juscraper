"""Leitura do acompanhamento processual do STF: o cabeçalho do processo e as abas da página dele.

O portal monta a página com um pedido por aba. O cabeçalho vem da página de
impressão (``verImpressao.asp``), igual ao da página comum (``detalhe.asp``) e
umas quatro vezes menor (16 KB contra 70 KB, em 27/12/2026). O incidente que
não existe responde 200 nas duas, sem o cabeçalho.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple
from urllib.parse import urljoin

from juscraper.common.cnj import CNJ_FORMATADO_RE
from juscraper.common.datas import ler_data_br
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import html_para_texto
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import linha_com_colunas
from juscraper.core.html import (
    HtmlElement,
    css_first,
    css_select,
    element_classes,
    inner_html,
    parse_html,
)
from juscraper.core.tabelas import tabela

from .pecas import ProcessoNaoEncontradoError, texto_do_elemento

PASTA_DO_PORTAL = "https://portal.stf.jus.br/processos/"
CABECALHO_URL = f"{PASTA_DO_PORTAL}verImpressao.asp"

_CHAVE = ("processo", "incidente")
_CABECALHO = (
    *_CHAVE, "classe", "id_cnj", "relator", "relator_acordao", "relator_ultimo_incidente", "ultimo_incidente",
    "meio", "publicidade", "marcadores",
)
_ANDAMENTO = ("data", "movimento", "julgador", "observacao", "invalido", "documentos")

_RELATOR_DO_INCIDENTE = re.compile(r"(.*?)\s*\(([^()]*)\)")
_PUBLICIDADES = frozenset({"Público", "Sigiloso", "Segredo de Justiça"})
# "FULANO (40645/BA, 2251-A/RJ)", e também "01503/A/DF", "A1656/AM" e "DF024774/"; o parêntese com outra coisa
# é do nome.
_INSCRICAO = r"[A-Z]{0,2}\d[\d.]*[- ]?[A-Z]?/(?:[A-Z]/)?(?:[A-Z]{2})?/?"
_NOME_COM_OAB = re.compile(rf"(.+?)\s*\(({_INSCRICAO}(?:\s*,\s*{_INSCRICAO})*)\)")
_ENVIADO = re.compile(r"Enviado por\s*(.*?)\s*em (\d{2}/\d{2}/\d{4})")
_RECEBIDO = re.compile(r"Recebido em (\d{2}/\d{2}/\d{4})")

_DADOS_DA_PROCEDENCIA = {
    "Data de Protocolo": "data_protocolo",
    "Órgão de Origem": "orgao_origem",
    "Origem": "origem",
    "Número de Origem": "numero_origem",
}
_DADOS_DOS_QUADROS = {"Volumes": "volumes", "Folhas": "folhas", "Apensos": "apensos"}
_INFORMACOES = ("assunto", *_DADOS_DA_PROCEDENCIA.values(), *_DADOS_DOS_QUADROS.values())


def _inesperada(o_que: str) -> PaginaInesperadaError:
    return PaginaInesperadaError(f"STF: {o_que}.", tribunal="STF", etapa="acompanhamento processual")


def parse_cabecalho(html: str, incidente: str) -> dict[str, Any]:
    """Os dados do cabeçalho da página do processo, com as colunas de ``processos``.

    Raises:
        ProcessoNaoEncontradoError: A página vem sem o cabeçalho, como na do incidente que não existe.
        PaginaInesperadaError: Outra página.
    """
    pagina = parse_html(html)
    if css_first(pagina, "#dados-processo") is None:
        raise _inesperada(f"a página do incidente {incidente} não é a do processo")
    processo = css_first(pagina, "#classe-numero-processo")
    if processo is None:
        raise ProcessoNaoEncontradoError(f"de incidente {incidente}")
    numero = CNJ_FORMATADO_RE.search(texto_do_elemento(css_first(pagina, ".processo-rotulo")))
    return {
        "processo": " ".join(str(processo.get("value", "")).split()) or None,
        "incidente": incidente,
        "classe": texto_do_elemento(css_first(pagina, ".processo-classe")) or None,
        "id_cnj": numero[0] if numero else None,  # "Sem número único" nos antigos
        **_relatores(pagina),
        **_etiquetas(pagina),
    }


def _relatores(pagina: HtmlElement) -> dict[str, str | None]:
    linhas = [texto_do_elemento(linha).partition(":") for linha in css_select(pagina, ".processo-dados")]
    pessoas = {rotulo.strip(): nome.strip() or None for rotulo, _, nome in linhas}
    do_incidente = pessoas.get("Relator(a) do último incidente")
    com_sigla = _RELATOR_DO_INCIDENTE.fullmatch(do_incidente or "")
    return {
        "relator": pessoas.get("Relator(a)"),
        "relator_acordao": pessoas.get("Redator do acórdão"),
        "relator_ultimo_incidente": com_sigla[1] if com_sigla else do_incidente,
        "ultimo_incidente": com_sigla[2] if com_sigla else None,
    }


def _etiquetas(pagina: HtmlElement) -> dict[str, Any]:
    """O meio, o sigilo e as outras etiquetas do alto da página ("Medida Liminar", "Réu Preso")."""
    etiquetas = [texto_do_elemento(etiqueta) for etiqueta in css_select(pagina, ".processo-titulo .badge")]
    meio = next((e for e in etiquetas if e.startswith("Processo ")), None)
    publicidade = next((e for e in etiquetas if e in _PUBLICIDADES), None)
    return {
        "meio": meio.removeprefix("Processo ") if meio else None,
        "publicidade": publicidade,
        "marcadores": [e for e in etiquetas if e not in {meio, publicidade}],
    }


def parse_informacoes(html: str) -> dict[str, Any]:
    """Assunto, procedência e volumes, da aba "Informações"; o dado que o portal não traz sai ``None``."""
    aba = css_first(parse_html(html), "#informacoes-completas")
    if aba is None:
        raise _inesperada("a aba de informações veio sem os dados")
    dados: dict[str, Any] = dict.fromkeys(_INFORMACOES)
    dados["assunto"] = [
        " | ".join(parte.strip() for parte in texto_do_elemento(item).split("|") if parte.strip())
        for item in css_select(aba, ".informacoes__assunto li")
    ]
    for rotulo in css_select(aba, ".processo-detalhes-bold"):
        coluna = _DADOS_DA_PROCEDENCIA.get(texto_do_elemento(rotulo).rstrip(":"))
        if coluna is not None:
            dados[coluna] = texto_do_elemento(rotulo.getnext()) or None
    for quadro in css_select(aba, ".processo-quadro"):
        coluna = _DADOS_DOS_QUADROS.get(texto_do_elemento(css_first(quadro, ".rotulo")))
        numero = texto_do_elemento(css_first(quadro, ".numero"))
        if coluna is not None and numero.isdecimal():
            dados[coluna] = int(numero)
    dados["data_protocolo"] = ler_data_br(dados["data_protocolo"])
    return dados


def parse_partes(html: str) -> list[dict[str, Any]]:
    """Uma linha por parte ou advogado, na ordem do portal; vazia no processo que não as mostra.

    O portal junta num bloco os advogados de uma parte e repete o último, às
    vezes mais de uma vez: a repetição dentro do bloco sai.
    """
    aba = css_first(parse_html(html), "#todas-partes")
    if aba is None:
        raise _inesperada("a aba de partes veio sem a lista")
    return [_parte(tipo, nome) for bloco in css_select(aba, ".processo-partes") for tipo, nome in _do_bloco(bloco)]


def _do_bloco(bloco: HtmlElement) -> dict[tuple[str, str], None]:
    tipos, nomes = (map(texto_do_elemento, css_select(bloco, classe)) for classe in (".detalhe-parte", ".nome-parte"))
    return dict.fromkeys(zip(tipos, nomes, strict=True))


def _parte(tipo: str, nome: str) -> dict[str, Any]:
    com_oab = _NOME_COM_OAB.fullmatch(nome)
    return {
        "tipo": tipo or None,
        "nome": (com_oab[1] if com_oab else nome) or None,
        "oab": com_oab[2] if com_oab else None,
    }


def parse_andamentos(html: str) -> list[dict[str, Any]]:
    """Uma linha por andamento, do mais novo ao mais antigo; lê também a aba de decisões, de mesmo formato."""
    aba = css_first(parse_html(html), ".processo-andamentos")
    if aba is None:
        raise _inesperada("a aba de andamentos ou de decisões veio sem a lista")
    return [_andamento(item) for item in css_select(aba, ".andamento-item")]


def _andamento(item: HtmlElement) -> dict[str, Any]:
    nome = css_first(item, ".andamento-nome")
    observacao = css_first(item, ".col-md-9")
    return {
        "data": ler_data_br(texto_do_elemento(css_first(item, ".andamento-data"))),
        "movimento": texto_do_elemento(nome) or None,
        "julgador": texto_do_elemento(css_first(item, ".andamento-julgador")) or None,
        "observacao": None if observacao is None else html_para_texto(inner_html(observacao)) or None,
        # O portal risca o andamento lançado por engano e o mantém na lista.
        "invalido": nome is not None and "andamento-invalido" in element_classes(nome),
        "documentos": [
            {"titulo": texto_do_elemento(link) or None, "url": urljoin(PASTA_DO_PORTAL, link.get("href"))}
            for link in css_select(item, ".andamento-docs a[href]")
        ],
    }


def parse_deslocamentos(html: str) -> list[dict[str, Any]]:
    """Uma linha por deslocamento, na ordem do portal; vazia no processo que não os mostra."""
    if not html.strip():
        return []
    itens = css_select(parse_html(html), ".lista-dados")
    if not itens:
        raise _inesperada("a aba de deslocamentos veio sem a lista")
    return [_deslocamento(item) for item in itens]


def _primeiro(padrao: re.Pattern[str], textos: list[str]) -> re.Match[str] | None:
    return next((achado for texto in textos if (achado := padrao.fullmatch(texto))), None)


def _deslocamento(item: HtmlElement) -> dict[str, Any]:
    textos = [texto_do_elemento(campo) for campo in css_select(item, ".processo-detalhes")]
    enviado = _primeiro(_ENVIADO, textos)
    recebido = _primeiro(_RECEBIDO, textos)
    guia = next((texto for texto in textos if texto.startswith("Guia")), "")
    return {
        "destino": texto_do_elemento(css_first(item, "span.processo-detalhes-bold")) or None,
        "remetente": enviado[1] or None if enviado else None,
        "data_envio": ler_data_br(enviado[2]) if enviado else None,
        "data_recebimento": ler_data_br(recebido[1]) if recebido else None,
        "guia": guia.removeprefix("Guia").strip() or None,
    }


class _AbaEmTabela(NamedTuple):
    """Uma aba que vira tabela: o parser e as colunas."""

    ler: Callable[[str], list[dict[str, Any]]]
    colunas: tuple[str, ...]


_TABELAS = {
    "partes": _AbaEmTabela(parse_partes, ("tipo", "nome", "oab")),
    "andamentos": _AbaEmTabela(parse_andamentos, _ANDAMENTO),
    "decisoes": _AbaEmTabela(parse_andamentos, _ANDAMENTO),
    "deslocamentos": _AbaEmTabela(
        parse_deslocamentos, ("destino", "remetente", "data_envio", "data_recebimento", "guia")
    ),
}

ENDERECO_DA_ABA = {
    "informacoes": f"{PASTA_DO_PORTAL}abaInformacoes.asp",
    "partes": f"{PASTA_DO_PORTAL}abaPartes.asp",
    "andamentos": f"{PASTA_DO_PORTAL}abaAndamentos.asp",
    "decisoes": f"{PASTA_DO_PORTAL}abaDecisoes.asp",
    "deslocamentos": f"{PASTA_DO_PORTAL}abaDeslocamentos.asp",
}


class ConsultaDoProcesso(NamedTuple):
    """As linhas de cada tabela de um processo, pelo nome dela, e o motivo da falha."""

    linhas: dict[str, list[dict[str, Any]]]
    motivo: str | None


def ler_processo(cabecalho: dict[str, Any], paginas: dict[str, str]) -> ConsultaDoProcesso:
    """As linhas do processo, do cabeçalho já lido e do HTML de cada aba pedida."""
    if "informacoes" in paginas:
        cabecalho = {**cabecalho, **parse_informacoes(paginas["informacoes"])}
    chave = {coluna: cabecalho[coluna] for coluna in _CHAVE}
    linhas = {
        aba: [{**chave, **linha} for linha in _TABELAS[aba].ler(html)]
        for aba, html in paginas.items() if aba in _TABELAS
    }
    return ConsultaDoProcesso({"processos": [cabecalho], **linhas}, None)


def colunas_das_tabelas(abas: Sequence[str]) -> dict[str, list[str]]:
    """As tabelas da chamada com as ``abas``, e as colunas de cada uma; a aba que não foi pedida não entra."""
    informacoes = _INFORMACOES if "informacoes" in abas else ()
    return {
        "processos": [*_CABECALHO, *informacoes, "motivo_falha"],
        **{aba: [*_CHAVE, *_TABELAS[aba].colunas] for aba in abas if aba in _TABELAS},
    }


def tabelas_dos_processos(consultas: list[ConsultaDoProcesso], abas: Sequence[str]) -> dict[str, pd.DataFrame]:
    """As tabelas das consultas juntas, sempre com as mesmas colunas."""
    tabelas = {
        nome: tabela(
            [linha_com_colunas(linha, colunas) for consulta in consultas for linha in consulta.linhas.get(nome, [])],
            colunas,
        )
        for nome, colunas in colunas_das_tabelas(abas).items()
    }
    if "informacoes" in abas:  # Int64: com o vazio, o inteiro viraria float
        tabelas["processos"] = tabelas["processos"].astype(dict.fromkeys(_DADOS_DOS_QUADROS.values(), "Int64"))
    return tabelas
