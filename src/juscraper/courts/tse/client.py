"""Raspador do Tribunal Superior Eleitoral (TSE)."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.corpo_json import exigir_json
from juscraper.core.download import baixar_pdf
from juscraper.core.failures import MOTIVO_LIMITE_DE_REQUISICOES
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.lote import DownloadEmLote, baixar_em_lote, rotulo_da_linha
from juscraper.utils.pagination import Chamada

from .download import (
    CATALOGO_BODY,
    INTERVALO_INTEIRO_TEOR,
    catalogo_url,
    inteiro_teor_url,
    normalizar_codigo_decisao,
    normalizar_tribunal,
    pdf_da_resposta,
)
from .parse import COLUNAS_CLASSES, COLUNAS_NORMAS, parse_lista, parse_registros
from .schemas import InputBaixarInteirosTeoresTSE

logger = logging.getLogger("juscraper.tse")

COLUNA_CODIGO_DECISAO = "codigo_decisao"
COLUNA_CAMINHO_INTEIRO_TEOR = "caminho_inteiro_teor"
"""Coluna do caminho do PDF em :meth:`TSEScraper.baixar_inteiros_teores`."""

# Recusas por excesso de requisições, uma depois da outra, que encerram o
# lote: insistir num serviço que está recusando só prolonga a recusa.
RECUSAS_SEGUIDAS = 2

_LOTE_INTEIRO_TEOR = DownloadEmLote(
    origem="codigos_decisao",
    colunas=(COLUNA_CODIGO_DECISAO,),
    coluna_caminho=COLUNA_CAMINHO_INTEIRO_TEOR,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, COLUNA_CODIGO_DECISAO),
    encerrar=lambda motivos: motivos[-RECUSAS_SEGUIDAS:] == [MOTIVO_LIMITE_DE_REQUISICOES] * RECUSAS_SEGUIDAS,
)


class TSEScraper(PastaDeDownloadMixin, HTTPScraper):
    """Raspador do Tribunal Superior Eleitoral.

    Cobre o que o portal de jurisprudência entrega sem captcha: o PDF do
    inteiro teor pelo código da decisão, do TSE ou de um TRE, e os catálogos
    do formulário (classes, relatores, eleições e normas), do TSE e dos TREs.
    A busca de jurisprudência exige um token de captcha validado no servidor,
    que requisições HTTP puras não têm como gerar, e não está implementada;
    ver :meth:`cjsg`.

    Args:
        sleep_time: Segundos entre dois pedidos de inteiro teor (default 10).
            O serviço recusa pedidos mais próximos com "Excesso de requisições".
            O intervalo conta entre todas as instâncias do processo, porque o
            serviço não distingue uma da outra; cada pedido espera o
            ``sleep_time`` da instância que o faz.
        download_path: Pasta padrão dos PDFs. ``None`` usa um diretório temporário.
        politica: Ajustes dos perfis HTTP ``catalogo`` e ``inteiro_teor``, por
            campo de :class:`~juscraper.core.http.RequestPolicy`.
    """

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "catalogo": RequestPolicy(timeout=60, expect_json=True),
        # Status retentável (429, 5xx) ganha uma nova tentativa só, depois do
        # intervalo que o serviço aceita: a 2 s, o backoff padrão, ela voltaria
        # recusada. A recusa por excesso de requisições vem em HTTP 200 e não
        # é retentada; ver ``pdf_da_resposta``.
        "inteiro_teor": RequestPolicy(timeout=120, max_retries=2, base_backoff=INTERVALO_INTEIRO_TEOR),
    }

    # Na classe: o serviço limita por cliente, e duas instâncias somam pedidos.
    _intervalo_inteiro_teor: ClassVar[IntervaloEntrePedidos] = IntervaloEntrePedidos()

    def __init__(
        self,
        *,
        sleep_time: float = INTERVALO_INTEIRO_TEOR,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador; os argumentos estão na docstring da classe."""
        super().__init__("TSE", sleep_time=sleep_time, politica=politica)
        self.set_download_path(download_path)

    def cjsg(self, *args: object, **kwargs: object) -> NoReturn:
        """Busca de jurisprudência: não implementada para o TSE, porque o portal exige captcha.

        Raises:
            NotImplementedError: Sempre; a mensagem indica os métodos que baixam o inteiro teor sem captcha.
        """
        raise NotImplementedError(
            "Busca de jurisprudência não implementada para o TSE: o portal exige um token de captcha, "
            "validado no servidor, e responde 'Falha na verificação antirrobô.' sem ele. "
            "Estão disponíveis baixar_inteiro_teor(), baixar_inteiros_teores() e os catálogos listar_*()."
        )

    def _catalogo(self, catalogo: str, tribunal: str) -> object:
        url = catalogo_url(catalogo, normalizar_tribunal(tribunal))
        return exigir_json(self._request_with_retry("POST", url, json=CATALOGO_BODY, perfil="catalogo"))

    def listar_classes(self, tribunal: str = "tse") -> pd.DataFrame:
        """Lista as classes processuais do formulário de jurisprudência do TSE ou dos TREs.

        Args:
            tribunal: ``"tse"`` (default), um TRE (``"tre-sp"``) ou
                ``"tres"``, os 27 TREs juntos. Vale o mesmo nos demais
                ``listar_*``.

        Raises:
            ValueError: ``tribunal`` desconhecido, antes de qualquer pedido.

        Returns:
            Colunas ``sigla_classe`` e ``descricao_classe``, como o portal as
                devolve. A mesma descrição aparece com mais de uma sigla
                (``RESPE`` e ``REspEl``, por exemplo).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> classes = tse.listar_classes()
            >>> classes_tre_sp = tse.listar_classes(tribunal="tre-sp")
        """
        return parse_registros(self._catalogo("classes", tribunal), "classes", COLUNAS_CLASSES)

    def listar_relatores(self, tribunal: str = "tse") -> pd.DataFrame:
        """Lista os relatores do formulário de jurisprudência do TSE ou dos TREs.

        Args:
            tribunal: Ver :meth:`listar_classes`.

        Returns:
            Coluna ``relator``, com o nome como o portal o devolve. Nos TREs
                a lista traz também textos que não são nomes, digitados no
                campo do relator.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> relatores = tse.listar_relatores(tribunal="tre-sp")
        """
        return parse_lista(self._catalogo("relatorias", tribunal), "relatorias", "relator")

    def listar_eleicoes(self, tribunal: str = "tse") -> pd.DataFrame:
        """Lista as eleições do formulário de jurisprudência do TSE ou dos TREs.

        Args:
            tribunal: Ver :meth:`listar_classes`.

        Returns:
            Coluna ``eleicao``, com o ano em texto, como o portal o devolve.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> eleicoes = tse.listar_eleicoes()
        """
        return parse_lista(self._catalogo("eleicoes", tribunal), "eleicoes", "eleicao")

    def listar_normas(self, tribunal: str = "tse") -> pd.DataFrame:
        """Lista as normas (legislação) do formulário de jurisprudência do TSE ou dos TREs.

        Args:
            tribunal: Ver :meth:`listar_classes`.

        Returns:
            Colunas ``sigla``, ``tipo``, ``numero``, ``ano`` e ``norma`` (a
                ementa ou o nome da norma), como o portal as devolve.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> normas = tse.listar_normas()
        """
        return parse_registros(self._catalogo("normas", tribunal), "normas", COLUNAS_NORMAS)

    def baixar_inteiro_teor(
        self, codigo_decisao: int | np.integer | float | str, diretorio: str | Path | None = None
    ) -> str:
        """Baixa o PDF do inteiro teor de uma decisão do TSE ou de um TRE.

        Um pedido por decisão, sem login nem captcha; o código basta para achar
        a decisão, do TSE ou de um TRE. Pedidos seguidos guardam ``sleep_time``
        entre si, também entre instâncias do raspador no mesmo processo. O PDF
        que já está no destino (começa com ``%PDF-``) volta sem pedido; o
        arquivo que não começa assim é baixado outra vez.

        Args:
            codigo_decisao: O ``codigoDecisao`` da busca, que também fecha o
                link de inteiro teor (``.../rest/download/pdf/<codigo>``).
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                PDF vai para ``<diretorio>/inteiro_teor/<codigo_decisao>.pdf``.

        Raises:
            CodigoInvalidoError: Código que não é inteiro nem texto só de
                dígitos, antes do pedido; subclasse de ``ValueError``. As três
                exceções ficam em :mod:`juscraper.courts.tse.download`.
            LimiteDeRequisicoesError: O serviço recusou o pedido por excesso
                de requisições; espere e peça de novo.
            InteiroTeorIndisponivelError: Resposta sem PDF, como a de código
                que não existe; nada é gravado.

        Returns:
            Caminho do PDF gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> caminho = tse.baixar_inteiro_teor(3522031)
        """
        codigo = normalizar_codigo_decisao(codigo_decisao)
        destino = Path(diretorio or self.download_path) / "inteiro_teor" / f"{codigo}.pdf"

        def pedir() -> bytes:
            with self._intervalo_inteiro_teor.pedido(self.sleep_time):
                resposta = self._request_with_retry("GET", inteiro_teor_url(codigo), perfil="inteiro_teor")
            return pdf_da_resposta(resposta, codigo)

        return baixar_pdf(destino, pedir)

    def baixar_inteiros_teores(
        self,
        codigos_decisao: Iterable[int | np.integer | float | str],
        diretorio: str | Path | None = None,
        *,
        retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Baixa o PDF do inteiro teor de várias decisões, uma linha por código.

        Chama :meth:`baixar_inteiro_teor` para cada código, na ordem da
        entrada (10 s por decisão no default). A falha de uma decisão não
        interrompe o lote; duas recusas seguidas por excesso de requisições, ou
        o erro ao gravar um PDF, encerram o lote, e as linhas seguintes saem com
        o mesmo motivo, sem pedido.

        Args:
            codigos_decisao: Códigos, como em :meth:`baixar_inteiro_teor`, numa
                lista ou coluna de DataFrame. O repetido, como o que já está em
                ``diretorio``, sai com o caminho, sem pedido.
            diretorio: Pasta de destino, como em :meth:`baixar_inteiro_teor`.
            retomada: Pasta da coleta retomável. Repetir a chamada com a mesma
                lista e a mesma pasta baixa só as linhas que faltam, que
                falharam por motivo passageiro ou cujo PDF não está mais no
                caminho gravado; a tabela devolvida é a da pasta.

        Raises:
            TypeError: ``codigos_decisao`` é um código só, a tabela inteira
                (passe a coluna), um dicionário ou outro valor que não é coleção.
            pydantic.ValidationError: ``diretorio`` ou ``retomada`` de tipo
                errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` com outra lista, antes
                do pedido.

        Avisos:
            ``UserWarning``: Ao fim do lote, com as falhas.

        Returns:
            Uma linha por código, com ``codigo_decisao`` como veio na entrada
                (inclusive o ``float`` de CSV e a célula vazia),
                ``caminho_inteiro_teor`` (``None`` na falha) e ``motivo_falha``:
                ``nao_pdf`` (resposta sem PDF),
                ``limite_de_requisicoes`` (basta pedir de novo),
                ``entrada_invalida`` (código inválido ou célula vazia, sem
                pedido), ``erro_de_gravacao`` ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> baixados = tse.baixar_inteiros_teores([2972172, 3522031])
        """
        # O validador do schema transforma a coleção em lista: o construtor tipado não aceita o ``Iterable``.
        inp = InputBaixarInteirosTeoresTSE.model_validate(
            {"codigos_decisao": codigos_decisao, "diretorio": diretorio, "retomada": retomada}
        )
        tabela = pd.DataFrame({COLUNA_CODIGO_DECISAO: pd.Series(inp.codigos_decisao, dtype=object)})
        return baixar_em_lote(
            tabela,
            lambda linha: self.baixar_inteiro_teor(linha.codigo_decisao, inp.diretorio),
            _LOTE_INTEIRO_TEOR,
            Chamada("TSE", "TSEScraper.baixar_inteiros_teores"),
            inp=inp,
        )
