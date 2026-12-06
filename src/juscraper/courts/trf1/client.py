"""Raspador do Tribunal Regional Federal da 1ª Região (TRF1).

Consulta processual pública do PJe do TRF1 (1º e 2º grau). Em novembro de 2026 o
endereço JSF (``pje1g-consultapublica.trf1.jus.br/consultapublica/ConsultaPublica/listView.seam``)
passou a responder 404, e a raiz ``.../consultapublica/ConsultaPublica/``
passou a servir a aplicação Angular que o TRF3 já usava, sobre a mesma API
JSON, em ``.../consultapublica/api``. O fluxo fica em
:class:`juscraper.courts._pje_api.base.PJeAPIScraper`. Ao contrário da do
TRF3, a aplicação do TRF1 não manda o cabeçalho ``x-pagina-origem``.

O 2º grau é a mesma aplicação, em
``pje2g-consultapublica.trf1.jus.br/consultapublica/ConsultaPublica/``, com a
API em ``.../consultapublica/api`` (``assets/env.js``, sem captcha
configurado), as mesmas rotas e também sem ``x-pagina-origem``. O endereço
JSF antigo (``pje2g.trf1.jus.br/consultapublica/ConsultaPublica/listView.seam``)
redireciona para ela. A diferença está na frente: o host de 1º grau
respondeu sem bloqueio a requisições do ``requests`` de IP de datacenter,
enquanto o de 2º grau fica atrás do Cloudflare, que respondeu 403 com o
desafio ``cf-mitigated: challenge`` ao ``requests`` e 200 à mesma requisição
com TLS de navegador (medido em 02/12/2026). Por isso só a instalação de 2º
grau declara ``tls_navegador``, e só o ``cposg`` exige o extra
``juscraper[tls]``.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd

from ...core.avisos import avisar
from ...core.base import mensagem_de_kwargs_inesperados
from ...core.http import RequestPolicy
from ...utils.deprecacao import resolve_deprecated_alias
from ...utils.pagination.retomada import PastaDeRetomada
from .._pje_api.base import PJeAPIScraper
from .._pje_api.download import AplicacaoPJe
from .._pje_api.schemas import CnjInputPJe
from .schemas import InputCpopgTRF1, InputCposgTRF1

#: Default de ``max_renovacoes_falhas_seguidas``, que separa o parâmetro omitido do informado.
_NAO_INFORMADO = object()

#: Raiz da API da consulta pública de 1º grau.
API_URL_1G = "https://pje1g-consultapublica.trf1.jus.br/consultapublica/api"
#: Raiz da API da consulta pública de 2º grau.
API_URL_2G = "https://pje2g-consultapublica.trf1.jus.br/consultapublica/api"

APLICACAO_1G = AplicacaoPJe("TRF1", API_URL_1G)
APLICACAO_2G = AplicacaoPJe("TRF1", API_URL_2G, tls_navegador=True)


class TRF1Scraper(PJeAPIScraper):
    """Raspador do TRF1: consulta pública do PJe (1º e 2º grau).

    ``cpopg`` consulta o 1º grau com o ``requests``. ``cposg`` consulta o 2º
    grau com TLS de navegador e exige o extra ``juscraper[tls]``.

    Perfis HTTP ajustáveis com ``politica=``: ``"api"`` (busca e detalhe,
    timeout de leitura de 60 s) e ``"documento"`` (PDF das peças, timeout de
    leitura de 120 s), sem nova tentativa em timeout ou erro de conexão.
    """

    TRIBUNAL_NAME: str = APLICACAO_1G.tribunal
    APLICACAO_1G: ClassVar[AplicacaoPJe] = APLICACAO_1G
    APLICACAO_2G: ClassVar[AplicacaoPJe] = APLICACAO_2G
    INPUT_CPOPG: type[CnjInputPJe] = InputCpopgTRF1
    INPUT_CPOSG: type[CnjInputPJe] = InputCposgTRF1
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "api": RequestPolicy(timeout=(10.0, 60.0), expect_json=True),
        "documento": RequestPolicy(timeout=(10.0, 120.0)),
    }

    def __init__(
        self,
        verbose: int = 0,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        max_renovacoes_falhas_seguidas: object = _NAO_INFORMADO,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador.

        Args:
            verbose: Nível de log.
            download_path: Diretório de downloads (as peças do ``cpopg`` e
                do ``cposg``).
            sleep_time: Pausa entre requisições, em segundos.
            max_renovacoes_falhas_seguidas: Deprecado, sem efeito: o TRF1
                passou à API JSON, que não usa a sessão do PJe que ele
                limitava. Informado (por nome ou na 4ª posição), é ignorado
                com ``DeprecationWarning``; sai na 0.8.0, sem substituto.
            **kwargs: ``politica=``, repassado a
                :class:`~juscraper.core.http.HTTPScraper`.

        Raises:
            TypeError: Argumento desconhecido.
        """
        if max_renovacoes_falhas_seguidas is not _NAO_INFORMADO:
            avisar(
                f"{type(self).__name__}: max_renovacoes_falhas_seguidas não tem efeito desde que o TRF1 passou à "
                "API JSON da consulta pública, que não usa a sessão do PJe. O parâmetro é ignorado e sai na "
                "0.8.0; tire-o da chamada.",
                DeprecationWarning,
            )
        super().__init__(verbose=verbose, download_path=download_path, sleep_time=sleep_time, **kwargs)

    def cpopg_parse(
        self,
        brutos: list[dict[str, Any] | None] | PastaDeRetomada | None = None,
        id_cnj_list: list[str] | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Transforma a saída de :meth:`cpopg_download` num DataFrame, uma linha por CNJ.

        Como em :meth:`juscraper.courts._pje_api.base.PJeAPIScraper.cpopg_parse`,
        sem a coluna ``motivo_falha`` (que vem com a pasta de ``retomada``).

        Args:
            brutos: Lista devolvida por :meth:`cpopg_download`, com um
                dicionário de envelopes JSON ou ``None`` por CNJ, ou a pasta
                de ``retomada``.
            id_cnj_list: CNJs na mesma ordem de ``brutos``; obrigatório com a
                lista, dispensado com a pasta.
            **kwargs: Só o alias deprecado ``htmls``, descrito abaixo.

        Aliases deprecados:
            * ``htmls`` -> ``brutos`` (``DeprecationWarning``; sai na 0.8.0).
              Era o nome do parâmetro quando o ``cpopg_download`` devolvia o
              HTML do portal JSF; o conteúdo agora precisa ser o dicionário
              da API.

        Raises:
            TypeError: ``brutos`` ausente, lista sem ``id_cnj_list``, argumento
                desconhecido ou item de ``brutos`` que não é dicionário nem
                ``None`` (o HTML do portal antigo, por exemplo).
            ValueError: ``brutos`` e ``id_cnj_list`` de tamanhos diferentes,
                ou ``brutos`` e ``htmls`` passados juntos.

        Returns:
            Uma linha por CNJ, com as colunas de :meth:`cpopg`, exceto
                ``motivo_falha``.
        """
        metodo = f"{type(self).__name__}.cpopg_parse"
        brutos = resolve_deprecated_alias(kwargs, "htmls", "brutos", brutos)
        if kwargs:
            raise TypeError(mensagem_de_kwargs_inesperados(metodo, [repr(k) for k in kwargs]))
        if brutos is None:
            raise TypeError(f"{metodo} exige brutos")
        return super().cpopg_parse(brutos, id_cnj_list)
