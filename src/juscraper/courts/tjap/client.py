"""Scraper for the Tribunal de Justica do Amapa (TJAP)."""

from collections.abc import Mapping
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJAP, Orgao, Votacao


class TJAPScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça do Amapá (TJAP).

    O TJAP usa a plataforma Tucujuris, com uma API REST em JSON. Só a busca de
    jurisprudência (``cjsg``) está implementada.
    """

    BASE_URL = "https://tucujuris.tjap.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Intervalo mínimo, em segundos, entre o fim de um
                pedido de página e o começo do seguinte. Default 1.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("TJAP", sleep_time=sleep_time, politica=politica)

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJAP.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1o grau nao implementada para TJAP.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJAP.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2o grau nao implementada para TJAP.")

    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        orgao: Orgao = "0",
        numero_processo: str | None = None,
        numero_acordao: str | None = None,
        numero_ano: str | None = None,
        *,
        palavras_exatas: bool = False,
        relator: str | None = None,
        secretaria: str | None = None,
        classe: str | None = None,
        votacao: Votacao = "0",
        origem: str | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa jurisprudência do TJAP.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas a baixar (1-based); ``None`` baixa todas.
            orgao: ``"0"`` para todos (default), ``"tj"`` para o Tribunal e
                ``"recursal"`` para a Turma Recursal.
            numero_processo: Número único CNJ do processo.
            numero_acordao: Número do acórdão.
            numero_ano: Número/ano (por exemplo, ``"001858/1999"``).
            palavras_exatas: Se ``True``, busca as palavras exatas.
            relator: Nome do relator.
            secretaria: Secretaria do órgão julgador.
            classe: Classe processual.
            votacao: ``"0"`` para todas (default), ``"Unânime"`` ou ``"Maioria"``.
            origem: Origem (comarca).
            **kwargs: Só este nome extra é aceito; qualquer outro levanta ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Sem o total no portal, a retomada não
                  avisa de total que mudou. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Returns:
            Uma linha por decisão.

        Raises:
            TypeError: Quando todos os erros são kwargs desconhecidos.
            ValidationError: Para os demais erros de validação do schema, como
                ``votacao`` fora das opções, ou a busca sem ``pesquisa`` nem
                outro critério, que o portal recusa com "Parametros
                insuficientes para a consulta.".
            TJAPSecurityCheckError: Quando o TJAP devolve "A verificação de segurança
                falhou" — desde ~2026 a busca exige um CAPTCHA Cloudflare Turnstile,
                validado server-side, que o raspador HTTP não consegue produzir
                (issue #279).
            TJAPApiError: Para qualquer outro envelope de erro (``status == "ERRO"``)
                do Tucujuris. Busca com zero resultados devolve DataFrame vazio.
            PaginaInesperadaError: Quando a resposta não traz ``dados`` nem o
                envelope de busca vazia, ou quando uma página traz os mesmos
                itens de uma anterior (o portal ignorou o ``offset``).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjap = jus.scraper("tjap")
            >>> df = tjap.cjsg("dano moral", paginas=range(1, 3))
        """
        brutos = self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            orgao=orgao,
            numero_processo=numero_processo,
            numero_acordao=numero_acordao,
            numero_ano=numero_ano,
            palavras_exatas=palavras_exatas,
            relator=relator,
            secretaria=secretaria,
            classe=classe,
            votacao=votacao,
            origem=origem,
            **kwargs,
        )
        return self.cjsg_parse(brutos)

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        orgao: Orgao = "0",
        numero_processo: str | None = None,
        numero_acordao: str | None = None,
        numero_ano: str | None = None,
        *,
        palavras_exatas: bool = False,
        relator: str | None = None,
        secretaria: str | None = None,
        classe: str | None = None,
        votacao: Votacao = "0",
        origem: str | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as respostas JSON brutas da CJSG do TJAP.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            Lista das respostas JSON brutas, uma por página; com ``retomada``,
                a pasta dela, que :meth:`cjsg_parse` lê.

        Raises:
            TJAPSecurityCheckError: Quando o TJAP devolve "A verificação de segurança
                falhou" (CAPTCHA Cloudflare Turnstile exigido desde ~2026; issue #279).
            TJAPApiError: Para qualquer outro envelope de erro (``status == "ERRO"``)
                do Tucujuris. Busca com zero resultados devolve lista sem registros.
            PaginaInesperadaError: Quando a resposta não traz ``dados`` nem o
                envelope de busca vazia, ou quando uma página traz os mesmos
                itens de uma anterior.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTJAP,
            "TJAPScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            orgao=orgao,
            numero_processo=numero_processo,
            numero_acordao=numero_acordao,
            numero_ano=numero_ano,
            palavras_exatas=palavras_exatas,
            relator=relator,
            secretaria=secretaria,
            classe=classe,
            votacao=votacao,
            origem=origem,
        )
        return baixar_com_retomada(
            inp,
            tribunal="TJAP",
            metodo="cjsg",
            baixar=lambda retomada: cjsg_download_manager(
                inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=retomada,
                ler_parcial=cjsg_parse_manager,
            ),
        )

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Converte as respostas JSON baixadas da CJSG em DataFrame.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`, ou
                a pasta de ``retomada``.

        Returns:
            Uma linha por decisão.

        Raises:
            TJAPSecurityCheckError: Uma resposta é o envelope da verificação
                de segurança, como em :meth:`cjsg`.
            TJAPApiError: Uma resposta é outro envelope de erro do Tucujuris,
                como "Parametros insuficientes para a consulta.".
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager, tribunal="TJAP", metodo="cjsg")
