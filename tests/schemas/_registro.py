"""Registro dos schemas pydantic e dos raspadores, compartilhado por ``tests/schemas``.

Os mapas ``EXPECTED_*`` ligam cada endpoint publico ``(sigla, endpoint)`` ao seu
schema ``Input*`` ou ``Output*``. A manutencao e explicita de proposito:
:mod:`tests.schemas.test_schema_coverage_gates` reprova endpoint implementado sem
entrada e entrada sem endpoint, e os demais testes de ``tests/schemas`` derivam
os casos daqui.

Tudo aqui falha alto: raspador que nao importa, schema que nao resolve e entrada
sem raspador levantam com o erro original, em vez de sumir dos testes.
"""
from __future__ import annotations

import importlib
import inspect
import pkgutil
from collections.abc import Callable, Iterable, Iterator
from datetime import date
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple, get_args, get_origin

import pandas as pd
from pydantic import BaseModel
from pydantic.fields import FieldInfo

import juscraper
import juscraper.aggregators
import juscraper.courts
from juscraper.utils.lote import DownloadEmLote
from tests._tooling import carregar_script

_TABELA_COBERTURA = carregar_script(
    "tabela_cobertura", Path(__file__).resolve().parents[2] / "scripts" / "tabela_cobertura.py"
)

_LOOKUP = (
    "devolve a tabela de codigos do formulario do portal; so recebe um literal "
    "(``grau``, ``tribunal``), e um ``Input*`` seria cerimonia sem validacao (refs #228); "
    "``listar_facetas_eproc`` valida os filtros pelos schemas do ``cjpg`` e do ``cjsg``"
)
_DOCUMENTO = "baixa o documento de uma linha ja coletada; os argumentos sao os codigos dessa linha, sem filtros"
_CONFIGURACAO = "configura o raspador, nao consulta o portal"
_SOBRE_A_TABELA = "reorganiza uma tabela ja baixada; o argumento e ela, sem filtros"

#: Downloads do documento de uma linha ja coletada: os unicos nomes de
#: :data:`FORA_DO_REGISTRO` que nao vem de ``scripts/tabela_cobertura.py``.
DOCUMENTOS = (
    "baixar_acordao", "baixar_acordao_eproc", "baixar_acordao_por_processo", "baixar_inteiro_teor", "baixar_peca",
    "baixar_sentenca", "baixar_documento_audiencia",
)

#: Metodos publicos que nao pedem schema, pelo nome, com o motivo. A chave e o nome
#: e nao a classe que define o metodo: o nome tem o mesmo papel em toda a
#: biblioteca, e mover o metodo de classe (para um mixin, por exemplo) nao muda
#: nada aqui. As listas de valores e a configuracao vem da lista unica de
#: auxiliares de ``scripts/tabela_cobertura.py``; a autenticacao, auxiliar la, tem
#: schema. Os demais metodos publicos implementados (:func:`endpoints_publicos`)
#: precisam de entrada em ``EXPECTED_*_SCHEMAS``.
FORA_DO_REGISTRO: dict[str, str] = {
    **dict.fromkeys(_TABELA_COBERTURA.LISTAS_DE_VALORES, _LOOKUP),
    **dict.fromkeys(_TABELA_COBERTURA.CONFIGURACAO, _CONFIGURACAO),
    **dict.fromkeys(_TABELA_COBERTURA.SOBRE_A_TABELA, _SOBRE_A_TABELA),
    **dict.fromkeys(DOCUMENTOS, _DOCUMENTO),
}

#: Tribunais com ``vinculos``, nos mapas de Input e de Output, com o mesmo schema.
_COM_VINCULOS = ("tjac", "tjal", "tjam", "tjce", "tjms", "tjpe", "tjsp", "trf1", "trf3", "trf5", "trf6")

