"""Raspador do Tribunal de Justiça do Estado de Mato Grosso (TJMT)."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import requests

from juscraper.common.avisos import avisar
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.download import baixar_pdf
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgDownloadScraper, sem_cpopg, sem_cposg
from juscraper.utils.lote import baixar_em_lote
from juscraper.utils.pagination import Chamada, PastaDeRetomada, Retomada, tabela_da_retomada

from .acordao import (
    LOTE_ACORDAOS,
    conferir_bloqueio,
    conferir_decisao,
    conteudo_do_pdf,
    decisao_da_linha,
    url_do_documento,
)
from .download import PRODUCTION_API_URL, baixar_cjsg, montar_busca
from .parse import cjsg_tabela
from .schemas import InputBaixarAcordaosTJMT, InputCJSGTJMT


class TJMTScraper(PastaDeDownloadMixin, CjsgDownloadScraper[InputCJSGTJMT]):
    """Raspador do Tribunal de Justiça do Estado de Mato Grosso (TJMT)."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJMT

    BASE_URL = PRODUCTION_API_URL

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "busca": RequestPolicy(timeout=60, expect_json=True),
        "consulta": RequestPolicy(timeout=60),
        "acordao": RequestPolicy(timeout=60),
    }

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da primeira
                e entre os pedidos de :meth:`baixar_acordaos`.
            download_path: Pasta de :meth:`baixar_acordaos`. ``None`` usa um
                diretório temporário.
            politica: Ajustes por campo dos perfis HTTP
                (:class:`~juscraper.core.http.RequestPolicy`), como
                ``{"busca": {"timeout": 90, "max_retries": 5}}``.
        """
        super().__init__("TJMT", sleep_time=sleep_time, politica=politica)
        self.set_download_path(download_path)

    def _baixar_cjsg(self, inp: InputCJSGTJMT, retomada: Retomada | None) -> list:
        busca = montar_busca(inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time)
        return baixar_cjsg(inp, busca, retomada=retomada)

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada, tipo_consulta: str | None = None) -> pd.DataFrame:
        """Lê as respostas de :meth:`cjsg_download`.

        Args:
            resultados_brutos: Respostas de :meth:`cjsg_download`, ou a pasta de ``retomada``.
            tipo_consulta: Deprecado e sem efeito, com ``DeprecationWarning``:
                a API traz o tipo de cada documento, e a tabela não depende
                dele. Sai na 0.9.0.

        Returns:
            O DataFrame de :meth:`cjsg`.
        """
        if tipo_consulta is not None:
            avisar(
                "TJMTScraper.cjsg_parse(tipo_consulta=...) não tem efeito e será removido na 0.9.0: "
                "a tabela não depende do tipo, que a API traz em cada documento. Retire o argumento.",
                DeprecationWarning,
            )
        return tabela_da_retomada(resultados_brutos, cjsg_tabela, tribunal="TJMT", metodo="cjsg")

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa acórdãos ou decisões monocráticas do TJMT.

        Args:
            pesquisa: Termo livre buscado no documento.
            paginas: Páginas 1-based; ``None`` baixa todas. A API entrega só os
                10.000 primeiros resultados.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJMT) de :class:`InputCJSGTJMT`.

        Com só um lado do intervalo de publicação, o outro vira 01/01/1990 ou
        hoje. Com ``paginas=None`` e ``auto_chunk``, a busca acima de 10.000 resultados é
        dividida por data de publicação, a partir de 01/01/1990 sem data; a
        ordem por relevância vale dentro de cada janela, e a decisão
        monocrática sem data de publicação fica de fora, contada num aviso ao
        fim. O dia que sozinho passa do teto vem até o teto.

        Raises:
            TypeError: Filtro desconhecido ou ``data_julgamento_*``, que a API não filtra.
            ValidationError: Filtro inválido; ``relator``, ``orgao_julgador`` ou
                ``classe`` só com dígitos ou em texto com vírgula; ``tamanho_pagina``
                fora de 1 a 10.000.
            ValueError: Data inválida ou início depois do fim; página além do teto
                de 10.000 resultados, antes da requisição.
            TJMTResponseError: Erro no envelope da API, ou resposta sem a lista ou a
                contagem; a mensagem traz a URL, o status e o começo do corpo.
            TJMTJSONInvalidoError: Corpo que não é JSON, ou JSON que não é objeto
                (``json_invalido`` em ``motivo_falha``).
            ColetaParcialError: Falha depois de outra página baixada;
                ``.resultado`` traz o que foi baixado, e a mensagem, o intervalo ou
                as páginas que faltam.

        Avisos:
            ``UserWarning``: Busca acima de 10.000 resultados, na primeira divisão
            por data ou, com ``auto_chunk=False``, ao parar no teto; e intervalo de
            publicação com um lado só.

        Returns:
            Uma linha por documento, com as datas em ``datetime.date``, vazias
                quando a API grava 01/01/0001 no lugar da que falta. ``id`` vem
                ``0`` nas decisões monocráticas antigas (``origem="Proteus"``); para
                deduplicar, use ``uuid``. ``inteiro_teor`` traz o texto inteiro, sem
                HTML e com um parágrafo por linha: nos acórdãos, com o relatório e o
                voto; nas decisões monocráticas, que a API manda sem o acórdão, o
                mesmo texto de ``ementa``, que nelas é a decisão inteira. Parte das
                monocráticas do PJe vem da API sem texto: ``ementa`` sai vazia e
                ``inteiro_teor``, nulo, e :meth:`baixar_acordaos` traz o PDF. Em
                24/12/2026, eram assim as 3.451 monocráticas com publicação em
                01/01/0001 e até 980 das 5.802 publicadas em março de 2024 (as que
                a busca por "decisão" não acha).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmt = jus.scraper("tjmt")
            >>> df = tjmt.cjsg(
            ...     "dano moral",
            ...     paginas=1,
            ...     data_publicacao_inicio="2025-03-10",
            ...     data_publicacao_fim="2025-03-10",
            ... )
        """
        brutos = self.cjsg_download(pesquisa, paginas, **kwargs)
        return self.cjsg_parse(brutos)

    def _pedir_a_consulta(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._request_with_retry(method, url, on_response=conferir_bloqueio, **kwargs)

    def baixar_acordao(self, processo: str, id_documento: int | str, diretorio: str | Path | None = None) -> str:
        """Baixa o PDF de uma decisão da busca, acórdão ou monocrática do PJe.

        O PDF vem da Consulta Processual do tribunal, sem login nem captcha, e
        serve às monocráticas que o :meth:`cjsg` traz sem texto. São três
        pedidos por decisão, a ``sleep_time`` um do outro: os autos do
        processo, os documentos deles e o PDF. O documento é escolhido pelo
        id, nos autos de 2º grau do processo. O PDF que já está no destino
        volta sem pedido.

        Args:
            processo: Número CNJ, com ou sem a máscara (coluna ``processo`` do
                :meth:`cjsg`).
            id_documento: Coluna ``id`` do :meth:`cjsg`.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                PDF vai para ``<diretorio>/acordaos/<processo>_<id_documento>.pdf``, com o
                número só com dígitos.

        Raises:
            DecisaoInvalidaError: ``processo`` que não é número CNJ, ou
                ``id_documento`` que não é inteiro positivo, como o ``0`` das
                monocráticas do Proteus; antes do pedido. Subclasse de ``ValueError``.
            DocumentoIndisponivelError: Os autos de 2º grau não trazem o
                documento, ou ele é sigiloso.
            AcordaoNaoPdfError: A resposta não é PDF; nada é gravado.
            PaginaInesperadaError: A consulta respondeu em outra forma.
            BotChallengeBlockedError: O firewall do portal negou o acesso.

        Returns:
            Caminho do PDF gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmt = jus.scraper("tjmt")
            >>> df = tjmt.cjsg("dano moral", tipo_consulta="DecisaoMonocratica", paginas=1)
            >>> caminho = tjmt.baixar_acordao(df["processo"].iloc[0], df["id"].iloc[0])
        """
        numero, codigo = conferir_decisao(processo, id_documento)
        pasta = Path(diretorio if diretorio is not None else self.download_path) / "acordaos"

        def pedir() -> bytes:
            url = url_do_documento(self._pedir_a_consulta, numero, codigo)
            return conteudo_do_pdf(self._pedir_a_consulta("GET", url, perfil="acordao"))

        return baixar_pdf(pasta / f"{numero}_{codigo}.pdf", pedir)

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o PDF de cada linha do cjsg, acórdão ou monocrática; ver :meth:`baixar_acordao`.

        Três pedidos por linha, na ordem da tabela; a falha de uma linha não
        interrompe o lote. Para só as decisões que a busca trouxe sem texto,
        filtre a tabela por ``inteiro_teor`` nulo.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com as colunas ``processo`` e ``id``.
                A linha com ``origem`` Proteus, o sistema anterior, não é pedida.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`.
            retomada: Pasta da coleta retomável: cada linha vai para ela assim
                que baixada, e repetir a chamada pede só as que faltam, que
                falharam por motivo passageiro ou cujo arquivo não está mais no
                caminho gravado.

        Raises:
            pydantic.ValidationError: ``cjsg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` de outra tabela.

        Returns:
            As linhas da entrada com ``caminho_acordao`` (``None`` na falha) e
                ``motivo_falha``: ``entrada_invalida`` (sem pedido; é o caso
                das decisões do Proteus), ``nao_encontrado``, ``nao_pdf``,
                ``resposta_inesperada`` ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmt = jus.scraper("tjmt")
            >>> df = tjmt.cjsg(tipo_consulta="DecisaoMonocratica", paginas=1, data_publicacao_inicio="2024-03-01")
            >>> baixadas = tjmt.baixar_acordaos(df[df["inteiro_teor"].isna()], diretorio="tjmt")
        """
        inp = InputBaixarAcordaosTJMT(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_em_lote(
            inp.cjsg,
            lambda linha: self.baixar_acordao(*decisao_da_linha(linha), inp.diretorio),
            LOTE_ACORDAOS,
            Chamada("TJMT", "TJMTScraper.baixar_acordaos"),
            inp=inp,
        )
