"""Gate da retomada: todo método público que faz mais de uma requisição aceita ``retomada=``.

Regra (CONTRIBUTING > **Retomada (``retomada=``)**): uma regra para todos os
métodos que fazem mais de uma requisição, e um motor só
(``utils/pagination/retomada.py``). Cada regra tem o seu teste, e a
mensagem do ``assert`` diz o que fazer; as exceções ficam com o motivo em
``SEM_RETOMADA`` (endpoints), ``EXCECOES`` (chamadas do laço) e
``PASTA_PROPRIA`` (arquivos com pasta própria).

O método cujo download passa por um dos ``LACOS`` aceita ``retomada=`` e a
repassa ao laço: a pasta (``retomada=``) ou a entrada validada (``inp=``),
conforme o laço. Sem o repasse, o parâmetro entra no schema e não tem
efeito: a coleta longa recomeça do zero sem aviso. O gate reprova a chamada
sem esse argumento; as exceções ficam em ``EXCECOES``, com o número de
chamadas e o motivo.

A pasta se abre por ``baixar_com_retomada``, que devolve as páginas ou a
pasta: ``abrir_retomada`` e ``Retomada(...)`` à mão num raspador reprovam
(``test_a_pasta_se_abre_pelo_helper``), para o bloco de abrir, baixar e
devolver a pasta não voltar a se repetir em cada ``*_download``.

O parcial do ``ColetaParcialError`` se ajusta por ``ajustar_resultado``:
``erro.resultado = f(erro.resultado)`` leria a pasta da retomada antes do
acesso (``test_parcial_se_ajusta_sem_ler``).

O ``*_parse(pasta)`` lê só a pasta da coleta que o ``*_download`` dele grava:
a de outro tribunal ou método levanta ``PastaRecusadaError``, sem apagar
nada (``test_parse_recusa_a_pasta_de_outra_coleta``). A conferência mora na
leitura comum (``tabela_da_retomada`` e ``tabelas_da_retomada``), que exige
o tribunal e o método; o gate pega o ``*_parse`` que lê a pasta por outro
caminho. O par lido tem de ser um par gravado (``test_o_parse_le_um_par_gravado``):
o erro de digitação faria o ``*_parse`` recusar a pasta do próprio download.
Esse confronto vê só o literal, e o componente variável da gravação (o
``metodo`` do TJSP) aceita qualquer valor: o par trocado por outro que
existe passa, e o contrato de retomada de cada método o pega.

Fragilidade: o gate vê só o argumento escrito na chamada pelo nome; o
``retomada=None`` literal passa. O do parcial vê só a atribuição simples
(``x.resultado = ...``): ``setattr`` e a atribuição anotada passam. O contrato de retomada de cada tipo de
portal (``tests/<sigla>/test_cjsg_retomada_contract.py``) confere o efeito.
"""
from __future__ import annotations

import ast
import inspect
import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.utils.pagination.retomada import FORMATO, MANIFESTO
from tests._ast_do_pacote import argumento_nomeado, arvores_do_pacote, importa_modulo, nome_chamado
from tests.schemas._registro import INPUT_SCHEMAS, metodos_publicos, raspadores, resolve

PASTAS = ("courts", "aggregators")
#: laço comum -> argumento que leva a retomada: a pasta (``retomada=``) ou a entrada validada (``inp=``),
#: de onde o laço tira a pasta.
LACOS: dict[str, str] = {
    "baixar_paginas_pedidas": "retomada",
    "baixar_com_teto": "retomada",
    "baixar_dividindo_por_data": "retomada",
    "consultar_em_lote": "retomada",
    "baixar_em_lote": "inp",
    "coletar_linhas_por_item": "inp",
}
ABERTURA_A_MAO = ("abrir_retomada", "Retomada")

_UMA_REQUISICAO = "uma requisição só: não há coleta a retomar"
_LOGIN = "login, não coleta"
_CONTAGEM = "contagem: um número por alias, sem tabela a guardar; repetir custa uma requisição por alias"

# caminho -> (chamadas sem ``retomada=``, motivo)
EXCECOES: dict[str, tuple[int, str]] = {
    # ``contar_processos`` usa o laço de itens comum só pelo encerramento e pela pausa.
    "aggregators/datajud/client.py": (1, _CONTAGEM),
    # ``baixar_processos`` do eSAJ sem ``retomada=``: o caminho com a pasta é o do motor, logo acima na mesma função.
    "courts/_esaj/falhas_processo.py": (1, "o download do eSAJ sem retomada=; com ela, a mesma função usa o motor"),
}

