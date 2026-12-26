"""As buscas do TJMG fora dos acórdãos, e o que muda entre elas."""
from __future__ import annotations

from dataclasses import dataclass

from ...schemas.cjsg import Instancia


@dataclass(frozen=True)
class Acervo:
    """Uma das buscas: a rota do formulário e a da lista, e o que muda entre elas.

    Attributes:
        rota: Rota da lista de resultados, em todas as páginas.
        rota_do_formulario: Rota do formulário, com as listas de relatores e de comarcas, quando não é a mesma.
        relator: Campo do relator no formulário e na busca.
        acao_dwr: Serviço DWR que lista os órgãos de uma comarca; ``None`` na base sem comarca.
        repete: O portal repete documentos entre as páginas e o total não é confiável.
        fim_exclusivo: A busca deixa de fora o dia final.
        instancia: De quem são as decisões, para a coluna do ``cjsg``.
    """

    rota: str
    rota_do_formulario: str | None = None
    relator: str = "codigoCompostoRelator"
    acao_dwr: str | None = None
    repete: bool = False
    fim_exclusivo: bool = False
    instancia: Instancia = "segundo_grau"

    @property
    def formulario(self) -> str:
        """A rota do formulário da base."""
        return self.rota_do_formulario or self.rota


SENTENCAS = "sentencas"

ACERVOS = {
    "monocraticas": Acervo("decisaoResultado.do", rota_do_formulario="decisao.do"),
    "vice_presidencia": Acervo("decisaoVice.do"),
    "turmas_recursais": Acervo(
        "decisaoTurmaRecursal.do", acao_dwr="TurmaRecursalAction", repete=True, instancia="turma_recursal"
    ),
    "turmas_recursais_pje": Acervo(
        "decisaoTurmaRecursalPJe.do",
        relator="relator",
        acao_dwr="TurmaRecursalPJeAction",
        repete=True,
        fim_exclusivo=True,
        instancia="turma_recursal",
    ),
    SENTENCAS: Acervo("sentenca.do", acao_dwr="SentencaAction"),
}
"""As bases, pelo valor de ``base`` do ``cjsg``; as sentenças são o ``cjpg``."""
