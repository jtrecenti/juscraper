"""Gates de contrato público da retomada: todo endpoint com >1 requisição aceita ``retomada=``.

A exceção (uma requisição só, login) fica em ``SEM_RETOMADA``, com o motivo. A pasta ausente ou vazia começa a coleta;
a mesma busca continua sem pedir o que já está gravado; outra busca, banco corrompido ou pasta de outro tribunal ou
método levanta ``PastaRecusadaError`` antes de requisitar, sem apagar nada.

Mantém só as guardas de contrato externo (sem policiar detalhes internos):
- todo método com mais de uma requisição aceita ``retomada=`` (salvo ``SEM_RETOMADA``);
- todo laço comum chamado num raspador recebe ``retomada=`` / ``inp=`` (salvo ``EXCECOES``);
- todo ``*_parse`` lê um par ``(tribunal, metodo)`` gravado por ``baixar_com_retomada`` e recusa pasta de outra coleta.
"""
from __future__ import annotations

import ast
import inspect
import shutil
from collections.abc import Mapping
from pathlib import Path

import pytest

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts._cjsg import CjsgDownloadScraper
from juscraper.utils.pagination.pasta import BANCO
from juscraper.utils.pagination.retomada import Retomada
from tests._ast_do_pacote import (
    achados_nos_raspadores,
    argumento_nomeado,
    arvores_do_pacote,
    nome_chamado,
    nos_da_arvore,
)
from tests.schemas._registro import INPUT_SCHEMAS, metodos_publicos, raspadores, resolve

LACOS: dict[str, str] = {
    "baixar_paginas_pedidas": "retomada",
    "baixar_com_teto": "retomada",
    "baixar_dividindo_por_data": "retomada",
    "consultar_em_lote": "retomada",
    "baixar_em_lote": "inp",
    "coletar_linhas_por_item": "inp",
}

_UMA_REQUISICAO = "uma requisição só: não há coleta a retomar"
_LOGIN = "login, não coleta"
_BASE_EM_CACHE = "a página e um arquivo, que fica no cache_path e não é baixado de novo"
_CONTAGEM = "contagem: um número por alias, sem tabela a guardar; repetir custa uma requisição por alias"

EXCECOES: dict[str, tuple[int, str]] = {
    "aggregators/datajud/client.py": (1, _CONTAGEM),
    "courts/_esaj/falhas_processo.py": (1, "o download do eSAJ sem retomada=; com ela, a mesma função usa o motor"),
}

SEM_RETOMADA: dict[tuple[str, str], str] = {
    ("stf", "contar_decisoes"): _UMA_REQUISICAO,
    ("stf", "listar_facetas"): _UMA_REQUISICAO,
    ("falcao", "contar_por_tribunal"): _UMA_REQUISICAO,
    ("stf", "listar_estatisticas"): _UMA_REQUISICAO,
    ("stf", "listar_informativos"): _UMA_REQUISICAO,
    ("stf", "listar_audiencias"): "a lista inteira são três requisições (27/12/2026): repetir custa pouco",
    ("tjto", "cjsg_ementa"): _UMA_REQUISICAO,
    ("pdpj", "contar"): _UMA_REQUISICAO,
    ("datajud", "contar_processos"): _CONTAGEM,
    ("cnj", "listar_justica_em_numeros"): _BASE_EM_CACHE,
    ("cnj", "listar_indicadores"): _BASE_EM_CACHE,
    ("jusbr", "auth"): _LOGIN,
    ("jusbr", "auth_govbr"): _LOGIN,
    ("pdpj", "auth"): _LOGIN,
    ("pdpj", "auth_govbr"): _LOGIN,
}


def _sem_retomada(arvore: ast.AST) -> list[int]:
    return sorted(
        no.lineno
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.Call)
        and (laco := nome_chamado(no)) in LACOS
        and argumento_nomeado(no, LACOS[laco]) is None
    )


def test_todo_laco_comum_recebe_retomada():
    chamadas = {caminho: len(linhas) for caminho, linhas in achados_nos_raspadores(_sem_retomada).items()}
    esperadas = {caminho: n for caminho, (n, _) in EXCECOES.items()}
    assert chamadas == esperadas, (
        "Laço comum sem retomada=: passe retomada= ou inp= ao laço comum no raspador "
        f"ou registre o motivo em EXCECOES. Chamadas sem retomada=: {chamadas}; em EXCECOES: {esperadas}"
    )


def test_o_gate_ve_a_chamada_sem_retomada():
    codigo = "baixar_paginas_pedidas(p, b, c)\nbaixar_com_teto(b, p, i, f, OpcoesDaColeta(retomada=r))"
    assert _sem_retomada(ast.parse(codigo)) == [1]
    assert _sem_retomada(ast.parse("baixar_em_lote(t, b, lote, m)\ncoletar_linhas_por_item(i, c, t, inp=inp)")) == [1]


