"""Schemas do ``cjsg``, do ``cjpg``, dos downloads em lote e do ``cposg`` do TJMG."""
from __future__ import annotations

import datetime
from typing import Annotated, Any, ClassVar, Literal

from pydantic import AfterValidator, Field, model_validator

from ...common.avisos import avisar
from ...common.cnj import cnj_formatado
from ...common.identidade import ImpressaoNaIdentidade
from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...schemas import (
    AutoChunkMixin,
    CnjInputBase,
    CountOnlyMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    NomeOuLista,
    NumeroDeProcessoConferido,
    OutputCJPGBase,
    OutputCJSGBase,
    OutputCnjConsultaBase,
    OutputDataPublicacaoMixin,
    RetomadaMixin,
    SearchBase,
    TabelaDeEntrada,
)
from ...schemas.cjsg import Instancia, TipoDaDecisao, avisar_numero_no_termo, exigir_algum_criterio, informado
from ...schemas.consulta import IDS_CNJ_DO_LOTE
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase
from .acervos import ACERVOS

#: Tamanhos do numero do ``cposg``: o CNJ (20) e o numero interno do TJMG (17).
DIGITOS_TJMG = (17, 20)

ModoBusca = Literal["todas", "qualquer", "frase"]
"""Como o portal junta as palavras fora dos acórdãos: o "E", o "OU" e a "Frase exata" do formulário."""

BaseCJSG = Literal["acordaos", "monocraticas", "vice_presidencia", "turmas_recursais", "turmas_recursais_pje"]
"""As buscas de 2º grau e de turma recursal do portal, uma por formulário."""


def _sem_branco(nome: str | None) -> str | None:
    return nome if informado(nome) else None


UmNome = Annotated[str | None, AfterValidator(_sem_branco)]
"""O nome de um filtro que aceita um só; o texto em branco vale como ausente."""

_BASES_COM_COMARCA = frozenset(base for base, acervo in ACERVOS.items() if acervo.acao_dwr)
# Os filtros que só o formulário de acórdãos tem, fora do valor padrão.
_SO_DOS_ACORDAOS = ("data_julgamento_inicio", "data_julgamento_fim", "classe", "assunto")


# O padrão, em texto, dos campos que sempre têm valor: só fora dele o filtro conta como informado.
_PADRAO = {"modo_busca": "todas", "pesquisar_por": "ementa", "order_by": "2", "auto_chunk": "True"}
_FILTROS_DA_BUSCA = (
    "pesquisa", "comarca", "orgao_julgador", "relator", *_SO_DOS_ACORDAOS,
    "data_publicacao_inicio", "data_publicacao_fim",
)


def _exigir_termo(rotulo: str, pesquisa: str) -> None:
    exigir_algum_criterio(rotulo, 'O portal recusa a busca sem termo ("Informe o(a) Palavra.").', pesquisa=pesquisa)


def _exigir_comarca_do_orgao(orgao_julgador: object, comarca: object) -> None:
    if informado(orgao_julgador) and not informado(comarca):
        raise ValueError("orgao_julgador exige comarca: o portal só lista os órgãos depois de escolhida a comarca.")


