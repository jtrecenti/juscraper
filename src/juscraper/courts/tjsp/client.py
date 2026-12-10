"""Main scraper for Tribunal de Justiça de São Paulo (TJSP)."""
from __future__ import annotations

import errno
import functools
import shutil
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, ClassVar, Literal, cast, overload

import numpy as np
import pandas as pd

from ...core.download import gravar_arquivo, pdf_ja_baixado
from ...utils.pagination.retomada import (
    MANIFESTO,
    Retomada,
    baixar_com_retomada,
    tabela_da_retomada,
    tabelas_da_retomada,
)
from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.cjpg import EsajCjpgScraper
from .._esaj.download import pasta_da_chamada
from .._esaj.retomada import ler_pasta_do_esaj
from .._esaj.schemas import InputCJSGEsajBase
from ._falhas import TabelaDoProcesso, avisar_falhas_da_pasta, avisar_falhas_de_processo, motivos_da_pasta
from .cpopg_download import caminho_do_documento, cpopg_download_html
from .cpopg_parse import cpopg_parse_manager, ordenar_basicos, tabelas_do_processo, tabelas_vazias
from .cposg_download import cposg_download_html
from .cposg_parse import cposg_parse_manager, linhas_do_processo, tabela_vazia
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


def _mover_documentos(movimentacoes: pd.DataFrame, origem: str, destino: str | Path) -> pd.DataFrame:
    """Leva os PDFs de ``download_pecas`` da pasta da chamada, que ``cpopg`` apaga, para ``destino``.

    Mantém o caminho relativo (``cpopg/<cnj>/documentos/<cdDocumento>.pdf``),
    o mesmo de ``cpopg_download(..., diretorio=destino)``. Um documento ligado
    a duas movimentações aparece em duas linhas e se move uma vez. No mesmo
    disco, renomeia; entre discos, copia por
    :func:`~juscraper.core.download.gravar_arquivo` e apaga a origem: o
    ``shutil.move`` copiava direto no destino, e a interrupção deixava lá o
    PDF cortado, que a chamada seguinte tomava por baixado.
    """
    novos: dict[str, str] = {}
    for caminho in movimentacoes["caminho_documento"].dropna().unique():
        pdf = Path(caminho)
        novo = Path(destino) / pdf.relative_to(origem)
        novo.parent.mkdir(parents=True, exist_ok=True)
        try:
            pdf.replace(novo)
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            gravar_arquivo(pdf.read_bytes(), novo)
            pdf.unlink()
        novos[caminho] = str(novo)
    # ``dict.get`` e não ``Series.map``: a linha sem PDF continua ``None``, e não ``NaN``.
    # Os stubs do pandas não aceitam ``None`` numa lista de valores de coluna.
    return movimentacoes.assign(
        caminho_documento=[novos.get(c) for c in movimentacoes["caminho_documento"]]  # type: ignore[misc]
    )


def _apontar_documentos(movimentacoes: pd.DataFrame, origem: str, destino: str | Path) -> pd.DataFrame:
    """Põe em ``caminho_documento`` o PDF que a retomada gravou direto em ``destino``.

    Com ``retomada``, o HTML de cada processo fica na pasta temporária
    ``origem``, e os PDFs, em ``<destino>/cpopg/<cnj>/documentos``
    (:class:`~.cpopg_download._PecasPublicas`): o parse, que procura o PDF
    junto do HTML, não os acha. O documento público cujo PDF está no destino
    ganha o caminho dele; o que falhou continua ``None``.
    """
    caminhos = [
        _pdf_no_destino(arquivo, documento, origem, destino)
        if isinstance(documento, str) and pd.notna(publico) and publico
        else None
        for arquivo, documento, publico in zip(
            movimentacoes["file_path"],
            movimentacoes["cd_documento"],
            movimentacoes["documento_publico"],
            strict=True,
        )
    ]
    # Os stubs do pandas não aceitam ``None`` numa lista de valores de coluna.
    return movimentacoes.assign(caminho_documento=caminhos)  # type: ignore[arg-type]