def test_todo_endpoint_que_faz_mais_de_uma_requisicao_aceita_retomada():
    sem = sorted(
        f"{sigla}.{endpoint}"
        for (sigla, endpoint), (modulo, classe) in INPUT_SCHEMAS.items()
        if "retomada" not in resolve(modulo, classe).model_fields and (sigla, endpoint) not in SEM_RETOMADA
    )
    assert not sem, (
        "Endpoint sem retomada=: herde RetomadaMixin no schema e ligue o download por baixar_com_retomada "
        f"(e o *_parse(pasta) devolve tabela_da_retomada), ou registre o motivo em SEM_RETOMADA. {sem}"
    )
    ligados = sorted(
        f"{sigla}.{endpoint}"
        for (sigla, endpoint) in SEM_RETOMADA
        if (sigla, endpoint) in INPUT_SCHEMAS and "retomada" in resolve(*INPUT_SCHEMAS[(sigla, endpoint)]).model_fields
    )
    assert not ligados, f"Endpoint com retomada= ainda em SEM_RETOMADA: tire-o de lá. {ligados}"
    fora = sorted(f"{s}.{e}" for s, e in SEM_RETOMADA if (s, e) not in INPUT_SCHEMAS)
    assert not fora, f"SEM_RETOMADA com endpoint fora do registro de schemas: {fora}"


_LEITURAS = frozenset({"tabela_da_retomada", "tabelas_da_retomada", "ler_pasta_do_esaj"})
_Gravado = tuple[str | None, str | None]


def _pares_de_retomada(arvores: Mapping[str, ast.AST]) -> tuple[set[_Gravado], set[tuple[str, str]]]:
    gravados: set[_Gravado] = set()
    lidos: set[tuple[str, str]] = set()
    for arvore in arvores.values():
        for no in nos_da_arvore(arvore):
            if not isinstance(no, ast.Call) or (nome := nome_chamado(no)) not in {*_LEITURAS, "baixar_com_retomada"}:
                continue
            tribunal, metodo = (
                valor.value
                if isinstance(valor := argumento_nomeado(no, arg), ast.Constant) and isinstance(valor.value, str)
                else None
                for arg in ("tribunal", "metodo")
            )
            if nome == "baixar_com_retomada":
                gravados.add((tribunal, metodo))
            elif tribunal is not None and metodo is not None:
                lidos.add((tribunal, metodo))
    return gravados, lidos


def _nao_gravados(gravados: set[_Gravado], lidos: set[tuple[str, str]]) -> list[tuple[str, str]]:
    def gravado(par: tuple[str, str]) -> bool:
        return any(
            g != (None, None) and all(lado in (None, valor) for lado, valor in zip(g, par, strict=True))
            for g in gravados
        )

    return sorted(par for par in lidos if not gravado(par))


def test_o_parse_le_um_par_gravado():
    gravados, lidos = _pares_de_retomada(arvores_do_pacote())
    assert lidos
    assert not (fora := _nao_gravados(gravados, lidos)), (
        f"*_parse lê a pasta com (tribunal, metodo) que nenhum download grava, e recusaria a própria pasta: {fora}"
    )


@pytest.mark.parametrize("sigla", [
    sigla for sigla, classe in raspadores().items() if issubclass(classe, CjsgDownloadScraper)
])
def test_cjsg_le_a_propria_pasta(sigla, tmp_path, monkeypatch):
    """O par do CJSG compartilhado depende da instância, fora do alcance da leitura de literais."""
    scraper = jus.scraper(sigla)
    monkeypatch.setattr(scraper, "_baixar_cjsg", lambda _inp, _retomada: [])
    pasta = scraper.cjsg_download("dano moral", 1, retomada=tmp_path)
    assert pasta == str(tmp_path)
    assert scraper.cjsg_parse(pasta).empty


def _parses_de_pasta() -> list[tuple[str, str]]:
    com_retomada = {
        chave for chave, (modulo, classe) in INPUT_SCHEMAS.items() if "retomada" in resolve(modulo, classe).model_fields
    }
    return sorted(
        (sigla, nome)
        for sigla, classe in raspadores().items()
        for nome in metodos_publicos(classe)
        if nome.endswith("_parse")
        and {(sigla, nome.removesuffix("_parse")), (sigla, f"{nome.removesuffix('_parse')}_download")} & com_retomada
    )


@pytest.fixture(scope="module")
def pasta_de_outra_coleta(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("outra_coleta")
    Retomada(pasta, {"tribunal": "OUTRO", "metodo": "outro", "busca": {}}).fechar()
    return pasta


@pytest.mark.parametrize(("sigla", "metodo"), _parses_de_pasta())
def test_parse_recusa_a_pasta_de_outra_coleta(sigla, metodo, pasta_de_outra_coleta, tmp_path):
    pasta = tmp_path / "outra"
    shutil.copytree(pasta_de_outra_coleta, pasta)  # cada caso com a sua cópia: o parse errado não muda os outros
    antes = sorted(p.name for p in Path(pasta).iterdir())
    assert BANCO in antes

    parse = getattr(jus.scraper(sigla, sleep_time=0), metodo)
    obrigatorios = [
        p for p in list(inspect.signature(parse).parameters.values())[1:]
        if p.default is inspect.Parameter.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
    ]
    assert not obrigatorios, f"{sigla}.{metodo}: o gate só chama o parse com a pasta ({obrigatorios})"

    with pytest.raises(PastaRecusadaError, match=r"OUTRO\.outro"):
        parse(str(pasta))
    assert sorted(p.name for p in Path(pasta).iterdir()) == antes, "o parse não grava nem apaga na pasta"
