"""Raspador do Tribunal de Justiça de Goiás (TJGO)."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd, requests
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.failures import MOTIVO_CAPTCHA_ESGOTADO
from juscraper.core.http import RequestPolicy
from juscraper.core.token_no_navegador import TokenNoNavegadorMixin
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg
from juscraper.utils.consulta_em_lote import seguidos
from juscraper.utils.lote import DownloadEmLote, baixar_do_cjsg
from juscraper.utils.pagination._chamada import Chamada

if TYPE_CHECKING:
    from juscraper.core import download as _core_download
    from juscraper.utils.pagination import Retomada

    from . import acordao as _acordao
    from . import download as _download_mod
    from . import parse as _parse_mod
    from . import schemas as _schemas_mod
    from . import turnstile as _turnstile
    from .schemas import InputCJSGTJGO

    _BaseTJGO = CjsgScraper[InputCJSGTJGO]
else:
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _acordao = modulo_sob_demanda("juscraper.courts.tjgo.acordao")
    _download_mod = modulo_sob_demanda("juscraper.courts.tjgo.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjgo.parse")
    _schemas_mod = modulo_sob_demanda("juscraper.courts.tjgo.schemas")
    _turnstile = modulo_sob_demanda("juscraper.courts.tjgo.turnstile")
    _BaseTJGO = CjsgScraper


logger = logging.getLogger("juscraper.tjgo")

# Arquivos seguidos com todos os tokens recusados que encerram o lote, como no ``cpopg`` do TJMS.
_RECUSAS_SEGUIDAS = 2

_LOTE_ACORDAOS = DownloadEmLote(
    colunas=("id_arquivo",),
    logger=logger,
    encerrar=seguidos(MOTIVO_CAPTCHA_ESGOTADO, _RECUSAS_SEGUIDAS),
    sinal_nao_encontrado='o Projudi respondeu "arquivo não disponível ou bloqueado"',
)


def _cjsg_parse_tjgo(raw_pages: list) -> pd.DataFrame:
    return _parse_mod.cjsg_parse(raw_pages)


class TJGOScraper(PastaDeDownloadMixin, TokenNoNavegadorMixin, _BaseTJGO):
    """Raspador do Tribunal de Justiça de Goiás.

    Cobre a busca de jurisprudência do Projudi (:meth:`cjsg`), que confere o
    token do Cloudflare Turnstile a cada termo buscado, e o PDF do inteiro
    teor das decisões (:meth:`baixar_acordaos`). O raspador abre o
    Chrome da máquina (ou o Chromium, ou o Edge) só para gerar os tokens, e o
    deixa aberto até :meth:`close` (ou a saída de ``with jus.scraper("tjgo") as tjgo:``).

    Args:
        sleep_time: Pausa, em segundos, antes de cada página depois da
            primeira e de cada pedido de inteiro teor depois da busca ou de
            outro. Default 1.
        download_path: Pasta de :meth:`baixar_acordaos`. ``None`` usa um
            diretório temporário.
        politica: Ajustes dos perfis HTTP ``cjsg`` e ``acordao``, por campo de
            :class:`~juscraper.core.http.RequestPolicy`.
        navegador: Executável do Chrome, Chromium ou Edge que gera os tokens;
            ``None`` procura um instalado.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJGO]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjgo.schemas:InputCJSGTJGO")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Todas as instâncias do seletor, com as turmas recursais (`segundo_grau`, `turmas_recursais`), sem "
        "dizer o tipo da decisão",
        por_pagina="50",
        le_o_termo="Todas as palavras; aspas buscam a frase exata",
        monocraticas=None,
    )
    _cjsg_parse = staticmethod(_cjsg_parse_tjgo)

    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
    )

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        # O Projudi fecha às vezes a conexão parada entre dois pedidos ("Remote end closed connection",
        # 23/12/2026); a nova tentativa abre outra.
        "cjsg": RequestPolicy(timeout=90, retry_on_connection_error=True),
        "acordao": RequestPolicy(timeout=90, retry_on_connection_error=True),
    }

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
        navegador: str | None = None,
    ) -> None:
        """Cria o raspador; os argumentos estão na docstring da classe."""
        super().__init__("TJGO", sleep_time=sleep_time, politica=politica, navegador=navegador)
        self.set_download_path(download_path)

    def _configure_session(self, session: requests.Session) -> None:
        session.headers["User-Agent"] = self.USER_AGENT

    def _baixar_cjsg(self, inp: InputCJSGTJGO, retomada: Retomada | None) -> list:
        # A busca inteira conta como um pedido no intervalo que espaça os inteiros teores.
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            gerar_token = self._gerador_de_token(_turnstile.TURNSTILE_DO_TJGO)
            # Sem a pausa dentro da página: o token da nova tentativa sai antes do pedido, e envelheceria nela.
            return self._com_pedidos(
                _download_mod.cjsg_download, inp, gerar_token=gerar_token, request_fn=self._request_with_retry
            )(retomada)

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
        """Busca decisões no TJGO (Projudi), do 2º grau e das turmas recursais, sem dizer o tipo de cada uma.

        A busca exige um token do Cloudflare Turnstile a cada termo; as
        páginas seguintes do mesmo termo vêm sem token. O raspador abre o
        Chrome da máquina numa janela com perfil temporário, só para gerar
        os tokens; a janela fica aberta para as chamadas seguintes e fecha
        com :meth:`close`, na saída do ``with`` ou no fim do processo. As
        páginas vêm por pedidos HTTP comuns. Precisa do Chrome, do Chromium ou
        do Edge instalado e de um computador com tela: não roda no Google Colab nem em CI. Se o Turnstile mostrar
        a caixa "Confirme que é humano" na janela, a coleta para.

        O formulário filtra só pela data de publicação (``data_publicacao_*``),
        e é ela que a página mostra, com o rótulo "Julgado em". A busca não dá
        a data do julgamento.

        O portal conta decisões que não lista. Em 25/12/2026, faltavam quase
        todas as publicadas de 22/03/2021 a 27/10/2022, e a busca que chega a
        uma página sem nenhuma, antes da última, levanta
        ``PaginaInesperadaError``: colete o período até 21/03/2021 e o que
        começa em 28/10/2022 em buscas separadas. Fora dele, as páginas
        também trazem um pouco menos decisões que o tamanho pedido, e a
        tabela fica menor que o total do portal: na coleta completa (``paginas=None``), um
        :class:`~juscraper.courts.tjgo.exceptions.DecisoesNaoListadasWarning`
        diz as linhas trazidas e o total. Com ``paginas``, o aviso só sai
        quando a última página da busca é pedida e vem sem nenhuma.

        O portal só entrega os 10.000 primeiros resultados de uma busca (200
        páginas de 50). A coleta completa para neles, com ``UserWarning``:
        divida a busca por ``data_publicacao_*`` para trazer os demais.

        Há meses quase sem decisões no portal: em 26/12/2026, "recurso"
        publicado em 2024 contava 3.645 em abril, 70 em março e nenhuma em
        junho. As decisões existem: em 28/12/2026, nenhuma das 13 de junho de
        2024 e de novembro de 2026 procuradas pelo número do processo estava na
        busca. Por isso toda busca emite um
        :class:`~juscraper.courts.tjgo.exceptions.AcervoIncompletoWarning`: a
        tabela vazia não prova que não há decisão. Numa série por mês, compare
        com um termo muito comum antes de ler uma queda.

        Args:
            pesquisa: Termo de busca livre. Palavras soltas trazem as decisões
                com todas elas; aspas buscam a frase exata.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJGO) de :class:`InputCJSGTJGO`.

        Raises:
            TypeError: Filtro desconhecido, inclusive ``data_julgamento_*``.
            ValueError: Página além dos 10.000 primeiros resultados; nada é pedido.
            ValidationError: Filtro inválido, inclusive código que os seletores
                do formulário não oferecem para a instância, ``id_area`` e
                ``id_serventia_subtipo``, ou combinação deles que o formulário não monta.
            TokenDoCaptchaError: O Chrome não deu o token (pediu o clique de
                uma pessoa ou a janela foi fechada); fica em
                :mod:`juscraper.core.token_no_navegador`.
            NavegadorIndisponivelError: Não há Chrome, Chromium ou Edge instalado, ou o
                ``navegador`` informado não existe; o portal não bloqueou nada.
            TurnstileRecusadoError: O Projudi recusou o token em todas as
                tentativas de uma página; fica em :mod:`juscraper.courts.tjgo.download`.
            PaginaInesperadaError: A página 1 traz resultados sem o total, uma
                resposta não é a página da busca, ou uma página dentro do total
                vem sem resultados (menos a última, que sai com o aviso) ou
                repete outra. Com outra página pedida já baixada, vem dentro do
                ``ColetaParcialError``. Com o aviso do portal no lugar da
                busca, sai a subclasse ``BuscaRecusadaError``.

        Returns:
            Uma linha por decisão. ``processo`` sai no formato CNJ, também nas
                decisões antigas, que o portal mostra com ponto no lugar do
                hífen; sem número reconhecível, sai ``None``, com
                ``UserWarning``. ``ementa`` e ``texto`` trazem o mesmo
                texto, a ementa que a página mostra; ``data_publicacao`` vem
                do "Julgado em" da página, que é a data da publicação (até 3 dias
                depois do julgamento em 18 acórdãos de câmaras; nas turmas
                recursais, não se sabe), e ``data_hora_publicacao``, a mesma
                data com a hora. A do julgamento só está no
                inteiro teor, e nem sempre; ``instancia``, do nome do órgão,
                diz de quem é a decisão (``"segundo_grau"`` ou
                ``"turma_recursal"``); ``id_arquivo`` é o do inteiro
                teor, que :meth:`baixar_acordaos` baixa em PDF.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjgo = jus.scraper("tjgo")
            >>> df = tjgo.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    def baixar_acordao(self, id_arquivo: str, diretorio: str | Path | None = None) -> str:
        """Baixa o PDF do inteiro teor de uma decisão da busca.

        É o documento do botão "Baixar Inteiro teor" da página de resultados.
        O raspador que fez a busca baixa sem token os arquivos que ela
        listou, e o Chrome não abre. O arquivo que ele não listou (a tabela
        salva de outro dia, ou de outro raspador) pede um token do Cloudflare
        Turnstile só para ele, como o :meth:`cjsg`: precisa do Chrome
        instalado e de um computador com tela. O PDF que já
        está no destino volta sem pedido.

        Args:
            id_arquivo: Coluna ``id_arquivo`` do :meth:`cjsg`.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                PDF vai para ``<diretorio>/acordaos/<id_arquivo>.pdf``.

        Raises:
            EntradaInvalidaError: ``id_arquivo`` vazio ou com algo além de
                dígitos; antes do pedido. Subclasse de ``ValueError``.
            InteiroTeorIndisponivelError: O portal respondeu sem PDF; nada é
                gravado. ``ArquivoIndisponivelError``, a subclasse, quando ele
                diz que o arquivo não está disponível ou está bloqueado, como
                ao id que não conhece.
            TokenDoCaptchaError: O arquivo pede token, e o Chrome não o deu.
            NavegadorIndisponivelError: O arquivo pede token, e não há Chrome, Chromium ou
                Edge instalado, ou o ``navegador`` informado não existe.
            TurnstileRecusadoError: O Projudi recusou todos os tokens.

        Returns:
            Caminho do PDF gravado. Ele traz o voto e o acórdão, e nem sempre
                repete a ementa. Nos de 2020 conferidos, o portal imprime os
                dados da assinatura digital como caracteres ilegíveis no
                começo e no fim do texto.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjgo = jus.scraper("tjgo")
            >>> df = tjgo.cjsg("dano moral", paginas=1)
            >>> caminho = tjgo.baixar_acordao(df["id_arquivo"].iloc[0])
        """
        codigo = _acordao.id_da_linha(id_arquivo)
        destino = Path(diretorio if diretorio is not None else self.download_path) / "acordaos" / f"{codigo}.pdf"

        def pedir(params: dict[str, str]) -> requests.Response:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                return self._request_with_retry("POST", _turnstile.SEARCH_URL, params=params, perfil="acordao")

        gerar_token = self._gerador_de_token(_turnstile.TURNSTILE_DO_TJGO)
        return _core_download.baixar_arquivo(
            destino, lambda: _acordao.baixar_inteiro_teor(codigo, pedir, gerar_token)
        )

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o PDF do inteiro teor de cada linha da busca; ver :meth:`baixar_acordao`.

        Use o mesmo raspador da busca: os arquivos que ela listou vêm sem
        token, um por ``sleep_time`` ou pouco mais. Os outros gastam um token
        cada: em 24/12/2026, levaram de 11 s a 30 s por arquivo, contra pouco
        mais de 1 s dos sem token. Para uma tabela salva, repetir a busca no
        mesmo raspador antes do lote custa um token por termo; as páginas
        lidas da pasta de ``retomada`` do :meth:`cjsg` não contam, porque não
        são pedidas ao portal. A falha de uma
        linha não interrompe o lote.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com a coluna ``id_arquivo``.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`.
            retomada: Pasta da coleta retomável: cada linha vai para ela assim
                que baixada, e repetir a chamada pede só as que faltam, que
                falharam por motivo passageiro ou cujo arquivo não está mais no
                caminho gravado.

        Raises:
            pydantic.ValidationError: ``cjsg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` de outra tabela.
            NavegadorIndisponivelError: Um arquivo pede token, e não há Chrome, Chromium ou
                Edge instalado, ou o ``navegador`` informado não existe. Sem
                ``retomada``, a tabela se perde, mas os PDFs já baixados ficam no
                destino, e a nova chamada não os pede de novo.

        Returns:
            As linhas da entrada com ``caminho_acordao`` (``None`` na falha) e
                ``motivo_falha``: ``entrada_invalida`` (sem pedido),
                ``nao_encontrado`` (indisponível ou bloqueado; a ``retomada``
                não o pede de novo), ``nao_pdf``, ``captcha_esgotado`` (o portal
                recusou os tokens) ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` (o
                Chrome não deu o token) ou ``erro_de_gravacao``, ou o segundo
                ``captcha_esgotado`` seguido, encerra o lote, e as linhas
                seguintes saem com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> with jus.scraper("tjgo") as tjgo:
            ...     df = tjgo.cjsg("dano moral", paginas=1)
            ...     df = tjgo.baixar_acordaos(df, diretorio="tjgo")
        """
        inp = _schemas_mod.InputBaixarAcordaosTJGO(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_do_cjsg(
            self.baixar_acordao, inp, _LOTE_ACORDAOS, Chamada("TJGO", "TJGOScraper.baixar_acordaos")
        )
