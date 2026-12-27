"""Raspador da jurisprudência do eproc na Justiça Federal, comum ao TRF2 e ao TRF4."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar, NoReturn

from juscraper.common.sob_demanda import pd
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.download import baixar_arquivo
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.lote import DownloadEmLote, baixar_do_cjsg
from juscraper.utils.pagination import Chamada
from juscraper.utils.pagination.retomada import OpcoesDaPasta

from .busca import PERFIL_BUSCA, endereco
from .trf_acordao import PERFIL_ACORDAO, SEM_INTEIRO_TEOR, conteudo_do_documento, id_da_linha
from .trf_download import RESULTS_PER_PAGE
from .trf_schemas import InputBaixarAcordaosEprocTRF

_LOTE_ACORDAOS = DownloadEmLote(
    colunas=("id_jurisprudencia",),
    logger=logging.getLogger("juscraper.eproc"),
    sinal_nao_encontrado=SEM_INTEIRO_TEOR,
)


class EprocTRFMixin(PastaDeDownloadMixin, HTTPScraper):
    """O inteiro teor e os perfis HTTP; a busca, cada tribunal a declara com o endereço e o começo do acervo dele.

    A pesquisa de jurisprudência não tem captcha. A consulta de processos do mesmo portal exige o do Cloudflare
    Turnstile, e por isso ``cpopg`` e ``cposg`` só levantam, com o motivo.
    """

    TRIBUNAL_NAME: str
    CONTROLADOR: ClassVar[str]
    #: Por que a consulta processual não existe aqui.
    MOTIVO_SEM_CONSULTA_PROCESSUAL: ClassVar[str]

    _opcoes_da_pasta: ClassVar[OpcoesDaPasta | None] = OpcoesDaPasta(identidade={"tamanho_pagina": RESULTS_PER_PAGE})

    # A página de 500 documentos leva até 7 s; a folga é para o portal lento. A busca é POST, que o ``HTTPScraper``
    # não repete sozinho na queda da conexão (#440).
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        PERFIL_BUSCA: RequestPolicy(timeout=120, retry_on_timeout=True, retry_on_connection_error=True),
        PERFIL_ACORDAO: RequestPolicy(timeout=60),
    }

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada, porque o portal exige captcha.

        Raises:
            NotImplementedError: Sempre, com o motivo e o endereço do diagnóstico.
        """
        raise NotImplementedError(self.MOTIVO_SEM_CONSULTA_PROCESSUAL)

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada, porque o portal exige captcha.

        Raises:
            NotImplementedError: Sempre, com o motivo e o endereço do diagnóstico.
        """
        raise NotImplementedError(self.MOTIVO_SEM_CONSULTA_PROCESSUAL)

    def baixar_acordao(self, id_jurisprudencia: str, diretorio: str | Path | None = None) -> str:
        """Baixa o inteiro teor de um documento da busca, em HTML, como o portal o serve.

        O link "Inteiro Teor" leva a uma página HTML (ISO-8859-1), e não a um
        PDF. No acórdão, ela traz o relatório, o voto, a ementa com o acórdão e
        o extrato da ata. O arquivo é gravado como veio; o texto sai, por
        exemplo, com ``juscraper.common.texto.html_para_texto``. Serve a todos
        os tipos de documento, também às monocráticas e às sentenças.

        Um pedido por documento, a ``sleep_time`` segundos ou mais do anterior.
        O arquivo que já está no destino volta sem pedido.

        Args:
            id_jurisprudencia: Coluna ``id_jurisprudencia`` da busca, em texto:
                são 29 ou 30 dígitos, que um número arredonda.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                HTML vai para ``<diretorio>/acordaos/<id_jurisprudencia>.html``.

        Raises:
            EntradaInvalidaError: ``id_jurisprudencia`` vazio ou fora da forma
                do portal; antes do pedido. Subclasse de ``ValueError``.
            InteiroTeorIndisponivelError: O portal lista o documento, mas não
                tem o texto dele, como nos acórdãos do TRF4 dos anos 1990; nada
                é gravado.
            PaginaInesperadaError: O portal respondeu com outra página, como a
                de erro, que ele dá ao id que não conhece e, no TRF4, quando não
                alcança o sistema da seção judiciária da turma recursal. A
                mensagem traz o texto da página.

        Returns:
            Caminho do HTML gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf4 = jus.scraper("trf4")
            >>> df = trf4.cjsg("dano moral", paginas=1, data_julgamento_inicio="01/12/2026")
            >>> caminho = trf4.baixar_acordao(df["id_jurisprudencia"].iloc[0])
        """
        codigo = id_da_linha(self.TRIBUNAL_NAME, id_jurisprudencia)
        destino = Path(diretorio if diretorio is not None else self.download_path) / "acordaos" / f"{codigo}.html"

        def pedir() -> bytes:
            url = f"{endereco(self.CONTROLADOR, 'download_inteiro_teor')}&id_jurisprudencia={codigo}"
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resposta = self._request_with_retry("GET", url, perfil=PERFIL_ACORDAO)
            return conteudo_do_documento(self.TRIBUNAL_NAME, resposta, codigo)

        return baixar_arquivo(destino, pedir)

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o inteiro teor de cada linha da busca, em HTML; ver :meth:`baixar_acordao`.

        Um pedido por linha, na ordem da tabela. A linha cujo arquivo já está
        em ``diretorio`` não faz pedido, e a falha de uma linha não interrompe
        o lote.

        Args:
            cjsg: Saída da busca, ou tabela com a coluna ``id_jurisprudencia``.
                Ao ler a tabela de um CSV, use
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
                portal não tem o texto do documento), ``resposta_inesperada``
                ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf4 = jus.scraper("trf4")
            >>> df = trf4.cjsg("dano moral", paginas=1, data_julgamento_inicio="01/12/2026")
            >>> df = trf4.baixar_acordaos(df.head(3), diretorio="trf4", retomada="trf4_acordaos")
        """
        inp = InputBaixarAcordaosEprocTRF(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        chamada = Chamada(self.TRIBUNAL_NAME, f"{type(self).__name__}.baixar_acordaos")
        return baixar_do_cjsg(self.baixar_acordao, inp, _LOTE_ACORDAOS, chamada)
