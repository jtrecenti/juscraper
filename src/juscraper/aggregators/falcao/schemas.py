"""Pydantic schemas for the Falcao aggregator (Jurisprudencia Nacional da JT).

O sistema "Jurisprudencia Nacional" (hospedado pelo CSJT em
``https://jurisprudencia.jt.jus.br``, backend interno ``falcao``) expoe uma
busca unica sobre varias colecoes de documentos da Justica do Trabalho (TST +
os 24 TRTs). O endpoint publico ``/no-auth/pesquisa`` aceita um termo livre
(``texto``), a colecao alvo (``colecao``) e filtros opcionais.

Particularidades do backend refletidas aqui:

- **Colecao obrigatoria**: sem ``colecao`` o backend levanta ``NullPointerException``.
  Default ``"acordaos"`` (jurisprudencia de 2o grau, caso mais comum).
- **Tamanho de pagina restrito**: usuarios nao autenticados so podem pedir
  paginas de tamanho 5 ou 10. Qualquer outro valor recebe 403 do backend.
- **Datas em ISO** ``AAAA-MM-DD`` filtrando por data de juntada (``dataJuntada``);
  ``DD/MM/AAAA`` e ``date`` sao convertidos antes de submeter.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, ClassVar

from pydantic import ConfigDict, ValidationInfo, field_validator, model_validator

from ...schemas import (
    AutoChunkMixin,
    DataConvertida,
    InteiroSemBool,
    OutputCJSGBase,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
)

# ``dataFim`` sem ``dataInicio`` devolve HTTP 400 (``For input string: ""``,
# visto em 16/11/2026); ``dataInicio`` sozinho funciona. Quando so o limite
# superior e pedido, este piso vai como ``dataInicio``.
#
# Nao usa ``fill_open_ended_dates`` (``utils/params.py``) de proposito: ele
# tambem preenche o fim com a data de hoje, que mudaria a identidade do
# checkpoint a cada dia, e avisa a cada chamada. 1900-01-01 e o valor
# conferido ao vivo. Mora no schema, que o confere; o download o importa daqui.
DATA_INICIO_PISO_DATE = date(1900, 1, 1)  # Em ``date``, o piso da divisão por data.
DATA_INICIO_PISO = DATA_INICIO_PISO_DATE.isoformat()

# Texto CSV ou lista; o download junta a lista em CSV, que o backend parte na vírgula.
FiltroCsv = Annotated[str | list[str] | None, SemItemVazio]

COLECOES: tuple[str, ...] = (
    "acordaos",
    "sentencas",
    "decisoesmonocraticas",
    "precedentes",
    "recursorevista",
)
"""Colecoes aceitas pelo parametro ``colecao`` da API ``/no-auth/pesquisa``."""

ORDENACOES: tuple[str, ...] = (
    "mais_relevante",
    "mais_recente",
    "menos_recente",
)
"""Valores aceitos pelo parametro ``ordenacao`` (default do backend: relevancia)."""

TAMANHOS_PERMITIDOS: tuple[int, ...] = (5, 10)
"""Tamanhos de pagina que o backend libera para usuario nao autenticado."""


class InputListarDecisoesFalcao(SearchBase, AutoChunkMixin, RetomadaMixin):
    """Filtros aceitos por :meth:`FalcaoScraper.listar_decisoes`.

    Herda ``pesquisa`` (obrigatorio) e ``paginas`` de :class:`SearchBase`
    (``extra="forbid"``). Cada filtro corresponde a um parametro da
    querystring do endpoint ``/no-auth/pesquisa`` — o nome canonico do
    juscraper (``relator``, ``classe``, ...) e traduzido para o nome do
    backend (``nomeRelator``, ``classeProcesso``, ...) em
    :func:`juscraper.aggregators.falcao.download.build_pesquisa_params`.

    Campos:
        colecao: Colecao alvo. Um de :data:`COLECOES`. Default ``"acordaos"``.
        tamanho_pagina: Documentos por pagina. So ``5`` ou ``10`` para
            usuario nao autenticado (:data:`TAMANHOS_PERMITIDOS`). Default 10.
        tribunais: Sigla(s) de tribunal (``"TST"``, ``"TRT3"``, ...). Backend:
            ``tribunais`` (CSV).
        relator: Nome(s) de relator. Backend: ``nomeRelator`` (CSV).
        orgao_julgador: Orgao(s) julgador(es). Backend: ``orgaoJulgador`` (CSV).
        classe: Sigla(s) da classe processual (``"ROT"``, ``"ATOrd"``), a
            mesma da coluna de saida ``classe_sigla``. Backend:
            ``classeProcesso`` (CSV). O nome por extenso (coluna ``classe``)
            devolve zero resultados sem erro.
        fase_processual: Fase(s) processual(is). Backend: ``faseProcessual`` (CSV).
        prioridade: Marcador(es) de prioridade. Backend: ``prioridade`` (CSV).
        tem_ementa: Restringe a documentos com (``True``) ou sem (``False``)
            ementa. Backend: ``temEmenta``, com ``S``/``N``.
        somente_ementa: Busca ``texto`` apenas nas ementas. Backend:
            ``pesquisaSomenteNasEmentas``, com ``temEmenta=S``, como no site;
            não combina com ``tem_ementa=False``.
        ordenacao: Ordem dos resultados. Um de :data:`ORDENACOES`. Backend:
            ``ordenacao``. Default ``None``, que o client resolve: ``menos_recente``
            na coleta de todas as paginas e com ``retomada``, salvo em
            ``precedentes``; relevancia do backend nos demais casos.
        data_juntada_inicio: Limite inferior de ``dataJuntada`` (ISO
            ``AAAA-MM-DD``). Backend: ``dataInicio``. Opcional.
        data_juntada_fim: Limite superior de ``dataJuntada`` (ISO
            ``AAAA-MM-DD``). Backend: ``dataFim``. Opcional; sem
            ``data_juntada_inicio``, ``dataInicio`` vai como ``1900-01-01``.
        retomada: Pasta da coleta retomável (:class:`RetomadaMixin`); a pasta
            com a coleta da mesma busca é retomada sem requisitar as páginas já
            gravadas. Não vai ao backend. Default ``None``.
        auto_chunk: Com ``paginas=None``, divide por ``data_juntada`` a busca
            com mais de 200 documentos, que o backend não entrega inteira
            (:class:`AutoChunkMixin`).
            Nao vai ao backend. Default ``True``.

    Os nomes ``data_juntada_*`` sao explicitos de proposito: o backend filtra
    por data de juntada do documento (nao julgamento nem publicacao), entao
    reusar ``data_julgamento_*``/``data_publicacao_*`` induziria o usuario a
    erro. Mesmo racional da excecao do
    ``DatajudScraper`` (``data_ajuizamento_*``).
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    colecao: str = "acordaos"
    # Sem o ``ge=1`` de ``TamanhoPagina``: ``0`` cairia no "≥ 1" generico antes
    # de ``_validar_tamanho``, que lista os valores aceitos.
    tamanho_pagina: InteiroSemBool = 10
    tribunais: FiltroCsv = None
    relator: FiltroCsv = None
    orgao_julgador: FiltroCsv = None
    classe: FiltroCsv = None
    fase_processual: FiltroCsv = None
    prioridade: FiltroCsv = None
    tem_ementa: bool | None = None
    somente_ementa: bool | None = None
    ordenacao: str | None = None
    data_juntada_inicio: DataConvertida = None
    data_juntada_fim: DataConvertida = None

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )

    @field_validator("colecao")
    @classmethod
    def _validar_colecao(cls, v: str) -> str:
        if v not in COLECOES:
            raise ValueError(
                f"colecao invalida: {v!r}. Aceitas: {', '.join(COLECOES)}."
            )
        return v

    @field_validator("tribunais", "relator", "orgao_julgador", "classe", "fase_processual", "prioridade")
    @classmethod
    def _sem_valor_vazio_no_csv(cls, valor: str | list[str] | None, info: ValidationInfo) -> str | list[str] | None:
        # O backend parte o filtro na vírgula: ``"TRT1,,TRT2"``, ``",TRT1"`` e o item
        # ``"TRT1,"`` da lista mandariam um valor vazio, que filtra por outra coisa.
        if valor is None:
            return None
        csv = valor if isinstance(valor, str) else ",".join(valor)
        if any(not parte.strip() for parte in csv.split(",")):
            raise ValueError(
                f"{info.field_name} não aceita valor vazio entre vírgulas (recebeu {valor!r}); "
                "o backend parte o filtro na vírgula. Para buscar sem o filtro, passe None."
            )
        return valor

    @field_validator("tamanho_pagina")
    @classmethod
    def _validar_tamanho(cls, v: int) -> int:
        if v not in TAMANHOS_PERMITIDOS:
            raise ValueError(
                "tamanho_pagina para usuario nao autenticado so aceita "
                f"{TAMANHOS_PERMITIDOS}; recebido {v!r}."
            )
        return v

    @field_validator("ordenacao")
    @classmethod
    def _validar_ordenacao(cls, v: str | None) -> str | None:
        if v is not None and v not in ORDENACOES:
            raise ValueError(
                f"ordenacao invalida: {v!r}. Aceitas: {', '.join(ORDENACOES)}."
            )
        return v

    @model_validator(mode="after")
    def _fim_depois_do_piso(self) -> InputListarDecisoesFalcao:
        """Só com o fim, a busca envia o piso como ``dataInicio``, e o intervalo sairia invertido.

        As duas datas chegam em ISO (o client as converte antes do schema), que ordena como texto.
        """
        fim = self.data_juntada_fim
        if self.data_juntada_inicio is None and fim is not None and fim < DATA_INICIO_PISO:
            raise ValueError(
                f"'data_juntada_fim' ({fim}) é anterior a {DATA_INICIO_PISO}, "
                "o início que a busca envia quando só o limite superior é informado."
            )
        return self

    @model_validator(mode="after")
    def _so_ementas_com_ementa(self) -> InputListarDecisoesFalcao:
        # A busca só nas ementas vai com ``temEmenta=S``, como no site; pedir
        # também os documentos sem ementa não teria resultado.
        if self.somente_ementa and self.tem_ementa is False:
            raise ValueError(
                "somente_ementa=True busca só nas ementas e já restringe aos documentos com ementa; "
                "não combina com tem_ementa=False."
            )
        return self


