"""Schemas do ``cjsg`` do TJRN."""
from __future__ import annotations

from datetime import datetime
from typing import ClassVar, Literal

from pydantic import Field, field_validator, model_validator

from ...common.avisos import avisar
from ...common.exceptions import TermoSoNaEmentaWarning
from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...schemas import (
    BuscarEm,
    CountOnlyMixin,
    DataJulgamentoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import Instancia, TipoDaDecisao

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


_LISTA_SEM_O_SAJ = (
    "A lista do portal não tem todos os nomes do SAJ: o que está fora dela vai como veio, com aviso se a busca não "
    "trouxer nada, e o escrito de outro jeito vai junto do que está nela."
)


class InputCJSGTJRN(SearchBase, DataJulgamentoMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJRNScraper.cjsg`."""

    # O backend ignora datas com barras ou em ISO e devolve a busca sem filtro.
    BACKEND_DATE_FORMAT: ClassVar[str] = "%d-%m-%Y"

    numero_processo: str | None = Field(default=None, description="Número CNJ do processo.")
    classe: str | None = Field(
        default=None, description=f"Nome, como ``APELAÇÃO CÍVEL``, {PELO_NOME_DA_OPCAO}. {_LISTA_SEM_O_SAJ}"
    )
    orgao_julgador: str | None = Field(
        default=None,
        description=f"Nome, como ``Gabinete 2 da 3ª Turma Recursal``, {PELO_NOME_DA_OPCAO}. {_LISTA_SEM_O_SAJ}",
    )
    relator: str | None = Field(
        default=None,
        description=f"Nome, como ``PAULO LUCIANO MAIA MARQUES``, {PELO_NOME_DA_OPCAO}. {_LISTA_SEM_O_SAJ} O "
        "portal compara com o ``magistrado`` do índice, que no 2º grau do SAJ quase nunca é o relator: lá, "
        "o nome do relator traz 0 decisões.",
    )
    colegiado: str | None = Field(
        default=None,
        description=f"Nome, como ``Primeira Câmara Cível``, {PELO_NOME_DA_OPCAO}. {_LISTA_SEM_O_SAJ}",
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
    # Fora do ``InstanciasMixin``: em 26/12/2026, "dano moral" tinha 7.749 decisoes no SAJ (as 10
    # primeiras, do Tribunal), e com ``TJ`` ou ``TR`` nenhuma delas vinha.
    # Valores do seletor "Jurisdicoes" do portal (``field-jurisdicao.js``). Os
    # nomes por extenso fazem o portal responder 502/503.
    jurisdicoes: Jurisdicoes | None = Field(
        default=None,
        description="``TJ`` (órgãos do Tribunal) ou ``TR`` (Turmas Recursais e de Uniformização), só do 2º grau e só "
        "do PJe: ``TJ`` deixa de fora as decisões do Tribunal no SAJ, que o portal não marca. Vazio busca todas; "
        "para separar as duas sem perder o SAJ, use a coluna ``instancia``.",
    )
    # Valores dos radios ``radioGrau`` do portal. Outro valor da 0 resultados.
    grau: Grau | None = Field(default=None, description="Vazio busca os dois.")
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
        if self.decisoes == "Decisão":
            alcance = "a busca traz quase nada"
        elif not self.decisoes and "buscar_em" not in self.model_fields_set:
            so_segundo_grau = self.grau == "2" or self.jurisdicoes
            alcance = f"a busca perde as monocráticas{'' if so_segundo_grau else ' e as sentenças'}"
        else:
            return self
        avisar(
            "TJRN: o termo é procurado na ementa, e só os acórdãos e umas poucas monocráticas de 2008 têm uma: "
            f'{alcance}. Para buscar no texto da decisão, use buscar_em="inteiro_teor".',
            TermoSoNaEmentaWarning,
        )
        return self


class OutputCJSGTJRN(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJRNScraper.cjsg`."""

    classe: str | None = None
    colegiado: str | None = None
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None
    tipo_decisao_portal: str | None = None
    data_hora_julgamento: datetime | None = None
    data_hora_publicacao: datetime | None = None
    inteiro_teor: str | None = None
    sistema: str | None = None
    sigiloso: bool | str | None = None
    id_documento: str | None = None
