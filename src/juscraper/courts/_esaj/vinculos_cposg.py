"""Leitura dos vínculos nas páginas do ``cposg``, para o ``vinculos`` da família.

A busca de um número no 2º grau traz os recursos dele, com o mesmo número (a apelação) ou com número próprio (o
agravo de instrumento), ou a página do próprio processo, quando o número é de um que começou no tribunal. A página
aponta outros processos em quatro lugares: "Números de 1ª Instância", o link "Processo Principal" do incidente,
a seção dos recursos dentro do recurso (:data:`_RECURSOS`) e "Apensos / Vinculados".
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any, NamedTuple

from ...common.cnj import comecou_no_tribunal, split_cnj
from ...core.failures import MOTIVO_RESPOSTA_INESPERADA
from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ...utils.vinculos import linha_sem_informacao, linhas_do_processo
from .cpopg_parse import codigo_do_link, registros_da_tabela
from .cposg_parse import cabecalho_da_pagina, linhas_da_primeira_instancia, tabelas_de_detalhe
from .falhas_processo import codigo_do_arquivo
from .secoes import tabela_da_secao, texto_da_celula
from .vinculos_parse import INCIDENTES, RESULTADO_DA_BUSCA, cnj_do_texto, diz_que_nao_ha, ler_paginas

_ORIGENS = "Números de 1ª Instância"
#: O título da seção dos recursos dentro do recurso: o do TJSP e o dos outros cinco.
_RECURSOS = ("Subprocessos e Recursos", INCIDENTES)
_APENSOS = "Apensos / Vinculados"
_LINK_DO_PROCESSO = "a[href*='processo.codigo=']"

_MARCA_DE_PRINCIPAL = "(Principal)"
_Vinculos = list[dict[str, Any]]


class NumeroAntigo(NamedTuple):
    """Como o tribunal escrevia o número antes do CNJ, para reconhecer nele o processo pedido.

    ``padrao`` tem os grupos ``foro``, ``ano`` e ``num`` (o sequencial), que estão também no CNJ. ``foros`` dá o
    foro do CNJ dos que mudaram de código, pelo texto do grupo; o dos demais é o antigo, de três dígitos, com um
    zero na frente.
    """

    padrao: re.Pattern[str]
    foros: Mapping[str, str] = MappingProxyType({})

    def e_o_cnj(self, numero: str, id_cnj: str) -> bool:
        """Se ``numero`` é o antigo de que o ``id_cnj`` saiu."""
        antigo = self.padrao.match(numero)
        if antigo is None:
            return False
        partes = split_cnj(id_cnj)
        return (
            self.foros.get(antigo["foro"], f"0{antigo['foro'][:3]}") == partes["orgao"]
            and str(partes["ano"]).endswith(antigo["ano"])
            and int(antigo["num"]) == int(partes["num"])
        )


class _Pedido(NamedTuple):
    """O número pedido e como o tribunal o escrevia antes do CNJ; ``antigo`` é ``None`` onde isso não foi medido."""

    id_cnj: str
    antigo: NumeroAntigo | None

    def e(self, numero: str) -> bool:
        """Se ``numero`` é o pedido, no CNJ ou no formato antigo; na dúvida, não é, e a linha fica."""
        return numero == self.id_cnj or (self.antigo is not None and self.antigo.e_o_cnj(numero, self.id_cnj))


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


def linhas_das_paginas_do_cposg(
    arquivos: list[Path], consulta: dict[str, Any], antigo: NumeroAntigo | None = None,
) -> list[dict[str, Any]]:
    """As linhas de um número, das páginas que a busca do ``cposg`` trouxe, para ``vinculos_do_processo``."""
    paginas, recusadas = ler_paginas(arquivos, _ler_pagina)
    vinculos = _vinculos_das_paginas(paginas, _Pedido(consulta["id_cnj"], antigo))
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


def _vinculos_das_paginas(paginas: list[_Pagina], pedido: _Pedido) -> _Vinculos:
    """Os recursos da busca e o que as páginas de mesmo número apontam.

    Os incidentes da busca vêm por último: o que a seção dos recursos também cita fica com a data dela.
    """
    da_busca = [pagina for pagina in paginas if not _e_o_pedido(pagina, pedido)]
    return [
        *(_da_busca(pagina, pedido) for pagina in da_busca if not pagina.principais),
        # O que a página do agravo aponta é do agravo, e não do principal pedido: um nível só.
        *(vinculo for pagina in paginas if pagina.numero == pedido.id_cnj for vinculo in _apontados(pagina, pedido)),
        *(_da_busca(pagina, pedido) for pagina in da_busca if pagina.principais),
    ]


def _e_o_pedido(pagina: _Pagina, pedido: _Pedido) -> bool:
    """Se a página é a do próprio processo pedido, e não a de um recurso com o número dele."""
    return (
        pagina.numero == pedido.id_cnj
        and comecou_no_tribunal(pedido.id_cnj)
        and pedido.id_cnj not in {numero for numero, _ in pagina.principais}
    )


def _da_busca(pagina: _Pagina, pedido: _Pedido) -> dict[str, Any]:
    """O recurso que a busca do número trouxe."""
    return {
        "sentido": "derivado" if pagina.numero == pedido.id_cnj or _aponta(pagina, pedido) else "relacionado",
        "processo_vinculado": pagina.numero,
        "id_vinculado": codigo_do_arquivo(pagina.arquivo),
        "classe": pagina.classe,
        "relacao": RESULTADO_DA_BUSCA,
    }


def _aponta(pagina: _Pagina, pedido: _Pedido) -> bool:
    """Se a página dá ``id_cnj`` como o principal dela."""
    principais = {numero for numero, _ in pagina.principais} - {None}
    if principais:
        # O incidente de outro recurso (os embargos de um agravo) é dele, mesmo com o pedido na 1ª instância.
        return pedido.id_cnj in principais
    return any(
        pedido.e(origem.numero) and _e_a_principal(origem, pagina.origens) for origem in pagina.origens
    )


def _e_a_principal(origem: _Origem, origens: list[_Origem]) -> bool:
    """Se a página diz que ``origem`` é o principal: a marcada "(Principal)" ou a única."""
    return origem.marcada or len({outra.numero for outra in origens}) == 1


def _apontados(pagina: _Pagina, pedido: _Pedido) -> _Vinculos:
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
            if numero not in (None, pedido.id_cnj)
        ),
        *(
            {
                # O número dado no 1º grau é o principal do recurso; os outros que a página lista ao lado dele, não.
                "sentido": (
                    "principal" if comecou_no_tribunal(pedido.id_cnj) and _e_a_principal(origem, pagina.origens)
                    else "relacionado"
                ),
                "processo_vinculado": origem.numero,
                "id_vinculado": origem.codigo,
                "relacao": _ORIGENS,
            }
            for origem in pagina.origens
            if not pedido.e(origem.numero)
        ),
        *_subprocessos(pagina),
        *_apensos(pagina, pedido),
    ]


def _subprocessos(pagina: _Pagina) -> _Vinculos:
    """Os recursos dentro do recurso: só com o código ("Embargos de Declaração Cível - 50000") ou com número próprio.

    O número próprio vem entre parênteses, depois da classe: "Agravo Interno Cível (0003270-78.2022.8.04.0000)".
    """
    vinculos = []
    for titulo in _RECURSOS:
        tabela = tabela_da_secao(pagina.doc, titulo)
        registros = registros_da_tabela(tabela, str(pagina.arquivo), "subprocessos", ("file_path", "data", "classe"))
        for registro, linha in registros:
            classe = registro.get("classe") or ""
            numero = cnj_do_texto(classe)
            vinculos.append({
                "sentido": "derivado",
                "processo_vinculado": numero,
                "id_vinculado": codigo_do_link(css_first(linha, _LINK_DO_PROCESSO)),
                "classe": (classe.rsplit("(", 1)[0].strip() if numero else classe) or None,
                "relacao": titulo,
                "data": registro.get("data"),
            })
    return vinculos


def _apensos(pagina: _Pagina, pedido: _Pedido) -> _Vinculos:
    """Os processos da seção dos apensos, com uma linha por volume na página; o número pode ser antigo."""
    colunas = ("file_path", "n_processo", "av", "volume", "folhas", "classe", "obs")
    registros = registros_da_tabela(tabela_da_secao(pagina.doc, _APENSOS), str(pagina.arquivo), "apensos", colunas)
    vinculos = []
    for registro, linha in registros:
        numero = _numero_da_celula(registro.get("n_processo") or "")
        if numero and not pedido.e(numero):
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
    return (
        all(diz_que_nao_ha(tabela_da_secao(doc, titulo)) for titulo in (_ORIGENS, _APENSOS))
        and any(diz_que_nao_ha(tabela_da_secao(doc, titulo)) for titulo in _RECURSOS)
    )
