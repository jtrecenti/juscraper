"""Os períodos em que a busca de um tribunal traz poucas decisões ou nenhuma (``LACUNAS_CJSG``), e o aviso deles."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from juscraper.common.avisos import avisar
from juscraper.common.exceptions import BuscaIncompletaWarning
from juscraper.common.sob_demanda import modulo_sob_demanda

_datas = modulo_sob_demanda("juscraper.common.datas")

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
    """

    inicio: date
    fim: date | None
    medida_em: date
    texto: str

    def alcancada(self, inicio: object, fim: object) -> bool:
        """Se o período pedido toca a lacuna; o lado sem data, ou com data ilegível, é aberto."""
        de, ate = _datas.ler_data_usuario(inicio), _datas.ler_data_usuario(fim)
        return (ate is None or ate >= self.inicio) and (self.fim is None or de is None or de <= self.fim)


def avisar_lacunas(tribunal: str, lacunas: Sequence[LacunaDaBusca], entrada: object) -> None:
    """Emite um :class:`BuscaIncompletaWarning` com as ``lacunas`` que a busca alcança; sem nenhuma, não faz nada.

    Args:
        tribunal: A sigla, para a mensagem.
        lacunas: As do raspador.
        entrada: Os filtros da busca, em atributos: ``data_julgamento_*`` e ``data_publicacao_*``. Com os dois, basta
            um deles ficar fora da lacuna para a busca não a alcançar.
    """
    periodos = [
        (getattr(entrada, f"data_{qual}_inicio", None), getattr(entrada, f"data_{qual}_fim", None))
        for qual in ("julgamento", "publicacao")
    ]
    alcancadas = [lacuna for lacuna in lacunas if all(lacuna.alcancada(*periodo) for periodo in periodos)]
    if not alcancadas:
        return
    medicoes = " ".join(f"Em {lacuna.medida_em:%d/%m/%Y}, {lacuna.texto}." for lacuna in alcancadas)
    avisar(
        f"{tribunal}: a busca alcança um período em que o portal tinha poucas decisões ou nenhuma. {medicoes} O portal "
        "pode ter mudado desde então. Nesse período, tabela vazia ou pequena não quer dizer que o tribunal julgou "
        f"menos: conte as decisões mês a mês antes de usar. Medições em {_ONDE}.",
        BuscaIncompletaWarning,
    )
