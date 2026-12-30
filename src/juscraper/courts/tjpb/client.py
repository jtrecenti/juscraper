"""Raspador do Tribunal de Justiça da Paraíba (TJPB)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import date
from functools import cached_property, partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.lacunas import LacunaDaBusca
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd, requests
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComCatalogos, ConstrutorComPastaMixin, sem_cpopg, sem_cposg
from juscraper.utils.lote import DownloadEmLote, baixar_do_cjsg
from juscraper.utils.pagination._chamada import Chamada, PastaDeRetomada

if TYPE_CHECKING:
    from juscraper.common import datas as _datas_mod
    from juscraper.core import anti_bot as _anti_bot
    from juscraper.core import download as _core_download
    from juscraper.utils import pagination as _pagination
    from juscraper.utils.pagination import Retomada

    from . import acordao as _acordao
    from . import download as _download_mod
    from . import parse as _parse_mod
    from . import schemas as _schemas_mod
    from .download import LidoDoPortal
    from .schemas import InputCJSGTJPB

    _CatalogosTJPB = CjsgComCatalogos[InputCJSGTJPB]
else:
    _datas_mod = modulo_sob_demanda("juscraper.common.datas")
    _anti_bot = modulo_sob_demanda("juscraper.core.anti_bot")
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _acordao = modulo_sob_demanda("juscraper.courts.tjpb.acordao")
    _download_mod = modulo_sob_demanda("juscraper.courts.tjpb.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjpb.parse")
    _schemas_mod = modulo_sob_demanda("juscraper.courts.tjpb.schemas")
    _CatalogosTJPB = CjsgComCatalogos

_PERFIL_ACORDAO = "acordao"

logger = logging.getLogger("juscraper.tjpb")

_LOTE_ACORDAOS = DownloadEmLote(
    colunas=("id_documento",),
    logger=logger,
    sinal_nao_encontrado="o portal não tem o inteiro teor do id_documento",
)


def _cjsg_download_tjpb(*args: Any, **kwargs: Any) -> list:
    return _download_mod.cjsg_download_manager(*args, **kwargs)


def _to_date(value: object, fallback: date) -> date:
    """A data do usuário como ``date``, para o pós-filtro local, por :func:`ler_data_usuario`.

    Devolve ``fallback`` quando a entrada é ``None``, vazia ou ilegível, para o
    ``DataFrame.between`` ficar aberto do lado que o usuário não informou.
    """
    return _datas_mod.ler_data_usuario(value) or fallback


def _na_janela_de_julgamento(df: pd.DataFrame, raw_inicio: object, raw_fim: object) -> pd.DataFrame:
    """As linhas com ``data_julgamento`` na janela pedida (o pós-filtro do ``cjsg``, também no parcial).

    Protege de linha fora da janela, que o portal já devolveu na busca com termo
    (refs #195). Os limites abertos (``date.min``/``date.max``) mantêm o filtro
    quando só um lado da janela foi passado. A busca sem termo não passa por
    aqui: o portal a filtra pela data do documento, e não por esta coluna
    (:func:`~juscraper.courts.tjpb.download.build_cjsg_payload`).
    """
    if df.empty or "data_julgamento" not in df.columns:
        return df
    mask = df["data_julgamento"].between(_to_date(raw_inicio, date.min), _to_date(raw_fim, date.max))
    return df[mask].reset_index(drop=True)


class TJPBScraper(ConstrutorComPastaMixin, _CatalogosTJPB):
    """Raspador do Tribunal de Justiça da Paraíba (TJPB).

    Usa a busca de jurisprudência do PJe em ``pje-jurisprudencia.tjpb.jus.br``,
    na mesma plataforma desenvolvida pelo TJRN (Laravel e Elasticsearch).
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJPB"
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJPB]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjpb.schemas:InputCJSGTJPB")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só acórdãos (`decisoes`), das turmas recursais, do Pleno e das câmaras, sem dizer de quem é cada "
        "um; `ementa` cortada em 500 caracteres",
        por_pagina="10",
        le_o_termo="Na ementa; todas as palavras, em qualquer ordem, também entre aspas",
        monocraticas=False,
        procura="ementa",
        padrao={"decisoes": False},
    )
    _cjsg_download = staticmethod(_cjsg_download_tjpb)
    LACUNAS_CJSG = (
        LacunaDaBusca(
            inicio=date(2026, 9, 1),
            fim=date(2026, 11, 30),
            medida_em=date(2026, 12, 29),
            texto="havia 436 acórdãos e 716 monocráticas de setembro a novembro de 2026, contra 13.416 e "
            "13.835 nos mesmos meses de 2025",
        ),
    )

    BASE_URL = "https://pje-jurisprudencia.tjpb.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "classes": RequestPolicy(timeout=30),
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
        _PERFIL_ACORDAO: RequestPolicy(timeout=60, expect_json=True),
    }

    @cached_property
    def _catalogos(self) -> LidoDoPortal:
        return _download_mod.LidoDoPortal()

    def _com_catalogos(
        self, baixar: Callable[..., list], *args: Any, **kwargs: Any
    ) -> Callable[[Retomada | None], list]:
        """A pausa é a da instância, e não a da busca: com o token guardado, a busca de uma página é um pedido só."""
        com_pausa = self.intervalo_entre_pedidos.em_cada(self.sleep_time, self._request_with_retry)
        return super()._com_catalogos(baixar, *args, **{"request_fn": com_pausa, **kwargs})

    def _baixar_cjsg(self, inp: InputCJSGTJPB, retomada: Retomada | None) -> list:
        baixar = super()._baixar_cjsg
        if inp.decisoes != "todas":
            return baixar(inp, retomada)
        # O portal só busca um tipo por vez.
        buscas = {
            "acordaos": inp.model_copy(update={"decisoes": False}),
            "monocraticas": inp.model_copy(update={"decisoes": True}),
        }
        return _pagination.baixar_em_sequencia(
            buscas, baixar, _parse_mod.cjsg_parse_manager, tribunal="TJPB", retomada=retomada
        )

    def _request_with_retry(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        kwargs.setdefault("on_response", partial(_anti_bot.conferir_desafio_cloudflare, tribunal="TJPB"))
        return super()._request_with_retry(method, url, **kwargs)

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
        """Busca acórdãos no TJPB; monocráticas, só com ``decisoes=True`` ou, junto dos acórdãos, ``decisoes="todas"``.

        Vêm as decisões das câmaras, do Pleno e das turmas recursais, e a tabela
        não diz de quem é cada uma. ``tipo_decisao`` diz se a linha é acórdão ou
        monocrática.

        Args:
            pesquisa: Termo livre, buscado na ementa. Palavras soltas trazem as
                decisões com todas elas, em qualquer ordem; as aspas não mudam
                isso, e o portal não busca a frase exata.
            paginas: Páginas 1-based, de 10 resultados; ``None`` baixa todas. O
                portal entrega só os 10.000 primeiros resultados. Com
                ``decisoes="todas"``, valem para cada uma das duas buscas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJPB) de :class:`InputCJSGTJPB`.

        O portal aplica ``data_julgamento_*`` a datas diferentes. Com
        ``pesquisa``, à da coluna ``data_julgamento``, a da ementa, que é a do
        acórdão do processo. Sem ``pesquisa``, à do próprio documento: vêm
        todos os acórdãos (ou, com ``decisoes=True``, todas as monocráticas) do
        período, com essa data em ``data_documento``, e
        ``data_julgamento`` pode ser de outro período ou vazia. Para tê-la, a
        busca sem ``pesquisa`` e com data é feita um dia por vez ou, com menos
        decisões que dias no período, com um pedido a mais por decisão. Com
        ``paginas`` explícito, para mais de um dia, ou ``auto_chunk=False``, não
        há pedido a mais, e ``data_documento`` sai vazia.

        Com ``paginas=None`` e ``auto_chunk``, a busca acima de 10.000 resultados é
        dividida pela data que o portal filtra, a partir de 01/01/1990 sem data
        inicial; a ordem por relevância vale dentro de cada janela, e o dia que
        sozinho passa do teto vem até o teto.

        Raises:
            InvalidJSONResponseError: Resposta sem JSON depois das tentativas do
                perfil ``"cjsg"``, ou JSON que não é objeto.
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página além da 1000, antes da requisição; ou, antes da busca,
                nome em ``id_orgao_julgador`` ou ``id_relator`` fora da lista do
                portal, com os mais parecidos, ou que vale para mais de um id.
            ColetaParcialError: Falha depois de outra página baixada;
                ``resultado`` traz o que foi baixado, e a mensagem, as páginas
                ou o intervalo que faltam.
            BotChallengeBlockedError: O Cloudflare do portal desafiou o pedido.

        Avisos:
            ``UserWarning``: ``id_classe``, ``id_orgao_julgador`` ou ``id_relator``
            fora da lista do portal, que custa um pedido na primeira busca que
            usa o órgão ou o relator; busca acima de 10.000 resultados, na primeira divisão
            por data ou, com ``auto_chunk=False``, ao parar no teto; e busca sem
            ``pesquisa`` e com data que pede mais de 100 requisições para trazer
            ``data_documento``.

        Returns:
            Uma linha por decisão, com ``processo``, ``ementa``,
                ``data_julgamento``, ``data_documento`` (só na busca sem
                ``pesquisa`` e com data), ``tipo_decisao`` (``"acordao"`` ou
                ``"monocratica"``, o tipo pedido na busca) e ``id_documento``, que
                :meth:`baixar_acordaos` recebe para trazer o texto inteiro. O
                portal corta a ``ementa`` em 500 caracteres, com "..." no fim.
                Nas monocráticas (``decisoes=True``) e em parte dos acórdãos,
                ``ementa`` e ``data_julgamento`` são as do acórdão do
                processo, e não as do documento da linha. ``instancia``, que
                nos outros tribunais diz se a decisão é do tribunal ou de uma
                turma recursal, sai sempre vazia: a busca traz as duas e não
                diz qual é qual.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpb = jus.scraper("tjpb")
            >>> df = tjpb.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
        """
        # Lookup passivo das datas para o post-filter local. Sem `pop`: o
        # pipeline em `cjsg_download` e quem as valida.
        raw_inicio = kwargs.get("data_julgamento_inicio")
        raw_fim = kwargs.get("data_julgamento_fim")

        def na_janela(tabela: pd.DataFrame) -> pd.DataFrame:
            if not (raw_inicio or raw_fim) or _download_mod.filtra_pela_data_do_documento(pesquisa):
                return tabela
            return _na_janela_de_julgamento(tabela, raw_inicio, raw_fim)

        try:
            brutos = self.cjsg_download(pesquisa, paginas, **kwargs)
        except ColetaParcialError as exc:
            exc.ajustar_resultado(na_janela)
            raise
        return na_janela(self.cjsg_parse(brutos))

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as respostas de :meth:`cjsg_download`, sem a conferência de datas de :meth:`cjsg`.

        Args:
            resultados_brutos: Lista de :meth:`cjsg_download`, ou a pasta de ``retomada``.

        Returns:
            Uma linha por decisão, como em :meth:`cjsg`.
        """
        tabela_da_retomada = _pagination.tabela_da_retomada
        return tabela_da_retomada(resultados_brutos, _parse_mod.cjsg_parse_manager, tribunal="TJPB", metodo="cjsg")

    def baixar_acordao(self, id_documento: str, diretorio: str | Path | None = None) -> str:
        """Baixa o inteiro teor de uma decisão da busca, acórdão ou monocrática, em HTML.

        É o texto que o portal mostra em "Inteiro Teor" ao abrir o resultado:
        ele o serve em HTML, e não em PDF. O arquivo sai em UTF-8, com o HTML
        como o portal o manda; o texto puro sai, por exemplo, com
        ``juscraper.common.texto.html_para_texto``.

        Um pedido por decisão, a ``sleep_time`` segundos ou mais do anterior.
        O arquivo que já está no destino volta sem pedido.

        Args:
            id_documento: Coluna ``id_documento`` do :meth:`cjsg`.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                HTML vai para ``<diretorio>/acordaos/<id_documento>-<crc>.html``;
                o CRC-32 do id separa os que só diferem na caixa das letras.

        Raises:
            EntradaInvalidaError: ``id_documento`` vazio ou fora da forma do
                portal; antes do pedido. Subclasse de ``ValueError``.
            DocumentoIndisponivelError: O portal não conhece o id, ou o
                registro dele vem sem o texto; nada é gravado.
            PaginaInesperadaError: Resposta sem o registro da decisão.
            InvalidJSONResponseError: Resposta sem JSON depois das tentativas do
                perfil ``"acordao"``, ou JSON que não é objeto.
            BotChallengeBlockedError: O Cloudflare do portal desafiou o pedido.

        Returns:
            Caminho do HTML gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpb = jus.scraper("tjpb")
            >>> df = tjpb.cjsg("dano moral", paginas=1)
            >>> caminho = tjpb.baixar_acordao(df["id_documento"].iloc[0])
        """
        codigo = _acordao.id_da_linha(id_documento)
        pasta = Path(diretorio if diretorio is not None else self.download_path) / "acordaos"

        def pedir() -> bytes:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resposta = self._request_with_retry("GET", _acordao.url_do_documento(codigo), perfil=_PERFIL_ACORDAO)
            return _acordao.html_do_documento(resposta, codigo).encode()

        return _core_download.baixar_arquivo(pasta / _acordao.nome_do_arquivo(codigo), pedir)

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
                rede de :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpb = jus.scraper("tjpb")
            >>> df = tjpb.cjsg("dano moral", paginas=1)
            >>> df = tjpb.baixar_acordaos(df, diretorio="tjpb", retomada="tjpb_acordaos")
        """
        inp = _schemas_mod.InputBaixarAcordaosTJPB(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_do_cjsg(
            self.baixar_acordao, inp, _LOTE_ACORDAOS, Chamada("TJPB", "TJPBScraper.baixar_acordaos")
        )
