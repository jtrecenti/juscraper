"""Main scraper for Tribunal de Justiça de São Paulo (TJSP)."""
from __future__ import annotations

import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any, ClassVar, Literal, cast, overload

import numpy as np
import pandas as pd

from ...core.http import USER_AGENT_DO_JUSCRAPER, RequestPolicy
from ...utils.pagination.retomada import (
    Retomada,
    recusar_diretorio_com_retomada,
)
from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.base import EsajSearchScraper
from .._esaj.cjpg import EsajCjpgScraper
from .._esaj.cpopg import EsajCpopgScraper
from .._esaj.download import HEADERS_DO_ESAJ, pasta_da_chamada
from .._esaj.falhas_processo import (
    NaRetomada,
    avisar_falhas_da_pasta,
    avisar_falhas_de_processo,
    motivos_da_pasta,
)
from .._esaj.retomada import ler_pasta_do_esaj
from .._esaj.schemas import InputCJSGEsajBase
from .cposg_download import cposg_download_html
from .cposg_parse import cposg_parse_manager, linhas_do_processo, tabela_vazia
from .eproc.parse import Endpoint
from .eproc.raspador import ChamadaPublica, EprocTJSPMixin
from .exceptions import QueryTooLongError
from .forms import build_tjsp_cjsg_body
from .schemas import (
    METHOD_API_REMOVIDO,
    InputCJPGTJSP,
    InputCJSGTJSP,
    InputCPOPGDownloadTJSP,
    InputCPOPGTJSP,
    InputCPOSGTJSP,
)

HEADERS_DE_CHROME: Mapping[str, str] = MappingProxyType({
    **HEADERS_DO_ESAJ,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
    ),
})
"""Os headers de navegador dos pedidos do TJSP ao eSAJ (``cjsg``, documentos e árvores)."""


