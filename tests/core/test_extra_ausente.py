"""Extra opcional ausente: ``ExtraAusenteError`` e os gates que mantêm o aviso num lugar só.

Antes, cada import de extra opcional (Playwright no WAF e no login gov.br,
``curl_cffi`` no TRF3, ``txtcaptcha``) escrevia a própria mensagem num
``ImportError`` sem tipo próprio, e os lotes deixavam propagar qualquer
``ImportError``. Regra em ``CONTRIBUTING.md`` > **Falhas HTTP, falhas por
linha e coleta parcial** > **Extra opcional ausente**.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import TypeGuard

from juscraper.core.exceptions import ExtraAusenteError
from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_com_escopo

RAIZ_TESTES = Path(__file__).resolve().parents[1]
ERROS_DE_IMPORT = frozenset({"ImportError", "ModuleNotFoundError"})

#: O ``auth_firefox`` do JusBR fica fora dos gates até o PR #386, que o reescreve.
PENDENTE_DO_386 = ("aggregators/jusbr/client.py", "auth_firefox")
TESTE_PENDENTE_DO_386 = "jusbr/test_auth_contract.py"


def test_mensagem_com_tribunal():
    erro = ExtraAusenteError("curl_cffi", "tls", uso="a consulta processual", tribunal="TRF3", complemento="Fim.")

    assert str(erro) == (
        "TRF3: a consulta processual precisa do pacote opcional `curl_cffi`. "
        "Instale o extra que o traz: `pip install 'juscraper[tls]'`. Fim."
    )
    assert isinstance(erro, ImportError)
    assert (erro.name, erro.pacote, erro.extra, erro.tribunal) == ("curl_cffi", "curl_cffi", "tls", "TRF3")


def test_mensagem_sem_tribunal_comeca_pelo_uso():
    erro = ExtraAusenteError("playwright", "govbr", uso="o login pelo gov.br")

    assert str(erro) == (
        "O login pelo gov.br precisa do pacote opcional `playwright`. "
        "Instale o extra que o traz: `pip install 'juscraper[govbr]'`."
    )
    assert erro.tribunal is None


def _nome_do_erro(no: ast.expr | None) -> str | None:
    alvo = no.func if isinstance(no, ast.Call) else no
    if isinstance(alvo, ast.Attribute):  # ``builtins.ImportError``
        return alvo.attr
    return alvo.id if isinstance(alvo, ast.Name) else None


def _importa(corpo: list[ast.stmt]) -> bool:
    return any(
        isinstance(no, (ast.Import, ast.ImportFrom)) or nome_chamado(no) == "import_module"
        for comando in corpo
        for no in ast.walk(comando)
    )


def _captura_erro_de_import(tratador: ast.ExceptHandler) -> bool:
    tipos = tratador.type.elts if isinstance(tratador.type, ast.Tuple) else [tratador.type]
    return any(_nome_do_erro(tipo) in ERROS_DE_IMPORT for tipo in tipos)


def _erros_de_import_a_mao(no: ast.AST) -> list[str]:
    """``raise ImportError`` escrito à mão, ou ``except ImportError`` cujo ``try`` não importa nada."""
    if isinstance(no, ast.Raise) and _nome_do_erro(no.exc) in ERROS_DE_IMPORT:
        return [f"{no.lineno}: raise {_nome_do_erro(no.exc)}"]
    if isinstance(no, (ast.Try, ast.TryStar)) and not _importa(no.body):
        return [f"{t.lineno}: except ImportError sem import no try" for t in no.handlers if _captura_erro_de_import(t)]
    return []


def test_extra_ausente_so_por_extra_ausente_error():
    """``raise ImportError(...)`` à mão não passa: o extra ausente sai ``ExtraAusenteError``.

    E ``except ImportError`` só envolve um import: quem deixa o extra ausente
    propagar (lotes, WAF) captura ``ExtraAusenteError``, e não qualquer
    ``ImportError``.
    """
    achados = [
        f"{modulo}:{achado}"
        for modulo, arvore in arvores_do_pacote().items()
        for _, no, funcao in nos_com_escopo(arvore)
        if (modulo, getattr(funcao, "name", None)) != PENDENTE_DO_386
        for achado in _erros_de_import_a_mao(no)
    ]
    assert achados == []


def _poe_none_em_sys_modules(no: ast.AST) -> TypeGuard[ast.Call]:
    """``setitem(sys.modules, ..., None)`` ou ``patch.dict(sys.modules, {...: None})``."""
    if not isinstance(no, ast.Call) or not any(ast.unparse(arg) == "sys.modules" for arg in no.args):
        return False
    valores = [arg for arg in no.args if not isinstance(arg, ast.Dict)]
    valores += [valor for arg in no.args if isinstance(arg, ast.Dict) for valor in arg.values]
    return any(isinstance(valor, ast.Constant) and valor.value is None for valor in valores)


def test_testes_simulam_extra_ausente_pela_fixture():
    """O extra ausente se simula com a fixture ``extra_ausente`` (ou ``txtcaptcha_falso.ausente()``)."""
    achados = []
    for arquivo in sorted(RAIZ_TESTES.rglob("*.py")):
        relativo = arquivo.relative_to(RAIZ_TESTES).as_posix()
        if relativo in {"_extra_ausente.py", TESTE_PENDENTE_DO_386}:
            continue
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
        achados += [f"{relativo}:{no.lineno}" for no in ast.walk(arvore) if _poe_none_em_sys_modules(no)]
    assert achados == []
