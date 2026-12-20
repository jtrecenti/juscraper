"""Shared scraper base for the TRF PJe ConsultaPública family (TRF5, TJPE).

Absorbs the near-identical ``client.py`` modules of the PJe
ConsultaPública JSF deployments (refs #84, #294). A concrete tribunal is a thin
subclass that sets ``BASE_URL`` + ``TRIBUNAL_NAME`` (and, when a deployment
diverges, the classe form-field shape). Mirrors ``courts/_esaj/base.py``:

* inherits :class:`HTTPScraper` (session + centralized retry/backoff, refs #281);
* the only per-tribunal divergences are class attributes / one hook, never
  ``if tribunal == ...`` in shared code.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, ClassVar, TypeVar

import numpy as np
import pandas as pd
import requests
from pydantic import ValidationError
from tqdm import tqdm

from ...core.anti_bot import BROWSER_HEADERS
from ...core.base import exigir_inteiro_positivo, recusar_kwargs_sem_efeito
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_RESPOSTA_INESPERADA,
    avisar_falhas_de_processos,
    consultar_em_lote,
    consultar_processo,
    linha_com_colunas,
    linhas_de_processos,
)
from ...core.http import HTTPScraper, RequestPolicy
from ...core.pecas import ConsultaComPecas, Peca, avisar_falhas_da_tabela, baixar_pecas
from ...utils.cnj import cnj_da_entrada, format_cnj, numero_de_processo_valido
from ...utils.pagination.retomada import PastaDeRetomada, Retomada, baixar_com_retomada, tabela_da_retomada
from ...utils.params import raise_on_extra_kwargs
from .download import (
    DETALHE,
    DOCUMENTOS,
    MOVIMENTACOES,
    FormFieldIds,
    SessaoExpiradaError,
    SessaoRenovadaExpiradaError,
    build_search_payload,
    ca_da_busca,
    com_paginas_extras,
    conferir,
    extract_documento_urls,
    extract_form_field_ids,
    fetch_detail,
    fetch_documento,
    fetch_form,
    submit_search,
)
from .parse import COLUNAS_DETALHE, parse_detail
from .schemas import InputCpopgTRF

logger = logging.getLogger("juscraper._trf")

_T = TypeVar("_T")

# Peças seguidas redirecionadas ao login depois de uma renovação certa que
# fazem tratar a sessão renovada como expirada de novo (#859). Uma só pode ser
# a própria peça (sob sigilo, por exemplo), e as boas que vêm depois seguem.
_REDIRECIONADAS_QUE_ENCERRAM = 2


def _detalhe_em_dataframe(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """DataFrame das linhas, com as colunas de :data:`COLUNAS_DETALHE` em ``None`` onde faltam."""
    return pd.DataFrame([linha_com_colunas(row, COLUNAS_DETALHE) for row in rows])


_Consulta = ConsultaComPecas[str]
"""Consulta de um CNJ, com o HTML do detalhe em ``bruto``."""


@dataclass
class _SessaoDasPecas:
    """Se a sessão já foi renovada nas peças de um processo, e o ``ca`` de cada peça na sessão nova.

    ``sem_ca`` diz se alguma peça já saiu sem pedido por faltar o ``ca`` na
    sessão nova, para registrar isso no log uma vez só por processo.
    ``redirecionadas`` conta as peças seguidas que voltaram redirecionadas ao
    login depois da renovação; zera a cada peça baixada.
    """

    renovada: bool = False
    tokens: dict[str, str] = field(default_factory=dict)
    sem_ca: bool = False
    redirecionadas: int = 0


class TRFConsultaScraper(HTTPScraper):
    """Base scraper for a TRF PJe ConsultaPública (1º grau) deployment.

    Subclasses define the class attributes below; everything else is shared.
    """

    #: Deployment root, ``https://.../consultapublica/`` (trailing slash).
    BASE_URL: str = ""
    #: Short name (``"TRF1"``) — drives logging, tqdm, error messages, bot check.
    TRIBUNAL_NAME: str = ""
    #: Pydantic schema validating ``cpopg`` kwargs (``extra="forbid"``).
    INPUT_CPOPG: type[InputCpopgTRF] = InputCpopgTRF
    #: PJe classe form field. Every current deployment uses the ``classeJudicial``
    #: autocomplete; a deployment with another component overrides it.
    CLASSE_FIELD_NAME: str = "classeJudicial"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cpopg": RequestPolicy(timeout=30),
    }

    def __init__(
        self,
        verbose: int = 0,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        max_renovacoes_falhas_seguidas: int | np.integer | None = 2,
        **kwargs: Any,
    ) -> None:
        """Configura a sessão da consulta pública.

        Args:
            verbose: Nível de log.
            download_path: Diretório de downloads.
            sleep_time: Intervalo mínimo, em segundos, do fim de um pedido ao
                começo do seguinte: entre os CNJs, entre as páginas extras de
                uma tabela do detalhe, antes de cada peça e da renovação da
                sessão.
            max_renovacoes_falhas_seguidas: Renovações seguidas da sessão do
                PJe que voltam expiradas e encerram o lote: o portal está
                recusando toda sessão nova, e os CNJs restantes saem com
                ``resposta_inesperada``, sem nova consulta. Uma consulta que
                dá certo zera a conta. ``None`` não encerra.
            **kwargs: ``politica=``, repassado a
                :class:`~juscraper.core.http.HTTPScraper`.

        Raises:
            TypeError: ``max_renovacoes_falhas_seguidas`` não é ``int`` nem
                ``None``, ou veio argumento desconhecido.
            ValueError: ``max_renovacoes_falhas_seguidas`` menor que 1.
        """
        exigir_inteiro_positivo("max_renovacoes_falhas_seguidas", max_renovacoes_falhas_seguidas, aceita_none=True)
        super().__init__(
            self.TRIBUNAL_NAME,
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )
        self.max_renovacoes_falhas_seguidas = max_renovacoes_falhas_seguidas
        # Ids do formulário da sessão atual; ``None`` pede um novo GET do formulário.
        self._field_ids: FormFieldIds | None = None
        # Renovações seguidas cuja sessão nova voltou expirada, desde a última consulta que deu certo.
        self._renovacoes_falhas = 0

    def _configure_session(self, session: requests.Session) -> None:
        """Send a browser-realistic header set (overrides the juscraper UA).

        The set was tuned against the Akamai bot manager of TRF3's former JSF
        portal, which stalled on stripped requests. TRF1 and TRF5 are more
        lenient, and the Chrome-flavoured headers keep the session priming
        predictable across the family.
        Mirrors how TJCE customizes its session in the eSAJ family.
        """
        session.headers.update(BROWSER_HEADERS)

    # --- per-tribunal hook ----------------------------------------------

    def _classe_payload_fields(self, field_ids: FormFieldIds) -> dict[str, str]:
        """Build the classe (+ date) slice of the search payload.

        Default = TRF1 shape: the ``classeJudicial`` autocomplete (with its
        paired ``sgbClasseJudicial_selection``) plus the ``dataAutuacaoDecoration``
        date block. A deployment with another classe component overrides this.
        """
        return {
            f"fPP:{field_ids.classe}:classeJudicial": "",
            f"fPP:{field_ids.classe}:sgbClasseJudicial_selection": "",
            "fPP:dataAutuacaoDecoration:dataAutuacaoInicioInputDate": "",
            "fPP:dataAutuacaoDecoration:dataAutuacaoFimInputDate": "",
        }

    # --- internal helpers -----------------------------------------------

    def _ensure_field_ids(self) -> FormFieldIds:
        """Fetch the form once per session and memoize the auto-generated IDs.

        O ``GET`` do formulário é também o que abre a sessão do PJe; depois
        de :meth:`_renovar_sessao`, ele é refeito.
        """
        if self._field_ids is None:
            form_html = fetch_form(self, self.BASE_URL)
            self._field_ids = extract_form_field_ids(form_html, self.CLASSE_FIELD_NAME, self.TRIBUNAL_NAME)
            logger.debug("%s field IDs: %s", self.TRIBUNAL_NAME, self._field_ids)
        return self._field_ids

    def _renovar_sessao(self) -> None:
        """Esquece o que é da sessão atual; o próximo :meth:`_ensure_field_ids` pede o formulário de novo.

        Os ids do formulário são, hoje, o único estado da sessão guardado no
        raspador; o cookie novo vem na resposta do ``GET``. Os cookies não são
        apagados, para não perder os de fora do PJe (o ``aws-waf-token`` do
        TJPE).
        """
        self._field_ids = None

    def _em_sessao_renovada(self, refazer: Callable[[], _T]) -> _T:
        """Renova a sessão e chama ``refazer`` nela, contando a renovação que volta expirada.

        Raises:
            SessaoExpiradaError: A sessão nova também voltou expirada.
        """
        self._renovar_sessao()
        self.intervalo_entre_pedidos.marcar_pedido()  # o pedido que voltou expirado, que acabou de chegar
        try:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resultado = refazer()
        except SessaoExpiradaError:
            self._renovacoes_falhas += 1
            raise
        self._renovacoes_falhas = 0
        return resultado

    def _sessao_recusada_sempre(self, _consultas: list[_Consulta]) -> bool:
        """Se as últimas ``max_renovacoes_falhas_seguidas`` renovações da sessão voltaram expiradas."""
        limite = self.max_renovacoes_falhas_seguidas
        if limite is None or self._renovacoes_falhas < limite:
            return False
        logger.warning(
            "%s: a sessão renovada voltou expirada %d vezes seguidas; os CNJs restantes, se houver, saem "
            "resposta_inesperada sem consulta.",
            self.TRIBUNAL_NAME, self._renovacoes_falhas,
        )
        return True

    def _validar(self, id_cnj: str | Iterable[str], metodo: str, /, **kwargs: Any) -> tuple[InputCpopgTRF, list[str]]:
        """Valida via pydantic e devolve a entrada validada e os CNJs, os válidos sem a máscara.

        O item inválido da coleção segue como veio e sai ``entrada_invalida``
        em :meth:`_consultar`, sem pedido.

        ``metodo`` é o método público chamado, citado no ``TypeError`` de kwarg
        desconhecido e, pelo ``context`` da validação, no aviso do schema
        (:class:`~juscraper.schemas.DownloadPecasMixin`).
        """
        rotulo = self._rotulo(metodo)
        try:
            inp = self.INPUT_CPOPG.model_validate({"id_cnj": id_cnj, **kwargs}, context={"metodo": rotulo})
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, rotulo, schema_cls=self.INPUT_CPOPG)
            raise
        return inp, [cnj_da_entrada(c) for c in inp.id_cnj]

    def _fetch_one(self, id_cnj_clean: str) -> str | None:
        """Run the search/detail flow for a single CNJ.

        Returns the detail HTML with all movimentação and documento pages
        spliced in, or ``None`` when the public consultation has nothing for
        the CNJ. PJe renders each table 15 rows at a time behind a Richfaces
        slider, so tables with > 15 rows need additional POSTs to surface the
        remaining pages.

        Cada resposta é conferida antes de ser lida: a página de erro com
        HTTP 200 e a contagem de linhas que não bate com o paginador levantam
        :class:`~juscraper.core.exceptions.PaginaInesperadaError`, que
        :meth:`cpopg` registra como ``resposta_inesperada``.

        A sessão do PJe expira num lote longo, e a busca ou uma página do
        paginador volta como o redirecionamento para o login
        (:class:`~juscraper.courts._trf.download.SessaoExpiradaError`). Aí a
        sessão é renovada com um novo ``GET`` do formulário e o CNJ é
        tentado uma vez mais; se a sessão voltar expirada, o erro propaga e
        o CNJ sai ``resposta_inesperada``. Sem a renovação, todos os CNJs
        seguintes do lote sairiam assim. As peças (``download_pecas=True``)
        renovam a sessão por conta própria (:meth:`_pecas_do_processo`).
        """
        try:
            detalhe = self._fetch_one_na_sessao(id_cnj_clean)
        except SessaoExpiradaError as exc:
            logger.info("%s Renovando a sessão e tentando %s de novo.", exc, id_cnj_clean)
            return self._em_sessao_renovada(lambda: self._fetch_one_na_sessao(id_cnj_clean))
        self._renovacoes_falhas = 0
        return detalhe

    def _fetch_one_na_sessao(self, id_cnj_clean: str) -> str | None:
        """Busca, detalhe e páginas extras de um CNJ na sessão atual (abre a sessão se preciso)."""
        ids = self._ensure_field_ids()
        classe_fields = self._classe_payload_fields(ids)
        payload = build_search_payload(format_cnj(id_cnj_clean), ids, classe_fields)
        search_html = submit_search(self, self.BASE_URL, payload)
        ca = ca_da_busca(search_html, self.TRIBUNAL_NAME)
        if not ca:
            return None
        detail = fetch_detail(self, self.BASE_URL, ca)
        # A página 2 das tabelas e a 1ª peça esperam o intervalo desde o detalhe.
        self.intervalo_entre_pedidos.marcar_pedido()
        for tabela in (MOVIMENTACOES, DOCUMENTOS):
            detail = com_paginas_extras(self, detail, tabela, ca)
        return detail

    def _baixar(
        self, cnjs: list[str], pecas_dir: str | None = None, retomada: Retomada | None = None
    ) -> list[_Consulta]:
        """A consulta de cada CNJ, na ordem da entrada.

        Com ``pecas_dir``, as peças de cada processo são baixadas logo depois
        do seu detalhe, na mesma sessão. Um CNJ que falha sai com ``html``
        ``None`` e o motivo, e o lote segue. O bloqueio anti-bot vale para a sessão
        inteira: ele encerra o lote, e o CNJ bloqueado (no detalhe ou nas
        peças) e os seguintes saem com ``bloqueio_anti_bot`` sem novos
        pedidos; os anteriores ficam com detalhe e peças. Processo ausente da
        consulta pública sai com ``html`` ``None`` sem motivo. Uma peça que falha fora do
        bloqueio vai para a lista de peças que falharam, com o motivo, e as
        demais seguem. ``ExtraAusenteError`` (extra ``juscraper[navegador]`` ausente)
        propaga. O lote também é encerrado pelo teto de renovações da sessão
        (:meth:`_sessao_recusada_sempre`). Com ``retomada``, cada CNJ vai para
        a pasta como a linha que :meth:`_tabela` dá a ele (unidade ``item``),
        e o processo com peça que falhou por motivo passageiro é pedido de novo
        na retomada (:meth:`~juscraper.core.pecas.ConsultaComPecas.motivo_na_pasta`).
        """
        self._renovacoes_falhas = 0
        return consultar_em_lote(
            tqdm(cnjs, desc=f"{self.TRIBUNAL_NAME} cpopg"),
            lambda cnj: self._consultar(cnj, pecas_dir),
            # A renovação que falha nas peças encerra o lote numa linha lida, sem motivo.
            lambda motivo: _Consulta(None, motivo or MOTIVO_RESPOSTA_INESPERADA, [], []),
            sleep_time=self.sleep_time,
            encerrar=self._sessao_recusada_sempre,
            retomada=retomada,
            tabela_do_item=lambda cnj, consulta: self._tabela([consulta], [cnj], pecas=pecas_dir is not None),
            motivo_na_pasta=ConsultaComPecas.motivo_na_pasta,
        )

    def _baixar_na_pasta(self, inp: InputCpopgTRF, cnjs: list[str], pecas_dir: str | None) -> str:
        """O lote com a pasta de ``inp.retomada``; devolve a pasta, com a linha de cada CNJ."""
        return str(baixar_com_retomada(
            inp,
            tribunal=self.TRIBUNAL_NAME,
            metodo="cpopg",
            unidade="item",
            baixar=lambda retomada: self._baixar(cnjs, pecas_dir, retomada),
        ))

    def _tabela(self, consultas: list[_Consulta], cnjs: list[str], *, pecas: bool) -> pd.DataFrame:
        """As linhas das ``consultas``, como no :meth:`cpopg`; com ``pecas``, as colunas das peças."""
        htmls = [c.bruto for c in consultas]
        rows = linhas_de_processos(cnjs, htmls, [c.motivo for c in consultas], parse=parse_detail, logger=logger)
        df = _detalhe_em_dataframe(rows)
        if pecas:
            df["pecas"] = [c.pecas for c in consultas]
            # Os stubs do pandas não aceitam coluna de listas.
            df["pecas_falhas"] = [c.pecas_falhas for c in consultas]  # type: ignore[assignment]
        return df

    def _consultar(self, cnj: str, pecas_dir: str | None) -> _Consulta:
        """A consulta de um CNJ (peças só com ``pecas_dir``)."""
        html, motivo = consultar_processo(
            self._fetch_one, cnj, tribunal=self.TRIBUNAL_NAME, logger=logger, valido=numero_de_processo_valido,
        )
        if html is None or pecas_dir is None:
            return _Consulta(html, motivo, [], [])
        return self._pecas_do_processo(cnj, html, pecas_dir)

    def _rotulo(self, metodo: str) -> str:
        """``<TRIBUNAL>Scraper.<metodo>``, o método público que avisos e erros citam.

        Vem de ``TRIBUNAL_NAME``, não da classe: no TJPE, quem o usuário chama
        é o ``TJPEScraper``, que delega a esta classe.
        """
        return f"{self.TRIBUNAL_NAME}Scraper.{metodo}"

    def _avisar(self, cnjs: list[str], motivos: list[str | None], metodo: str) -> None:
        """Um ``UserWarning`` com os CNJs que falharam, atribuído ao método público ``metodo``."""
        avisar_falhas_de_processos(cnjs, motivos, self._rotulo(metodo))

    # --- public API ------------------------------------------------------

    def cpopg_download(
        self,
        id_cnj: str | Iterable[str],
        **kwargs: Any,
    ) -> list[str | None] | str:
        """Baixa o HTML do detalhe de cada ``id_cnj``.

        Falhas individuais não interrompem o lote; um bloqueio anti-bot
        encerra o lote e os CNJs restantes saem ``None``. As falhas entram num
        único ``UserWarning`` ao fim; :meth:`cpopg` traz o motivo de cada uma
        em ``motivo_falha``. Não baixa as peças: ``download_pecas=True`` ou um
        ``diretorio`` levantam ``TypeError``; para elas, usar :meth:`cpopg`
        com ``download_pecas=True``.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            **kwargs: Só ``retomada``, como em :meth:`cpopg`;
                ``download_pecas=True`` e um ``diretorio``, que só valem no
                :meth:`cpopg`, levantam ``TypeError``.

        Returns:
            Lista na ordem da entrada, com o HTML do detalhe de cada CNJ.
                ``None`` indica processo que a consulta pública não devolveu:
                sigilo, CNJ inexistente ou falha da requisição. Com
                ``retomada``, a pasta, com a linha de :meth:`cpopg` de cada CNJ,
                que :meth:`cpopg_parse` lê.

        Raises:
            TypeError: Kwarg desconhecido, ``download_pecas=True`` ou um
                ``diretorio``.
        """
        recusar_kwargs_sem_efeito(
            kwargs, self.INPUT_CPOPG, ("download_pecas", "diretorio"), self._rotulo("cpopg_download"),
            "para baixar as peças, use cpopg(..., download_pecas=True)",
        )
        inp, cnjs = self._validar(id_cnj, "cpopg_download", **kwargs)
        if inp.retomada is not None:
            pasta = self._baixar_na_pasta(inp, cnjs, None)
            avisar_falhas_da_tabela(self.cpopg_parse(pasta), self._rotulo("cpopg_download"))
            return pasta
        consultas = self._baixar(cnjs)
        self._avisar(cnjs, [c.motivo for c in consultas], "cpopg_download")
        return [c.bruto for c in consultas]

    def cpopg_parse(
        self,
        htmls: list[str | None] | PastaDeRetomada,
        id_cnj_list: list[str] | None = None,
    ) -> pd.DataFrame:
        """Transforma a saída de :meth:`cpopg_download` num DataFrame, uma linha por CNJ.

        A entrada ``None`` vira linha com ``id_cnj`` e ``None`` nas demais
        colunas, para separar "consultado, mas ausente" de "nunca consultado".
        Um HTML que sobreviveu ao download mas falhou no parse, ou que não é o
        detalhe do processo (a página "Acesso negado!", o desafio do WAF), vira
        linha só com ``id_cnj`` preenchido, com ``UserWarning``, e o lote
        continua. As colunas do detalhe existem mesmo quando nenhum HTML foi lido. Sem a
        coluna ``motivo_falha``: um ``None`` vindo de :meth:`cpopg_download`
        pode ser processo ausente ou requisição que falhou, e só :meth:`cpopg`
        sabe qual.

        Args:
            htmls: Lista devolvida por :meth:`cpopg_download`, com o HTML ou
                ``None`` de cada CNJ, ou a pasta de ``retomada``.
            id_cnj_list: CNJs na mesma ordem de ``htmls``; obrigatório com a
                lista, dispensado com a pasta.

        Returns:
            Uma linha por CNJ, com as colunas de :meth:`cpopg`, exceto
                ``motivo_falha`` (que vem com a pasta).

        Raises:
            TypeError: Lista sem ``id_cnj_list``.
            ValueError: Quando ``htmls`` e ``id_cnj_list`` têm tamanhos
                diferentes.
        """
        if isinstance(htmls, (str, os.PathLike)):
            return tabela_da_retomada(
                htmls, lambda _: self._tabela([], [], pecas=False), tribunal=self.TRIBUNAL_NAME, metodo="cpopg",
            )
        if id_cnj_list is None:
            raise TypeError(f"{self._rotulo('cpopg_parse')} exige id_cnj_list com a lista de htmls")
        if len(htmls) != len(id_cnj_list):
            raise ValueError(
                "htmls and id_cnj_list must have the same length "
                f"({len(htmls)} != {len(id_cnj_list)})"
            )
        rows = linhas_de_processos(
            id_cnj_list,
            htmls,
            [None] * len(htmls),
            parse=lambda html: parse_detail(conferir(html, DETALHE, self.TRIBUNAL_NAME)),
            logger=logger,
        )
        self._avisar(id_cnj_list, [r.pop(COLUNA_MOTIVO_FALHA) for r in rows], "cpopg_parse")
        return _detalhe_em_dataframe(rows)

    def cpopg(
        self,
        id_cnj: str | Iterable[str],
        *,
        download_pecas: bool = False,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Consulta CPOPG: baixa o detalhe, parseia e (opcional) baixa peças.

        Por default retorna apenas os metadados + movimentações + lista de
        documentos (id/data/descrição). Para também baixar os arquivos das
        peças (HTML viewer do PJe), passe ``download_pecas=True`` + um
        ``diretorio``. As peças vão para ``<diretorio>/<cnj>/<id>.html`` e a
        coluna ``pecas`` no DataFrame ganha a lista de caminhos por processo.

        ``download_pecas`` vive como flag aqui (em vez de um
        ``cpopg_download_pecas`` separado) porque os tokens ``ca`` que
        identificam cada peça estão amarrados à conversa Seam que produziu o
        detalhe — peças precisam ser baixadas na mesma ``requests.Session``.
        Manter as duas etapas numa só chamada evita refazer o GET do detalhe
        para cada peça.

        Args:
            id_cnj: CNJ único ou lista.
            download_pecas: Se ``True``, baixa as peças junto; a peça que já
                está em ``diretorio`` (arquivo não vazio) não é pedida de novo.
                Default ``False``.
            diretorio: Onde gravar as peças. Sobrescreve ``download_path``
                para esta chamada. Quando omitido, usa ``download_path`` (que
                vira um ``tempfile.mkdtemp()`` se nada for passado ao construtor).
                Só tem efeito com ``download_pecas=True``.
            **kwargs: Só o argumento abaixo; nome desconhecido levanta
                ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada CNJ vai para ela assim que consultado, e
                  repetir a chamada com os mesmos CNJs e a mesma pasta
                  consulta só os que faltam ou que falharam por motivo
                  passageiro, também numa peça (e aí só as peças que
                  faltam); a tabela devolvida é a da pasta. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Returns:
            DataFrame com uma linha por CNJ. Colunas: ``id_cnj``, ``processo``,
                ``classe``, ``assunto``, ``data_distribuicao``, ``orgao_julgador``,
                ``jurisdicao``, ``endereco_orgao``, ``polo_ativo``, ``polo_passivo``,
                ``movimentacoes``, ``documentos`` (metadados) e ``motivo_falha``.
                Quando ``download_pecas=True``, ganha ainda a coluna ``pecas`` com
                a lista de caminhos salvos e a coluna ``pecas_falhas`` com as peças
                que não puderam ser baixadas, cada uma como
                ``{"id": <id da peça>, "motivo_falha": <motivo>}``, no mesmo
                vocabulário. A falha no download de uma peça não afeta ``motivo_falha`` do
                processo nem as outras peças, e as falhas de peça saem num
                ``UserWarning`` próprio ao fim. Num bloqueio anti-bot nas peças,
                a bloqueada e as seguintes, que não são pedidas, entram em
                ``pecas_falhas`` com ``bloqueio_anti_bot``; esse bloqueio sai só
                no aviso dos processos, pelo ``motivo_falha`` da linha. Um erro
                ao gravar uma peça (disco cheio, sem permissão) encerra as peças
                daquele processo: a peça e as seguintes, que não são pedidas,
                entram em ``pecas_falhas`` com ``erro_de_gravacao``, a linha
                sai com o detalhe e esse ``motivo_falha``, que, como o bloqueio,
                sai só no aviso dos processos e encerra o lote: os CNJs
                seguintes saem com ``erro_de_gravacao``, sem pedido. A sessão do PJe
                que expira no meio das peças é renovada uma vez por processo, e
                as peças que faltam são pedidas na sessão nova, com o ``ca`` do
                detalhe refeito. Se a sessão nova também voltar expirada, a peça
                da vez e as seguintes entram em ``pecas_falhas`` com
                ``resposta_inesperada``, e as seguintes não são pedidas; a peça
                que o detalhe refeito não traz entra assim também, sem novo
                pedido, já que o ``ca`` antigo não vale na sessão nova.

                ``motivo_falha`` é ``None`` quando a consulta respondeu, inclusive
                para processo ausente ou sob sigilo (linha só com ``id_cnj``
                preenchido). Quando a requisição de um CNJ falha, a linha sai só
                com ``id_cnj`` e o motivo preenchidos, no vocabulário de
                :data:`juscraper.core.failures.MOTIVOS_FALHA`, e o lote segue; o
                HTML fora do formato conhecido sai ``resposta_inesperada``. As
                falhas entram num único ``UserWarning`` ao fim
                (:class:`~juscraper.core.exceptions.BloqueioAntiBotWarning` quando
                há bloqueio anti-bot).

                Um bloqueio anti-bot vale para a sessão inteira: o lote para no
                CNJ bloqueado, sem novos pedidos, e ele e os seguintes saem com
                ``bloqueio_anti_bot``. As linhas anteriores são preservadas. Com
                ``download_pecas=True``, as peças de cada processo são baixadas
                logo depois do seu detalhe: os processos anteriores ao bloqueio
                saem com detalhe e peças, e o bloqueado nas peças sai com
                ``bloqueio_anti_bot``, o detalhe e as peças já salvas. Aguarde
                alguns minutos ou troque de IP e peça de novo só as linhas com
                ``motivo_falha``. A sessão renovada que volta expirada
                ``max_renovacoes_falhas_seguidas`` vezes seguidas (parâmetro
                do construtor, default 2) também encerra o lote: os CNJs
                seguintes saem ``resposta_inesperada``, sem novos pedidos.

        Raises:
            TypeError: Kwarg desconhecido.

        Avisos:
            ``UserWarning``: ``diretorio`` sem ``download_pecas=True``. A
            consulta segue, sem as peças.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf1 = jus.scraper("trf1")  # ou "trf5"
            >>> df = trf1.cpopg("0000000-00.0000.0.00.0000")
        """
        inp, cnjs = self._validar(
            id_cnj,
            "cpopg",
            download_pecas=download_pecas,
            diretorio=diretorio,
            **kwargs,
        )
        pecas_dir = self._pasta_das_pecas(diretorio=inp.diretorio, download_pecas=inp.download_pecas)
        if inp.retomada is None:
            df = self._tabela(self._baixar(cnjs, pecas_dir), cnjs, pecas=download_pecas)
        else:
            pasta = self._baixar_na_pasta(inp, cnjs, pecas_dir)
            df = tabela_da_retomada(
                pasta,
                lambda _: self._tabela([], [], pecas=download_pecas),
                tribunal=self.TRIBUNAL_NAME,
                metodo="cpopg",
            )
        avisar_falhas_da_tabela(df, self._rotulo("cpopg"))
        return df

    def _pecas_do_processo(
        self, cnj: str, html: str, base_dir: str
    ) -> _Consulta:
        """A consulta de um processo com as peças, gravadas em ``<base_dir>/<cnj>/<idProcessoDoc>.html``.

        A peça que já está lá (arquivo não vazio) não é pedida de novo
        (:func:`~juscraper.core.pecas.baixar_pecas`). O bloqueio anti-bot e o erro ao gravar uma peça param as peças do
        processo (:func:`~juscraper.core.pecas.baixar_pecas`), e a consulta
        sai com ``bloqueio_anti_bot`` ou ``erro_de_gravacao``, que encerram
        também o lote (:data:`~juscraper.core.failures.MOTIVOS_QUE_ENCERRAM`).

        A sessão que expira no meio das peças é renovada uma vez por processo
        (:meth:`_peca`). A peça sem ``ca`` na sessão nova vai para as falhas
        com ``resposta_inesperada``, sem pedido e sem a pausa de
        ``sleep_time``. Se a sessão renovada expira de novo (a 2ª peça
        seguida redirecionada ao login), essa peça e as restantes saem com
        ``resposta_inesperada``, sem pedido, e o processo também, para que a
        ``retomada`` o peça de novo
        (:func:`~juscraper.core.pecas.encerrar_pecas`).
        """
        proc_dir = Path(base_dir) / cnj
        sessao = _SessaoDasPecas()

        def pedir(ca: str, doc_id: str) -> bytes | dict[str, Any]:
            content = self._peca(cnj, ca, doc_id, sessao)
            if content is None:
                return {"id": doc_id, COLUNA_MOTIVO_FALHA: MOTIVO_RESPOSTA_INESPERADA}
            return content

        pecas = [
            Peca(doc_id, proc_dir / f"{doc_id}.html", partial(pedir, ca, doc_id))
            for ca, doc_id in extract_documento_urls(html)
        ]
        return baixar_pecas(html, pecas, rotulo=f"{self.TRIBUNAL_NAME}, processo {cnj}", logger=logger)

    def _peca(self, cnj: str, ca: str, doc_id: str, sessao: _SessaoDasPecas) -> bytes | None:
        """O conteúdo da peça ``doc_id``, renovando a sessão uma vez por processo se ela expirou.

        Na renovação, a busca e o detalhe são refeitos, e o ``ca`` de cada
        peça passa a ser o do detalhe novo, achado pelo ``idProcessoDoc``.
        Depois dela, a peça só é pedida com esse ``ca``, porque o antigo não
        vale na sessão nova. A peça sem ``ca`` novo (a renovação falhou, a
        busca nova não achou o processo ou o detalhe refeito não traz a peça)
        não é pedida, e o retorno é ``None``.

        A renovação conta como certa (:meth:`_em_sessao_renovada`) quando a
        sessão nova refaz busca e detalhe. A peça que volta redirecionada
        mesmo assim não conta como renovação falha: pode ser a peça, e não a
        sessão, e com ``max_renovacoes_falhas_seguidas=1`` encerraria o lote.
        A peça isolada vai só ela para as falhas; a 2ª seguida
        (``_REDIRECIONADAS_QUE_ENCERRAM``) indica que a sessão renovada
        expirou, e as restantes não são pedidas (#859).

        Raises:
            SessaoRenovadaExpiradaError: A 2ª peça seguida voltou
                redirecionada ao login depois da renovação.
            SessaoExpiradaError: A peça voltou redirecionada ao login depois
                da renovação, ou a sessão nova também voltou expirada.
        """
        ca_na_sessao = sessao.tokens.get(doc_id) if sessao.renovada else ca
        if ca_na_sessao is None:
            if not sessao.sem_ca:
                sessao.sem_ca = True
                logger.warning(
                    "%s: sem ca da peça %s do %s depois da tentativa de renovar a sessão (renovação falha, "
                    "processo não achado na busca nova ou peça fora do detalhe refeito); ela e as outras peças "
                    "sem ca na sessão nova vão para pecas_falhas sem ser pedidas.",
                    self.TRIBUNAL_NAME, doc_id, cnj,
                )
            return None
        # O intervalo vale também antes da 1ª peça e da peça refeita na sessão
        # nova, que vêm logo depois de um detalhe (:meth:`_fetch_one_na_sessao`).
        try:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                conteudo = fetch_documento(self, self.BASE_URL, ca_na_sessao, doc_id)
        except SessaoExpiradaError as exc:
            if sessao.renovada:
                sessao.redirecionadas += 1
                if sessao.redirecionadas >= _REDIRECIONADAS_QUE_ENCERRAM:
                    raise self._sessao_renovada_expirada(cnj, doc_id) from exc
                raise
            sessao.renovada = True  # mesmo que a renovação falhe
            logger.info("%s Renovando a sessão e refazendo o detalhe de %s para as peças que faltam.", exc, cnj)
            detalhe = self._em_sessao_renovada(lambda: self._fetch_one_na_sessao(cnj))
        else:
            sessao.redirecionadas = 0
            return conteudo
        sessao.tokens = {d: c for c, d in extract_documento_urls(detalhe or "")}
        return self._peca(cnj, ca, doc_id, sessao)

    def _sessao_renovada_expirada(self, cnj: str, doc_id: str) -> SessaoRenovadaExpiradaError:
        """O erro que encerra as peças de ``cnj``; a mensagem é a linha do log do encerramento."""
        return SessaoRenovadaExpiradaError(
            f"{self.TRIBUNAL_NAME} peça: a peça {doc_id} do {cnj} é a {_REDIRECIONADAS_QUE_ENCERRAM}ª seguida "
            "redirecionada ao login depois da renovação da sessão; a sessão renovada expirou de novo, e as peças "
            "restantes do processo vão para pecas_falhas sem ser pedidas."
        )