#: O ``cposg`` da família eSAJ, nos mapas de Input e de Output, com o mesmo schema.
_COM_CPOSG_DO_ESAJ = [(sigla, "cposg") for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms", "tjsp")]

#: Tribunais com download em lote (``juscraper.utils.lote.baixar_em_lote``), nos mapas de Input e de Output.
_COM_BAIXAR_ACORDAOS = ("tjce", "tjms", "tjsp")
_COM_BAIXAR_ACORDAOS_POR_PROCESSO = ("tjac", "tjal", "tjam", "tjsp")
_COM_BAIXAR_SENTENCAS = ("tjms", "tjsp")

# (tribunal_code_lowercase, endpoint_name) -> (module_path, class_name)
#
# eSAJ-puros (TJAC/TJAL/TJAM/TJCE/TJMS) compartilham ``InputCJSGEsajPuro`` em
# ``juscraper.courts._esaj.schemas`` porque a assinatura publica e identica.
# TJSP tem schema proprio porque a API diverge (``fonte``, os filtros do eproc e, no nome antigo da
# instância, ``baixar_sg`` em vez de ``origem``).
EXPECTED_COURT_SCHEMAS: dict[tuple[str, str], tuple[str, str]] = {
    # Familia eSAJ-puros
    ("tjac", "cjsg"): ("juscraper.courts._esaj.schemas", "InputCJSGEsajPuro"),
    ("tjal", "cjsg"): ("juscraper.courts._esaj.schemas", "InputCJSGEsajPuro"),
    ("tjam", "cjsg"): ("juscraper.courts._esaj.schemas", "InputCJSGEsajPuro"),
    ("tjce", "cjsg"): ("juscraper.courts._esaj.schemas", "InputCJSGEsajPuro"),
    ("tjms", "cjsg"): ("juscraper.courts._esaj.schemas", "InputCJSGEsajPuro"),
    # TJSP
    ("tjsp", "cjsg"): ("juscraper.courts.tjsp.schemas", "InputCJSGTJSP"),
    ("tjsp", "cjpg"): ("juscraper.courts.tjsp.schemas", "InputCJPGTJSP"),
    ("tjsp", "cpopg"): ("juscraper.courts._esaj.schemas", "InputCPOPGEsaj"),
    ("tjac", "cpopg"): ("juscraper.courts._esaj.schemas", "InputCPOPGEsaj"),
    ("tjal", "cpopg"): ("juscraper.courts._esaj.schemas", "InputCPOPGEsaj"),
    ("tjam", "cpopg"): ("juscraper.courts._esaj.schemas", "InputCPOPGEsaj"),
    ("tjce", "cpopg"): ("juscraper.courts._esaj.schemas", "InputCPOPGEsaj"),
    ("tjms", "cpopg"): ("juscraper.courts._esaj.schemas", "InputCPOPGEsaj"),
    **dict.fromkeys(_COM_CPOSG_DO_ESAJ, ("juscraper.courts._esaj.schemas", "InputCPOSGEsaj")),
    **{
        (sigla, "vinculos"): ("juscraper.schemas.consulta", "InputVinculos")
        for sigla in _COM_VINCULOS
    },
    # TJMS herda o cjpg do TJSP (``_esaj/cjpg.py``), com o mesmo schema (#487).
    ("tjms", "cjpg"): ("juscraper.courts._esaj.schemas", "InputCJPGEsaj"),
    # Demais tribunais
    ("tjba", "cjsg"): ("juscraper.courts.tjba.schemas", "InputCJSGTJBA"),
    ("tjba", "baixar_acordaos"): ("juscraper.courts.tjba.schemas", "InputBaixarAcordaosTJBA"),
    ("tjdft", "cjsg"): ("juscraper.courts.tjdft.schemas", "InputCJSGTJDFT"),
    ("tjes", "cjsg"): ("juscraper.courts.tjes.schemas", "InputCJSGTJES"),
    ("tjes", "cjpg"): ("juscraper.courts.tjes.schemas", "InputCJPGTJES"),
    ("tjgo", "cjsg"): ("juscraper.courts.tjgo.schemas", "InputCJSGTJGO"),
    ("tjgo", "baixar_acordaos"): ("juscraper.courts.tjgo.schemas", "InputBaixarAcordaosTJGO"),
    ("tjmg", "cjsg"): ("juscraper.courts.tjmg.schemas", "InputCJSGTJMG"),
    ("tjmg", "baixar_acordaos"): ("juscraper.courts.tjmg.schemas", "InputBaixarAcordaosTJMG"),
    ("tjmg", "cjpg"): ("juscraper.courts.tjmg.schemas", "InputCJPGTJMG"),
    ("tjmg", "baixar_sentencas"): ("juscraper.courts.tjmg.schemas", "InputBaixarSentencasTJMG"),
    ("tjmg", "cposg"): ("juscraper.courts.tjmg.schemas", "InputCPOSGTJMG"),
    ("tjmg", "vinculos"): ("juscraper.schemas.consulta", "InputVinculos"),
    ("tjmt", "cjsg"): ("juscraper.courts.tjmt.schemas", "InputCJSGTJMT"),
    ("tjpa", "cjsg"): ("juscraper.courts.tjpa.schemas", "InputCJSGTJPA"),
    ("tjpb", "cjsg"): ("juscraper.courts.tjpb.schemas", "InputCJSGTJPB"),
    ("tjpb", "baixar_acordaos"): ("juscraper.courts.tjpb.schemas", "InputBaixarAcordaosTJPB"),
    ("tjpe", "cjsg"): ("juscraper.courts.tjpe.schemas", "InputCJSGTJPE"),
    ("tjpi", "cjsg"): ("juscraper.courts.tjpi.schemas", "InputCJSGTJPI"),
    ("tjpi", "baixar_acordaos"): ("juscraper.courts.tjpi.schemas", "InputBaixarAcordaosTJPI"),
    ("stm", "cjsg"): ("juscraper.courts.stm.schemas", "InputCJSGSTM"),
    ("stm", "baixar_inteiros_teores"): ("juscraper.courts.stm.schemas", "InputBaixarInteirosTeoresSTM"),
    ("stm", "baixar_modais"): ("juscraper.courts.stm.schemas", "InputBaixarModaisSTM"),
    ("stm", "listar_processos"): ("juscraper.courts.stm.schemas", "InputListarProcessosSTM"),
    ("stm", "movimentacoes"): ("juscraper.courts.stm.schemas", "InputMovimentacoesSTM"),
    ("stm", "listar_sessoes"): ("juscraper.courts.stm.schemas", "InputListarSessoesSTM"),
    ("stm", "pautas"): ("juscraper.courts.stm.schemas", "InputPautasSTM"),
    ("tjpr", "cjsg"): ("juscraper.courts.tjpr.schemas", "InputCJSGTJPR"),
    ("tjpr", "baixar_acordaos"): ("juscraper.courts.tjpr.schemas", "InputBaixarAcordaosTJPR"),
    ("tjrj", "cjsg"): ("juscraper.courts.tjrj.schemas", "InputCJSGTJRJ"),
    ("tjrj", "baixar_acordaos"): ("juscraper.courts.tjrj.schemas", "InputBaixarAcordaosTJRJ"),
    ("tjrn", "cjsg"): ("juscraper.courts.tjrn.schemas", "InputCJSGTJRN"),
    ("tjro", "cjsg"): ("juscraper.courts.tjro.schemas", "InputCJSGTJRO"),
    ("tjrr", "cjsg"): ("juscraper.courts.tjrr.schemas", "InputCJSGTJRR"),
    ("tjrs", "cjsg"): ("juscraper.courts.tjrs.schemas", "InputCJSGTJRS"),
    ("tjsc", "cjsg"): ("juscraper.courts.tjsc.schemas", "InputCJSGTJSC"),
    ("tjsc", "baixar_acordaos"): ("juscraper.courts.tjsc.schemas", "InputBaixarAcordaosTJSC"),
    ("tjsc", "listar_diario"): ("juscraper.courts.tjsc.schemas", "InputListarDiarioTJSC"),
    ("tjto", "cjsg"): ("juscraper.courts.tjto.schemas", "InputCJSGTJTO"),
    ("tjto", "cjpg"): ("juscraper.courts.tjto.schemas", "InputCJPGTJTO"),
    ("tjto", "baixar_acordaos"): ("juscraper.courts.tjto.schemas", "InputBaixarAcordaosTJTO"),
    ("tjto", "cjsg_ementa"): (
        "juscraper.courts.tjto.schemas",
        "InputCjsgEmentaTJTO",
    ),
    # PJe consulta pública JSF (TRF5): schema da família ``_trf``.
    ("trf5", "cpopg"): ("juscraper.courts._trf.schemas", "InputCpopgTRF"),
    # TRF1 e TRF3: consulta pública do PJe pela API JSON (família ``_pje_api``).
    ("trf1", "cpopg"): ("juscraper.courts.trf1.schemas", "InputCpopgTRF1"),
    ("trf1", "cposg"): ("juscraper.courts.trf1.schemas", "InputCposgTRF1"),
    ("trf2", "cjsg"): ("juscraper.courts.trf2.schemas", "InputCJSGTRF2"),
    ("trf2", "baixar_acordaos"): ("juscraper.courts._eproc.trf_schemas", "InputBaixarAcordaosEprocTRF"),
    ("trf4", "cjsg"): ("juscraper.courts.trf4.schemas", "InputCJSGTRF4"),
    ("trf4", "cjpg"): ("juscraper.courts.trf4.schemas", "InputCJPGTRF4"),
    ("trf4", "baixar_acordaos"): ("juscraper.courts._eproc.trf_schemas", "InputBaixarAcordaosEprocTRF"),
    ("trf3", "cpopg"): ("juscraper.courts.trf3.schemas", "InputCpopgTRF3"),
    ("trf3", "cposg"): ("juscraper.courts.trf3.schemas", "InputCposgTRF3"),
    # Busca de jurisprudência do TRF3 (portal próprio, fora do PJe).
    ("trf3", "cjsg"): ("juscraper.courts.trf3.cjsg_schemas", "InputCJSGTRF3"),
    ("trf3", "baixar_acordaos"): ("juscraper.courts.trf3.cjsg_schemas", "InputBaixarAcordaosTRF3"),
    # TJPE 1º grau roda o mesmo PJe ConsultaPública dos TRFs.
    ("tjpe", "cpopg"): ("juscraper.courts._trf.schemas", "InputCpopgTRF"),
    # eproc consulta pública (TRF6) — captcha-gated.
    ("trf6", "cpopg"): ("juscraper.courts.trf6.schemas", "InputCpopgTRF6"),
    # Busca de jurisprudencia do STF (acordaos e monocraticas).
    ("stf", "listar_decisoes"): ("juscraper.courts.stf.schemas", "InputListarDecisoesSTF"),
    ("stf", "contar_decisoes"): ("juscraper.courts.stf.schemas", "InputContarDecisoesSTF"),
    ("stf", "listar_facetas"): ("juscraper.courts.stf.schemas", "InputListarFacetasSTF"),
    ("stf", "listar_pecas"): ("juscraper.courts.stf.schemas", "InputListarPecasSTF"),
    ("stf", "consultar_processos"): ("juscraper.courts.stf.processos_schemas", "InputConsultarProcessosSTF"),
    ("stf", "baixar_pecas"): ("juscraper.courts.stf.schemas", "InputBaixarPecasSTF"),
    ("stf", "baixar_acordaos"): ("juscraper.courts.stf.schemas", "InputBaixarAcordaosSTF"),
    ("stf", "listar_estatisticas"): ("juscraper.courts.stf.schemas", "InputListarEstatisticasSTF"),
    ("stf", "listar_informativos"): ("juscraper.courts.stf.schemas", "InputListarInformativosSTF"),
    ("stf", "listar_noticias"): ("juscraper.courts.stf.schemas", "InputListarNoticiasSTF"),
    ("stf", "listar_audiencias"): ("juscraper.courts.stf.audiencias_schemas", "InputListarAudienciasSTF"),
    ("stf", "baixar_documentos_audiencias"): (
        "juscraper.courts.stf.audiencias_schemas", "InputBaixarDocumentosAudienciasSTF",
    ),
    # Downloads em lote (``juscraper.utils.lote.baixar_em_lote``). Acordao:
    # ``baixar_acordaos`` pelo ``cd_acordao`` (``_esaj/acordao_cjsg.py``) e
    # ``baixar_acordaos_por_processo`` pela movimentacao (``_esaj/acordao.py``),
    # com a mesma assinatura.
    **dict.fromkeys(
        [(sigla, "baixar_acordaos") for sigla in _COM_BAIXAR_ACORDAOS]
        + [(sigla, "baixar_acordaos_por_processo") for sigla in _COM_BAIXAR_ACORDAOS_POR_PROCESSO],
        ("juscraper.courts._esaj.schemas", "InputBaixarAcordaosEsaj"),
    ),
    **dict.fromkeys(
        [(sigla, "baixar_sentencas") for sigla in _COM_BAIXAR_SENTENCAS],
        ("juscraper.courts._esaj.schemas", "InputBaixarSentencasEsaj"),
    ),
    ("tse", "baixar_inteiros_teores"): ("juscraper.courts.tse.schemas", "InputBaixarInteirosTeoresTSE"),
    ("tse", "cjsg"): ("juscraper.courts.tse.schemas", "InputCJSGTSE"),
}

# Agregadores sao mapeados separadamente porque os endpoints fogem do
# padrao cjsg/cjpg/cpopg/cposg.
EXPECTED_AGGREGATOR_SCHEMAS: dict[tuple[str, str], tuple[str, str]] = {
    ("datajud", "listar_processos"): (
        "juscraper.aggregators.datajud.schemas",
        "InputListarProcessosDataJud",
    ),
    ("datajud", "contar_processos"): (
        "juscraper.aggregators.datajud.schemas",
        "InputContarProcessosDataJud",
    ),
    ("jusbr", "auth"): ("juscraper.aggregators.jusbr.schemas", "InputAuthJusBR"),
    ("jusbr", "auth_govbr"): ("juscraper.aggregators.jusbr.schemas", "InputAuthGovbrJusBR"),
    ("jusbr", "cpopg"): ("juscraper.aggregators.jusbr.schemas", "InputCPOPGJusBR"),
    ("jusbr", "download_documents"): (
        "juscraper.aggregators.jusbr.schemas",
        "InputDownloadDocumentsJusBR",
    ),
    ("cnj", "listar_justica_em_numeros"): (
        "juscraper.aggregators.cnj.schemas",
        "InputListarJusticaEmNumerosCNJ",
    ),
    ("cnj", "listar_indicadores"): ("juscraper.aggregators.cnj.schemas", "InputListarIndicadoresCNJ"),
    ("cnj", "listar_atos"): ("juscraper.aggregators.cnj.schemas", "InputListarAtosCNJ"),
    ("cnj", "detalhar_atos"): ("juscraper.aggregators.cnj.schemas", "InputDetalharAtosCNJ"),
    ("comunica_cnj", "listar_comunicacoes"): (
        "juscraper.aggregators.comunica_cnj.schemas",
        "InputListarComunicacoesComunicaCNJ",
    ),
    ("falcao", "listar_decisoes"): ("juscraper.aggregators.falcao.schemas", "InputListarDecisoesFalcao"),
    ("falcao", "contar_por_tribunal"): ("juscraper.aggregators.falcao.schemas", "InputContarPorTribunalFalcao"),
    ("pdpj", "auth"): ("juscraper.aggregators.pdpj.schemas", "InputAuthPdpj"),
    ("pdpj", "auth_govbr"): ("juscraper.aggregators.pdpj.schemas", "InputAuthGovbrPdpj"),
    ("pdpj", "cpopg"): ("juscraper.aggregators.pdpj.schemas", "InputCnjPdpj"),
    ("pdpj", "existe"): ("juscraper.aggregators.pdpj.schemas", "InputCnjPdpj"),
    ("pdpj", "documentos"): ("juscraper.aggregators.pdpj.schemas", "InputCnjPdpj"),
    ("pdpj", "movimentos"): ("juscraper.aggregators.pdpj.schemas", "InputCnjPdpj"),
    ("pdpj", "partes"): ("juscraper.aggregators.pdpj.schemas", "InputCnjPdpj"),
    ("pdpj", "pesquisa"): ("juscraper.aggregators.pdpj.schemas", "InputPesquisaPdpj"),
    ("pdpj", "contar"): ("juscraper.aggregators.pdpj.schemas", "InputContarPdpj"),
    ("pdpj", "download_documents"): (
        "juscraper.aggregators.pdpj.schemas",
        "InputDownloadDocumentsPdpj",
    ),
}

# (sigla, endpoint) -> (modulo, classe) do Output; paralelo aos mapas de Input.
EXPECTED_COURT_OUTPUT_SCHEMAS: dict[tuple[str, str], tuple[str, str]] = {
    # eSAJ-puros compartilham Output — parser dinamico, marcar skip.
    ("tjac", "cjsg"): ("juscraper.courts._esaj.schemas", "OutputCJSGEsaj"),
    ("tjal", "cjsg"): ("juscraper.courts._esaj.schemas", "OutputCJSGEsaj"),
    ("tjam", "cjsg"): ("juscraper.courts._esaj.schemas", "OutputCJSGEsaj"),
    ("tjce", "cjsg"): ("juscraper.courts._esaj.schemas", "OutputCJSGEsaj"),
    ("tjms", "cjsg"): ("juscraper.courts._esaj.schemas", "OutputCJSGEsaj"),
    ("tjsp", "cjsg"): ("juscraper.courts.tjsp.schemas", "OutputCJSGTJSP"),
    ("tjsp", "cjpg"): ("juscraper.courts.tjsp.schemas", "OutputCJPGTJSP"),
    ("tjsp", "cpopg"): ("juscraper.courts._esaj.schemas", "OutputCPOPGEsaj"),
    ("tjac", "cpopg"): ("juscraper.courts._esaj.schemas", "OutputCPOPGEsaj"),
    ("tjal", "cpopg"): ("juscraper.courts._esaj.schemas", "OutputCPOPGEsaj"),
    ("tjam", "cpopg"): ("juscraper.courts._esaj.schemas", "OutputCPOPGEsaj"),
    ("tjce", "cpopg"): ("juscraper.courts._esaj.schemas", "OutputCPOPGEsaj"),
    ("tjms", "cpopg"): ("juscraper.courts._esaj.schemas", "OutputCPOPGEsaj"),
    **dict.fromkeys(_COM_CPOSG_DO_ESAJ, ("juscraper.courts._esaj.schemas", "OutputCPOSGEsaj")),
    **{
        (sigla, "vinculos"): ("juscraper.schemas.consulta", "OutputVinculos")
        for sigla in _COM_VINCULOS
    },
    ("tjms", "cjpg"): ("juscraper.courts._esaj.schemas", "OutputCJPGEsaj"),
    ("tjba", "cjsg"): ("juscraper.courts.tjba.schemas", "OutputCJSGTJBA"),
    ("tjba", "baixar_acordaos"): ("juscraper.courts.tjba.schemas", "OutputBaixarAcordaosTJBA"),
    ("tjdft", "cjsg"): ("juscraper.courts.tjdft.schemas", "OutputCJSGTJDFT"),
    ("tjes", "cjsg"): ("juscraper.courts.tjes.schemas", "OutputCJSGTJES"),
    ("tjes", "cjpg"): ("juscraper.courts.tjes.schemas", "OutputCJPGTJES"),
    ("tjgo", "cjsg"): ("juscraper.courts.tjgo.schemas", "OutputCJSGTJGO"),
    ("tjgo", "baixar_acordaos"): ("juscraper.courts.tjgo.schemas", "OutputBaixarAcordaosTJGO"),
    ("tjmg", "cjsg"): ("juscraper.courts.tjmg.schemas", "OutputCJSGTJMG"),
    ("tjmg", "baixar_acordaos"): ("juscraper.courts.tjmg.schemas", "OutputBaixarAcordaosTJMG"),
    ("tjmg", "cjpg"): ("juscraper.courts.tjmg.schemas", "OutputCJPGTJMG"),
    ("tjmg", "baixar_sentencas"): ("juscraper.courts.tjmg.schemas", "OutputBaixarSentencasTJMG"),
    ("tjmg", "cposg"): ("juscraper.courts.tjmg.schemas", "OutputCPOSGTJMG"),
    ("tjmg", "vinculos"): ("juscraper.schemas.consulta", "OutputVinculos"),
    ("tjmt", "cjsg"): ("juscraper.courts.tjmt.schemas", "OutputCJSGTJMT"),
    ("tjpa", "cjsg"): ("juscraper.courts.tjpa.schemas", "OutputCJSGTJPA"),
    ("tjpb", "cjsg"): ("juscraper.courts.tjpb.schemas", "OutputCJSGTJPB"),
    ("tjpb", "baixar_acordaos"): ("juscraper.courts.tjpb.schemas", "OutputBaixarAcordaosTJPB"),
    ("tjpe", "cjsg"): ("juscraper.courts.tjpe.schemas", "OutputCJSGTJPE"),
    ("tjpi", "cjsg"): ("juscraper.courts.tjpi.schemas", "OutputCJSGTJPI"),
    ("tjpi", "baixar_acordaos"): ("juscraper.courts.tjpi.schemas", "OutputBaixarAcordaosTJPI"),
    ("stm", "cjsg"): ("juscraper.courts.stm.schemas", "OutputCJSGSTM"),
    ("stm", "baixar_inteiros_teores"): ("juscraper.courts.stm.schemas", "OutputBaixarInteirosTeoresSTM"),
    ("stm", "baixar_modais"): ("juscraper.courts.stm.schemas", "OutputBaixarModaisSTM"),
    ("stm", "listar_processos"): ("juscraper.courts.stm.schemas", "OutputListarProcessosSTM"),
    ("stm", "movimentacoes"): ("juscraper.courts.stm.schemas", "OutputMovimentacoesSTM"),
    ("stm", "listar_sessoes"): ("juscraper.courts.stm.schemas", "OutputListarSessoesSTM"),
    ("stm", "pautas"): ("juscraper.courts.stm.schemas", "OutputPautasSTM"),
    ("tjpr", "cjsg"): ("juscraper.courts.tjpr.schemas", "OutputCJSGTJPR"),
    ("tjpr", "baixar_acordaos"): ("juscraper.courts.tjpr.schemas", "OutputBaixarAcordaosTJPR"),
    ("tjrj", "cjsg"): ("juscraper.courts.tjrj.schemas", "OutputCJSGTJRJ"),
    ("tjrj", "baixar_acordaos"): ("juscraper.courts.tjrj.schemas", "OutputBaixarAcordaosTJRJ"),
    ("tjrn", "cjsg"): ("juscraper.courts.tjrn.schemas", "OutputCJSGTJRN"),
    ("tjro", "cjsg"): ("juscraper.courts.tjro.schemas", "OutputCJSGTJRO"),
    ("tjrr", "cjsg"): ("juscraper.courts.tjrr.schemas", "OutputCJSGTJRR"),
    ("tjrs", "cjsg"): ("juscraper.courts.tjrs.schemas", "OutputCJSGTJRS"),
    ("tjsc", "cjsg"): ("juscraper.courts.tjsc.schemas", "OutputCJSGTJSC"),
    ("tjsc", "baixar_acordaos"): ("juscraper.courts.tjsc.schemas", "OutputBaixarAcordaosTJSC"),
    ("tjsc", "listar_diario"): ("juscraper.courts.tjsc.schemas", "OutputListarDiarioTJSC"),
    ("tjto", "cjsg"): ("juscraper.courts.tjto.schemas", "OutputCJSGTJTO"),
    ("tjto", "cjpg"): ("juscraper.courts.tjto.schemas", "OutputCJPGTJTO"),
    ("tjto", "baixar_acordaos"): ("juscraper.courts.tjto.schemas", "OutputBaixarAcordaosTJTO"),
    ("trf1", "cpopg"): ("juscraper.courts.trf1.schemas", "OutputCpopgTRF1"),
    ("trf1", "cposg"): ("juscraper.courts.trf1.schemas", "OutputCposgTRF1"),
    ("trf2", "cjsg"): ("juscraper.courts.trf2.schemas", "OutputCJSGTRF2"),
    ("trf2", "baixar_acordaos"): ("juscraper.courts._eproc.trf_schemas", "OutputBaixarAcordaosEprocTRF"),
    ("trf4", "cjsg"): ("juscraper.courts.trf4.schemas", "OutputCJSGTRF4"),
    ("trf4", "cjpg"): ("juscraper.courts.trf4.schemas", "OutputCJPGTRF4"),
    ("trf4", "baixar_acordaos"): ("juscraper.courts._eproc.trf_schemas", "OutputBaixarAcordaosEprocTRF"),
    ("trf3", "cpopg"): ("juscraper.courts.trf3.schemas", "OutputCpopgTRF3"),
    ("trf3", "cposg"): ("juscraper.courts.trf3.schemas", "OutputCposgTRF3"),
    ("trf3", "cjsg"): ("juscraper.courts.trf3.cjsg_schemas", "OutputCJSGTRF3"),
    ("trf3", "baixar_acordaos"): ("juscraper.courts.trf3.cjsg_schemas", "OutputBaixarAcordaosTRF3"),
    ("trf5", "cpopg"): ("juscraper.courts._trf.schemas", "OutputCpopgTRF"),
    # TJPE 1º grau roda o mesmo PJe ConsultaPública dos TRFs.
    ("tjpe", "cpopg"): ("juscraper.courts._trf.schemas", "OutputCpopgTRF"),
    ("trf6", "cpopg"): ("juscraper.courts.trf6.schemas", "OutputCpopgTRF6"),
    ("stf", "listar_decisoes"): ("juscraper.courts.stf.schemas", "OutputListarDecisoesSTF"),
    ("stf", "listar_facetas"): ("juscraper.courts.stf.schemas", "OutputListarFacetasSTF"),
    ("stf", "listar_pecas"): ("juscraper.courts.stf.schemas", "OutputListarPecasSTF"),
    ("stf", "consultar_processos"): ("juscraper.courts.stf.processos_schemas", "OutputConsultarProcessosSTF"),
    ("stf", "baixar_pecas"): ("juscraper.courts.stf.schemas", "OutputBaixarPecasSTF"),
    ("stf", "baixar_acordaos"): ("juscraper.courts.stf.schemas", "OutputBaixarAcordaosSTF"),
    ("stf", "listar_estatisticas"): ("juscraper.courts.stf.schemas", "OutputListarEstatisticasSTF"),
    ("stf", "listar_informativos"): ("juscraper.courts.stf.schemas", "OutputListarInformativosSTF"),
    ("stf", "listar_noticias"): ("juscraper.courts.stf.schemas", "OutputListarNoticiasSTF"),
    ("stf", "listar_audiencias"): ("juscraper.courts.stf.audiencias_schemas", "OutputListarAudienciasSTF"),
    ("stf", "baixar_documentos_audiencias"): (
        "juscraper.courts.stf.audiencias_schemas", "OutputBaixarDocumentosAudienciasSTF",
    ),
    # Downloads em lote: as colunas da tabela de entrada (herdadas do Output do
    # cjsg/cjpg), mais a do caminho e ``motivo_falha``.
    **dict.fromkeys(
        [(sigla, "baixar_acordaos") for sigla in _COM_BAIXAR_ACORDAOS if sigla != "tjsp"]
        + [(sigla, "baixar_acordaos_por_processo") for sigla in _COM_BAIXAR_ACORDAOS_POR_PROCESSO if sigla != "tjsp"],
        ("juscraper.courts._esaj.schemas", "OutputBaixarAcordaosEsaj"),
    ),
    **dict.fromkeys(
        [("tjsp", "baixar_acordaos"), ("tjsp", "baixar_acordaos_por_processo")],
        ("juscraper.courts.tjsp.schemas", "OutputBaixarAcordaosTJSP"),
    ),
    **dict.fromkeys(
        [(sigla, "baixar_sentencas") for sigla in _COM_BAIXAR_SENTENCAS if sigla != "tjsp"],
        ("juscraper.courts._esaj.schemas", "OutputBaixarSentencasEsaj"),
    ),
    ("tjsp", "baixar_sentencas"): ("juscraper.courts.tjsp.schemas", "OutputBaixarSentencasTJSP"),
    ("tse", "baixar_inteiros_teores"): ("juscraper.courts.tse.schemas", "OutputBaixarInteirosTeoresTSE"),
    ("tse", "cjsg"): ("juscraper.courts.tse.schemas", "OutputCJSGTSE"),
}

EXPECTED_AGGREGATOR_OUTPUT_SCHEMAS: dict[tuple[str, str], tuple[str, str]] = {
    ("datajud", "listar_processos"): (
        "juscraper.aggregators.datajud.schemas",
        "OutputListarProcessosDataJud",
    ),
    ("jusbr", "cpopg"): ("juscraper.aggregators.jusbr.schemas", "OutputCPOPGJusBR"),
    ("jusbr", "download_documents"): (
        "juscraper.aggregators.jusbr.schemas",
        "OutputDownloadDocumentsJusBR",
    ),
    ("cnj", "listar_justica_em_numeros"): (
        "juscraper.aggregators.cnj.schemas",
        "OutputListarJusticaEmNumerosCNJ",
    ),
    ("cnj", "listar_indicadores"): ("juscraper.aggregators.cnj.schemas", "OutputListarIndicadoresCNJ"),
    ("cnj", "listar_atos"): ("juscraper.aggregators.cnj.schemas", "OutputListarAtosCNJ"),
    ("cnj", "detalhar_atos"): ("juscraper.aggregators.cnj.schemas", "OutputDetalharAtosCNJ"),
    ("comunica_cnj", "listar_comunicacoes"): (
        "juscraper.aggregators.comunica_cnj.schemas",
        "OutputListarComunicacoesComunicaCNJ",
    ),
    ("falcao", "listar_decisoes"): ("juscraper.aggregators.falcao.schemas", "OutputListarDecisoesFalcao"),
    ("falcao", "contar_por_tribunal"): ("juscraper.aggregators.falcao.schemas", "OutputContarPorTribunalFalcao"),
    ("pdpj", "cpopg"): ("juscraper.aggregators.pdpj.schemas", "OutputCpopgPdpj"),
    ("pdpj", "existe"): ("juscraper.aggregators.pdpj.schemas", "OutputExistePdpj"),
    ("pdpj", "documentos"): ("juscraper.aggregators.pdpj.schemas", "OutputDocumentosPdpj"),
    ("pdpj", "movimentos"): ("juscraper.aggregators.pdpj.schemas", "OutputMovimentosPdpj"),
    ("pdpj", "partes"): ("juscraper.aggregators.pdpj.schemas", "OutputPartesPdpj"),
    ("pdpj", "pesquisa"): ("juscraper.aggregators.pdpj.schemas", "OutputPesquisaPdpj"),
    ("datajud", "contar_processos"): ("juscraper.aggregators.datajud.schemas", "OutputContarProcessosDataJud"),
    ("pdpj", "download_documents"): ("juscraper.aggregators.pdpj.schemas", "OutputDownloadDocumentsPdpj"),
}

#: Mapas de tribunais e agregadores juntos. As siglas nao se repetem:
#: :func:`raspadores` reprova sigla de tribunal igual a de agregador.
INPUT_SCHEMAS = {**EXPECTED_COURT_SCHEMAS, **EXPECTED_AGGREGATOR_SCHEMAS}
OUTPUT_SCHEMAS = {**EXPECTED_COURT_OUTPUT_SCHEMAS, **EXPECTED_AGGREGATOR_OUTPUT_SCHEMAS}


def _raspadores(pacote: ModuleType) -> dict[str, type]:
    """Sigla -> classe ``*Scraper`` do ``client.py`` de cada subpacote publico."""
    out: dict[str, type] = {}
    for modinfo in pkgutil.iter_modules(pacote.__path__):
        if modinfo.name.startswith("_") or not modinfo.ispkg:
            continue
        mod = importlib.import_module(f"{pacote.__name__}.{modinfo.name}.client")
        classes = [
            obj
            for name, obj in vars(mod).items()
            if inspect.isclass(obj) and name.endswith("Scraper") and obj.__module__ == mod.__name__
        ]
        assert len(classes) == 1, f"{mod.__name__} define {len(classes)} classes *Scraper, e nao uma"
        out[modinfo.name] = classes[0]
    return out


@cache
def raspadores_tribunais() -> dict[str, type]:
    return _raspadores(juscraper.courts)


@cache
def raspadores_agregadores() -> dict[str, type]:
    return _raspadores(juscraper.aggregators)


def raspadores() -> dict[str, type]:
    tribunais, agregadores = raspadores_tribunais(), raspadores_agregadores()
    repetidas = tribunais.keys() & agregadores.keys()
    assert not repetidas, f"Siglas de tribunal e de agregador repetidas: {sorted(repetidas)}"
    return {**tribunais, **agregadores}


def resolve(modulo: str, classe: str) -> type[BaseModel]:
    """Classe pydantic ``modulo:classe``; levanta se o modulo ou a classe faltar."""
    obj = getattr(importlib.import_module(modulo), classe)
    assert inspect.isclass(obj), f"{modulo}:{classe} nao e classe"
    assert issubclass(obj, BaseModel), f"{modulo}:{classe} nao e BaseModel"
    return obj


@cache
def is_stub(metodo: Callable[..., object]) -> bool:
    try:
        source = inspect.getsource(metodo)
    except (OSError, TypeError):
        return False
    return "raise NotImplementedError" in source


@cache
def metodos_publicos(cls: type) -> dict[str, str]:
    """Metodos publicos implementados do raspador -> ``Classe.metodo`` de quem o define.

    Sem os metodos de ``juscraper.core`` e os stubs. Atributo publico chamavel que
    nao e funcao nem classe (metodo com ``functools.cache``, ``partialmethod``...)
    reprova: ficaria fora da cobertura sem aviso.
    """
    metodos = {}
    for nome in dir(cls):
        atributo = getattr(cls, nome)
        if nome.startswith("_") or not callable(atributo) or inspect.isclass(atributo):
            continue
        assert inspect.isfunction(atributo) or inspect.ismethod(atributo), (
            f"{cls.__name__}.{nome} e chamavel mas nao e funcao ({type(atributo).__name__}); "
            "ensinar metodos_publicos a reconhece-lo"
        )
        dono = next(classe for classe in cls.__mro__ if nome in vars(classe))
        if not dono.__module__.startswith("juscraper.core") and not is_stub(atributo):
            metodos[nome] = f"{dono.__qualname__}.{nome}"
    return metodos


@cache
def lote_do_endpoint(raspador: type, endpoint: str) -> DownloadEmLote | None:
    """O :class:`~juscraper.utils.lote.DownloadEmLote` que o metodo usa, se o endpoint e download em lote.

    Le os nomes globais que o codigo do metodo carrega (``co_names``), e nao o
    texto: o nome citado so em docstring ou comentario nao conta.
    """
    metodo = inspect.unwrap(getattr(raspador, endpoint))
    lotes = [
        obj for nome in metodo.__code__.co_names if isinstance(obj := metodo.__globals__.get(nome), DownloadEmLote)
    ]
    assert len(lotes) <= 1, f"{raspador.__name__}.{endpoint} usa {len(lotes)} DownloadEmLote"
    return lotes[0] if lotes else None


def endpoints_publicos(cls: type) -> list[str]:
    """Metodos publicos que pedem schema mapeado.

    Ficam de fora os de :data:`FORA_DO_REGISTRO` e os ``<endpoint>_download`` /
    ``<endpoint>_parse``, que seguem o schema do endpoint.
    """
    metodos = metodos_publicos(cls)
    return sorted(
        nome
        for nome in metodos
        if nome not in FORA_DO_REGISTRO
        and not (nome.endswith(("_download", "_parse")) and nome.rsplit("_", 1)[0] in metodos)
    )


class SchemaMapeado(NamedTuple):
    """Entrada de um mapa ``EXPECTED_*`` com a classe do raspador."""

    sigla: str
    endpoint: str
    raspador: type
    modulo: str
    classe: str

    @property
    def schema(self) -> type[BaseModel]:
        return resolve(self.modulo, self.classe)

    @property
    def id(self) -> str:
        return f"{self.sigla}.{self.endpoint}"


def schemas_mapeados(mapa: dict[tuple[str, str], tuple[str, str]] = INPUT_SCHEMAS) -> list[SchemaMapeado]:
    """Casa cada entrada de ``mapa`` com a classe do raspador da sigla.

    Entrada sem raspador e erro do mapa: reprova a coleta.
    """
    todos = raspadores()
    sem_raspador = sorted({sigla for sigla, _ in mapa} - todos.keys())
    assert not sem_raspador, f"Entradas do mapa sem raspador: {sem_raspador}"
    return [
        SchemaMapeado(sigla, endpoint, todos[sigla], modulo, classe)
        for (sigla, endpoint), (modulo, classe) in mapa.items()
    ]


def modulos(sufixo: str | None = None) -> Iterator[ModuleType]:
    """Modulos de ``juscraper``, em ordem alfabetica por nivel.

    Com ``sufixo``, so os que tem um trecho do nome terminado nele: o proprio
    modulo (``cjsg_schemas.py``) ou um pacote que o contem (``juscraper.schemas.cjsg``).
    """
    for modinfo in pkgutil.walk_packages(juscraper.__path__, "juscraper."):
        if sufixo is None or any(parte.endswith(sufixo) for parte in modinfo.name.split(".")[1:]):
            yield importlib.import_module(modinfo.name)


def modulos_de_schemas() -> Iterator[ModuleType]:
    """Todo modulo de schemas (``schemas.py``, ``cjsg_schemas.py``, pacote ``schemas`` e seus submodulos)."""
    return modulos("schemas")


def modelos_definidos(mods: Iterable[ModuleType]) -> list[type[BaseModel]]:
    """Todo modelo pydantic definido (nao so importado) nos modulos, em ordem estavel."""
    return [
        obj
        for mod in mods
        for obj in vars(mod).values()
        if inspect.isclass(obj) and issubclass(obj, BaseModel) and obj.__module__ == mod.__name__
    ]


def schemas_definidos() -> list[type[BaseModel]]:
    """Todo modelo pydantic definido (nao so importado) num modulo de schemas, em ordem estavel."""
    return modelos_definidos(modulos_de_schemas())


def parametros_explicitos(metodo: Callable[..., object]) -> set[str]:
    """Parametros nomeados da assinatura, sem ``*args``/``**kwargs``."""
    return {
        nome
        for nome, param in inspect.signature(metodo).parameters.items()
        if param.kind not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
    }


def aceita_kwargs(metodo: Callable[..., object]) -> bool:
    return any(
        param.kind is inspect.Parameter.VAR_KEYWORD for param in inspect.signature(metodo).parameters.values()
    )


#: Valores de campos obrigatorios que precisam de formato proprio.
_CNJ = "1000000-00.2024.8.26.0100"
_VALORES_POR_NOME: dict[str, Any] = {
    "pesquisa": "termo",
    "token": "tok",
    "uuid": "abc-123",
    "ementa": "Texto da ementa.",
    "id_processo": "1000",
    **dict.fromkeys(("id_cnj", "processo", "numeroProcesso", "processo_pesquisado", "numero_processo"), _CNJ),
}


def _valor_neutro(anotacao: object) -> Any:
    if get_origin(anotacao) is list:
        return []
    tipos = get_args(anotacao) or (anotacao,)
    neutros = ((pd.DataFrame, pd.DataFrame()), (bool, False), (int, 0), (float, 0.0), (date, date(2024, 1, 1)))
    for tipo, valor in neutros:
        if tipo in tipos and str not in tipos:
            return valor
    return "x"


#: Campos opcionais que o payload minimo informa assim mesmo: a busca sem termo
#: nem filtro e recusada no schema do portal que exige um criterio (cjpg do eSAJ),
#: e o DataJud, que não tem ``pesquisa``, exige ``tribunal`` ou ``numero_processo``
#: para escolher o alias. Com ``pesquisa``, o número fica de fora: o TJMG recusa os dois juntos.
_SEMPRE_INFORMADOS = ("pesquisa", "numero_processo")


def _tipo_do_campo(info: FieldInfo) -> object:
    """A anotação do campo ou, na anotada com ``Any``, o tipo que o validador declara (``TabelaDeEntrada``)."""
    if info.annotation is not Any:
        return info.annotation
    return next((m.json_schema_input_type for m in info.metadata if hasattr(m, "json_schema_input_type")), Any)


def payload_minimo(schema: type[BaseModel]) -> dict[str, Any]:
    """Valores neutros para os campos obrigatorios de ``schema`` (Input ou Output), e o termo da busca."""
    informado = next((nome for nome in _SEMPRE_INFORMADOS if nome in schema.model_fields), None)
    return {
        nome: _VALORES_POR_NOME[nome] if nome in _VALORES_POR_NOME else _valor_neutro(_tipo_do_campo(info))
        for nome, info in schema.model_fields.items()
        if info.is_required() or nome == informado
    }
