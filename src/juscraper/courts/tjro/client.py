"""Raspador do Tribunal de Justiça de Rondônia (TJRO)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.sob_demanda import np, pd, requests
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComCatalogos, CjsgScraper, ConstrutorMixin, sem_cpopg, sem_cposg
from juscraper.schemas.cjsg import EscopoDoCjsg
from juscraper.utils.pagination.retomada import OpcoesDaPasta

from .download import CJSG_HEADERS, RESULTS_PER_PAGE, SITE_URL, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRO


class TJROScraper(ConstrutorMixin, CjsgComCatalogos[InputCJSGTJRO], CjsgScraper[InputCJSGTJRO]):
    """Raspador do Tribunal de Justiça de Rondônia (TJRO).

    Usa o backend do JURIS, sobre Elasticsearch, em ``juris-back.tjro.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJRO"
    INPUT_CJSG = InputCJSGTJRO
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Ementas e acórdãos de 2º grau e das turmas recursais (`tipo`), cada um numa linha: o acórdão "
        "inteiro sai em `inteiro_teor`, com `ementa` vazia",
        por_pagina="100",
        le_o_termo="Qualquer uma das palavras; `AND` exige todas, e aspas (ou `termo_exato`) buscam a frase exata. `E` "
        "não liga as palavras",
        monocraticas=False,
        uma_linha_por_decisao=False,
        palavras="qualquer",
        padrao={"tipo": ['EMENTA', 'ACÓRDÃO']},
    )
    _cjsg_parse = staticmethod(cjsg_parse_manager)
    _opcoes_da_pasta = OpcoesDaPasta(identidade={"tamanho_pagina": RESULTS_PER_PAGE})

    BASE_URL = SITE_URL  # a página do JURIS; a busca vai a ``download.BASE_URL``, no backend

    def _configure_session(self, session: requests.Session) -> None:
        """Os cabeçalhos da página do JURIS, sem os quais o WAF bloqueia a busca (ver ``CJSG_HEADERS``)."""
        session.headers.update(CJSG_HEADERS)

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60, expect_json=True),
    }

    _cjsg_download = staticmethod(cjsg_download_manager)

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
        """Busca ementas e acórdãos no TJRO; decisões monocráticas, sentenças e votos, só com ``tipo``.

        Args:
            pesquisa: Termo de busca livre. Palavras soltas trazem as decisões
                com qualquer uma delas; para exigir todas, ligue-as com ``AND``
                (``"dano AND moral"``); aspas buscam a frase exata, como
                ``termo_exato``. ``E`` não liga as palavras.
            paginas: Páginas 1-based, de 100 decisões; ``None`` baixa todas. O
                portal entrega só os 10.000 primeiros resultados.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJRO) de :class:`InputCJSGTJRO`.

        Com ``paginas=None`` e ``auto_chunk``, a busca com mais de 10.000
        resultados é dividida por data de julgamento, a partir de 01/01/1990 sem
        data inicial, com ``UserWarning`` na primeira divisão; a ordem por
        relevância vale dentro de cada janela, e a soma pode diferir do total
        inicial, porque o portal segue indexando. O dia que sozinho passa do
        teto vem até o teto, também com aviso. Com ``auto_chunk=False``, ``None``
        baixa as 100 primeiras páginas, com aviso.

        ``relator``, ``classe`` e os dois filtros de órgão são conferidos nas
        listas do formulário, lidas num pedido só, na primeira busca que usa um
        deles.

        Raises:
            BotChallengeBlockedError: O firewall serve a "Página Bloqueada" no
                lugar do JSON, sem nova tentativa. Ele também bloqueia por
                alguns minutos o IP que faz muitos pedidos seguidos; a mensagem
                diz o que fazer.
            InvalidJSONResponseError: Resposta sem JSON (corpo vazio ou HTML)
                depois das tentativas do perfil ``"cjsg"``, ou JSON que não é objeto.
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página além da 1.000, ou filtro fora da lista do
                formulário, com os mais parecidos, antes da busca.
            ColetaParcialError: Falha depois de outra página baixada, também na
                divisão por data; ``.resultado`` traz o que foi baixado, e a
                mensagem, o intervalo ou as páginas que faltam.

        O filtro ``tipo`` escolhe os documentos, cada um numa linha. O padrão,
        ``["EMENTA", "ACÓRDÃO"]``, traz a ementa e o acórdão inteiro de cada
        julgamento; ``tipo=["EMENTA"]`` traz só as ementas. ``DECISÃO``
        (monocrática), ``SENTENÇA`` e ``VOTO`` também trazem o documento
        inteiro.

        Returns:
            Uma linha por documento; ``id_documento`` é a chave dele no portal.
                A ementa sai em ``ementa``, só nas linhas do tipo ``EMENTA``;
                o documento inteiro dos outros tipos, do cabeçalho à
                assinatura, sai em ``inteiro_teor``, em texto puro.
                Os ids são numerados à parte em cada ``sistema_origem``.
                ``id_processo`` é o mesmo em todos os documentos do processo
                no sistema, e o ``id_documento_principal`` da ementa e do voto
                é o ``id_processo_documento`` do acórdão a que eles pertencem:
                ``ementas.merge(acordaos, left_on=["sistema_origem",
                "id_documento_principal"], right_on=["sistema_origem",
                "id_processo_documento"])`` põe cada ementa ao lado do seu
                acórdão. Os três ids são inteiros, e ``id_documento_principal``
                vem vazio (``<NA>``) nos demais tipos.
                O portal indexa algumas decisões duas vezes, com conteúdo igual:
                as linhas só diferem em ``id_documento`` e
                ``id_processo_documento``, e nenhuma é removida.
                ``data_publicacao`` só vem nos documentos do sistema antigo
                (``sistema_origem`` ``SDSG_ACORDAO`` e ``SDSG_DECISAO``): nos do
                PJe, o que inclui toda ementa, o portal não a informa, e ela
                sai vazia (``NaT``).
                A coluna ``instancia``, do nome do órgão, diz de quem é a
                decisão: ``"segundo_grau"`` ou ``"turma_recursal"``; sai vazia
                nas de 1º grau, como as sentenças. O filtro ``instancia`` é
                outra coisa, o ``grau_jurisdicao``, que vale 2 também nas
                turmas recursais.
                ``tipo_decisao``, tirada de ``tipo``, é ``"acordao"``,
                ``"monocratica"``, ``"sentenca"`` ou ``"decisao_primeiro_grau"``. As
                partes do julgamento, que o portal publica à parte, saem com
                ``"ementa"``, ``"voto"`` ou ``"relatorio"``: filtrar por
                ``"acordao"`` deixa uma linha por acórdão, sem a da ementa.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjro = jus.scraper("tjro")
            >>> df = tjro.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
            >>> ementas = tjro.cjsg("dano moral", paginas=1, tipo=["EMENTA"])
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
