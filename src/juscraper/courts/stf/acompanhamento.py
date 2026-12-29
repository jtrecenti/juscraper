"""A consulta do acompanhamento processual do STF, no portal de processos (``portal.stf.jus.br``)."""
from __future__ import annotations

import logging
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from juscraper.common.sob_demanda import modulo_sob_demanda, pd, requests
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.http import HTTPScraper

from ._tipos import Aba

if TYPE_CHECKING:
    from juscraper.common import celula as _celula
    from juscraper.core import failures as _failures
    from juscraper.core import waf as _waf
    from juscraper.utils import consulta_em_lote as _consulta_em_lote
    from juscraper.utils import pagination as _pagination

    from . import pecas as _pecas_mod
    from . import processos as _processos
    from . import processos_schemas as _schemas
    from .pecas import Pedido
    from .processos import ConsultaDoProcesso
else:
    _celula = modulo_sob_demanda("juscraper.common.celula")
    _failures = modulo_sob_demanda("juscraper.core.failures")
    _waf = modulo_sob_demanda("juscraper.core.waf")
    _consulta_em_lote = modulo_sob_demanda("juscraper.utils.consulta_em_lote")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _pecas_mod = modulo_sob_demanda("juscraper.courts.stf.pecas")
    _processos = modulo_sob_demanda("juscraper.courts.stf.processos")
    _schemas = modulo_sob_demanda("juscraper.courts.stf.processos_schemas")

logger = logging.getLogger("juscraper.stf")

# Tira os cabeçalhos da API de jurisprudência, que a sessão manda por padrão.
HEADERS_DE_PAGINA = {"Accept": "text/html,application/pdf,*/*;q=0.8", "Origin": None, "Referer": None}


def _levantar_bloqueio(resposta: requests.Response) -> None:
    """Para na primeira recusa: insistir com o portal só prolonga o bloqueio.

    O portal não desafiou nem recusou nenhum pedido até 27/12/2026; o 403 foi
    medido em outro endereço do STF (``transparencia.stf.jus.br``), depois de
    umas 15 páginas.
    """
    if _waf.eh_desafio_waf(resposta):
        raise BotChallengeBlockedError(
            "STF", resposta.url, bot_manager="AWS WAF",
            mensagem="O portal de processos do STF respondeu com o desafio JavaScript do AWS WAF, que esta consulta "
            "não resolve. Aguarde alguns minutos e, se ele continuar, abra uma issue no juscraper.",
        )
    if resposta.status_code == 403:
        raise BotChallengeBlockedError("STF", resposta.url, bot_manager="WAF")


