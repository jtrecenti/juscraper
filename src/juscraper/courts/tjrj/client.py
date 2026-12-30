"""Raspador do Tribunal de Justiça do Rio de Janeiro (TJRJ)."""
from __future__ import annotations

import functools
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only, ressalvar
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd, requests
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.http import RequestPolicy
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.courts._cjsg import CjsgComCatalogos, sem_cpopg, sem_cposg
from juscraper.utils.lote import DownloadEmLote, baixar_do_cjsg, rotulo_da_linha
from juscraper.utils.pagination._chamada import Chamada, PastaDeRetomada

if TYPE_CHECKING:
    from juscraper.core import download as _core_download
    from juscraper.utils import pagination as _pagination
    from juscraper.utils.pagination import Retomada

    from . import acordao as _acordao
    from . import download as _download_mod
    from . import parse as _parse_mod
    from . import schemas as _schemas
    from .download import ColetaDoCjsg
    from .schemas import InputCJSGTJRJ

    _BaseTJRJ = CjsgComCatalogos[InputCJSGTJRJ]
else:
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _acordao = modulo_sob_demanda("juscraper.courts.tjrj.acordao")
    _download_mod = modulo_sob_demanda("juscraper.courts.tjrj.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjrj.parse")
    _schemas = modulo_sob_demanda("juscraper.courts.tjrj.schemas")
    _BaseTJRJ = CjsgComCatalogos

    def __getattr__(nome: str) -> object:
        """Mantém ``abrir_formulario`` acessível para patches em testes sem carregar ``download`` no import."""
        if nome == "abrir_formulario":
            valor = _download_mod.abrir_formulario
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")

logger = logging.getLogger("juscraper.tjrj")

_LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("arq_ged",),
    coluna_caminho="caminho_acordao",
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "cod_documento", "arq_ged"),
    sinal_nao_encontrado="o gedcacheweb respondeu Documento inexistente",
)


def _cjsg_parse(raw_pages: list) -> pd.DataFrame:
    return _parse_mod.cjsg_parse(raw_pages)


