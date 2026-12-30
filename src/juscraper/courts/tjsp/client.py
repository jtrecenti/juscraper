"""Main scraper for Tribunal de Justiça de São Paulo (TJSP)."""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, ClassVar, Literal, cast, overload

from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd, valor_sob_demanda

from ...common.avisos import avisar
from ...common.celula import texto_da_celula
from ...common.contagem_previa import TotalDeResultados
from ...common.escopo import EscopoDoCjsg
from ...core.http import STATUS_PASSAGEIROS, RequestPolicy
from ...utils.lote import baixar_em_lote
from ...utils.pagination._chamada import Chamada
from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.base import EsajSearchScraper
from .._esaj.cjpg import EsajCjpgScraper, trocar_data_do_cjpg
from .._esaj.cposg import EsajCposgScraper
from .._esaj.outro_sistema import OutroSistema
from .eproc.acordao import LOTE_COM_EPROC
from .eproc.raspador import ChamadaPublica, EprocTJSPMixin
from .exceptions import QueryTooLongError

if TYPE_CHECKING:
    from ...common import identidade as _identidade
    from .._esaj import classes as _esaj_classes
    from .._esaj import forms as _esaj_forms
    from .._esaj import schemas as _esaj_schemas
    from .._esaj.schemas import InputCJSGEsajBase
    from .._esaj.vinculos_cposg import NumeroAntigo
    from .eproc.parse import Endpoint
    from .schemas import InputCJPGTJSP, InputCJSGTJSP
else:
    _identidade = modulo_sob_demanda("juscraper.common.identidade")
    _esaj_classes = modulo_sob_demanda("juscraper.courts._esaj.classes")
    _esaj_forms = modulo_sob_demanda("juscraper.courts._esaj.forms")
    _esaj_schemas = modulo_sob_demanda("juscraper.courts._esaj.schemas")

HEADERS_DE_CHROME: Mapping[str, str] = MappingProxyType({
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
    ),
})
"""Os headers de navegador dos pedidos do TJSP ao eSAJ (``cjsg``, documentos e árvores)."""

_INTERVALO_MINIMO_DO_EPROC = 3.0


def _numero_antigo_tjsp() -> NumeroAntigo:
    """Formato do número anterior ao CNJ no TJSP, montado sob demanda sem carregar ``vinculos_cposg``."""
    # O número antes do CNJ, com o foro, o ano e o sequencial (páginas de 25/12/2026): 071.01.2010.010815-1 é o
    # 0010815-91.2010.8.26.0071; 009.09.003747-0, o 0003747-19.2009.8.26.0009; e 583.00.2009.133836-6, do Foro
    # Central, o 0133836-51.2009.8.26.0100.
    numero_antigo_cls = import_module("juscraper.courts._esaj.vinculos_cposg").NumeroAntigo
    return cast(
        "NumeroAntigo",
        numero_antigo_cls(
            re.compile(r"(?P<foro>\d{3}\.(?:\d{2}\.)?)(?P<ano>\d{4}|\d{2})\.(?P<num>\d{6})\b"), {"583.00.": "0100"},
        ),
    )


def _headers_por_perfil_tjsp() -> Mapping[str, Mapping[str, str]]:
    """Headers por perfil do TJSP, montados no primeiro pedido para não ler ``importlib.metadata`` no import."""
    ua: str = import_module("juscraper.core.http").USER_AGENT_DO_JUSCRAPER
    return dict.fromkeys(EsajSearchScraper.perfis_http, HEADERS_DE_CHROME) | {
        "eproc": MappingProxyType({"User-Agent": ua}),
    }


