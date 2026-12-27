"""Schemas da busca e dos downloads do STJ."""
from __future__ import annotations

from datetime import date, datetime
from typing import ClassVar

from pydantic import Field, StrictBool, field_validator

from ...common.opcoes import PELO_NOME_DA_OPCAO, Opcao, Opcoes
from ...common.texto import chave_de_comparacao
from ...schemas import (
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    EntradaEstrita,
    NomeOuLista,
    NomesObrigatorios,
    NoneUsaOPadrao,
    OutputCJSGBase,
    RetomadaMixin,
    SaidaAberta,
    TabelaDeEntrada,
)
from ...schemas.cjsg import TipoDaDecisao
from ...schemas.mixins import OutputDataPublicacaoMixin, OutputRelatoriaMixin

_ORDINAIS = ("Primeira", "Segunda", "Terceira", "Quarta", "Quinta", "Sexta")


def _numerado(ordem: int, tipo: str) -> Opcao[str]:
    nome = f"{_ORDINAIS[ordem - 1]} {tipo}"
    slug = chave_de_comparacao(nome).replace(" ", "-")
    return Opcao(nome, slug, apelidos=(slug, f"{ordem}ª {tipo}", f"{ordem}. {tipo}", f"{ordem} {tipo}"))


ORGAOS = Opcoes(
    [
        Opcao("Corte Especial", "corte-especial", apelidos=("corte-especial",)),
        *(_numerado(ordem, "Seção") for ordem in range(1, 4)),
        *(_numerado(ordem, "Turma") for ordem in range(1, 7)),
    ],
    rotulo="STJ",
    filtro="orgao_julgador",
    onde="entre os órgãos com espelhos nos dados abertos",
    dica='Para todos, passe "todos".',
)
"""Os órgãos com espelhos publicados; o valor é o fim do nome do conjunto no portal de dados abertos."""

TODOS = "todos"


class _InputOrgaos(EntradaEstrita):
    """Filtro ``orgao_julgador``, que diz quais arquivos baixar."""

    orgao_julgador: NomesObrigatorios = Field(
        description=f"Como ``Terceira Turma`` ou ``3ª Turma``, {PELO_NOME_DA_OPCAO}, ou ``todos``. Obrigatório: "
        "cada órgão é um conjunto de arquivos, baixado na primeira busca."
    )

    @field_validator("orgao_julgador")
    @classmethod
    def _conjuntos_do_portal(cls, valor: list[str]) -> list[str]:
        if [nome.strip().lower() for nome in valor] == [TODOS]:
            return [opcao.valor for opcao in ORGAOS.opcoes]
        return ORGAOS.valores(valor)


class _InputFiltrosSTJ(_InputOrgaos, DataJulgamentoMixin, DataPublicacaoMixin):
    """Filtros comuns às buscas do STJ."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    pesquisa: NoneUsaOPadrao[str] = ""
    classe: NomeOuLista = Field(
        default=None, description=f"Siglas das classes, como ``REsp`` e ``AgRg no HC``, {PELO_NOME_DA_OPCAO}."
    )
    relator: NomeOuLista = Field(
        default=None,
        description=f"Como ``Nancy Andrighi``, {PELO_NOME_DA_OPCAO}. O nome sem o parêntese leva também o "
        "``(DESEMBARGADOR CONVOCADO...)``.",
    )
    atualizar: StrictBool = Field(
        default=True,
        description="Confere no portal, uma vez por raspador e por órgão, se há arquivo novo ou alterado, e baixa só "
        "esses. ``False`` busca no que já está no computador, sem nenhum pedido.",
    )


class InputListarDecisoesSTJ(_InputFiltrosSTJ):
    """Filtros de :meth:`STJScraper.listar_decisoes`."""


class InputContarDecisoesSTJ(_InputFiltrosSTJ):
    """Filtros de :meth:`STJScraper.contar_decisoes`."""


class InputAtualizarEspelhosSTJ(_InputOrgaos):
    """Filtros de :meth:`STJScraper.atualizar_espelhos`."""


class OutputListarDecisoesSTJ(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`STJScraper.listar_decisoes`."""

    classe: str | None = None
    numero_registro: str | None = None
    tipo_decisao: TipoDaDecisao | None = None
    decisao: str | None = None
    informacoes_complementares: str | None = None
    termos_auxiliares: str | None = None
    tese_juridica: str | None = None
    tema: str | None = None
    notas: str | None = None
    jurisprudencia_citada: str | None = None
    referencias_legislativas: list[str] | None = None
    acordaos_similares: list[str] | None = None
    descricao_classe: str | None = None
    publicacao: str | None = None
    id_espelho: str


class OutputAtualizarEspelhosSTJ(SaidaAberta):
    """Colunas de :meth:`STJScraper.atualizar_espelhos`."""

    orgao_julgador: str | None = None
    arquivo: str
    tamanho: int
    data_atualizacao: date | None = None
    data_hora_atualizacao: datetime | None = None
    situacao: str


class InputBaixarAcordaosSTJ(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`STJScraper.baixar_acordaos`."""

    decisoes: TabelaDeEntrada


class OutputBaixarAcordaosSTJ(OutputListarDecisoesSTJ):
    """Colunas de :meth:`STJScraper.baixar_acordaos`: as do :class:`OutputListarDecisoesSTJ`, o PDF e o motivo."""

    caminho_acordao: str | None = None
    motivo_falha: str | None = None
