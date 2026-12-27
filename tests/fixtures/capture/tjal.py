"""Capture cjsg, cpopg and acórdão samples for TJAL.

Run from repo root::

    python -m tests.fixtures.capture.tjal
"""
import logging

from ._esaj_cpopg import capture_cpopg_partes, capture_cpopg_samples, cnj_ficticio, com_reu_preso
from ._esaj_cposg import capture_cposg_samples
from ._util import (
    CasoDeAcordao,
    capture_acordao_samples,
    capture_cjsg_duas_instancias,
    capture_cjsg_samples,
)

# Consulta de 2º grau em ``cposg5/``: ``cposg/open.do`` serve a casca Next.js
# do "Portal de Serviços" (sonda de 11/12/2026). Desde dezembro de 2026, a
# página do processo traz as movimentações à parte, em
# ``carregarMovimentacoesAjax.do`` (sonda de 23/12/2026). Casos da 1ª Câmara Cível:
# - apelacao: o acórdão da apelação (23/09/2026) vem depois de um documento
#   que pede a senha do processo.
# - embargos: a busca abre o incidente dos embargos de declaração
#   (``.../50000``), cujo acórdão a pasta tipa como "Acórdão".
# - com_senha: os dois documentos depois de 24/09/2026 pedem a senha. Os
#   samples são de 11/12/2026, com as movimentações na página do processo:
#   cobrem esse formato.
# - sem_informacoes: número fora da consulta pública.
# - monocratica_e_acordao: monocrática de 29/09/2026 e acórdão de 10/12/2026,
#   julgado na véspera; sem o tipo da linha, a busca vai de uma ao outro (#1341).
ACORDAO_CASOS = [
    CasoDeAcordao("apelacao", "0724125-83.2025.8.02.0001", "23/09/2026"),
    CasoDeAcordao("embargos", "0741201-23.2025.8.02.0001", "23/09/2026"),
    CasoDeAcordao("com_senha", "0001339-08.2008.8.02.0058", "24/09/2026"),
    CasoDeAcordao("sem_informacoes", "0700000-00.2026.8.02.0001", "01/01/2026"),
    CasoDeAcordao(
        "monocratica_e_acordao", "0812322-80.2026.8.02.0000", "29/09/2026",
        data_publicacao="29/09/2026", tipo_decisao="monocratica",
    ),
    CasoDeAcordao("monocratica_e_acordao", "0812322-80.2026.8.02.0000", "29/09/2026"),
]

# Apelação e embargos de declaração com o mesmo número, no modal de incidentes da busca (26/12/2026). O cenário
# embargos traz só as páginas de movimentações até o acórdão.
CPOSG_CNJ = "0741201-23.2025.8.02.0001"


def main() -> None:
    """Capture cjsg, cpopg and acórdão samples for TJAL."""
    capture_cjsg_samples(
        tribunal="tjal",
        base_url="https://www2.tjal.jus.br/",
        # O formulário do TJAL só mostra a caixa de acórdãos, mas a busca com
        # ``tipoDecisaoSelecionados=D`` responde com a aba de monocráticas.
        monocratica_query="usucapiao predio rural",
    )
    capture_cjsg_duas_instancias(
        "tjal", "https://www2.tjal.jus.br/", "passagem aérea",
        data_julgamento_inicio="10/03/2025", data_julgamento_fim="13/03/2025",
    )
    capture_cpopg()
    capture_acordao_samples("tjal", ACORDAO_CASOS)
    capture_cposg_samples("tjal", CPOSG_CNJ, cnj_ficticio(9999999, 2024, "02", "0001"))


# Processo cível com poucas movimentações e documento público (10/12/2026).
CPOPG_CNJ = "0724078-75.2026.8.02.0001"

# Ação penal com 5 partes, 4 na tabela principal, e um indiciado com a marca
# "Réu Preso" (16/12/2026).
CPOPG_CNJ_REU_PRESO = "0700717-44.2025.8.02.0072"


def capture_cpopg() -> None:
    """Grava os samples do cpopg.

    Ver :func:`~._esaj_cpopg.capture_cpopg_samples` e :func:`~._esaj_cpopg.capture_cpopg_partes`.
    """
    capture_cpopg_samples(
        "tjal", CPOPG_CNJ, cnj_ficticio(9999999, 2024, "02", "0001"),
    )
    capture_cpopg_partes("tjal", CPOPG_CNJ_REU_PRESO, "search_reu_preso.html", com_reu_preso)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
