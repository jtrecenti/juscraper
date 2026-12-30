"""Raspador do Tribunal de Justiça do Tocantins (TJTO)."""

from __future__ import annotations

import functools
import logging
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only, ressalvar
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.lacunas import LacunaDaBusca, avisar_lacunas
from juscraper.common.sob_demanda import (
    atributo_sob_demanda,
    modulo_sob_demanda,
    np,
    pd,
    requests,
    valor_sob_demanda,
)
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.http import RequestPolicy
from juscraper.core.waf import USER_AGENT
from juscraper.courts._cjsg import CjsgScraper, ConstrutorComPastaMixin, sem_cpopg, sem_cposg
from juscraper.utils.lote import DownloadEmLote, baixar_do_cjsg
from juscraper.utils.pagination._chamada import Chamada, PastaDeRetomada

if TYPE_CHECKING:
    from juscraper.core import download as _core_download
    from juscraper.utils import pagination as _pagination
    from juscraper.utils import params as _params
    from juscraper.utils.pagination import retomada as _retomada_mod
    from juscraper.utils.pagination.retomada import OpcoesDaPasta, Retomada

    from . import acordao as _acordao
    from . import download as _download_mod
    from . import parse as _parse_mod
    from . import schemas as _schemas_mod
    from .download import Escopo
    from .schemas import InputCJPGTJTO, InputCJSGTJTO

    _BaseTJTO = CjsgScraper[InputCJSGTJTO]
else:
    _core_download = modulo_sob_demanda("juscraper.core.download")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _retomada_mod = modulo_sob_demanda("juscraper.utils.pagination.retomada")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _acordao = modulo_sob_demanda("juscraper.courts.tjto.acordao")
    _download_mod = modulo_sob_demanda("juscraper.courts.tjto.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjto.parse")
    _schemas_mod = modulo_sob_demanda("juscraper.courts.tjto.schemas")
    _BaseTJTO = CjsgScraper

logger = logging.getLogger("juscraper.tjto")

# Segundos, no mínimo, entre dois pedidos de inteiro teor: o AWS WAF conta buscas e documentos juntos.
_PAUSA_ENTRE_DOCUMENTOS = 120.0

_LOTE_ACORDAOS = DownloadEmLote(
    colunas=("uuid",),
    logger=logger,
    sinal_nao_encontrado="o documento.php respondeu sem documento para o uuid",
)


def _cjsg_parse_tjto(raw_pages: list) -> pd.DataFrame:
    return _parse_mod.cjsg_parse_manager(raw_pages)


