"""Raspador do Tribunal Regional Federal da 3ª Região (TRF3).

``cpopg`` e ``cposg`` usam a API JSON da consulta pública do PJe (família
:mod:`juscraper.courts._pje_api`, com o TRF1). ``cjsg`` pesquisa
``web.trf3.jus.br/jurisprudencia``, aplicação separada, com sessão própria a
cada busca (:mod:`.cjsg_download`), e ``baixar_acordao`` e ``baixar_acordaos``
baixam o inteiro teor de ``web.trf3.jus.br/acordaos`` (:mod:`.acordao`).
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import date
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd, requests

from ...core.http import RequestPolicy
from ...utils.lote import DownloadEmLote, baixar_em_lote, recusar_monocratica
from ...utils.pagination._chamada import Chamada, PastaDeRetomada
from .._pje_api.aplicacao import AplicacaoPJe
from .._pje_api.base import PJeAPIScraper

if TYPE_CHECKING:
    from ...core import download as _core_download
    from ...utils import pagination as _pagination
    from ...utils import params as _params
    from ...utils.pagination import Retomada
    from .._pje_api import download as _pje_download
    from .._pje_api.schemas import CnjInputPJe
    from . import acordao as _acordao
    from . import cjsg_download as _cjsg_download_mod
    from . import cjsg_parse as _cjsg_parse_mod
    from . import cjsg_schemas as _cjsg_schemas_mod
    from .cjsg_schemas import InputCJSGTRF3
else:
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _pje_download = modulo_sob_demanda("juscraper.courts._pje_api.download")
    _acordao = modulo_sob_demanda("juscraper.courts.trf3.acordao")
    _cjsg_download_mod = modulo_sob_demanda("juscraper.courts.trf3.cjsg_download")
    _cjsg_parse_mod = modulo_sob_demanda("juscraper.courts.trf3.cjsg_parse")
    _cjsg_schemas_mod = modulo_sob_demanda("juscraper.courts.trf3.cjsg_schemas")

_PERFIL_CJSG = "cjsg"
_PERFIL_ACORDAO = "acordao"

logger = logging.getLogger("juscraper.trf3.acordao")

_LOTE_ACORDAOS = DownloadEmLote(
    colunas=("processo", "data_publicacao"),
    logger=logger,
    descricao="download(s) de acórdão",
    sinal_nao_encontrado="a Pesquisa de Acórdãos do portal não tem o processo",
)

BASE_URL_1G = "https://pje1g-consultapublica.trf3.jus.br"
BASE_URL_2G = "https://pje2g-consultapublica.trf3.jus.br"

# As duas instalações declaram ``tls_navegador`` porque o Akamai do portal deixa
# sem resposta as requisições sem TLS de navegador.
APLICACAO_1G = AplicacaoPJe("TRF3", BASE_URL_1G, origem_url=BASE_URL_1G, tls_navegador=True)
APLICACAO_2G = AplicacaoPJe("TRF3", BASE_URL_2G, origem_url=BASE_URL_2G, tls_navegador=True)

# Portal de jurisprudência: parte das requisições fica pendurada atrás do
# Akamai; o timeout curto com nova tentativa recupera esses casos em segundos.
_DO_PORTAL = RequestPolicy(timeout=(10, 60), max_retries=4, retry_on_timeout=True, retry_on_connection_error=True)

# Parte das requisições fica sem resposta atrás do Akamai até o cliente
# desistir; uma nova tentativa costuma responder em menos de um segundo. Por
# isso o timeout de leitura é curto e timeout e erro de conexão são retentados.
_PERFIS_HTTP: dict[str, RequestPolicy] = {
    "api": RequestPolicy(
        timeout=(10.0, 20.0),
        max_retries=4,
        retry_on_timeout=True,
        retry_on_connection_error=True,
        expect_json=True,
    ),
    "documento": RequestPolicy(
        timeout=(10.0, 60.0),
        max_retries=3,
        retry_on_timeout=True,
        retry_on_connection_error=True,
    ),
    _PERFIL_CJSG: _DO_PORTAL,
    # Lista de acórdãos do processo e documento, no mesmo servidor da busca.
    _PERFIL_ACORDAO: _DO_PORTAL,
}


class TRF3Scraper(PJeAPIScraper):
    """Raspador do TRF3: consulta pública do PJe (1º e 2º grau) e jurisprudência.

    ``cpopg`` e ``cposg`` exigem o extra ``juscraper[tls]``: o Akamai só
    responde a TLS de navegador. Em 15/11 e 23/12/2026, a API do 1º grau
    respondia o 403 do sensor de bot a qualquer cliente, inclusive a um Chrome
    comum, e o ``cpopg`` saía ``bloqueio_anti_bot``.

    Perfis HTTP ajustáveis com ``politica=``: ``"api"`` (busca e detalhe,
    timeout de leitura de 20 s, 4 tentativas), ``"documento"`` (PDF das
    peças, timeout de leitura de 60 s, 3 tentativas), ``"cjsg"`` (busca de
    jurisprudência) e ``"acordao"`` (inteiro teor dos acórdãos), os dois com
    timeout de leitura de 60 s e 4 tentativas.
    """

    #: Raiz da aplicação de 1º grau, só informativa: o ``cpopg`` consulta :attr:`APLICACAO_1G`.
    BASE_URL: str = BASE_URL_1G
    #: Raiz da aplicação de 2º grau, só informativa: o ``cposg`` consulta :attr:`APLICACAO_2G`.
    BASE_URL_2G: str = BASE_URL_2G
    TRIBUNAL_NAME: str = APLICACAO_1G.tribunal
    APLICACAO_1G: ClassVar[AplicacaoPJe] = APLICACAO_1G
    APLICACAO_2G: ClassVar[AplicacaoPJe] = APLICACAO_2G
    if TYPE_CHECKING:
        INPUT_CPOPG: type[CnjInputPJe]
        INPUT_CPOSG: type[CnjInputPJe]
        INPUT_CJSG: type[InputCJSGTRF3]
    else:
        INPUT_CPOPG = atributo_sob_demanda("juscraper.courts.trf3.schemas:InputCpopgTRF3")
        INPUT_CPOSG = atributo_sob_demanda("juscraper.courts.trf3.schemas:InputCposgTRF3")
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.trf3.cjsg_schemas:InputCJSGTRF3")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só acórdãos (`base`), do TRF3 e das turmas recursais (`segundo_grau`, `turmas_recursais`), uma "
        "busca para cada",
        por_pagina="50",
        le_o_termo="No documento; todas as palavras; aspas buscam a frase exata, e valem os operadores do portal",
        monocraticas=False,
        procura="inteiro teor",
        padrao={"base": "acordaos"},
    )
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = _PERFIS_HTTP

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
        """Busca acórdãos do TRF3 e das Turmas Recursais dos JEFs; decisões monocráticas, só com ``base``.

        O portal guarda as Turmas Recursais numa aba à parte: a pesquisa faz
        uma busca no TRF3 e outra nelas, nessa ordem, e ``turmas_recursais=False``
        ou ``segundo_grau=False`` tira uma das duas. A lista resumida já traz a
        ementa e o ``inteiro_teor``; cada busca custa três requisições e mais
        uma por página. Nos acórdãos que não saíram do
        PJe (quase todos até 2016 e parte dos de 2017 a 2023), o portal só
        manda o parágrafo do resultado ("decide a Egrégia Turma..."), sem o
        relatório e o voto: ele sai em ``decisao``, e ``inteiro_teor`` fica
        vazio. O documento completo vem por :meth:`baixar_acordaos`. Instale o extra ``juscraper[tls]``:
        sem o TLS de navegador, o Akamai do portal costuma deixar a busca sem
        resposta até o timeout.

        Args:
            pesquisa: Texto da pesquisa livre, com os operadores do portal
                (operador padrão ``e``). Palavras soltas trazem as decisões com
                todas elas; aspas buscam a frase exata. Pode ficar vazio quando
                outro critério for informado.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Valem para cada busca: ``paginas=1`` traz a primeira
                de cada instância. Páginas além do total são ignoradas sem requisição.
            **kwargs: [Filtros](../filtros.md#InputCJSGTRF3) de
                :class:`InputCJSGTRF3`. Nas monocráticas, ``data_julgamento_*``
                é a data da decisão.

        Raises:
            TypeError: Quando todos os erros são filtros desconhecidos.
            ValidationError: Para os demais erros de validação do schema,
                inclusive datas de julgamento e de publicação juntas, filtro
                que a base não tem e busca sem nenhum critério.
            ValueError: ``orgao_julgador`` ou ``sistema_interamericano`` que
                casa com mais de uma opção, ou ``paginas=None`` sem o total de
                resultados legível.
            RuntimeError: Nome de caso em ``sistema_interamericano`` e a aba
                sem o dropdown dos casos.
            BotChallengeBlockedError: 403 do Akamai: o ``Access Denied`` do bloqueio do IP ou a página do sensor de bot.
            requests.Timeout: O portal não respondeu depois das tentativas.
            PaginaInesperadaError: O portal devolveu a sessão expirada, outra
                página no lugar da lista ou uma página repetida.
            ColetaParcialError: Falha depois de alguma página baixada; traz as
                páginas já lidas.

        Returns:
            Uma linha por documento, com ``processo``, ``classe``,
                ``orgao_julgador`` (vazio nas monocráticas), ``relator``, ``relator_acordao``,
                ``data_julgamento``, ``data_publicacao``, ``meio_publicacao``,
                ``ementa`` (nas monocráticas, o texto da decisão), ``decisao``
                (o resultado do julgamento, só nos acórdãos sem o texto
                inteiro na busca; nos mais antigos, também pode faltar), ``base``
                (a do portal), ``instancia`` (``"segundo_grau"`` ou ``"turma_recursal"``),
                ``tipo_decisao`` (``"acordao"`` ou ``"monocratica"``, pela base),
                ``url_inteiro_teor`` (vazio nas monocráticas; nos acórdãos, a
                página que lista os acórdãos do processo) e ``inteiro_teor``
                (nas monocráticas, a decisão inteira, com o cabeçalho). Parte dos acórdãos antigos das Turmas
                Recursais vem sem ementa, que o portal manda vazia. Busca sem
                resultados devolve DataFrame vazio.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf3 = jus.scraper("trf3")
            >>> df = trf3.cjsg(
            ...     "medicamento", segundo_grau=False, paginas=range(1, 3),
            ...     data_julgamento_inicio="2026-01-01", data_julgamento_fim="2026-06-30",
            ... )
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa=pesquisa, paginas=paginas, **kwargs))

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list[str] | str:
        """Baixa as páginas da lista resumida da busca de jurisprudência do TRF3.

        Aceita os mesmos parâmetros de :meth:`cjsg`.

        Returns:
            HTML de cada página baixada, na ordem pedida; com ``retomada``, a
                pasta, que :meth:`cjsg_parse` lê.
        """
        inp = _params.apply_input_pipeline_search(
            self.INPUT_CJSG,
            "TRF3Scraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            nullable_pesquisa=True,
        )

        def buscar(da_instancia: InputCJSGTRF3, retomada: Retomada | None) -> list[str]:
            with (
                self.intervalo_entre_pedidos.pedido(self.sleep_time),
                _cjsg_download_mod.build_cjsg_session() as session,
            ):
                return _cjsg_download_mod.cjsg_download_manager(
                    da_instancia,
                    request_fn=self._request_with_retry,
                    session=session,
                    sleep_time=self.sleep_time,
                    retomada=retomada,
                )

        def baixar(retomada: Retomada | None) -> list[str]:
            return _pagination.baixar_em_sequencia(
                inp.por_instancia, buscar, _cjsg_parse_mod.cjsg_parse_manager, tribunal="TRF3", retomada=retomada
            )

        baixar_com_retomada = _pagination.baixar_com_retomada
        return baixar_com_retomada(inp, tribunal="TRF3", metodo="cjsg", baixar=baixar)

    def cjsg_parse(self, resultados_brutos: list[str] | PastaDeRetomada) -> pd.DataFrame:
        """Converte as páginas de :meth:`cjsg_download` em DataFrame.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por documento; colunas descritas em :meth:`cjsg`.
        """
        tabela_da_retomada = _pagination.tabela_da_retomada
        return tabela_da_retomada(resultados_brutos, _cjsg_parse_mod.cjsg_parse_manager, tribunal="TRF3", metodo="cjsg")

    def baixar_acordao(
        self, processo: str, data_publicacao: str | date, diretorio: str | Path | None = None
    ) -> str:
        """Baixa o inteiro teor de um acórdão, pelo processo e pela data de publicação.

        Serve sobretudo aos acórdãos que não saíram do PJe, que na busca vêm
        com ``inteiro_teor`` vazio e só o resultado do julgamento, em ``decisao``. O arquivo é gravado como o portal o
        serve, e o formato depende da data de publicação: PDF digitalizado, sem
        texto, até 2002; PDF com texto, de 2003 ao começo de 2010; e HTML
        (UTF-8), com a ementa, o relatório e o voto, daí em diante.

        São dois pedidos por acórdão, cada um a ``sleep_time`` segundos ou mais
        do anterior. O arquivo que já está no destino volta sem pedido.

        Args:
            processo: Coluna ``processo`` do :meth:`cjsg`, com ou sem máscara.
            data_publicacao: Coluna ``data_publicacao`` do :meth:`cjsg`, que
                separa os acórdãos do mesmo processo.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                arquivo vai para
                ``<diretorio>/acordaos/<processo>_<AAAA-MM-DD>.html`` (ou ``.pdf``).

        Raises:
            EntradaInvalidaError: ``processo`` ou ``data_publicacao`` vazios ou
                fora do formato; antes do pedido. Subclasse de ``ValueError``.
            ProcessoSemAcordaoError: O portal não lista acórdão do processo.
            AcordaoDeOutraDataError: O portal só tem acórdãos do processo
                publicados em outras datas, que a mensagem lista.
            PaginaInesperadaError: O portal respondeu com outra página, ou
                lista mais de um acórdão na data.
            BotChallengeBlockedError: 403 do Akamai.
            requests.Timeout: O portal não respondeu. Sem o extra
                ``juscraper[tls]``, o erro diz como instalá-lo.

        Returns:
            Caminho do arquivo gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf3 = jus.scraper("trf3")
            >>> caminho = trf3.baixar_acordao("0000164-41.2007.4.03.6000", "2012-12-19")
        """
        numero, publicacao = _acordao.numero_da_linha(processo), _acordao.publicacao_da_linha(data_publicacao)
        pasta = Path(diretorio if diretorio is not None else self.download_path) / "acordaos"
        nome = f"{numero}_{publicacao.isoformat()}"

        def pedir(session: requests.Session, url: str, **params: str) -> requests.Response:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                return self._request_with_retry(
                    "GET",
                    url,
                    params=params,
                    session=session,
                    perfil=_PERFIL_ACORDAO,
                    on_response=partial(_pje_download.guarda_anti_bot, tribunal="TRF3"),
                )

        def pedir_documento() -> tuple[bytes, str]:
            with _cjsg_download_mod.build_cjsg_session() as session, _cjsg_download_mod.nota_sem_tls(
                session, _acordao.LISTA_URL
            ):
                url = _acordao.url_do_documento(pedir(session, _acordao.LISTA_URL, processo=numero), numero, publicacao)
                documento = pedir(session, url)
            return documento.content, _acordao.extensao_do_documento(documento, url, numero)

        return _core_download.baixar_com_extensao(pasta, nome, (".html", ".pdf"), pedir_documento)

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o inteiro teor de cada acórdão da busca, em HTML ou PDF; ver :meth:`baixar_acordao`.

        Dois pedidos por linha, na ordem da tabela. A linha cujo arquivo já
        está em ``diretorio`` não faz pedido, e a falha de uma linha não
        interrompe o lote. As monocráticas não estão nesse acervo, nem parte
        dos acórdãos das Turmas Recursais; o texto dos dois já vem inteiro no
        ``inteiro_teor`` da busca. Sem o extra ``juscraper[tls]``, o portal pode
        não responder, e cada linha espera o tempo limite.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com as colunas ``processo``
                e ``data_publicacao``. Com a coluna ``base``, a linha de
                monocrática sai ``sem_acordao``, sem pedido.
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
                portal não lista acórdão do processo), ``sem_acordao`` (só
                lista os de outras datas, ou a linha é de monocrática), ``resposta_inesperada`` ou um motivo
                de rede de :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf3 = jus.scraper("trf3")
            >>> df = trf3.cjsg("medicamento", paginas=1, data_julgamento_inicio="2012-01-01",
            ...                data_julgamento_fim="2012-12-31")
            >>> df = trf3.baixar_acordaos(df, diretorio="trf3", retomada="trf3_acordaos")
        """
        inp = _cjsg_schemas_mod.InputBaixarAcordaosTRF3(cjsg=cjsg, diretorio=diretorio, retomada=retomada)

        return baixar_em_lote(
            inp.cjsg,
            # O processo da monocrática pode ter acórdão publicado no mesmo dia, e ele não é a decisão da linha.
            recusar_monocratica(
                lambda linha: self.baixar_acordao(linha.processo, linha.data_publicacao, inp.diretorio),
                "TRF3",
                lambda base: base.startswith("monocraticas"),
            ),
            _LOTE_ACORDAOS,
            Chamada("TRF3", "TRF3Scraper.baixar_acordaos"),
            inp=inp,
        )