def _pdf_no_destino(arquivo: str, documento: str, origem: str, destino: str | Path) -> str | None:
    """O PDF do ``documento`` em ``destino``, pelo caminho do HTML ``arquivo`` relativo a ``origem``, ou ``None``."""
    pdf = caminho_do_documento(Path(destino) / Path(arquivo).parent.relative_to(origem), documento)
    return str(pdf) if pdf_ja_baixado(pdf) else None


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
    INPUT_CJPG = InputCJPGTJSP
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
            raise ValueError(METHOD_API_REMOVIDO)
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
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam; com ``auto_chunk``, cada janela vai para
                  a sua parte da pasta, e a janela completa não é pedida de
                  novo. Detalhes em ``docs/api-conventions.qmd``,
                  "Resumable collection".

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

    def cjsg_download(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """Baixa as páginas HTML brutas do CJSG TJSP (sem parsear).

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a lista completa.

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
            Caminho do diretório onde os HTMLs foram salvos; com ``retomada``,
                a pasta dela, que :meth:`cjsg_parse` lê.
        """
        return super().cjsg_download(
            pesquisa=pesquisa, paginas=paginas, diretorio=diretorio, **kwargs,
        )

    def _build_cjsg_body(self, inp: InputCJSGEsajBase) -> dict:
        return build_tjsp_cjsg_body(cast(InputCJSGTJSP, inp))

    # --- cpopg ----------------------------------------------------------
    # Kept as-is — unique to TJSP, not eSAJ-search-shaped.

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
        """Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraidas.

        Args:
            id_cnj: Número CNJ ou coleção deles (lista, tupla, a coluna de um
                DataFrame). O número inválido não derruba o lote: vira a linha
                ``entrada_invalida`` de ``basicos``.
            method: Só ``"html"`` (páginas do eSAJ), o default. O
                ``"api"`` foi removido e levanta ``pydantic.ValidationError``.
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
                que o exige: ``cpopg`` apaga ao terminar a pasta em que baixou.
                Os PDFs vão para
                ``<diretorio>/cpopg/<cnj>/documentos/<cdDocumento>.pdf``.
                Default ``None``.
            retomada: Pasta da coleta retomável. Cada processo vai para ela, com as quatro tabelas,
                assim que consultado, e repetir a chamada com os mesmos
                argumentos e a mesma pasta consulta só os que faltam ou que
                falharam por motivo passageiro (``nao_encontrado`` e
                ``entrada_invalida`` ficam). Ver ``docs/api-conventions.qmd`` >
                "Resumable collection". Default ``None``.

        Raises:
            pydantic.ValidationError: Quando ``method`` não é ``"html"``, ou
                quando ``download_pecas`` e ``diretorio`` não combinam com os
                demais argumentos (:class:`~juscraper.courts.tjsp.schemas.InputCPOPGTJSP`),
                antes de qualquer pedido.
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            ValueError: Quando há arquivos baixados, nenhum pode ser lido e
                nenhum outro processo do lote falhou no download (nesse caso a
                pasta da chamada não é apagada, e o erro traz o caminho dela).
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra execução,
                antes de qualquer pedido. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando a coleta para com
                processo gravado; ``.resultado`` traz a tabela ``basicos`` da
                pasta (as quatro saem de :meth:`cpopg_parse` com a pasta).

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

                Todo CNJ pedido, e só ele, aparece em ``basicos``. O ``cpopg``
                baixa numa pasta nova, ``<download_path>/cpopg_composto/<data>_<sufixo>``,
                e ao terminar apaga só ela: o que um ``cpopg_download``
                anterior ou o usuário deixou em :attr:`download_path` não é
                lido nem apagado. A coluna ``motivo_falha``
                e ``None`` no processo lido; o CNJ que não foi baixado ganha uma
                linha só com ``id_processo`` e o motivo (``nao_encontrado`` quando
                a consulta diz não ter o número, ``entrada_invalida``,
                ``http_<status>``, ``conexao``, ``timeout``, ``limite_de_requisicoes``, ``erro_de_gravacao`` ou
                ``resposta_inesperada``), e o arquivo baixado que não pode ser
                lido sai ``resposta_inesperada``. As falhas de download e as de
                leitura saem juntas num único ``UserWarning``. Com
                ``retomada``, as tabelas são as da pasta, com as linhas na
                ordem de ``id_cnj``, e os PDFs de ``download_pecas`` vão direto
                para ``diretorio``.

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
        ids = inp.id_cnj
        # Lote vazio: nada foi pedido, e o parse da pasta vazia levantaria.
        if not ids:
            return tabelas_vazias()
        if inp.retomada is not None:
            tabelas = self.cpopg_parse(self._cpopg_na_retomada(inp, self.download_path, inp.diretorio))
            avisar_falhas_da_pasta(
                tabelas["basicos"], "id_processo", "TJSPScraper.cpopg", "Eles saem na tabela basicos",
            )
            return tabelas

        # A leitura e a mudança dos PDFs para ``diretorio`` ficam dentro do
        # ``with``: o erro ou a interrupção mantém a pasta, com os PDFs ainda
        # não movidos, e o caminho dela vai numa nota.
        with pasta_da_chamada(self.download_path, "cpopg_composto") as pasta:
            # Sem o aviso do download: o parse lê as falhas que ele gravou na
            # pasta e avisa uma vez só, junto com as de leitura.
            self._baixar_cpopg(
                ids, str(pasta), baixar_movimentacoes=inp.baixar_movimentacoes, download_pecas=inp.download_pecas,
            )
            result = cpopg_parse_manager(str(pasta), metodo="TJSPScraper.cpopg", pedidos=ids)
            if inp.diretorio is not None:
                result["movimentacoes"] = _mover_documentos(result["movimentacoes"], str(pasta), inp.diretorio)
        shutil.rmtree(pasta)
        return result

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
            retomada: Pasta da coleta retomável. Cada processo vai para ela
                com as tabelas do :meth:`cpopg`, e não em HTML, assim que
                consultado (os PDFs de ``download_pecas`` vão para
                ``diretorio``), e repetir a chamada com os mesmos
                argumentos e a mesma pasta consulta só os que faltam ou que
                falharam por motivo passageiro (``nao_encontrado`` e
                ``entrada_invalida`` ficam). Ver ``docs/api-conventions.qmd`` >
                "Resumable collection". Default ``None``.

        Returns:
            ``{CNJ formatado: motivo_falha}`` dos processos que ficaram sem arquivo;
                vazio quando todos foram baixados. Os motivos são os de
                :meth:`cpopg`, e as falhas também saem num ``UserWarning``. Elas
                ficam gravadas na pasta do download, e :meth:`cpopg_parse` as
                devolve em ``basicos``, como o :meth:`cpopg`. Com ``retomada``,
                a pasta dela, que :meth:`cpopg_parse` lê.

        Raises:
            pydantic.ValidationError: Quando ``method`` não é ``"html"``, ou
                com ``download_pecas=True`` e ``baixar_movimentacoes=False``
                (:class:`~juscraper.courts.tjsp.schemas.InputCPOPGDownloadTJSP`),
                antes de qualquer pedido.
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
        """
        inp = InputCPOPGDownloadTJSP.model_validate({
            "id_cnj": id_cnj, "method": method, "baixar_movimentacoes": baixar_movimentacoes,
            "download_pecas": download_pecas, "retomada": retomada,
        })
        self.method = inp.method
        if inp.retomada is not None:
            base = str(diretorio or self.download_path)
            pasta = self._cpopg_na_retomada(inp, base, diretorio)
            # Da tabela, e não do índice (:func:`motivos_da_pasta`): o índice traz também o motivo da
            # peça que falhou, que já sai no aviso das peças e não está em ``basicos``.
            basicos = tabela_da_retomada(
                pasta, lambda _: tabelas_vazias()["basicos"], tribunal="TJSP", metodo="cpopg",
            )
            avisar_falhas_da_pasta(
                basicos, "id_processo", "TJSPScraper.cpopg_download", "Eles saem na tabela basicos de cpopg_parse",
            )
            return pasta
        falhas = self._baixar_cpopg(
            inp.id_cnj, str(diretorio or self.download_path),
            baixar_movimentacoes=inp.baixar_movimentacoes, download_pecas=inp.download_pecas,
        )
        avisar_falhas_de_processo(
            falhas, [], "TJSPScraper.cpopg_download",
            "Esses processos ficam sem arquivo; cpopg_parse os devolve na tabela basicos",
        )
        return falhas

    def _baixar_cpopg(  # noqa: PLR0913 - o lote, a pasta, as opções do download e a pasta da retomada
        self,
        ids: list,
        pasta: str,
        *,
        baixar_movimentacoes: bool,
        download_pecas: bool,
        retomada: Retomada | None = None,
        tabela_do_processo: TabelaDoProcesso | None = None,
        pasta_pecas: str | Path | None = None,
    ) -> dict[str, str]:
        """Download do cpopg sem o aviso, que fica com quem chama: ``cpopg_download`` ou o parse do ``cpopg``."""
        return cpopg_download_html(
            id_cnj_list=ids,
            session=self.session,
            u_base=self.u_base,
            download_path=pasta,
            sleep_time=self.sleep_time,
            baixar_movimentacoes=baixar_movimentacoes,
            download_pecas=download_pecas,
            retomada=retomada,
            tabela_do_processo=tabela_do_processo,
            pasta_pecas=pasta_pecas,
            intervalo=self.intervalo_entre_pedidos,
        )

    def _na_retomada(
        self,
        inp: InputCPOPGDownloadTJSP | InputCPOSGTJSP,
        base: str,
        metodo: Literal["cpopg", "cposg"],
        baixar: Callable[[str, Retomada | None], object],
        identidade: dict[str, Any] | None = None,
    ) -> str:
        """O lote com a pasta de ``inp.retomada``, sem o aviso; devolve a pasta.

        ``baixar(raiz, retomada)`` baixa cada processo numa pasta da chamada,
        ``raiz``, dentro de ``<base>/<metodo>_composto``, de onde ele vai lido
        para a pasta da retomada e é apagado. O erro que para o lote com
        arquivos ainda em ``raiz`` (o erro inesperado do parse de um processo)
        mantém a pasta e a cita numa nota, como sem ``retomada``
        (:func:`~juscraper.courts._esaj.download.pasta_da_chamada`).
        """
        with pasta_da_chamada(base, f"{metodo}_composto") as raiz:
            pasta = str(baixar_com_retomada(
                inp, tribunal="TJSP", metodo=metodo, unidade="item", identidade=identidade,
                baixar=lambda retomada: baixar(str(raiz), retomada),
            ))
        shutil.rmtree(raiz)
        return pasta

    def _cpopg_na_retomada(self, inp: InputCPOPGDownloadTJSP, base: str, diretorio: str | Path | None) -> str:
        """O lote do cpopg com a pasta de ``inp.retomada`` (:meth:`_na_retomada`): as quatro tabelas de cada processo.

        Com ``download_pecas``, os PDFs vão direto para ``diretorio`` (ou
        ``base``), onde o já baixado não é pedido de novo, e o processo cuja
        peça falhou por motivo passageiro é pedido de novo na retomada
        (:func:`~._falhas.baixar_processos`). O ``diretorio`` passado entra na
        busca da pasta, resolvido: o ``cpopg`` e o ``cpopg_download`` com os
        mesmos argumentos usam a mesma pasta, e o ``download_path`` temporário
        de cada raspador não a prende a uma sessão.
        """
        destino = (diretorio or base) if inp.download_pecas else None
        na_busca = str(Path(diretorio).resolve()) if inp.download_pecas and diretorio is not None else None

        def baixar(raiz: str, retomada: Retomada | None) -> object:
            def tabela_do_processo(arquivos: list[Path], sem_arquivo: dict[str, str]) -> dict[str, pd.DataFrame]:
                tabelas = tabelas_do_processo(arquivos, sem_arquivo)
                if destino is not None:
                    tabelas["movimentacoes"] = _apontar_documentos(tabelas["movimentacoes"], raiz, destino)
                return tabelas

            return self._baixar_cpopg(
                inp.id_cnj, raiz, baixar_movimentacoes=inp.baixar_movimentacoes,
                download_pecas=inp.download_pecas, retomada=retomada, tabela_do_processo=tabela_do_processo,
                pasta_pecas=destino,
            )

        return self._na_retomada(inp, base, "cpopg", baixar, {"diretorio": na_busca})

    def cpopg_parse(self, path: str | Path) -> dict[str, pd.DataFrame]:
        """Le os arquivos baixados do CPOPG e devolve um dict de DataFrames.

        ``basicos`` traz a coluna ``motivo_falha``, como no :meth:`cpopg`:
        o arquivo que não pode ser lido e o processo que
        :meth:`cpopg_download` não baixou nessa pasta saem numa linha com o
        motivo, e as falhas, num ``UserWarning``. A pasta de ``retomada``
        se lê sem aviso, que sai no download.

        Args:
            path: Arquivo HTML ou diretório com os arquivos baixados por
                :meth:`cpopg_download`, ou a pasta de ``retomada``.

        Returns:
            Um DataFrame por tabela, nas chaves ``basicos``, ``partes``,
                ``movimentacoes`` e ``peticoes_diversas``.

        Raises:
            ValueError: Quando ``path`` é um diretório sem falha de download
                registrada e nenhum arquivo dele pode ser lido, ou quando
                ``path`` é um arquivo com extensão diferente de ``.html``. Ver
                :func:`cpopg_parse_manager`.
        """
        if (Path(path) / MANIFESTO).is_file():
            vazias = {
                nome: functools.partial(pd.DataFrame, columns=vazia.columns) for nome, vazia in tabelas_vazias().items()
            }
            tabelas = tabelas_da_retomada(path, vazias, tribunal="TJSP", metodo="cpopg")
            # A junção põe as colunas na ordem em que aparecem; a ordem fixa é a de sem retomada.
            tabelas["basicos"] = ordenar_basicos(tabelas["basicos"])
            return tabelas
        return cpopg_parse_manager(str(path))

    # --- cposg ----------------------------------------------------------

    def cposg(
        self, id_cnj: str | Iterable[str], method: Literal["html"] = "html", *, retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Consulta processos de segundo grau pelo número CNJ.

        Todo CNJ pedido, e só ele, aparece no DataFrame. O ``cposg`` baixa
        numa pasta nova, ``<download_path>/cposg_composto/<data>_<sufixo>``, e
        ao terminar apaga só ela: o que um ``cposg_download`` anterior ou o
        usuário deixou em :attr:`download_path` não é lido nem apagado. A
        coluna ``motivo_falha`` é
        ``None`` no processo lido; o CNJ que não foi baixado ganha uma linha
        só com ``processo`` e o motivo (``nao_encontrado`` quando a consulta
        de 2º grau não mostra o número, ``entrada_invalida``,
        ``http_<status>``, ``conexao``, ``timeout``, ``limite_de_requisicoes``, ``erro_de_gravacao`` ou
        ``resposta_inesperada``), e o arquivo baixado que não pode ser lido
        sai ``resposta_inesperada``. As falhas de download e as de leitura
        saem juntas num único ``UserWarning``.

        Args:
            id_cnj: Número CNJ ou coleção deles, como no :meth:`cpopg`.
            method: Só ``"html"``, o default; o ``"api"`` foi removido.
            retomada: Pasta da coleta retomável. Cada processo vai para ela
                assim que consultado, e repetir a chamada com os mesmos
                argumentos e a mesma pasta consulta só os que faltam ou que
                falharam por motivo passageiro (``nao_encontrado`` e
                ``entrada_invalida`` ficam). Ver ``docs/api-conventions.qmd`` >
                "Resumable collection". Default ``None``.

        Returns:
            Uma linha por processo pedido, com ``processo``, os dados do
                processo e ``motivo_falha``. Com ``retomada``, a tabela da
                pasta, com as linhas na ordem de ``id_cnj``.

        Raises:
            pydantic.ValidationError: Quando ``method`` não é ``"html"``
                (:class:`~juscraper.courts.tjsp.schemas.InputCPOSGTJSP`),
                antes de qualquer pedido.
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra execução,
                antes de qualquer pedido. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando a coleta para com
                processo gravado; ``.resultado`` traz a tabela da pasta.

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
            method: Só ``"html"``, o default. Ver :meth:`cposg`.
            diretorio: Sobrescreve :attr:`download_path` para esta chamada.
                Default ``None``.
            retomada: Pasta da coleta retomável. Cada processo vai para ela
                com as linhas do :meth:`cposg`, e não em HTML, assim que
                consultado, e repetir a chamada com os mesmos
                argumentos e a mesma pasta consulta só os que faltam ou que
                falharam por motivo passageiro (``nao_encontrado`` e
                ``entrada_invalida`` ficam). Ver ``docs/api-conventions.qmd`` >
                "Resumable collection". Default ``None``.

        Returns:
            ``{CNJ formatado: motivo_falha}`` dos processos que ficaram sem
                arquivo; vazio quando todos foram baixados. Os motivos são os de
                :meth:`cposg`, e as falhas também saem num ``UserWarning``. Elas
                ficam gravadas na pasta do download, e :meth:`cposg_parse` as
                devolve no DataFrame, como o :meth:`cposg`. Com ``retomada``,
                a pasta dela, que :meth:`cposg_parse` lê.

        Raises:
            pydantic.ValidationError: Quando ``method`` não é ``"html"``,
                antes de qualquer pedido.
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
        """
        inp = InputCPOSGTJSP.model_validate({"id_cnj": id_cnj, "method": method, "retomada": retomada})
        self.method = inp.method
        if inp.retomada is not None:
            # Os motivos saem do índice, sem ler a tabela: no cposg, são os das linhas dela.
            motivos: dict[str, str] = {}
            pasta = self._cposg_na_retomada(inp, str(diretorio or self.download_path), motivos)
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

    def _baixar_cposg(
        self,
        ids: list,
        pasta: str,
        *,
        retomada: Retomada | None = None,
        tabela_do_processo: TabelaDoProcesso | None = None,
    ) -> dict[str, str]:
        """Download do cposg sem o aviso, que fica com quem chama: ``cposg_download`` ou o parse do ``cposg``."""
        return cposg_download_html(
            id_cnj_list=ids,
            session=self.session,
            u_base=self.u_base,
            download_path=pasta,
            sleep_time=self.sleep_time,
            retomada=retomada,
            tabela_do_processo=tabela_do_processo,
            intervalo=self.intervalo_entre_pedidos,
        )

    def _cposg_na_retomada(self, inp: InputCPOSGTJSP, base: str, motivos: dict[str, str] | None = None) -> str:
        """O lote do cposg com a pasta de ``inp.retomada`` (:meth:`_na_retomada`): a linha de cada processo.

        Em ``motivos``, quando dado, entram os de :func:`~._falhas.motivos_da_pasta`,
        lidos antes de a pasta fechar.
        """

        def baixar(raiz: str, retomada: Retomada | None) -> None:
            self._baixar_cposg(inp.id_cnj, raiz, retomada=retomada, tabela_do_processo=linhas_do_processo)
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
            tribunal="TJSP",
            metodo="cposg",
        )


__all__ = ["QueryTooLongError", "TJSPScraper"]
