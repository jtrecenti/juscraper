"""Consulta de processos de primeiro grau (``cpopg``) do eSAJ, pelo número CNJ.

:class:`EsajCpopgScraper` dá o ``cpopg``, o ``cpopg_download`` e o
``cpopg_parse`` ao tribunal eSAJ cuja busca do 1º grau abre sem captcha. Em
10/12/2026 (sondagem sem login, de rede residencial), o fluxo do TJSP serviu
sem mudança ao TJAC, ao TJAL, ao TJAM e ao TJCE: a busca no ``cpopg/search.do``,
o ``show.do`` de cada processo listado, as movimentações por
``carregarMovimentacoesAjax.do`` e os documentos públicos pela pasta digital,
com a mesma regra de sessão (o documento só abre depois que a sessão carregou
a página de movimentações que o lista). O TJMS pede captcha na busca e fica
de fora.

O download está em :mod:`.cpopg_download`, a leitura em :mod:`.cpopg_parse`, e
o laço do lote, com as linhas de falha, em :mod:`.falhas_processo`.
"""
from __future__ import annotations

import errno
import functools
import shutil
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, ClassVar, Literal

import pandas as pd

from ...core.download import gravar_arquivo, pdf_ja_baixado
from ...utils.pagination.retomada import (
    Retomada,
    baixar_com_retomada,
    e_pasta_de_retomada,
    tabela_da_retomada,
    tabelas_da_retomada,
)
from .base import EsajSearchScraper
from .cpopg_download import caminho_do_documento, cpopg_download_html
from .cpopg_parse import cpopg_parse_manager, ordenar_basicos, tabelas_do_processo, tabelas_vazias
from .download import pasta_da_chamada
from .falhas_processo import TabelaDoProcesso, avisar_falhas_da_pasta, avisar_falhas_de_processo
from .schemas import ConsultaPorCnjEsaj, InputCPOPGDownloadEsaj, InputCPOPGEsaj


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