#: Endpoints do registro de schemas sem ``retomada``, com o motivo. Os pendentes citam o PR da série que os liga.
SEM_RETOMADA: dict[tuple[str, str], str] = {
    ("stf", "contar_decisoes"): _UMA_REQUISICAO,
    ("tjto", "cjsg_ementa"): _UMA_REQUISICAO,
    ("pdpj", "contar"): _UMA_REQUISICAO,
    ("datajud", "contar_processos"): _CONTAGEM,
    ("jusbr", "auth"): _LOGIN,
    ("jusbr", "auth_firefox"): _LOGIN,
    ("jusbr", "auth_govbr"): _LOGIN,
    ("pdpj", "auth"): _LOGIN,
    ("pdpj", "auth_govbr"): _LOGIN,
}

#: Arquivos com pasta de retomada própria, até a migração para o motor comum. As pastas antigas do STF
#: (``courts/stf/_checkpoint.py``) e do Falcão (``aggregators/falcao/_checkpoint.py``), lidas e retomadas até a
#: 0.8.0, usam a trava e o nome do manifesto do motor.
PASTA_PROPRIA: dict[str, str] = {}


def _sem_retomada(arvore: ast.AST) -> list[int]:
    return sorted(
        no.lineno
        for no in ast.walk(arvore)
        if isinstance(no, ast.Call)
        and (laco := nome_chamado(no)) in LACOS
        and argumento_nomeado(no, LACOS[laco]) is None
    )


def _achados(regra: Callable[[ast.AST], list[int]], pastas: tuple[str, ...] = PASTAS) -> dict[str, list[int]]:
    """``{caminho: linhas}`` dos arquivos de ``pastas`` em que ``regra`` acha algo."""
    return {
        caminho: linhas
        for caminho, arvore in arvores_do_pacote().items()
        if caminho.split("/", 1)[0] in pastas and (linhas := regra(arvore))
    }


def test_todo_laco_comum_recebe_retomada():
    chamadas = {caminho: len(linhas) for caminho, linhas in _achados(_sem_retomada).items()}
    esperadas = {caminho: n for caminho, (n, _) in EXCECOES.items()}
    assert chamadas == esperadas, (
        "Laço comum sem retomada=: ligue a retomada no raspador (CONTRIBUTING > Retomada) "
        f"ou registre o motivo em EXCECOES. Chamadas sem retomada=: {chamadas}; em EXCECOES: {esperadas}"
    )


def test_o_gate_ve_a_chamada_sem_retomada():
    assert _sem_retomada(ast.parse("baixar_paginas_pedidas(p, b, c)\nbaixar_com_teto(b, p, retomada=r)")) == [1]
    assert _sem_retomada(ast.parse("baixar_em_lote(t, b, lote, m)\ncoletar_linhas_por_item(i, c, t, inp=inp)")) == [1]


def _abre_a_pasta_a_mao(arvore: ast.AST) -> list[int]:
    chamadas = (no for no in ast.walk(arvore) if isinstance(no, ast.Call))
    return sorted(no.lineno for no in chamadas if nome_chamado(no) in ABERTURA_A_MAO)


def test_a_pasta_se_abre_pelo_helper():
    achados = _achados(_abre_a_pasta_a_mao)
    assert not achados, (
        "Raspador abre a pasta de retomada à mão: use baixar_com_retomada(inp, tribunal=..., metodo=..., "
        f"baixar=lambda retomada: ...), que devolve as páginas ou a pasta (CONTRIBUTING > Retomada). {achados}"
    )


def test_o_gate_ve_a_abertura_a_mao():
    codigo = "with abrir_retomada(inp, tribunal='X', metodo='cjsg') as r:\n    pass\nbaixar_com_retomada(inp)"
    assert _abre_a_pasta_a_mao(ast.parse(codigo)) == [1]


def _resultado_lido_para_atribuir(arvore: ast.AST) -> list[int]:
    """Linhas de ``x.resultado = ...`` cujo valor lê algum ``.resultado``."""
    return sorted(
        no.lineno
        for no in ast.walk(arvore)
        if isinstance(no, ast.Assign)
        and any(isinstance(alvo, ast.Attribute) and alvo.attr == "resultado" for alvo in no.targets)
        and any(isinstance(lido, ast.Attribute) and lido.attr == "resultado" for lido in ast.walk(no.value))
    )


