"""Schemas do ``cjsg`` do TJRN."""
from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, field_validator, model_validator

from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJRNScraper``.
Sistema = Literal["", "PJE", "SAJ"]
Decisoes = Literal["", "Decisão", "Acórdão", "Sentença"]
Jurisdicoes = Literal["", "TJ", "TR"]
Grau = Literal["", "1", "2"]

# Grau dos valores de ``decisoes`` e ``jurisdicoes`` que so existem num grau no
# portal; "Decisão" (monocratica) existe nos dois. Valores de graus diferentes,
# entre si ou com ``grau``, devolvem 0 resultados sem erro, em qualquer periodo
# e termo (26 e 27/11/2026). O formulario do portal esconde "TR" quando o grau e "1".
_GRAU_DO_VALOR = {"Sentença": "1", "Acórdão": "2", "TJ": "2", "TR": "2"}

# Palavras que o portal ignora no termo: as preposicoes essenciais e as conjuncoes
# "e" e "ou", so em minusculas, com ou sem aspas. Termo feito so delas conta como
# busca vazia e traz tudo; "A", "o", "da" e "de," ja sao termos (27/11/2026).
_PALAVRAS_IGNORADAS = frozenset({
    "a", "ante", "após", "até", "com", "contra", "de", "desde", "e", "em",
    "entre", "ou", "para", "perante", "por", "sem", "sob", "sobre", "trás",
})


