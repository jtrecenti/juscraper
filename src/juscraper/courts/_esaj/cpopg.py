"""Consulta de processos de primeiro grau (``cpopg``) do eSAJ, pelo número CNJ.

:class:`EsajCpopgScraper` dá o ``cpopg``, o ``cpopg_download`` e o
``cpopg_parse`` aos tribunais eSAJ. Em 10/12/2026 (sondagem sem login, de rede
residencial), o fluxo do TJSP serviu sem mudança ao TJAC, ao TJAL, ao TJAM e
ao TJCE: a busca no ``cpopg/search.do``, o ``show.do`` de cada processo
listado, as movimentações por ``carregarMovimentacoesAjax.do`` e os
documentos públicos pela pasta digital, com a mesma regra de sessão (o
documento só abre depois que a sessão carregou a página de movimentações que
o lista). O TJMS serve o mesmo fluxo em ``cpopg5/`` (:attr:`~EsajCpopgScraper.CPOPG_PATH`),
com um reCAPTCHA v3 na busca, cujo token sai do Chrome da máquina
(o ``_captcha_do_cpopg`` do raspador, :mod:`.recaptcha`). O
``carregarMovimentacoesAjax.do`` do TJSP responde HTTP 400 nos outros, cuja
página do processo já traz todas as movimentações. No TJAC e
no TJCE, parte dos documentos públicos com ``cdFormatoDoc=2`` responde 415 ao
``getPDF.do`` (o próprio eSAJ diz no navegador que não foi possível apresentar o
documento); cada um sai como falha do documento (``http_415``), sem derrubar o processo.

O download está em :mod:`.cpopg_download`, a leitura em :mod:`.cpopg_parse`, e
o laço do lote, com as linhas de falha, em :mod:`.falhas_processo`.
"""
from __future__ import annotations

import errno
import functools
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from juscraper.common.sob_demanda import modulo_sob_demanda, pd, valor_sob_demanda

from .base import EsajSearchScraper
from .outro_sistema import avisar_copias_paradas, marcar_copias, movimentacoes_do_cpopg

if TYPE_CHECKING:
    import shutil as _shutil
    from datetime import date

    from ...core import download as _core_download
    from ...schemas import RetomadaMixin
    from ...utils import lote as _lote
    from ...utils import pagination as _pagination
    from ...utils.consulta_padrao import Padronizar
    from ...utils.pagination import Retomada
    from ...utils.pagination import retomada as _retomada
    from . import cpopg_download as _cpopg_dl
    from . import cpopg_parse as _cpopg_parse
    from . import download as _esaj_dl
    from . import falhas_processo as _falhas_proc
    from . import padrao as _padrao
    from . import schemas as _schemas
    from .cpopg_parse import tabelas_do_processo
    from .falhas_processo import NaRetomada
    from .recaptcha import RecaptchaDoCpopg
    from .schemas import InputCPOPGDownloadEsaj, InputCPOPGEsaj
else:
    _shutil = modulo_sob_demanda("shutil")
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _lote = modulo_sob_demanda("juscraper.utils.lote")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _retomada = modulo_sob_demanda("juscraper.utils.pagination.retomada")
    _cpopg_dl = modulo_sob_demanda("juscraper.courts._esaj.cpopg_download")
    _cpopg_parse = modulo_sob_demanda("juscraper.courts._esaj.cpopg_parse")
    _esaj_dl = modulo_sob_demanda("juscraper.courts._esaj.download")
    _falhas_proc = modulo_sob_demanda("juscraper.courts._esaj.falhas_processo")
    _padrao = modulo_sob_demanda("juscraper.courts._esaj.padrao")
    _schemas = modulo_sob_demanda("juscraper.courts._esaj.schemas")

    def __getattr__(nome: str) -> object:
        """Mantém ``tabelas_do_processo`` acessível para patches em testes sem carregar ``cpopg_parse`` no import."""
        if nome == "tabelas_do_processo":
            valor = _cpopg_parse.tabelas_do_processo
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")