def test_parcial_se_ajusta_sem_ler():
    achados = _achados(_resultado_lido_para_atribuir, ("core", "courts", "aggregators", "utils"))
    achados.pop("core/exceptions.py", None)  # o próprio ajustar_resultado, com o valor já lido
    assert not achados, (
        "Ajuste do parcial que lê .resultado antes do acesso: use erro.ajustar_resultado(f), que espera a "
        f"leitura da pasta de retomada (CONTRIBUTING > Retomada > Coleta parcial). {achados}"
    )


def test_o_gate_ve_o_ajuste_que_le():
    codigo = "e.resultado = f(e.resultado)\ne.resultado = pd.concat(frames)\ne.ajustar_resultado(f)"
    assert _resultado_lido_para_atribuir(ast.parse(codigo)) == [1]


def test_todo_endpoint_que_faz_mais_de_uma_requisicao_aceita_retomada():
    sem = sorted(
        f"{sigla}.{endpoint}"
        for (sigla, endpoint), (modulo, classe) in INPUT_SCHEMAS.items()
        if "retomada" not in resolve(modulo, classe).model_fields and (sigla, endpoint) not in SEM_RETOMADA
    )
    assert not sem, (
        "Endpoint sem retomada=: herde RetomadaMixin no schema e ligue o download por baixar_com_retomada "
        f"(CONTRIBUTING > Retomada), ou registre o motivo em SEM_RETOMADA. {sem}"
    )
    ligados = sorted(
        f"{sigla}.{endpoint}"
        for (sigla, endpoint) in SEM_RETOMADA
        if (sigla, endpoint) in INPUT_SCHEMAS and "retomada" in resolve(*INPUT_SCHEMAS[(sigla, endpoint)]).model_fields
    )
    assert not ligados, f"Endpoint com retomada= ainda em SEM_RETOMADA: tire-o de lá. {ligados}"
    fora = sorted(f"{s}.{e}" for s, e in SEM_RETOMADA if (s, e) not in INPUT_SCHEMAS)
    assert not fora, f"SEM_RETOMADA com endpoint fora do registro de schemas: {fora}"


def _docstrings(arvore: ast.AST) -> set[int]:
    com_docstring = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    corpos = (no.body for no in ast.walk(arvore) if isinstance(no, com_docstring))
    return {
        id(corpo[0].value)
        for corpo in corpos
        if corpo and isinstance(corpo[0], ast.Expr) and isinstance(corpo[0].value, ast.Constant)
    }


def _pasta_a_mao(arvore: ast.AST) -> list[int]:
    """A trava (``fcntl``, ``msvcrt``) e o nome do manifesto fora de docstring: o que só o motor usa."""
    docstrings = _docstrings(arvore)
    return sorted(
        no.lineno
        for no in ast.walk(arvore)
        if importa_modulo(no, "fcntl")
        or importa_modulo(no, "msvcrt")
        or (isinstance(no, ast.Constant) and no.value == "manifest.json" and id(no) not in docstrings)
    )


def test_nenhum_raspador_tem_pasta_propria():
    """Trava e manifesto só no motor (``utils/pagination/retomada.py``): raspador com pasta própria reprova."""
    achados = sorted(_achados(_pasta_a_mao))
    assert achados == sorted(PASTA_PROPRIA), (
        "Pasta de retomada fora do motor comum: use baixar_com_retomada (CONTRIBUTING > Retomada); "
        f"a migração de uma pasta antiga tira o arquivo de PASTA_PROPRIA. Achados: {achados}"
    )


def test_o_gate_ve_a_pasta_propria():
    codigo = 'import fcntl\nfrom msvcrt import locking\nM = "manifest.json"\ndef f():\n    """Lê o manifest.json."""\n'
    assert _pasta_a_mao(ast.parse(codigo)) == [1, 2, 3]
    assert _pasta_a_mao(ast.parse('"""manifest.json"""\nfcntlx = 1')) == []


_LEITURAS = frozenset({"tabela_da_retomada", "tabelas_da_retomada", "ler_pasta_do_esaj"})
_Gravado = tuple[str | None, str | None]


def _pares_de_retomada(arvores: Mapping[str, ast.AST]) -> tuple[set[_Gravado], set[tuple[str, str]]]:
    """Os pares ``(tribunal, metodo)`` gravados (``None`` no que não é literal) e os lidos, só os literais."""
    gravados: set[_Gravado] = set()
    lidos: set[tuple[str, str]] = set()
    for arvore in arvores.values():
        for no in ast.walk(arvore):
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
    assert len(lidos) > 30
    assert not (fora := _nao_gravados(gravados, lidos)), (
        f"*_parse lê a pasta com (tribunal, metodo) que nenhum download grava, e recusaria a própria pasta: {fora}"
    )


