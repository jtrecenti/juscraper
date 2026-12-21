"""Pydantic schemas for TJRN scraper endpoints."""
from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import field_validator, model_validator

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
    """Accepted input for TJRN ``cjsg`` / ``cjsg_download``.

    Wired em :meth:`juscraper.courts.tjrn.client.TJRNScraper.cjsg_download`
    desde o #183 — kwargs desconhecidos viram :class:`TypeError` em ambos
    ``cjsg`` e ``cjsg_download``. ``cjsg`` e wrapper trivial
    (``download → parse``).

    Endpoint REST JSON (Elasticsearch). ``data_publicacao_*`` nao e
    suportado pelo backend e fica fora do schema. Filtro de data
    de julgamento herdado de :class:`DataJulgamentoMixin`.

    ``BACKEND_DATE_FORMAT`` (``DD-MM-YYYY``, com hifens) e o formato que o
    portal espera em ``dt_inicio``/``dt_fim``: o backend ignora datas com
    barras ou em ISO e devolve resultados sem filtro.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d-%m-%Y"

    numero_processo: str | None = None
    classe: str | None = None
    orgao_julgador: str | None = None
    relator: str | None = None
    colegiado: str | None = None
    # Valores do seletor "Sistema" do portal (``field-sistema.js``). O backend
    # diferencia maiusculas: "pje" ou outro valor da 0 resultados sem aviso.
    sistema: Sistema | None = None
    # Valores do seletor "Decisoes" do portal (``field-decisao.js``), que o backend
    # compara com ``tipo_teor``: "Decisão" sao as monocraticas, "Acórdão" as
    # colegiadas e "Sentença" as de 1o grau. Vazio (ou ``None``) busca todas.
    decisoes: Decisoes | None = None
    # Valores do seletor "Jurisdicoes" do portal (``field-jurisdicao.js``): "TJ"
    # (Tribunal de Justica) e "TR" (Turmas Recursais e TUJ). Vazio (ou ``None``)
    # busca todas. Os nomes por extenso fazem o portal responder 502/503.
    jurisdicoes: Jurisdicoes | None = None
    # Valores dos radios ``radioGrau`` do portal. Outro valor da 0 resultados.
    grau: Grau | None = None
    buscar_em: BuscarEm = "ementa"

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
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJRNScraper.cjsg`.

    Reflete ``tjrn.parse.cjsg_parse_manager`` apos renomeacao canonica
    (``classe_judicial`` -> ``classe``). ``data_publicacao`` vem de
    ``dt_publicacao`` do backend Elasticsearch, convertida para ``date``.
    ``data_julgamento`` e ``data_publicacao`` vêm vazias quando o índice não
    tem a data: nas decisões do SAJ, ele a grava como 30/12/1899
    (``tjrn.parse.DATA_AUSENTE``), que sai como a célula sem data.
    ``relator`` vem de ``magistrado`` (na sentenca, o juiz de 1o grau) e
    ``tipo_decisao`` de ``tipo_teor``: ``"Acórdão"``, ``"Decisão"``
    (monocratica) ou ``"Sentença"``.
    """

    classe: str | None = None
    colegiado: str | None = None
    tipo_decisao: str | None = None
    sistema: str | None = None
    sigiloso: bool | str | None = None
