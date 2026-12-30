"""Captura prints das páginas oficiais que cada método de coleta do juscraper consulta.

Uso, na raiz do repositório::

    uv run python scripts/capturar_prints_docs.py                      # todas as entradas
    uv run python scripts/capturar_prints_docs.py --apenas tjsp,stf    # só algumas siglas
    uv run python scripts/capturar_prints_docs.py --apenas stf --com-janela

Para cada entrada de ``ENTRADAS`` (sigla, método e endereço da página que uma
pessoa usaria no navegador), o script abre a página no Chromium do Playwright
(1366x900, ``pt-BR``), espera o carregamento, fecha o aviso de cookies quando
há um botão óbvio, executa as ações simples da entrada (por exemplo, pesquisar
"dano moral" num formulário sem captcha) e salva a área visível em JPEG em
``docs/_static/prints/<sigla>-<metodo>.jpg``.

Métodos que usam a mesma página de outro (``mesmo_que``) não geram visita nova:
apontam no manifesto para o arquivo da outra entrada. O manifesto,
``docs/_static/prints/manifesto.json``, traz por entrada a sigla, o método, o
endereço, o arquivo (ou ``null``), o que a imagem mostra, a legenda, o erro (ou
``null``) e a data da captura. Com ``--apenas``, só as entradas pedidas (por
sigla ou por ``<sigla>-<metodo>``) e as que reaproveitam a captura delas mudam
no manifesto.

As entradas com ``headless=False`` abrem uma janela do Chromium: são os sites
cujo firewall recusa o navegador headless. Por isso o script precisa de uma
sessão com tela.

A lista de métodos segue ``scripts/tabela_cobertura.py --json``: os endpoints
de consulta que não são stub. Os catálogos auxiliares (``listar_classes``,
``listar_assuntos`` e afins) ficam de fora. Nenhuma página exige login: nos
agregadores que pedem conta ou chave (Jus.br, PDPJ, DataJud), o print é da
página pública que apresenta o serviço.

Depende do extra ``navegador`` (``uv sync --extra navegador`` e
``uv run playwright install chromium``).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Locator, Page, Playwright, ViewportSize

RAIZ = Path(__file__).resolve().parents[1]
PASTA = RAIZ / "docs" / "_static" / "prints"
MANIFESTO = PASTA / "manifesto.json"

VIEWPORT: ViewportSize = {"width": 1366, "height": 900}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36"
)
QUALIDADE_JPEG = 72
PAUSA_ENTRE_PAGINAS = 2.0
TIMEOUT_NAVEGACAO_MS = 60_000
TIMEOUT_REDE_OCIOSA_MS = 15_000
ESPERA_EXTRA = 3.0
TERMO = "dano moral"

# Textos de botões que fecham avisos de cookies e LGPD. Só o texto inteiro do
# botão conta, para não clicar em "OK" de outro contexto por engano.
BOTOES_DE_AVISO = re.compile(
    r"^\s*(aceitar( todos)?( os)?( cookies)?|aceito|concordo|ok|entendi|ciente|"
    r"prosseguir|fechar aviso|permitir( todos)?( os)?( cookies)?)\s*$",
    re.IGNORECASE,
)

Mostra = Literal["formulário", "resultado", "página do serviço"]
# Ação simples: ("preencher", seletor, texto), ("clicar", seletor, ""),
# ("esperar", seletor, "") para aguardar um elemento do resultado,
# ("borrar", seletor, "") para esconder texto com dados de pessoas (nomes de
# partes) ou ("rolar", seletor, "<folga em pixels>") para levar o resultado ao
# alto da tela.
Acao = tuple[Literal["preencher", "clicar", "esperar", "borrar", "rolar"], str, str]


@dataclass(frozen=True)
class Entrada:
    """Uma página a capturar: o método do juscraper e a página web equivalente."""

    sigla: str
    metodo: str
    url: str
    mostra: Mostra
    legenda: str
    acoes: tuple[Acao, ...] = ()
    mesmo_que: str | None = None  # "<sigla>-<metodo>" cuja captura é reaproveitada
    headless: bool = True
    observacao: str | None = None
    # Legenda usada quando as ações falham e o print fica só com o formulário.
    legenda_formulario: str | None = None
    # Motivo para não visitar a página (bloqueio conferido antes); o arquivo fica null.
    sem_print: str | None = None

    @property
    def chave(self) -> str:
        """Nome do arquivo, sem extensão."""
        return f"{self.sigla}-{self.metodo}"


@dataclass
class Resultado:
    """O que a captura de uma entrada produziu."""

    arquivo: str | None = None
    mostra: str | None = None
    erro: str | None = None
    avisos: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Entradas
# ---------------------------------------------------------------------------

_ESAJ_CJSG_BUSCA: tuple[Acao, ...] = (
    ("preencher", '[id="iddados.buscaInteiroTeor"], [id="iddados.buscaInacordao"]', TERMO),
    ("clicar", "#pbSubmit", ""),
    ("esperar", r"text=/Resultados\s+1\s+a/", ""),
    ("rolar", '[id="iddados.buscaInteiroTeor"], [id="iddados.buscaInacordao"]', "60"),
)
_ESAJ_CJPG_BUSCA: tuple[Acao, ...] = (
    ("preencher", '[id="iddadosConsulta.pesquisaLivre"]', TERMO),
    ("clicar", "#pbSubmit", ""),
    ("esperar", r"text=/Resultados\s+1\s+a/", ""),
    # O trecho de cada sentença traz o nome das partes: fica borrado no print.
    ("borrar", 'tr.fonte div[align="justify"]', ""),
    ("rolar", '[id="iddadosConsulta.pesquisaLivre"]', "60"),
)


def _esaj(sigla: str, nome: str, base: str, cposg: str | None, metodos: Sequence[str]) -> list[Entrada]:
    """As entradas de um tribunal do eSAJ, a partir da raiz e do caminho do 2º grau."""
    entradas: list[Entrada] = []
    cjsg = f"{sigla}-cjsg"
    for metodo in metodos:
        if metodo == "cjsg":
            entradas.append(Entrada(
                sigla, metodo, f"{base}cjsg/consultaCompleta.do", "resultado",
                f"Resultado da busca de jurisprudência do {nome} (e-SAJ) por \"{TERMO}\": "
                "a lista de acórdãos que o método cjsg percorre e organiza numa tabela.",
                acoes=_ESAJ_CJSG_BUSCA,
                legenda_formulario=f"Formulário de busca de jurisprudência do {nome} (e-SAJ), "
                "que o método cjsg preenche por você.",
            ))
        elif metodo == "cjpg":
            entradas.append(Entrada(
                sigla, metodo, f"{base}cjpg/", "resultado",
                f"Resultado da consulta de julgados de 1º grau do {nome} (e-SAJ) por \"{TERMO}\": "
                "as sentenças que o método cjpg percorre e organiza numa tabela.",
                acoes=_ESAJ_CJPG_BUSCA,
                observacao="trechos das sentenças borrados no print, para não expor nomes de partes",
                legenda_formulario=f"Formulário da consulta de julgados de 1º grau do {nome} (e-SAJ), "
                "que o método cjpg preenche por você.",
            ))
        elif metodo == "cpopg":
            entradas.append(Entrada(
                sigla, metodo, f"{base}cpopg/open.do", "formulário",
                f"Consulta de processos de 1º grau do {nome} (e-SAJ), que o método cpopg "
                "preenche por você com cada número de processo.",
            ))
        elif metodo == "cposg":
            entradas.append(Entrada(
                sigla, metodo, f"{base}{cposg}open.do", "formulário",
                f"Consulta de processos de 2º grau do {nome} (e-SAJ), que o método cposg "
                "preenche por você com cada número de processo.",
            ))
        elif metodo == "baixar_acordao_por_processo":
            if sigla == "tjsp":
                entradas.append(Entrada(
                    sigla, metodo, f"{base}{cposg}open.do", "formulário",
                    f"Consulta de processos de 2º grau do {nome} (e-SAJ): a partir dela, o "
                    "método baixar_acordao_por_processo encontra e baixa o PDF do acórdão.",
                    mesmo_que=f"{sigla}-cposg",
                ))
            else:
                entradas.append(Entrada(
                    sigla, metodo, f"{base}{cposg}open.do", "formulário",
                    f"Consulta de processos de 2º grau do {nome} (e-SAJ): a partir dela, o "
                    "método baixar_acordao_por_processo encontra e baixa o PDF do acórdão.",
                ))
        elif metodo == "baixar_acordaos_por_processo":
            entradas.append(Entrada(
                sigla, metodo, f"{base}{cposg}open.do", "formulário",
                f"Consulta de processos de 2º grau do {nome} (e-SAJ), de onde o método "
                "baixar_acordaos_por_processo baixa os PDFs dos acórdãos de uma lista de processos.",
                mesmo_que=f"{sigla}-baixar_acordao_por_processo" if sigla != "tjsp" else f"{sigla}-cposg",
            ))
        elif metodo in ("baixar_acordao", "baixar_acordaos"):
            entradas.append(Entrada(
                sigla, metodo, f"{base}cjsg/consultaCompleta.do", "resultado",
                f"Busca de jurisprudência do {nome} (e-SAJ): cada acórdão da lista tem um PDF, "
                f"que o método {metodo} baixa por você.",
                mesmo_que=cjsg,
            ))
        elif metodo in ("baixar_sentenca", "baixar_sentencas"):
            entradas.append(Entrada(
                sigla, metodo, f"{base}cjpg/", "resultado",
                f"Consulta de julgados de 1º grau do {nome} (e-SAJ): cada sentença da lista "
                f"tem um documento, que o método {metodo} baixa por você.",
                mesmo_que=f"{sigla}-cjpg",
            ))
        else:  # pragma: no cover - proteção contra método esquecido
            raise ValueError(f"método do e-SAJ sem entrada: {metodo}")
    return entradas


def _cjsg(sigla: str, nome: str, url: str, portal: str, *, headless: bool = True) -> Entrada:
    """Entrada do formulário de busca de jurisprudência de 2º grau."""
    return Entrada(
        sigla, "cjsg", url, "formulário",
        f"Formulário de busca de jurisprudência do {nome} ({portal}), que o método cjsg "
        "preenche por você.",
        headless=headless,
    )


_STM_JURIS = "https://jurisprudencia.stm.jus.br/consulta.php?search_filter_option=jurisprudencia"

ENTRADAS: list[Entrada] = [
    # STF
    Entrada(
        "stf", "listar_decisoes", "https://jurisprudencia.stf.jus.br/pages/search", "formulário",
        "Pesquisa de jurisprudência do STF, que o método listar_decisoes faz por você, "
        "página a página.",
    ),
    Entrada(
        "stf", "contar_decisoes", "https://jurisprudencia.stf.jus.br/pages/search", "formulário",
        "Pesquisa de jurisprudência do STF: o método contar_decisoes devolve quantos acórdãos e "
        "quantas monocráticas a busca encontra, sem baixar a lista.",
        mesmo_que="stf-listar_decisoes",
    ),
    Entrada(
        "stf", "listar_facetas", "https://jurisprudencia.stf.jus.br/pages/search", "formulário",
        "Pesquisa de jurisprudência do STF: o método listar_facetas devolve os números que o portal "
        "mostra ao lado dos filtros, por classe, ministro, UF e órgão.",
        mesmo_que="stf-listar_decisoes",
    ),
    Entrada(
        "stf", "baixar_acordaos", "https://jurisprudencia.stf.jus.br/pages/search", "formulário",
        "Pesquisa de jurisprudência do STF, de onde sai o endereço do PDF que o método baixar_acordaos baixa.",
        mesmo_que="stf-listar_decisoes",
    ),
    Entrada(
        "stf", "consultar_processos", "https://portal.stf.jus.br/processos/detalhe.asp?incidente=1480210", "resultado",
        "Página de acompanhamento processual do STF, com as abas que o método consultar_processos "
        "organiza em tabelas.",
    ),
    Entrada(
        "stf", "listar_pecas",
        "https://redir.stf.jus.br/estfvisualizadorpub/jsp/consultarprocessoeletronico/"
        "ConsultarProcessoEletronico.jsf?seqobjetoincidente=2224694",
        "resultado",
        "Visualizador de autos do STF, com a árvore de peças do processo que o método "
        "listar_pecas organiza numa tabela.",
    ),
    *(
        Entrada(
            "stf", metodo,
            "https://redir.stf.jus.br/estfvisualizadorpub/jsp/consultarprocessoeletronico/"
            "ConsultarProcessoEletronico.jsf?seqobjetoincidente=2224694",
            "resultado",
            f"Visualizador de autos do STF: o método {metodo} baixa em PDF {o_que} da árvore.",
            mesmo_que="stf-listar_pecas",
        )
        for metodo, o_que in (("baixar_peca", "uma peça"), ("baixar_pecas", "as peças escolhidas"))
    ),
    Entrada(
        "stf", "listar_audiencias",
        "https://portal.stf.jus.br/audienciapublica/audienciaPublica.asp?tipo=realizada", "resultado",
        "Lista de audiências públicas do STF, que o método listar_audiencias organiza numa tabela.",
    ),
    *(
        Entrada(
            "stf", metodo,
            "https://portal.stf.jus.br/audienciapublica/audienciaPublica.asp?tipo=realizada", "resultado",
            f"Lista de audiências públicas do STF: o método {metodo} baixa {o_que} dela.",
            mesmo_que="stf-listar_audiencias",
        )
        for metodo, o_que in (
            ("baixar_documento_audiencia", "um documento"),
            ("baixar_documentos_audiencias", "os documentos escolhidos"),
        )
    ),
    # TSE
    Entrada(
        "tse", "baixar_inteiro_teor", "https://jurisprudencia.tse.jus.br/", "página do serviço",
        "Portal de jurisprudência do TSE, onde fica o inteiro teor que o método "
        "baixar_inteiro_teor baixa em PDF.",
        headless=False,  # o Akamai do TSE recusa o Chromium headless ("Access Denied")
    ),
    Entrada(
        "tse", "baixar_inteiros_teores", "https://jurisprudencia.tse.jus.br/", "página do serviço",
        "Portal de jurisprudência do TSE: o método baixar_inteiros_teores baixa o inteiro teor "
        "de vários julgados de uma vez.",
        mesmo_que="tse-baixar_inteiro_teor",
    ),
    # STM
    Entrada(
        "stm", "cjsg", _STM_JURIS, "resultado",
        "Aba de jurisprudência do portal do STM, com a busca e a lista de acórdãos que o método "
        "cjsg percorre e organiza numa tabela.",
    ),
    Entrada(
        "stm", "baixar_inteiro_teor", _STM_JURIS, "formulário",
        "Busca de jurisprudência do STM: cada acórdão encontrado tem um inteiro teor, que o "
        "método baixar_inteiro_teor baixa em PDF.",
        mesmo_que="stm-cjsg",
    ),
    Entrada(
        "stm", "baixar_inteiros_teores", _STM_JURIS, "formulário",
        "Busca de jurisprudência do STM: o método baixar_inteiros_teores baixa o inteiro teor "
        "de vários acórdãos de uma vez.",
        mesmo_que="stm-cjsg",
    ),
    Entrada(
        "stm", "baixar_modais", _STM_JURIS, "formulário",
        "Busca de jurisprudência do STM: as janelas de cada acórdão (referência legislativa, "
        "notas e indexação) são lidas pelo método baixar_modais.",
        mesmo_que="stm-cjsg",
    ),
    # A raiz abre a aba "Processos" com a pesquisa avançada; a URL da aba
    # (consulta.php?search_filter_option=feitos) já lista processos, com nomes de réus.
    Entrada(
        "stm", "listar_processos", "https://jurisprudencia.stm.jus.br/", "formulário",
        "Aba de processos do portal do STM, que o método listar_processos consulta por você.",
    ),
    Entrada(
        "stm", "movimentacoes", "https://jurisprudencia.stm.jus.br/", "formulário",
        "Aba de processos do portal do STM: o método movimentacoes abre as movimentações de "
        "cada processo listado.",
        mesmo_que="stm-listar_processos",
    ),
    Entrada(
        "stm", "listar_sessoes",
        "https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php"
        "?acao=consulta_publica/sessao_julgamento/index",
        "formulário",
        "Consulta pública de sessões de julgamento do STM (eproc), que o método listar_sessoes "
        "percorre por você.",
    ),
    Entrada(
        "stm", "pautas",
        "https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php"
        "?acao=consulta_publica/sessao_julgamento/index",
        "formulário",
        "Consulta pública de sessões de julgamento do STM (eproc): o método pautas traz os "
        "processos pautados em cada sessão.",
        mesmo_que="stm-listar_sessoes",
    ),
    # e-SAJ
    *_esaj("tjac", "TJAC", "https://esaj.tjac.jus.br/", "cposg5/",
           ["cjsg", "cpopg", "baixar_acordao_por_processo", "baixar_acordaos_por_processo"]),
    *_esaj("tjal", "TJAL", "https://www2.tjal.jus.br/", "cposg5/",
           ["cjsg", "cpopg", "baixar_acordao_por_processo", "baixar_acordaos_por_processo"]),
    *_esaj("tjam", "TJAM", "https://consultasaj.tjam.jus.br/", "cposgcr/",
           ["cjsg", "cpopg", "baixar_acordao_por_processo", "baixar_acordaos_por_processo"]),
    *_esaj("tjce", "TJCE", "https://esaj.tjce.jus.br/", "cposg/",
           ["cjsg", "cpopg", "baixar_acordao", "baixar_acordaos"]),
    *_esaj("tjms", "TJMS", "https://esaj.tjms.jus.br/", None,
           ["cjsg", "cjpg", "baixar_acordao", "baixar_acordaos", "baixar_sentenca", "baixar_sentencas"]),
    *_esaj("tjsp", "TJSP", "https://esaj.tjsp.jus.br/", "cposg/",
           ["cjsg", "cjpg", "cpopg", "cposg", "baixar_acordao", "baixar_acordaos",
            "baixar_acordao_por_processo", "baixar_acordaos_por_processo",
            "baixar_sentenca", "baixar_sentencas"]),
    # Tribunais estaduais com portal próprio
    _cjsg("tjba", "TJBA", "https://jurisprudencia.tjba.jus.br/", "portal de jurisprudência"),
    _cjsg("tjdft", "TJDFT", "https://jurisdf.tjdft.jus.br/", "JurisDF"),
    _cjsg("tjes", "TJES", "https://sistemas.tjes.jus.br/consulta-jurisprudencia/", "consulta de jurisprudência"),
    Entrada(
        "tjes", "cjpg", "https://sistemas.tjes.jus.br/consulta-jurisprudencia/", "formulário",
        "Consulta de jurisprudência do TJES, que também busca decisões de 1º grau: o método cjpg "
        "a preenche por você.",
        mesmo_que="tjes-cjsg",
    ),
    _cjsg("tjmg", "TJMG", "https://www5.tjmg.jus.br/jurisprudencia/formEspelhoAcordao.do", "pesquisa de acórdãos"),
    Entrada(
        "tjmg", "cposg", "https://www4.tjmg.jus.br/juridico/sf/", "formulário",
        "Andamento processual do TJMG, na aba de 2ª instância por número: o método cposg preenche "
        "a consulta por você com cada número de processo.",
        # A página abre na 1ª instância; a aba "Números" da 2ª instância é o segundo link.
        acoes=(("clicar", 'a:has-text("Números") >> nth=1', ""),),
        legenda_formulario="Andamento processual do TJMG, que tem a consulta de 2ª instância: o método "
        "cposg a preenche por você com cada número de processo.",
    ),
    _cjsg("tjmt", "TJMT", "https://jurisprudencia.tjmt.jus.br/", "portal de jurisprudência"),
    _cjsg("tjpa", "TJPA", "https://jurisprudencia.tjpa.jus.br/", "portal de jurisprudência"),
    _cjsg("tjpb", "TJPB", "https://pje-jurisprudencia.tjpb.jus.br/", "jurisprudência do PJe"),
    _cjsg("tjpe", "TJPE", "https://consultajurisprudencia.app.tjpe.jus.br/", "+Jurisprudência"),
    Entrada(
        "tjpe", "cpopg", "https://pje.cloud.tjpe.jus.br/1g/ConsultaPublica/listView.seam", "formulário",
        "Consulta pública do PJe de 1º grau do TJPE, que o método cpopg preenche por você com "
        "cada número de processo.",
    ),
    _cjsg("tjpi", "TJPI", "https://jurisprudencia.tjpi.jus.br/", "portal de jurisprudência"),
    _cjsg("tjpr", "TJPR", "https://portal.tjpr.jus.br/jurisprudencia/", "portal de jurisprudência"),
    _cjsg("tjrj", "TJRJ", "https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx", "e-JURIS"),
    # O Akamai do TJRN recusa o Chromium headless ("Access Denied"); com janela, abre.
    _cjsg("tjrn", "TJRN", "https://jurisprudencia.tjrn.jus.br/", "portal de jurisprudência", headless=False),
    _cjsg("tjro", "TJRO", "https://juris.tjro.jus.br/", "JURIS"),
    _cjsg("tjrr", "TJRR", "https://jurisprudencia.tjrr.jus.br/", "portal de jurisprudência"),
    _cjsg(
        "tjrs", "TJRS", "https://www.tjrs.jus.br/buscas/jurisprudencia/?aba=jurisprudencia",
        "busca de jurisprudência",
    ),
    _cjsg(
        "tjsc", "TJSC",
        "https://eprocwebcon.tjsc.jus.br/consulta1g/externo_controlador.php"
        "?acao=jurisprudencia@jurisprudencia/pesquisar",
        "eproc",
    ),
    _cjsg("tjto", "TJTO", "https://jurisprudencia.tjto.jus.br/", "portal de jurisprudência"),
    Entrada(
        "tjto", "cjsg_ementa", "https://jurisprudencia.tjto.jus.br/", "formulário",
        "Busca de jurisprudência do TJTO: o método cjsg_ementa traz também o texto da ementa "
        "de cada acórdão.",
        mesmo_que="tjto-cjsg",
    ),
    Entrada(
        "tjto", "cjpg", "https://jurisprudencia.tjto.jus.br/", "formulário",
        "Busca de jurisprudência do TJTO, que também cobre o 1º grau: o método cjpg a preenche "
        "por você.",
        mesmo_que="tjto-cjsg",
    ),
    # Tribunais regionais federais
    Entrada(
        "trf1", "cpopg", "https://pje1g-consultapublica.trf1.jus.br/consultapublica/ConsultaPublica/",
        "formulário",
        "Consulta pública do PJe de 1º grau do TRF1, que o método cpopg preenche por você com "
        "cada número de processo.",
    ),
    Entrada(
        "trf1", "cposg", "https://pje2g-consultapublica.trf1.jus.br/consultapublica/ConsultaPublica/",
        "formulário",
        "Consulta pública do PJe de 2º grau do TRF1, que o método cposg preenche por você com "
        "cada número de processo.",
    ),
    # Os servidores do TRF3 cortam a conexão HTTP/2 do Chromium headless; com janela, abrem.
    # A consulta pública nova (pje*-consultapublica, cuja API o juscraper usa) responde 403
    # ou fica em branco no navegador; o print é da consulta pública clássica do mesmo PJe.
    Entrada(
        "trf3", "cpopg", "https://pje1g.trf3.jus.br/pje/ConsultaPublica/listView.seam",
        "formulário",
        "Consulta pública do PJe de 1º grau do TRF3, que o método cpopg preenche por você com "
        "cada número de processo.",
        headless=False,
    ),
    Entrada(
        "trf3", "cposg", "https://pje2g.trf3.jus.br/pje/ConsultaPublica/listView.seam",
        "formulário",
        "Consulta pública do PJe de 2º grau do TRF3, que o método cposg preenche por você com "
        "cada número de processo.",
        headless=False,
    ),
    _cjsg("trf3", "TRF3", "https://web.trf3.jus.br/jurisprudencia/", "pesquisa de jurisprudência", headless=False),
    Entrada(
        "trf5", "cpopg", "https://pje1g.trf5.jus.br/pjeconsulta/ConsultaPublica/listView.seam", "formulário",
        "Consulta pública do PJe de 1º grau do TRF5, que o método cpopg preenche por você com "
        "cada número de processo.",
    ),
    Entrada(
        "trf6", "cpopg",
        "https://eproc1g.trf6.jus.br/eproc/externo_controlador.php?acao=processo_consulta_publica",
        "formulário",
        "Consulta processual pública do eproc de 1º grau do TRF6, que o método cpopg preenche por "
        "você com cada número de processo.",
    ),
    # Agregadores
    Entrada(
        "comunica_cnj", "listar_comunicacoes", "https://comunica.pje.jus.br/", "formulário",
        "Consulta de comunicações processuais do CNJ (Comunica PJe), que o método "
        "listar_comunicacoes faz por você.",
    ),
    Entrada(
        "datajud", "listar_processos", "https://datajud-wiki.cnj.jus.br/api-publica/", "página do serviço",
        "Página da API Pública do DataJud, do CNJ: o método listar_processos consulta essa API "
        "por você, com a chave pública.",
    ),
    Entrada(
        "datajud", "contar_processos", "https://datajud-wiki.cnj.jus.br/api-publica/", "página do serviço",
        "Página da API Pública do DataJud, do CNJ: o método contar_processos pergunta à API "
        "quantos processos atendem aos filtros.",
        mesmo_que="datajud-listar_processos",
    ),
    Entrada(
        "falcao", "contar_por_tribunal", "https://jurisprudencia.jt.jus.br/", "formulário",
        "Pesquisa de jurisprudência da Justiça do Trabalho: o método contar_por_tribunal devolve quantos "
        "documentos cada tribunal tem na coleção e no período.",
        mesmo_que="falcao-listar_decisoes",
    ),
    Entrada(
        "falcao", "listar_decisoes", "https://jurisprudencia.jt.jus.br/", "formulário",
        "Pesquisa nacional de jurisprudência da Justiça do Trabalho (Falcão), que o método "
        "listar_decisoes faz por você.",
    ),
    Entrada(
        "jusbr", "cpopg", "https://www.jus.br/", "página do serviço",
        "Tela de entrada do Jus.br, do CNJ, que pede CPF e senha ou gov.br: com a sua conta, o "
        "método cpopg consulta processos de todo o país por você.",
    ),
    Entrada(
        "jusbr", "download_documents", "https://www.jus.br/", "página do serviço",
        "Tela de entrada do Jus.br, do CNJ: com a sua conta, o método download_documents "
        "baixa os documentos dos processos consultados.",
        mesmo_que="jusbr-cpopg",
    ),
    *[
        Entrada(
            "pdpj", metodo,
            "https://www.cnj.jus.br/tecnologia-da-informacao-e-comunicacao/"
            "plataforma-digital-do-poder-judiciario-brasileiro-pdpj-br/",
            "página do serviço",
            f"Página do CNJ sobre a Plataforma Digital do Poder Judiciário (PDPJ-Br): com o seu "
            f"login, o método {metodo} {texto}.",
            mesmo_que=None if metodo == "cpopg" else "pdpj-cpopg",
        )
        for metodo, texto in [
            ("cpopg", "consulta os dados de cada processo na plataforma"),
            ("pesquisa", "pesquisa processos na plataforma"),
            ("contar", "conta os processos que atendem a uma pesquisa"),
            ("existe", "confere se cada processo existe na plataforma"),
            ("movimentos", "traz as movimentações de cada processo"),
            ("partes", "traz as partes de cada processo"),
            ("documentos", "lista os documentos de cada processo"),
            ("download_documents", "baixa os documentos de cada processo"),
        ]
    ],
]


# ---------------------------------------------------------------------------
# Captura
# ---------------------------------------------------------------------------


def _esperar_carregar(page: Page) -> None:
    """Espera a rede ficar ociosa (com limite) e mais alguns segundos."""
    # A página que nunca fica ociosa (sondagem, chat) segue para o print mesmo assim.
    with contextlib.suppress(PlaywrightError):
        page.wait_for_load_state("networkidle", timeout=TIMEOUT_REDE_OCIOSA_MS)
    time.sleep(ESPERA_EXTRA)


def _clicar_se_visivel(botao: Locator) -> str | None:
    """Clica no botão visível e devolve o texto; ``None`` quando ele sumiu ou não respondeu."""
    try:
        if not botao.is_visible():
            return None
        texto = (botao.inner_text(timeout=2_000) or "").strip()
        botao.click(timeout=3_000)
    except PlaywrightError:
        return None  # o botão some quando o anterior fecha o aviso
    time.sleep(1)
    return texto


def _fechar_avisos(page: Page) -> list[str]:
    """Clica no botão óbvio de aceitar cookies, quando há; devolve o que clicou."""
    clicados: list[str] = []
    for papel in ("button", "link"):
        botoes = page.get_by_role(papel, name=BOTOES_DE_AVISO)
        quantos = 0
        with contextlib.suppress(PlaywrightError):
            quantos = botoes.count()
        for i in range(min(quantos, 3)):
            texto = _clicar_se_visivel(botoes.nth(i))
            if texto is not None:
                clicados.append(texto)
        if clicados:
            break
    return clicados


def _executar_acoes(page: Page, acoes: Sequence[Acao]) -> None:
    """Executa as ações da entrada; levanta na primeira que falhar."""
    for tipo, seletor, texto in acoes:
        alvo = page.locator(seletor).first
        if tipo == "preencher":
            alvo.fill(texto, timeout=15_000)
        elif tipo == "clicar":
            alvo.click(timeout=15_000)
            _esperar_carregar(page)
        elif tipo == "esperar":
            alvo.wait_for(state="visible", timeout=30_000)
        elif tipo == "borrar":
            page.add_style_tag(content=f"{seletor} {{ filter: blur(5px); }}")
        elif tipo == "rolar":
            # Põe o elemento perto do topo, com ``texto`` pixels de folga acima dele.
            alvo.evaluate("(e, folga) => window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - folga)",
                          int(texto or 0))
            time.sleep(1)


def _capturar(browser: Browser, entrada: Entrada, destino: Path) -> Resultado:
    """Uma visita à página da entrada, com o print salvo em ``destino``."""
    resultado = Resultado(mostra=entrada.mostra)
    contexto = browser.new_context(
        viewport=VIEWPORT,
        locale="pt-BR",
        timezone_id="America/Sao_Paulo",
        user_agent=USER_AGENT,
        ignore_https_errors=True,
    )
    try:
        page = contexto.new_page()
        page.goto(entrada.url, wait_until="domcontentloaded", timeout=TIMEOUT_NAVEGACAO_MS)
        _esperar_carregar(page)
        clicados = _fechar_avisos(page)
        if clicados:
            resultado.avisos.append(f"aviso fechado: {', '.join(clicados)}")
        if entrada.acoes:
            try:
                _executar_acoes(page, entrada.acoes)
                _fechar_avisos(page)
            except PlaywrightError as erro:  # sem resultado, fica o formulário
                resultado.mostra = "formulário"
                resultado.avisos.append(f"ações falharam, ficou o formulário: {type(erro).__name__}")
        page.screenshot(path=str(destino), type="jpeg", quality=QUALIDADE_JPEG, full_page=False)
        resultado.arquivo = destino.name
    finally:
        contexto.close()
    return resultado


def _abrir(pw: Playwright, *, headless: bool) -> Browser:
    return pw.chromium.launch(headless=headless, args=["--disable-blink-features=AutomationControlled"])


def capturar(entradas: Sequence[Entrada], *, com_janela: bool = False) -> dict[str, Resultado]:
    """Captura as entradas sem ``mesmo_que``, com pausa entre páginas e uma nova tentativa."""
    PASTA.mkdir(parents=True, exist_ok=True)
    resultados: dict[str, Resultado] = {}
    proprias = [e for e in entradas if e.mesmo_que is None]
    with sync_playwright() as pw:
        navegadores: dict[bool, Browser] = {}
        for n, entrada in enumerate(proprias):
            headless = entrada.headless and not com_janela
            if headless not in navegadores:
                navegadores[headless] = _abrir(pw, headless=headless)
            destino = PASTA / f"{entrada.chave}.jpg"
            if entrada.sem_print:
                print(f"[{n + 1}/{len(proprias)}] {entrada.chave}: sem visita ({entrada.sem_print})", flush=True)
                destino.unlink(missing_ok=True)
                resultados[entrada.chave] = Resultado(erro=entrada.sem_print)
                continue
            if n:
                time.sleep(PAUSA_ENTRE_PAGINAS)
            print(f"[{n + 1}/{len(proprias)}] {entrada.chave}: {entrada.url}", flush=True)
            for tentativa in (1, 2):
                try:
                    resultados[entrada.chave] = _capturar(navegadores[headless], entrada, destino)
                    break
                except (PlaywrightError, OSError) as erro:  # falha registrada, o lote continua
                    mensagem = f"{type(erro).__name__}: {str(erro).splitlines()[0] if str(erro) else ''}"
                    print(f"    tentativa {tentativa} falhou: {mensagem}", flush=True)
                    if tentativa == 2:
                        resultados[entrada.chave] = Resultado(erro=mensagem)
                    else:
                        time.sleep(PAUSA_ENTRE_PAGINAS)
        for navegador in navegadores.values():
            navegador.close()
    return resultados


# ---------------------------------------------------------------------------
# Manifesto
# ---------------------------------------------------------------------------


def _linha(entrada: Entrada, resultado: Resultado, data: str) -> dict[str, object]:
    erro = resultado.erro
    mostra = resultado.mostra or entrada.mostra
    legenda = entrada.legenda
    if mostra != entrada.mostra and entrada.legenda_formulario:
        legenda = entrada.legenda_formulario
    linha: dict[str, object] = {
        "sigla": entrada.sigla,
        "metodo": entrada.metodo,
        "url": entrada.url,
        "arquivo": resultado.arquivo,
        "mostra": mostra,
        "legenda": legenda,
        "erro": erro if resultado.arquivo is None else None,
        "data": data,
    }
    if entrada.mesmo_que:
        linha["mesmo_que"] = entrada.mesmo_que
    observacoes = [*resultado.avisos, *([entrada.observacao] if entrada.observacao else [])]
    if observacoes:
        linha["observacao"] = "; ".join(observacoes)
    return linha


def _texto_ou_nada(valor: object) -> str | None:
    """Um campo de texto lido do manifesto: o que não é texto conta como ausente."""
    return valor if isinstance(valor, str) else None


def escrever_manifesto(entradas: Sequence[Entrada], resultados: dict[str, Resultado]) -> list[dict[str, object]]:
    """Atualiza o manifesto: as entradas capturadas agora mudam, as outras ficam como estavam."""
    anteriores: dict[str, dict[str, object]] = {}
    if MANIFESTO.exists():
        for linha in json.loads(MANIFESTO.read_text(encoding="utf-8")):
            anteriores[f"{linha['sigla']}-{linha['metodo']}"] = linha
    hoje = datetime.now().astimezone().isoformat(timespec="seconds")
    capturadas = {e.chave for e in entradas}
    novas: dict[str, dict[str, object]] = {}
    for entrada in ENTRADAS:
        if entrada.chave not in capturadas:
            if entrada.chave in anteriores:
                novas[entrada.chave] = anteriores[entrada.chave]
            continue
        origem = entrada.mesmo_que or entrada.chave
        resultado = resultados.get(origem)
        if resultado is None and origem in anteriores:
            # A entrada de origem não foi recapturada agora: reaproveita a linha dela.
            base = anteriores[origem]
            resultado = Resultado(
                arquivo=_texto_ou_nada(base.get("arquivo")),
                mostra=_texto_ou_nada(base.get("mostra")),
                erro=_texto_ou_nada(base.get("erro")),
            )
        resultado = resultado or Resultado(erro="captura de origem ausente")
        data = hoje if entrada.mesmo_que is None else str(
            novas.get(origem, anteriores.get(origem, {})).get("data", hoje)
        )
        novas[entrada.chave] = _linha(entrada, resultado, data)
    linhas = list(novas.values())
    MANIFESTO.write_text(json.dumps(linhas, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return linhas


def main(argv: Sequence[str] | None = None) -> int:
    """Ponto de entrada da linha de comando."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--apenas",
        help="siglas ou chaves <sigla>-<metodo> separadas por vírgula (ex.: tjsp,stf-listar_decisoes)",
    )
    parser.add_argument(
        "--com-janela", action="store_true",
        help="abre o navegador com janela, para sites que recusam o modo headless",
    )
    args = parser.parse_args(argv)

    entradas = ENTRADAS
    if args.apenas:
        pedidos = {s.strip().lower() for s in args.apenas.split(",") if s.strip()}
        desconhecidos = pedidos - {e.sigla for e in ENTRADAS} - {e.chave for e in ENTRADAS}
        if desconhecidos:
            parser.error(f"siglas ou chaves sem entrada: {', '.join(sorted(desconhecidos))}")
        chaves = {e.chave for e in ENTRADAS if e.sigla in pedidos or e.chave in pedidos}
        # Quem reaproveita uma captura refeita agora também muda no manifesto; a
        # origem que não foi pedida não é visitada, e a linha dela é reaproveitada.
        chaves |= {e.chave for e in ENTRADAS if e.mesmo_que in chaves}
        entradas = [e for e in ENTRADAS if e.chave in chaves]

    resultados = capturar(entradas, com_janela=args.com_janela)
    linhas = escrever_manifesto(entradas, resultados)
    falhas = [f"{linha['sigla']}-{linha['metodo']}" for linha in linhas if linha["arquivo"] is None]
    print(f"{len(linhas)} entradas no manifesto; sem arquivo: {', '.join(falhas) or 'nenhuma'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
