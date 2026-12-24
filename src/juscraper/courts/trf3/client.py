"""Raspador do Tribunal Regional Federal da 3ª Região (TRF3).

``cpopg`` e ``cposg`` usam a API JSON da consulta pública do PJe (família
:mod:`juscraper.courts._pje_api`, com o TRF1). ``cjsg`` pesquisa
``web.trf3.jus.br/jurisprudencia``, aplicação separada, com sessão própria a
cada busca (:mod:`.cjsg_download`).
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from ...core.http import RequestPolicy
from ...utils.pagination import PastaDeRetomada, Retomada, baixar_com_retomada, tabela_da_retomada
from ...utils.params import apply_input_pipeline_search
from .._pje_api.base import PJeAPIScraper
from .._pje_api.download import AplicacaoPJe
from .._pje_api.schemas import CnjInputPJe
from .cjsg_download import PERFIL_CJSG, build_cjsg_session, cjsg_download_manager
from .cjsg_parse import cjsg_parse_manager
from .cjsg_schemas import InputCJSGTRF3
from .schemas import InputCpopgTRF3, InputCposgTRF3

BASE_URL_1G = "https://pje1g-consultapublica.trf3.jus.br"
BASE_URL_2G = "https://pje2g-consultapublica.trf3.jus.br"

# As duas instalações declaram ``tls_navegador`` porque o Akamai do portal deixa
# sem resposta as requisições sem TLS de navegador.
APLICACAO_1G = AplicacaoPJe("TRF3", BASE_URL_1G, origem_url=BASE_URL_1G, tls_navegador=True)
APLICACAO_2G = AplicacaoPJe("TRF3", BASE_URL_2G, origem_url=BASE_URL_2G, tls_navegador=True)

# Parte das requisições fica sem resposta atrás do Akamai até o cliente
# desistir; uma nova tentativa costuma responder em menos de um segundo. Por
# isso o timeout de leitura é curto e timeout e erro de conexão são retentados.
_PERFIS_HTTP: dict[str, RequestPolicy] = {
    "api": RequestPolicy(
        timeout=(10.0, 20.0),
        max_retries=4,
        retry_on_timeout=True,
        retry_on_connection_error=True,
        expect_json=True,
    ),
    "documento": RequestPolicy(
        timeout=(10.0, 60.0),
        max_retries=3,
        retry_on_timeout=True,
        retry_on_connection_error=True,
    ),
    # Busca de jurisprudência: parte das requisições ao portal também fica
    # pendurada atrás do Akamai; o timeout curto com nova tentativa recupera
    # esses casos em segundos.
    PERFIL_CJSG: RequestPolicy(
        timeout=(10, 60),
        max_retries=4,
        retry_on_timeout=True,
        retry_on_connection_error=True,
    ),
}


class TRF3Scraper(PJeAPIScraper):
    """Raspador do TRF3: consulta pública do PJe (1º e 2º grau) e jurisprudência.

    ``cpopg`` e ``cposg`` exigem o extra ``juscraper[tls]``: o Akamai só
    responde a TLS de navegador. Em 15/11 e 23/12/2026, a API do 1º grau
    respondia o 403 do sensor de bot a qualquer cliente, inclusive a um Chrome
    comum, e o ``cpopg`` saía ``bloqueio_anti_bot``.

    Perfis HTTP ajustáveis com ``politica=``: ``"api"`` (busca e detalhe,
    timeout de leitura de 20 s, 4 tentativas), ``"documento"`` (PDF das
    peças, timeout de leitura de 60 s, 3 tentativas) e ``"cjsg"`` (busca de
    jurisprudência, timeout de leitura de 60 s, 4 tentativas).
    """

    #: Raiz da aplicação de 1º grau, só informativa: o ``cpopg`` consulta :attr:`APLICACAO_1G`.
    BASE_URL: str = BASE_URL_1G
    #: Raiz da aplicação de 2º grau, só informativa: o ``cposg`` consulta :attr:`APLICACAO_2G`.
    BASE_URL_2G: str = BASE_URL_2G
    TRIBUNAL_NAME: str = APLICACAO_1G.tribunal
    APLICACAO_1G: ClassVar[AplicacaoPJe] = APLICACAO_1G
    APLICACAO_2G: ClassVar[AplicacaoPJe] = APLICACAO_2G
    INPUT_CPOPG: type[CnjInputPJe] = InputCpopgTRF3
    INPUT_CPOSG: type[CnjInputPJe] = InputCposgTRF3
    INPUT_CJSG: type[InputCJSGTRF3] = InputCJSGTRF3
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = _PERFIS_HTTP

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa jurisprudência no portal do TRF3 (``web.trf3.jus.br/jurisprudencia``).

        A lista resumida já traz ementa e inteiro teor; a busca custa três
        requisições e mais uma por página. Instale o extra ``juscraper[tls]``:
        sem o TLS de navegador, o Akamai do portal costuma deixar a busca sem
        resposta até o timeout.

        Args:
            pesquisa: Texto da pesquisa livre, com os operadores do
                portal (operador padrão ``e``). Pode ficar vazio quando outro
                critério for informado.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Páginas além do total são ignoradas sem requisição.
            **kwargs: [Filtros](../filtros.md#InputCJSGTRF3) de
                :class:`InputCJSGTRF3`. Nas monocráticas, ``data_julgamento_*``
                é a data da decisão.

        Raises:
            TypeError: Quando todos os erros são filtros desconhecidos.
            ValidationError: Para os demais erros de validação do schema,
                inclusive datas de julgamento e de publicação juntas, filtro
                que a base não tem e busca sem nenhum critério.
            ValueError: ``orgao_julgador`` ou ``sistema_interamericano`` que
                casa com mais de uma opção, ou ``paginas=None`` sem o total de
                resultados legível.
            RuntimeError: Nome de caso em ``sistema_interamericano`` e a aba
                sem o dropdown dos casos.
            BotChallengeBlockedError: 403 do Akamai: o ``Access Denied`` do bloqueio do IP ou a página do sensor de bot.
            requests.Timeout: O portal não respondeu depois das tentativas.
            PaginaInesperadaError: O portal devolveu a sessão expirada, outra
                página no lugar da lista ou uma página repetida.
            ColetaParcialError: Falha depois de alguma página baixada; traz as
                páginas já lidas.

        Returns:
            Uma linha por documento, com ``processo``, ``classe``,
                ``orgao_julgador`` (vazio nas monocráticas), ``relator``, ``relator_acordao``,
                ``data_julgamento``, ``data_publicacao``, ``meio_publicacao``,
                ``ementa`` (nas monocráticas, o texto da decisão), ``base``,
                ``url_inteiro_teor`` (vazio nas monocráticas) e
                ``inteiro_teor``. Parte dos acórdãos antigos das Turmas
                Recursais vem sem ementa, que o portal manda vazia. Busca sem
                resultados devolve DataFrame vazio.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf3 = jus.scraper("trf3")
            >>> df = trf3.cjsg(
            ...     "medicamento", base="turmas_recursais", paginas=range(1, 3),
            ...     data_julgamento_inicio="2026-01-01", data_julgamento_fim="2026-06-30",
            ... )
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa=pesquisa, paginas=paginas, **kwargs))

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list[str] | str:
        """Baixa as páginas da lista resumida da busca de jurisprudência do TRF3.

        Aceita os mesmos parâmetros de :meth:`cjsg`.

        Returns:
            HTML de cada página baixada, na ordem pedida; com ``retomada``, a
                pasta, que :meth:`cjsg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            self.INPUT_CJSG,
            "TRF3Scraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            nullable_pesquisa=True,
        )

        def baixar(retomada: Retomada | None) -> list[str]:
            with build_cjsg_session() as session:
                return cjsg_download_manager(
                    inp,
                    request_fn=self._request_with_retry,
                    session=session,
                    sleep_time=self.sleep_time,
                    retomada=retomada,
                )

        return baixar_com_retomada(inp, tribunal="TRF3", metodo="cjsg", baixar=baixar)

    def cjsg_parse(self, resultados_brutos: list[str] | PastaDeRetomada) -> pd.DataFrame:
        """Converte as páginas de :meth:`cjsg_download` em DataFrame.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por documento; colunas descritas em :meth:`cjsg`.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager, tribunal="TRF3", metodo="cjsg")
