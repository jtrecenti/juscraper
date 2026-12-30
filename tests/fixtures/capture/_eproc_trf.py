"""Captura do ``cjsg`` e do inteiro teor do eproc no TRF2 e no TRF4: o mesmo formulário e as mesmas rotas."""
from __future__ import annotations

import logging
import time
from typing import Any

import requests

from juscraper.courts._eproc.enderecos import endereco, endereco_da_pagina
from juscraper.courts._eproc.trf_download import montar_corpo
from juscraper.courts._eproc.trf_schemas import InputEprocTRFBase
from juscraper.courts.trf2.client import TRF2Scraper
from juscraper.courts.trf4.client import TRF4Scraper

from ._util import dump, samples_dir_for, sessao_de_captura

logger = logging.getLogger(__name__)

#: O tamanho das páginas dos samples; o raspador pede 500, e a página pesa até 11 MB.
TAMANHO_DA_PAGINA = "10"
PAUSA = 3.0


class Captura:
    """Uma sessão no portal de ``raspador``, com :data:`PAUSA` segundos antes de cada pedido."""

    def __init__(self, raspador: type[TRF2Scraper] | type[TRF4Scraper]) -> None:
        self.sigla = raspador.TRIBUNAL_NAME.lower()
        self.raspador = raspador
        self.sessao = sessao_de_captura()

    def _gravar(self, resposta: requests.Response, arquivo: str, endpoint: str) -> None:
        resposta.raise_for_status()
        if 300 <= resposta.status_code < 400:
            raise RuntimeError(f"[{self.sigla}] redirecionado para {resposta.headers.get('Location')!r}")
        # Os bytes, em ISO-8859-1, como o portal os serve.
        dump(samples_dir_for(self.sigla, endpoint) / arquivo, resposta.content)
        logger.info("[%s] %s (%s bytes)", self.sigla, arquivo, len(resposta.content))

    def busca(
        self, arquivo: str, entrada: InputEprocTRFBase, pagina: int = 1, endpoint: str = "cjsg",
        tamanho: str = TAMANHO_DA_PAGINA,
    ) -> None:
        """Grava uma página da busca; os nomes de ``entrada`` vão como estão, sem conferir."""
        nomes: dict[str, Any] = {f: v for f in ("classe", "relator", "orgao_julgador") if (v := getattr(entrada, f))}
        corpo = montar_corpo(entrada, nomes, pagina) | {"selTamanhoPagina": tamanho}
        time.sleep(PAUSA)
        url = endereco_da_pagina(self.raspador.CONTROLADOR, pagina)
        self._gravar(self.sessao.post(url, data=corpo, timeout=120, allow_redirects=False), arquivo, endpoint)

    def listas(self) -> None:
        """Grava ``listas.json``, com as opções de classe, relator e órgão julgador."""
        time.sleep(PAUSA)
        url = endereco(self.raspador.CONTROLADOR, "ajax_carregar_listas_pesquisa")
        self._gravar(self.sessao.post(url, timeout=120, allow_redirects=False), "listas.json", "cjsg")

    def documento(self, arquivo: str, id_jurisprudencia: str) -> None:
        """Grava a resposta do inteiro teor, sem corte, também quando é a página de erro (HTTP 200)."""
        time.sleep(PAUSA)
        url = f"{endereco(self.raspador.CONTROLADOR, 'download_inteiro_teor')}&id_jurisprudencia={id_jurisprudencia}"
        self._gravar(self.sessao.get(url, timeout=120, allow_redirects=False), arquivo, "cjsg")

    def comuns(self, processo: str, id_do_acordao: str) -> None:
        """As páginas que os dois portais têm: a busca, a segunda página, a busca curta, a vazia e os documentos."""
        entrada = self.raspador.INPUT_CJSG
        self.listas()
        self.busca("results_normal_page_01.html", entrada(pesquisa="dano moral"))
        self.busca("results_normal_page_02.html", entrada(pesquisa="dano moral"), pagina=2)
        self.busca("single_page.html", entrada(pesquisa="", processo=processo))
        # O AJAX, com uma página além da busca de uma página só.
        self.busca("pagina_alem_do_total.html", entrada(pesquisa="", processo=processo), pagina=2)
        self.busca("no_results.html", entrada(pesquisa="juscraper_probe_zero_hits_xyzqwe"))
        self.busca("turmas_recursais.html", entrada(
            pesquisa="", segundo_grau=False, data_julgamento_inicio="06/03/2024", data_julgamento_fim="06/03/2024",
        ))
        # Três documentos de poucos dias: o texto inteiro vem na página, e as contagens ao lado crescem com o período.
        # Em 06/03/2024, a Vice-Presidência do TRF4 não tinha nenhum.
        for arquivo, tipo, ate in (
            ("monocraticas.html", "Decisão monocrática", "06/03/2024"),
            ("vice_presidencia.html", "Despacho/Decisão da Vice-Presidência", "15/03/2024"),
        ):
            self.busca(arquivo, entrada(
                pesquisa="", tipo_documento=[tipo], data_julgamento_inicio="06/03/2024", data_julgamento_fim=ate,
            ), tamanho="3")
        self.documento("documento_acordao.html", id_do_acordao)
        self.documento("documento_erro.html", "1" * 29)
