"""Bases dos schemas das buscas (``cjsg``, ``cjpg`` e as listagens com ``pesquisa``) e a conferência dos critérios."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from typing import ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..common.avisos import avisar
from ..common.texto import sem_acento
from .mixins import OutputRelatoriaMixin, PaginasMixin

Instancia = Literal["segundo_grau", "turma_recursal"]
"""De quem é a decisão do ``cjsg`` (a coluna ``instancia``): do tribunal ou de uma turma recursal dos juizados."""

# "TURMA RECURSAL", "7ª Turma de Recursos - Itajaí" (TJSC), "Turma de Uniformização de Lei" e "Plenário do Colégio
# Recursal" (TJES).
_DOS_JUIZADOS = (
    "TURMA RECURSAL", "TURMAS RECURSAIS", "TURMA DE RECURSOS", "COLEGIO RECURSAL",
    "TURMA DE UNIFORMIZACAO", "TURMAS DE UNIFORMIZACAO", "TURMA REGIONAL DE UNIFORMIZACAO",
)


TipoDaDecisao = Literal[
    "acordao", "monocratica", "sentenca",
    # Outras decisões e atos.
    "decisao_primeiro_grau", "decisao_presidencia", "admissibilidade", "termo_audiencia",
    "decisao_sem_resolucao", "resolucao",
    # Enunciados.
    "sumula", "tese",
    # Partes de um julgamento, que o portal publica à parte.
    "ementa", "relatorio", "voto", "ata",
]
"""A coluna ``tipo_decisao`` do ``cjsg``, a mesma em todo tribunal, pelo que o portal declara: o rótulo ou a base.

