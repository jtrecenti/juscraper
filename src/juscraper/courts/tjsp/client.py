"""Main scraper for Tribunal de Justiça de São Paulo (TJSP)."""
from __future__ import annotations

import shutil
from collections.abc import Iterable, Mapping
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import MappingProxyType
from typing import Any, ClassVar, Literal, cast, overload

from juscraper.common.sob_demanda import np, pd

from ...common.avisos import avisar
from ...common.celula import texto_da_celula
from ...common.identidade import CAMPOS_RENOMEADOS
from ...core.http import STATUS_PASSAGEIROS, USER_AGENT_DO_JUSCRAPER, RequestPolicy
from ...schemas import InputVinculos
from ...schemas.cjsg import EscopoDoCjsg
from ...utils.consulta_padrao import Padronizar
from ...utils.lote import baixar_em_lote
from ...utils.pagination import Chamada
from ...utils.pagination.retomada import (
    Retomada,
    recusar_diretorio_com_retomada,
)
from ...utils.vinculos import avisar_falhas_dos_vinculos, coletar_nos_graus
from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.base import EsajSearchScraper
from .._esaj.cjpg import EsajCjpgScraper, trocar_data_do_cjpg
from .._esaj.classes import avisar_classe_sem_separar
from .._esaj.cpopg import EsajCpopgScraper
from .._esaj.download import HEADERS_DO_ESAJ, pasta_da_chamada
from .._esaj.falhas_processo import (
    NaRetomada,
    avisar_falhas_da_pasta,
    avisar_falhas_de_processo,
    motivos_da_pasta,
)
from .._esaj.forms import campos_comuns_cjsg, origens_selecionadas
from .._esaj.retomada import ler_pasta_do_esaj
from .._esaj.schemas import InputBaixarAcordaosEsaj, InputCJSGEsajBase
from .._esaj.vinculos_parse import vinculos_do_processo
from .cposg_download import baixar_cposg
from .cposg_parse import cposg_parse_manager, linhas_do_processo, tabela_vazia
from .eproc.acordao import LOTE_COM_EPROC
from .eproc.busca import INTERVALO_MINIMO_DO_EPROC
from .eproc.parse import Endpoint
from .eproc.raspador import ChamadaPublica, EprocTJSPMixin
from .exceptions import QueryTooLongError
from .padrao import padronizar_cposg
from .schemas import InputCJPGTJSP, InputCJSGTJSP, InputCPOSGTJSP
from .vinculos_cposg import linhas_das_paginas

HEADERS_DE_CHROME: Mapping[str, str] = MappingProxyType({
    **HEADERS_DO_ESAJ,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
    ),
})
"""Os headers de navegador dos pedidos do TJSP ao eSAJ (``cjsg``, documentos e árvores)."""


def _trocar_datas_da_fonte(kwargs: dict[str, Any], tribunal: str) -> None:
    """O nome antigo do filtro de data do ``cjpg`` do eSAJ, conforme ``fonte``; no eproc, ele é o nome certo.

    Com ``"ambos"``, ``data_julgamento_*`` sozinho valia para as duas fontes: vai também ao eSAJ, com aviso próprio.
    """
    fonte = kwargs.get("fonte", "esaj")
    if fonte == "esaj":
        trocar_data_do_cjpg(kwargs, tribunal)
    elif fonte == "ambos":
        nomes = CAMPOS_RENOMEADOS[tribunal, "cjpg"]
        do_esaj = {novo: kwargs[antigo] for antigo, novo in nomes.items() if kwargs.get(antigo) is not None}
        if do_esaj and all(kwargs.get(novo) is None for novo in nomes.values()):
            kwargs.update(do_esaj)
            avisar(
                f"{tribunal}: no cjpg com fonte='ambos', data_julgamento_* sozinho está deprecado e sai na 0.9.0: "
                "passe também data_disponibilizacao_*, com o mesmo período, para a mesma busca. O eSAJ filtra a data "
                "da disponibilização, e o eproc, a do julgamento.",
                DeprecationWarning,
            )