class OutputListarDecisoesFalcao(OutputCJSGBase):
    """Colunas observaveis em uma linha do DataFrame de :meth:`FalcaoScraper.listar_decisoes`.

    Cada colecao devolve um shape proprio (``acordaos`` traz ``textoAcordao``,
    ``sentencas`` traz ``textoSentenca``, etc.), mas o parser normaliza um
    nucleo canonico comum e propaga o restante via ``extra="allow"``.

    Colunas garantidas:
        processo: Numero CNJ do processo (``numeroProcesso``). Na colecao
            ``precedentes``, que nao tem processo, recebe uma chave legivel
            ``{tribunal}-{tipo}-{numero}`` (``TST-SUM-392``; OJ do TST leva o
            orgao, ``TST-OJ-SBDI2-130``). Sem ``tipo`` ou ``numero``, a chave
            é ``{tribunal}-id{id}``. Registros BANJUR sem ``id`` usam
            ``{tribunal}-idTema{idTema}``.
        colecao: Colecao de origem do documento (uma de :data:`COLECOES`).
        tribunal: Sigla do tribunal de origem (``TST``, ``TRT1``..``TRT24``).
        relator: Magistrado do documento. ``relator``/``nomeRelator`` e, quando
            vazio (juiz singular), ``nomeRedator``.
        classe: Nome da classe processual por extenso.
        classe_sigla: Sigla da classe (``ROT``, ``ATOrd``), o valor aceito
            pelo filtro ``classe``.
        ementa: Ementa em texto corrido, sem HTML; ``None`` quando o documento
            nao tem ementa.
        data_julgamento: Data de julgamento (``dataJulgamento``), quando existir.
        data_juntada: Data de juntada (``dataJuntada``), quando existir.

    ``extra="allow"`` propaga os demais campos brutos da colecao
    (``textoAcordao``, ``score``, ``nomeRelator``, ...). Os campos
    ``highlight*`` do backend não entram: incluem marcações do termo buscado
    e variantes anonimizadas. O JSON de ``listar_decisoes_download`` preserva
    esses campos; o DataFrame mantém os campos brutos de inteiro teor.
    """

    colecao: str
    tribunal: str | None = None
    relator: str | None = None
    classe: str | None = None
    classe_sigla: str | None = None
    data_juntada: str | None = None

    model_config = ConfigDict(extra="allow")
