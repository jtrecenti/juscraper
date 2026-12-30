"""Raspador do Tribunal de Justiça de Pernambuco (TJPE)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd, valor_sob_demanda
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComCatalogos, sem_cposg
from juscraper.utils.pagination._chamada import PastaDeRetomada

from .consulta_publica import TJPEConsultaPublicaScraper

if TYPE_CHECKING:
    from juscraper.utils import pagination as _pagination

    from ...utils import consulta_padrao as _consulta_padrao
    from ...utils.consulta_padrao import Padronizar
    from .._trf.schemas import InputCpopgTRF
    from . import download as _download_mod
    from . import parse as _parse_mod
    from .schemas import InputCJSGTJPE

    _CatalogosTJPE = CjsgComCatalogos[InputCJSGTJPE]
else:
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _consulta_padrao = modulo_sob_demanda("juscraper.utils.consulta_padrao")
    _download_mod = modulo_sob_demanda("juscraper.courts.tjpe.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjpe.parse")
    _CatalogosTJPE = CjsgComCatalogos


def _cjsg_download_tjpe(*args: Any, **kwargs: Any) -> list:
    return _download_mod.cjsg_download(*args, **kwargs)


class TJPEScraper(PastaDeDownloadMixin, _CatalogosTJPE):
    """Raspador do Tribunal de Justiça de Pernambuco."""

    cposg = sem_cposg
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJPE]
        INPUT_CPOPG: type[InputCpopgTRF]
        PADRAO_DA_CONSULTA: ClassVar[Mapping[str, Padronizar]]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjpe.schemas:InputCJSGTJPE")
        INPUT_CPOPG = atributo_sob_demanda("juscraper.courts._trf.schemas:InputCpopgTRF")
        PADRAO_DA_CONSULTA = valor_sob_demanda(lambda: {"cpopg": _consulta_padrao.padronizar_pje})
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só acórdãos, do 2º grau e das turmas recursais (`tipo_decisao`)",
        por_pagina="100",
        le_o_termo="Todas as palavras; `E`, `OU`, `NAO`, `PROX`, aspas e `*`, até 100 caracteres",
        monocraticas=False,
        padrao={"tipo_decisao": "acordaos"},
    )
    _cjsg_download = staticmethod(_cjsg_download_tjpe)

    BASE_URL = "https://consultajurisprudencia.app.tjpe.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
        "cpopg": TJPEConsultaPublicaScraper.perfis_http["cpopg"],
    }

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
        max_renovacoes_falhas_seguidas: int | np.integer | None = 2,
    ) -> None:
        """Configura o raspador.

        Args:
            sleep_time: Pausa entre requisições, em segundos, no ``cjsg`` e no
                ``cpopg``.
            download_path: Diretório das peças do ``cpopg`` quando
                ``diretorio`` é omitido. Default ``None`` (diretório
                temporário).
            politica: Ajustes dos perfis HTTP ``cjsg`` e ``cpopg``.
            max_renovacoes_falhas_seguidas: No ``cpopg``, renovações seguidas
                da sessão do PJe que voltam expiradas e encerram o lote
                (default 2; ``None`` não encerra). Ver
                :class:`juscraper.courts._trf.base.TRFConsultaScraper`.

        Raises:
            TypeError: ``max_renovacoes_falhas_seguidas`` não é ``int`` nem ``None``.
            ValueError: ``max_renovacoes_falhas_seguidas`` menor que 1.
        """
        # Criada antes do ``super().__init__``, que grava ``sleep_time`` na
        # propriedade abaixo. Sessão própria: o cjsg roda
        # em outro host, sem WAF, e não precisa dos cabeçalhos de navegador do PJe.
        self._consulta_publica = TJPEConsultaPublicaScraper(
            download_path=download_path,
            sleep_time=sleep_time,
            politica={"cpopg": dict(politica["cpopg"])} if politica and "cpopg" in politica else None,
            max_renovacoes_falhas_seguidas=max_renovacoes_falhas_seguidas,
        )
        super().__init__("TJPE", sleep_time=sleep_time, politica=politica)

    # ``sleep_time`` e a pasta de download ficam só na consulta pública: mudados
    # depois da construção (``tjpe.sleep_time = 0``, ``set_download_path``),
    # valem no cjsg e no cpopg, como num raspador sem delegação.
    @property
    def sleep_time(self) -> float:
        """Pausa entre requisições, em segundos, no ``cjsg`` e no ``cpopg``."""
        return self._consulta_publica.sleep_time

    @sleep_time.setter
    def sleep_time(self, valor: float) -> None:
        self._consulta_publica.sleep_time = valor

    @property
    def download_path(self) -> str:
        """Pasta das peças do ``cpopg`` quando ``diretorio`` é omitido, criada no primeiro uso se não foi dada."""
        return self._consulta_publica.download_path

    @download_path.setter
    def download_path(self, path: str) -> None:
        self._consulta_publica.download_path = path

    def set_download_path(self, path: str | None) -> None:
        """Define a pasta das peças do ``cpopg``.

        Args:
            path: Pasta onde o ``cpopg`` grava as peças quando ``diretorio`` é
                omitido; com ``None``, uma pasta temporária é criada no
                primeiro uso.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpe = jus.scraper("tjpe")
            >>> tjpe.set_download_path("dados/tjpe")
        """
        self._consulta_publica.set_download_path(path)

    def cpopg_download(self, id_cnj: str | Iterable[str], **kwargs: Any) -> list[str | None] | str:
        """Baixa o HTML do detalhe de cada ``id_cnj``, na mesma sessão de :meth:`cpopg`, sem as peças.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            **kwargs: Só ``retomada``, como em :meth:`cpopg`.

        Returns:
            O HTML de cada CNJ, na ordem da entrada; ``None`` quando a consulta
                pública não o devolveu (segredo de justiça, CNJ inexistente ou
                falha, num ``UserWarning`` ao fim). O bloqueio do WAF encerra o
                lote. Com ``retomada``, a pasta, que :meth:`cpopg_parse` lê.

        Raises:
            TypeError: Argumento desconhecido, ``download_pecas=True`` ou ``diretorio``.
            ValidationError: CNJ em formato inválido.
            ExtraAusenteError: O WAF desafiou e o Playwright não está instalado.
            NavegadorIndisponivelError: Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.
        """
        return self._consulta_publica.cpopg_download(id_cnj, **kwargs)

    def cpopg_parse(
        self, htmls: list[str | None] | PastaDeRetomada, id_cnj_list: list[str] | None = None
    ) -> pd.DataFrame:
        """Lê os HTMLs de :meth:`cpopg_download`, uma linha por CNJ, sem requisição.

        Args:
            htmls: HTMLs de :meth:`cpopg_download`, ou a pasta de ``retomada``.
            id_cnj_list: CNJs na ordem de ``htmls``; dispensado com a pasta.

        Returns:
            As colunas de :meth:`cpopg`, sem ``motivo_falha``, que só
                :meth:`cpopg` sabe (a pasta de ``retomada`` o traz). O HTML que
                o parser recusa vira linha só com ``id_cnj``, com ``UserWarning``.

        Raises:
            TypeError: Lista sem ``id_cnj_list``.
            ValueError: ``htmls`` e ``id_cnj_list`` com tamanhos diferentes.
        """
        return self._consulta_publica.cpopg_parse(htmls, id_cnj_list)

    def cpopg(
        self,
        id_cnj: str | Iterable[str],
        *,
        download_pecas: bool = False,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Consulta processos de 1º grau na consulta pública do PJe do TJPE.

        Reaproveita o fluxo dos TRFs
        (:meth:`juscraper.courts._trf.base.TRFConsultaScraper.cpopg`). Processo
        em segredo de justiça sai como o inexistente, só com ``id_cnj``. Quando
        o AWS WAF desafia, o cookie vem do Playwright (extra
        ``juscraper[navegador]`` e ``playwright install chromium``).

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            download_pecas: Se ``True``, baixa também as peças públicas (HTML
                do visualizador do PJe). Com ``retomada``, o processo gravado
                cuja peça não está mais em ``diretorio`` é pedido de novo, e
                só as peças que faltam são baixadas se ``diretorio`` (ou
                ``download_path``) for o da coleta: sem nenhum dos dois, cada
                raspador grava numa pasta temporária nova. A consulta refeita
                que falha ou não acha o processo mantém a linha gravada, com
                um ``UserWarning``.
            diretorio: Pasta das peças, em ``<diretorio>/<cnj>/<id>.html``;
                ``None`` usa ``download_path``.
            **kwargs: [Filtros](../filtros.md#InputCpopgTRF) de :class:`InputCpopgTRF`.

        Returns:
            Uma linha por CNJ, com ``motivo_falha`` e, com ``download_pecas``,
                ``pecas`` e ``pecas_falhas``, como nos TRFs. O WAF que desafia
                de novo depois da renovação, ou o cookie que não vem, encerra o
                lote: a linha bloqueada e as seguintes saem
                ``bloqueio_anti_bot``, com
                :class:`~juscraper.core.exceptions.BloqueioAntiBotWarning`.

        Raises:
            TypeError: Argumento desconhecido.
            ExtraAusenteError: O WAF desafiou e o Playwright não está instalado.
            NavegadorIndisponivelError: Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.

        Avisos:
            ``UserWarning``: ``diretorio`` sem ``download_pecas=True``; a consulta
            segue sem as peças.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpe = jus.scraper("tjpe")
            >>> df = tjpe.cpopg("0000000-00.0000.8.17.0000")
        """
        return self._consulta_publica.cpopg(
            id_cnj, download_pecas=download_pecas, diretorio=diretorio, **kwargs
        )

    def vinculos(self, processos: str | Iterable[str], *, retomada: str | Path | None = None) -> pd.DataFrame:
        """Lista os processos ligados a cada número pelo campo "Processo referência" do PJe de 1º grau.

        É o fluxo do TRF5
        (:meth:`juscraper.courts._trf.base.TRFConsultaScraper.vinculos`): o
        detalhe do derivado leva ao principal, e a busca pelo campo, do
        principal aos derivados. A apelação e o agravo de instrumento, que
        ficam no 2º grau, não aparecem.

        Args:
            processos: Número CNJ ou coleção deles, com ou sem máscara.
            retomada: Pasta da coleta retomável, como no :meth:`cpopg`.

        Returns:
            Uma linha por vínculo, com ``situacao``, ``sentido``, ``tipo``,
                ``processo_vinculado``, ``id_vinculado``, ``classe``,
                ``relacao`` e ``motivo_falha``, como no TRF5; todo número
                pedido aparece. ``situacao`` nunca é ``sem_vinculo``, porque
                parte dos derivados não preenche o campo. O número que a
                consulta não tem sai com ``motivo_falha`` ``nao_encontrado``.

        Raises:
            TypeError: Quando ``processos`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            pydantic.ValidationError: Quando o número solto é inválido.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca.
            ColetaParcialError: Com ``retomada``, quando a coleta para com
                números sem consulta; ``.resultado`` traz a tabela da pasta.
            ExtraAusenteError: O WAF desafiou e o Playwright não está instalado.
            NavegadorIndisponivelError: Falta o Chromium ou uma biblioteca dele; a mensagem traz o comando que instala.

        Avisos:
            ``UserWarning``: a busca não mostrou todos os derivados, nem
                dividida por data de autuação; o número sai também com uma linha
                ``nao_informado``, sem ``motivo_falha``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpe = jus.scraper("tjpe")
            >>> df = tjpe.vinculos("0000700-22.2024.8.17.3320")
            >>> df[["situacao", "sentido", "processo_vinculado", "classe"]]
        """
        return self._consulta_publica.vinculos(processos, retomada=retomada)

    def cjsg_parse(self, raw_pages: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjsg_download`.

        Args:
            raw_pages: Lista de :meth:`cjsg_download`, ou a pasta de ``retomada``.

        Returns:
            Uma linha por decisão, como em :meth:`cjsg`.

        Raises:
            PaginaInesperadaError: Página sem a lista de decisões.
        """
        tabela_da_retomada = _pagination.tabela_da_retomada
        return tabela_da_retomada(raw_pages, _parse_mod.cjsg_parse, tribunal="TJPE", metodo="cjsg")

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
        """Busca acórdãos no TJPE; decisões monocráticas, só com ``tipo_decisao``.

        Vêm as decisões do 2º grau e das turmas recursais, e ``instancia`` diz de
        quem é cada uma. ``tipo_decisao="todos"`` traz os dois tipos.

        Args:
            pesquisa: Termo livre, até 100 caracteres, com os operadores do
                portal (``E``, ``OU``, ``NAO``, ``PROX``, aspas e ``*``).
                Palavras soltas trazem as decisões com todas elas; aspas buscam
                a frase exata.
            paginas: Páginas 1-based, de 100 decisões; ``None`` baixa todas. A
                página além da 100 (o teto de 10.000 decisões) levanta
                ``ValueError`` antes da requisição.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJPE) de :class:`InputCJSGTJPE`.

        ``relator``, ``classe`` e ``assunto`` seguem a regra dos [filtros pelo
        nome da opção](../api-conventions.md#filtros-pelo-nome-da-opcao), na
        lista do formulário, conferida antes da busca: fora dela, a API
        responderia zero decisões sem erro. Cada lista é lida na primeira busca
        que a usa e guardada na instância do raspador, sem validade: para a
        lista nova, crie outro raspador. Com ``paginas=None`` e
        ``auto_chunk``, a busca que chega ao teto é dividida por data de
        julgamento, a partir de 01/01/1979 sem data inicial; o dia que sozinho
        chega ao teto vem até 10.000 decisões.
        Com ``auto_chunk=False``, a coleta para no teto, com aviso.

        Raises:
            TypeError: Filtro desconhecido.
            ValueError: Página além da 100, ou ``relator``, ``classe`` ou
                ``assunto`` fora da lista do formulário ou ambíguo nela.
            ValidationError: Filtro inválido, ``pesquisa`` com mais de 100
                caracteres, ou busca sem ``pesquisa``, ``relator``, ``classe``,
                ``assunto``, ``numero_processo`` nem data de julgamento.
            PaginaInesperadaError: Página sem ``X-Total-Count`` ou, dentro do
                total, vazia, incompleta ou repetida.
            ColetaParcialError: Falha depois de outra página baixada, também na
                divisão por data, ou segunda decisão que falha na mesma página.
                ``resultado`` traz as linhas lidas, e a mensagem diz o que pedir
                de novo.

        Avisos:
            ``UserWarning``: Busca no teto de 10.000 decisões, e decisão que a
            API não serve: a página dela vem uma decisão por vez, sem ela, e o
            aviso diz a posição.

        Returns:
            Uma linha por decisão. ``processo`` é o NPU ou, sem ele, o número
                antigo, e ``id_documento`` é a chave da API. O texto
                inteiro sai em ``acordao`` nos acórdãos e em ``decisao`` nas
                monocráticas. Nos acórdãos de processo físico
                (``meio_tramitacao="FISICO"``), ``decisao`` também vem, mas só com
                a certidão do julgamento ("À unanimidade de votos, negou-se
                provimento ao recurso..."); nos eletrônicos, vem vazia.
                ``ementa`` é ``None`` quando a API não a tem. As datas saem em ``date``, e a
                hora, quando a API a grava junto da data (em parte das
                decisões), em ``data_hora_julgamento`` e
                ``data_hora_publicacao`` (``datetime``). ``instancia``, do nome
                do órgão, diz de quem é a decisão: ``"segundo_grau"`` ou
                ``"turma_recursal"``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpe = jus.scraper("tjpe")
            >>> df = tjpe.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="01/03/2025",
            ...                data_julgamento_fim="31/03/2025")
            >>> df = tjpe.cjsg("", numero_processo="0000051-51.2015.8.17.1290",
            ...                tipo_decisao="todos")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