def _trocar_datas_da_fonte(kwargs: dict[str, Any], tribunal: str) -> None:
    """O nome antigo do filtro de data do ``cjpg`` do eSAJ, conforme ``fonte``; no eproc, ele é o nome certo.

    Com ``"ambos"``, ``data_julgamento_*`` sozinho valia para as duas fontes: vai também ao eSAJ, com aviso próprio.
    """
    fonte = kwargs.get("fonte", "esaj")
    if fonte == "esaj":
        trocar_data_do_cjpg(kwargs, tribunal)
    elif fonte == "ambos":
        nomes = _identidade.CAMPOS_RENOMEADOS[tribunal, "cjpg"]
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
    EprocTJSPMixin, EsajCposgScraper, EsajCjpgScraper, EsajAcordaoCjsgScraper, EsajAcordaoScraper,
):
    """Raspador principal do TJSP, pelas páginas do eSAJ e, no ``cjpg``, no ``cjsg`` e no acórdão, também pelo eproc.

    O inteiro teor do acórdão sai por ``baixar_acordaos``, que escolhe pela ``fonte``
    de cada linha entre o ``cd_acordao`` do cjsg, no eSAJ
    (:mod:`juscraper.courts._esaj.acordao_cjsg`), e o ``id_jurisprudencia``, no eproc
    (:mod:`juscraper.courts.tjsp.eproc.acordao`). ``baixar_acordaos_por_processo``
    segue a movimentação do processo no eSAJ, para quem só tem o número e a data
    de julgamento (:mod:`juscraper.courts._esaj.acordao`).
    O ``fonte`` do ``cjpg`` e do ``cjsg`` escolhe o eSAJ, o eproc
    (:mod:`juscraper.courts.tjsp.eproc`) ou os dois.

    O ``cpopg`` e o ``cposg`` consultam só o eSAJ: o processo que nasceu no
    eproc sai ``nao_encontrado``, e o que foi levado para lá vem numa cópia
    parada no dia da mudança, com
    :class:`~juscraper.courts._esaj.exceptions.ProcessoEmOutroSistemaWarning`.
    """

    BASE_URL = "https://esaj.tjsp.jus.br/"
    TRIBUNAL_NAME = "TJSP"
    CPOSG_PATH = "cposg/"
    OUTRO_SISTEMA = OutroSistema("eproc", "Remetidos os autos em razão de migração para outro sistema")
    FONTES_FORA_DO_ESAJ = frozenset({"eproc"})
    # Em 26/12/2026, oito decisões de quatro turmas, de três foros, de 2012 e 2025: nenhuma na consulta de 2º grau.
    TURMAS_RECURSAIS_NO_CPOSG = False
    if TYPE_CHECKING:
        NUMERO_ANTIGO: ClassVar[NumeroAntigo | None]
        INPUT_CJSG: type[InputCJSGTJSP]
        INPUT_CJPG: type[InputCJPGTJSP]
    else:
        NUMERO_ANTIGO = valor_sob_demanda(_numero_antigo_tjsp)
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjsp.schemas:InputCJSGTJSP")
        INPUT_CJPG = atributo_sob_demanda("juscraper.courts.tjsp.schemas:InputCJPGTJSP")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só acórdãos, do 2º grau e do Colégio Recursal, só do eSAJ (`tipo_decisao`, `segundo_grau`, "
        "`turmas_recursais`, `fonte`)",
        por_pagina="20",
        le_o_termo="No acórdão e na ementa, até 120 caracteres; todas as palavras; aspas buscam a frase exata",
        monocraticas=False,
        procura="inteiro teor",
        padrao={"tipo_decisao": "acordao", "fonte": "esaj"},
    )
    # A busca do eproc só lê: repetir o POST que estourou o prazo ou perdeu a conexão não muda nada no portal.
    # O 403 dele é a recusa do firewall, que não passa em segundos: ``_resposta_do_eproc`` a repete minutos depois.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        **EsajSearchScraper.perfis_http,
        "eproc": RequestPolicy(
            timeout=(15, 180), base_backoff=_INTERVALO_MINIMO_DO_EPROC, retryable_statuses=STATUS_PASSAGEIROS,
            retry_on_timeout=True, retry_on_connection_error=True,
        ),
    }
    # O eSAJ do TJSP responde diferente a quem não se apresenta como navegador; o eproc fecha a conexão
    # do User-Agent de navegador sem responder, e por isso leva o do juscraper, qualquer que seja o da sessão.
    if TYPE_CHECKING:
        headers_por_perfil: ClassVar[Mapping[str, Mapping[str, str]]]
    else:
        headers_por_perfil = valor_sob_demanda(_headers_por_perfil_tjsp)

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
            sleep_time: Pausa mínima, em segundos, entre dois pedidos, também
                os de um mesmo processo. Default 0,5. No eproc, o mínimo é de 3 s, um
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
    ) -> TotalDeResultados: ...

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
    ) -> pd.DataFrame | TotalDeResultados: ...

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
    ) -> pd.DataFrame | TotalDeResultados:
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
        linha: ``"eproc"`` vai pelo ``id_jurisprudencia``, no eproc, que serve um
        HTML; as demais, e a tabela sem a coluna, pelo ``cd_acordao``, no eSAJ,
        que serve um PDF. Um pedido por linha, na ordem da tabela, a 3 s ou mais
        do anterior nas do eproc (``sleep_time``, se maior). A linha cujo arquivo
        já está em ``diretorio`` não faz pedido. Para uma decisão só, passe uma
        linha (``df.head(1)``).

        Nos acórdãos do eproc, o :meth:`cjsg` traz só a ementa e o resultado;
        aqui vêm também o relatório, os votos e, quando há, o extrato da ata. O
        portal entrega uma página HTML (ISO-8859-1), gravada como veio, com os
        nomes de pessoas físicas ocultados por ele; o texto sai, por exemplo,
        com ``juscraper.common.texto.html_para_texto``.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com ``cd_acordao`` e
                ``cd_foro`` nas linhas do eSAJ
                (``pd.DataFrame({"cd_acordao": [...], "cd_foro": [...]})``) e
                ``id_jurisprudencia`` e ``fonte`` nas do eproc
                (``pd.DataFrame({"id_jurisprudencia": [...], "fonte": "eproc"})``).
                O ``id_jurisprudencia`` tem 30 dígitos, que um número arredonda:
                ao ler a tabela de um CSV, use
                ``dtype={"id_jurisprudencia": str}``.
            diretorio: Pasta de destino. Default :attr:`download_path`. O
                arquivo vai para ``<diretorio>/acordaos/``: no eSAJ,
                ``<cd_acordao>.pdf`` ou, na decisão de turma recursal,
                ``<cd_acordao>_<cd_foro>.pdf``; no eproc, ``<id_jurisprudencia>.html``.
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
        inp = _esaj_schemas.InputBaixarAcordaosEsaj(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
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
                self._baixar_acordao_eproc(linha.id_jurisprudencia, inp.diretorio)
                if do_eproc(linha.fonte)
                else self._baixar_acordao(linha.cd_acordao, linha.cd_foro, inp.diretorio)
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
        _esaj_classes.avisar_classe_sem_separar(tabela, self.tribunal_name)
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
        tjsp = cast("InputCJSGTJSP", inp)
        return {
            **_esaj_forms.campos_comuns_cjsg(tjsp),
            "dados.ordenacao": "dtPublicacao",
            "dados.origensSelecionadas": _esaj_forms.origens_selecionadas(tjsp),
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
    ) -> TotalDeResultados: ...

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
    ) -> pd.DataFrame | TotalDeResultados: ...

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
    ) -> pd.DataFrame | TotalDeResultados:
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
                ``UserWarning``, como ``retomada``.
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


__all__ = ["QueryTooLongError", "TJSPScraper"]