def test_o_gate_ve_o_par_nao_gravado():
    codigo = (
        'baixar_com_retomada(i, tribunal="A", metodo="x")\nbaixar_com_retomada(i, tribunal="B", metodo=m)\n'
        'tabela_da_retomada(p, l, tribunal="A", metodo="x")\ntabela_da_retomada(p, l, tribunal="B", metodo="y")\n'
        'ler_pasta_do_esaj(p, l, s, tribunal="A", metodo="z")\ntabelas_da_retomada(p, v, tribunal=t, metodo="w")'
    )
    assert _nao_gravados(*_pares_de_retomada({"m.py": ast.parse(codigo)})) == [("A", "z")]


def _parses_de_pasta() -> list[tuple[str, str]]:
    """``(sigla, metodo)`` de cada ``*_parse`` público cujo endpoint (ou o ``*_download`` dele) aceita ``retomada``."""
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


def test_o_gate_ve_os_parses_de_pasta():
    parses = _parses_de_pasta()
    assert {("tjsp", "cpopg_parse"), ("tjsp", "cposg_parse"), ("tjsp", "cjsg_parse"), ("stm", "cjsg_parse")} <= set(
        parses
    )
    assert len(parses) > 30


@pytest.mark.parametrize(("sigla", "metodo"), _parses_de_pasta())
def test_parse_recusa_a_pasta_de_outra_coleta(sigla, metodo, tmp_path):
    pasta = tmp_path / "outra"
    pasta.mkdir()
    manifesto = {
        "formato": FORMATO, "identidade": {"tribunal": "OUTRO", "metodo": "outro", "busca": {}},
        "unidade": "pagina", "ordem": {}, "totais": {},
    }
    (pasta / MANIFESTO).write_text(json.dumps(manifesto), encoding="utf-8")
    parse = getattr(jus.scraper(sigla, sleep_time=0), metodo)
    obrigatorios = [
        p for p in list(inspect.signature(parse).parameters.values())[1:]
        if p.default is inspect.Parameter.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
    ]
    assert not obrigatorios, f"{sigla}.{metodo}: o gate só chama o parse com a pasta ({obrigatorios})"

    with pytest.raises(PastaRecusadaError, match=r"OUTRO\.outro"):
        parse(str(pasta))
    assert sorted(p.name for p in Path(pasta).iterdir()) == [MANIFESTO], "o parse não grava nem apaga na pasta"


#: Arquivos em que o total que muda só avisa (``Retomada.mudanca_de_total`` e o aviso por conta própria), com o
#: motivo. No resto, a parte com outro total recomeça (``Retomada.observar``, ``trocar_total``; CONTRIBUTING >
#: Retomada > **Total que muda**).
SO_AVISA: dict[str, str] = {
    "utils/pagination/cursor.py": (
        "busca por cursor (DataJud, PDPJ): o cursor gravado é uma posição na ordem do índice, e não um número de "
        "página, e a busca, sem divisão, recomeçaria inteira (o alias do DataJud vai a milhões de processos)"
    ),
    "utils/pagination/laco.py": (
        "parte completa lida pela pagina_1: fica como a sessão que a concluiu, como a janela completa da divisão"
    ),
}


def _total_que_so_avisa(arvore: ast.AST) -> list[int]:
    """Linhas de ``mudanca_de_total(...)``: o total que mudou lido sem recomeçar a parte."""
    return sorted(
        no.lineno for no in ast.walk(arvore) if isinstance(no, ast.Call) and nome_chamado(no) == "mudanca_de_total"
    )


def test_o_total_que_muda_recomeca_a_parte():
    """Com outro total, a parte recomeça; só os arquivos de SO_AVISA leem a mudança sem recomeçar."""
    achados = sorted(_achados(_total_que_so_avisa, ("courts", "aggregators", "utils", "core")))
    assert achados == sorted([*SO_AVISA, "utils/pagination/retomada.py"]), (
        "mudanca_de_total fora do motor deixa as páginas gravadas com outro total, e a página vazia ou repetida "
        "além do total novo prende a retomada: use Retomada.observar (que recomeça), ou registre o motivo em "
        f"SO_AVISA (CONTRIBUTING > Retomada > Total que muda). Achados: {achados}"
    )


def test_o_gate_ve_o_total_que_so_avisa():
    codigo = "r.mudanca_de_total(1, 2)\nr.observar(1, 2)\nc.mudanca_de_total(3, 4)"
    assert _total_que_so_avisa(ast.parse(codigo)) == [1, 3]
