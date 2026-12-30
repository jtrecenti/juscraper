"""Raspador do Tribunal de Justiça do Piauí (TJPI)."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import date
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.lacunas import LacunaDaBusca
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComCatalogos, CjsgScraper, ConstrutorComPastaMixin, sem_cpopg, sem_cposg
from juscraper.utils.lote import DownloadEmLote, baixar_do_cjsg
from juscraper.utils.pagination._chamada import Chamada

if TYPE_CHECKING:
    from juscraper.core import download as _core_download
    from juscraper.utils import params as _params

    from . import acordao as _acordao
    from . import download as _download_mod
    from . import parse as _parse_mod
    from . import schemas as _schemas_mod
    from .schemas import InputCJSGTJPI

    _CatalogosTJPI = CjsgComCatalogos[InputCJSGTJPI]
    _BaseTJPI = CjsgScraper[InputCJSGTJPI]
else:
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _acordao = modulo_sob_demanda("juscraper.courts.tjpi.acordao")
    _download_mod = modulo_sob_demanda("juscraper.courts.tjpi.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjpi.parse")
    _schemas_mod = modulo_sob_demanda("juscraper.courts.tjpi.schemas")
    _CatalogosTJPI = CjsgComCatalogos
    _BaseTJPI = CjsgScraper

_PERFIL_ACORDAO = "acordao"

logger = logging.getLogger("juscraper.tjpi")

_LOTE_ACORDAOS = DownloadEmLote(
    colunas=("id_documento",),
    logger=logger,
    sinal_nao_encontrado="o portal não tem o inteiro teor do id_documento",
)

#: O nome antigo do filtro de data nunca foi o do julgamento (#1454). Fora do schema, para ``jus.cjsg`` tratar o TJPI
#: como tribunal sem data de julgamento.
_MOTIVO_DA_TROCA = "O portal só filtra pela data de publicação, e não tem filtro pela de julgamento."


def _cjsg_download_tjpi(*args: Any, **kwargs: Any) -> list:
    return _download_mod.cjsg_download_manager(*args, **kwargs)


def _cjsg_parse_tjpi(raw_pages: list) -> pd.DataFrame:
    return _parse_mod.cjsg_parse_manager(raw_pages)


class TJPIScraper(  # pylint: disable=too-many-ancestors  # o construtor, as listas do portal e o parser são mixins
    ConstrutorComPastaMixin, _CatalogosTJPI, _BaseTJPI
):
    """Raspador do Tribunal de Justiça do Piauí (TJPI).

    Usa a busca do JusPI em ``jurisprudencia.tjpi.jus.br``. Os resultados vêm
    em HTML montado no servidor, lido com ``lxml.html``.
    Os perfis de ``politica`` são ``"cjsg"`` e ``"acordao"``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJPI"
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJPI]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjpi.schemas:InputCJSGTJPI")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Acórdãos, decisões terminativas (monocráticas), súmulas e teses, também das turmas recursais",
        por_pagina="25",
        le_o_termo="Todas as palavras; aspas buscam a frase exata",
        monocraticas=True,
    )
    _cjsg_parse = staticmethod(_cjsg_parse_tjpi)
    LACUNAS_CJSG = (
        LacunaDaBusca(
            inicio=date(2026, 7, 1),
            fim=None,
            medida_em=date(2026, 12, 27),
            texto="quase não havia decisões publicadas de julho de 2026 em diante: com a palavra 'recurso', "
            "91 em novembro, contra 1.715 no mesmo mês de 2025 e 3.684 no de 2024",
            data="publicacao",
        ),
    )

    BASE_URL = "https://jurisprudencia.tjpi.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30),
        _PERFIL_ACORDAO: RequestPolicy(timeout=60),
    }

    _cjsg_download = staticmethod(_cjsg_download_tjpi)

    @overload
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> TotalDeResultados: ...

    @overload
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @com_count_only
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca acórdãos, decisões terminativas (monocráticas), súmulas e teses no TJPI, com as turmas recursais.

        Args:
            pesquisa: Termo de busca livre; obrigatório. Palavras soltas trazem
                as decisões com todas elas; aspas buscam a frase exata.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJPI) de :class:`InputCJSGTJPI`.

        O portal só filtra pela data de publicação. ``data_julgamento_*``, o nome
        antigo do mesmo filtro, faz a mesma busca que ``data_publicacao_*``, com
        ``DeprecationWarning``, e sai na 0.9.0.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, ou ``pesquisa`` vazia: sem termo,
                o portal devolve só a moldura da página, também com os filtros.
            ValueError: ``relator``, ``classe`` ou ``orgao`` fora da lista do
                formulário, com os mais parecidos, antes da busca. A menor página pedida não permite fixar o total de
                páginas (casos em :func:`juscraper.utils.pagination.resolve_total_pages`),
                ou ``data_julgamento_*`` junto de ``data_publicacao_*``.

        Returns:
            Uma linha por decisão, com ``data_publicacao``; o portal não mostra a
                data de julgamento. Nos acórdãos, a busca só traz a ementa, que sai inteira
                em ``ementa``, e ``inteiro_teor`` fica vazio: o acórdão com o relatório
                e o voto vem por :meth:`baixar_acordaos`, pelo ``id_documento``. Nos
                demais tipos, ``inteiro_teor`` é o texto que o portal dá para copiar
                (nas decisões terminativas, a decisão inteira), com a citação no fim.
                ``relator`` e ``orgao_julgador`` vêm dessa citação, como a
                ``classe``; nas súmulas, saem vazios. ``instancia``, do nome do
                órgão, diz de quem é a decisão (``"segundo_grau"`` ou
                ``"turma_recursal"``) e sai vazia sem ele.
                ``tipo`` é a etiqueta do portal, e ``tipo_decisao``, ``"acordao"``,
                ``"monocratica"`` (a "Decisão Terminativa"), ``"sumula"`` ou
                ``"tese"``.
                Fora dos acórdãos, ``ementa`` é a da própria decisão, com ou sem o
                rótulo "Ementa", e sai ``None`` quando não há uma, como nas súmulas,
                ou quando o texto foge das formas que o parser reconhece.
                ``resumo`` é o trecho que a página mostra.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpi = jus.scraper("tjpi")
            >>> df = tjpi.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa o HTML das páginas de :meth:`cjsg`.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a lista completa.

        Args:
            pesquisa: Termo de busca livre; obrigatório.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: Filtros do tribunal, descritos em :meth:`cjsg`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, ou ``pesquisa`` vazia.
            ValueError: ``data_julgamento_*``, o nome antigo, junto de ``data_publicacao_*``.

        Returns:
            Um HTML por página, que :meth:`cjsg_parse` lê; com ``retomada``, a pasta.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpi = jus.scraper("tjpi")
            >>> paginas = tjpi.cjsg_download("dano moral", paginas=1)
        """
        _params.trocar_datas_renomeadas(kwargs, "TJPI", "cjsg", _MOTIVO_DA_TROCA)
        return super().cjsg_download(pesquisa, paginas, **kwargs)

    def baixar_acordao(self, id_documento: str, diretorio: str | Path | None = None) -> str:
        """Baixa o inteiro teor de uma decisão da busca, em HTML, da página pública dela no portal.

        No acórdão, a página traz a ementa e o acórdão, com o relatório e o
        voto. Serve também às decisões terminativas e às teses de
        uniformização, cujo texto a busca já traz em ``inteiro_teor``. O portal
        não abre a página das súmulas, que a busca traz inteiras (erro HTTP 500
        em 25/12/2026).

        O arquivo é a página inteira, como veio, com o cabeçalho do portal e o
        quadro "Detalhes" (órgão, relator, classe e partes); o texto puro sai,
        por exemplo, com ``juscraper.common.texto.html_para_texto``.

        Um pedido por decisão, a ``sleep_time`` segundos ou mais do anterior.
        O arquivo que já está no destino volta sem pedido.

        Args:
            id_documento: Coluna ``id_documento`` do :meth:`cjsg`.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                HTML vai para ``<diretorio>/acordaos/<id_documento>.html``.

        Raises:
            EntradaInvalidaError: ``id_documento`` vazio ou fora da forma do
                portal; antes do pedido. Subclasse de ``ValueError``.
            DocumentoIndisponivelError: O portal não conhece o id, ou a página
                dele vem sem o texto; nada é gravado.
            PaginaInesperadaError: Resposta que não é a página da decisão.
            RetryExhaustedError: Erro do portal depois das tentativas do perfil
                ``"acordao"``, como nas súmulas.

        Returns:
            Caminho do HTML gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpi = jus.scraper("tjpi")
            >>> df = tjpi.cjsg("dano moral", paginas=1)
            >>> caminho = tjpi.baixar_acordao(df["id_documento"].iloc[0])
        """
        codigo = _acordao.id_da_linha(id_documento)
        pasta = Path(diretorio if diretorio is not None else self.download_path) / "acordaos"

        def pedir() -> bytes:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resposta = self._request_with_retry(
                    "GET",
                    _acordao.url_do_documento(codigo),
                    perfil=_PERFIL_ACORDAO,
                    on_response=partial(_acordao.conferir_encontrado, id_documento=codigo),
                )
            return _acordao.conteudo_do_documento(resposta, codigo)

        return _core_download.baixar_arquivo(pasta / f"{codigo}.html", pedir)

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o inteiro teor de cada linha da busca, em HTML; ver :meth:`baixar_acordao`.

        Um pedido por linha, na ordem da tabela. A linha cujo arquivo já está
        em ``diretorio`` não faz pedido, e a falha de uma linha não interrompe
        o lote.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com a coluna ``id_documento``.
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
                ``motivo_falha``: ``entrada_invalida``, ``nao_encontrado`` (o
                portal não tem o texto), ``resposta_inesperada`` ou um motivo de
                rede de :data:`~juscraper.core.failures.MOTIVOS_FALHA`, como
                ``retry_esgotado_500`` nas súmulas, num ``UserWarning`` ao fim. O primeiro
                ``bloqueio_anti_bot`` ou ``erro_de_gravacao`` encerra o lote, e
                as linhas seguintes saem com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpi = jus.scraper("tjpi")
            >>> df = tjpi.cjsg("dano moral", paginas=1, tipo="Acórdão")
            >>> df = tjpi.baixar_acordaos(df, diretorio="tjpi", retomada="tjpi_acordaos")
        """
        inp = _schemas_mod.InputBaixarAcordaosTJPI(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_do_cjsg(
            self.baixar_acordao, inp, _LOTE_ACORDAOS, Chamada("TJPI", "TJPIScraper.baixar_acordaos")
        )
