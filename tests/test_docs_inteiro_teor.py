"""Confere com o código a tabela "Onde está o texto inteiro das decisões" de ``docs/tribunais.md``.

A tabela é escrita à mão, porque o que cada portal manda não se lê no código. O teste
cobre o que se lê: todo raspador com busca de jurisprudência tem linha, todo nome entre
crases existe (coluna do ``Output``, filtro do ``Input`` ou método), e o que o raspador
oferece para chegar ao texto inteiro é citado. Assim, o PR que cria um ``baixar_acordaos``
ou uma coluna ``inteiro_teor`` tem de atualizar a linha do tribunal.
"""
from __future__ import annotations

import re
from pathlib import Path

from juscraper.core.failures import MOTIVOS_FALHA
from tests.schemas._registro import (
    INPUT_SCHEMAS,
    OUTPUT_SCHEMAS,
    endpoints_publicos,
    lote_do_endpoint,
    raspadores,
    schemas_mapeados,
)

PAGINA = Path(__file__).resolve().parents[1] / "docs" / "tribunais.md"
TITULO = "## Onde está o texto inteiro das decisões\n"
BUSCAS = {"cjsg", "cjpg", "listar_decisoes"}
#: Downloads em lote de peças do processo ou de audiências públicas, e não do texto das decisões.
FORA_DO_TEXTO = {"stf": {"baixar_pecas", "baixar_documentos_audiencias"}}
#: Colunas que a API entrega com o nome dela e que o ``Output`` não declara.
REPASSADAS = {"tjdft": {"decisao"}}
_SIGLA = re.compile(r"\b(?:STF|STM|TSE|TJ[A-Z]+|TRF\d|Falcão)")
_NOME = re.compile(r"`([a-z_]+)(?:=[^`]*)?`")


def _citados() -> dict[str, set[str]]:
    """Os nomes entre crases das linhas de cada raspador da tabela."""
    secao = PAGINA.read_text(encoding="utf-8").split(TITULO)[1].split("\n## ")[0]
    citados: dict[str, set[str]] = {}
    for linha in re.findall(r"^\| .+ \|$", secao, re.MULTILINE)[2:]:
        for sigla in _SIGLA.findall(linha.split(" | ")[0]):
            citados.setdefault(sigla.lower().replace("ã", "a"), set()).update(_NOME.findall(linha))
    return citados


def _campos(sigla: str, registro: dict[tuple[str, str], tuple[str, str]]) -> set[str]:
    """Os campos de todos os schemas do raspador em ``registro``."""
    return {campo for par in schemas_mapeados(registro) if par.sigla == sigla for campo in par.schema.model_fields}


def _com_busca() -> dict[str, type]:
    """Os raspadores com busca de jurisprudência."""
    return {sigla: classe for sigla, classe in raspadores().items() if BUSCAS & set(endpoints_publicos(classe))}


def _lotes(sigla: str, classe: type) -> set[str]:
    """Os downloads em lote do texto; o ``baixar_acordaos_por_processo`` só conta sem o ``baixar_acordaos``."""
    lotes = {metodo for metodo in endpoints_publicos(classe) if lote_do_endpoint(classe, metodo)}
    lotes -= FORA_DO_TEXTO.get(sigla, set())
    return lotes - {"baixar_acordaos_por_processo"} if "baixar_acordaos" in lotes else lotes


def _existentes(sigla: str, classe: type) -> set[str]:
    """Colunas, filtros, métodos e motivos de falha que a linha do raspador pode citar."""
    metodos = set(endpoints_publicos(classe))
    campos = _campos(sigla, OUTPUT_SCHEMAS) | _campos(sigla, INPUT_SCHEMAS) | REPASSADAS.get(sigla, set())
    return campos | metodos | set(MOTIVOS_FALHA)


def test_todo_raspador_com_busca_tem_linha():
    assert set(_citados()) == set(_com_busca())


def test_nomes_da_tabela_existem():
    classes = raspadores()
    inexistentes = {
        sigla: sobra
        for sigla, nomes in _citados().items()
        if (sobra := nomes - _existentes(sigla, classes[sigla]))
    }
    assert not inexistentes


def test_tabela_cita_o_que_leva_ao_texto_inteiro():
    citados = _citados()
    faltam = {}
    for sigla, classe in _com_busca().items():
        rotas = _lotes(sigla, classe) | (_campos(sigla, OUTPUT_SCHEMAS) & {"inteiro_teor"})
        if sobra := rotas - citados.get(sigla, set()):
            faltam[sigla] = sobra
    assert not faltam, f"docs/tribunais.md, {TITULO.strip()!r}: atualize as linhas de {faltam}"
