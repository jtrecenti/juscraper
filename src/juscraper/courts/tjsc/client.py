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
from juscraper.schemas.cjsg import EscopoDoCjsg
from juscraper.utils.lote import baixar_do_cjsg
from juscraper.utils.pagination import Chamada
from juscraper.utils.pagination.retomada import OpcoesDaPasta

from .acordao import LOTE_ACORDAOS, PERFIL_ACORDAO, conteudo_do_documento, id_da_linha, url_do_documento
from .download import PERFIL_CJSG, RESULTS_PER_PAGE, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputBaixarAcordaosTJSC, InputCJSGTJSC


class TJSCScraper(ConstrutorComPastaMixin, CjsgScraper[InputCJSGTJSC]):
    """Raspador do Tribunal de Justiça de Santa Catarina (TJSC).

    Usa a busca de jurisprudência do eproc em ``eprocwebcon.tjsc.jus.br``.
    Os perfis de ``politica`` são ``"cjsg"`` e ``"acordao"``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJSC"
    INPUT_CJSG = InputCJSGTJSC
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Todos os tipos, inclusive das turmas recursais (`segundo_grau`, `turmas_recursais`); na ementa, na "
        "prática, acórdãos (`buscar_em`)",
        por_pagina="100",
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
    #: 2 de cerca de 50 buscas ficaram 60 segundos em silêncio, e uma delas, repetida, veio em 0,7 s.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        PERFIL_CJSG: RequestPolicy(timeout=60, retry_on_timeout=True, retry_on_connection_error=True),
        PERFIL_ACORDAO: RequestPolicy(timeout=60),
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
            paginas: Páginas 1-based, de 100 decisões; ``None`` baixa todas.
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
