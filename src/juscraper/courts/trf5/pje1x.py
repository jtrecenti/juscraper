"""Consulta pública do PJe 1.x das seções judiciárias da 5ª Região (``pje.jfpe.jus.br`` e as outras cinco).

O TRF5 migrou ao PJe 2.x, em 2025, só os processos em tramitação; os baixados ficaram no sistema antigo, um por
seção judiciária, que continua no ar. O :class:`~juscraper.courts.trf5.client.TRF5Scraper` procura aqui o que o 2.x
não acha.

É outra aplicação, com a mesma base JSF: o formulário (``consultaPublicaForm``) exige um captcha de imagem por
busca, lido pelo ``txtcaptcha``; o detalhe abre por ``signedIdProcessoTrf``, no lugar do ``ca``; e a peça, por
``idProcessoDocumento``. As páginas do detalhe e a sessão seguem a família :mod:`juscraper.courts._trf`.
"""
from __future__ import annotations

import logging
import re
from functools import partial
from typing import Any
from urllib.parse import urlparse

import requests

from ...common.cnj import format_cnj
from ...core.anti_bot import conferir_desafio_f5
from ...core.captcha import decifrar_captcha
from ...core.exceptions import CaptchaEsgotadoError, PaginaInesperadaError
from ...core.html import css_first, css_select, parse_html
from ...core.http import requisitar_pelo_raspador
from ...core.pecas import ConsultaComPecas
from ...utils.consulta_em_lote import consultar_processo
from ...utils.pagination import PaginaEsperada
from .._trf.base import TRFConsultaScraper
from .._trf.download import (
    DETAIL_PATH,
    DOC_HTML_PATH,
    LISTVIEW_PATH,
    MOVIMENTACOES,
    SessaoExpiradaError,
    com_paginas_extras,
    conferir,
    conferir_bloqueio,
    corpo_da_tabela,
    fetch_detail,
    tabela_do_polo,
)
from .pje1x_parse import MARCADOR, parse_detail

logger = logging.getLogger("juscraper.trf5.pje1x")

#: A seção judiciária de cada começo de número: ``J.TR`` e os dois primeiros dígitos da vara, na Justiça Federal, e
#: ``J.TR``, no processo que veio da Justiça estadual por competência delegada e manteve o número.
SECOES: dict[str, str] = {
    "40580": "al", "40581": "ce", "40582": "pb", "40583": "pe", "40584": "rn", "40585": "se",
    "802": "al", "806": "ce", "815": "pb", "817": "pe", "820": "rn", "825": "se",
}

#: Imagens lidas por busca antes de o processo sair ``captcha_esgotado``.
TENTATIVAS_DO_CAPTCHA = 3
DIGITOS_DO_CAPTCHA = 6

_CAPTCHA_PATH = "seam/resource/captcha"
_FORMULARIO = "consultaPublicaForm"
_CAMPO_NUMERO = f"{_FORMULARIO}:Processo:ProcessoDecoration:Processo"
_GATILHO = f"{_FORMULARIO}:pesq"
_SEM_SELECAO = "org.jboss.seam.ui.NoSelectionConverter.noSelectionValue"
_TBODY_DA_BUSCA_RE = re.compile(r'<tbody[^>]*\bid="consultaPublicaList2:tb"[^>]*>')
_LINK_DO_DETALHE_RE = re.compile(r"signedIdProcessoTrf=(\w+)")
_NUMERO_RE = re.compile(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}")
# A mensagem de cada campo recusado. Com ela, a página repete o resultado da busca anterior.
_RECUSA_RE = re.compile(r'class="errorFields errors">\s*([^<]*?)\s*<')
_RECUSAS_DO_CAPTCHA = frozenset({"Resposta incorreta.", "Campo obrigatório"})
# A busca sem o cookie do formulário: redirecionamento Ajax ao ``error.seam``, e não ao ``login.seam`` do PJe 2.x.
_REDIRECIONA_AO_ERRO_RE = re.compile(r'<meta\s+name="Location"\s+content="[^"]*/(?:error|login)\.seam[;?"]')
_DOCUMENTO_RE = re.compile(r"documentoSemLoginHTML\.seam\?idProcessoDocumento=(\w+)")

# A peça que não existe redireciona ao ``error.seam``; o botão "Imprimir" é do visualizador da peça.
PECA = PaginaEsperada(
    "",
    "peça",
    lambda resp: urlparse(resp.url).path.endswith(DOC_HTML_PATH) and b":btnimprimir" in resp.content,
    "o visualizador da peça",
    "o PJe 1.x redirecionou a peça para a página de erro",
)

