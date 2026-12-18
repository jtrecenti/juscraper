"""Main scraper for Tribunal de Justiça de São Paulo (TJSP)."""
from __future__ import annotations

import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Literal, cast, overload

import numpy as np
import pandas as pd

from ...core.avisos import avisar
from ...utils.pagination.retomada import (
    Retomada,
)
from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.cjpg import EsajCjpgScraper
from .._esaj.cpopg import EsajCpopgScraper
from .._esaj.download import pasta_da_chamada
from .._esaj.falhas_processo import (
    TabelaDoProcesso,
    avisar_falhas_da_pasta,
    avisar_falhas_de_processo,
    motivos_da_pasta,
)
from .._esaj.retomada import ler_pasta_do_esaj
from .._esaj.schemas import InputCJSGEsajBase
from .cobertura import aviso_fora_do_esaj
from .cposg_download import cposg_download_html
from .cposg_parse import cposg_parse_manager, linhas_do_processo, tabela_vazia
from .exceptions import DecisoesNoEprocWarning, QueryTooLongError
from .forms import build_tjsp_cjsg_body
from .schemas import (
    METHOD_API_REMOVIDO,
    InputCJPGTJSP,
    InputCJSGTJSP,
    InputCPOPGDownloadTJSP,
    InputCPOPGTJSP,
    InputCPOSGTJSP,
)


# Cada capacidade do eSAJ (cjpg, sentença, as duas rotas do acórdão) é uma base da família; o
# TJSP é o único que tem as quatro, e a soma passa de ``max-parents`` sem ser hierarquia funda.
class TJSPScraper(  # pylint: disable=too-many-ancestors
    EsajCpopgScraper, EsajCjpgScraper, EsajAcordaoCjsgScraper, EsajAcordaoScraper,
):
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
    INPUT_CPOPG = InputCPOPGTJSP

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

        A busca traz só o que foi decidido no eSAJ. Parte do TJSP já decide no
        eproc, e essas decisões não aparecem aqui: no Colégio Recursal, as
        turmas cíveis desde 31/03/2025 e as da Fazenda Pública desde
        24/08/2026; no segundo grau, o direito privado desde 21/07/2025 e o
        direito público desde 24/08/2026. O processo antigo levado ao eproc fica
        no eSAJ só com os acórdãos de antes da migração. A busca cujo
        intervalo de julgamento chega a 21/07/2025 (a 31/03/2025, com
        ``baixar_sg=False``), ou que não tem fim, emite
        :class:`~juscraper.courts.tjsp.exceptions.DecisoesNoEprocWarning`
        (subclasse de ``UserWarning``), uma vez por chamada. O juscraper ainda
        não busca no eproc (issue #164); a medição está em
        ``docs/condutas-dos-sistemas.qmd``.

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
                * ``comarca`` (int | str | None): ID interno da comarca (uma
                  só), o ``id`` de nível 1 de :meth:`listar_varas`.
                  Backend: ``dados.comarcas[0].cdComarca``.
                * ``orgao_julgador`` (int | str | list[int | str] | None): ID(s)
                  interno(s) do órgão julgador.
                * ``relator`` (int | str | list[int | str] | None): id(s) do
                  relator, a coluna ``id`` de :meth:`listar_relatores`; com
                  lista, traz as decisões de qualquer um deles. O mesmo id vale em
                  segundo grau e no colégio recursal.
                * ``juiz_prolator`` (int | str | list[int | str] | None): id(s)
                  do juiz de primeiro grau que deu a decisão recorrida, a
                  coluna ``id`` de :meth:`listar_juizes_prolatores`.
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
        As páginas também não trazem o que foi decidido no eproc, mas o aviso
        disso sai só de :meth:`cjsg`.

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

    def _avisar_cobertura(self, endpoint: Literal["cjsg", "cjpg"], filtros: Mapping[str, Any]) -> None:
        if aviso := aviso_fora_do_esaj(endpoint, filtros):
            avisar(aviso, DecisoesNoEprocWarning)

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
            retomada: Pasta da coleta retomável. Cada processo vai para ela, com as suas tabelas,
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
                pasta (todas saem de :meth:`cpopg_parse` com a pasta).

        Returns:
            Tabelas ``basicos``, ``partes``, ``movimentacoes``,
                ``peticoes_diversas``, ``audiencias``, ``historico_classes``,
                ``incidentes`` e ``delegacia``, todas com ``file_path`` para a
                junção com ``basicos``. ``basicos`` traz a ``situacao`` do
                cabeçalho ("Extinto", "Suspenso" etc.) e o
                ``tipo_distribuicao`` ("Livre", "Prevenção", "Dependência
                (<CNJ>)" etc.), o texto depois de " - " em
                ``data_distribuicao``, que fica como o portal escreve.
                ``partes`` traz todas as partes, também as que a página só
                mostra depois do clique em "Mais", e ``reu_preso`` diz se a
                parte vem com a marca "Réu Preso", que fica em processos
                arquivados há anos e indica que o réu esteve preso em algum
                momento do processo, e não que está preso hoje.
                ``incidentes`` traz a classe, o CNJ (``id_incidente``, ``None``
                no incidente numerado, como "Progressão de Regime - 00001") e o
                ``processo.codigo`` do link (``cd_incidente``); ``delegacia``,
                os documentos da polícia (comunicação de prisão em flagrante,
                inquérito, boletim de ocorrência). O bloco que a página não tem
                sai como tabela vazia, com as colunas. ``movimentacoes`` traz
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
                leitura saem juntas num único ``UserWarning``; o processo cuja
                página pede a senha (segredo de justiça) fica fora das tabelas
                e sai num ``UserWarning`` à parte, só na chamada que fez a
                consulta. Com ``retomada``, as tabelas são as da pasta, com as linhas na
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
                :meth:`cpopg`, e as falhas também saem num ``UserWarning`` (o
                processo que pede a senha, num aviso à parte). Elas ficam
                gravadas na pasta do download, e :meth:`cpopg_parse` as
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
        return self._cpopg_download(inp, diretorio)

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

        Em ``motivos``, quando dado, entram os de :func:`~juscraper.courts._esaj.falhas_processo.motivos_da_pasta`,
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
            tribunal=self.TRIBUNAL_NAME,
            metodo="cposg",
        )


__all__ = ["QueryTooLongError", "TJSPScraper"]
