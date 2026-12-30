"""Raspador do Tribunal Superior Eleitoral (TSE)."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.download import COLUNA_CAMINHO_INTEIRO_TEOR, baixar_arquivo
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_LIMITE_DE_REQUISICOES,
    MOTIVO_NAO_ENCONTRADO,
    avisar_falhas,
)
from juscraper.core.http import STATUS_PASSAGEIROS, RequestPolicy
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.token_no_navegador import CaptchaNaPagina, TokenNoNavegadorMixin
from juscraper.courts._cjsg import CjsgComCatalogos, CjsgScraper
from juscraper.utils.consulta_em_lote import seguidos
from juscraper.utils.lote import DownloadEmLote, baixar_em_lote, rotulo_da_linha
from juscraper.utils.pagination._chamada import Chamada

if TYPE_CHECKING:
    from juscraper.utils.pagination.retomada import Retomada

    from . import download as _download_mod
    from . import parse as _parse_mod
    from . import schemas as _schemas_mod
    from .schemas import InputCJSGTSE

    _CatalogosTSE = CjsgComCatalogos[InputCJSGTSE]
    _BaseTSE = CjsgScraper[InputCJSGTSE]
else:
    _download_mod = modulo_sob_demanda("juscraper.courts.tse.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tse.parse")
    _schemas_mod = modulo_sob_demanda("juscraper.courts.tse.schemas")
    _CatalogosTSE = CjsgComCatalogos
    _BaseTSE = CjsgScraper

_PORTAL = "https://jurisprudencia.tse.jus.br"
_INTERVALO_INTEIRO_TEOR = 10.0

logger = logging.getLogger("juscraper.tse")

# A busca exige um token do hCaptcha invisível do portal, de uso único. Num Chrome aberto como processo comum,
# controlado só por CDP, o hCaptcha entrega o token sem desafio, em menos de 1 s; num
# navegador lançado pelo Playwright, ele pede um desafio (22/12/2026).
HCAPTCHA_DO_TSE = CaptchaNaPagina(
    fonte="TSE",
    captcha="hCaptcha",
    uso="a busca de jurisprudência do TSE",
    parametro='jus.scraper("tse", navegador=...)',
    url=f"{_PORTAL}/#/jurisprudencia/pesquisa",
    pronto="() => window.hcaptcha && document.querySelector('iframe[data-hcaptcha-widget-id]')",
    executar="""async (ms) => {
        const prazo = new Promise((_, falhar) => setTimeout(() => falhar(new Error("prazo esgotado")), ms));
        return (await Promise.race([window.hcaptcha.execute({async: true}), prazo])).response;
    }""",
    # O Akamai do portal bloqueia o IP com uma página "Access Denied", sem o widget.
    bloqueio=("Akamai", "Access Denied"),
    # O portal levou de 2 s a 12 s para montar o widget do hCaptcha em 22/12/2026.
    espera_pela_pagina=60.0,
    # Sem desafio, o token sai em menos de 3 s.
    espera_pelo_token=60.0,
)

COLUNA_CODIGO_DECISAO = "codigo_decisao"

# Recusas por excesso de requisições, uma depois da outra, que encerram o
# lote: insistir num serviço que está recusando só prolonga a recusa.
RECUSAS_SEGUIDAS = 2

_LOTE_INTEIRO_TEOR = DownloadEmLote(
    origem="codigos_decisao",
    colunas=(COLUNA_CODIGO_DECISAO,),
    coluna_caminho=COLUNA_CAMINHO_INTEIRO_TEOR,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, COLUNA_CODIGO_DECISAO),
    encerrar=seguidos(MOTIVO_LIMITE_DE_REQUISICOES, RECUSAS_SEGUIDAS),
)


def _com_as_sem_pdf(tabela: pd.DataFrame, sem_pdf: np.ndarray, baixadas: pd.DataFrame, metodo: str) -> pd.DataFrame:
    """``tabela`` inteira: o resultado do lote nas linhas ``baixadas`` e ``nao_encontrado`` nas de ``sem_pdf``.

    As sem PDF ficam fora do lote para não entrarem na pasta de ``retomada``
    (a marca que muda muda a lista de códigos, e a pasta a recusa), não
    separarem duas recusas seguidas nem saírem com o motivo do lote encerrado.
    """
    if not sem_pdf.any():
        return baixadas
    caminhos = np.full(len(tabela), None, dtype=object)
    caminhos[~sem_pdf] = baixadas[COLUNA_CAMINHO_INTEIRO_TEOR]
    motivos = np.full(len(tabela), MOTIVO_NAO_ENCONTRADO, dtype=object)
    motivos[~sem_pdf] = baixadas[COLUNA_MOTIVO_FALHA]
    lote = _LOTE_INTEIRO_TEOR
    avisar_falhas(
        [f"{lote.rotular(linha)}: {MOTIVO_NAO_ENCONTRADO}" for linha in tabela[sem_pdf].itertuples(index=False)],
        metodo,
        lote.descricao,
        sinal_nao_encontrado="a busca marca a decisão como sem PDF (temInteiroTeorPDF falso)",
    )
    return tabela.assign(**{COLUNA_CAMINHO_INTEIRO_TEOR: caminhos, COLUNA_MOTIVO_FALHA: motivos})


def _cjsg_parse_tse(raw_pages: list) -> pd.DataFrame:
    return _parse_mod.cjsg_tabela(raw_pages)


# O token, a pasta e as listas do formulário vêm por mixins, e a soma passa de ``max-parents`` sem ser hierarquia funda.
class TSEScraper(  # pylint: disable=too-many-ancestors
    TokenNoNavegadorMixin, PastaDeDownloadMixin, _CatalogosTSE, _BaseTSE
):
    """Raspador do Tribunal Superior Eleitoral.

    Cobre a busca de jurisprudência do TSE e dos TREs (:meth:`cjsg`), que
    precisa do Chrome da máquina para o captcha, e o que o portal entrega sem
    captcha: o PDF do inteiro teor pelo código da decisão, do TSE ou de um
    TRE, e os catálogos do formulário (classes, relatores, eleições e normas).

    Args:
        sleep_time: Segundos entre dois pedidos de inteiro teor (default 10).
            O serviço recusa pedidos mais próximos com "Excesso de requisições".
            O intervalo conta entre todas as instâncias do processo, porque o
            serviço não distingue uma da outra; cada pedido espera o
            ``sleep_time`` da instância que o faz.
        download_path: Pasta padrão dos PDFs. ``None`` usa um diretório temporário.
        politica: Ajustes dos perfis HTTP ``cjsg``, ``catalogo`` e
            ``inteiro_teor``, por campo de :class:`~juscraper.core.http.RequestPolicy`.
        navegador: Executável do Chrome, Chromium ou Edge que o :meth:`cjsg`
            abre; ``None`` procura um instalado. O Chrome fica aberto até
            :meth:`close` (ou a saída de ``with jus.scraper("tse") as tse:``).
    """

    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTSE]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tse.schemas:InputCJSGTSE")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só o TSE, sem os TREs (`tribunal`): acórdãos e resoluções (`tipo_decisao`)",
        por_pagina="250",
        le_o_termo="Na ementa; todas as palavras; `AND`, `OR`, `NOT` e aspas",
        monocraticas=False,
        turmas_recursais=None,
        procura="ementa",
        padrao={"tipo_decisao": None, "tribunal": "tse"},
    )
    _cjsg_parse = staticmethod(_cjsg_parse_tse)

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        # A página de 250 decisões passa de 4 MB. Cada nova tentativa leva um
        # token novo do hCaptcha (``_corpo_com_token_novo``). O 403 da busca não
        # é passageiro (o caminho de um TRE o devolve sempre) e não se repete.
        "cjsg": RequestPolicy(timeout=120, expect_json=True, retryable_statuses=STATUS_PASSAGEIROS),
        "catalogo": RequestPolicy(timeout=60, expect_json=True),
        # Status retentável (429, 5xx) ganha uma nova tentativa só, depois do
        # intervalo que o serviço aceita: a 2 s, o backoff padrão, ela voltaria
        # recusada. A recusa por excesso de requisições vem em HTTP 200 e não
        # é retentada; ver ``pdf_da_resposta``.
        "inteiro_teor": RequestPolicy(timeout=120, max_retries=2, base_backoff=_INTERVALO_INTEIRO_TEOR),
    }

    # Na classe: o serviço limita por cliente, e duas instâncias somam pedidos.
    _intervalo_inteiro_teor: ClassVar[IntervaloEntrePedidos] = IntervaloEntrePedidos()

    def __init__(
        self,
        *,
        sleep_time: float = _INTERVALO_INTEIRO_TEOR,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
        navegador: str | None = None,
    ) -> None:
        """Cria o raspador; os argumentos estão na docstring da classe."""
        super().__init__("TSE", sleep_time=sleep_time, politica=politica, navegador=navegador)
        self.set_download_path(download_path)

    def _baixar_cjsg(self, inp: InputCJSGTSE, retomada: Retomada | None) -> list:
        return _download_mod.baixar_paginas_da_busca(
            inp,
            request_fn=self.intervalo_entre_pedidos.em_cada(_download_mod.INTERVALO_BUSCA, self._request_with_retry),
            gerar_token=self._gerador_de_token(HCAPTCHA_DO_TSE),
            retomada=retomada,
            catalogos=self._catalogos,
        )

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
        """Busca acórdãos e resoluções do TSE; monocráticas, só com ``tipo_decisao``, e TREs, com ``tribunal``.

        A busca exige um token do hCaptcha do portal a cada página. O
        raspador abre o Chrome da máquina (ou o Chromium, ou o Edge) numa
        janela com perfil temporário, só para gerar os tokens; a janela fica
        aberta para as chamadas seguintes e fecha com :meth:`close`, na saída
        do ``with`` ou no fim do processo. As páginas vêm por pedidos HTTP
        comuns. Precisa de
        um desses navegadores instalado e de um computador com tela: não roda no
        Google Colab nem em CI. Se o hCaptcha mostrar um desafio na janela, a
        coleta para.

        Args:
            pesquisa: Termo de busca, com os operadores do Elasticsearch
                (``AND``, ``OR``, ``NOT``, aspas para a frase exata). Palavras
                soltas trazem as decisões com todas elas. ``E``, ``OU`` e
                ``NÃO``, que o formulário do portal traduz, aqui são palavras
                comuns. Pode ser ``""`` com ``classe`` ou uma data, para listar
                tudo o que os filtros alcançam.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTSE) de :class:`InputCJSGTSE`.

        A API só entrega os primeiros 10.000 resultados de uma busca: com
        ``tamanho_pagina=250``, o padrão, as 40 primeiras páginas. Para ir além,
        divida a busca por data.

        A API desempata de um jeito diferente a cada pedido as decisões da
        mesma data: uma página pode repetir uma decisão de outra e deixar
        uma de fora. Com ``paginas=None`` e a busca abaixo do teto, o
        raspador tira as repetidas e passa de novo pelas páginas atrás das
        que faltam (até quatro vezes; duas seguidas sem decisão nova
        encerram), e avisa se ainda faltar alguma; com ``paginas``
        explícitas, as páginas vêm como a API as serviu.

        Raises:
            TypeError: ``pesquisa`` ausente, ou filtro desconhecido.
            ValueError: Data inválida, início posterior ao fim, ``tribunal``,
                ``tipo_decisao`` ou ``classe`` desconhecidos, ou página além dos
                primeiros 10.000 resultados.
            ValidationError: Filtro inválido, como ``tamanho_pagina`` acima de
                250, ou busca sem ``pesquisa``, ``classe`` nem data.
            TokenDoCaptchaError: O Chrome não deu o token (o hCaptcha pediu um
                desafio ou a janela foi fechada); fica em
                :mod:`juscraper.core.token_no_navegador`.
            NavegadorIndisponivelError: Não há Chrome, Chromium ou Edge instalado, ou o
                ``navegador`` informado não existe; o portal não bloqueou nada.
            VerificacaoAntirroboError: A API recusou o token em todas as
                tentativas de uma página; fica em :mod:`juscraper.courts.tse.download`.
            ServidorDaBuscaError: A API respondeu com erro do servidor (429,
                5xx) em todas as tentativas de uma página, cada uma com um
                token novo; é ``RetryExhaustedError`` e fica em
                :mod:`juscraper.courts.tse.download`.
            BotChallengeBlockedError: O Akamai do portal bloqueou o IP.

        Avisos:
            ``UserWarning``: Com ``paginas=None``, quando a busca passa de
                10.000 resultados e o download para neles, ou quando, depois
                das passadas extras, ainda faltam decisões do total informado.

        Returns:
            Uma linha por decisão. ``processo`` é o número único (CNJ) e,
                nas decisões antigas sem ele, o número que o portal mostra;
                ``ementa`` e ``decisao`` vêm em texto. Nas decisões
                monocráticas e nas sentenças, ``decisao`` é o texto inteiro,
                repetido em ``inteiro_teor``. Nos acórdãos, nas resoluções e nas decisões
                sem resolução, é só o resultado do julgamento, e o texto inteiro
                está no PDF; ``inteiro_teor`` sai vazio.
                A coluna ``tipo_decisao`` é ``"acordao"``, ``"monocratica"``,
                ``"sentenca"``, ``"resolucao"`` ou ``"decisao_sem_resolucao"``;
                ``tipo_decisao_portal`` traz o rótulo do portal, que é
                o que o filtro ``tipo_decisao`` recebe.
                Sem o filtro ``tipo_decisao``, a busca segue o padrão do portal e deixa de
                fora as monocráticas e as sentenças. ``relator`` junta os nomes
                de ``relatores`` com ``competencia`` de relator, e
                ``data_publicacao`` é a da primeira publicação; ``assunto``
                junta os nomes da lista ``assuntos`` da API. As demais
                chaves da API saem com o nome dela (``siglaClasse``,
                ``siglaTribunalJE``, ``partes``, ``publicacoes``...).
                ``codigo_decisao`` baixa o PDF em :meth:`baixar_inteiro_teor`, e
                ``temInteiroTeorPDF`` (``"true"`` ou ``"false"``) diz se há um;
                :meth:`baixar_inteiros_teores` recebe a tabela inteira.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> df = tse.cjsg("propaganda antecipada", paginas=1)
            >>> df_tre_sp = tse.cjsg(
            ...     "abuso de poder",
            ...     paginas=1,
            ...     tribunal="tre-sp",
            ...     tipo_decisao=["Acórdão", "Decisão monocrática"],
            ...     data_julgamento_inicio="01/01/2024",
            ...     data_julgamento_fim="31/12/2024",
            ... )

            As consultas julgadas em 2020, sem termo de busca:

            >>> consultas = tse.cjsg(
            ...     "",
            ...     classe="Consulta",
            ...     tipo_decisao=["Acórdão", "Resolução", "Decisão monocrática"],
            ...     data_julgamento_inicio="01/01/2020",
            ...     data_julgamento_fim="31/12/2020",
            ... )
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    def _catalogo(self, catalogo: str, tribunal: str) -> object:
        return _download_mod.ler_catalogo(
            self._request_with_retry, catalogo, _schemas_mod.normalizar_tribunal(tribunal)
        )

    def listar_classes(self, tribunal: str = "tse") -> pd.DataFrame:
        """Lista as classes processuais do formulário de jurisprudência do TSE ou dos TREs.

        Args:
            tribunal: ``"tse"`` (default), um TRE (``"tre-sp"``) ou
                ``"tres"``, os 27 TREs juntos. Vale o mesmo nos demais
                ``listar_*``.

        Raises:
            ValueError: ``tribunal`` desconhecido, antes de qualquer pedido.

        Returns:
            Colunas ``sigla_classe`` e ``descricao_classe``, como o portal as
                devolve. A mesma descrição aparece com mais de uma sigla
                (``RESPE`` e ``REspEl``, por exemplo).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> classes = tse.listar_classes()
            >>> classes_tre_sp = tse.listar_classes(tribunal="tre-sp")
        """
        return _parse_mod.parse_registros(self._catalogo("classes", tribunal), "classes", _parse_mod.COLUNAS_CLASSES)

    def listar_relatores(self, tribunal: str = "tse") -> pd.DataFrame:
        """Lista os relatores do formulário de jurisprudência do TSE ou dos TREs.

        Args:
            tribunal: Ver :meth:`listar_classes`.

        Returns:
            Coluna ``relator``, com o nome como o portal o devolve. Nos TREs
                a lista traz também textos que não são nomes, digitados no
                campo do relator.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> relatores = tse.listar_relatores(tribunal="tre-sp")
        """
        return _parse_mod.parse_lista(self._catalogo("relatorias", tribunal), "relatorias", "relator")

    def listar_eleicoes(self, tribunal: str = "tse") -> pd.DataFrame:
        """Lista as eleições do formulário de jurisprudência do TSE ou dos TREs.

        Args:
            tribunal: Ver :meth:`listar_classes`.

        Returns:
            Coluna ``eleicao``, com o ano em texto, como o portal o devolve.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> eleicoes = tse.listar_eleicoes()
        """
        return _parse_mod.parse_lista(self._catalogo("eleicoes", tribunal), "eleicoes", "eleicao")

    def listar_normas(self, tribunal: str = "tse") -> pd.DataFrame:
        """Lista as normas (legislação) do formulário de jurisprudência do TSE ou dos TREs.

        Args:
            tribunal: Ver :meth:`listar_classes`.

        Returns:
            Colunas ``sigla``, ``tipo``, ``numero``, ``ano`` e ``norma`` (a
                ementa ou o nome da norma), como o portal as devolve.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> normas = tse.listar_normas()
        """
        return _parse_mod.parse_registros(self._catalogo("normas", tribunal), "normas", _parse_mod.COLUNAS_NORMAS)

    def baixar_inteiro_teor(
        self, codigo_decisao: int | np.integer | float | str, diretorio: str | Path | None = None
    ) -> str:
        """Baixa o PDF do inteiro teor de uma decisão do TSE ou de um TRE.

        Um pedido por decisão, sem login nem captcha; o código basta para achar
        a decisão, do TSE ou de um TRE. Pedidos seguidos guardam ``sleep_time``
        entre si, também entre instâncias do raspador no mesmo processo. O PDF
        que já está no destino (começa com ``%PDF-``) volta sem pedido; o
        arquivo que não começa assim é baixado outra vez.

        Args:
            codigo_decisao: O ``codigoDecisao`` da busca, que também fecha o
                link de inteiro teor (``.../rest/download/pdf/<codigo>``).
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                PDF vai para ``<diretorio>/inteiro_teor/<codigo_decisao>.pdf``.

        Raises:
            CodigoInvalidoError: Código que não é inteiro nem texto só de
                dígitos, antes do pedido; subclasse de ``ValueError``. As três
                exceções ficam em :mod:`juscraper.courts.tse.download`.
            LimiteDeRequisicoesError: O serviço recusou o pedido por excesso
                de requisições; espere e peça de novo.
            InteiroTeorIndisponivelError: Resposta sem PDF, como a de código
                que não existe; nada é gravado.

        Returns:
            Caminho do PDF gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> caminho = tse.baixar_inteiro_teor(3522031)
        """
        codigo = _download_mod.normalizar_codigo_decisao(codigo_decisao)
        destino = Path(diretorio or self.download_path) / "inteiro_teor" / f"{codigo}.pdf"

        def pedir() -> bytes:
            with self._intervalo_inteiro_teor.pedido(self.sleep_time):
                resposta = self._request_with_retry(
                    "GET", _download_mod.inteiro_teor_url(codigo), perfil="inteiro_teor"
                )
            return _download_mod.pdf_da_resposta(resposta, codigo)

        return baixar_arquivo(destino, pedir)

    def baixar_inteiros_teores(
        self,
        codigos_decisao: pd.DataFrame | Iterable[int | np.integer | float | str],
        diretorio: str | Path | None = None,
        *,
        retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Baixa o PDF do inteiro teor de várias decisões, uma linha por decisão.

        Chama :meth:`baixar_inteiro_teor` para cada código, na ordem da
        entrada (10 s por decisão no default). A falha de uma decisão não
        interrompe o lote; duas recusas seguidas por excesso de requisições, ou
        o erro ao gravar um PDF, encerram o lote, e as linhas seguintes saem com
        o mesmo motivo, sem pedido.

        Args:
            codigos_decisao: O DataFrame do :meth:`cjsg` (ou outro com a coluna
                ``codigo_decisao``), ou os códigos, como em
                :meth:`baixar_inteiro_teor`, numa lista ou coluna. O repetido,
                como o que já está em ``diretorio``, sai com o caminho, sem
                pedido. No DataFrame, a linha com ``temInteiroTeorPDF`` falso
                (o das monocráticas e das sentenças, cujo texto já vem na busca)
                sai ``nao_encontrado``, sem pedido; sem a coluna, ou com a
                célula vazia, a decisão é pedida.
            diretorio: Pasta de destino, como em :meth:`baixar_inteiro_teor`.
            retomada: Pasta da coleta retomável. Repetir a chamada com a mesma
                lista e a mesma pasta baixa só as linhas que faltam, que
                falharam por motivo passageiro ou cujo PDF não está mais no
                caminho gravado; a tabela devolvida é a da pasta.

        Raises:
            TypeError: ``codigos_decisao`` é um código só, um dicionário ou
                outro valor que não é coleção.
            pydantic.ValidationError: DataFrame sem ``codigo_decisao``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` com outra lista, antes
                do pedido.

        Avisos:
            ``UserWarning``: Ao fim do lote, com as falhas; as decisões sem PDF
                vêm num aviso à parte.

        Returns:
            As linhas do DataFrame, com todas as colunas dele, ou uma linha por
                código da lista, com ``codigo_decisao`` como veio na entrada
                (inclusive o ``float`` de CSV e a célula vazia). A elas se somam
                ``caminho_inteiro_teor`` (``None`` na falha) e ``motivo_falha``:
                ``nao_encontrado`` (a busca marca a decisão como sem PDF, sem
                pedido), ``nao_pdf`` (resposta sem PDF),
                ``limite_de_requisicoes`` (basta pedir de novo),
                ``entrada_invalida`` (código inválido ou célula vazia, sem
                pedido), ``erro_de_gravacao`` ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tse = jus.scraper("tse")
            >>> baixados = tse.baixar_inteiros_teores([2972172, 3522031])
            >>> df = tse.cjsg("propaganda antecipada", paginas=1, tamanho_pagina=10)
            >>> df = tse.baixar_inteiros_teores(df, diretorio="tse")
        """
        # O validador do schema transforma a coleção em lista: o construtor tipado não aceita o ``Iterable``.
        inp = _schemas_mod.InputBaixarInteirosTeoresTSE.model_validate(
            {"codigos_decisao": codigos_decisao, "diretorio": diretorio, "retomada": retomada}
        )
        if isinstance(codigos_decisao, pd.DataFrame):
            tabela = codigos_decisao
        else:
            tabela = pd.DataFrame({COLUNA_CODIGO_DECISAO: pd.Series(inp.codigos_decisao, dtype=object)})
        if inp.retomada is not None:
            tabela = tabela.reset_index(drop=True)
        sem_pdf = _download_mod.sem_pdf_na_busca(tabela)
        chamada = Chamada("TSE", "TSEScraper.baixar_inteiros_teores")
        baixadas = baixar_em_lote(
            tabela[~sem_pdf],
            lambda linha: self.baixar_inteiro_teor(linha.codigo_decisao, inp.diretorio),
            _LOTE_INTEIRO_TEOR,
            chamada,
            inp=inp,
        )
        return _com_as_sem_pdf(tabela, sem_pdf, baixadas, chamada.metodo)