POLOS = (
    tabela_do_polo(
        "partes do polo ativo", f"{MARCADOR}Div", "namegridPartesPoloPassivoDiv", f"{MARCADOR}List"
    ),
    tabela_do_polo(
        "partes do polo passivo", "namegridPartesPoloPassivoDiv", MOVIMENTACOES.painel, "namegridPartesPoloPassivoList"
    ),
)


def secao_do_numero(cnj: str) -> str | None:
    """A sigla do estado cujo PJe 1.x teria o ``cnj`` (20 dígitos), ou ``None`` se o número não aponta nenhum."""
    justica_tribunal = cnj[13:16]
    return SECOES.get(justica_tribunal) or SECOES.get(justica_tribunal + cnj[16:18])


def campos_do_formulario(form_html: str) -> dict[str, str]:
    """Os campos do formulário com o valor inicial, como o navegador os envia numa busca, sem os botões e caixas.

    Raises:
        PaginaInesperadaError: A página não traz o formulário de busca com o captcha.
    """
    formulario = css_first(parse_html(form_html), f"form#{_FORMULARIO}")
    campos: dict[str, str] = {}
    if formulario is not None:
        for campo in css_select(formulario, "input[name], select[name]"):
            if campo.tag == "select":
                campos[campo.attrib["name"]] = _SEM_SELECAO
            elif campo.get("type") not in {"button", "checkbox", "image"}:
                campos[campo.attrib["name"]] = campo.get("value") or ""
    if _CAMPO_NUMERO not in campos or _campo_do_captcha(campos) is None:
        raise PaginaInesperadaError(
            "TRF5 PJe 1.x: a resposta não traz o formulário da consulta pública com o captcha.",
            tribunal="TRF5",
            etapa="formulário de busca",
        )
    return campos


def _campo_do_captcha(campos: dict[str, str]) -> str | None:
    return next((nome for nome in campos if nome.endswith(":verifyCaptcha")), None)


def id_da_busca(busca_html: str, numero: str) -> str | None:
    """O ``signedIdProcessoTrf`` do processo ``numero`` na resposta aceita da busca, ou ``None`` sem resultado.

    Raises:
        PaginaInesperadaError: A resposta não traz a tabela de processos, ou traz a de outro número.
    """
    linhas = corpo_da_tabela(busca_html, _TBODY_DA_BUSCA_RE)
    if linhas is not None and "<tr" not in linhas:
        return None
    link = _LINK_DO_DETALHE_RE.search(linhas or "")
    if link is None or set(_NUMERO_RE.findall(linhas or "")) != {numero}:
        raise PaginaInesperadaError(
            f"TRF5 PJe 1.x: a busca de {numero} não traz a tabela de processos, ou traz outro processo.",
            tribunal="TRF5",
            etapa="busca",
        )
    return link.group(1)