class AcompanhamentoSTFMixin(HTTPScraper):
    """O acompanhamento processual do :class:`~juscraper.courts.stf.client.STFScraper`."""

    def _pedir_ao_portal(self, url: str, **kwargs: Any) -> requests.Response:
        """GET no portal de processos, com a pausa entre pedidos e a parada no bloqueio."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._request_with_retry(
                "GET", url, on_response=_levantar_bloqueio, perfil="pecas", headers=HEADERS_DE_PAGINA, **kwargs
            )

    def _incidente(self, pedido: Pedido) -> str:
        if pedido.incidente is not None:
            return pedido.incidente
        resposta = self._pedir_ao_portal(
            _pecas_mod.BUSCA_POR_NUMERO_URL,
            params={"classe": pedido.classe, "numeroProcesso": pedido.numero},
            allow_redirects=False,
        )
        return _pecas_mod.incidente_da_resposta(resposta, f"{pedido.classe} {pedido.numero}")

    def _pagina_do_processo(self, url: str, incidente: str) -> str:
        # O portal não declara o charset no cabeçalho HTTP, e o ``requests`` leria em ISO-8859-1.
        return self._pedir_ao_portal(url, params={"incidente": incidente}).content.decode("utf-8", errors="replace")

    def _consultar_processo(self, entrada: object, abas: list[Aba]) -> ConsultaDoProcesso:
        """O cabeçalho e as ``abas`` de um processo, ou a linha com o motivo da falha."""
        incidente = None
        with _failures.capturar_falha_do_item() as falha:
            incidente = self._incidente(_pecas_mod.exigir_pedido(entrada))
            cabecalho = _processos.parse_cabecalho(
                self._pagina_do_processo(_processos.CABECALHO_URL, incidente), incidente
            )
            return _processos.ler_processo(
                cabecalho,
                {aba: self._pagina_do_processo(_processos.ENDERECO_DA_ABA[aba], incidente) for aba in abas},
            )
        logger.warning("STF: erro ao consultar %s: %s", entrada, falha.exc)
        return _sem_processo(entrada, falha.motivo, incidente)

    def consultar_processos(
        self,
        processos: str | Iterable[str | int | None],
        abas: Aba | list[Aba] | None = None,
        *,
        retomada: str | Path | None = None,
    ) -> dict[str, pd.DataFrame]:
        """Consulta o acompanhamento processual de cada processo no portal do STF.

        Cada processo custa um pedido pelo cabeçalho, um por aba e, para quem
        vem por classe e número, mais um para achar o incidente: quatro, no
        padrão. Peça só as abas de que precisa.

        Args:
            processos: Classe e número (``"ADI 4277"``) ou o incidente, o número
                interno do STF que aparece no endereço do processo no portal
                (``"1480210"``), ou uma coleção deles.
            abas: As abas a trazer: ``informacoes``, ``partes``, ``andamentos``,
                ``decisoes`` e ``deslocamentos``, uma ou várias. ``None`` traz
                ``partes`` e ``andamentos``; ``[]``, só o cabeçalho.
            retomada: Pasta da coleta retomável: repetir a chamada pede só os
                processos que faltam ou que falharam por motivo passageiro.

        Raises:
            TypeError: ``processos`` que não é texto nem coleção.
            ValidationError: Aba que não existe.
            PastaRecusadaError: Pasta de ``retomada`` de outra coleta.
            ColetaParcialError: Com ``retomada``, o bloqueio do portal com processos por pedir.

        Returns:
            Um dicionário de tabelas, ligadas por ``processo`` e ``incidente``. ``processos``
                tem uma linha por processo pedido, com ``classe``, ``id_cnj`` (o número único),
                ``relator``, ``relator_acordao``, ``relator_ultimo_incidente``, ``ultimo_incidente``,
                ``meio``, ``publicidade``, ``marcadores`` e ``motivo_falha``. A aba
                ``informacoes`` acrescenta a ela ``assunto``, ``data_protocolo``, ``orgao_origem``,
                ``origem``, ``numero_origem``, ``volumes``, ``folhas`` e ``apensos``. Cada outra aba
                é uma tabela: ``partes`` (``tipo``, ``nome`` e ``oab``; o advogado é uma linha, depois
                da parte), ``andamentos`` e ``decisoes`` (``data``, ``movimento``, ``julgador``,
                ``observacao``, ``invalido``, para o andamento que o portal risca, e ``documentos``, com
                ``titulo`` e ``url``; o portal corta em cerca de 1.000 caracteres a ``observacao`` de
                alguns julgamentos, e o texto inteiro está no documento) e ``deslocamentos``
                (``destino``, ``remetente``, ``data_envio``, ``data_recebimento`` e ``guia``).
                A aba que não foi pedida não entra no dicionário. O dado que o portal não traz sai
                vazio. O processo que falha, mesmo que numa aba só, sai apenas em ``processos``, com
                ``motivo_falha``, num ``UserWarning`` ao fim.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> tabelas = stf.consultar_processos(["ADI 4277", "Rcl 11000"])
            >>> partes = tabelas["partes"]
            >>> amici = partes[partes["tipo"].str.startswith("AM. CURIAE")]
        """
        inp = _schemas.InputConsultarProcessosSTF.model_validate(
            {"processos": processos, "abas": abas, "retomada": retomada}
        )
        # O lote só reconhece a repetição de textos: o incidente em número seria pedido de novo.
        entradas = [str(entrada) if isinstance(entrada, int) else entrada for entrada in inp.processos]
        lote = _consulta_em_lote.LoteDeItens[object, "ConsultaDoProcesso"](
            lambda entrada: self._consultar_processo(entrada, inp.abas),
            _sem_processo,
            sleep_time=0,  # o intervalo é por pedido: um processo leva vários
            valido=lambda entrada: _pecas_mod.ler_pedido(entrada) is not None,
            tabela_do_item=lambda _entrada, consulta: _processos.tabelas_dos_processos([consulta], inp.abas),
        )
        lidas = _pagination.baixar_com_retomada(
            inp,
            tribunal="STF",
            metodo="consultar_processos",
            opcoes=_pagination.OpcoesDaPasta(unidade="item"),
            baixar=lambda pasta: _consulta_em_lote.consultar_em_lote(entradas, lote, retomada=pasta),
        )
        tabelas = (
            _da_pasta(lidas, inp.abas) if isinstance(lidas, str)
            else _processos.tabelas_dos_processos(lidas, inp.abas)
        )
        _failures.avisar_falhas(
            _failures.falhas_de_processos(tabelas["processos"], "processo"),
            "STFScraper.consultar_processos",
            "consulta(s) de processo",
            "Eles saem só na tabela processos.",
            sinal_nao_encontrado="o portal do STF não localizou o processo",
        )
        return tabelas


def _da_pasta(pasta: str, abas: list[Aba]) -> dict[str, pd.DataFrame]:
    vazias = _processos.tabelas_dos_processos([], abas)
    return _pagination.tabelas_da_retomada(
        pasta, {nome: vazia.copy for nome, vazia in vazias.items()}, tribunal="STF", metodo="consultar_processos"
    )


def _sem_processo(entrada: object, motivo: str | None, incidente: str | None = None) -> ConsultaDoProcesso:
    """O processo que falhou: só a linha de ``processos``, com o texto da entrada e o incidente, se conhecido."""
    pedido = _pecas_mod.ler_pedido(entrada)
    linha = {
        "processo": _celula.texto_da_celula(entrada) or None,
        "incidente": incidente or (pedido.incidente if pedido else None),
        _failures.COLUNA_MOTIVO_FALHA: motivo,
    }
    return _processos.ConsultaDoProcesso({"processos": [linha]}, motivo)