class EsajCpopgScraper(EsajSearchScraper):
    """Base eSAJ com o ``cpopg``: processos de primeiro grau pelo número CNJ.

    ``INPUT_CPOPG`` é o schema de :meth:`cpopg`; o TJSP o troca pelo dele,
    com ``method``, e sobrescreve :meth:`cpopg` e :meth:`cpopg_download`
    para recebê-lo.
    """

    INPUT_CPOPG: ClassVar[type[InputCPOPGEsaj]] = InputCPOPGEsaj

    def _rotulo(self, metodo: str) -> str:
        """``"<Classe>.<metodo>"``, o começo dos avisos de falha."""
        return f"{type(self).__name__}.{metodo}"

    def cpopg(
        self,
        id_cnj: str | Iterable[str],
        *,
        baixar_movimentacoes: bool = True,
        download_pecas: bool = False,
        diretorio: str | Path | None = None,
        retomada: str | Path | None = None,
    ) -> dict[str, pd.DataFrame]:
        """Baixa processos de primeiro grau pelo CNJ e devolve as tabelas extraídas.

        Args:
            id_cnj: Número CNJ ou coleção deles (lista, tupla, a coluna de um
                DataFrame). O número inválido não derruba o lote: vira a linha
                ``entrada_invalida`` de ``basicos``.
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
            pydantic.ValidationError: Quando ``download_pecas`` e ``diretorio``
                não combinam com os demais argumentos
                (:class:`~juscraper.courts._esaj.schemas.InputCPOPGEsaj`),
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
            >>> tjac = jus.scraper("tjac")
            >>> tabelas = tjac.cpopg("0000000-00.0000.8.01.0001")
            >>> partes = tabelas["partes"]
        """
        return self._cpopg(self.INPUT_CPOPG.model_validate({
            "id_cnj": id_cnj, "baixar_movimentacoes": baixar_movimentacoes,
            "download_pecas": download_pecas, "diretorio": diretorio, "retomada": retomada,
        }))

    def _cpopg(self, inp: InputCPOPGEsaj) -> dict[str, pd.DataFrame]:
        """O :meth:`cpopg` com a entrada já validada."""
        ids = inp.id_cnj
        # Lote vazio: nada foi pedido, e o parse da pasta vazia levantaria.
        if not ids:
            return tabelas_vazias()
        if inp.retomada is not None:
            tabelas = self.cpopg_parse(self._cpopg_na_retomada(inp, self.download_path, inp.diretorio))
            avisar_falhas_da_pasta(
                tabelas["basicos"], "id_processo", self._rotulo("cpopg"), "Eles saem na tabela basicos",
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
            result = cpopg_parse_manager(str(pasta), metodo=self._rotulo("cpopg"), pedidos=ids)
            if inp.diretorio is not None:
                result["movimentacoes"] = _mover_documentos(result["movimentacoes"], str(pasta), inp.diretorio)
        shutil.rmtree(pasta)
        return result

    def cpopg_download(
        self,
        id_cnj: str | Iterable[str],
        *,
        diretorio: str | Path | None = None,
        baixar_movimentacoes: bool = True,
        download_pecas: bool = False,
        retomada: str | Path | None = None,
    ) -> dict[str, str] | str:
        """Baixa as páginas HTML do CPOPG.

        Args:
            id_cnj: Número CNJ ou coleção deles, como no :meth:`cpopg`.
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
            pydantic.ValidationError: Com ``download_pecas=True`` e
                ``baixar_movimentacoes=False``
                (:class:`~juscraper.courts._esaj.schemas.InputCPOPGDownloadEsaj`),
                antes de qualquer pedido.
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
        """
        return self._cpopg_download(InputCPOPGDownloadEsaj.model_validate({
            "id_cnj": id_cnj, "baixar_movimentacoes": baixar_movimentacoes,
            "download_pecas": download_pecas, "retomada": retomada,
        }), diretorio)

    def _cpopg_download(self, inp: InputCPOPGDownloadEsaj, diretorio: str | Path | None) -> dict[str, str] | str:
        """O :meth:`cpopg_download` com a entrada já validada."""
        if inp.retomada is not None:
            base = str(diretorio or self.download_path)
            pasta = self._cpopg_na_retomada(inp, base, diretorio)
            # Da tabela, e não do índice (:func:`motivos_da_pasta`): o índice traz também o motivo da
            # peça que falhou, que já sai no aviso das peças e não está em ``basicos``.
            basicos = tabela_da_retomada(
                pasta, lambda _: tabelas_vazias()["basicos"], tribunal=self.TRIBUNAL_NAME, metodo="cpopg",
            )
            avisar_falhas_da_pasta(
                basicos, "id_processo", self._rotulo("cpopg_download"), "Eles saem na tabela basicos de cpopg_parse",
            )
            return pasta
        falhas = self._baixar_cpopg(
            inp.id_cnj, str(diretorio or self.download_path),
            baixar_movimentacoes=inp.baixar_movimentacoes, download_pecas=inp.download_pecas,
        )
        avisar_falhas_de_processo(
            falhas, [], self._rotulo("cpopg_download"),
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
            u_base=self.BASE_URL,
            download_path=pasta,
            sleep_time=self.sleep_time,
            tribunal=self.TRIBUNAL_NAME,
            baixar_movimentacoes=baixar_movimentacoes,
            download_pecas=download_pecas,
            retomada=retomada,
            tabela_do_processo=tabela_do_processo,
            pasta_pecas=pasta_pecas,
            intervalo=self.intervalo_entre_pedidos,
        )

    def _na_retomada(
        self,
        inp: ConsultaPorCnjEsaj,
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
        (:func:`~juscraper.courts._esaj.download.pasta_da_chamada`). Serve
        também ao ``cposg`` do TJSP.
        """
        with pasta_da_chamada(base, f"{metodo}_composto") as raiz:
            pasta = str(baixar_com_retomada(
                inp, tribunal=self.TRIBUNAL_NAME, metodo=metodo, unidade="item", identidade=identidade,
                baixar=lambda retomada: baixar(str(raiz), retomada),
            ))
        shutil.rmtree(raiz)
        return pasta

    def _cpopg_na_retomada(self, inp: InputCPOPGDownloadEsaj, base: str, diretorio: str | Path | None) -> str:
        """O lote do cpopg com a pasta de ``inp.retomada`` (:meth:`_na_retomada`): as tabelas de cada processo.

        Com ``download_pecas``, os PDFs vão direto para ``diretorio`` (ou
        ``base``), onde o já baixado não é pedido de novo, e o processo cuja
        peça falhou por motivo passageiro é pedido de novo na retomada
        (:func:`~.falhas_processo.baixar_processos`). O ``diretorio`` passado entra na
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
        """Lê os arquivos baixados do CPOPG e devolve um dict de DataFrames.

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
                ``movimentacoes``, ``peticoes_diversas``, ``audiencias``,
                ``historico_classes``, ``incidentes`` e ``delegacia``, como em
                :meth:`cpopg`.

        Raises:
            ValueError: Quando ``path`` é um diretório sem falha de download
                registrada e nenhum arquivo dele pode ser lido, ou quando
                ``path`` é um arquivo com extensão diferente de ``.html``. Ver
                :func:`~.cpopg_parse.cpopg_parse_manager`.
        """
        if e_pasta_de_retomada(path):
            vazias = {
                nome: functools.partial(pd.DataFrame, columns=vazia.columns) for nome, vazia in tabelas_vazias().items()
            }
            tabelas = tabelas_da_retomada(path, vazias, tribunal=self.TRIBUNAL_NAME, metodo="cpopg")
            # A junção põe as colunas na ordem em que aparecem; a ordem fixa é a de sem retomada.
            tabelas["basicos"] = ordenar_basicos(tabelas["basicos"])
            return tabelas
        return cpopg_parse_manager(str(path), metodo=self._rotulo("cpopg_parse"))