class InputCJSGTJMG(
    SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin
):
    """Filtros de :meth:`TJMGScraper.cjsg`; o download troca os nomes pelos códigos do formulário."""

    base: BaseCJSG = Field(
        default="acordaos",
        description="Qual busca do portal: os acórdãos do 2º grau, as decisões monocráticas, as decisões da "
        "Vice-Presidência, as das turmas recursais (quase nada desde 2023) ou as das turmas recursais no PJe. "
        "Cada uma tem os seus filtros; o que ela não tem é recusado.",
    )
    modo_busca: ModoBusca = Field(
        default="todas",
        description="Fora dos acórdãos: ``todas`` as palavras, ``qualquer`` uma delas (não no PJe) ou a ``frase`` "
        "exata.",
    )
    numero_processo: Annotated[str | None, NumeroDeProcessoConferido(), AfterValidator(cnj_formatado)] = Field(
        default=None,
        description="Número CNJ, com ou sem a máscara: traz todos os acórdãos do processo. É outra pesquisa do portal, "
        "que não aceita termo nem outro filtro; passe ``pesquisa=\"\"``. ``tamanho_pagina`` e ``auto_chunk`` não têm "
        "efeito nela.",
    )
    comarca: UmNome = Field(
        default=None, description=f"Só nas turmas recursais: nome, {PELO_NOME_DA_OPCAO}, como ``Uberlândia``."
    )
    pesquisar_por: Literal["ementa", "acordao"] = Field(
        default="ementa", description="``acordao`` busca no inteiro teor."
    )
    order_by: Literal[0, 1, 2, "0", "1", "2"] = Field(
        default=2, description="``2`` data de julgamento, ``1`` data de publicação, ``0`` precisão."
    )
    # Medido em 25/12/2026: nos acórdãos, 10 por página são 58 KB em 9,2 s, e 50, 221 KB em 9,5 s; nas
    # monocráticas, que trazem o texto inteiro, 50 são até 1,1 MB em 2 a 4 s.
    tamanho_pagina: Literal[10, 20, 50] = Field(
        default=50,
        description="Decisões por página. O padrão, o máximo do portal, poupa pedidos e captchas; para uma amostra "
        "pequena, use ``10`` com ``paginas=1``.",
    )
    orgao_julgador: NomeOuLista = Field(
        default=None,
        description=f"Nome, {PELO_NOME_DA_OPCAO}, como ``1ª CÂMARA CÍVEL``; a lista traz os de qualquer um. "
        "Nas turmas recursais, um só, da ``comarca`` informada; as outras bases não o têm.",
    )
    relator: NomeOuLista = Field(
        default=None,
        description=f"Nome, {PELO_NOME_DA_OPCAO}, ou como na coluna ``relator``, com ou sem ``Des.(a)``, como "
        "``Newton Teixeira Carvalho``; sem ``(JD Convocado)``, traz também a opção com ele. "
        "Fora dos acórdãos, um só, e o nome com mais de uma opção é recusado.",
    )
    classe: NomeOuLista = Field(
        default=None, description=f"Nome, {PELO_NOME_DA_OPCAO}, como na coluna ``tipo_ato`` (``Apelação Cível``)."
    )
    assunto: NomeOuLista = Field(
        default=None,
        description=f"Caminho, {PELO_NOME_DA_OPCAO}, como ``CIVIL > Responsabilidade Civil > Indenização por Dano "
        "Moral``, ou só o último nível, se ele não se repete.",
    )

    @model_validator(mode="after")
    def _filtros_da_base(self) -> InputCJSGTJMG:
        if self.numero_processo is not None:
            self._conferir_so_o_numero()
        elif self.base == "acordaos":
            self._conferir_acordaos()
        else:
            self._conferir_outra_base()
        return self

    def _conferir_so_o_numero(self) -> None:
        if self.base != "acordaos":
            raise ValueError(f"numero_processo só vale na busca de acórdãos, e não em base={self.base!r}.")
        filtros = [nome for nome in _FILTROS_DA_BUSCA if informado(getattr(self, nome))]
        filtros += [nome for nome in ("modo_busca", "pesquisar_por", "order_by") if not self._no_padrao(nome)]
        if filtros:
            raise ValueError(
                f"a pesquisa por número do TJMG não aceita {', '.join(filtros)}: use numero_processo sozinho, com "
                'pesquisa="".'
            )

    def _no_padrao(self, nome: str) -> bool:
        return str(getattr(self, nome)) == _PADRAO[nome]

    def _conferir_acordaos(self) -> None:
        # As turmas têm só a data de publicação, exigem termo, não filtram classe nem assunto e repetem documentos:
        # a mesma busca não serve às duas, e somá-las sem dizer misturaria recortes diferentes.
        if "base" not in self.model_fields_set:
            avisar(
                "TJMG cjsg: a busca traz só os acórdãos do tribunal. As turmas recursais ficam em outras duas buscas "
                'do portal, com filtros próprios: base="turmas_recursais" (quase tudo até 2022) e '
                'base="turmas_recursais_pje". No cjsg do TJMG, base="acordaos" busca só no tribunal, sem este aviso.'
            )
        if informado(self.comarca) or self.modo_busca != "todas":
            raise ValueError("comarca e modo_busca não existem na busca de acórdãos; veja base=.")
        avisar_numero_no_termo(
            "TJMG cjsg", self.pesquisa, "O portal o procura nas palavras da decisão, e a busca volta vazia."
        )
        # Sondagem de 30/11/2026: sem palavras, o captcha valida e a busca volta
        # ao formulario com "Informe o(a) Criterio de pesquisa "palavras". ...
        # * pelo menos um dos campos e obrigatorio."; as datas nao estao no grupo.
        # Com o órgão julgador ou o relator, a busca sem palavras é listada (18/12/2026: 538 e 114
        # acórdãos de 01 a 15/03/2024); a referência legislativa a biblioteca não envia.
        exigir_algum_criterio(
            "TJMG cjsg",
            'O formulário exige "palavras" ou outro campo do grupo obrigatório (órgão julgador, relator, '
            "referência legislativa); as datas não bastam.",
            pesquisa=self.pesquisa,
            orgao_julgador=self.orgao_julgador,
            relator=self.relator,
        )

    def _filtros_que_a_base_nao_tem(self) -> list[str]:
        ausentes = _SO_DOS_ACORDAOS + (() if self.base in _BASES_COM_COMARCA else ("comarca", "orgao_julgador"))
        fora_do_padrao = [nome for nome in ("pesquisar_por", "order_by", "auto_chunk") if not self._no_padrao(nome)]
        return [nome for nome in ausentes if informado(getattr(self, nome))] + fora_do_padrao

    def _conferir_outra_base(self) -> None:
        base = self.base
        _exigir_termo(f"TJMG cjsg, base={base!r}", self.pesquisa)
        if recusados := self._filtros_que_a_base_nao_tem():
            datas = " A data que o portal filtra nela é a de publicação: use data_publicacao_*."
            raise ValueError(
                f"a busca de base={base!r} não tem {', '.join(recusados)}."
                + (datas if any(nome.startswith("data_") for nome in recusados) else "")
            )
        varios = [nome for nome in ("relator", "orgao_julgador") if len(getattr(self, nome) or ()) > 1]
        if varios:
            raise ValueError(f"a busca de base={base!r} aceita um nome só em {', '.join(varios)}.")
        _exigir_comarca_do_orgao(self.orgao_julgador, self.comarca)
        if base == "turmas_recursais_pje" and self.modo_busca == "qualquer":
            raise ValueError("a busca das turmas recursais no PJe não tem modo_busca='qualquer'.")