class PJe1xDaSecao(TRFConsultaScraper):
    """A consulta pública do PJe 1.x de uma seção judiciária, usada pelo ``TRF5Scraper``."""

    TRIBUNAL_NAME = "TRF5"
    PARAMETRO_DO_DETALHE = "signedIdProcessoTrf"

    def __init__(self, uf: str, **kwargs: Any) -> None:
        """``uf`` é a sigla do estado, em minúsculas (``"pb"``); ``kwargs``, os de :class:`TRFConsultaScraper`."""
        super().__init__(**kwargs)
        self.BASE_URL = f"https://pje.jf{uf}.jus.br/pjeconsulta/"
        # Os campos do formulário da sessão atual; ``None`` pede um novo GET dele.
        self._campos: dict[str, str] | None = None

    def consultar(self, cnj: str, pecas_dir: str | None) -> ConsultaComPecas[str]:
        """A consulta de um CNJ de 20 dígitos, com o motivo da falha; as peças, só com ``pecas_dir``."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._consultar(cnj, pecas_dir)

    def procurar(self, cnj: str) -> ConsultaComPecas[str]:
        """Só a busca de um CNJ de 20 dígitos, sem o detalhe: o id do processo, com o motivo da falha."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            id_assinado, motivo = consultar_processo(
                partial(self._renovando_a_sessao, self._buscar_com_captcha), format_cnj(cnj),
                tribunal=self.TRIBUNAL_NAME, logger=logger,
            )
        return ConsultaComPecas(id_assinado, motivo, [], [])

    def _renovar_sessao(self) -> None:
        self._campos = None

    def _pedir(self, metodo: str, caminho: str, **kwargs: Any) -> requests.Response:
        """Um pedido do perfil ``cpopg``, que levanta no bloqueio anti-bot (o F5 está na frente do portal)."""

        def conferir_resposta(resposta: requests.Response) -> None:
            conferir_bloqueio(self)(resposta)
            conferir_desafio_f5(resposta, self.TRIBUNAL_NAME, "Aguarde alguns minutos antes de tentar de novo.")

        return requisitar_pelo_raspador(self)(
            metodo, self.BASE_URL + caminho, perfil="cpopg", on_response=conferir_resposta, **kwargs
        )

    def _fetch_one_na_sessao(self, id_cnj_clean: str) -> str | None:
        """Busca com captcha, detalhe e páginas extras de um CNJ na sessão atual (abre a sessão se preciso)."""
        id_assinado = self._buscar_com_captcha(format_cnj(id_cnj_clean))
        if id_assinado is None:
            return None
        detalhe = fetch_detail(self, self.BASE_URL, id_assinado)
        self.intervalo_entre_pedidos.marcar_pedido()
        for tabela in (*POLOS, MOVIMENTACOES):
            detalhe = com_paginas_extras(self, detalhe, tabela, id_assinado)
        return detalhe

    def _buscar_com_captcha(self, numero: str) -> str | None:
        """O id do processo na busca, com uma imagem de captcha por tentativa.

        Raises:
            CaptchaEsgotadoError: Nenhuma das :data:`TENTATIVAS_DO_CAPTCHA` leituras foi aceita.
        """
        if self._campos is None:
            self._campos = campos_do_formulario(self._pedir("GET", LISTVIEW_PATH).text)
        for tentativa in range(1, TENTATIVAS_DO_CAPTCHA + 1):
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                imagem = self._pedir("GET", _CAPTCHA_PATH).content
                codigo = decifrar_captcha(imagem, tribunal=self.TRIBUNAL_NAME, length=DIGITOS_DO_CAPTCHA)
                # O código de outro tamanho seria recusado: poupa o POST.
                if len(codigo) == DIGITOS_DO_CAPTCHA:
                    resposta = self._enviar_busca(self._campos, numero, codigo)
                    if resposta is not None:
                        return id_da_busca(resposta, numero)
            logger.info("TRF5 PJe 1.x: captcha recusado na tentativa %d de %s", tentativa, numero)
        raise CaptchaEsgotadoError(
            f"TRF5 PJe 1.x: captcha recusado em {TENTATIVAS_DO_CAPTCHA} tentativas na busca de {numero}."
        )

    def _enviar_busca(self, campos: dict[str, str], numero: str, codigo: str) -> str | None:
        """A resposta da busca, ou ``None`` quando o portal recusa o ``codigo``.

        Raises:
            SessaoExpiradaError: A busca voltou como o redirecionamento de quem não tem sessão.
            PaginaInesperadaError: O portal recusou outro campo.
        """
        captcha = _campo_do_captcha(campos)
        html = self._pedir(
            "POST",
            LISTVIEW_PATH,
            data={
                "AJAXREQUEST": "_viewRoot", **campos, _CAMPO_NUMERO: numero, captcha: codigo,
                _GATILHO: _GATILHO, "AJAX:EVENTS_COUNT": "1",
            },
            headers={"Referer": self.BASE_URL + LISTVIEW_PATH, "X-Requested-With": "XMLHttpRequest"},
        ).text
        if _REDIRECIONA_AO_ERRO_RE.search(html):
            raise SessaoExpiradaError(
                "TRF5 PJe 1.x: a busca redireciona para a página de erro (sessão expirada).",
                tribunal=self.TRIBUNAL_NAME, etapa="busca",
            )
        recusas = set(_RECUSA_RE.findall(html))
        if recusas - _RECUSAS_DO_CAPTCHA:
            raise PaginaInesperadaError(
                f"TRF5 PJe 1.x: a busca de {numero} foi recusada: {'; '.join(sorted(recusas))}",
                tribunal=self.TRIBUNAL_NAME, etapa="busca",
            )
        return None if recusas else html

    def _ler_detalhe(self, html: str) -> dict[str, Any]:
        return parse_detail(html)

    def _documentos(self, html: str) -> list[tuple[str, str]]:
        """Os ids das peças do detalhe, sem token: a peça abre só pelo ``idProcessoDocumento``."""
        return [("", doc_id) for doc_id in dict.fromkeys(_DOCUMENTO_RE.findall(html))]

    def _baixar_documento(self, _ca: str, doc_id: str) -> bytes:
        resposta = self._pedir(
            "GET",
            DOC_HTML_PATH,
            params={"idProcessoDocumento": doc_id},
            headers={"Referer": self.BASE_URL + DETAIL_PATH},
        )
        return conferir(resposta, PECA, self.TRIBUNAL_NAME, url=resposta.url).content
