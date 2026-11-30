"""Main scraper for Tribunal de Justiça de São Paulo (TJSP)."""
from __future__ import annotations

import logging
import shutil
from collections.abc import Iterable
from pathlib import Path
from typing import Any, ClassVar, Literal, overload

import numpy as np
import pandas as pd
from pydantic import BaseModel

from ...utils.params import SEARCH_ALIASES, normalize_pesquisa
from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.cjpg import EsajCjpgScraper
from ._falhas import avisar_falhas_de_processo
from .cpopg_download import cpopg_download_html, validar_download_pecas
from .cpopg_parse import cpopg_parse_manager, links_da_busca, tabelas_vazias
from .cposg_download import cposg_download_html
from .cposg_parse import cposg_parse_manager
from .exceptions import QueryTooLongError, validate_pesquisa_length
from .forms import build_tjsp_cjsg_body
from .schemas import InputCJSGTJSP

logger = logging.getLogger("juscraper.tjsp")


def _resolve_cjsg_pesquisa(pesquisa: str | None, kwargs: dict) -> str:
    """Resolve ``pesquisa`` contra ``query``/``termo`` e popa os aliases de ``kwargs``.

    O ``cjsg`` do TJSP tem ``pesquisa=""`` como default (busca aberta,
    issue #229). Passado direto a :func:`normalize_pesquisa`, esse ``""``
    conta como valor informado, e ``cjsg(query="x")`` cairia no erro de
    conflito entre ``pesquisa`` e ``query``. Com alias presente, ``""`` vale
    como ausente, a mesma regra que :func:`run_auto_chunk` aplica no
    caminho multi-janela. ``pesquisa`` nao vazia junto de alias continua
    sendo conflito.

    Os aliases saem de ``kwargs`` aqui porque :func:`normalize_pesquisa`
    so popa da propria copia; os aliases de data ficam para a base, que
    emite o ``DeprecationWarning`` deles.
    """
    if any(alias in kwargs for alias in SEARCH_ALIASES):
        pesquisa = pesquisa or None
    resolvida = normalize_pesquisa(pesquisa, **kwargs)
    for alias in SEARCH_ALIASES:
        kwargs.pop(alias, None)
    return resolvida


def _mover_documentos(movimentacoes: pd.DataFrame, origem: str, destino: str) -> pd.DataFrame:
    """Leva os PDFs de ``download_pecas`` da pasta de download, que ``cpopg`` apaga, para ``destino``.

    Mantém o caminho relativo (``cpopg/<cnj>/documentos/<cdDocumento>.pdf``),
    o mesmo de ``cpopg_download(..., diretorio=destino)``. Um documento ligado
    a duas movimentações aparece em duas linhas e se move uma vez.
    """
    novos: dict[str, str] = {}
    for caminho in movimentacoes["caminho_documento"].dropna().unique():
        novo = Path(destino) / Path(caminho).relative_to(origem)
        novo.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(caminho, novo)
        novos[caminho] = str(novo)
    # ``dict.get`` e não ``Series.map``: a linha sem PDF continua ``None``, e não ``NaN``.
    # Os stubs do pandas não aceitam ``None`` numa lista de valores de coluna.
    return movimentacoes.assign(
        caminho_documento=[novos.get(c) for c in movimentacoes["caminho_documento"]]  # type: ignore[misc]
    )


def _lista_de_cnjs(id_cnj: str | Iterable) -> list:
    """Um CNJ ou vários, como lista: o composto lê os CNJs no download e no parse, e um gerador se esgotaria."""
    return [id_cnj] if isinstance(id_cnj, str) else list(id_cnj)


