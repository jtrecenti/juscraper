"""Pydantic schemas for TJAP scraper endpoints.

Wired em :meth:`juscraper.courts.tjap.client.TJAPScraper.cjsg_download` desde
o lote L3 do #165 — kwargs desconhecidos viram :class:`TypeError`.
:meth:`TJAPScraper.cjsg` repassa ``**kwargs`` para ``cjsg_download``,
ficando coberto transitivamente.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import model_validator

from ...schemas import OutputCJSGBase, OutputDataPublicacaoMixin, OutputRelatoriaMixin, RetomadaMixin, SearchBase
from ...utils.params import exigir_algum_criterio

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJAPScraper``.
Orgao = Literal["0", "tj", "recursal"]
Votacao = Literal["0", "Unânime", "Maioria"]


class InputCJSGTJAP(SearchBase, RetomadaMixin):
    """Accepted input for TJAP ``cjsg`` / ``cjsg_download``.

    Endpoint REST JSON da plataforma Tucujuris. Kwargs desconhecidos sao
    rejeitados por ``extra="forbid"`` herdado de :class:`SearchBase`.

    Sem ``pesquisa`` nem outro criterio (numero, relator, secretaria, classe,
    origem ou ``votacao`` diferente de ``"0"``), levanta ``ValidationError``
    antes da requisicao: o portal responde "Parametros insuficientes para a
    consulta.". ``orgao`` e ``palavras_exatas`` sozinhos nao bastam.
    """

    orgao: Orgao = "0"
    numero_processo: str | None = None
    numero_acordao: str | None = None
    numero_ano: str | None = None
    palavras_exatas: bool = False
    relator: str | None = None
    secretaria: str | None = None
    classe: str | None = None
    # Opcoes do formulario, como vem no campo ``votacao`` dos acordaos. Sem acento,
    # ``"Unanime"`` e rejeitado: o portal o trata como ``"Maioria"`` (15/11/2026).
    votacao: Votacao = "0"
    origem: str | None = None

    @model_validator(mode="after")
    def _exige_criterio(self) -> InputCJSGTJAP:
        # Sondagem de 01/12/2026: cada um destes, sozinho, passou da checagem
        # de parametros (o portal respondeu com a do Turnstile); ``orgao``,
        # ``palavras_exatas`` e ``pesquisa`` so com espacos, nao.
        exigir_algum_criterio(
            "TJAP cjsg",
            'A votacao conta quando diferente de "0". Sem esses criterios, o portal responde '
            '"Parametros insuficientes para a consulta."',
            pesquisa=self.pesquisa,
            numero_processo=self.numero_processo,
            numero_acordao=self.numero_acordao,
            numero_ano=self.numero_ano,
            relator=self.relator,
            secretaria=self.secretaria,
            classe=self.classe,
            origem=self.origem,
            votacao=self.votacao != "0",
        )
        return self


class OutputCJSGTJAP(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJAPScraper.cjsg`.

    Reflete o parser Tucujuris em ``tjap.parse.cjsg_parse_manager`` —
    ``orgao_julgador`` nao e entregue (herdado do mixin como Optional).
    """

    id: int | str | None = None
    identificador: str | None = None
    numero_acordao: str | None = None
    classe: str | None = None
    lotacao: str | None = None
    comarca: str | None = None
    votacao: str | None = None
    data_registro: date | str | None = None