class TJTOScraper(ConstrutorComPastaMixin, _BaseTJTO):
    """Raspador do Tribunal de Justiça do Tocantins.

    Entre dois inteiros teores, a pausa é a maior entre ``sleep_time`` e 120 s (:meth:`baixar_acordao`).
    Os perfis de ``politica`` são ``"ementa"``, ``"cjsg"`` e ``"acordao"``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJTO"
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJTO]
        INPUT_CJPG: type[InputCJPGTJTO]
        _opcoes_da_pasta: ClassVar[OpcoesDaPasta]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjto.schemas:InputCJSGTJTO")
        INPUT_CJPG = atributo_sob_demanda("juscraper.courts.tjto.schemas:InputCJPGTJTO")
        _opcoes_da_pasta = valor_sob_demanda(
            lambda: _retomada_mod.OpcoesDaPasta(identidade={"tamanho_pagina": _download_mod.RESULTS_PER_PAGE})
        )
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só acórdãos, do 2º grau e das turmas recursais (`tipo_documento`, `segundo_grau`, "
        "`turmas_recursais`)",
        por_pagina="100",
        le_o_termo="No documento, e só na ementa com `soementa`; qualquer uma das palavras; `E` ou `AND` exige todas, "
        "e aspas buscam a frase exata",
        monocraticas=False,
        procura="inteiro teor",
        palavras="qualquer",
        padrao={"tipo_documento": "acordaos"},
    )
    _cjsg_parse = staticmethod(_cjsg_parse_tjto)
    LACUNAS_CJSG = (
        LacunaDaBusca(
            inicio=date(2025, 10, 1),
            fim=date(2025, 10, 31),
            medida_em=date(2026, 12, 27),
            texto="havia 166 acórdãos julgados em outubro de 2025, contra 2.433 em novembro, e menos da "
            "metade das monocráticas e das sentenças",
        ),
        LacunaDaBusca(
            inicio=date(2026, 10, 16),
            fim=None,
            medida_em=date(2026, 12, 27),
            texto="não havia acórdão julgado depois de 15/10/2026 nem, em novembro, monocrática ou sentença",
        ),
    )
    LACUNAS_CJPG = (
        LacunaDaBusca(
            inicio=date(2025, 10, 1),
            fim=date(2025, 10, 31),
            medida_em=date(2026, 12, 27),
            texto="havia 3.657 sentenças julgadas em outubro de 2025, contra 8.423 em novembro",
        ),
        LacunaDaBusca(
            inicio=date(2026, 10, 16),
            fim=None,
            medida_em=date(2026, 12, 27),
            texto="não havia sentença julgada em novembro de 2026, contra 8.423 no mesmo mês de 2025",
        ),
    )

    BASE_URL = "https://jurisprudencia.tjto.jus.br/consulta.php"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "ementa": RequestPolicy(timeout=30, expect_json=True),
        "cjsg": RequestPolicy(timeout=60),
        # Uma nova tentativa, a 120 s, e não em segundos: o WAF conta cada pedido.
        "acordao": RequestPolicy(timeout=60, max_retries=2, base_backoff=_PAUSA_ENTRE_DOCUMENTOS),
    }

    def _configure_session(self, session: requests.Session) -> None:
        super()._configure_session(session)
        # O AWS WAF do portal responde 403 ao user agent que não é de navegador.
        session.headers["User-Agent"] = USER_AGENT

    def _levantar_bloqueio_waf(self, resp: requests.Response) -> None:
        """Levanta quando o AWS WAF desafia (HTTP 202 vazio) ou pede CAPTCHA (HTTP 405).

        Do mesmo IP, passam poucas requisições antes do desafio (de 4 a 7 em
        novembro de 2026, mesmo com 1 minuto entre elas), e o cookie
        ``aws-waf-token`` de um navegador só troca o desafio por CAPTCHA. Sem
        esta checagem, o 202 vazio sairia como busca sem resultados.
        """
        if _download_mod.eh_bloqueio_waf(resp):
            raise BotChallengeBlockedError(
                self.tribunal_name, resp.url, bot_manager="AWS WAF",
                mensagem=(
                    f"O AWS WAF do {self.tribunal_name} bloqueou a requisição a {resp.url} (desafio ou CAPTCHA), "
                    "o que acontece depois de algumas buscas seguidas do mesmo IP e o raspador não resolve. "
                    "Aguarde pelo menos 10 minutos antes de tentar de novo."
                ),
            )

    def _request_with_retry(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        kwargs.setdefault("on_response", self._levantar_bloqueio_waf)
        return super()._request_with_retry(method, url, **kwargs)

    # --- cjsg (2o grau e turmas recursais) ---

    def _baixar_cjsg(self, inp: InputCJSGTJTO, retomada: Retomada | None) -> list:
        return _pagination.baixar_em_sequencia(
            _download_mod.escopos_do_cjsg(inp),
            functools.partial(self._buscar, inp),
            _parse_mod.cjsg_parse_manager,
            tribunal=self.tribunal_name,
            retomada=retomada,
        )

    def _buscar(self, inp: InputCJSGTJTO | InputCJPGTJTO, escopo: Escopo, retomada: Retomada | None) -> list:
        # A busca inteira conta como um pedido no intervalo do raspador, que espaça
        # também o inteiro teor e o ementa.php: o WAF conta os pedidos juntos.
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._com_pedidos(_download_mod.cjsg_download_manager, inp, escopo=escopo)(retomada)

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
        """Busca acórdãos no TJTO, com as turmas recursais; monocráticas e sentenças, só com ``tipo_documento``.

        Os acórdãos das duas instâncias vêm na mesma busca, na ordem pedida.
        As monocráticas (``tipo_documento="decisoes"``) custam uma busca por
        instância, porque o portal guarda as turmas recursais junto do 1º
        grau: vêm primeiro as do tribunal, e depois as das turmas. As
        sentenças são só das turmas, porque o tribunal não as tem.

        Args:
            pesquisa: Termo de busca livre. Palavras soltas trazem as decisões
                com qualquer uma delas; para exigir todas, ligue-as com ``E``
                ou ``AND`` (``"dano E moral"``); aspas buscam a frase exata.
            paginas: Páginas 1-based, de 100 decisões; ``None`` baixa todas. Nas
                monocráticas, valem para cada busca: ``paginas=1`` traz a
                primeira de cada instância. A menor página pedida sai
                primeiro, e o total dela descarta as páginas além do fim da
                busca, sem pedi-las, com aviso no logger ``juscraper.tjto``.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJTO) de :class:`InputCJSGTJTO`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            BotChallengeBlockedError: O AWS WAF desafia ou pede CAPTCHA, o que
                acontece depois de algumas buscas seguidas do mesmo IP, antes de
                qualquer página.
            ColetaParcialError: Página que falha (o bloqueio do WAF, por
                exemplo) depois de outra baixada; ``.resultado`` traz as
                anteriores, e a mensagem, as que faltam.
            PaginaInesperadaError: A resposta não é a lista de resultados, ou
                uma página dentro do total vem vazia ou repetida.

        Returns:
            Uma linha por decisão, com o texto que a busca já traz, sem pedido
                a mais. Com ``tipo_documento="acordaos"``, a ementa, em
                ``ementa``, igual à de :meth:`cjsg_ementa`, sem o rodapé de
                citação; com ``"decisoes"`` (monocráticas) ou ``"sentencas"``,
                a decisão inteira, até a assinatura, em ``inteiro_teor``, com um
                parágrafo por linha. A outra coluna fica ``None``. ``instancia``
                diz de quem é a decisão: ``"segundo_grau"`` ou
                ``"turma_recursal"``. ``tipo_decisao`` é ``"acordao"``,
                ``"monocratica"`` ou ``"sentenca"``, pelo ``tipo_documento`` da
                busca.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    # --- cjpg (1o grau) ---

    def cjpg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo_documento: Literal["sentencas", "decisoes"] = "sentencas",
        ordenacao: Literal["ASC", "DESC", "RELEV"] = "DESC",
        numero_processo: str | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        *,
        soementa: bool = False,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas HTML de :meth:`cjpg`, com os mesmos argumentos.

        Returns:
            Uma string HTML por página; com ``retomada``, a pasta, que
                :meth:`cjpg_parse` lê.
        """
        inp = _params.apply_input_pipeline_search(
            self.INPUT_CJPG,
            "TJTOScraper.cjpg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            tipo_documento=tipo_documento,
            ordenacao=ordenacao,
            numero_processo=numero_processo,
            soementa=soementa,
        )
        avisar_lacunas("TJTO", self.LACUNAS_CJPG, inp)
        ressalvar("maximo", "O TJTO conta com o 1º grau as decisões das turmas recursais, que o cjpg tira da tabela.")
        baixar_com_retomada = _pagination.baixar_com_retomada
        return baixar_com_retomada(
            inp,
            tribunal="TJTO",
            metodo="cjpg",
            baixar=lambda retomada: self._buscar(inp, _download_mod.PRIMEIRO_GRAU, retomada),
            opcoes=self._opcoes_da_pasta,
        )

    def cjpg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjpg_download`.

        Args:
            resultados_brutos: Lista de :meth:`cjpg_download`, ou a pasta de ``retomada``.

        Returns:
            O DataFrame de :meth:`cjpg`.
        """
        tabela_da_retomada = _pagination.tabela_da_retomada
        return tabela_da_retomada(resultados_brutos, _parse_mod.cjpg_parse_manager, tribunal="TJTO", metodo="cjpg")

    @overload
    def cjpg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo_documento: Literal["sentencas", "decisoes"] = "sentencas",
        ordenacao: Literal["ASC", "DESC", "RELEV"] = "DESC",
        numero_processo: str | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        *,
        soementa: bool = False,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> TotalDeResultados: ...

    @overload
    def cjpg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo_documento: Literal["sentencas", "decisoes"] = "sentencas",
        ordenacao: Literal["ASC", "DESC", "RELEV"] = "DESC",
        numero_processo: str | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        *,
        soementa: bool = False,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @com_count_only
    def cjpg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo_documento: Literal["sentencas", "decisoes"] = "sentencas",
        ordenacao: Literal["ASC", "DESC", "RELEV"] = "DESC",
        numero_processo: str | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        *,
        soementa: bool = False,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca sentenças e decisões de 1º grau no TJTO, com as condutas de :meth:`cjsg`.

        O portal guarda as turmas recursais junto do 1º grau e não tem filtro
        que as tire: as poucas sentenças e decisões delas que vêm nas páginas
        não entram na tabela, que pode ter menos linhas que o total do portal.
        Elas saem em :meth:`cjsg`, com ``segundo_grau=False``.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa todas.
            tipo_documento: ``"sentencas"``, ou ``"decisoes"``, as do juiz fora
                da sentença, como as liminares.
            ordenacao: ``"DESC"`` (mais recentes), ``"ASC"`` (mais antigos) ou
                ``"RELEV"`` (mais relevantes).
            numero_processo: Número CNJ do processo.
            data_julgamento_inicio: Data inicial de julgamento, como
                ``"01/03/2024"`` ou ``date``.
            data_julgamento_fim: Data final de julgamento, nos mesmos formatos.
            soementa: Se ``True``, busca só no texto da ementa.
            **kwargs: [Filtros](../filtros.md#InputCJPGTJTO) de :class:`InputCJPGTJTO`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, como ``tipo_documento="acordaos"``,
                que o 1º grau não tem.
            BotChallengeBlockedError: O AWS WAF desafia ou pede CAPTCHA antes de
                qualquer página.
            ColetaParcialError: Página que falha depois de outra baixada;
                ``.resultado`` traz as anteriores.
            PaginaInesperadaError: A resposta não é a lista de resultados, ou
                uma página dentro do total vem vazia ou repetida.

        Returns:
            Uma linha por decisão, com as colunas de :meth:`cjsg`, menos
                ``instancia``; ``relator`` traz o juiz, e ``inteiro_teor``, a
                decisão inteira. ``ementa`` vem vazia.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjpg("dano moral", paginas=1)
        """
        brutos = self.cjpg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            tipo_documento=tipo_documento,
            ordenacao=ordenacao,
            numero_processo=numero_processo,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            soementa=soementa,
            **kwargs,
        )
        return self.cjpg_parse(brutos)

    # --- ementa ---

    def cjsg_ementa(self, uuid: str) -> dict:
        """Busca a ementa de um documento pelo UUID, num pedido ao ``ementa.php``.

        O :meth:`cjsg` e o :meth:`cjpg` já trazem o mesmo texto, sem pedido a
        mais: a ementa dos acórdãos em ``ementa`` e a decisão inteira das
        monocráticas e das sentenças em ``inteiro_teor``. Este método serve
        para o documento de que só se tem o ``uuid``, e devolve também o
        rodapé de citação (``rodape_ementa``). Cada pedido conta para o
        bloqueio do AWS WAF, que chega depois de poucas requisições.

        Args:
            uuid: UUID do documento, da coluna ``uuid`` do resultado de
                :meth:`cjsg` ou :meth:`cjpg`.

        Returns:
            Dicionário do ``ementa.php``: ``ementa``, em HTML, ``rodape_ementa``
                e ``numero_processo``; vazio quando o documento não é achado.

        Raises:
            BotChallengeBlockedError: O AWS WAF desafia ou pede CAPTCHA.
            InvalidJSONResponseError: Resposta sem JSON depois das tentativas
                do perfil ``"ementa"``, ou fora da forma
                ``{"response": {"docs": [...]}}``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjsg("dano moral", paginas=1)
            >>> ementa = tjto.cjsg_ementa(df["uuid"].iloc[0])
        """
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return _download_mod.fetch_ementa(self._request_with_retry, uuid)

    # --- inteiro teor ---

    def baixar_acordao(self, uuid: str, diretorio: str | Path | None = None) -> str:
        """Baixa o inteiro teor de um documento da busca, em HTML, como o portal o serve.

        O botão "Inteiro Teor" da busca leva a uma página HTML (ISO-8859-1),
        e não a um PDF. No acórdão, ela traz o voto, o acórdão, o relatório
        e o extrato da ata, um depois do outro. O arquivo é
        gravado como veio; o texto sai, por exemplo, com
        ``juscraper.common.texto.html_para_texto``. Serve também às decisões
        monocráticas e às sentenças, cujo texto já vem na busca, em
        ``inteiro_teor``.

        Um pedido por documento, a 120 s ou mais do anterior, também de uma
        página da busca (ou ``sleep_time``, se maior). O AWS WAF do portal
        conta as buscas e os documentos juntos: de IP de datacenter, o 6º
        pedido recebeu o desafio mesmo com 120 s entre eles (sonda de
        24/12/2026). Pela mesma razão, a falha do servidor tem uma nova
        tentativa só, 120 s depois. O arquivo que já está no destino volta sem
        pedido.

        Args:
            uuid: Coluna ``uuid`` do :meth:`cjsg` ou do :meth:`cjpg`.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                HTML vai para ``<diretorio>/acordaos/<uuid>.html``.

        Raises:
            UuidInvalidoError: ``uuid`` fora da forma do portal (32 dígitos
                hexadecimais), como a célula vazia; antes do pedido. Subclasse
                de ``ValueError``.
            DocumentoNaoEncontradoError: O portal respondeu sem documento (corpo
                vazio), como ao ``uuid`` que ele não conhece; nada é gravado.
            PaginaInesperadaError: O portal respondeu com outra página.
            BotChallengeBlockedError: O AWS WAF desafiou ou pediu CAPTCHA.

        Returns:
            Caminho do HTML gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjsg("dano moral", paginas=1)
            >>> caminho = tjto.baixar_acordao(df["uuid"].iloc[0])
        """
        codigo = _acordao.uuid_da_linha(uuid)
        destino = Path(diretorio if diretorio is not None else self.download_path) / "acordaos" / f"{codigo}.html"

        def pedir() -> bytes:
            # O intervalo que a busca e o ementa.php também marcam: o WAF conta os pedidos juntos.
            with self.intervalo_entre_pedidos.pedido(max(self.sleep_time, _PAUSA_ENTRE_DOCUMENTOS)):
                resposta = self._request_with_retry(
                    "GET", _acordao.DOCUMENTO_URL, params={"uuid": codigo}, perfil="acordao"
                )
            return _acordao.conteudo_do_documento(resposta, codigo)

        return _core_download.baixar_arquivo(destino, pedir)

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o inteiro teor de cada linha da busca, em HTML; ver :meth:`baixar_acordao`.

        Um pedido por linha, na ordem da tabela, a 120 s ou mais do anterior:
        um lote de 20 documentos leva uns 40 minutos. A linha cujo arquivo já
        está em ``diretorio`` não faz pedido, e a falha de uma linha não
        interrompe o lote. O bloqueio do AWS WAF encerra o lote; repita a
        chamada com a mesma ``retomada`` depois de pelo menos 10 minutos.

        Args:
            cjsg: Saída de :meth:`cjsg` ou de :meth:`cjpg`, ou tabela com a
                coluna ``uuid``.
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
                ``motivo_falha``: ``entrada_invalida``, ``nao_encontrado``,
                ``resposta_inesperada`` ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjsg("dano moral", paginas=1)
            >>> df = tjto.baixar_acordaos(df.head(3), diretorio="tjto", retomada="tjto_acordaos")
        """
        inp = _schemas_mod.InputBaixarAcordaosTJTO(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_do_cjsg(
            self.baixar_acordao, inp, _LOTE_ACORDAOS, Chamada("TJTO", "TJTOScraper.baixar_acordaos")
        )