# Cada capacidade do eSAJ (cjpg, sentença, as duas rotas do acórdão) é uma base da família; o
# TJSP é o único que tem as quatro, e a soma passa de ``max-parents`` sem ser hierarquia funda.
class TJSPScraper(EsajCjpgScraper, EsajAcordaoCjsgScraper, EsajAcordaoScraper):  # pylint: disable=too-many-ancestors
    """Raspador principal do TJSP, pelas páginas do eSAJ.

    O inteiro teor do acórdão sai por duas rotas: ``baixar_acordao``, pelo
    ``cd_acordao`` do cjsg, num pedido (:mod:`juscraper.courts._esaj.acordao_cjsg`),
    e ``baixar_acordao_por_processo``, pela movimentação do processo, para quem
    só tem o número e a data de julgamento (:mod:`juscraper.courts._esaj.acordao`).
    """

    BASE_URL = "https://esaj.tjsp.jus.br/"
    TRIBUNAL_NAME = "TJSP"
    CPOSG_PATH = "cposg/"
    MOVIMENTACOES_AJAX = True
    INPUT_CJSG = InputCJSGTJSP
    CJSG_CHROME_UA = True
    PARAMS_GETARQUIVO: ClassVar[dict[str, str]] = {"casChecked": "true"}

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
            raise ValueError(
                "method='api' foi removido: a API do TJSP (api.tjsp.jus.br) deixou de devolver "
                "processos, inclusive os que existem. Use method='html', o default."
            )
        if method != "html":
            raise ValueError(f"Método {method} nao suportado. O único método suportado é 'html'.")
        self.method = "html"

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
        """Pesquisa jurisprudência de segundo grau do TJSP (CJSG).

        Override raso de :meth:`EsajSearchScraper.cjsg` só para ancorar a
        docstring TJSP-especifica: o schema validador e
        :class:`InputCJSGTJSP`, que difere do schema default da família
        (sem ``data_publicacao_*``/``origem``; com ``baixar_sg``). A lógica
        de execução continua na base.

        Diferente da família eSAJ pura, ``pesquisa`` aceita string vazia
        — o usuário pode buscar só por filtros (ex.: ``classe``,
        ``assunto``, ``data_julgamento_*``) sem termo textual. Mesmo
        comportamento de :meth:`cjpg` (issue #229).

        Args:
            pesquisa: Termo livre buscado no acórdão/ementa. Default
                ``""`` (sem termo, busca aberta por filtros). Limite de
                120 caracteres (raises ``QueryTooLongError``).
            paginas: Páginas 1-based;
                ``None`` baixa todas. Default ``None``.
            **kwargs: Filtros aceitos por :class:`InputCJSGTJSP` (todos
                opcionais; ``None`` = sem filtro):

                * ``ementa`` (str | None): Termo buscado especificamente na
                  ementa.
                * ``numero_recurso`` (str | None): Número do recurso (o
                  ``processo`` das linhas do resultado), com ou sem
                  máscara. Backend: ``dados.nuProcOrigem``.
                * ``classe`` (int | str | list[int | str] | None): ID(s) interno(s)
                  da classe processual.
                * ``assunto`` (int | str | list[int | str] | None): ID(s) interno(s)
                  do assunto.
                * ``comarca`` (int | str | None): ID interno da comarca (um só).
                * ``orgao_julgador`` (int | str | list[int | str] | None): ID(s)
                  interno(s) do órgão julgador.
                * ``baixar_sg`` (bool): ``True`` (default) busca em
                  segundo grau; ``False`` busca em colegio recursal.
                * ``tipo_decisao`` (Literal["acordao", "monocratica"]):
                  Default ``"acordao"``.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): Intervalo de julgamento.
                  Aceita ``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``,
                  ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                * ``auto_chunk`` (bool): Default ``True``. Quando o
                  intervalo ``data_julgamento_*`` excede 1 ano,
                  divide internamente em janelas, baixa cada uma e
                  concatena com dedup por ``cd_acordao``.
                * ``count_only`` (bool): Default ``False``. Se ``True``,
                  faz só a chamada inicial e retorna ``int`` com o total
                  de resultados em vez de ``pd.DataFrame``. Útil pra
                  estimar wall-clock antes de coleta longa (issue #92).
                  Soma bruta cross-janela em ``auto_chunk=True``.

        Aliases deprecados:
            * ``query`` / ``termo`` -> ``pesquisa``
            * ``data_inicio`` / ``data_fim`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_julgamento_de`` / ``data_julgamento_ate`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            QueryTooLongError: Quando ``pesquisa`` excede 120 chars.

        Returns:
            Resultados parseados (colunas conforme
                :class:`OutputCJSGTJSP` — ``processo``, ``ementa``,
                ``data_julgamento``, ``cd_acordao``, ``relator``,
                ``orgao_julgador``); ``int`` com o total de resultados quando
                ``count_only=True``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.cjsg("dano moral", paginas=range(1, 3),
            ...                tipo_decisao="acordao",
            ...                data_julgamento_inicio="01/01/2024")
            >>> # Estimativa pre-scraping (issue #92):
            >>> n = tjsp.cjsg("dano moral", count_only=True)

        See Also:
            :class:`~juscraper.courts.tjsp.schemas.InputCJSGTJSP` —
            schema pydantic e a fonte da verdade dos filtros aceitos.
            :meth:`EsajSearchScraper.cjsg` — descrição detalhada do
            auto-chunking (issue #130) para janelas
            ``data_julgamento_*`` > 1 ano.
        """
        # Com ``**kwargs``, o mypy não escolhe a sobrecarga e o retorno viraria ``Any``.
        resultado: pd.DataFrame | int = super().cjsg(pesquisa=pesquisa, paginas=paginas, **kwargs)
        return resultado

    def _cjsg_count_only(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None,
        **kwargs: Any,
    ) -> int:
        """Override TJSP — valida limite de 120 chars antes do probe (#92).

        O caminho normal de cjsg em TJSP passa por :meth:`cjsg_download`
        (override), que roda :func:`validate_pesquisa_length` antes de
        delegar para a base. Com ``count_only=True``, o ramo na base desvia
        direto para :meth:`_cjsg_count_only` e pula esse check — entao
        replicamos a validacao aqui antes de delegar para
        :meth:`EsajSearchScraper._cjsg_count_only`. Resolve ``query``/``termo``
        com :func:`_resolve_cjsg_pesquisa`, como :meth:`cjsg_download`, para
        validar o termo que de fato vai ao backend.
        """
        pesquisa = _resolve_cjsg_pesquisa(pesquisa, kwargs)
        validate_pesquisa_length(pesquisa, endpoint="CJSG")
        return super()._cjsg_count_only(
            pesquisa=pesquisa, paginas=paginas, **kwargs,
        )

    def cjsg_download(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | None = None,
        **kwargs: Any,
    ) -> str:
        """Baixa as páginas HTML brutas do CJSG TJSP (sem parsear).

        Roda :func:`validate_pesquisa_length` antes do pydantic para que
        ``QueryTooLongError`` propague limpo (em vez de virar ``ValidationError``).
        Aceita os mesmos parâmetros e aliases deprecados de :meth:`cjsg`; veja lá a
        lista completa.

        Args:
            pesquisa: Termo livre. Default ``""`` (sem termo).
                Limite de 120 chars.
            paginas: Páginas 1-based;
                ``None`` baixa todas. Default ``None``.
            diretorio: Sobrescreve :attr:`download_path`
                para esta única chamada. Default ``None``.
            **kwargs: Mesmos filtros aceitos por :meth:`cjsg` (validados
                por :class:`InputCJSGTJSP`).

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            QueryTooLongError: Quando ``pesquisa`` excede 120 chars.

        Returns:
            Caminho do diretório onde os HTMLs foram salvos.
        """
        pesquisa = _resolve_cjsg_pesquisa(pesquisa, kwargs)
        validate_pesquisa_length(pesquisa, endpoint="CJSG")
        return super().cjsg_download(
            pesquisa=pesquisa, paginas=paginas, diretorio=diretorio, **kwargs,
        )

    def _validate_pesquisa(self, pesquisa: str | None, *, endpoint: Literal["cjsg", "cjpg"]) -> None:
        """Aplica o limite de 120 chars antes de o auto-chunk dividir a busca em janelas."""
        validate_pesquisa_length(pesquisa, endpoint=endpoint.upper())

    def _build_cjsg_body(self, inp: BaseModel) -> dict:
        data = inp.model_dump()
        body: dict = build_tjsp_cjsg_body(
            pesquisa=data["pesquisa"],
            ementa=data.get("ementa"),
            numero_recurso=data.get("numero_recurso"),
            classe=data.get("classe"),
            assunto=data.get("assunto"),
            comarca=data.get("comarca"),
            orgao_julgador=data.get("orgao_julgador"),
            data_julgamento_inicio=data.get("data_julgamento_inicio"),
            data_julgamento_fim=data.get("data_julgamento_fim"),
            baixar_sg=data.get("baixar_sg", True),
            tipo_decisao=data.get("tipo_decisao", "acordao"),
        )
        return body

    # --- cpopg ----------------------------------------------------------
    # Kept as-is — unique to TJSP, not eSAJ-search-shaped.

    def cpopg(
        self,
        id_cnj: str | Iterable[str],
        method: Literal["html"] = "html",
        *,
        baixar_movimentacoes: bool = True,
        download_pecas: bool = False,
        diretorio: str | None = None,
    ) -> dict[str, pd.DataFrame]:
        """Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraidas.

        Args:
            id_cnj: Número CNJ ou lista de números CNJ.
            method: Só ``"html"`` (páginas do eSAJ), o default. O
                ``"api"`` foi removido e levanta ``ValueError``.
            baixar_movimentacoes: Com ``False``, não baixa as
                movimentações, e a tabela delas sai vazia (a página no formato
                antigo já traz a lista e sai completa). Cada processo custa uma
                requisição a mais por cinco movimentações, mais uma; desligar
                poupa essas requisições. Default ``True``.
            download_pecas: Com ``True``, baixa também o PDF de cada
                documento público das movimentações, sem login: dois pedidos
                por documento, feitos na sessão que acabou de listar as
                movimentações, porque o eSAJ só libera documento já listado.
                Documento com senha do processo fica de fora. Só com
                ``baixar_movimentacoes=True``. Default ``False``.
            diretorio: Onde ficam os PDFs de ``download_pecas``,
                que o exige: ``cpopg`` apaga a pasta de download ao terminar.
                Os PDFs vão para
                ``<diretorio>/cpopg/<cnj>/documentos/<cdDocumento>.pdf``. Não
                pode ficar dentro de :attr:`download_path`. Default ``None``.

        Raises:
            ValueError: Quando ``method`` não é suportado, quando há
                arquivos baixados, nenhum pode ser lido e nenhum outro
                processo do lote falhou no download (nesse caso o diretório
                de download não é apagado), ou quando
                ``download_pecas`` e ``diretorio`` não combinam com os demais
                argumentos.

        Returns:
            Tabelas ``basicos``, ``partes``, ``movimentacoes`` e
                ``peticoes_diversas``. ``basicos`` traz a ``situacao`` do
                cabeçalho ("Extinto", "Suspenso" etc.) e ``movimentacoes`` traz
                a lista completa, que o download busca página a página. Em
                ``movimentacoes``, ``cd_documento`` e ``documento_publico``
                dizem se a linha tem documento e se ele abre sem senha;
                ``caminho_documento`` traz o PDF baixado, ou ``None`` sem
                ``download_pecas``, para documento com senha e para o que falhou
                (as falhas saem num ``UserWarning``).

                Todo CNJ pedido, e só ele, aparece em ``basicos``: o que um
                ``cpopg_download`` anterior deixou em :attr:`download_path`
                fica de fora. A coluna ``motivo_falha``
                e ``None`` no processo lido; o CNJ que não foi baixado ganha uma
                linha só com ``id_processo`` e o motivo (``nao_encontrado`` quando
                a consulta diz não ter o número, ``entrada_invalida``,
                ``http_<status>``, ``conexao``, ``timeout``, ``limite_de_requisicoes``, ``erro_de_gravacao`` ou
                ``resposta_inesperada``), e o arquivo baixado que não pode ser
                lido sai ``resposta_inesperada``. As falhas de download e as de
                leitura saem juntas num único ``UserWarning``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> tabelas = tjsp.cpopg("0000000-00.0000.0.00.0000")
            >>> partes = tabelas["partes"]
        """
        self.set_method(method)
        validar_download_pecas(baixar_movimentacoes=baixar_movimentacoes, download_pecas=download_pecas)
        if download_pecas != (diretorio is not None):
            raise ValueError(
                "download_pecas=True exige diretorio, e diretorio so vale com download_pecas=True: "
                "cpopg apaga a pasta de download ao terminar."
            )
        if diretorio is not None and Path(diretorio).resolve().is_relative_to(Path(self.download_path).resolve()):
            raise ValueError(f"diretorio {diretorio!r} fica dentro de download_path, que cpopg apaga ao terminar.")
        ids = _lista_de_cnjs(id_cnj)
        # Sem o aviso do download: o parse lê as falhas que ele gravou na
        # pasta e avisa uma vez só, junto com as de leitura.
        self._baixar_cpopg(
            ids, self.download_path, baixar_movimentacoes=baixar_movimentacoes, download_pecas=download_pecas,
        )
        # Lote vazio: nada foi pedido, e o parse da pasta vazia levantaria.
        result = (
            cpopg_parse_manager(self.download_path, metodo="TJSPScraper.cpopg", pedidos=ids)
            if ids else tabelas_vazias()
        )
        if diretorio is not None:
            result["movimentacoes"] = _mover_documentos(result["movimentacoes"], self.download_path, diretorio)
        # O lote vazio não cria a pasta de download.
        if Path(self.download_path).exists():
            shutil.rmtree(self.download_path)
        return result

    def cpopg_download(
        self,
        id_cnj: str | Iterable[str],
        method: Literal["html"] = "html",
        diretorio: str | None = None,
        *,
        baixar_movimentacoes: bool = True,
        download_pecas: bool = False,
    ) -> dict[str, str]:
        """Baixa as páginas HTML do CPOPG.

        Args:
            id_cnj: Número CNJ ou lista de números CNJ.
            method: Só ``"html"``, o default. Ver :meth:`cpopg`.
            diretorio: Sobrescreve :attr:`download_path` para esta chamada.
                Default ``None``.
            baixar_movimentacoes: Com ``False``, não baixa as movimentações.
                Ver :meth:`cpopg`. Um download com ``True`` no mesmo diretório
                baixa de novo o processo salvo sem elas.
                Default ``True``.
            download_pecas: Com ``True``, grava também o PDF de cada documento
                público das movimentações em
                ``<diretorio>/cpopg/<cnj>/documentos/<cdDocumento>.pdf``. Ver
                :meth:`cpopg`. Um download com ``True`` no mesmo diretório
                baixa de novo o processo salvo com documento público sem PDF,
                e pede só os PDFs que faltam. Default ``False``.

        Returns:
            ``{CNJ formatado: motivo_falha}`` dos processos que ficaram sem arquivo;
                vazio quando todos foram baixados. Os motivos são os de
                :meth:`cpopg`, e as falhas também saem num ``UserWarning``. Elas
                ficam gravadas na pasta do download, e :meth:`cpopg_parse` as
                devolve em ``basicos``, como o :meth:`cpopg`.
        """
        self.set_method(method)
        validar_download_pecas(baixar_movimentacoes=baixar_movimentacoes, download_pecas=download_pecas)
        falhas = self._baixar_cpopg(
            _lista_de_cnjs(id_cnj), diretorio or self.download_path,
            baixar_movimentacoes=baixar_movimentacoes, download_pecas=download_pecas,
        )
        avisar_falhas_de_processo(
            falhas, [], "TJSPScraper.cpopg_download",
            "Esses processos ficam sem arquivo; cpopg_parse os devolve na tabela basicos",
        )
        return falhas

    def _baixar_cpopg(
        self, ids: list, pasta: str, *, baixar_movimentacoes: bool, download_pecas: bool,
    ) -> dict[str, str]:
        """Download do cpopg sem o aviso, que fica com quem chama: ``cpopg_download`` ou o parse do ``cpopg``."""
        return cpopg_download_html(
            id_cnj_list=ids,
            session=self.session,
            u_base=self.u_base,
            download_path=pasta,
            sleep_time=self.sleep_time,
            get_links_callback=links_da_busca,
            baixar_movimentacoes=baixar_movimentacoes,
            download_pecas=download_pecas,
        )

    def cpopg_parse(self, path: str) -> dict[str, pd.DataFrame]:
        """Le os arquivos baixados do CPOPG e devolve um dict de DataFrames.

        ``basicos`` traz a coluna ``motivo_falha``, como no :meth:`cpopg`:
        o arquivo que não pode ser lido e o processo que
        :meth:`cpopg_download` não baixou nessa pasta saem numa linha com o
        motivo, e as falhas, num ``UserWarning``.

        Args:
            path: Arquivo HTML ou diretório com os arquivos baixados por
                :meth:`cpopg_download`.

        Returns:
            Um DataFrame por tabela, nas chaves ``basicos``, ``partes``,
                ``movimentacoes`` e ``peticoes_diversas``.

        Raises:
            ValueError: Quando ``path`` é um diretório sem falha de download
                registrada e nenhum arquivo dele pode ser lido, ou quando
                ``path`` é um arquivo com extensão diferente de ``.html``. Ver
                :func:`cpopg_parse_manager`.
        """
        return cpopg_parse_manager(path)

    # --- cposg ----------------------------------------------------------

    def cposg(self, id_cnj: str | Iterable[str], method: Literal["html"] = "html") -> pd.DataFrame:
        """Consulta processos de segundo grau pelo número CNJ.

        Todo CNJ pedido, e só ele, aparece no DataFrame: o que um
        ``cposg_download`` anterior deixou em :attr:`download_path` fica de
        fora. A coluna ``motivo_falha`` é
        ``None`` no processo lido; o CNJ que não foi baixado ganha uma linha
        só com ``processo`` e o motivo (``nao_encontrado`` quando a consulta
        de 2º grau não mostra o número, ``entrada_invalida``,
        ``http_<status>``, ``conexao``, ``timeout``, ``limite_de_requisicoes``, ``erro_de_gravacao`` ou
        ``resposta_inesperada``), e o arquivo baixado que não pode ser lido
        sai ``resposta_inesperada``. As falhas de download e as de leitura
        saem juntas num único ``UserWarning``.

        Args:
            id_cnj: Número CNJ ou lista de números CNJ.
            method: Só ``"html"``, o default; o ``"api"`` foi removido.

        Returns:
            Uma linha por processo pedido, com ``processo``, os dados do
                processo e ``motivo_falha``.

        Raises:
            ValueError: Quando ``method`` é diferente de ``"html"``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.cposg("0000000-00.0000.0.00.0000")
        """
        self.set_method(method)
        path = self.download_path
        ids = _lista_de_cnjs(id_cnj)
        # Como no cpopg: o parse lê as falhas do download e avisa uma vez só.
        self._baixar_cposg(ids, path)
        result = cposg_parse_manager(path, metodo="TJSPScraper.cposg", pedidos=ids)
        if Path(path).exists():
            shutil.rmtree(path)
        else:
            logger.warning("[TJSP] Aviso: diretório %s não existe e não pôde ser removido.", path)
        return result

    def cposg_download(
        self,
        id_cnj: str | Iterable[str],
        method: Literal["html"] = "html",
        diretorio: str | None = None,
    ) -> dict[str, str]:
        """Baixa as páginas HTML do CPOSG.

        Args:
            id_cnj: Número CNJ ou lista de números CNJ.
            method: Só ``"html"``, o default. Ver :meth:`cposg`.
            diretorio: Sobrescreve :attr:`download_path` para esta chamada.
                Default ``None``.

        Returns:
            ``{CNJ formatado: motivo_falha}`` dos processos que ficaram sem
                arquivo; vazio quando todos foram baixados. Os motivos são os de
                :meth:`cposg`, e as falhas também saem num ``UserWarning``. Elas
                ficam gravadas na pasta do download, e :meth:`cposg_parse` as
                devolve no DataFrame, como o :meth:`cposg`.
        """
        self.set_method(method)
        falhas = self._baixar_cposg(_lista_de_cnjs(id_cnj), diretorio or self.download_path)
        avisar_falhas_de_processo(
            falhas, [], "TJSPScraper.cposg_download",
            "Esses processos ficam sem arquivo; cposg_parse os devolve no DataFrame",
        )
        return falhas

    def _baixar_cposg(self, ids: list, pasta: str) -> dict[str, str]:
        """Download do cposg sem o aviso, que fica com quem chama: ``cposg_download`` ou o parse do ``cposg``."""
        return cposg_download_html(
            id_cnj_list=ids,
            session=self.session,
            u_base=self.u_base,
            download_path=pasta,
            sleep_time=self.sleep_time,
        )

    def cposg_parse(self, path: str) -> pd.DataFrame:
        """Lê os arquivos HTML baixados por :meth:`cposg_download`.

        Com a coluna ``motivo_falha``, como no :meth:`cposg`: o arquivo que não
        pode ser lido e o processo que :meth:`cposg_download` não baixou nessa
        pasta saem numa linha com o motivo, e as falhas, num ``UserWarning``.

        Args:
            path: Pasta do download (ou a subpasta ``cposg`` dela).

        Returns:
            Uma linha por processo, com ``processo``, os dados do processo e
                ``motivo_falha``.
        """
        return cposg_parse_manager(path)


__all__ = ["QueryTooLongError", "TJSPScraper"]
