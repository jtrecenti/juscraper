"""Raspador do Tribunal de Justiça de Santa Catarina (TJSC)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, ClassVar

from juscraper.common.sob_demanda import np, pd
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.download import baixar_arquivo
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg
from juscraper.utils.lote import baixar_em_lote
from juscraper.utils.pagination import Chamada
from juscraper.utils.pagination.retomada import OpcoesDaPasta

from .acordao import LOTE_ACORDAOS, PERFIL_ACORDAO, conteudo_do_documento, id_da_linha, url_do_documento
from .download import PERFIL_CJSG, RESULTS_PER_PAGE, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputBaixarAcordaosTJSC, InputCJSGTJSC


class TJSCScraper(PastaDeDownloadMixin, CjsgScraper[InputCJSGTJSC]):
    """Raspador do Tribunal de Justiça de Santa Catarina (TJSC).

    Usa a busca de jurisprudência do eproc em ``eprocwebcon.tjsc.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJSC
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)
    _opcoes_da_pasta = OpcoesDaPasta(identidade={"tamanho_pagina": RESULTS_PER_PAGE})

    BASE_URL = "https://eprocwebcon.tjsc.jus.br"

    #: O portal derruba às vezes a conexão keep-alive reaproveitada. A busca é POST, que o ``HTTPScraper`` não
    #: repete sozinho nessa queda (#440); o perfil liga a nova tentativa.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        PERFIL_CJSG: RequestPolicy(timeout=60, retry_on_connection_error=True),
        PERFIL_ACORDAO: RequestPolicy(timeout=60),
    }

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Configura o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira e entre dois inteiros teores. Default 1.
            download_path: Pasta de :meth:`baixar_acordaos`. ``None`` usa um
                diretório temporário.
            politica: Ajustes dos perfis HTTP ``cjsg`` e ``acordao``.
        """
        super().__init__("TJSC", sleep_time=sleep_time, politica=politica)
        self.set_download_path(download_path)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJSC.

        O portal só ordena pela data, e as decisões do mesmo dia trocam de lugar
        entre um pedido e outro: uma página pode repetir uma decisão de outra e
        deixar de fora uma terceira. A busca inteira (``paginas=None``) tira as
        repetidas e, se faltam decisões para o total, pede todas as páginas de
        novo, até quatro vezes. Numa busca grande isso custa muitos pedidos:
        divida-a por ``data_julgamento_*``, e só o período com falta se repete.
        Com ``paginas``, a tabela sai como o portal a entrega; para achar as
        repetidas, compare ``id_jurisprudencia``.

        Args:
            pesquisa: Termo de busca livre, procurado no campo de ``buscar_em``.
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

        Avisos:
            ``UserWarning``: Registro sem número de processo (nem link nem texto
            ``<numero>/TJSC``), que sai com ``processo`` vazio; ou a busca
            inteira que, depois de repassar as páginas, ainda não soma o total.

        Returns:
            Uma linha por decisão. O item só com a ``decisao`` a repete em
                ``ementa``, e ``classe`` sai sem o código do portal (``ApCiv -
                Apelação`` vira ``Apelação``). ``data_julgamento`` sai vazia
                quando o portal grava 01/01/1900 no lugar da que falta.
                ``tipo_documento`` traz o tipo como o portal o escreve, e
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
        return baixar_em_lote(
            inp.cjsg,
            lambda linha: self.baixar_acordao(linha.id_jurisprudencia, inp.diretorio),
            LOTE_ACORDAOS,
            Chamada("TJSC", "TJSCScraper.baixar_acordaos"),
            inp=inp,
        )