# Cada capacidade do eSAJ (cjpg, sentença, as duas rotas do acórdão) é uma base da família; o
# TJSP é o único que tem as quatro, e a soma passa de ``max-parents`` sem ser hierarquia funda.
class TJSPScraper(  # pylint: disable=too-many-ancestors
    EprocTJSPMixin, EsajCpopgScraper, EsajCjpgScraper, EsajAcordaoCjsgScraper, EsajAcordaoScraper,
):
    """Raspador principal do TJSP, pelas páginas do eSAJ e, no ``cjpg`` e no ``cjsg``, também pelo eproc.

    O inteiro teor do acórdão sai por duas rotas: ``baixar_acordao``, pelo
    ``cd_acordao`` do cjsg, num pedido (:mod:`juscraper.courts._esaj.acordao_cjsg`),
    e ``baixar_acordao_por_processo``, pela movimentação do processo, para quem
    só tem o número e a data de julgamento (:mod:`juscraper.courts._esaj.acordao`).
    O ``fonte`` do ``cjpg`` e do ``cjsg`` escolhe o eSAJ, o eproc
    (:mod:`juscraper.courts.tjsp.eproc`) ou os dois.
    """

    BASE_URL = "https://esaj.tjsp.jus.br/"
    TRIBUNAL_NAME = "TJSP"
    CPOSG_PATH = "cposg/"
    MOVIMENTACOES_AJAX = True
    FONTES_FORA_DO_ESAJ = frozenset({"eproc"})
    INPUT_CJSG = InputCJSGTJSP
    INPUT_CJPG = InputCJPGTJSP
    INPUT_CPOPG = InputCPOPGTJSP
    # A busca do eproc só lê: repetir o POST que estourou o prazo ou perdeu a conexão não muda nada no portal.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        **EsajSearchScraper.perfis_http,
        "eproc": RequestPolicy(timeout=(15, 180), retry_on_timeout=True, retry_on_connection_error=True),
    }
    # O eSAJ do TJSP responde diferente a quem não se apresenta como navegador; o eproc fecha a conexão
    # do User-Agent de navegador sem responder, e por isso leva o do juscraper, qualquer que seja o da sessão.
    headers_por_perfil: ClassVar[Mapping[str, Mapping[str, str]]] = dict.fromkeys(
        EsajSearchScraper.headers_por_perfil, HEADERS_DE_CHROME,
    ) | {"eproc": MappingProxyType({"User-Agent": USER_AGENT_DO_JUSCRAPER})}

    def __init__(
        self,
        verbose: int = 0,
        download_path: str | None = None,
        sleep_time: float = 0.5,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador.

        Args:
            verbose: Nível de log; ``0`` silencia as mensagens informativas.
            download_path: Pasta dos arquivos baixados; com ``None``, uma pasta
                temporária é criada no primeiro uso.
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 0,5.
            **kwargs: Demais opções de :class:`~juscraper.core.http.HTTPScraper`,
                como ``politica``; nome desconhecido levanta ``TypeError``.
        """
        super().__init__(
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )
        self.u_base = self.BASE_URL
        self.method: Literal["html"] | None = None

    def set_download_path(self, path: str | None = None) -> None:
        """Define a pasta base dos downloads.

        Args:
            path: Pasta onde os ``*_download`` gravam os arquivos; com ``None``,
                uma pasta temporária é criada no primeiro uso.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> tjsp.set_download_path("dados/tjsp")
        """
        self._download_path = path

    def set_method(self, method: str) -> None:
        """Valida e guarda o método de acesso do cpopg/cposg; só ``'html'`` é aceito.

        Args:
            method: Método de acesso; só ``"html"``.

        Raises:
            ValueError: Quando ``method`` é ``"api"``, que foi removido, ou
                outro valor diferente de ``"html"``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> tjsp.set_method("html")
        """
        if method == "api":
            raise ValueError(METHOD_API_REMOVIDO)
        if method != "html":
            raise ValueError(f"Método {method} nao suportado. O único método suportado é 'html'.")
        self.method = "html"

    # --- busca por fonte (cjsg e cjpg) ------------------------------------

    def _schema_da_busca(self, endpoint: Endpoint) -> type[InputCJPGTJSP | InputCJSGTJSP]:
        return self.INPUT_CJPG if endpoint == "cjpg" else self.INPUT_CJSG

    # --- cjsg -----------------------------------------------------------

    # Repete as overloads de ``EsajSearchScraper.cjsg`` porque aqui ``pesquisa``
    # tem default ``""``.
    @overload
    def cjsg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> int: ...

    @overload
    def cjsg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[False],
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @overload
    def cjsg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: bool,
        **kwargs: Any,
    ) -> pd.DataFrame | int: ...

    @overload
    def cjsg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    def cjsg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame | int:
        """Pesquisa jurisprudência de segundo grau e do Colégio Recursal do TJSP (CJSG).

        Com ``fonte="esaj"`` (o default), busca no eSAJ, como
        ``EsajSearchScraper.cjsg``, mas ``pesquisa`` aceita string vazia,
        para buscar só por filtros. O eSAJ aceita até 1 ano entre
        ``data_julgamento_inicio`` e ``data_julgamento_fim``; com
        ``auto_chunk`` (o default), o intervalo maior é dividido em janelas, e
        o acórdão (``cd_acordao``) que aparece em duas sai uma vez.

        Parte do TJSP já decide no eproc, e essas decisões não aparecem no
        eSAJ: no Colégio Recursal, as turmas cíveis desde 31/03/2025 e as da
        Fazenda Pública desde 24/08/2026; no segundo grau, o direito privado
        desde 21/07/2025 e o direito público desde 24/08/2026. O processo antigo
        levado ao eproc fica no eSAJ só com os acórdãos de antes da migração.
        ``fonte="eproc"`` busca só no eproc, e ``fonte="ambos"``, nos dois
        (em 144 decisões do eproc sorteadas, nenhuma estava no eSAJ). Com
        ``fonte="esaj"``, a busca cujo intervalo de julgamento chega a
        21/07/2025 (a 31/03/2025, com ``baixar_sg=False``), ou que não tem
        fim, emite :class:`~juscraper.courts.tjsp.exceptions.DecisoesNoEprocWarning`
        (subclasse de ``UserWarning``), uma vez por chamada. A medição está em
        ``docs/condutas-dos-sistemas.md``.

        No eproc, a busca inteira (``paginas=None`` e ``auto_chunk=True``) é
        partida até cada pedaço caber numa resposta de 100 decisões: por data,
        até o dia, e o dia, pelas facetas do portal (órgão julgador, classe,
        assunto e relator). Sem ``data_julgamento_inicio``, ela começa em
        01/01/2025. O eproc entrega só a primeira página de cada busca (a
        segunda repete parte dela), então ``paginas`` acima de 1 levanta
        ``ValueError`` antes de qualquer pedido, e ``auto_chunk=False`` traz as
        100 primeiras, com ``UserWarning``.

        Args:
            pesquisa: Termo livre buscado no acórdão e na ementa. Vazio, a
                busca vai só pelos filtros. Até 120 caracteres.
            paginas: Páginas 1-based; ``None`` baixa todas. Com ``"ambos"``,
                vale para cada fonte.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJSP) de :class:`InputCJSGTJSP`.
                Com ``"ambos"``, ``count_only`` soma as duas fontes, e
                ``retomada`` grava cada uma na sua subpasta, ``eproc`` e
                ``esaj``.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido, ou um
                filtro só do eSAJ vem com ``fonte="eproc"`` ou ``"ambos"``.
            ValueError: No eSAJ, quando o intervalo de julgamento passa de 1
                ano com ``paginas`` (fora de ``count_only``) ou com
                ``auto_chunk=False``; com ``fonte="eproc"`` ou ``"ambos"``,
                quando ``paginas`` passa da página 1.
            QueryTooLongError: Quando ``pesquisa`` passa de 120 caracteres.
            PastaRecusadaError: Com ``fonte="eproc"`` ou ``"ambos"``, quando
                ``retomada`` é a pasta de uma coleta só do eSAJ.
            ColetaParcialError: Quando a coleta para depois de baixar parte
                do resultado, ou parte das páginas baixadas não pode ser lida;
                o que foi lido vai em ``.resultado``. Com ``"ambos"``, também
                quando o eproc falha depois do eSAJ.

        Returns:
            Uma linha por decisão (colunas de
                :class:`OutputCJSGTJSP` — ``processo``, ``ementa``,
                ``data_julgamento``, ``relator``, ``orgao_julgador``, mais
                ``cd_acordao`` e ``classe_assunto`` nas linhas do eSAJ e
                ``id_jurisprudencia``, ``classe``, ``tipo_documento``,
                ``relator_para_acordao`` e ``decisao`` nas do eproc), com
                ``fonte`` dizendo de onde veio cada linha; ``int`` com o
                total de resultados quando ``count_only=True``. Nas linhas do
                eproc, ``processo`` é o CNJ sem o sufixo ``/TJSP``,
                ``classe``, o nome da classe sem a sigla, e
                ``tipo_documento``, ``"Acórdão"`` ou ``"Decisão monocrática"``.
                A data que o eSAJ grava como 30/12/1899, no lugar da que falta,
                sai vazia.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.cjsg("dano moral", paginas=range(1, 3),
            ...                data_julgamento_inicio="01/01/2024")
            >>> # As duas fontes, num mês:
            >>> df = tjsp.cjsg("dano moral", fonte="ambos",
            ...                data_julgamento_inicio="01/11/2026",
            ...                data_julgamento_fim="30/11/2026")
            >>> n = tjsp.cjsg("dano moral", count_only=True)
        """
        return self._buscar_por_fonte(self._busca_cjsg(), pesquisa, paginas, kwargs)

    def cjsg_download(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """Baixa as páginas HTML brutas do CJSG TJSP (sem parsear).

        Recebe os parâmetros de :meth:`cjsg`. Com ``fonte="eproc"`` ou
        ``"ambos"``, as respostas de cada fonte vão para a sua subpasta,
        ``eproc`` e ``esaj``, que :meth:`cjsg_parse` lê; no eproc, uma
        resposta por pedaço da busca, de 1,5 a 3 MB cada. O aviso das decisões
        que só o eproc tem sai só de :meth:`cjsg`.

        Args:
            pesquisa: Termo livre. Default ``""``. Até 120 caracteres.
            paginas: Páginas 1-based; ``None`` baixa todas.
            diretorio: Pasta desta chamada, no lugar de :attr:`download_path`.
                Não combina com ``retomada``.
            **kwargs: Os filtros de :meth:`cjsg`.

        Returns:
            Caminho do diretório onde os HTMLs foram salvos; com ``retomada``,
                a pasta dela, que :meth:`cjsg_parse` lê.

        Raises:
            ValueError: Quando ``diretorio`` e ``retomada`` vêm juntos, antes de
                qualquer pedido.
        """
        chamada = ChamadaPublica(pesquisa, paginas, diretorio, kwargs)
        return self._baixar_por_fonte(self._busca_cjsg(), chamada, self._cjsg_download)

    def cjsg_parse(self, path: str | Path) -> pd.DataFrame:
        """Lê os arquivos baixados por :meth:`cjsg_download`, ou a pasta de ``retomada``.

        A pasta com as subpastas ``esaj`` e ``eproc`` (de ``fonte="eproc"`` ou
        ``"ambos"``) é lida fonte a fonte; a sem elas, como a do eSAJ.

        Args:
            path: Arquivo HTML ou diretório com os arquivos baixados, ou a
                pasta de ``retomada``.

        Returns:
            Uma linha por decisão, com ``fonte``.
        """
        return self._ler_por_fonte("cjsg", path, self._cjsg_parse)

    def _build_cjsg_body(self, inp: InputCJSGEsajBase) -> dict:
        return build_tjsp_cjsg_body(cast(InputCJSGTJSP, inp))

    # --- cjpg -----------------------------------------------------------

    @overload
    def cjpg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> int: ...

    @overload
    def cjpg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[False],
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @overload
    def cjpg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: bool,
        **kwargs: Any,
    ) -> pd.DataFrame | int: ...

    @overload
    def cjpg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    def cjpg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame | int:
        """Pesquisa jurisprudência de primeiro grau do TJSP (CJPG).

        Com ``fonte="esaj"`` (o default), busca no eSAJ, como
        ``EsajCjpgScraper.cjpg``. O eSAJ aceita até 1 ano entre
        ``data_julgamento_inicio`` e ``data_julgamento_fim``; com
        ``auto_chunk`` (o default), o intervalo maior é dividido em janelas.

        Parte do primeiro grau já decide no eproc, e essas decisões não aparecem
        no eSAJ: o Juizado Especial Cível desde 31/03/2025, o cível desde
        21/07/2025 e a Fazenda Pública de 24/08 a 16/11/2026. ``fonte="eproc"``
        busca só no eproc, e ``fonte="ambos"``, nos dois. No eproc vêm as
        sentenças e as decisões monocráticas (``tipo_documento``). Com
        ``fonte="esaj"``, a busca que chega a 31/03/2025, ou que não tem fim,
        emite :class:`~juscraper.courts.tjsp.exceptions.DecisoesNoEprocWarning`,
        uma vez por chamada. A medição está em ``docs/condutas-dos-sistemas.md``.

        No eproc, a busca inteira (``paginas=None`` e ``auto_chunk=True``) é
        partida até cada pedaço caber numa resposta de 100 decisões, como no
        :meth:`cjsg`; sem ``data_julgamento_inicio``, ela começa em 01/01/2025,
        e ``paginas`` acima de 1 levanta ``ValueError`` antes de qualquer
        pedido.

        Args:
            pesquisa: Termo livre buscado na decisão. Vazio, a busca vai só
                pelos filtros. Até 120 caracteres.
            paginas: Páginas 1-based; ``None`` baixa todas. Com ``"ambos"``,
                vale para cada fonte; ignorado com ``count_only=True``, com
                ``UserWarning``.
            **kwargs: [Filtros](../filtros.md#InputCJPGTJSP) de :class:`InputCJPGTJSP`.
                ``max_passadas`` e ``tentativas_no_zero`` só valem no eSAJ.
                Com ``"ambos"``, ``count_only`` soma as duas fontes, e
                ``retomada`` grava cada uma na sua subpasta, ``eproc`` e
                ``esaj``.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido, um filtro
                só do eSAJ vem com ``fonte="eproc"`` ou ``"ambos"``, ou sem
                termo nem filtro: o eSAJ recusa a busca com "Preencha ao
                menos um campo de pesquisa.".
            ValueError: No eSAJ, quando o intervalo de julgamento passa de 1
                ano com ``paginas`` (fora de ``count_only``) ou com
                ``auto_chunk=False``; com ``fonte="eproc"`` ou ``"ambos"``,
                quando ``paginas`` passa da página 1.
            BuscaRecusadaError: Quando o eSAJ recusa a busca mesmo assim; a
                mensagem do portal vai no erro.
            QueryTooLongError: Quando ``pesquisa`` passa de 120 caracteres.
            PastaRecusadaError: Com ``fonte="eproc"`` ou ``"ambos"``, quando
                ``retomada`` é a pasta de uma coleta só do eSAJ.
            ColetaParcialError: Quando a coleta para depois de baixar parte
                do resultado, ou parte das páginas baixadas não pode ser lida;
                o que foi lido vai em ``.resultado``. Com ``"ambos"``, também
                quando o eproc falha depois do eSAJ.

        Returns:
            Uma linha por decisão (colunas de :class:`OutputCJPGTJSP` —
                ``id_processo``, ``classe``, ``relator``, ``vara`` e
                ``decisao`` nas duas fontes; ``cd_processo``, ``assunto``,
                ``comarca``, ``foro`` e ``data_disponibilizacao`` nas do eSAJ;
                ``id_jurisprudencia``, ``tipo_documento``,
                ``data_julgamento`` e ``data_publicacao`` nas do eproc), com
                ``fonte`` dizendo de onde veio cada linha; ``int`` com o
                total de resultados quando ``count_only=True``. Nas linhas do
                eproc, ``vara`` é o órgão julgador e ``relator``, o
                magistrado, como no eSAJ. A ``data_disponibilizacao`` que o
                eSAJ grava como 30/12/1899, no lugar da que falta, sai vazia.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.cjpg("dano moral", paginas=range(1, 3), vara="1-1-1")
            >>> # As duas fontes, num dia:
            >>> df = tjsp.cjpg("dano moral", fonte="ambos",
            ...                data_julgamento_inicio="25/11/2026",
            ...                data_julgamento_fim="25/11/2026")
            >>> n = tjsp.cjpg("dano moral", fonte="eproc", count_only=True)
        """
        return self._buscar_por_fonte(self._busca_cjpg(), pesquisa, paginas, kwargs)

    def cjpg_download(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """Baixa as páginas HTML brutas do CJPG do TJSP (sem parsear).

        Recebe os parâmetros de :meth:`cjpg`. Com ``fonte="eproc"`` ou
        ``"ambos"``, as respostas de cada fonte vão para a sua subpasta,
        ``eproc`` e ``esaj``, que :meth:`cjpg_parse` lê; no eproc, uma
        resposta por pedaço da busca, de 1,5 a 3 MB cada. O aviso das decisões
        que só o eproc tem sai só de :meth:`cjpg`.

        Args:
            pesquisa: Termo livre. Default ``""``. Até 120 caracteres.
            paginas: Páginas 1-based; ``None`` baixa todas.
            diretorio: Pasta desta chamada, no lugar de :attr:`download_path`.
                Não combina com ``retomada``.
            **kwargs: Os filtros de :meth:`cjpg`.

        Returns:
            Caminho do diretório onde os HTMLs foram salvos; com ``retomada``,
                a pasta dela, que :meth:`cjpg_parse` lê.

        Raises:
            ValueError: Quando ``diretorio`` e ``retomada`` vêm juntos, antes de
                qualquer pedido.
        """
        chamada = ChamadaPublica(pesquisa, paginas, diretorio, kwargs)
        return self._baixar_por_fonte(self._busca_cjpg(), chamada, self._cjpg_download)

    def cjpg_parse(self, path: str | Path) -> pd.DataFrame:
        """Lê os arquivos baixados por :meth:`cjpg_download`, ou a pasta de ``retomada``.

        A pasta com as subpastas ``esaj`` e ``eproc`` (de ``fonte="eproc"`` ou
        ``"ambos"``) é lida fonte a fonte; a sem elas, como a do eSAJ
        (``EsajCjpgScraper.cjpg_parse``).

        Args:
            path: Arquivo HTML ou diretório com os arquivos baixados, ou a
                pasta de ``retomada``.

        Returns:
            Uma linha por decisão, com ``fonte``.
        """
        return self._ler_por_fonte("cjpg", path, self._cjpg_parse)

    # --- cpopg ----------------------------------------------------------
    # O fluxo é o da família (:class:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper`);
    # o TJSP só acrescenta ``method``, que os schemas dele validam.

    def cpopg(  # noqa: PLR0913 - argumentos da API pública (InputCPOPGTJSP)
        self,
        id_cnj: str | Iterable[str],
        method: Literal["html"] = "html",
        *,
        baixar_movimentacoes: bool = True,
        download_pecas: bool = False,
        diretorio: str | Path | None = None,
        retomada: str | Path | None = None,
    ) -> dict[str, pd.DataFrame]:
        """Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraídas.

        Baixa numa pasta nova de :attr:`download_path`
        (``cpopg_composto/<data>_<sufixo>``) e, ao terminar, apaga só ela: o
        que um ``cpopg_download`` anterior ou o usuário deixou ali não é lido
        nem apagado.

        Args:
            id_cnj: Número CNJ ou coleção deles (lista, tupla, a coluna de um
                DataFrame). O número inválido vira a linha
                ``entrada_invalida`` de ``basicos``, sem derrubar o lote.
            method: Só ``"html"`` (páginas do eSAJ), o default; o ``"api"``
                foi removido.
            baixar_movimentacoes: Com ``False``, a tabela das movimentações
                sai vazia (menos na página no formato antigo, que já traz a
                lista), e cada processo deixa de custar um pedido a mais por
                cinco movimentações, mais um.
            download_pecas: Com ``True``, baixa também o PDF de cada documento
                público das movimentações, sem login, com dois pedidos por
                documento; o documento com senha fica de fora. Exige
                ``baixar_movimentacoes=True`` e ``diretorio``.
            diretorio: Onde ficam os PDFs de ``download_pecas``, em
                ``<diretorio>/cpopg/<cnj>/documentos/<cdDocumento>.pdf``. Só
                com ``download_pecas=True``.
            retomada: Pasta da coleta retomável: repetida com os mesmos
                argumentos e a mesma pasta, a chamada consulta só os processos
                que faltam ou que falharam por motivo passageiro
                (``nao_encontrado`` e ``entrada_invalida`` ficam). Ver
                "Coleta retomável" em ``docs/api-conventions.md``.

        Raises:
            pydantic.ValidationError: Quando ``method`` não é ``"html"``, ou quando
                ``download_pecas`` não combina com
                ``baixar_movimentacoes`` ou ``diretorio``, antes de qualquer
                pedido.
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            ValueError: Quando nenhum arquivo baixado pode ser lido e nenhum
                processo falhou no download; a pasta da chamada fica, e o erro
                traz o caminho dela.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra
                execução, antes de qualquer pedido. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando a coleta para com
                processo gravado; ``.resultado`` traz ``basicos`` da pasta.

        Returns:
            Tabelas ``basicos``, ``partes``, ``movimentacoes``,
                ``peticoes_diversas``, ``audiencias``, ``historico_classes``,
                ``incidentes`` e ``delegacia``, ligadas a ``basicos`` por
                ``file_path``; o bloco que a página não tem sai como tabela
                vazia, com as colunas. Todo CNJ pedido, e só ele, aparece em
                ``basicos``, com o número em ``id_processo`` (``None`` na
                célula vazia) e ``motivo_falha`` ``None`` quando lido; o que
                falhou tem só ``id_processo`` e o motivo (``nao_encontrado``,
                ``entrada_invalida``, ``http_<status>``, ``conexao``,
                ``timeout``, ``limite_de_requisicoes``, ``erro_de_gravacao`` ou
                ``resposta_inesperada``, este também para o arquivo que não
                pode ser lido), e as falhas saem num único ``UserWarning``. O
                processo em segredo de justiça (a página pede a senha) fica
                fora das tabelas, num ``UserWarning`` à parte, só na chamada que fez a
                consulta. Em ``basicos``,
                ``situacao`` é a do cabeçalho ("Extinto", "Suspenso" etc.), e
                ``tipo_distribuicao``, o texto depois de " - " em
                ``data_distribuicao`` ("Livre", "Prevenção", "Dependência
                (<CNJ>)" etc.). ``partes`` traz também as partes que a página
                só mostra depois de "Mais", e ``reu_preso`` diz se a parte tem
                a marca "Réu Preso", que indica que o réu esteve preso em
                algum momento do processo, e não que está preso hoje.
                ``incidentes`` traz a classe, o CNJ (``id_incidente``, ``None``
                no incidente numerado, como "Progressão de Regime - 00001") e
                ``cd_incidente``; ``delegacia``, os documentos da polícia
                (comunicação de prisão em flagrante, inquérito, boletim de
                ocorrência). ``movimentacoes`` traz a lista completa;
                ``cd_documento`` e ``documento_publico`` dizem se a linha tem
                documento e se ele abre sem senha, e ``caminho_documento``, o
                PDF baixado (``None`` sem ``download_pecas``, com senha ou com
                falha, que sai num ``UserWarning``). A coluna ``data`` das
                tabelas e ``data_distribuicao`` saem vazias quando o eSAJ
                grava a data que falta como 30/12/1899. Com ``retomada``, as
                tabelas são as da pasta, na ordem de ``id_cnj``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> tabelas = tjsp.cpopg("0000000-00.0000.0.00.0000")
            >>> partes = tabelas["partes"]
        """
        inp = InputCPOPGTJSP.model_validate({
            "id_cnj": id_cnj, "method": method, "baixar_movimentacoes": baixar_movimentacoes,
            "download_pecas": download_pecas, "diretorio": diretorio, "retomada": retomada,
        })
        self.method = inp.method
        return self._cpopg(inp)

    # pylint: disable-next=arguments-differ  # o TJSP mantém ``method`` na 2ª posição da API pública
    def cpopg_download(  # noqa: PLR0913 - argumentos da API pública (InputCPOPGDownloadTJSP)
        self,
        id_cnj: str | Iterable[str],
        method: Literal["html"] = "html",
        diretorio: str | Path | None = None,
        *,
        baixar_movimentacoes: bool = True,
        download_pecas: bool = False,
        retomada: str | Path | None = None,
    ) -> dict[str, str] | str:
        """Baixa as páginas HTML do CPOPG.

        Args:
            id_cnj: Número CNJ ou coleção deles, como no :meth:`cpopg`.
            method: Só ``"html"``, o default, como no :meth:`cpopg`.
            diretorio: Pasta desta chamada, no lugar de :attr:`download_path`.
                Com ``retomada``, só junto de ``download_pecas=True``.
            baixar_movimentacoes: Como no :meth:`cpopg`. Com ``True``, baixa de
                novo o processo que a pasta guarda sem as movimentações.
            download_pecas: Com ``True``, grava também o PDF de cada documento
                público das movimentações em
                ``<diretorio>/cpopg/<cnj>/documentos/<cdDocumento>.pdf``, como
                no :meth:`cpopg`, e baixa de novo o processo que a pasta guarda
                com documento público sem PDF, pedindo só os PDFs que faltam.
            retomada: Como no :meth:`cpopg`; cada processo vai para a pasta
                com as tabelas, e não em HTML, e os PDFs de ``download_pecas``,
                para ``diretorio``.

        Returns:
            ``{CNJ formatado: motivo_falha}`` dos processos que ficaram sem
                arquivo, com os motivos de :meth:`cpopg`; vazio quando todos
                foram baixados. As falhas também saem num ``UserWarning`` (o
                processo que pede a senha, num aviso à parte) e ficam gravadas
                na pasta, e :meth:`cpopg_parse` as devolve em ``basicos``. Com
                ``retomada``, a pasta dela, que :meth:`cpopg_parse` lê.

        Raises:
            pydantic.ValidationError: Quando ``method`` não é ``"html"``, ou
                com ``download_pecas=True`` e ``baixar_movimentacoes=False``,
                antes de qualquer pedido.
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            ValueError: Quando ``diretorio`` e ``retomada`` vêm juntos sem
                ``download_pecas=True``, antes de qualquer pedido.
        """
        inp = InputCPOPGDownloadTJSP.model_validate({
            "id_cnj": id_cnj, "method": method, "baixar_movimentacoes": baixar_movimentacoes,
            "download_pecas": download_pecas, "retomada": retomada,
        })
        self.method = inp.method
        return self._cpopg_download(inp, diretorio)

    # --- cposg ----------------------------------------------------------

    def cposg(
        self, id_cnj: str | Iterable[str], method: Literal["html"] = "html", *, retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Consulta processos de segundo grau pelo número CNJ.

        Baixa numa pasta nova de :attr:`download_path`
        (``cposg_composto/<data>_<sufixo>``) e, ao terminar, apaga só ela: o
        que um ``cposg_download`` anterior ou o usuário deixou ali não é lido
        nem apagado.

        Args:
            id_cnj: Número CNJ ou coleção deles, como no :meth:`cpopg`.
            method: Só ``"html"``, o default; o ``"api"`` foi removido.
            retomada: Pasta da coleta retomável, como no :meth:`cpopg`.

        Raises:
            pydantic.ValidationError: Quando ``method`` não é ``"html"``,
                antes de qualquer pedido.
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra
                execução, antes de qualquer pedido. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando a coleta para com
                processo gravado; ``.resultado`` traz a tabela da pasta.

        Returns:
            Uma linha por processo pedido, e só por ele, com o número em
                ``processo`` (``None`` na célula vazia), os dados do processo
                e ``motivo_falha``: ``None`` no processo
                lido; no que falhou, os motivos do :meth:`cpopg`, em que
                ``nao_encontrado`` quer dizer que a consulta de 2º grau não
                mostra o número. As falhas saem num único ``UserWarning``. Com
                ``retomada``, a tabela da pasta, na ordem de ``id_cnj``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.cposg("0000000-00.0000.0.00.0000")
        """
        inp = InputCPOSGTJSP.model_validate({"id_cnj": id_cnj, "method": method, "retomada": retomada})
        self.method = inp.method
        ids = inp.id_cnj
        if inp.retomada is not None:
            tabela = self.cposg_parse(self._cposg_na_retomada(inp, self.download_path))
            avisar_falhas_da_pasta(tabela, "processo", "TJSPScraper.cposg", "Eles saem no DataFrame")
            return tabela
        with pasta_da_chamada(self.download_path, "cposg_composto") as pasta:
            # Como no cpopg: o parse lê as falhas do download e avisa uma vez só.
            self._baixar_cposg(ids, str(pasta))
            result = cposg_parse_manager(str(pasta), metodo="TJSPScraper.cposg", pedidos=ids)
        shutil.rmtree(pasta)
        return result

    def cposg_download(
        self,
        id_cnj: str | Iterable[str],
        method: Literal["html"] = "html",
        diretorio: str | Path | None = None,
        *,
        retomada: str | Path | None = None,
    ) -> dict[str, str] | str:
        """Baixa as páginas HTML do CPOSG.

        Args:
            id_cnj: Número CNJ ou coleção deles, como no :meth:`cpopg`.
            method: Só ``"html"``, o default, como no :meth:`cposg`.
            diretorio: Pasta desta chamada, no lugar de :attr:`download_path`.
                Não combina com ``retomada``.
            retomada: Como no :meth:`cposg`; cada processo vai para a pasta
                com as linhas do :meth:`cposg`, e não em HTML.

        Returns:
            ``{CNJ formatado: motivo_falha}`` dos processos que ficaram sem
                arquivo, com os motivos de :meth:`cposg`; vazio quando todos
                foram baixados. As falhas também saem num ``UserWarning`` e
                ficam gravadas na pasta, e :meth:`cposg_parse` as devolve no
                DataFrame. Com ``retomada``, a pasta dela, que
                :meth:`cposg_parse` lê.

        Raises:
            pydantic.ValidationError: Quando ``method`` não é ``"html"``,
                antes de qualquer pedido.
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            ValueError: Quando ``diretorio`` e ``retomada`` vêm juntos, antes de
                qualquer pedido.
        """
        inp = InputCPOSGTJSP.model_validate({"id_cnj": id_cnj, "method": method, "retomada": retomada})
        self.method = inp.method
        if inp.retomada is not None:
            recusar_diretorio_com_retomada(diretorio, inp.retomada)
            # Os motivos saem do índice, sem ler a tabela: no cposg, são os das linhas dela.
            motivos: dict[str, str] = {}
            pasta = self._cposg_na_retomada(inp, self.download_path, motivos)
            avisar_falhas_de_processo(
                motivos, [], "TJSPScraper.cposg_download", "Eles saem no DataFrame de cposg_parse",
            )
            return pasta
        falhas = self._baixar_cposg(inp.id_cnj, str(diretorio or self.download_path))
        avisar_falhas_de_processo(
            falhas, [], "TJSPScraper.cposg_download",
            "Esses processos ficam sem arquivo; cposg_parse os devolve no DataFrame",
        )
        return falhas

    def _baixar_cposg(self, ids: list, pasta: str, *, na_retomada: NaRetomada | None = None) -> dict[str, str]:
        """Download do cposg sem o aviso, que fica com quem chama: ``cposg_download`` ou o parse do ``cposg``."""
        return cposg_download_html(self, ids, pasta, na_retomada=na_retomada)

    def _cposg_na_retomada(self, inp: InputCPOSGTJSP, base: str, motivos: dict[str, str] | None = None) -> str:
        """O lote do cposg com a pasta de ``inp.retomada`` (:meth:`_na_retomada`): a linha de cada processo.

        Em ``motivos``, quando dado, entram os de :func:`~juscraper.courts._esaj.falhas_processo.motivos_da_pasta`,
        lidos antes de a pasta fechar.
        """

        def baixar(raiz: str, retomada: Retomada | None) -> None:
            na_retomada = None if retomada is None else NaRetomada(retomada, linhas_do_processo)
            self._baixar_cposg(inp.id_cnj, raiz, na_retomada=na_retomada)
            if motivos is not None and retomada is not None:
                motivos.update(motivos_da_pasta(retomada, inp.id_cnj))

        return self._na_retomada(inp, base, "cposg", baixar)

    def cposg_parse(self, path: str | Path) -> pd.DataFrame:
        """Lê os arquivos HTML baixados por :meth:`cposg_download`.

        Com a coluna ``motivo_falha``, como no :meth:`cposg`: o arquivo que não
        pode ser lido e o processo que :meth:`cposg_download` não baixou nessa
        pasta saem numa linha com o motivo, e as falhas, num ``UserWarning``.
        A pasta de ``retomada`` se lê sem aviso, que sai no download.

        Args:
            path: Pasta do download (ou a subpasta ``cposg`` dela), ou a pasta
                de ``retomada``.

        Returns:
            Uma linha por processo, com ``processo``, os dados do processo e
                ``motivo_falha``.
        """
        return ler_pasta_do_esaj(
            path,
            lambda _: tabela_vazia(),
            lambda pasta: cposg_parse_manager(str(pasta)),
            tribunal=self.TRIBUNAL_NAME,
            metodo="cposg",
        )


__all__ = ["QueryTooLongError", "TJSPScraper"]
