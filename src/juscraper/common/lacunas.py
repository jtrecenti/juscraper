"""Os períodos em que a busca de um tribunal traz poucas decisões ou nenhuma (``LACUNAS_CJSG``), e o aviso deles."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from juscraper.common.avisos import avisar
from juscraper.common.exceptions import BuscaIncompletaWarning
from juscraper.common.sob_demanda import modulo_sob_demanda

_datas = modulo_sob_demanda("juscraper.common.datas")

#: Quanto a publicação costuma demorar depois do julgamento, com folga: o que foi julgado logo antes da lacuna de
#: publicação sai dentro dela, e o publicado logo depois da lacuna de julgamento foi julgado dentro dela.
_DO_JULGAMENTO_A_PUBLICACAO = timedelta(days=30)

_ONDE = "https://jtrecenti.github.io/juscraper/cobertura-por-tribunal.html"


@dataclass(frozen=True)
class LacunaDaBusca:
    """Um período em que a busca do portal quase não tinha decisões quando foi medida.

    Declarada em ``LACUNAS_CJSG`` de cada raspador. Quem medir de novo e achar o período preenchido tira a lacuna; quem
    achar outra data muda ``inicio``, ``fim``, ``medida_em`` e o texto.

    Attributes:
        inicio: Primeiro dia da lacuna.
        fim: Último dia; ``None`` se ela ia até o dia da medição.
        medida_em: Dia da medição.
        texto: O que faltava, com os números, no passado e sem ponto final: o portal pode preencher o período depois.
        data: A data em que o período foi medido, a de julgamento ou a de publicação.
    """

    inicio: date
    fim: date | None
    medida_em: date
    texto: str
    data: Literal["julgamento", "publicacao"] = "julgamento"

    def alcancada(self, entrada: object) -> bool:
        """Se a busca toca a lacuna: o período pedido em cada data, a de julgamento e a de publicação, tem de tocá-la.

        O período na data que não é a da medição ganha ``_DO_JULGAMENTO_A_PUBLICACAO``.
        """
        folga = _DO_JULGAMENTO_A_PUBLICACAO
        antes, depois = (folga, timedelta()) if self.data == "julgamento" else (timedelta(), folga)
        outra = "publicacao" if self.data == "julgamento" else "julgamento"
        return self._toca(entrada, self.data) and self._toca(entrada, outra, antes, depois)

    def _toca(
        self, entrada: object, data: str, antes: timedelta = timedelta(), depois: timedelta = timedelta()
    ) -> bool:
        """Se o período pedido em ``data``, alargado, toca a lacuna; o lado sem data, ou com data ilegível, é aberto."""
        de = _datas.ler_data_usuario(getattr(entrada, f"data_{data}_inicio", None))
        ate = _datas.ler_data_usuario(getattr(entrada, f"data_{data}_fim", None))
        return (ate is None or ate + depois >= self.inicio) and (
            self.fim is None or de is None or de - antes <= self.fim
        )


def avisar_lacunas(tribunal: str, lacunas: Sequence[LacunaDaBusca], entrada: object) -> None:
    """Emite um :class:`BuscaIncompletaWarning` com as ``lacunas`` que a busca alcança; sem nenhuma, não faz nada.

    Args:
        tribunal: A sigla, para a mensagem.
        lacunas: As do raspador.
        entrada: Os filtros da busca, em atributos: ``data_julgamento_*`` e ``data_publicacao_*``.
    """
    alcancadas = [lacuna for lacuna in lacunas if lacuna.alcancada(entrada)]
    if not alcancadas:
        return
    medicoes = " ".join(f"Em {lacuna.medida_em:%d/%m/%Y}, {lacuna.texto}." for lacuna in alcancadas)
    avisar(
        f"{tribunal}: a busca alcança um período em que o portal tinha poucas decisões ou nenhuma. {medicoes} O portal "
        "pode ter mudado desde então. Nesse período, tabela vazia ou pequena não quer dizer que o tribunal julgou "
        f"menos: conte as decisões mês a mês antes de usar. Medições em {_ONDE}.",
        BuscaIncompletaWarning,
    )