class OutputCJSGTJMG(OutputCJSGBase, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJMGScraper.cjsg`."""

    processo_interno: str | None = None
    tipo_ato: str | None = None
    relator: str | None = None
    proc_ano: str | None = None
    proc_numero: str | None = None
    id_acordao: str | None = None
    inteiro_teor: str | None = None
    tipo_documento: str | None = None
    base: str | None = None
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None


class InputCJPGTJMG(SearchBase, DataPublicacaoMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJMGScraper.cjpg`; a data é a da publicação, a única que o portal filtra."""

    FILTRO_DE_DATA: ClassVar[str] = "data_publicacao"

    modo_busca: ModoBusca = Field(
        default="todas", description="``todas`` as palavras, ``qualquer`` uma delas ou a ``frase`` exata."
    )
    tamanho_pagina: Literal[10, 20, 50] = Field(
        default=50,
        description="Sentenças por página. O padrão, o máximo do portal, poupa pedidos e captchas; para uma amostra "
        "pequena, use ``10`` com ``paginas=1``.",
    )
    comarca: UmNome = Field(default=None, description=f"Nome, {PELO_NOME_DA_OPCAO}, como ``Uberlândia``.")
    orgao_julgador: UmNome = Field(
        default=None,
        description=f"Nome da vara, {PELO_NOME_DA_OPCAO}, depois de escolhida a ``comarca``, que o formulário exige.",
    )
    relator: UmNome = Field(
        default=None, description=f"Nome do juiz, {PELO_NOME_DA_OPCAO}, ou como na coluna ``relator``."
    )

    @model_validator(mode="after")
    def _criterios(self) -> InputCJPGTJMG:
        _exigir_termo("TJMG cjpg", self.pesquisa)
        _exigir_comarca_do_orgao(self.orgao_julgador, self.comarca)
        return self


class OutputCJPGTJMG(OutputCJPGBase, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJMGScraper.cjpg`; a lista do portal não traz o texto, a classe, o assunto nem a vara."""

    processo_interno: str | None = None
    tipo_documento: str | None = None
    id_sentenca: str | None = None


class InputBaixarSentencasTJMG(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`TJMGScraper.baixar_sentencas`."""

    cjpg: TabelaDeEntrada


class OutputBaixarSentencasTJMG(OutputCJPGTJMG):
    """Colunas de :meth:`TJMGScraper.baixar_sentencas`: as do :class:`OutputCJPGTJMG`, o arquivo e o motivo."""

    caminho_sentenca: str | None = None
    motivo_falha: str | None = None


class InputBaixarAcordaosTJMG(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJMGScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJMG(OutputBaixarAcordaosBase, OutputCJSGTJMG):
    """Colunas de :meth:`TJMGScraper.baixar_acordaos`: as do :class:`OutputCJSGTJMG`, o PDF e o motivo."""


class InputCPOSGTJMG(CnjInputBase, RetomadaMixin):
    """Filtros de :meth:`TJMGScraper.cposg`."""

    id_cnj: Annotated[
        list[Any],
        IDS_CNJ_DO_LOTE,
        NumeroDeProcessoConferido(DIGITOS_TJMG),
        ImpressaoNaIdentidade(),
    ]


class OutputCPOSGTJMG(OutputCnjConsultaBase):
    """Colunas de :meth:`TJMGScraper.cposg`, uma linha por recurso."""

    processo: str
    processo_interno: str | None = None
    segredo_justica: bool | None = None
    situacao: str | None = None
    secretaria: str | None = None
    classe: str | None = None
    assunto: str | None = None
    orgao_julgador: str | None = None
    data_cadastramento: datetime.date | None = None
    data_distribuicao: datetime.date | None = None
    documento_origem: str | None = None
    tipo_documento_origem: str | None = None
    principal: bool | None = None
    partes: list[dict] | None = None
    motivo_falha: str | None = None