# Cada capacidade do eSAJ (cjpg, sentença, as duas rotas do acórdão) é uma base da família; o
# TJSP é o único que tem as quatro, e a soma passa de ``max-parents`` sem ser hierarquia funda.
class TJSPScraper(  # pylint: disable=too-many-ancestors
    EprocTJSPMixin, EsajCpopgScraper, EsajCjpgScraper, EsajAcordaoCjsgScraper, EsajAcordaoScraper,
):
    """Raspador principal do TJSP, pelas páginas do eSAJ e, no ``cjpg``, no ``cjsg`` e no acórdão, também pelo eproc.

    O inteiro teor do acórdão do eSAJ sai por duas rotas: ``baixar_acordao``, pelo
    ``cd_acordao`` do cjsg, num pedido (:mod:`juscraper.courts._esaj.acordao_cjsg`),
    e ``baixar_acordao_por_processo``, pela movimentação do processo, para quem
    só tem o número e a data de julgamento (:mod:`juscraper.courts._esaj.acordao`).
    O do eproc sai por ``baixar_acordao_eproc``, pelo ``id_jurisprudencia``
    (:mod:`juscraper.courts.tjsp.eproc.acordao`). ``baixar_acordaos`` escolhe entre
    o ``cd_acordao`` e o ``id_jurisprudencia`` pela ``fonte`` de cada linha.
    O ``fonte`` do ``cjpg`` e do ``cjsg`` escolhe o eSAJ, o eproc
    (:mod:`juscraper.courts.tjsp.eproc`) ou os dois.
    """

    BASE_URL = "https://esaj.tjsp.jus.br/"
    TRIBUNAL_NAME = "TJSP"
    CPOSG_PATH = "cposg/"
    FONTES_FORA_DO_ESAJ = frozenset({"eproc"})
    # Em 26/12/2026, oito decisões de quatro turmas, de três foros, de 2012 e 2025: nenhuma na consulta de 2º grau.
    TURMAS_RECURSAIS_NO_CPOSG = False
    #: Leva a saída do ``cpopg`` (do eSAJ) e do ``cposg`` ao formato comum de ``jus.cpopg`` e ``jus.cposg``.
    PADRAO_DA_CONSULTA: ClassVar[Mapping[str, Padronizar]] = {
        **EsajCpopgScraper.PADRAO_DA_CONSULTA, "cposg": padronizar_cposg,
    }
    INPUT_CJSG = InputCJSGTJSP
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só acórdãos, do 2º grau e do Colégio Recursal, só do eSAJ (`tipo_decisao`, `segundo_grau`, "
        "`turmas_recursais`, `fonte`)",
        por_pagina="20",
        le_o_termo="No acórdão e na ementa, até 120 caracteres; todas as palavras; aspas buscam a frase exata",
        monocraticas=False,
        procura="inteiro teor",
        padrao={"tipo_decisao": "acordao", "fonte": "esaj"},
    )
    INPUT_CJPG = InputCJPGTJSP
    # A busca do eproc só lê: repetir o POST que estourou o prazo ou perdeu a conexão não muda nada no portal.
    # O 403 dele é a recusa do firewall, que não passa em segundos: ``_resposta_do_eproc`` a repete minutos depois.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        **EsajSearchScraper.perfis_http,
        "eproc": RequestPolicy(
            timeout=(15, 180), base_backoff=INTERVALO_MINIMO_DO_EPROC, retryable_statuses=STATUS_PASSAGEIROS,
            retry_on_timeout=True, retry_on_connection_error=True,
        ),
    }
    # O eSAJ do TJSP responde diferente a quem não se apresenta como navegador; o eproc fecha a conexão
    # do User-Agent de navegador sem responder, e por isso leva o do juscraper, qualquer que seja o da sessão.
    headers_por_perfil: ClassVar[Mapping[str, Mapping[str, str]]] = dict.fromkeys(
        EsajSearchScraper.headers_por_perfil, HEADERS_DE_CHROME,
    ) | {"eproc": MappingProxyType({"User-Agent": USER_AGENT_DO_JUSCRAPER})}

    def __init__(
        self,
        *,
        download_path: str | None = None,
        sleep_time: float = 0.5,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador.

        Args:
            download_path: Pasta dos arquivos baixados; com ``None``, uma pasta
                temporária é criada no primeiro uso.
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 0,5. No eproc, o mínimo é de 3 s, um
                piso, e não um ritmo seguro: o portal bloqueia o IP por horas
                (ver "Coletas grandes no eproc do TJSP" na documentação).
            **kwargs: Demais opções de :class:`~juscraper.core.http.HTTPScraper`,
                como ``politica``; nome desconhecido levanta ``TypeError``.
        """
        super().__init__(
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )
        self.u_base = self.BASE_URL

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
        """Busca acórdãos no eSAJ do TJSP (CJSG); monocráticas, só com ``tipo_decisao``; as do eproc, só com ``fonte``.

        Com ``fonte="esaj"`` (o default), busca no eSAJ, como
        ``EsajSearchScraper.cjsg``, mas ``pesquisa`` aceita string vazia,
        para buscar só por filtros. Vêm as decisões do tribunal e as do
        Colégio Recursal (as turmas recursais dos juizados), na mesma busca, e
        a coluna ``instancia`` diz de quem é cada uma;
        ``turmas_recursais=False`` traz só as do tribunal, e
        ``segundo_grau=False``, só as das turmas. O eSAJ aceita até 1 ano entre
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
        31/03/2025 (a 21/07/2025, com ``turmas_recursais=False``), ou que não tem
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

        Os filtros ``assunto_eproc``, ``classe_eproc``,
        ``orgao_julgador_eproc`` e ``relator_eproc`` valem com
        ``fonte="eproc"`` e recebem o nome, e não o id, como no :meth:`cjpg`.

        Args:
            pesquisa: Termo livre buscado no acórdão e na ementa. Palavras
                soltas trazem as decisões com todas elas; aspas buscam a frase
                exata. Vazio, a busca vai só pelos filtros. Até 120 caracteres.
            paginas: Páginas 1-based; ``None`` baixa todas. Com ``"ambos"``,
                vale para cada fonte.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJSP) de :class:`InputCJSGTJSP`.
                Com ``"ambos"``, ``count_only`` soma as duas fontes, e
                ``retomada`` grava cada uma na sua subpasta, ``eproc`` e
                ``esaj``.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido, ou um
                filtro só do eSAJ vem com ``fonte="eproc"`` ou ``"ambos"``, ou um
                só do eproc com ``fonte="esaj"`` ou ``"ambos"``.
            ValueError: No eSAJ, quando o intervalo de julgamento passa de 1
                ano com ``paginas`` (fora de ``count_only``) ou com
                ``auto_chunk=False``; com ``fonte="eproc"`` ou ``"ambos"``,
                quando ``paginas`` passa da página 1, ou quando um filtro
                ``*_eproc`` não existe na busca.
            BotChallengeBlockedError: Quando o eproc recusa o pedido duas
                vezes, com 5 minutos entre elas: o IP está bloqueado. Depois
                de baixada alguma parte, sai como ``ColetaParcialError``.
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
                ``data_julgamento``, ``relator``, ``orgao_julgador``,
                ``classe``, ``instancia`` (``"segundo_grau"`` ou
                ``"turma_recursal"``) e ``tipo_decisao`` (``"acordao"`` ou
                ``"monocratica"``), mais ``cd_acordao``, ``classe_assunto`` e
                ``assunto`` nas linhas do eSAJ e
                ``id_jurisprudencia``, ``tipo_documento``,
                ``relator_para_acordao`` e ``decisao`` nas do eproc), com
                ``fonte`` dizendo de onde veio cada linha; ``int`` com o
                total de resultados quando ``count_only=True``. Nas linhas do
                eSAJ, ``classe`` e ``assunto`` separam o ``classe_assunto``
                pela lista de classes do portal (a classe e o assunto também
                podem ter barra); onde ela não diz onde a classe termina, os
                dois ficam vazios, e um ``UserWarning`` diz em quantas linhas.
                Nas linhas do
                eproc, ``processo`` é o CNJ sem o sufixo ``/TJSP``,
                ``classe``, o nome da classe sem a sigla, e
                ``tipo_documento``, ``"Acórdão"`` ou ``"Decisão monocrática"``.
                Nelas, ``decisao`` traz a decisão inteira nas monocráticas, que
                não têm ementa, e só o resultado do julgamento nos acórdãos
                ("decidiu, por unanimidade, negar provimento..."): o relatório
                e o voto não vêm na busca, e saem pelo :meth:`baixar_acordaos`.
                As datas vêm em ``date`` nas duas fontes; a que falta, e a que o
                eSAJ grava como 30/12/1899 no lugar dela, sai vazia (``NaT``).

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

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o inteiro teor de cada linha do cjsg, acórdão ou monocrática, do eSAJ ou do eproc.

        A coluna ``fonte``, que o :meth:`cjsg` preenche, escolhe a rota de cada
        linha: ``"eproc"`` vai pelo :meth:`baixar_acordao_eproc`, que grava um
        HTML; as demais, e a tabela sem a coluna, pelo :meth:`baixar_acordao`,
        que grava um PDF. Um pedido por linha, na ordem da tabela, a 3 s ou mais
        do anterior nas do eproc.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com ``cd_acordao`` e
                ``cd_foro`` nas linhas do eSAJ e ``id_jurisprudencia`` e
                ``fonte`` nas do eproc. Ao ler a tabela de um CSV, use
                ``dtype={"id_jurisprudencia": str}``: como número, o id perde
                dígitos.
            diretorio: Pasta de destino. Default :attr:`download_path`.
            retomada: Pasta da coleta retomável. Com ela, cada linha vai para a
                pasta assim que baixada, e repetir a chamada com a mesma tabela e
                a mesma pasta baixa só as que faltam, que falharam por motivo
                passageiro ou cujo arquivo não está mais no caminho gravado. A
                pasta com outra tabela levanta ``PastaRecusadaError`` antes de
                qualquer pedido. Ver ``docs/api-conventions.md`` > "Coleta retomável".

        Raises:
            pydantic.ValidationError: ``cjsg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            ValueError: Tabela sem as colunas da rota de alguma linha.

        Returns:
            As linhas de entrada com ``caminho_acordao`` (``None`` quando
                falhou) e ``motivo_falha``: ``entrada_invalida``, ``nao_pdf`` (no
                eSAJ), ``resposta_inesperada`` (no eproc, também para o id que o
                portal não conhece) ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`; as falhas saem
                também num único ``UserWarning`` ao fim. O primeiro
                ``bloqueio_anti_bot`` ou ``erro_de_gravacao`` encerra o lote, e
                as linhas seguintes, das duas fontes, saem com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.cjsg("usucapião", fonte="ambos", data_julgamento_inicio="01/12/2026",
            ...                data_julgamento_fim="01/12/2026")
            >>> df = tjsp.baixar_acordaos(df, diretorio="acordaos")
        """
        inp = InputBaixarAcordaosEsaj(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        colunas = set(inp.cjsg.columns)

        def do_eproc(fonte: object) -> bool:
            return texto_da_celula(fonte) in self.FONTES_FORA_DO_ESAJ

        rotas = {do_eproc(fonte) for fonte in inp.cjsg.get("fonte", ())}
        if inp.cjsg.empty and "id_jurisprudencia" in colunas and "cd_acordao" not in colunas:
            rotas = {True}  # a busca do eproc sem resultado
        if True not in rotas:
            return super().baixar_acordaos(inp.cjsg, inp.diretorio, retomada=inp.retomada)
        lote = LOTE_COM_EPROC
        if False in rotas:
            lote = replace(lote, colunas=(*lote.colunas, "cd_acordao", "cd_foro"), opcionais=("fonte",))
        return baixar_em_lote(
            inp.cjsg,
            lambda linha: (
                self.baixar_acordao_eproc(linha.id_jurisprudencia, inp.diretorio)
                if do_eproc(linha.fonte)
                else self.baixar_acordao(linha.cd_acordao, linha.cd_foro, inp.diretorio)
            ),
            lote,
            Chamada(self.tribunal_name, f"{type(self).__name__}.baixar_acordaos"),
            inp=inp,
        )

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
        O download do eproc que para no meio pode deixar na pasta parte de um
        dia, do qual faltam decisões.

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
        return self._baixar_por_fonte(self._busca_cjsg(), chamada, super().cjsg_download)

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
        tabela = self._ler_por_fonte("cjsg", path, self._cjsg_parse)
        avisar_classe_sem_separar(tabela, self.tribunal_name)
        return tabela

    def _build_cjsg_body(self, inp: InputCJSGEsajBase) -> dict:
        """Corpo do POST de ``cjsg/resultadoCompleta.do`` no TJSP.

        Diverge do corpo do eSAJ-puro
        (:func:`juscraper.courts._esaj.forms.build_cjsg_form_body`) em dois
        pontos:

        - Não envia ``conversationId``: o formulário do TJSP traz o input vazio, e a
          página de ``trocaDePagina.do`` não o devolve, então não há valor a repassar
          na paginação (conferido ao vivo em 16/11/2026).
        - Não envia ``dados.dtPublicacaoInicio/Fim``: o formulário do TJSP só
          filtra por julgamento.

        ``tests/fixtures/capture/_util.py::make_tjsp_cjsg_body`` espelha esta
        saída para os contratos offline conferirem o payload.
        """
        tjsp = cast(InputCJSGTJSP, inp)
        return {
            **campos_comuns_cjsg(tjsp),
            "dados.ordenacao": "dtPublicacao",
            "dados.origensSelecionadas": origens_selecionadas(tjsp),
            "tipoDecisaoSelecionados": "A" if tjsp.tipo_decisao == "acordao" else "D",
        }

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

        Cada fonte filtra a sua data. No eSAJ, ``data_disponibilizacao_*`` vai
        à data em que a sentença foi disponibilizada (a coluna
        ``data_disponibilizacao``), a única que ele dá, e que pode vir dias
        depois da data em que ela foi dada. No eproc, ``data_julgamento_*`` vai
        à do julgamento. Com ``fonte="ambos"``, passe as duas. No eSAJ,
        ``data_julgamento_*`` é o nome antigo do filtro: faz a mesma busca, com
        ``DeprecationWarning``, e sai na 0.9.0.

        Com ``fonte="esaj"`` (o default), busca no eSAJ, como
        ``EsajCjpgScraper.cjpg``. O eSAJ aceita até 1 ano entre
        ``data_disponibilizacao_inicio`` e ``data_disponibilizacao_fim``; com
        ``auto_chunk`` (o default), o intervalo maior é dividido em janelas.

        No eSAJ, a busca sem resultados é repetida depois de 10 s, porque o
        portal às vezes responde zero a uma busca que tem decisões. O zero falso
        medido demora cerca de 30 s: enquanto a resposta vem demorada, a busca é
        repetida outras vezes, com pausas que somam até 190 s, em cada ano da
        busca dividida. Um
        :class:`~juscraper.courts._esaj.exceptions.BuscaVaziaRepetidaWarning`
        avisa no começo, e ``tentativas_no_zero`` muda o número de consultas.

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

        Com ``fonte="eproc"``, os filtros ``assunto_eproc``, ``classe_eproc``,
        ``vara_eproc`` e ``relator_eproc`` recebem um nome ou uma lista, e
        ``tipo_decisao="sentenca"`` deixa só as sentenças. O nome é conferido
        nas listas que a própria busca traz, num pedido a mais, e o que não
        tem nenhuma decisão nela levanta ``ValueError`` com os mais parecidos.
        :meth:`listar_facetas_eproc` mostra os nomes que existem, com as
        contagens: o mesmo tema costuma ter vários.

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
                só do eSAJ vem com ``fonte="eproc"`` ou ``"ambos"``, um só do
                eproc com ``fonte="esaj"`` ou ``"ambos"``, a data de uma fonte
                só com ``"ambos"``, ou sem termo nem
                filtro: o eSAJ recusa a busca com "Preencha ao menos um campo
                de pesquisa.".
            ValueError: No eSAJ, quando o intervalo de datas passa de 1
                ano com ``paginas`` (fora de ``count_only``) ou com
                ``auto_chunk=False``; com ``fonte="eproc"`` ou ``"ambos"``,
                quando ``paginas`` passa da página 1, ou quando um filtro
                ``*_eproc`` não existe na busca. No eSAJ, também quando vêm
                ``data_julgamento_*``, o nome antigo, e ``data_disponibilizacao_*``.
            BotChallengeBlockedError: Quando o eproc recusa o pedido duas
                vezes, com 5 minutos entre elas: o IP está bloqueado. Depois
                de baixada alguma parte, sai como ``ColetaParcialError``.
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
                ``processo``, ``classe``, ``relator``, ``orgao_julgador`` e
                ``inteiro_teor``, a sentença inteira, nas duas fontes; ``cd_processo``, ``assunto``,
                ``comarca``, ``foro`` e ``data_disponibilizacao`` nas do eSAJ;
                ``id_jurisprudencia``, ``tipo_documento``,
                ``data_julgamento`` e ``data_publicacao`` nas do eproc), com
                ``fonte`` dizendo de onde veio cada linha; ``int`` com o
                total de resultados quando ``count_only=True``. Nas linhas do
                eproc, como nas do eSAJ, ``orgao_julgador`` é a vara e
                ``relator``, o magistrado. As datas vêm em ``date``; a que
                falta, e a ``data_disponibilizacao`` que o eSAJ grava como
                30/12/1899 no lugar dela, sai vazia (``NaT``).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.cjpg("dano moral", paginas=range(1, 3), vara="1-1-1")
            >>> # As duas fontes, num dia:
            >>> df = tjsp.cjpg("dano moral", fonte="ambos",
            ...                data_disponibilizacao_inicio="25/11/2026",
            ...                data_disponibilizacao_fim="25/11/2026",
            ...                data_julgamento_inicio="25/11/2026",
            ...                data_julgamento_fim="25/11/2026")
            >>> n = tjsp.cjpg("dano moral", fonte="eproc", count_only=True)
            >>> # No eproc, só as sentenças de alguns assuntos:
            >>> df = tjsp.cjpg('"dano moral" ou "danos morais"', fonte="eproc", tipo_decisao="sentenca",
            ...                assunto_eproc=["Inclusão Indevida em Cadastro de Inadimplentes",
            ...                               "Inclusão Indevida em Cadastro de Inadimplentes (Direito Civil)"],
            ...                data_julgamento_inicio="01/11/2026", data_julgamento_fim="30/11/2026")
        """
        _trocar_datas_da_fonte(kwargs, self.tribunal_name)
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
        O download do eproc que para no meio pode deixar na pasta parte de um
        dia, do qual faltam decisões.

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
            ValueError: Antes de qualquer pedido, quando ``diretorio`` e
                ``retomada`` vêm juntos ou, no eSAJ, ``data_julgamento_*``, o
                nome antigo, com ``data_disponibilizacao_*``.
        """
        _trocar_datas_da_fonte(kwargs, self.tribunal_name)
        chamada = ChamadaPublica(pesquisa, paginas, diretorio, kwargs)
        return self._baixar_por_fonte(self._busca_cjpg(), chamada, super().cjpg_download)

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

    # --- cposg ----------------------------------------------------------

    def cposg(self, id_cnj: str | Iterable[str], *, retomada: str | Path | None = None) -> pd.DataFrame:
        """Consulta processos de segundo grau pelo número CNJ.

        Baixa numa pasta nova de :attr:`download_path`
        (``cposg_composto/<data>_<sufixo>``) e, ao terminar, apaga só ela: o
        que um ``cposg_download`` anterior ou o usuário deixou ali não é lido
        nem apagado.

        Args:
            id_cnj: Número CNJ ou coleção deles, como no :meth:`cpopg`.
            retomada: Pasta da coleta retomável, como no :meth:`cpopg`.

        Raises:
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra
                execução, antes de qualquer pedido. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando a coleta para com
                processo gravado; ``.resultado`` traz a tabela da pasta.

        Returns:
            Uma linha por processo que a busca de cada número lista: a
                apelação e cada incidente dela (embargos de declaração,
                agravo interno) saem em linhas próprias, com o mesmo
                ``id_cnj``, o número pedido. ``cd_processo``, o código do
                processo no eSAJ, distingue as linhas; antes de um ``merge``
                pelo número, escolha a linha de cada um, pela ``classe``, por
                exemplo. Todo número pedido aparece, e só ele. ``processo`` é
                o número da página (``None`` na célula vazia), igual ao
                pedido salvo no incidente cujo cabeçalho não o traz e no
                recurso de número próprio. Vêm ainda os dados do processo
                (``data`` em ``date`` nas listas ``movimentacoes`` e
                ``decisoes``) e ``motivo_falha``: ``None`` no processo
                lido; no que falhou, os motivos do :meth:`cpopg`, em que
                ``nao_encontrado`` quer dizer que a consulta de 2º grau não
                mostra o número. As falhas saem num único ``UserWarning``. Com
                ``retomada``, a tabela da pasta, na ordem de ``id_cnj``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.cposg("0000000-00.0000.0.00.0000")
        """
        inp = InputCPOSGTJSP.model_validate({"id_cnj": id_cnj, "retomada": retomada})
        ids = inp.id_cnj
        if inp.retomada is not None:
            tabela = self.cposg_parse(self._cposg_na_retomada(inp))
            avisar_falhas_da_pasta(tabela, "processo", "TJSPScraper.cposg", "Eles saem no DataFrame")
            return tabela
        # Lote vazio: nada foi pedido, e o parse da pasta sem processo levantaria.
        if not ids:
            return tabela_vazia()
        with pasta_da_chamada(self.download_path, "cposg_composto") as pasta:
            # Como no cpopg: o parse lê as falhas do download e avisa uma vez só.
            self._baixar_cposg(ids, str(pasta))
            result = cposg_parse_manager(str(pasta), metodo="TJSPScraper.cposg", pedidos=ids)
        shutil.rmtree(pasta)
        return result

    def cposg_download(
        self,
        id_cnj: str | Iterable[str],
        *,
        diretorio: str | Path | None = None,
        retomada: str | Path | None = None,
    ) -> dict[str, str] | str:
        """Baixa as páginas HTML do CPOSG.

        Args:
            id_cnj: Número CNJ ou coleção deles, como no :meth:`cpopg`.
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
            TypeError: Quando ``id_cnj`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            ValueError: Quando ``diretorio`` e ``retomada`` vêm juntos, antes de
                qualquer pedido.
        """
        inp = InputCPOSGTJSP.model_validate({"id_cnj": id_cnj, "retomada": retomada})
        if inp.retomada is not None:
            recusar_diretorio_com_retomada(diretorio, inp.retomada)
            # Os motivos saem do índice, sem ler a tabela: no cposg, são os das linhas dela.
            motivos: dict[str, str] = {}
            pasta = self._cposg_na_retomada(inp, motivos)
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
        self, ids: list, pasta: str, *, na_retomada: NaRetomada | None = None, baixar_movimentacoes: bool = True,
    ) -> dict[str, str]:
        """Download do cposg sem o aviso, que fica com quem chama: ``cposg_download`` ou o parse do ``cposg``."""
        return baixar_cposg(self, ids, pasta, na_retomada=na_retomada, baixar_movimentacoes=baixar_movimentacoes)

    def _cposg_na_retomada(self, inp: InputCPOSGTJSP, motivos: dict[str, str] | None = None) -> str:
        """O lote do cposg com a pasta de ``inp.retomada`` (:meth:`_na_retomada`): a linha de cada processo.

        Em ``motivos``, quando dado, entram os de :func:`~juscraper.courts._esaj.falhas_processo.motivos_da_pasta`,
        lidos antes de a pasta fechar.
        """

        def baixar(raiz: str, retomada: Retomada | None) -> None:
            na_retomada = None if retomada is None else NaRetomada(retomada, linhas_do_processo)
            self._baixar_cposg(inp.id_cnj, raiz, na_retomada=na_retomada)
            if motivos is not None and retomada is not None:
                motivos.update(motivos_da_pasta(retomada, inp.id_cnj))

        return self._na_retomada(inp, self.download_path, "cposg", baixar)

    def cposg_parse(self, path: str | Path) -> pd.DataFrame:
        """Lê os arquivos HTML baixados por :meth:`cposg_download`.

        Com a coluna ``motivo_falha``, como no :meth:`cposg`: o arquivo que não
        pode ser lido e o processo que :meth:`cposg_download` não baixou nessa
        pasta saem numa linha com o motivo, e as falhas, num ``UserWarning``.
        A pasta de ``retomada`` se lê sem aviso, que sai no download.

        Args:
            path: Arquivo HTML de um processo, pasta do download (ou a
                subpasta ``cposg`` dela), ou a pasta de ``retomada``.

        Returns:
            Uma linha por arquivo, com ``processo``, ``id_cnj`` (o número da
                pasta do arquivo, ``None`` no arquivo fora dela),
                ``cd_processo`` (o código do nome do arquivo, ``None`` no
                arquivo com outro nome e na pasta de ``retomada`` gravada
                antes desta coluna), os dados do processo e
                ``motivo_falha``.

        Raises:
            FileNotFoundError: Quando ``path`` não existe.
            ValueError: Quando a pasta não tem arquivo de processo nem falha
                de download registrada, como no :meth:`cpopg_parse`.
        """
        return ler_pasta_do_esaj(
            path,
            lambda _: tabela_vazia(),
            lambda pasta: cposg_parse_manager(str(pasta)),
            tribunal=self.TRIBUNAL_NAME,
            metodo="cposg",
        ).reindex(columns=tabela_vazia().columns)  # a pasta gravada antes de uma coluna existir a traz vazia

    # --- vinculos -------------------------------------------------------

    def vinculos(
        self,
        processos: str | Iterable[str],
        *,
        retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Lista os processos ligados a cada número: recursos, cumprimentos de sentença, principal e apensos.

        Consulta cada número nos dois graus, e ``fonte`` diz de qual veio a
        linha: a página de 1º grau (``cpopg``) traz os cumprimentos de sentença
        e os incidentes; a de 2º grau (``cposg``), a apelação, que tem o mesmo
        número, o agravo de instrumento, que tem número próprio, e, a partir do
        agravo, o processo principal. Nada é inferido por partes ou assunto.
        Segue um nível só: os embargos de declaração de um agravo saem quando o
        número pedido é o do agravo. As movimentações não são baixadas.

        Args:
            processos: Número CNJ ou coleção deles, como no :meth:`cpopg`.
            retomada: Pasta da coleta retomável, como no :meth:`cpopg`, com uma
                subpasta por consulta, ``cpopg`` e ``cposg``: a chamada
                repetida consulta de novo só o grau que falhou.

        Raises:
            TypeError: Quando ``processos`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            pydantic.ValidationError: Quando o número solto é inválido, antes
                de qualquer pedido.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra
                execução. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando o lote de um grau para
                com números sem consulta, ou, com ou sem ela, quando a segunda
                consulta para por um erro inesperado; ``.resultado`` traz as
                linhas dos dois graus já lidas.

        Returns:
            Uma linha por vínculo em cada ``fonte``, na ordem de ``processos``;
                a consulta sem vínculo sai numa linha só, e todo número pedido
                aparece nas duas. ``situacao`` é ``vinculado``;
                ``sem_vinculo``, quando a página declara que não há, o que
                vale só para a consulta de ``fonte`` (a de 1º grau pode dizer
                que não há recursos quando a de 2º traz o agravo); ou
                ``nao_informado``, quando a consulta não respondeu ou não tem o
                número (o motivo fica em ``motivo_falha``) ou a página não traz
                a seção. O número que só um dos graus tem sai no outro com
                ``nao_encontrado``: no ``cposg``, a consulta pública não mostra
                recurso, que pode não existir ou estar em segredo de justiça.
                ``sentido`` é o que o outro processo é para o pedido:
                ``derivado``, ``principal`` ou ``relacionado``, quando a página
                não diz qual é o principal. ``tipo`` é ``cumprimento``,
                ``recurso`` ou ``outro``, só pelo nome da classe.
                ``processo_vinculado`` é o número do outro processo: o mesmo do
                pedido na apelação; o antigo, sem o formato CNJ, quando a página
                de 2º grau só traz esse ("533.01.2009.010301-0"); vazio no
                incidente numerado ("Embargos de Declaração Cível - 50000").
                O código do eSAJ em ``id_vinculado`` separa os processos de
                mesmo número. ``classe``, ``relacao`` (o lugar da página) e
                ``data`` (a do recebimento ou do apensamento) são os da página.
                O processo citado em mais de um lugar da mesma fonte sai uma
                vez; o citado nas duas, uma em cada. As falhas saem também num
                ``UserWarning``, menos o ``nao_encontrado`` num grau só.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> df = tjsp.vinculos("0016674-44.2023.8.26.0100")
            >>> df[["fonte", "situacao", "processo_vinculado", "classe"]]
        """
        inp = InputVinculos.model_validate({"processos": processos, "retomada": retomada})
        tabela = coletar_nos_graus(inp, self._vinculos_da_consulta)
        avisar_falhas_dos_vinculos(tabela, self._rotulo("vinculos"))
        return tabela

    def _vinculos_da_consulta(self, inp: InputVinculos, grau: str) -> pd.DataFrame:
        """A tabela do :meth:`vinculos` com o que a consulta de ``grau`` traz, sem o aviso das falhas."""
        return self._vinculos_do_cpopg(inp) if grau == "cpopg" else self._vinculos_do_cposg(inp)

    def _vinculos_do_cposg(self, inp: InputVinculos) -> pd.DataFrame:
        """A tabela do :meth:`vinculos` com o que a consulta de 2º grau traz."""
        return self._vinculos_do_grau(
            inp, "cposg",
            partial(
                vinculos_do_processo, tribunal=self.TRIBUNAL_NAME, fonte="cposg", linhas_das_paginas=linhas_das_paginas,
            ),
            lambda pasta, na_retomada: self._baixar_cposg(
                inp.processos, pasta, na_retomada=na_retomada, baixar_movimentacoes=False,
            ),
        )


__all__ = ["QueryTooLongError", "TJSPScraper"]