class InputCJSGTJRN(SearchBase, DataJulgamentoMixin, RetomadaMixin):
    """Filtros do ``cjsg`` do TJRN.

    Combinações a que o portal responde zero resultados sem erro levantam
    ``ValidationError``: graus diferentes entre ``decisoes``, ``jurisdicoes`` e
    ``grau``, e filtros de decisões sem ementa quando ``pesquisa`` busca nela.
    """

    # O backend ignora datas com barras ou em ISO e devolve a busca sem filtro.
    BACKEND_DATE_FORMAT: ClassVar[str] = "%d-%m-%Y"

    numero_processo: str | None = Field(default=None, description="Número CNJ do processo.")
    classe: str | None = Field(
        default=None, description="Nome como o portal o mostra, como ``APELAÇÃO CÍVEL``; o id levanta erro."
    )
    orgao_julgador: str | None = Field(
        default=None, description="Nome como o portal o mostra, como ``Gabinete 2 da 3ª Turma Recursal``."
    )
    relator: str | None = Field(
        default=None, description="Nome como o portal o mostra, como ``PAULO LUCIANO MAIA MARQUES``."
    )
    colegiado: str | None = Field(
        default=None, description="Nome como o portal o mostra, como ``Primeira Câmara Cível``."
    )
    # Valores do seletor "Sistema" do portal (``field-sistema.js``). O backend
    # diferencia maiusculas: "pje" ou outro valor da 0 resultados sem aviso.
    sistema: Sistema | None = Field(default=None, description="Vazio busca todos.")
    # Valores do seletor "Decisoes" do portal (``field-decisao.js``), que o backend
    # compara com ``tipo_teor``.
    decisoes: Decisoes | None = Field(
        default=None,
        description="``Decisão`` são as monocráticas, dos dois graus; ``Acórdão``, as colegiadas, do 2º; "
        "``Sentença``, as do 1º. Vazio busca todas.",
    )
    # Valores do seletor "Jurisdicoes" do portal (``field-jurisdicao.js``). Os
    # nomes por extenso fazem o portal responder 502/503.
    jurisdicoes: Jurisdicoes | None = Field(
        default=None,
        description="``TJ`` (órgãos do Tribunal) ou ``TR`` (Turmas Recursais e de Uniformização), só do 2º grau. "
        "Vazio busca todas.",
    )
    # Valores dos radios ``radioGrau`` do portal. Outro valor da 0 resultados.
    grau: Grau | None = Field(default=None, description="Sempre como texto; vazio busca os dois.")
    buscar_em: BuscarEm = Field(
        default="ementa",
        description="``inteiro_teor`` busca no texto integral, que acórdãos, monocráticas e sentenças têm; "
        "no portal, só os acórdãos têm ementa.",
    )

    @field_validator("classe", "orgao_julgador", "relator", "colegiado")
    @classmethod
    def _nome_e_nao_id(cls, valor: str | None) -> str | None:
        # O portal filtra pelo nome (ver ``download._lista_de_nomes``), embora os
        # campos do corpo se chamem ``id_*``. Nome de uma palavra so nao tem digito;
        # o id numerico e o ``_id`` do Elasticsearch, em geral, tem. O nome em branco e
        # filtro ausente: o download o mandaria como a lista ``[" "]``.
        if valor is not None and not valor.strip():
            return None
        if valor and not any(c.isspace() for c in valor.strip()) and any(c.isdigit() for c in valor):
            raise ValueError(
                "o portal filtra pelo nome, como as colunas classe, orgao_julgador, relator e "
                f"colegiado o trazem, e nao pelo id: {valor!r} devolveria 0 resultados."
            )
        return valor

    @model_validator(mode="after")
    def _filtros_do_mesmo_grau(self) -> InputCJSGTJRN:
        pedidos = {
            f'{campo}="{valor}"': valor if campo == "grau" else _GRAU_DO_VALOR.get(valor)
            for campo, valor in (
                ("decisoes", self.decisoes),
                ("jurisdicoes", self.jurisdicoes),
                ("grau", self.grau),
            )
            if valor
        }
        graus = {filtro: grau for filtro, grau in pedidos.items() if grau}
        if len(set(graus.values())) > 1:
            conflito = ", ".join(f"{filtro} ({grau}o grau)" for filtro, grau in graus.items())
            raise ValueError(
                f"Os filtros pedem graus diferentes, e o portal nao devolve resultados: {conflito}. "
                '"Sentença" e do 1o grau, "Acórdão" do 2o e "Decisão" (monocratica) dos dois; '
                'jurisdicoes "TJ" e "TR" so cobrem o 2o grau. Para o 1o grau, use grau="1", '
                '"Sentença" ou "Decisão", sem jurisdicoes; para o 2o, grau="2", "Acórdão" ou '
                '"Decisão", com ou sem jurisdicoes. No 1o grau nao ha ementa: busque o termo com '
                'buscar_em="inteiro_teor".'
            )
        return self

    @model_validator(mode="after")
    def _termo_na_ementa_de_quem_tem(self) -> InputCJSGTJRN:
        # No portal so os acordaos tem ementa. As monocraticas com ementa sao poucas
        # do SAJ, de 2008, sem jurisdicao. Com termo na ementa, os filtros abaixo
        # voltam com 0 resultados sem erro, em qualquer periodo e termo (27/11/2026).
        if self.buscar_em != "ementa" or set(self.pesquisa.replace('"', " ").split()) <= _PALAVRAS_IGNORADAS:
            return self
        sem_ementa = []
        if self.decisoes == "Sentença":
            sem_ementa.append('decisoes="Sentença"')
        if self.grau == "1":
            sem_ementa.append('grau="1"')
        if self.decisoes == "Decisão":
            if self.jurisdicoes:
                sem_ementa.append(f'decisoes="Decisão" com jurisdicoes="{self.jurisdicoes}"')
            if self.sistema == "PJE":
                sem_ementa.append('decisoes="Decisão" com sistema="PJE"')
        if sem_ementa:
            raise ValueError(
                f"pesquisa busca na ementa, e no portal so os acordaos tem ementa: com "
                f'{", ".join(sem_ementa)}, a busca nao traz resultados. Para buscar o termo '
                'no texto integral da decisao, use buscar_em="inteiro_teor"; para trazer '
                'todas as decisoes do filtro, use pesquisa="" com periodo de julgamento.'
            )
        return self


class OutputCJSGTJRN(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJRNScraper.cjsg`.

    ``relator`` é o ``magistrado`` do portal (na sentença, o juiz de 1º grau), e
    ``tipo_decisao`` é ``"Acórdão"``, ``"Decisão"`` (monocrática) ou ``"Sentença"``.
    As datas vêm vazias quando o índice grava 30/12/1899
    (``tjrn.parse.DATA_AUSENTE``), no lugar da que falta nas decisões do SAJ.
    """

    classe: str | None = None
    colegiado: str | None = None
    tipo_decisao: str | None = None
    sistema: str | None = None
    sigiloso: bool | str | None = None