O sentido de cada valor está em ``docs/varios-tribunais.md``. Vazia quando o portal não diz ou o rótulo dele não basta.
"""


_DECISAO_NO_GRAU: dict[str, TipoDaDecisao] = {"1": "decisao_primeiro_grau", "2": "monocratica"}


def decisao_do_grau(grau: object) -> TipoDaDecisao | None:
    """O tipo do documento que o portal só chama de "Decisão": a do 2º grau é de relator; a do 1º, do juiz."""
    return _DECISAO_NO_GRAU.get(str(grau))


def tipo_pelo_comeco(rotulo: str | None, tipos: Mapping[str, TipoDaDecisao]) -> TipoDaDecisao | None:
    """O tipo do primeiro começo de ``tipos`` que casa com o rótulo ("Acórdão" em "Acórdão de 2º Grau")."""
    return next((tipo for comeco, tipo in tipos.items() if (rotulo or "").startswith(comeco)), None)


def instancia_do_orgao(orgao: object) -> Instancia | None:
    """A instância pelo nome do órgão de 2º grau: uma turma dos juizados, ou o tribunal; ``None`` sem o nome."""
    if not isinstance(orgao, str) or not orgao.strip():
        return None
    nome = sem_acento(orgao).upper()
    return "turma_recursal" if any(parte in nome for parte in _DOS_JUIZADOS) else "segundo_grau"


@dataclass(frozen=True)
class EscopoDoCjsg:
    """O que o ``cjsg`` de um tribunal busca sem nenhum filtro além do termo.

    Declarado em ``ESCOPO_CJSG`` de cada raspador, é a fonte única do aviso de ``jus.cjsg``, da tabela de
    ``docs/varios-tribunais.md`` e da conferência das docstrings (``tests/test_escopo_do_cjsg.py``).

    Attributes:
        traz: O que a busca traz, para a tabela da documentação.
        por_pagina: Decisões por página, para a tabela.
        le_o_termo: Como o portal lê ``pesquisa``, para a tabela.
        monocraticas: Se as decisões monocráticas entram; ``None`` se não se sabe. Conta o que a busca com termo
            traz: ``False`` onde elas quase nunca têm a ementa em que o termo é procurado.
        monocraticas_sem_termo: O mesmo na busca só por data, onde muda; ``None`` se é igual.
        monocraticas_com_julgamento: O mesmo na busca com data de julgamento, onde muda; ``None`` se é igual.
        turmas_recursais: Se as turmas recursais entram; ``None`` onde não existem.
        uma_linha_por_decisao: ``False`` onde a mesma decisão pode sair em mais de uma linha.
        procura: Onde o termo é procurado; ``None`` se não se sabe.
        palavras: Quais das palavras soltas a decisão precisa ter; ``None`` se não se sabe.
        padrao: Os filtros que restringem o escopo, com o valor padrão que a descrição supõe.
    """

    traz: str
    por_pagina: str
    le_o_termo: str
    monocraticas: bool | None
    monocraticas_sem_termo: bool | None = None
    monocraticas_com_julgamento: bool | None = None
    turmas_recursais: bool | None = True
    uma_linha_por_decisao: bool = True
    procura: Literal["ementa", "inteiro teor"] | None = None
    palavras: Literal["todas", "qualquer"] | None = "todas"
    padrao: Mapping[str, object] = field(default_factory=dict)

    def na_busca(self, *, com_termo: bool, com_julgamento: bool) -> EscopoDoCjsg:
        """O escopo da busca com ou sem termo e data de julgamento; sem termo, não importa como ele é lido."""
        monocraticas = self.monocraticas
        if com_julgamento and self.monocraticas_com_julgamento is not None:
            monocraticas = self.monocraticas_com_julgamento
        if com_termo:
            return replace(self, monocraticas=monocraticas)
        if self.monocraticas_sem_termo is not None:
            monocraticas = self.monocraticas_sem_termo
        return replace(self, monocraticas=monocraticas, procura=None, palavras=None)


class SearchBase(PaginasMixin):
    """Filtros mínimos de toda busca de jurisprudência (``cjsg`` e ``cjpg``)."""

    # ``paginas`` vem de :class:`PaginasMixin`, a fonte única do contrato
    # ``int | list[int] | range | None``, que os agregadores sem ``pesquisa``
    # também herdam (:class:`InputListarProcessosDataJud`).
    #
    # Sem filtros de data, de propósito: nem todo tribunal tem
    # ``data_julgamento_*`` ou ``data_publicacao_*``. Quem tem compõe
    # :class:`DataJulgamentoMixin` e :class:`DataPublicacaoMixin`, de
    # :mod:`juscraper.schemas.mixins`.

    FILTRO_DE_DATA: ClassVar[str] = "data_julgamento"
    """O par de datas do período da busca, sem sufixo: o que divide a coleta do eSAJ e o que ``jus.cjpg`` preenche."""

    pesquisa: str


class OutputCJSGBase(BaseModel):
    """Colunas comuns a todo ``cjsg``."""

    processo: str
    ementa: str | None = None
    data_julgamento: date | None = None

    model_config = ConfigDict(extra="allow")


class OutputCJPGBase(OutputRelatoriaMixin):
    """Colunas comuns a todo ``cjpg`` (#1373), com o mesmo nome e o mesmo tipo em todo tribunal."""

    # ``relator`` é o magistrado, e ``orgao_julgador``, a vara. ``data_julgamento`` fica vazia onde o portal
    # só dá outra data (a disponibilização no eSAJ, a juntada no TJES), que sai com o próprio nome.
    # ``inteiro_teor`` é a sentença inteira, como no ``cjsg`` (#1324).
    processo: str
    data_julgamento: date | None = None
    classe: str | None = None
    assunto: str | None = None
    inteiro_teor: str | None = None

    model_config = ConfigDict(extra="allow")


def informado(valor: object) -> bool:
    """Diz se um critério de busca foi informado.

    ``None``, lista vazia e texto vazio ou só com espaços contam como
    ausentes: o portal recebe esse texto como campo vazio, e contá-lo como
    critério deixaria passar a busca que ele recusa.
    """
    if isinstance(valor, str):
        return bool(valor.strip())
    return bool(valor)


def exigir_algum_criterio(rotulo: str, exigencia: str, **criterios: object) -> None:
    """Recusa, antes da requisição, a busca sem nenhum dos ``criterios`` que o portal exige.

    Para o portal que recusa a busca sem termo ou sem campo preenchido
    (``tests/test_busca_sem_criterio.py`` confere cada endpoint de busca). Chamada no
    ``model_validator`` do schema, onde o ``ValueError`` sai como
    ``ValidationError``, sua subclasse.

    Args:
        rotulo: Tribunal e endpoint, como ``"TJPI cjsg"``.
        exigencia: O que o portal diz ou faz sem esses critérios, para a
            mensagem.
        **criterios: Os critérios que bastam ao portal, pelo nome do parâmetro
            público, com o valor recebido; conferidos por :func:`informado`.

    Raises:
        ValueError: Nenhum dos ``criterios`` foi informado.
    """
    if any(informado(valor) for valor in criterios.values()):
        return
    nomes = ", ".join(criterios)
    alvo = nomes if len(criterios) == 1 else f"ao menos um de: {nomes}"
    raise ValueError(f"{rotulo}: informe {alvo}. {exigencia}")


def exigir_alguma_ligada(devolveria: str | None, **opcoes: bool) -> None:
    """Recusa, antes da requisição, a busca com todas as ``opcoes`` em ``False``.

    Para as caixas que se somam (acórdãos e monocráticas, 2º grau e turmas recursais). Chamada no
    ``model_validator`` do schema.

    Args:
        devolveria: O que traria o portal que, com todas desmarcadas, responde como se todas estivessem marcadas,
            para a mensagem; ``None`` quando a recusa é só porque nada sobraria para buscar.
        **opcoes: As opções do grupo, pelo nome do parâmetro público, com o valor recebido.

    Raises:
        ValueError: Nenhuma das ``opcoes`` está ligada.
    """
    if not any(opcoes.values()):
        motivo = (
            "nenhuma decisão ficaria na busca" if devolveria is None
            else f"o portal ignoraria as opções e devolveria {devolveria}"
        )
        raise ValueError(f"{' e '.join(opcoes)} não podem ser False ao mesmo tempo: {motivo}.")


class InstanciasMixin(BaseModel):
    """Filtros ``segundo_grau`` e ``turmas_recursais``, que escolhem de quem são as decisões do ``cjsg``."""

    segundo_grau: bool = Field(
        default=True,
        description="``False`` deixa de fora as decisões do tribunal. Com ``turmas_recursais=False``, levanta "
        "``ValidationError``.",
    )
    turmas_recursais: bool = Field(
        default=True,
        description="``False`` deixa de fora as turmas recursais dos juizados. Com ``segundo_grau=False``, levanta "
        "``ValidationError``.",
    )

    @model_validator(mode="after")
    def _alguma_instancia(self) -> Self:
        exigir_alguma_ligada(None, segundo_grau=self.segundo_grau, turmas_recursais=self.turmas_recursais)
        return self

    @property
    def instancias(self) -> tuple[Instancia, ...]:
        """As instâncias ligadas, com os valores da coluna ``instancia``."""
        ligadas: tuple[tuple[Instancia, bool], ...] = (
            ("segundo_grau", self.segundo_grau), ("turma_recursal", self.turmas_recursais),
        )
        return tuple(instancia for instancia, ligada in ligadas if ligada)

    def recusar_junto_das_instancias(self, nome: str, motivo: str) -> None:
        """Recusa o parâmetro ``nome`` na chamada que também passa ``segundo_grau`` ou ``turmas_recursais``.

        Raises:
            ValueError: Um dos dois veio na chamada.
        """
        if novos := {"segundo_grau", "turmas_recursais"} & self.model_fields_set:
            raise ValueError(
                f"{nome} {motivo} segundo_grau e turmas_recursais e não combina com {' e '.join(sorted(novos))}: tire "
                f"{nome} da chamada."
            )

    def ler_nome_antigo(self, nome: str, valor: object, desligar: str | None, *, junto: str = "") -> None:
        """Aplica o parâmetro deprecado ``nome``, que escolhia a instância, e avisa do nome novo.

        Args:
            nome: O parâmetro antigo.
            valor: O que veio nele.
            desligar: O parâmetro novo que, em ``False``, faz a mesma busca; ``None`` se ela é a do padrão.
            junto: O que mais a chamada nova leva, para o aviso, como ``", com base='monocraticas'"``.

        Raises:
            ValueError: Um dos nomes novos veio junto.
        """
        self.recusar_junto_das_instancias(nome, "é o nome antigo de")
        if desligar is not None:
            setattr(self, desligar, False)
        troca = "tire-o da chamada" if desligar is None else f"use {desligar}=False{junto}"
        avisar(
            f"{nome}={valor!r} está deprecado e sai na 0.9.0: {troca}, que faz a mesma busca. Sem nenhum dos dois, o "
            "cjsg traz as decisões do tribunal e as das turmas recursais.",
            DeprecationWarning,
        )
