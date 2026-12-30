"""Raspador do Tribunal de Justiça de Santa Catarina (TJSC)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.sob_demanda import np, pd
from juscraper.core.download import baixar_arquivo
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, ConstrutorComPastaMixin, sem_cpopg, sem_cposg
from juscraper.courts._eproc.busca import PERFIL_BUSCA
from juscraper.schemas.cjsg import EscopoDoCjsg
from juscraper.utils.lote import baixar_do_cjsg
from juscraper.utils.pagination import Chamada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.pagination.retomada import OpcoesDaPasta
from juscraper.utils.params import apply_input_pipeline_search

from .acordao import LOTE_ACORDAOS, PERFIL_ACORDAO, conteudo_do_documento, id_da_linha, url_do_documento
from .diario import PERFIL_DIARIO, POR_PAGINA, baixar_diario, tabela_do_diario
from .download import RESULTS_PER_PAGE, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputBaixarAcordaosTJSC, InputCJSGTJSC, InputListarDiarioTJSC


class TJSCScraper(ConstrutorComPastaMixin, CjsgScraper[InputCJSGTJSC]):
    """Raspador do Tribunal de Justiça de Santa Catarina (TJSC).

    Usa a busca de jurisprudência do eproc em ``eprocwebcon.tjsc.jus.br`` e a
    do Diário da Justiça eletrônico em ``busca.tjsc.jus.br``. Os perfis de
    ``politica`` são ``"cjsg"``, ``"acordao"`` e ``"diario"``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJSC"
    INPUT_CJSG = InputCJSGTJSC
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Todos os tipos, inclusive das turmas recursais (`segundo_grau`, `turmas_recursais`); na ementa, na "
        "prática, acórdãos (`buscar_em`)",
        por_pagina="500",
        le_o_termo="Na ementa; todas as palavras; aspas buscam a frase exata",
        monocraticas=False,
        monocraticas_sem_termo=True,
        procura="ementa",
        padrao={"buscar_em": "ementa"},
    )
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)
    _opcoes_da_pasta = OpcoesDaPasta(identidade={"tamanho_pagina": RESULTS_PER_PAGE})

    BASE_URL = "https://eprocwebcon.tjsc.jus.br"

    #: O portal derruba às vezes a conexão keep-alive reaproveitada. A busca é POST, que o ``HTTPScraper`` não
    #: repete sozinho nessa queda (#440); o perfil liga a nova tentativa. Também às vezes não responde: em 26/12/2026,
    #: 2 de cerca de 50 buscas ficaram 60 segundos em silêncio, e uma delas, repetida, veio em 0,7 s. A página de 500
    #: documentos do inteiro teor leva até 26 s (30/12/2026); o prazo de 120 s, o do TRF2 e do TRF4, é a folga.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        PERFIL_BUSCA: RequestPolicy(timeout=120, retry_on_timeout=True, retry_on_connection_error=True),
        PERFIL_ACORDAO: RequestPolicy(timeout=60),
        PERFIL_DIARIO: RequestPolicy(
            timeout=60, expect_json=True, retry_on_timeout=True, retry_on_connection_error=True
        ),
    }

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
        """Busca acórdãos no TJSC, pela ementa; as monocráticas e as sentenças com o termo, só com ``buscar_em``.

        Por padrão, o termo é procurado na ementa, e as monocráticas, as sentenças
        e os despachos quase nunca têm uma: a busca aceita todos os tipos, mas traz
        na prática só acórdãos, do tribunal e das turmas recursais. Em 24/12/2026,
        "direito" achava 0 sentenças na ementa e 77.583 no inteiro teor, com
        ``buscar_em="inteiro_teor"``. A busca com
        termo que os alcança avisa, com
        :class:`~juscraper.common.exceptions.TermoSoNaEmentaWarning`, salvo se a
        chamada escolhe ``buscar_em`` e não pede esses tipos.

        O portal só ordena pela data, e as decisões do mesmo dia trocam de lugar
        entre um pedido e outro: uma página pode repetir uma decisão de outra e
        deixar de fora uma terceira. A busca inteira (``paginas=None``) tira as
        repetidas e, se faltam decisões para o total, pede as páginas de novo, até
        completá-lo ou até quatro vezes. A busca de mais de 500 decisões é
        dividida por data de julgamento, e só o período com falta se repete; as
        decisões sem essa data, que o filtro ``data_julgamento_*`` não alcança,
        vêm das últimas páginas da busca sem datas.
        Com ``paginas``, a tabela sai como o portal a entrega; para achar as
        repetidas, compare ``id_jurisprudencia``.

        Args:
            pesquisa: Termo de busca livre, procurado no campo de
                ``buscar_em``. Palavras soltas trazem as decisões com todas
                elas; aspas buscam a frase exata.
            paginas: Páginas 1-based, de 500 decisões; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJSC) de :class:`InputCJSGTJSC`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página sem "N documentos encontrados", como depois de
                uma mudança do portal, também com ``paginas=1``.
            RuntimeError: O portal redireciona a busca (mudança de endereço).
            requests.ConnectionError: O portal derruba a conexão em todas as
                tentativas do perfil ``"cjsg"`` (ajustável com ``politica=``).
            requests.Timeout: O portal não responde em nenhuma delas.
            ColetaParcialError: A coleta para depois de alguma página baixada;
                ``resultado`` traz as que vieram.

        Avisos:
            ``TermoSoNaEmentaWarning``: Busca com termo na ementa que alcança
            tipos quase sempre sem ementa. Subclasse de ``UserWarning``, em
            ``juscraper.common.exceptions``.
            ``PrimeiroGrauDesdeNovembroWarning``: Busca de todos os tipos, no
            inteiro teor ou sem termo, que alcança novembro de 2026 em diante,
            quando o portal passou a trazer as decisões de varas e juizados.
            Subclasse de ``UserWarning``, em ``juscraper.courts.tjsc.exceptions``.
            ``UserWarning``: Registro sem número de processo (nem link nem texto
            ``<numero>/TJSC``), que sai com ``processo`` vazio; ou a busca
            inteira que, depois de repassar as páginas, ainda não soma o total; ou
            a coleta dividida de mais de 100 pedidos, com a dica da ``retomada``.

        Returns:
            Uma linha por decisão. O item só com a ``decisao`` a repete em
                ``ementa``, e ``classe`` sai sem o código do portal (``ApCiv -
                Apelação`` vira ``Apelação``). ``data_julgamento`` sai vazia
                quando o portal grava 01/01/1900 no lugar da que falta.
                ``tipo_documento`` traz o tipo como o portal o escreve;
                ``instancia``, tirada dele, é ``"segundo_grau"``,
                ``"turma_recursal"`` ou, nos documentos do primeiro grau, vazia;
                ``tipo_decisao``, também tirada dele, é ``"acordao"``,
                ``"monocratica"``, ``"sentenca"``, ``"decisao_presidencia"`` (da
                Vice-Presidência) e ``"decisao_primeiro_grau"``, as duas com os
                despachos, que o portal não separa, ou ``"termo_audiencia"``; e
                ``id_jurisprudencia``, o código que :meth:`baixar_acordaos`
                recebe. ``relator`` traz, nos documentos do primeiro grau, o
                magistrado que os assina. Nos acórdãos, ``decisao`` é só o parágrafo do
                resultado, e o texto inteiro vem por :meth:`baixar_acordaos`;
                nas monocráticas, nas sentenças e nos despachos, é o texto da
                decisão.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsc = jus.scraper("tjsc")
            >>> df = tjsc.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    def baixar_acordao(self, id_jurisprudencia: str, diretorio: str | Path | None = None) -> str:
        """Baixa o inteiro teor de um documento da busca, em HTML, como o portal o serve.

        O botão "Exibir inteiro teor do documento" leva a uma página HTML
        (ISO-8859-1), e não a um PDF. No acórdão do eproc, ela traz o
        relatório, o voto, a ementa com o acórdão e o extrato da ata. O arquivo
        é gravado como veio; o texto sai, por exemplo, com
        ``juscraper.common.texto.html_para_texto``. Serve a todos os tipos de
        documento, também às monocráticas e às sentenças.

        Um pedido por documento, a ``sleep_time`` segundos ou mais do anterior.
        O arquivo que já está no destino volta sem pedido.

        Args:
            id_jurisprudencia: Coluna ``id_jurisprudencia`` do :meth:`cjsg`, em
                texto: são até 30 dígitos, que um número arredonda.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                HTML vai para ``<diretorio>/acordaos/<id_jurisprudencia>.html``.

        Raises:
            EntradaInvalidaError: ``id_jurisprudencia`` vazio ou fora da forma
                do portal; antes do pedido. Subclasse de ``ValueError``.
            DocumentoIndisponivelError: O portal respondeu que o conteúdo não
                está disponível para visualização; nada é gravado.
            PaginaInesperadaError: O portal respondeu com outra página, como a
                de erro, que ele dá também ao id que não conhece.
            BotChallengeBlockedError: O portal pediu a verificação de segurança
                (CAPTCHA).

        Returns:
            Caminho do HTML gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsc = jus.scraper("tjsc")
            >>> df = tjsc.cjsg("dano moral", paginas=1)
            >>> caminho = tjsc.baixar_acordao(df["id_jurisprudencia"].iloc[0])
        """
        codigo = id_da_linha(id_jurisprudencia)
        destino = Path(diretorio if diretorio is not None else self.download_path) / "acordaos" / f"{codigo}.html"

        def pedir() -> bytes:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resposta = self._request_with_retry("GET", url_do_documento(codigo), perfil=PERFIL_ACORDAO)
            return conteudo_do_documento(resposta, codigo)

        return baixar_arquivo(destino, pedir)

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o inteiro teor de cada linha da busca, em HTML; ver :meth:`baixar_acordao`.

        Um pedido por linha, na ordem da tabela. A linha cujo arquivo já está
        em ``diretorio`` não faz pedido, e a falha de uma linha não interrompe
        o lote.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com a coluna
                ``id_jurisprudencia``. Ao ler a tabela de um CSV, use
                ``dtype={"id_jurisprudencia": str}``: como número, o id perde
                dígitos.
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
                portal diz que o conteúdo não está disponível),
                ``resposta_inesperada`` ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsc = jus.scraper("tjsc")
            >>> df = tjsc.cjsg("dano moral", paginas=1)
            >>> df = tjsc.baixar_acordaos(df, diretorio="tjsc", retomada="tjsc_acordaos")
        """
        inp = InputBaixarAcordaosTJSC(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_do_cjsg(self.baixar_acordao, inp, LOTE_ACORDAOS, Chamada("TJSC", "TJSCScraper.baixar_acordaos"))

    def listar_diario(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca no Diário da Justiça eletrônico do TJSC, desde 03/07/2006, com o texto de cada página.

        O resultado é a página do diário, e não o ato: a mesma página traz atos de
        vários processos, e um ato pode continuar na seguinte. O diário mudou de
        alcance: "intimação" achava 323.456 páginas de 2019, 29.520 de 2021 e
        6.353 de 2026 (28/12/2026), e a queda não quer dizer menos decisões. As
        comunicações recentes estão no ``listar_comunicacoes`` do ComunicaCNJ.

        O portal manda 20 páginas do diário por pedido, e não mais. Restrinja a
        busca pelo período, pela edição ou pelo caderno: sem termo nem filtro, ela
        traz o diário inteiro, em mais de 100 mil pedidos.

        Numa coleta grande, termine o período num dia que já passou. A edição que
        sai durante a coleta desloca os resultados: alguns se repetem, e os mais
        antigos podem faltar. Com ``retomada``, as páginas gravadas são pedidas de novo.

        O diário traz nomes de partes. Ele é público, mas a base com os nomes pede
        cuidado: guarde só o que a pesquisa precisa e retire os nomes do que for
        divulgar.

        Args:
            pesquisa: Palavras a procurar no texto da página, sem diferença de
                acento: as soltas têm de estar todas nela, e aspas buscam a frase
                exata. Serve também ao número do processo. ``None`` traz todas as
                páginas dos filtros.
            paginas: Páginas 1-based da busca, de 20 resultados; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputListarDiarioTJSC) de :class:`InputListarDiarioTJSC`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, como o caderno que não existe.
            ValueError: Data ilegível ou início depois do fim.
            InvalidJSONResponseError: Resposta que não é o JSON da busca.
            PaginaInesperadaError: Resposta sem a contagem, ou página dentro do
                total vazia ou repetida.
            ColetaParcialError: Falha depois de outra página lida; ``.resultado``
                traz o que veio.

        Returns:
            Uma linha por página do diário, da edição mais nova para a mais
                antiga: ``id_pagina``, ``edicao``, ``data_disponibilizacao`` (a
                impressa na edição; a publicação é o dia útil seguinte),
                ``data_hora_disponibilizacao`` (meia-noite nas edições antigas, em
                que o portal não guarda a hora), ``caderno``, ``pagina``, ``texto``
                e ``url``, o PDF da página. O texto vem de um PDF, e alguns títulos
                saem com as letras separadas ("Se gun da-fe i ra").

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsc = jus.scraper("tjsc")
            >>> df = tjsc.listar_diario('"voo cancelado"', data_disponibilizacao_inicio="01/01/2015",
            ...                         data_disponibilizacao_fim="31/12/2016")
            >>> edicao = tjsc.listar_diario(edicao=3074, caderno="Caderno Jurisdicional do Tribunal de Justiça")
        """
        filtros_que_fixam = ("data_disponibilizacao_inicio", "data_disponibilizacao_fim", "edicao")
        if kwargs.get("retomada") is not None and all(kwargs.get(filtro) is None for filtro in filtros_que_fixam):
            # Com o início, o pipeline fixa na pasta o fim aberto: a edição de amanhã não muda o total de hoje.
            kwargs["data_disponibilizacao_inicio"] = InputListarDiarioTJSC.PISO_DA_DATA
        inp = apply_input_pipeline_search(
            InputListarDiarioTJSC, "TJSCScraper.listar_diario()", pesquisa=pesquisa, paginas=paginas, kwargs=kwargs,
        )
        brutos = baixar_com_retomada(
            inp, tribunal="TJSC", metodo="listar_diario",
            baixar=lambda retomada: baixar_diario(
                inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time,
                intervalo=self.intervalo_entre_pedidos, retomada=retomada,
            ),
            opcoes=OpcoesDaPasta(identidade={"tamanho_pagina": POR_PAGINA}),
        )
        return tabela_da_retomada(brutos, tabela_do_diario, tribunal="TJSC", metodo="listar_diario")
