"""Raspador do Tribunal Regional Federal da 5ª Região (TRF5).

Consulta pública do PJe 2.x em ``pje1g.trf5.jus.br/pjeconsulta/``, na família
:mod:`juscraper.courts._trf`. O formulário traz o reCAPTCHA, mas não o exige.

O processo que o 2.x não mostra é procurado no PJe 1.x da seção judiciária
(:mod:`.pje1x`), onde ficaram os que não foram migrados em 2025, como os
baixados (ver ``docs/condutas-dos-sistemas.md``).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from functools import cached_property
from typing import TYPE_CHECKING, Any

from juscraper.common.sob_demanda import modulo_sob_demanda, pd

from ...common.avisos import avisar
from ...core.failures import MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_NAO_ENCONTRADO, MOTIVO_SEM_CONSULTA, exemplos_do_aviso
from ...core.pecas import ConsultaComPecas
from .._trf.base import TRFConsultaScraper

if TYPE_CHECKING:
    from ...common import celula as _celula
    from ...common import cnj as _cnj
    from ...core import captcha as _captcha
    from ...utils.vinculos import VinculosLidos
    from . import pje1x as _pje1x
    from . import pje1x_parse as _pje1x_parse
    from .pje1x import PJe1xDaSecao
else:
    _celula = modulo_sob_demanda("juscraper.common.celula")
    _cnj = modulo_sob_demanda("juscraper.common.cnj")
    _captcha = modulo_sob_demanda("juscraper.core.captcha")
    _pje1x = modulo_sob_demanda("juscraper.courts.trf5.pje1x")
    _pje1x_parse = modulo_sob_demanda("juscraper.courts.trf5.pje1x_parse")

# Consultas seguidas ao PJe 1.x de uma seção que falham e fazem o lote parar de pedir a ela; o bloqueio basta uma vez.
_FALHAS_QUE_ENCERRAM_A_SECAO = 2

_PODE_NAO_EXISTIR = "que pode não existir ou estar em segredo de justiça"
_NOS_DOIS = (
    "nem a consulta do PJe 2.x nem a do PJe 1.x da seção judiciária do número, quando ele aponta uma, mostram o "
    f"processo, {_PODE_NAO_EXISTIR}"
)
_SEM_O_EXTRA = (
    "a consulta do PJe 2.x não mostra o processo, que pode não existir, estar em segredo de justiça ou ter ficado "
    "no PJe 1.x da seção judiciária, como os baixados que não foram migrados em 2025; o 1.x não foi consultado porque "
    "exige ler um captcha: se o número aponta uma seção, instale o extra com pip install 'juscraper[captcha]' e peça "
    "de novo"
)


class TRF5Scraper(TRFConsultaScraper):
    """Raspador do TRF5 (1º grau): consulta pública do PJe 2.x e, para o que ela não mostra, do PJe 1.x.

    O ``cpopg`` procura no PJe 1.x da seção judiciária, que o número indica, o processo que o 2.x não acha, como os
    baixados que não foram migrados em 2025. Cada busca no 1.x exige ler um captcha de imagem, com o extra
    ``juscraper[captcha]``; sem ele, só o 2.x é consultado, e o aviso diz isso. O ``vinculos`` só confere se o número
    está no 1.x e não traz os vínculos de lá.

    O ``bloqueio_anti_bot`` do 1.x de uma seção não encerra o lote: só ela deixa de receber pedidos, e os números dela
    que o 2.x não acha saem com esse motivo. O bloqueio do 2.x encerra o lote.
    """

    BASE_URL = "https://pje1g.trf5.jus.br/pjeconsulta/"
    TRIBUNAL_NAME = "TRF5"

    # Se a última consulta parou no bloqueio de uma seção, e não no do PJe 2.x.
    _bloqueio_de_secao = False

    @cached_property
    def _secoes(self) -> dict[str, PJe1xDaSecao]:
        """O PJe 1.x de cada seção já consultada, pela sigla do estado."""
        return {}

    @cached_property
    def _falhas_da_secao(self) -> dict[str, list[str]]:
        """Os motivos das falhas seguidas de cada seção no lote atual."""
        return {}

    def _sinal_nao_encontrado(self, _metodo: str) -> str | None:
        return _NOS_DOIS if _captcha.txtcaptcha_instalado() else _SEM_O_EXTRA

    def _comecar_lote(self) -> None:
        super()._comecar_lote()
        self._falhas_da_secao.clear()

    def _bloqueio_e_de_parte(self) -> bool:
        """O bloqueio do PJe 1.x de uma seção: o 2.x e as outras seções são outros servidores."""
        return self._bloqueio_de_secao

    def _consultar(self, cnj: str, pecas_dir: str | None) -> ConsultaComPecas[str]:
        """A consulta de um CNJ no PJe 2.x e, se ele não o acha, no 1.x da seção judiciária do número."""
        return self._ou_no_1x(
            cnj, super()._consultar(cnj, pecas_dir), lambda secao: secao.consultar(cnj, pecas_dir)
        )

    def _ler_vinculos(self, numero: str) -> VinculosLidos:
        """Os vínculos do PJe 2.x; o número que só o 1.x tem sai sem o ``nao_encontrado``.

        Do 1.x só se lê se o processo existe: o detalhe não mostra o principal, e a busca por processo associado
        termina em erro ou bloqueio depois de 60 s em parte das seções (ver ``docs/condutas-dos-sistemas.md``).
        """
        lidos = super()._ler_vinculos(numero)
        cnj = _cnj.clean_cnj(numero)
        consulta = self._ou_no_1x(
            cnj, ConsultaComPecas(None, lidos.motivo, [], []), lambda secao: secao.procurar(cnj)
        )
        return lidos._replace(motivo=consulta.motivo, passageira=consulta.passageira)

    def _ou_no_1x(
        self, cnj: str, consulta: ConsultaComPecas[str], pedir: Callable[[PJe1xDaSecao], ConsultaComPecas[str]]
    ) -> ConsultaComPecas[str]:
        """A ``consulta`` do PJe 2.x ou, se ele não achou o ``cnj``, a que ``pedir`` faz à seção dele no 1.x."""
        self._bloqueio_de_secao = False
        uf = _pje1x.secao_do_numero(cnj)
        if consulta.motivo != MOTIVO_NAO_ENCONTRADO or uf is None:
            return consulta
        if not _captcha.txtcaptcha_instalado():
            # A pasta de ``retomada`` não guarda como definitivo o que só o 2.x respondeu.
            return consulta._replace(passageira=MOTIVO_SEM_CONSULTA)
        consulta = self._pedir_a_secao(uf, consulta, pedir)
        self._bloqueio_de_secao = consulta.motivo == MOTIVO_BLOQUEIO_ANTI_BOT
        return consulta

    def _pedir_a_secao(
        self, uf: str, consulta: ConsultaComPecas[str], pedir: Callable[[PJe1xDaSecao], ConsultaComPecas[str]]
    ) -> ConsultaComPecas[str]:
        """A consulta de ``pedir`` à seção ``uf`` ou, se o lote já parou de pedir a ela, a ``consulta`` com o motivo."""
        falhas = self._falhas_da_secao.setdefault(uf, [])
        if len(falhas) >= _FALHAS_QUE_ENCERRAM_A_SECAO or MOTIVO_BLOQUEIO_ANTI_BOT in falhas:
            return consulta._replace(motivo=falhas[-1])
        consulta = pedir(self._secao(uf))
        if consulta.motivo in {None, MOTIVO_NAO_ENCONTRADO}:
            falhas.clear()
        else:
            falhas.append(consulta.motivo)
        return consulta

    def _secao(self, uf: str) -> PJe1xDaSecao:
        """O PJe 1.x da seção ``uf``, com a política e o intervalo deste raspador; a sessão dura entre os lotes."""
        if uf not in self._secoes:
            politica = {nome: asdict(perfil) for nome, perfil in self._perfis_http.items()}
            self._secoes[uf] = _pje1x.PJe1xDaSecao(uf, politica=politica)
        secao = self._secoes[uf]
        secao.sleep_time = self.sleep_time
        return secao

    def _ler_detalhe(self, html: str) -> dict[str, Any]:
        return _pje1x_parse.parse_detail(html) if _pje1x_parse.MARCADOR in html else super()._ler_detalhe(html)

    def _conferir_leitura(self, df: pd.DataFrame, metodo: str) -> None:
        """Avisa do processo lido no 1.x que já passou para o 2.x: a cópia do 1.x parou na migração."""
        paradas = [
            cnj
            for cnj, jurisdicao, movimentacoes in zip(
                df["id_cnj"], df["jurisdicao"], df["movimentacoes"], strict=True
            )
            # Só o detalhe do 1.x não traz a jurisdição: no 2.x, o mesmo evento é parte da história do processo.
            if _celula.celula_vazia(jurisdicao)
            and isinstance(movimentacoes, list)
            and movimentacoes
            and str(movimentacoes[0]["descricao"]).startswith(_pje1x_parse.EVENTO_DA_MIGRACAO)
        ]
        if paradas:
            avisar(
                f"{self._rotulo(metodo)}: {len(paradas)} processo(s) saíram com os dados do PJe 1.x, parados na "
                f"migração para o PJe 2.x, que não os mostra (podem estar em segredo de justiça): "
                f"{'; '.join(exemplos_do_aviso(paradas))}."
            )