def _padrao_da_consulta_cpopg() -> Mapping[str, Padronizar]:
    """Mapa de padronização do ``cpopg``, montado sob demanda para não carregar ``padrao`` no import."""
    return {"cpopg": _padrao.padronizar_cpopg}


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
            _core_download.gravar_arquivo(pdf.read_bytes(), novo)
            pdf.unlink()
        novos[caminho] = str(novo)
    # ``dict.get`` e não ``Series.map``: a linha sem PDF continua ``None``, e não ``NaN``.
    return movimentacoes.assign(
        # Os stubs do pandas não aceitam ``None`` numa lista de valores de coluna.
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
    return _pdf_baixado(Path(destino) / Path(arquivo).parent.relative_to(origem), documento)


def _pdf_baixado(pasta_processo: Path, documento: str) -> str | None:
    """O PDF do ``documento`` na pasta do processo, ou ``None``: o vazio, ou que não começa com ``%PDF-``, falta."""
    pdf = _cpopg_dl.caminho_do_documento(pasta_processo, documento)
    return str(pdf) if _core_download.pdf_ja_baixado(pdf) else None


def _pdf_sumiu(retomada: Retomada, posicao: int) -> bool:
    """O ``refazer`` do lote com peças: o processo gravado com um PDF de ``caminho_documento`` que sumiu do destino."""
    return _lote.arquivo_sumiu("caminho_documento", retomada, posicao, tabela="movimentacoes")


def _com_documentos(tabelas: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """As ``tabelas`` do parse com o PDF que ``download_pecas`` gravou junto do HTML em ``caminho_documento``.

    O parse só lê o HTML e deixa a coluna ``None``. Cada documento cujo PDF
    está em ``<pasta do HTML>/documentos/<cdDocumento>.pdf``
    (:func:`~.cpopg_download.caminho_do_documento`) ganha o caminho dele.
    """
    movimentacoes = tabelas["movimentacoes"]
    caminhos = [
        _pdf_baixado(Path(arquivo).parent, documento) if isinstance(documento, str) else None
        for arquivo, documento in zip(movimentacoes["file_path"], movimentacoes["cd_documento"], strict=True)
    ]
    # Os stubs do pandas não aceitam ``None`` numa lista de valores de coluna.
    return {**tabelas, "movimentacoes": movimentacoes.assign(caminho_documento=caminhos)}  # type: ignore[arg-type]


def avisar_falhas_de_basicos(basicos: pd.DataFrame, metodo: str, onde: str, *, sinal: str) -> None:
    """O :func:`avisar_falhas_da_pasta` de ``basicos``, pelo número em ``processo``.

    Na pasta de ``retomada`` gravada antes do #12, as linhas antigas têm o
    número em ``id_processo``, e o aviso o lê de lá.
    """
    numero = basicos.reindex(columns=["processo"])["processo"]
    if "id_processo" in basicos.columns:
        numero = numero.fillna(basicos["id_processo"])
    _falhas_proc.avisar_falhas_da_pasta(basicos.assign(processo=numero), "processo", metodo, onde, sinal=sinal)


class EsajCpopgScraper(EsajSearchScraper):
    """Base eSAJ com o ``cpopg``: processos de primeiro grau pelo número CNJ.

    Attributes:
        CPOPG_PATH: Rota do ``cpopg``, relativa a ``BASE_URL`` (``cpopg5/`` no TJMS).
    """

    CPOPG_PATH: ClassVar[str] = "cpopg/"
    #: Leva a saída do ``cpopg`` ao formato comum de ``jus.cpopg`` (:mod:`juscraper.utils.consulta_padrao`).
    if TYPE_CHECKING:
        PADRAO_DA_CONSULTA: ClassVar[Mapping[str, Padronizar]]
    else:
        PADRAO_DA_CONSULTA = valor_sob_demanda(_padrao_da_consulta_cpopg)

    @property
    def url_cpopg(self) -> str:
        """``BASE_URL`` mais ``CPOPG_PATH``: a raiz das páginas do ``cpopg``."""
        return f"{self.BASE_URL}{self.CPOPG_PATH}"

    def _captcha_do_cpopg(self) -> RecaptchaDoCpopg | None:
        """O CAPTCHA que cada busca do lote leva; ``None`` no portal sem ele.

        O TJMS o sobrescreve com o reCAPTCHA v3 do eSAJ (:class:`~.recaptcha.RecaptchaDoCpopg`).
        """
        return None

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

        Baixa numa pasta nova de :attr:`download_path`
        (``cpopg_composto/<data>_<sufixo>``) e, ao terminar, apaga só ela: o
        que um ``cpopg_download`` anterior ou o usuário deixou ali não é lido
        nem apagado.

        Args:
            id_cnj: Número CNJ ou coleção deles (lista, tupla, a coluna de um
                DataFrame). O número inválido vira a linha
                ``entrada_invalida`` de ``basicos``, sem derrubar o lote.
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
                (``nao_encontrado`` e ``entrada_invalida`` ficam) e, com
                ``download_pecas``, os gravados com um PDF que sumiu de
                ``diretorio`` (no TJMS, cada um com o reCAPTCHA). A consulta
                refeita que falha ou não acha o processo gravado com os dados
                mantém as tabelas dele, com aviso. Ver "Coleta retomável" em
                ``docs/api-conventions.md``.

        Raises:
            pydantic.ValidationError: Quando ``download_pecas`` não combina com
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
                ``id_cnj``, o número pedido, e ``cd_processo``, o código do
                processo no eSAJ, que não muda entre chamadas; use as duas
                colunas, porque a busca de dois números pedidos pode listar
                o mesmo processo. ``file_path`` é o arquivo lido, que o
                ``cpopg`` apaga ao terminar. O bloco que a página não tem sai
                como tabela vazia, com as colunas. ``basicos`` tem uma linha por
                processo que a busca do número lista, e ela pode listar
                mais de um (o processo e um incidente, por exemplo): as
                linhas têm o mesmo ``id_cnj`` e ``cd_processo`` diferentes,
                e o ``processo`` é o número que cada página traz. Todo CNJ pedido, e só ele, aparece em
                ``basicos``, com o número em ``processo`` (``None`` na
                célula vazia) e ``motivo_falha`` ``None`` quando lido; o que
                falhou tem só ``processo`` e o motivo (``nao_encontrado``,
                ``entrada_invalida``, ``http_<status>``, ``conexao``,
                ``timeout``, ``limite_de_requisicoes``, ``erro_de_gravacao`` ou
                ``resposta_inesperada``, este também para o arquivo que não
                pode ser lido), e as falhas saem num único ``UserWarning``. O
                processo em segredo de justiça (a página pede a senha) fica
                fora das tabelas, num ``UserWarning`` à parte, só na chamada que fez a
                consulta. O processo que o tribunal levou para outro sistema
                sai com a cópia que ficou no eSAJ, parada no dia da mudança, e um
                :class:`~juscraper.courts._esaj.exceptions.ProcessoEmOutroSistemaWarning`
                (só com as movimentações, que trazem o registro da mudança).
                Nessas linhas de ``basicos``, ``outro_sistema`` traz o nome do
                sistema novo ("Projudi", "PJe", "eproc"); vazia, ela diz que
                esse registro não foi visto, e não que o processo segue no
                eSAJ. Em ``basicos``,
                ``situacao`` é a do cabeçalho ("Extinto", "Suspenso" etc.), e
                ``tipo_distribuicao``, o texto depois de " - " em "dd/mm/aaaa
                às hh:mm - Livre" ("Livre", "Prevenção", "Dependência (<CNJ>)"
                etc.), ``data_distribuicao`` sai em ``date`` e
                ``data_hora_distribuicao``, em ``datetime``, com a hora. ``partes`` traz também as partes que a página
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
                tabelas sai em ``date``; as datas saem vazias quando o eSAJ
                grava a data que falta como 30/12/1899. Com ``retomada``, as
                tabelas são as da pasta, na ordem de ``id_cnj``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ, como o TJSP
            >>> tabelas = tjac.cpopg("0000000-00.0000.8.01.0001")
            >>> partes = tabelas["partes"]
        """
        return self._cpopg(_schemas.InputCPOPGEsaj.model_validate({
            "id_cnj": id_cnj, "baixar_movimentacoes": baixar_movimentacoes,
            "download_pecas": download_pecas, "diretorio": diretorio, "retomada": retomada,
        }))

    def _cpopg(self, inp: InputCPOPGEsaj) -> dict[str, pd.DataFrame]:
        """O :meth:`cpopg` com a entrada já validada."""
        ids = inp.id_cnj
        # Lote vazio: nada foi pedido, e o parse da pasta vazia levantaria.
        if not ids:
            return _cpopg_parse.tabelas_vazias()
        if inp.retomada is not None:
            tabelas = self.cpopg_parse(self._cpopg_na_retomada(inp, self.download_path, inp.diretorio))
            avisar_falhas_de_basicos(
                tabelas["basicos"], self._rotulo("cpopg"), "Eles saem na tabela basicos",
                sinal=self._sinal_nao_encontrado(),
            )
            return tabelas

        # A leitura e a mudança dos PDFs para ``diretorio`` ficam dentro do
        # ``with``: o erro ou a interrupção mantém a pasta, com os PDFs ainda
        # não movidos, e o caminho dela vai numa nota.
        with _esaj_dl.pasta_da_chamada(self.download_path, "cpopg_composto") as pasta:
            # Sem o aviso do download: o parse lê as falhas que ele gravou na
            # pasta e avisa uma vez só, junto com as de leitura.
            self._baixar_cpopg(inp, str(pasta))
            result = _com_documentos(
                _cpopg_parse.cpopg_parse_manager(
                    str(pasta), metodo=self._rotulo("cpopg"), pedidos=ids, sinal=self._sinal_nao_encontrado(),
                )
            )
            if inp.diretorio is not None:
                result["movimentacoes"] = _mover_documentos(result["movimentacoes"], str(pasta), inp.diretorio)
        _shutil.rmtree(pasta)
        self._marcar_e_avisar_copias(result["basicos"], movimentacoes_do_cpopg(result))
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
            pydantic.ValidationError: Com ``download_pecas=True`` e
                ``baixar_movimentacoes=False``, antes de qualquer pedido.
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            ValueError: Quando ``diretorio`` e ``retomada`` vêm juntos sem
                ``download_pecas=True``, antes de qualquer pedido.
        """
        return self._cpopg_download(_schemas.InputCPOPGDownloadEsaj.model_validate({
            "id_cnj": id_cnj, "baixar_movimentacoes": baixar_movimentacoes,
            "download_pecas": download_pecas, "retomada": retomada,
        }), diretorio)

    def _cpopg_download(self, inp: InputCPOPGDownloadEsaj, diretorio: str | Path | None) -> dict[str, str] | str:
        """O :meth:`cpopg_download` com a entrada já validada."""
        if inp.retomada is not None:
            if not inp.download_pecas:
                # Sem as peças, ``diretorio`` guardaria só a pasta temporária de cada processo.
                _pagination.recusar_diretorio_com_retomada(diretorio, inp.retomada)
            base = str(diretorio or self.download_path)
            pasta = self._cpopg_na_retomada(inp, base, diretorio)
            # Da tabela, e não do índice (:func:`motivos_da_pasta`): o índice traz também o motivo da
            # peça que falhou, que já sai no aviso das peças e não está em ``basicos``.
            basicos = _pagination.tabela_da_retomada(
                pasta, lambda _: _cpopg_parse.tabelas_vazias()["basicos"], tribunal=self.TRIBUNAL_NAME, metodo="cpopg",
            )
            avisar_falhas_de_basicos(
                basicos, self._rotulo("cpopg_download"), "Eles saem na tabela basicos de cpopg_parse",
                sinal=self._sinal_nao_encontrado(),
            )
            return pasta
        falhas = self._baixar_cpopg(inp, str(diretorio or self.download_path))
        _falhas_proc.avisar_falhas_de_processo(
            falhas, [], self._rotulo("cpopg_download"),
            "Esses processos ficam sem arquivo; cpopg_parse os devolve na tabela basicos",
            sinal=self._sinal_nao_encontrado(),
        )
        return falhas

    def _baixar_cpopg(
        self,
        inp: InputCPOPGDownloadEsaj,
        pasta: str,
        *,
        na_retomada: NaRetomada | None = None,
        pasta_pecas: str | Path | None = None,
    ) -> dict[str, str]:
        """Download do cpopg sem o aviso, que fica com quem chama: ``cpopg_download`` ou o parse do ``cpopg``."""
        return _cpopg_dl.baixar_cpopg(
            self, inp, pasta, na_retomada=na_retomada, pasta_pecas=pasta_pecas, captcha=self._captcha_do_cpopg()
        )

    def _na_retomada(
        self,
        inp: RetomadaMixin,
        base: str,
        metodo: Literal["cpopg", "cposg", "vinculos"],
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
        também ao ``cposg`` e ao ``vinculos``.
        """
        with _esaj_dl.pasta_da_chamada(base, f"{metodo}_composto") as raiz:
            pasta = str(_pagination.baixar_com_retomada(
                inp, tribunal=self.TRIBUNAL_NAME, metodo=metodo,
                opcoes=_retomada.OpcoesDaPasta(unidade="item", identidade=identidade),
                baixar=lambda retomada: baixar(str(raiz), retomada),
            ))
        _shutil.rmtree(raiz)
        return pasta

    def _cpopg_na_retomada(self, inp: InputCPOPGDownloadEsaj, base: str, diretorio: str | Path | None) -> str:
        """O lote do cpopg com a pasta de ``inp.retomada`` (:meth:`_na_retomada`): as tabelas de cada processo.

        Com ``download_pecas``, os PDFs vão direto para ``diretorio`` (ou
        ``base``), onde o já baixado não é pedido de novo, e o processo cuja
        peça falhou por motivo passageiro, ou cujo PDF sumiu do destino, é
        pedido de novo na retomada (:func:`~.falhas_processo.baixar_processos`).
        Com ou sem peças, a consulta refeita que falha ou não acha o processo
        gravado com os dados mantém as tabelas dele, com aviso (como no
        ``cposg``). No TJMS, cada consulta refeita passa de novo pelo
        reCAPTCHA. O ``caminho_documento`` vai para a pasta resolvido, e o
        ``diretorio`` passado entra resolvido na busca da pasta: o ``cpopg`` e o
        ``cpopg_download`` com os mesmos argumentos usam a mesma pasta, o
        ``download_path`` temporário de cada raspador não a prende a uma
        sessão, e retomar de outra pasta corrente acha os PDFs gravados.
        """
        destino = str(Path(diretorio or base).resolve()) if inp.download_pecas else None
        na_busca = destino if diretorio is not None else None

        def baixar(raiz: str, retomada: Retomada | None) -> object:
            ler_proc: Callable[[list[Path], dict[str, str]], dict[str, pd.DataFrame]] = (
                tabelas_do_processo
                if TYPE_CHECKING
                else (globals().get("tabelas_do_processo") or _cpopg_parse.tabelas_do_processo)
            )

            def tabela_do_processo(arquivos: list[Path], sem_arquivo: dict[str, str]) -> dict[str, pd.DataFrame]:
                tabelas = _com_documentos(ler_proc(arquivos, sem_arquivo))
                if destino is not None:
                    tabelas["movimentacoes"] = _apontar_documentos(tabelas["movimentacoes"], raiz, destino)
                # Já na gravação: o ``.resultado`` da coleta que para no meio sai da pasta, sem o ``cpopg_parse``.
                marcar_copias(tabelas["basicos"], movimentacoes_do_cpopg(tabelas), self.OUTRO_SISTEMA)
                return tabelas

            # Sem peças, a pasta não guarda caminho de arquivo, e a consulta refeita é só a de motivo passageiro.
            refazer = None if destino is None else _pdf_sumiu
            na_retomada = (
                None if retomada is None else _falhas_proc.NaRetomada(retomada, tabela_do_processo, refazer=refazer)
            )
            return self._baixar_cpopg(inp, raiz, na_retomada=na_retomada, pasta_pecas=destino)

        return self._na_retomada(inp, base, "cpopg", baixar, {"diretorio": na_busca})

    def cpopg_parse(self, path: str | Path) -> dict[str, pd.DataFrame]:
        """Lê os arquivos baixados do CPOPG e devolve um dict de DataFrames.

        ``basicos`` traz a coluna ``motivo_falha``, como no :meth:`cpopg`:
        o arquivo que não pode ser lido e o processo que
        :meth:`cpopg_download` não baixou nessa pasta saem numa linha com o
        motivo, e as falhas, num ``UserWarning``. As da pasta de ``retomada``
        saem no download, e não aqui.

        Args:
            path: Arquivo HTML ou diretório com os arquivos baixados por
                :meth:`cpopg_download`, ou a pasta de ``retomada``.

        Returns:
            Um DataFrame por tabela, nas chaves ``basicos``, ``partes``,
                ``movimentacoes``, ``peticoes_diversas``, ``audiencias``,
                ``historico_classes``, ``incidentes`` e ``delegacia``, como em
                :meth:`cpopg`. ``id_cnj`` sai da pasta do arquivo, e
                ``cd_processo``, do nome que o download lhe deu: no arquivo
                movido ou renomeado, os dois saem ``None``, e ``file_path``
                liga as tabelas.

        Raises:
            ValueError: Quando ``path`` é um diretório sem falha de download
                registrada e nenhum arquivo dele pode ser lido, ou quando
                ``path`` é um arquivo com extensão diferente de ``.html``. Ver
                ``cpopg_parse_manager``.
            FileNotFoundError: Quando ``path`` não existe.
        """
        if _pagination.e_pasta_de_retomada(path):
            vazias = {
                nome: functools.partial(pd.DataFrame, columns=vazia.columns)
                for nome, vazia in _cpopg_parse.tabelas_vazias().items()
            }
            gravadas = _pagination.tabelas_da_retomada(path, vazias, tribunal=self.TRIBUNAL_NAME, metodo="cpopg")
            tabelas = {nome: _cpopg_parse.com_identidade(gravada) for nome, gravada in gravadas.items()}
            # A junção põe as colunas na ordem em que aparecem; a ordem fixa é a de sem retomada.
            tabelas["basicos"] = _cpopg_parse.ordenar_basicos(tabelas["basicos"])
        else:
            tabelas = _com_documentos(_cpopg_parse.cpopg_parse_manager(
                str(path), metodo=self._rotulo("cpopg_parse"), sinal=self._sinal_nao_encontrado(),
            ))
        self._marcar_e_avisar_copias(tabelas["basicos"], movimentacoes_do_cpopg(tabelas))
        return tabelas

    def _marcar_e_avisar_copias(
        self, tabela: pd.DataFrame, movimentacoes: Iterable[tuple[int, object, date | None]],
    ) -> None:
        """A coluna ``outro_sistema`` e o aviso das cópias paradas deste tribunal, nos dois graus."""
        levados = marcar_copias(tabela, movimentacoes, self.OUTRO_SISTEMA)
        avisar_copias_paradas(tabela, levados, self.OUTRO_SISTEMA, self.TRIBUNAL_NAME)