class TJRJScraper(PastaDeDownloadMixin, _BaseTJRJ):
    """Raspador do Tribunal de Justiça do Rio de Janeiro.

    O formulário de busca do TJRJ mostra um reCAPTCHA, mas o backend não o
    valida: o fluxo inteiro funciona sem resolver nada.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJRJ]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjrj.schemas:InputCJSGTJRJ")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Acórdãos e monocráticas, da 2ª instância e das turmas recursais (`segundo_grau`, "
        "`turmas_recursais`), de todas as competências (`competencia`) e de todos os anos (`ano_inicio`, "
        "`ano_fim`); `paginas` vale para cada instância e competência",
        por_pagina="10",
        le_o_termo="Todas as palavras; aspas buscam a frase exata",
        monocraticas=True,
    )

    BASE_URL = "https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx"
    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
    )

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "formulario": RequestPolicy(timeout=30),
        "cjsg": RequestPolicy(timeout=60),
        "acordao": RequestPolicy(timeout=60),
    }

    def __init__(
        self,
        sleep_time: float = 1.0,
        *,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da primeira
                e de cada inteiro teor depois da busca ou de outro.
            download_path: Pasta de :meth:`baixar_acordaos`. ``None`` usa um
                diretório temporário.
            politica: Ajustes por campo dos perfis HTTP
                (:class:`~juscraper.core.http.RequestPolicy`), como
                ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("TJRJ", sleep_time=sleep_time, politica=politica)
        self.set_download_path(download_path)

    def _configure_session(self, session: requests.Session) -> None:
        session.headers["User-Agent"] = self.USER_AGENT

    def _baixar_cjsg(self, inp: InputCJSGTJRJ, retomada: Retomada | None) -> list:
        ressalvar(
            "maximo",
            "O TJRJ conta processos, e não decisões, e a tabela traz uma linha por processo; o que está em mais de uma "
            "competência ou instância conta em cada uma e sai uma vez só na tabela.",
        )
        abrir = globals().get("abrir_formulario") or _download_mod.abrir_formulario
        formulario = functools.cache(lambda: abrir(self._request_with_retry))

        # O formulário é adiado: a coleta que a pasta já tem inteira não o abre.
        coletas: dict[str, ColetaDoCjsg] = {}
        entre_pedidos = IntervaloEntrePedidos()
        for origem in inp.origens.values():
            coletas[origem] = _download_mod.ColetaDoCjsg(
                inp, origem, formulario, self._request_with_retry, self.sleep_time,
                da_pesquisa=coletas, catalogos=self._catalogos, entre_pedidos=entre_pedidos,
            )

        def buscar(origem: str, da_busca: Retomada | None) -> list:
            # A busca inteira conta como um pedido no intervalo que espaça os inteiros teores.
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                return coletas[origem].baixar(da_busca)

        try:
            paginas = _pagination.baixar_em_sequencia(
                inp.origens, buscar, _cjsg_parse, tribunal=self.tribunal_name, retomada=retomada
            )
        except ColetaParcialError as erro:
            erro.ajustar_resultado(_parse_mod.sem_processos_repetidos)  # a pasta guarda cada página como veio
            raise
        _download_mod.avisar_de_codigo_sem_decisao(list(coletas.values()))
        return paginas

    def cjsg_parse(self, raw_pages: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjsg_download`.

        Args:
            raw_pages: Lista de :meth:`cjsg_download`, ou a pasta de ``retomada``.

        Returns:
            Uma linha por processo, como em :meth:`cjsg`.
        """
        return _parse_mod.sem_processos_repetidos(
            _pagination.tabela_da_retomada(raw_pages, _cjsg_parse, tribunal="TJRJ", metodo="cjsg")
        )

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
        """Busca acórdãos e decisões monocráticas da 2ª instância e das turmas recursais no TJRJ.

        O portal busca uma origem por vez: a pesquisa faz uma busca na 2ª
        instância e outra na Turma Recursal, e a tabela traz primeiro as linhas
        de uma, e depois as da outra. ``turmas_recursais=False`` economiza a
        segunda. O órgão ou o magistrado que só uma delas tem dá zero na outra.

        Sem ``competencia``, faz uma busca para cada uma (a cível, a criminal
        e, na Turma Recursal, a fazendária), e sem ano, em todos os anos. O
        portal só entrega as 1.999 primeiras páginas de uma busca, 10
        processos em cada: a que passa disso, sem ``paginas``, é dividida por
        ano, com um ``UserWarning`` que diz o tamanho da coleta, e o ano que
        sozinho passa disso vem até a página 1.999, com outro aviso. Um termo
        amplo em todos os anos leva horas ou dias: restrinja os anos ou use
        ``retomada``.

        Args:
            pesquisa: Termo de busca livre; obrigatório. Palavras soltas trazem
                as decisões com todas elas; aspas buscam a frase exata.
            paginas: Páginas 1-based de cada busca (instância e competência),
                das decisões mais recentes às mais antigas; ``None`` baixa
                todas. A última que o portal entrega é a 1.999. Elas andam
                pelas decisões encontradas, e não pelos processos: um
                processo pode estar em mais de uma (na tabela, sai uma vez), e a busca pode ter mais
                páginas que o total dividido por 10.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJRJ) de :class:`InputCJSGTJRJ`.

        Raises:
            TypeError: Filtro desconhecido, inclusive ``data_julgamento_*`` e
                ``data_publicacao_*``.
            ValidationError: Filtro inválido, vírgula em
                ``magistrado_codigo`` ou ``orgao_codigo``, ``ano_inicio`` depois de
                ``ano_fim`` (o portal devolveria zero documentos), ou
                ``pesquisa`` vazia, que o formulário não deixa buscar.
            ValueError: ``ano_inicio``, ``ano_fim`` ou ``competencia`` que o
                formulário da origem não oferece (como ``ano_inicio=2020``
                com ``origem="2"``), que o portal responderia com HTTP 500; ou nome
                de magistrado ou de órgão fora do formulário, com os mais parecidos
                (o órgão é procurado nas competências e nas instâncias da busca).
                Sai antes da busca.
            PaginaInesperadaError: Formulário sem ``__VIEWSTATE``, página sem
                ``DocumentosConsulta`` ou ``ResultConsulta``, primeira sem
                ``TotalDocs``, ou página dentro do total vazia, incompleta ou
                repetida.

        Returns:
            Uma linha por processo, com a primeira decisão dele;
                ``instancia`` diz de quem é (``"segundo_grau"`` ou
                ``"turma_recursal"``), ``tipo_decisao``, o que é (``"acordao"`` ou
                ``"monocratica"``, tirada de ``tipo_documento``), ``competencia``, a busca que a trouxe
                (``"Cível"``, ``"Criminal"`` ou ``"Fazendária"``; ``None`` no
                Conselho da Magistratura),
                ``cod_documento``, a chave da decisão no portal, e
                ``numero_antigo``, o número anterior ao CNJ. ``ementa`` não é o
                texto inteiro, que :meth:`baixar_acordaos` baixa em PDF pela
                coluna ``arq_ged``. Ela vem vazia em segredo de justiça
                (``segredo_justica``), em que o portal não oferece o
                documento, e nas decisões de que ele não tem o arquivo, como
                as dos Tribunais de Alçada. ``decisoes`` lista as decisões do
                mesmo processo, a da linha primeiro e depois, por exemplo, os
                embargos e o agravo interno; cada uma é um dicionário com
                ``cod_documento``, ``tipo_documento``,
                ``data_julgamento``, ``data_publicacao``, ``ementa`` e
                ``arq_ged``. A que casou com a busca pode ser outra que não a
                da linha: por isso a busca de 2024 pode trazer um acórdão de
                2022, e a busca só de acórdãos, uma linha com
                ``tipo_documento`` de monocrática.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrj = jus.scraper("tjrj")
            >>> df = tjrj.cjsg("dano moral", ano_inicio=2024, ano_fim=2024,
            ...                paginas=range(1, 3))

            Uma linha por decisão, que o :meth:`baixar_acordaos` também aceita.
            Ficam de fora as linhas sem ``decisoes``, como as gravadas numa
            pasta de ``retomada`` antes de a coluna existir:

            >>> import pandas as pd
            >>> todas = pd.json_normalize(df.to_dict("records"), "decisoes", "processo")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    def baixar_acordao(self, arq_ged: str, diretorio: str | Path | None = None) -> str:
        """Baixa o PDF do inteiro teor de uma decisão da busca, acórdão ou monocrática.

        É o documento do link "Íntegra" da página de resultados, num pedido
        só, sem login e sem captcha. Na Turma Recursal (``origem="4"``), é o
        voto; a súmula do julgamento, de uma página, é outro documento, que
        só aparece na lista ``Decisoes`` do :meth:`cjsg_download`. Os PDFs
        antigos podem ser imagem digitalizada, sem texto: os três de 2003
        conferidos em 24/12/2026 eram. O PDF que já está no destino volta sem
        pedido.

        Args:
            arq_ged: Coluna ``arq_ged`` do :meth:`cjsg`, ou o de uma das ``decisoes``.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                PDF vai para ``<diretorio>/acordaos/<arq_ged>.pdf``.

        Raises:
            ArqGedInvalidoError: ``arq_ged`` fora da forma do portal (48
                dígitos hexadecimais), como a célula vazia do segredo de
                justiça; antes do pedido. Subclasse de ``ValueError``.
            InteiroTeorIndisponivelError: O portal respondeu sem PDF; nada é
                gravado. ``DocumentoInexistenteError``, a subclasse, quando
                ele diz que não conhece a chave.

        Returns:
            Caminho do PDF gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrj = jus.scraper("tjrj")
            >>> df = tjrj.cjsg("dano moral", ano_inicio=2024, ano_fim=2024, paginas=1)
            >>> caminho = tjrj.baixar_acordao(df["arq_ged"].iloc[0])
        """
        chave = _acordao.arq_ged_da_linha(arq_ged)
        destino = Path(diretorio if diretorio is not None else self.download_path) / "acordaos" / f"{chave}.pdf"

        def pedir() -> bytes:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resposta = self._request_with_retry(
                    "GET", _acordao.INTEIRO_TEOR_URL, params={"UZIP": "1", "GEDID": chave}, perfil="acordao"
                )
            return _acordao.conteudo_do_pdf(resposta, chave)

        return _core_download.baixar_arquivo(destino, pedir)

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o PDF do inteiro teor de cada linha da busca; ver :meth:`baixar_acordao`.

        Um pedido por linha, a ``sleep_time`` ou mais do anterior. A falha de
        uma linha não interrompe o lote. A pasta de ``retomada`` do
        :meth:`cjsg` começada antes de a coluna ``arq_ged`` existir não a traz
        nas páginas já gravadas: refaça a busca numa pasta nova.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com a coluna ``arq_ged``.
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
                ``motivo_falha``: ``entrada_invalida`` (sem pedido; é o caso do
                ``arq_ged`` vazio do segredo de justiça), ``nao_encontrado``, ``nao_pdf`` ou um
                motivo de rede de :data:`~juscraper.core.failures.MOTIVOS_FALHA`,
                num ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrj = jus.scraper("tjrj")
            >>> df = tjrj.cjsg("dano moral", ano_inicio=2024, ano_fim=2024, paginas=1)
            >>> df = tjrj.baixar_acordaos(df, diretorio="tjrj")
        """
        inp = _schemas.InputBaixarAcordaosTJRJ(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_do_cjsg(self.baixar_acordao, inp, _LOTE_ACORDAOS, Chamada("TJRJ", "TJRJScraper.baixar_acordaos"))
