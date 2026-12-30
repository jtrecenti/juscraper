"""Shared helpers for juscraper tests.

Centralizes fixture loading and ``responses`` matchers. Used by parser tests
(direct call), contract tests (via ``responses.add(body=load_sample(...))``)
and granular tests.

Examples:
    >>> from tests._helpers import load_sample
    >>> html = load_sample("tjsp", "cjsg/results_normal_page_01.html")
"""
import contextlib
import functools
import gc
import io
import itertools
import json
import re
import socket
import sqlite3
import ssl
import struct
import sys
import threading
import time
import warnings
from collections.abc import Callable, Generator, Hashable, Iterable, Mapping, Sequence
from datetime import date
from http.client import RemoteDisconnected
from importlib import import_module
from pathlib import Path
from typing import Any, Literal, NamedTuple, TypeVar, cast
from urllib.parse import parse_qs, parse_qsl, urlparse

import jwt
import lxml.html
import pandas as pd
import pytest
import requests
import responses
from requests import PreparedRequest
from responses import matchers
from urllib3.exceptions import ProtocolError

from juscraper import _classe
from juscraper.common.cnj import cnj_da_entrada
from juscraper.common.datas import FUSO_DE_BRASILIA
from juscraper.common.identidade import CAMPOS_RENOMEADOS
from juscraper.common.texto import traduzir_c1_cp1252
from juscraper.core import navegador, token_no_navegador
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.tabelas import _coluna_da_hora
from juscraper.core.tls import tls_navegador_disponivel
from juscraper.courts._esaj.processo import parse_cursor
from juscraper.schemas import UmaDataSoMixin
from juscraper.utils.pagination.pasta import BANCO
from tests.schemas._registro import INPUT_SCHEMAS, modulos, raspadores, resolve

_SAMPLES_ROOT = Path(__file__).parent


def _tls_navegador_carrega() -> bool:
    """``tls_navegador_disponivel`` sem o aviso da instalação quebrada, que na coleta viraria erro."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # o aviso da instalação quebrada, que na coleta viraria erro
        return tls_navegador_disponivel()


#: Pula o teste de integração que precisa do TLS de navegador quando o ``curl_cffi`` não importa.
#: Sem o extra, o ``cpopg``/``cposg`` levantam ``ExtraAusenteError`` e o ``cjsg`` do TRF3
#: esgota as tentativas em timeout (09/12/2026, de IP residencial, ~15 min por arquivo).
requer_tls_navegador = pytest.mark.skipif(
    not _tls_navegador_carrega(),
    reason="precisa do extra juscraper[tls] (curl_cffi não importa): uv sync --extra dev --extra tls",
)


@functools.cache
def gerador_docs() -> Any:
    """``docs/_gerar.py``, que gera a referência do site a cada build do Sphinx."""
    from tests._tooling import carregar_script  # noqa: PLC0415 - evita import circular com tests._tooling

    return carregar_script("_gerar", _SAMPLES_ROOT.parent / "docs" / "_gerar.py")


def entradas_publicadas() -> list[tuple[str, bool]]:
    """``(caminho, herdados)`` de cada objeto que a referência do site publica.

    São as funções :func:`juscraper.scraper` e :func:`juscraper.cjsg` e a classe de cada raspador registrado,
    com os métodos herdados (``:inherited-members:`` na página que
    ``docs/_gerar.py`` gera). O caminho é o completo
    (``juscraper.courts.tjsp.client.TJSPScraper``).
    """
    return [
        ("juscraper.scraper", False),
        ("juscraper.cjsg", False),
        *((r.caminho, True) for r in gerador_docs().raspadores()),
    ]


def classes_publicadas() -> dict[type, bool]:
    """Classes que a referência do site documenta -> se a página traz os herdados."""
    classes = {}
    for caminho, herdados in entradas_publicadas():
        modulo, _, nome = caminho.rpartition(".")
        objeto = getattr(import_module(modulo), nome)
        if isinstance(objeto, type):
            classes[objeto] = herdados
    return classes


_T = TypeVar("_T")
_Erro = TypeVar("_Erro", bound=BaseException)
_Texto = TypeVar("_Texto", str, bytes)


def subclasses(classe: type[_T]) -> list[type[_T]]:
    """``classe`` e todas as subclasses dela, em qualquer nível."""
    return [classe, *(sub for direta in classe.__subclasses__() for sub in subclasses(direta))]


def excecoes_do_pacote(base: type[_T]) -> list[type[_T]]:
    """``base`` e as subclasses dela definidas em ``juscraper``, com o pacote inteiro importado."""
    list(modulos())  # importa o pacote inteiro, para ``subclasses`` ver todas as exceções
    return [classe for classe in subclasses(base) if classe.__module__.startswith("juscraper.")]


def classe_da_sigla(sigla: str) -> type[Any]:
    """Classe do raspador que ``jus.scraper(sigla)`` instancia, pelo mapa ``_SCRAPERS``."""
    return _classe(sigla)


def _efeito_do_metodo(resposta: object) -> object:
    """O ``side_effect`` do método falso: a exceção, ou a função chamada com os números, sem o ``self``."""
    if isinstance(resposta, Exception) or not callable(resposta):
        return resposta

    def efeito(_self: object, cnjs: list[str], **kwargs: object) -> object:
        return resposta(cnjs, **kwargs)

    return efeito


def falsificar_metodo(mocker, metodo: str, respostas: dict[str, object]) -> dict[str, Any]:
    """Troca o ``metodo`` de cada sigla pela função (ou exceção) e devolve os mocks, pela sigla."""
    return {
        sigla: mocker.patch.object(
            classe_da_sigla(sigla), metodo, autospec=True, side_effect=_efeito_do_metodo(resposta)
        )
        for sigla, resposta in respostas.items()
    }


def caminho_do_sample(tribunal: str, relative_path: str) -> Path:
    """Caminho de ``tests/<tribunal>/samples/<relative_path>``, sem conferir se existe."""
    return _SAMPLES_ROOT / tribunal / "samples" / relative_path


def ler_html(tribunal: str, relative_path: str, *, encoding: str = "utf-8") -> str:
    r"""O sample decodificado dos bytes, sem a troca de ``\r\n`` por ``\n`` que :func:`load_sample` faz.

    Para o teste que precisa do sample como o portal o serviu (``\r\n``) ou em
    outra codificação, como o ``latin-1`` do eSAJ.
    """
    return load_sample_bytes(tribunal, relative_path).decode(encoding)


def load_sample(tribunal: str, relative_path: str, *, encoding: str = "utf-8") -> str:
    """Load a sample fixture as string.

    Args:
        tribunal: Court directory under ``tests/`` (e.g., ``"tjsp"``, ``"tjac"``).
        relative_path: Path inside ``tests/<tribunal>/samples/`` (e.g., ``"cjsg/results_normal_page_01.html"``).
        encoding: File encoding. Defaults to ``"utf-8"``.

    Returns:
        str: File contents.

    Raises:
        FileNotFoundError: If the sample file does not exist.
    """
    path = caminho_do_sample(tribunal, relative_path)
    if not path.exists():
        raise FileNotFoundError(f"Sample not found: {path}")
    return path.read_text(encoding=encoding)


def leituras_do_corpo(mocker: Any, corpo: bytes, encoding: str) -> list[str | bytes]:
    """Guarda cada ``document_fromstring`` chamado com ``corpo`` (bytes ou texto em ``encoding``).

    Para conferir quantas vezes o raspador lê a mesma página. Vale para todo
    módulo que passa por :func:`juscraper.core.html.parse_html`.
    """
    original = lxml.html.document_fromstring
    texto = corpo.decode(encoding)
    alvo_utf8 = traduzir_c1_cp1252(texto).replace("\x00", "").encode("utf-8")
    leituras: list[str | bytes] = []

    def contar(markup: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(markup, (str, bytes)) and markup in (corpo, texto, alvo_utf8):
            leituras.append(markup)
        return original(markup, *args, **kwargs)

    mocker.patch.object(lxml.html, "document_fromstring", contar)
    return leituras


def load_sample_bytes(tribunal: str, relative_path: str) -> bytes:
    """Load a sample fixture as raw bytes.

    Use when the parser needs to handle encoding itself (eSAJ HTML
    is served as latin-1, for example).
    """
    path = caminho_do_sample(tribunal, relative_path)
    if not path.exists():
        raise FileNotFoundError(f"Sample not found: {path}")
    return path.read_bytes()


def linhas_com_none(tabela: pd.DataFrame) -> list[dict[Hashable, Any]]:
    """As linhas de ``tabela`` como dicionários, com ``None`` no lugar do vazio (``NaN``, ``NaT``)."""
    return tabela.astype(object).where(tabela.notna(), None).to_dict("records")


def valores_das_linhas(tabela: pd.DataFrame, colunas: list[str]) -> list[list[Any]]:
    """As linhas de ``tabela`` nas ``colunas`` pedidas, com ``None`` na célula vazia."""
    return [list(linha.values()) for linha in linhas_com_none(tabela[colunas])]


def trocar(texto: _Texto, antes: _Texto, depois: _Texto, *, vezes: int = 1) -> _Texto:
    """``texto`` com ``antes`` trocado por ``depois``, conferindo que ``antes`` aparece exatamente ``vezes`` vezes.

    A troca num sample real exercita uma variação que o sample não traz. Se o
    trecho sumir do sample (numa regravação), um ``replace`` puro devolveria o
    sample intacto, e o teste passaria sem exercitar a variação.
    """
    achadas = texto.count(antes)
    assert achadas == vezes, f"{antes!r} aparece {achadas} vez(es) no texto; esperado: {vezes}"
    return texto.replace(antes, depois)


def trocar_todas(texto: _Texto, antes: _Texto, depois: _Texto) -> _Texto:
    """Como :func:`trocar`, para o trecho que se repete na página: de uma ocorrência em diante, todas trocadas."""
    assert antes in texto, f"{antes!r} não aparece no texto"
    return texto.replace(antes, depois)


def trocar_a_primeira(texto: _Texto, antes: _Texto, depois: _Texto) -> _Texto:
    """Como :func:`trocar_todas`, mas só a primeira ocorrência: para o item da lista que o teste muda uma vez."""
    assert antes in texto, f"{antes!r} não aparece no texto"
    return texto.replace(antes, depois, 1)


def _campo_oculto(html: str, nome: str) -> re.Match[str]:
    achados = list(re.finditer(rf'<input type="hidden" name="{re.escape(nome)}"[^>]*?value="([^"]*)"[^>]*>', html))
    assert len(achados) == 1, f"{len(achados)} campo(s) oculto(s) {nome!r} na página; esperado: 1"
    return achados[0]


def valor_oculto(html: str, nome: str) -> str:
    """Valor do único ``<input type="hidden">`` ``nome`` da página, como o navegador o manda de volta.

    Lido por expressão dos testes, sem o extrator do pacote: o teste que compara o
    corpo enviado não confere a biblioteca com ela mesma.
    """
    return _campo_oculto(html, nome).group(1)


def sem_campo_oculto(html: str, nome: str) -> str:
    """``html`` sem o único ``<input type="hidden">`` ``nome``: a página que deixou de trazer o campo."""
    return trocar(html, _campo_oculto(html, nome).group(0), "")


# Chave HMAC de 32+ bytes: abaixo disso o PyJWT emite InsecureKeyLengthWarning,
# que o ``filterwarnings = ["error"]`` transforma em falha. O ``auth()`` do
# JusBR e do PDPJ não confere a assinatura (``core/auth.py::validar_jwt``).
_CHAVE_JWT = "0123456789abcdef0123456789abcdef-test"


def jwt_de_teste(**claims: Any) -> str:
    """JWT HS256 com uma chave de teste: ``sub="tester"`` e ``exp`` em 2286, que ``claims`` trocam.

    ``exp=None`` (ou qualquer claim ``None``) tira o claim do token.
    """
    todos = {"sub": "tester", "exp": 9999999999, **claims}
    return jwt.encode({chave: valor for chave, valor in todos.items() if valor is not None}, _CHAVE_JWT, "HS256")


# Campos de id dos itens nos portais JSON (``_id`` do Elasticsearch, ``uuid`` do
# TJDFT, ``cod_ementa`` do TJRS, ``hash`` do TJBA, ``chave`` do TJPE) e, nos HTML,
# o trecho antes do id de cada documento (TJSC, TJPI e STM).
_CAMPOS_DE_ID = frozenset({"_id", "id", "uuid", "cod_ementa", "hash", "chave"})
_ID_NO_HTML = re.compile(r'(id="resultado|href="/jurisprudences/|<span data-id="id"[^>]*>)([0-9a-f]+)')


def _marcar_ids(dados: Any, pagina: int) -> Any:
    if isinstance(dados, dict):
        return {
            chave: f"{valor}-p{pagina}" if chave in _CAMPOS_DE_ID and isinstance(valor, str | int)
            else _marcar_ids(valor, pagina)
            for chave, valor in dados.items()
        }
    if isinstance(dados, list):
        return [_marcar_ids(item, pagina) for item in dados]
    return dados


def corpo_da_pagina(corpo: str | bytes, pagina: int) -> str | bytes:
    """O sample com o id de cada item marcado com ``pagina``, para servir a várias páginas.

    A conferência de páginas (``chaves`` de ``baixar_paginas_pedidas``) recusa
    a página com os mesmos itens de outra, e por isso o contrato que responde o
    mesmo sample a toda página o passa por aqui. No JSON, os campos de
    ``_CAMPOS_DE_ID`` ganham o sufixo ``-p<pagina>``; no HTML, o id do documento
    ganha a página na frente (continua só dígitos).
    """
    if isinstance(corpo, bytes):
        return cast(str, corpo_da_pagina(corpo.decode("latin-1"), pagina)).encode("latin-1")
    if corpo.lstrip().startswith(("{", "[")):
        return json.dumps(_marcar_ids(json.loads(corpo), pagina), ensure_ascii=False)
    return _ID_NO_HTML.sub(lambda m: f"{m.group(1)}{pagina}0{m.group(2)}", corpo)


def url_enviada(request: PreparedRequest) -> str:
    """URL de uma requisição já enviada (``responses.calls[i].request``).

    O ``PreparedRequest`` tipa ``url`` como ``str | None``; depois do envio
    ela sempre existe, e o helper falha alto se não existir.
    """
    if request.url is None:
        raise AssertionError("requisição registrada sem URL")
    return request.url


def urls_enviadas() -> list[str]:
    """URLs das requisições registradas em ``responses.calls``, na ordem de envio."""
    return [url_enviada(chamada.request) for chamada in responses.calls]


def _sem_query(url: str) -> str:
    return url.split("?", 1)[0]


def rotas_enviadas() -> list[str]:
    """Último segmento do caminho de cada requisição registrada, na ordem de envio.

    ``https://esaj.tjsp.jus.br/cpopg/search.do?x=1`` vira ``"search.do"``.
    """
    return [_sem_query(url).rsplit("/", 1)[-1] for url in urls_enviadas()]


def chamadas_para(rota: str) -> list[PreparedRequest]:
    """Requisições registradas cuja URL, sem a query, termina em ``rota``.

    ``rota`` pode ser o fim do caminho (``"search.do"``) ou a URL inteira sem
    query, quando o último segmento não basta para separar os endpoints.
    """
    return [
        chamada.request
        for chamada in responses.calls
        if _sem_query(url_enviada(chamada.request)).endswith(rota)
    ]


def corpo_enviado(request: PreparedRequest) -> str:
    """Corpo de uma requisição já enviada como texto; vazio quando não há corpo."""
    body = request.body or ""
    return body.decode("utf-8") if isinstance(body, bytes) else body


def corpo_json_enviado(request: PreparedRequest) -> Any:
    """Corpo JSON de uma requisição já enviada, decodificado."""
    return json.loads(corpo_enviado(request))


def corpo_form_enviado(request: PreparedRequest, *, encoding: str = "utf-8") -> dict[str, str]:
    """Corpo ``application/x-www-form-urlencoded`` de uma requisição já enviada.

    Para contratos que conferem os nomes de campo do backend contra um
    dicionário literal, sem depender do builder que o raspador usa (#514).
    Campos vazios ficam no resultado; ``encoding`` é a dos valores
    percent-encoded (``"iso-8859-1"`` no Projudi do TJGO).
    """
    return dict(parse_qsl(corpo_enviado(request), keep_blank_values=True, encoding=encoding))


class ChromesFalsos(list[str | None]):
    """O ``navegador`` de cada Chrome falso que deu o primeiro token; em ``criados``, ``(captcha, navegador)``."""

    def __init__(self) -> None:
        super().__init__()
        self.criados: list[tuple[Any, str | None]] = []


def trocar_o_chrome_dos_tokens(mocker: Any, tokens: Callable[[], str] | None = None) -> ChromesFalsos:
    """Troca a página do CAPTCHA no Chrome (``token_no_navegador._Chrome``) por uma falsa, sem Chrome.

    O resto é o de verdade: o :class:`~juscraper.core.token_no_navegador.ChromeDoCaptcha`
    que o raspador guarda, a thread dedicada e o intervalo entre tokens. Cada
    Chrome falso devolve ``token-1``, ``token-2``... ou, com ``tokens``, o que
    ela devolve. Como o de verdade, que só abre no primeiro token, o Chrome que
    não deu token não aparece na lista devolvida; o raspador guarda o seu entre
    uma chamada e outra, e a numeração segue na chamada seguinte.
    """
    chromes = ChromesFalsos()

    class ChromeFalso:
        def __init__(self, captcha: Any, navegador: str | None) -> None:
            chromes.criados.append((captcha, navegador))
            self._navegador = navegador
            self._numeros = itertools.count(1)

        def token(self) -> str:
            numero = next(self._numeros)
            if numero == 1:
                chromes.append(self._navegador)
            return tokens() if tokens is not None else f"token-{numero}"

        def interromper(self) -> None:
            pass

        def fechar(self) -> None:
            pass

    mocker.patch.object(token_no_navegador, "_Chrome", ChromeFalso)
    return chromes


def tirar_os_navegadores(mocker: Any) -> None:
    """Deixa a máquina sem Chrome, Chromium nem Edge, no PATH e nas pastas de instalação."""
    mocker.patch.object(navegador.shutil, "which", return_value=None)
    mocker.patch.object(navegador, "caminhos_navegador", return_value=[])


def params_enviados(request: PreparedRequest) -> dict[str, str | list[str]]:
    """Query string de uma requisição já enviada, como o ``responses`` a registrou.

    O ``responses`` acrescenta ``params`` ao ``PreparedRequest`` em tempo de
    execução, fora dos stubs do ``requests``: chave com um valor vira ``str``,
    chave repetida em sequência vira lista, e campos vazios ficam.
    """
    return cast("dict[str, str | list[str]]", cast("Any", request).params)


def timeout_enviado(request: PreparedRequest) -> Any:
    """``timeout`` que o ``requests`` passou ao adaptador ao enviar a requisição.

    Lido de ``req_kwargs``, que o ``responses`` acrescenta ao
    ``PreparedRequest`` em tempo de execução, fora dos stubs do ``requests``.
    ``None`` quando o raspador não definiu timeout.
    """
    return cast("Any", request).req_kwargs.get("timeout")


def urlencoded_body_subset_matcher(expected: Mapping[str, str | list[str]]):
    """``responses`` matcher that checks only a subset of urlencoded body fields.

    ``responses.matchers.urlencoded_params_matcher`` requires the full body;
    use this when the scraper sends hidden/dynamic fields (CSRF tokens,
    ViewState, crypto tokens) that the contract should not pin down.

    Quando ``expected[k]`` e ``list[str]``, compara como conjunto contra
    todas as ocorrencias do campo no body (multi-value, ex.:
    ``menuinicial:relatorList=v1&menuinicial:relatorList=v2``). Quando e
    ``str``, compara contra a primeira ocorrencia — comportamento
    historico, preservado para os chamadores existentes.
    """
    def matcher(request):
        parsed_raw = parse_qs(corpo_enviado(request), keep_blank_values=True)
        missing: dict = {}
        for k, expected_v in expected.items():
            actual = parsed_raw.get(k, [])
            if isinstance(expected_v, list):
                if sorted(actual) != sorted(expected_v):
                    missing[k] = (expected_v, actual)
            else:
                actual_scalar = actual[0] if actual else ""
                if actual_scalar != expected_v:
                    missing[k] = (expected_v, actual_scalar)
        if missing:
            return False, f"body fields mismatch: {missing}"
        return True, ""
    return matcher


def corpo_form_exato_matcher(esperado: Mapping[str, str | list[str]]):
    """Matcher do ``responses`` para o corpo urlencoded inteiro, com o campo repetido como lista.

    O ``urlencoded_params_matcher`` guarda só o último valor do campo repetido,
    como o ``dados.origensSelecionadas`` do eSAJ com as duas origens.
    """
    pares = sorted(
        (nome, valor) for nome, valores in esperado.items()
        for valor in ([valores] if isinstance(valores, str) else valores)
    )

    def matcher(request: PreparedRequest) -> tuple[bool, str]:
        enviados = sorted(parse_qsl(corpo_enviado(request), keep_blank_values=True))
        faltam = [par for par in pares if par not in enviados]
        sobram = [par for par in enviados if par not in pares]
        return enviados == pares, f"corpo diferente: faltam {faltam}, sobram {sobram}"

    return matcher


def corpo_form_parcial_matcher(esperado: Mapping[str, str]):
    """Matcher do ``responses`` que confere só alguns campos de um corpo de formulário.

    Cada campo de ``esperado`` precisa estar no corpo com exatamente aquele
    valor; os demais campos (ViewState, tokens) ficam livres. Difere de
    :func:`urlencoded_body_subset_matcher` em dois pontos: campo ausente não
    casa com ``""``, e campo repetido vale pela última ocorrência, como em
    :func:`corpo_form_enviado`.
    """
    def matcher(request: PreparedRequest) -> tuple[bool, str]:
        enviado = corpo_form_enviado(request)
        for campo, valor in esperado.items():
            if enviado.get(campo) != valor:
                return False, f"expected {campo!r}={valor!r}, got {enviado.get(campo)!r}"
        return True, ""
    return matcher


#: Aliases de busca e de data removidos na 0.7.0; desde então levantam ``TypeError`` em todo endpoint.
ALIASES_REMOVIDOS: tuple[str, ...] = (
    "query",
    "termo",
    "data_inicio",
    "data_fim",
    "data_julgamento_de",
    "data_julgamento_ate",
    "data_publicacao_de",
    "data_publicacao_ate",
)


def assert_unknown_kwarg_raises(
    method: Callable,
    kwarg: str | Sequence[str],
    *args,
    valor: str = "x",
    rotulo: str | None = None,
    sugestao: str | Literal[False] | None = None,
    **extra_kwargs,
) -> None:
    """Confirma que ``kwarg`` dispara ``TypeError`` canonico no endpoint.

    Centraliza o regex que da match na mensagem de
    :func:`juscraper.utils.params.raise_on_extra_kwargs`. Mudancas no
    formato da mensagem (aspas, prefixo, sufixo de close-match) ficam
    em uma linha so, em vez de espalhadas em 30+ tribunais.

    Cobre dois cenarios — mecanicamente identicos, ambos sao
    ``extra_forbidden`` puro do pydantic:

    - **Filtros de data nao suportados pelo backend** (issue #186):
      tribunais que so aceitam um dos intervalos
      (``data_julgamento_*`` xor ``data_publicacao_*``) rejeitam o
      oposto via ``extra="forbid"`` do schema.
    - **Kwargs desconhecidos genericos** (issue #84): typos ou
      parametros inventados (ex.: ``parametro_bobo``) sao rejeitados
      pelo mesmo mecanismo.

    Args:
        method (callable): Bound method publico do scraper (e.g.,
            ``jus.scraper("tjmt").cjsg``).
        kwarg (str | Sequence[str]): Nome do kwarg que deve ser rejeitado
            (e.g., ``"data_publicacao_inicio"`` para datas,
            ``"parametro_bobo"`` para typos genericos), ou uma sequencia de
            nomes, que a mensagem deve listar na mesma ordem. Cada nome pode
            vir seguido da sugestão ``(você quis dizer 'X'?)``, salvo com
            ``sugestao=False``.
        *args: Argumentos posicionais propagados para ``method``
            (tipicamente ``"pesquisa"``).
        valor (str): Valor passado em cada ``kwarg``. Cosmetico — o
            ``TypeError`` e emitido pelo pydantic *antes* de qualquer
            validacao de formato, entao qualquer string serve. Default
            ``"x"``.
        rotulo (str | None): Rotulo do metodo que deve abrir a mensagem
            (ex.: ``"TJPIScraper.cjsg()"``). Default ``None`` (confere so o
            sufixo canonico).
        sugestao (str | Literal[False] | None): Nome que a sugestao
            ``(você quis dizer 'X'?)`` deve trazer depois de cada ``kwarg``; com
            ele, a sugestao passa a ser obrigatoria. ``False``: a mensagem
            termina nos nomes, sem sugestao nem outro sufixo. Default ``None``
            (sugestao opcional, com qualquer nome).
        **extra_kwargs: Kwargs extras propagados para ``method`` — util
            para cenarios que precisam de filtros adicionais (ex.: TJSP
            auto_chunk exige uma janela longa de ``data_julgamento_*``
            para acionar o sniff; eSAJ exige ``paginas=1``).
    """
    nomes = [kwarg] if isinstance(kwarg, str) else list(kwarg)
    if sugestao is None:
        sufixo = r"(?: \(você quis dizer '[^']*'\?\))?"
    else:
        sufixo = rf" \(você quis dizer {re.escape(repr(sugestao))}\?\)" if sugestao else ""
    listados = ", ".join(re.escape(repr(nome)) + sufixo for nome in nomes)
    pattern = rf"got unexpected keyword argument\(s\): {listados}"
    if rotulo is not None:
        pattern = rf"^{re.escape(rotulo)} {pattern}"
    if sugestao is False:
        pattern += r"\Z"
    with pytest.raises(TypeError, match=pattern):
        method(*args, **{**dict.fromkeys(nomes, valor), **extra_kwargs})


_MOJIBAKE_RE = re.compile("[\u00c3\u00c2][\u0080-\u00bf]")


def datas_da_fonte(metodo: str, fonte: str, datas: dict[str, Any]) -> dict[str, Any]:
    """As ``data_julgamento_*`` de ``datas`` nos filtros de data do ``metodo`` do TJSP com a ``fonte``.

    No ``cjpg``, o eSAJ filtra a disponibilização, o eproc, o julgamento, e ``"ambos"`` pede as duas (#1469).
    """
    if metodo.startswith("cjsg") or fonte == "eproc":
        return dict(datas)
    no_esaj = {nome.replace("data_julgamento", "data_disponibilizacao"): valor for nome, valor in datas.items()}
    return {**datas, **no_esaj} if fonte == "ambos" else no_esaj


def assert_no_mojibake(texto: str, *, contexto: str = "") -> None:
    """Falha se ``texto`` tiver mojibake de UTF-8 lido como latin-1.

    Detecta o padrao estrutural do double-encoding: um byte lider ``Ã``
    (0xC3) ou ``Â`` (0xC2) seguido de um caractere na faixa U+0080-U+00BF
    — a assinatura de ``texto.encode("utf-8").decode("latin-1")``. Cobre
    qualquer acento do portugues (``petição`` -> ``petiÃ§Ã£o``,
    ``comunicação`` -> ``comunicaÃ§Ã£o``), nao so ``ç``/``ã``.

    Diferente de ``"Ã" not in texto``, nao da falso positivo em texto
    legitimo em maiusculas (``"DECISÃO"``, ``"SÃO PAULO"``), onde ``Ã`` e
    seguido de letra ASCII — fora da faixa de mojibake.

    Args:
        texto (str): Texto a inspecionar (descricoes de movs concatenadas,
            fragmento bruto, etc.).
        contexto (str): Rotulo opcional incluido na mensagem de falha para
            localizar a origem (ex.: ``"fetch_movs_page"``).
    """
    match = _MOJIBAKE_RE.search(texto)
    suffix = f" ({contexto})" if contexto else ""
    assert match is None, (
        f"mojibake detectado{suffix}: {match.group()!r} — "
        "fragmento UTF-8 decodificado como latin-1"
    )


def query_param_subset_matcher(expected: dict[str, str]):
    """``responses`` matcher that checks only a subset of query-string params."""
    def matcher(request):
        qs = parse_qs(urlparse(request.url).query, keep_blank_values=True)
        flat = {k: v[0] if v else "" for k, v in qs.items()}
        missing = {
            k: (expected[k], flat.get(k))
            for k in expected
            if flat.get(k) != expected[k]
        }
        if missing:
            return False, f"query params mismatch: {missing}"
        return True, ""
    return matcher


AKAMAI_ACCESS_DENIED = (
    b"<HTML><HEAD><TITLE>Access Denied</TITLE></HEAD><BODY><H1>Access Denied</H1>"
    b" Reference&#32;&#35;18&#46;27f62917&#46;1779623119&#46;a59b1f4c</BODY></HTML>"
)
"""403 ``Access Denied`` do Akamai a IP bloqueado nos TRFs; referência ``18.27f62917.1779623119.a59b1f4c``."""


AKAMAI_SENSOR_403 = load_sample_bytes("trf3", "cpopg/akamai_403.html")
"""403 do sensor de bot do Akamai à API do TRF3 (15/11/2026): nginx com os scripts do sensor, sem ``Access Denied``."""


PDF_FALSO = b"%PDF-1.4\n% corpo curto: os testes so conferem o prefixo e a gravacao\n"
"""Corpo do ``getPDF.do`` nos contratos do acórdão; o parser não lê o PDF."""


def registrar_paginas_do_cposg(pasta: Path, raiz: str, cnj: str | None = None) -> None:
    """Registra a busca, os processos e as movimentações do ``cposg`` gravados em ``pasta``, sob a rota ``raiz``.

    ``search.html`` responde à busca de ``cnj`` (a qualquer uma, sem ele); ``show_<cd>.html``, ao ``show.do`` do
    processo; e ``movimentacoes_<cd>_<n>.html``, ao cursor gravado na página ``n - 1``.
    """
    html = "text/html;charset=UTF-8"
    for arquivo in sorted(pasta.iterdir()):
        nome, corpo = arquivo.stem, arquivo.read_bytes()
        if nome == "search":
            numero = {} if cnj is None else {"dePesquisaNuUnificado": cnj}
            responses.add(
                responses.GET, f"{raiz}search.do", body=corpo, content_type=html,
                match=[matchers.query_param_matcher(numero, strict_match=False)],
            )
        elif nome.startswith("show_"):
            responses.add(
                responses.GET, f"{raiz}show.do", body=corpo, content_type=html,
                match=[matchers.query_param_matcher({"processo.codigo": nome.removeprefix("show_")})],
            )
        elif nome.startswith("movimentacoes_"):
            cd, indice = nome.removeprefix("movimentacoes_").rsplit("_", 1)
            params = {"cdProcesso": cd}
            if indice != "0":
                anterior = (pasta / f"movimentacoes_{cd}_{int(indice) - 1}.html").read_text(encoding="utf-8")
                params["cursor"] = parse_cursor(anterior) or ""
            responses.add(
                responses.GET, f"{raiz}carregarMovimentacoesAjax.do", body=corpo, content_type=html,
                match=[matchers.query_param_matcher(params)],
            )


def registrar_rota_acordao(
    tribunal: str, cenario: str, base_url: str, cposg: str, *, samples: Path = _SAMPLES_ROOT
) -> None:
    """Registra no ``responses`` as páginas gravadas por ``capture_acordao_samples``.

    Cada arquivo de ``tests/<tribunal>/samples/acordao/<cenario>/`` vira a
    resposta da URL que o gerou, com os parâmetros conferidos. Página ``n`` de
    movimentações casa com o cursor gravado na página ``n - 1``. A resposta
    do ``verificarAcessoMovimentacao.do`` com a janela de senha sai com o 403
    que o eSAJ manda. ``getPDF.do`` devolve :data:`PDF_FALSO`. ``samples`` troca a pasta ``tests/`` de onde
    as páginas saem (o teste que as altera antes).
    """
    pasta = samples / tribunal / "samples" / "acordao" / cenario
    raiz = f"{base_url}{cposg}"
    # O cposg e a pasta digital declaram UTF-8; sem o charset, o requests leria latin-1.
    html = "text/html;charset=UTF-8"
    registrar_paginas_do_cposg(pasta, raiz)
    for arquivo in sorted(pasta.iterdir()):
        nome, corpo = arquivo.stem, arquivo.read_bytes()
        if nome.startswith("verificar_acesso_"):
            cd, documento = nome.removeprefix("verificar_acesso_").rsplit("_", 1)
            responses.add(
                responses.GET, f"{raiz}verificarAcessoMovimentacao.do", body=corpo, content_type=html,
                status=403 if b"senhaProcesso" in corpo else 200,
                match=[matchers.query_param_matcher({
                    "cdDocumento": documento, "origemRecurso": "M", "cdProcesso": cd, "conversationId": "",
                })],
            )
            texto = corpo.decode("utf-8").strip()
            if texto.startswith("http"):
                responses.add(
                    responses.GET, texto, body=(pasta / f"pasta_{cd}_{documento}.html").read_bytes(),
                    content_type=html,
                )
    responses.add(responses.GET, f"{base_url}pastadigital/getPDF.do", body=PDF_FALSO)


def registrar_rotas_acordao_por_numero(tribunal: str, base_url: str, cposg: str, cenarios: dict[str, str]) -> None:
    """Registra vários cenários de :func:`registrar_rota_acordao`, com a busca escolhida pelo número.

    ``cenarios`` leva cada número CNJ ao seu cenário. Cada cenário registra o
    próprio ``search.do``; aqui eles dão lugar a um por número, que devolve o
    ``search.html`` do cenário daquele número.
    """
    for cenario in cenarios.values():
        registrar_rota_acordao(tribunal, cenario, base_url, cposg)
    busca = f"{base_url}{cposg}search.do"
    for resposta in [r for r in responses.mock.registered() if r.url == busca]:
        responses.mock.remove(resposta)
    for cnj, cenario in cenarios.items():
        responses.add(
            responses.GET, busca,
            body=(_SAMPLES_ROOT / tribunal / "samples" / "acordao" / cenario / "search.html").read_bytes(),
            content_type="text/html;charset=UTF-8",
            match=[matchers.query_param_matcher({"dePesquisaNuUnificado": cnj}, strict_match=False)],
        )


class PortalComTeto:
    """O estado do portal de mentira dos contratos de ``auto_chunk``: os pedidos recebidos e a falha programada.

    O construtor prepara a coleta: sem espera entre pedidos, com ``teto``
    no lugar do ``MAX_RESULTS`` do ``modulo`` do raspador e ``hoje`` como a data de
    hoje da divisão por data. ``falhar`` é um predicado do filtro do pedido:
    o pedido que o satisfaz cai sem resposta (``requests.ConnectionError``).
    """

    def __init__(self, mocker, modulo: object, teto: int, hoje: str) -> None:
        mocker.patch("time.sleep")
        mocker.patch.object(modulo, "MAX_RESULTS", teto)
        mocker.patch("juscraper.utils.divisao.coleta.hoje", return_value=date.fromisoformat(hoje))
        self.pedidos: list = []
        self.falhar: Callable[[Any], bool] | None = None

    def receber(self, pedido: object, filtro: object = None) -> None:
        """Registra o ``pedido``, ou levanta se ``falhar`` aceita o ``filtro`` (o próprio pedido, sem ele)."""
        if self.falhar and self.falhar(pedido if filtro is None else filtro):
            raise requests.ConnectionError("portal caiu")
        self.pedidos.append(pedido)


class CasoAutoChunk(NamedTuple):
    """Um portal de mentira com teto, para os contratos de ``tests/test_auto_chunk_contract.py``.

    ``portal(mocker)`` é o gerador do portal (o corpo da fixture ``portal`` do
    tribunal), que entrega o ``PortalComTeto`` com os pedidos recebidos.
    ``campo`` é a data da divisão (``data_julgamento`` ou ``data_publicacao``)
    e ``datas(pedido)`` lê do pedido o início e o fim da janela, como ``date``.
    ``janela`` são os filtros da busca limitada por quem chama e as linhas que
    ela dá; ``teto``, os filtros da busca com ``auto_chunk=False``, o aviso, as
    linhas e os pedidos dela; ``falha``, o predicado do pedido que cai, os
    filtros da busca dividida em que ele cai e as linhas da busca sem queda.
    """

    sigla: str
    portal: Callable[[Any], Generator[PortalComTeto, None, None]]
    campo: str
    datas: Callable[[Any], tuple[date, date]]
    janela: tuple[dict[str, Any], int] | None
    teto: tuple[dict[str, Any], str, int, int] | None
    falha: tuple[Callable[[Any], bool], dict[str, Any], int]


def meta_da_retomada(pasta: Path, chave: str) -> Any:
    """O valor de ``chave`` na tabela ``meta`` do banco da pasta de ``retomada``; ``None`` sem ela."""
    with contextlib.closing(sqlite3.connect(pasta / BANCO)) as con:
        linha = con.execute("SELECT valor FROM meta WHERE chave = ?", (chave,)).fetchone()
    return None if linha is None else json.loads(linha[0])


def gravar_meta_da_retomada(pasta: Path, chave: str, valor: Any) -> None:
    """Grava ``valor`` em ``chave`` na tabela ``meta`` do banco da pasta, como uma versão anterior gravaria."""
    with contextlib.closing(sqlite3.connect(pasta / BANCO)) as con, con:
        con.execute("INSERT OR REPLACE INTO meta (chave, valor) VALUES (?, ?)", (chave, json.dumps(valor)))


def gravar_instancia_como_a_0_7_0(pasta: Path, *, nome: str, valor: object) -> None:
    """Troca, na busca gravada na pasta, ``segundo_grau`` e ``turmas_recursais`` pelo ``nome`` antigo."""
    identidade = meta_da_retomada(pasta, "identidade")
    assert identidade["busca"].get(nome) is None
    busca = {k: v for k, v in identidade["busca"].items() if k not in ("segundo_grau", "turmas_recursais")}
    gravar_meta_da_retomada(pasta, "identidade", {**identidade, "busca": {**busca, nome: valor}})


def pasta_da_retomada(pasta: Path) -> tuple[list[tuple[str, int]], str | None]:
    """As unidades gravadas na pasta de ``retomada`` e o fim da divisão fixado no banco.

    A busca que cabe no teto grava a mesma pasta com e sem ``auto_chunk``: a do
    laço comum, sem o fim da divisão (``fim_divisao``) que a divisão fixa.
    """
    with contextlib.closing(sqlite3.connect(pasta / BANCO)) as con:
        unidades = con.execute(
            "SELECT parte, numero FROM unidades WHERE ordem_tabela = 0 ORDER BY parte, numero"
        ).fetchall()
    return [(str(parte), int(numero)) for parte, numero in unidades], meta_da_retomada(pasta, "fim_divisao")


def _identidade(valor: Any) -> Any:
    return valor


def processo_sem_mascara(saida: pd.DataFrame) -> pd.DataFrame:
    """A saída com ``processo`` só com os dígitos, como os itens do lote; a saída o põe no formato CNJ (#12)."""
    return saida.assign(processo=saida["processo"].map(cnj_da_entrada))


class LoteRetomavel(NamedTuple):
    """Uma consulta por item com ``retomada=``, para os contratos de ``tests/test_retomada_contract.py``.

    ``registrar(item, erro)`` registra as respostas do item; com ``erro``, o
    pedido dele levanta ``erro``. ``pedidos()`` devolve os itens pedidos, na
    ordem. ``consultar(itens, retomada)`` chama o método composto; ``baixar`` e
    ``ler`` são o par de download e parse (no método sem par, o próprio
    ``consultar`` e a identidade). ``aviso`` é o que toda chamada avisa (a falha
    definitiva entre os ``itens``), ``recusa`` o parâmetro que a pasta recusa
    com os itens em outra ordem, ``normalizar`` o que tira da saída antes de
    compará-la à da coleta sem pasta, e ``conferir`` olha o que a pasta grava.
    ``interrupcao`` é a falha que derruba o lote no último item (o Ctrl-C, ou
    outra que propaga, como a instalação quebrada). ``chave`` é a coluna da
    saída com o item, onde se lê o ``motivo_falha`` dele, na tabela que
    ``tabela(saida)`` tira da saída (a própria, quando é um ``DataFrame``).
    """

    itens: list[Any]
    registrar: Callable[..., None]
    pedidos: Callable[[], list[Any]]
    consultar: Callable[[list[Any], Path | None], Any]
    baixar: Callable[[list[Any], Path], Any] | None = None
    ler: Callable[[Any], Any] = _identidade
    aviso: str | None = None
    recusa: str = "id_cnj"
    normalizar: Callable[[Any], Any] = _identidade
    conferir: Callable[[Any], None] = _identidade
    interrupcao: BaseException | None = None
    chave: str = "id_cnj"
    tabela: Callable[[Any], Any] = _identidade


def com_nota(erro: _Erro, nota: str | None) -> _Erro:
    """O próprio ``erro``, com ``nota`` (``add_note``) quando há nota; para os testes das notas nas mensagens."""
    if nota:
        erro.add_note(nota)
    return erro


def falhar_leitura_em(
    monkeypatch: pytest.MonkeyPatch,
    modulo: object,
    nome: str,
    *ruins: str,
    erro: Callable[[str], Exception] = AttributeError,
) -> None:
    """Faz o leitor de um arquivo ``modulo.nome`` levantar ``erro(mensagem)`` nos arquivos ``ruins``.

    O default é o ``AttributeError`` da marcação ilegível, que perde só o
    arquivo; ``erro`` pode ser outra classe ou uma fábrica. Cada item de ``ruins`` é o fim do caminho, como
    ``cjsg_00002.html`` ou ``janela_2/cjsg_00002.html``.
    """
    ler = getattr(modulo, nome)

    def ler_ou_falhar(caminho: str | Path) -> Any:
        if any(Path(caminho).as_posix().endswith(f"/{ruim}") for ruim in ruins):
            raise erro("'NoneType' object has no attribute 'find'")
        return ler(caminho)

    monkeypatch.setattr(modulo, nome, ler_ou_falhar)


def avisos_de_falha(avisos: Iterable[warnings.WarningMessage]) -> list[str]:
    """Os avisos agregados de falha de um lote: ``core.failures.avisar_falhas`` lista cada uma depois de "Falhas:"."""
    return [str(a.message) for a in avisos if "Falhas:" in str(a.message)]


def queda_do_keep_alive(causa: OSError | None = None) -> requests.ConnectionError:
    """A conexão keep-alive fechada pelo servidor, no formato em que o ``requests`` a entrega.

    É o formato que ``juscraper.core.http.conexao_fechada_pelo_servidor``
    reconhece (provado com socket real em ``tests/core/test_http.py``);
    ``requests.ConnectionError("...")`` só com texto não ganha a repetição.
    """
    causa = causa or RemoteDisconnected("Remote end closed connection without response")
    return requests.ConnectionError(ProtocolError("Connection aborted.", causa))


def relogio_do_intervalo(mocker: Any, *instantes: float, relogio: Iterable[float] | None = None) -> list[float]:
    """As esperas de ``IntervaloEntrePedidos``, sem dormir, com o relógio dele parado ou nos ``instantes``.

    É o único lugar dos testes que troca o relógio e a espera de
    ``juscraper.core.intervalo`` (gate em ``tests/core/test_pausa_entre_pedidos.py``).

    Parado (sem ``instantes``), o relógio só anda o que o código dorme: cada
    espera entre dois pedidos é o ``sleep_time`` inteiro, e o pedido aninhado
    em outro do mesmo intervalo (o laço comum em volta da página do TJPI) não
    espera de novo, como no processo de verdade. Com ``instantes``, o relógio
    devolve um por leitura, na ordem: o fim de cada pedido e, antes do
    seguinte, o instante em que ele começa. Com ``relogio``, um iterável que
    pode não ter fim (``itertools.count(100.0, 0.1)``), devolve o seguinte a
    cada leitura.

    A espera trocada é o ``time.sleep`` do processo (o ``time`` de
    ``core.intervalo`` é o módulo): a lista recebe também as outras esperas,
    como o backoff de uma nova tentativa, que também fazem o relógio parado andar.
    """
    if instantes and relogio is not None:
        raise TypeError("relogio_do_intervalo: passe os instantes ou relogio=, não os dois")
    pausas: list[float] = []
    dormido = [0.0]  # fora de ``pausas``: o teste que limpa a lista não faz o relógio voltar

    def dormir(segundos: float) -> None:
        pausas.append(segundos)
        dormido[0] += segundos

    mocker.patch("juscraper.core.intervalo.time.sleep", side_effect=dormir)
    if relogio is not None or instantes:
        mocker.patch("juscraper.core.intervalo.monotonic", side_effect=relogio if relogio is not None else instantes)
    else:
        mocker.patch("juscraper.core.intervalo.monotonic", side_effect=lambda: dormido[0])
    return pausas


class ConexaoLocal:
    """Uma conexão aceita por :func:`servidor_local`; cada pedido lido por ``receber`` fica em ``pedidos``.

    O fim da conexão (``recv`` vazio) não entra em ``pedidos``: a contagem é a
    dos pedidos que chegaram.
    """

    def __init__(self, sock: socket.socket, pedidos: list[bytes]) -> None:
        self._sock = sock
        self._pedidos = pedidos
        self.pedido = b""

    def receber(self) -> bytes:
        """Lê o pedido seguinte, que fica também em ``pedido``; ``b""`` quando o cliente fechou."""
        self.pedido = self._sock.recv(65536)
        if self.pedido:
            self._pedidos.append(self.pedido)
        return self.pedido

    def enviar(self, dados: bytes) -> None:
        self._sock.sendall(dados)

    def fechar(self) -> None:
        """Fecha com FIN; o cliente que espera resposta vê a conexão fechada sem ela."""
        self._sock.close()

    def resetar(self) -> None:
        """Fecha com RST, e não com FIN (``SO_LINGER`` ligado com prazo zero)."""
        # A ``struct linger`` é de dois ``int`` no POSIX e de dois ``u_short`` no Windows.
        linger = struct.pack("HH" if sys.platform == "win32" else "ii", 1, 0)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
        self._sock.close()

    def fechar_o_tls(self) -> None:
        """Manda o ``close_notify`` do TLS (só na conexão de ``servidor_local(tls=...)``)."""
        # O ``unwrap`` manda o ``close_notify`` e espera o do cliente; o dado que o cliente
        # ainda manda (o ACK do HTTP/2) o faz levantar, com o ``close_notify`` já enviado.
        with contextlib.suppress(ssl.SSLError):
            cast(ssl.SSLSocket, self._sock).unwrap()

    def esperar_o_cliente_fechar(self) -> None:
        """Lê até o cliente fechar: fechar com dados por ler mandaria RST no lugar de FIN.

        O cliente que fecha com RST, ou que não fecha no prazo de leitura, também encerra a espera.
        """
        with contextlib.suppress(OSError):
            while self._sock.recv(65536):
                pass


class ServidorLocal(NamedTuple):
    url: str
    pedidos: list[bytes]


SEM_TZSET = pytest.mark.skipif(not hasattr(time, "tzset"), reason="time.tzset só existe em Unix")


@contextlib.contextmanager
def fuso_local(monkeypatch: pytest.MonkeyPatch, fuso: str) -> Generator[None, None, None]:
    """A máquina no ``fuso`` (``TZ``) dentro do bloco; ao sair, o fuso de antes. Só em Unix (:data:`SEM_TZSET`)."""
    try:
        with monkeypatch.context() as contexto:
            contexto.setenv("TZ", fuso)
            time.tzset()
            yield
    finally:
        time.tzset()


@contextlib.contextmanager
def servidor_local(
    *atendimentos: Callable[[ConexaoLocal], None], tls: ssl.SSLContext | None = None
) -> Generator[ServidorLocal, None, None]:
    """Servidor em ``127.0.0.1`` que atende cada conexão, na ordem, com um item de ``atendimentos``.

    É o servidor de socket local da suíte (``socket.create_server`` ou laço de
    ``.accept()`` fora dele reprova em ``tests/test_servidor_local.py``; com ``tls=``
    fala HTTPS). Cada conexão aceita tem o primeiro pedido
    lido (e guardado em ``pedidos``) antes do atendimento, que responde e pode
    ler mais pedidos da mesma conexão keep-alive com ``conexao.receber()``; a
    conexão se fecha quando o atendimento volta. O ``accept`` e cada leitura
    esperam no máximo 5 s, para a thread não ficar presa quando o cliente não
    vem. Depois do último atendimento o servidor deixa de aceitar, e a conexão
    a mais que uma regressão abrir é recusada na hora. Erro de socket dentro do
    atendimento sobe na thread e reprova o teste (``filterwarnings = ["error"]``).
    Com ``tls``, a conexão aceita passa pelo handshake desse contexto antes da
    leitura, e a URL é ``https``.
    """
    servidor = socket.create_server(("127.0.0.1", 0))
    servidor.settimeout(5)
    pedidos: list[bytes] = []

    def atender() -> None:
        with servidor:
            for atendimento in atendimentos:
                try:
                    sock, _ = servidor.accept()
                except OSError:  # o cliente não veio ou o bloco já saiu
                    return
                sock.settimeout(5)
                if tls is not None:
                    sock = tls.wrap_socket(sock, server_side=True)
                with sock:
                    conexao = ConexaoLocal(sock, pedidos)
                    conexao.receber()
                    atendimento(conexao)

    threading.Thread(target=atender, daemon=True).start()
    try:
        esquema = "http" if tls is None else "https"
        yield ServidorLocal(f"{esquema}://127.0.0.1:{servidor.getsockname()[1]}/", pedidos)
    finally:
        servidor.close()


def responder_com(resposta: bytes) -> Callable[[ConexaoLocal], None]:
    """Atendimento de :func:`servidor_local` que manda ``resposta`` (status, cabeçalhos e corpo) e fecha."""
    return lambda conexao: conexao.enviar(resposta)


#: Responde ``200`` com o JSON ``{}`` e ``Connection: close``.
responder_ok = responder_com(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")


def resposta_falsa(
    corpo: str | bytes | dict | list = b"",
    status: int = 200,
    *,
    headers: Mapping[str, str] | None = None,
    url: str | None = None,
    encoding: str | None = None,
) -> requests.Response:
    """``requests.Response`` sem rede, com o corpo pronto, para o código que recebe a resposta já pedida.

    ``dict`` e ``list`` vão como JSON. Sem ``encoding``, ele sai do ``Content-Type``, como o adapter do
    ``requests`` faz (``ISO-8859-1`` em ``text/*`` sem charset); sem os dois, o corpo ``str`` (gravado em
    UTF-8) sai em UTF-8, e o de ``bytes`` adivinha pelo próprio corpo.
    """
    if isinstance(corpo, dict | list):
        corpo = json.dumps(corpo, ensure_ascii=False)
    resposta = requests.Response()
    resposta.status_code = status
    # O corpo sai de ``raw``, como o ``requests`` o lê do transporte.
    resposta.raw = io.BytesIO(corpo.encode() if isinstance(corpo, str) else corpo)
    resposta.headers.update(headers or {})
    if url is not None:
        resposta.url = url
    resposta.encoding = (
        encoding
        or requests.utils.get_encoding_from_headers(resposta.headers)
        or ("utf-8" if isinstance(corpo, str) else None)
    )
    return resposta


def erro_http(status: int) -> requests.HTTPError:
    """``HTTPError`` com a resposta de status ``status``, como o ``raise_for_status`` a levanta."""
    return requests.HTTPError(
        f"{status} Error", response=resposta_falsa(status=status, url="https://portal.exemplo/consulta")
    )


@contextlib.contextmanager
def sem_gc() -> Generator[None, None, None]:
    """O bloco sem a coleta automática do GC, que para todas as threads.

    Para medida de tempo e prazo de relógio: num worker da suíte inteira, a
    coleta da geração 2 chega a 1 s.
    """
    ligado = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if ligado:
            gc.enable()


def perfis_efetivos(scraper: HTTPScraper) -> Mapping[str, RequestPolicy]:
    """Os perfis HTTP do raspador depois do ajuste de ``politica=``, campo a campo.

    O resultado da mescla não tem acessor público; o timeout dele se confere pela
    requisição (:func:`timeout_enviado`), mas as tentativas e o backoff só daqui.
    """
    return scraper._perfis_http  # noqa: SLF001 - ver acima


def cortar_o_corpo(conexao: ConexaoLocal) -> None:
    """Manda os cabeçalhos e 10 dos 1000 bytes anunciados do corpo, e fecha com RST."""
    conexao.enviar(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n0123456789")
    time.sleep(0.1)
    conexao.resetar()


# Janela dos testes de release (test_release_date_filter.py).
DATA_ALVO_BR = "10/03/2025"
DATA_ALVO_FIM_BR = "13/03/2025"

_ALVO_START = date(2025, 3, 10)
_ALVO_END = date(2025, 3, 13)

DATA_PUB_FIM_BR = "29/04/2025"
_PUB_END = date(2025, 4, 29)


_JULGAMENTO_NEEDLES = ("data_julgamento", "dt_julgamento", "julgamento")
_PUBLICACAO_NEEDLES = ("data_publicacao", "dt_publicacao", "publicacao")


def _find_date_column(df: pd.DataFrame, *, publicacao_primeiro: bool = False) -> str | None:
    """Prefere julgamento, salvo quando a consulta só filtrou por publicação."""
    if publicacao_primeiro:
        needles = (*_PUBLICACAO_NEEDLES, *_JULGAMENTO_NEEDLES, "data")
    else:
        needles = (*_JULGAMENTO_NEEDLES, *_PUBLICACAO_NEEDLES, "data")
    for needle in needles:
        for col in df.columns:
            if needle in col.lower():
                return str(col)
    return None


def _parse_row_date(raw: str) -> date | None:
    """Parse a row's date cell into a ``date``. Tolerant of BR, ISO, and ISO+time."""
    raw = raw.strip()
    if not raw or raw.lower() in {"nan", "nat", "none"}:
        return None
    # ISO first (YYYY-MM-DD, possibly with time)
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            pass
    # Brazilian DD/MM/YYYY
    if len(raw) >= 10 and raw[2] == "/" and raw[5] == "/":
        try:
            d, m, y = raw[:10].split("/")
            return date(int(y), int(m), int(d))
        except ValueError:
            pass
    return None


# Os tribunais cuja API filtra pelo dia em UTC do instante que guarda, enquanto a tabela traz o dia de
# Brasília: a linha das 21:00 às 23:59 de Brasília vem na janela do dia seguinte (conferido ao vivo em
# 23/12/2026). A janela se confere no referencial da API, pelo dia em UTC da hora ao lado (``data_hora*``).
_FILTRO_NO_DIA_EM_UTC = frozenset({"tjdft", "tjes", "tjrn"})


def _sigla(scraper) -> str | None:
    """A sigla do raspador no registro; ``None`` no objeto que não é um raspador do registro (os falsos)."""
    return next((sigla for sigla, classe in raspadores().items() if type(scraper) is classe), None)


def _dias_como_a_api_filtra(df: pd.DataFrame, col: str, *, em_utc: bool) -> list[date | None]:
    """O dia de cada linha de ``col``; com ``em_utc``, o dia em UTC da hora de Brasília ao lado, onde ela há."""
    dias = [_parse_row_date(str(valor)) for valor in df[col]]
    coluna_da_hora = col if col.startswith("data_hora") else _coluna_da_hora(col)
    if not em_utc or coluna_da_hora not in df.columns:
        return dias
    # A hora repetida no fim do horário de verão sai NaT, e fica o dia da coluna.
    horas = pd.to_datetime(df[coluna_da_hora]).dt.tz_localize(FUSO_DE_BRASILIA, ambiguous="NaT")
    return [dia if pd.isna(hora) else hora.tz_convert("UTC").date() for dia, hora in zip(dias, horas, strict=True)]


def _assert_date_matches(df: pd.DataFrame, *, publicacao_primeiro: bool, em_utc: bool = False) -> None:
    """Confere a janela da coluna disponível. Sem data, o teste só exige resultados."""
    col = _find_date_column(df, publicacao_primeiro=publicacao_primeiro)
    if col is None:
        return
    is_pub = "public" in col.lower()
    end = _PUB_END if is_pub else _ALVO_END
    fim_br = DATA_PUB_FIM_BR if is_pub else DATA_ALVO_FIM_BR
    raw = df[col].astype(str).str.strip()
    parsed = _dias_como_a_api_filtra(df, col, em_utc=em_utc)
    bad = [
        (r, p) for r, p in zip(raw, parsed, strict=False)
        if p is None or not (_ALVO_START <= p <= end)
    ]
    assert not bad, (
        f"Coluna {col!r} possui datas fora do intervalo "
        f"{DATA_ALVO_BR}–{fim_br}: "
        f"{[b[0] for b in bad[:5]]}"
    )


_JULGAMENTO_DATES = {
    "data_julgamento_inicio": DATA_ALVO_BR,
    "data_julgamento_fim": DATA_ALVO_FIM_BR,
}
_PUBLICACAO_DATES = {
    "data_publicacao_inicio": DATA_ALVO_BR,
    "data_publicacao_fim": DATA_PUB_FIM_BR,
}
# A única data que o TJES filtra; os demais recusam o nome antes de qualquer pedido.
_JUNTADA_DATES = {"data_juntada_inicio": DATA_ALVO_BR, "data_juntada_fim": DATA_ALVO_FIM_BR}
_DATE_FILTER_SETS = (
    {**_JULGAMENTO_DATES, **_PUBLICACAO_DATES}, _JULGAMENTO_DATES, _PUBLICACAO_DATES, _JUNTADA_DATES,
)


def _so_o_nome_antigo(scraper, filtros: dict[str, str]) -> bool:
    """Se algum dos ``filtros`` é, no ``cjsg`` padrão de ``scraper``, só o nome antigo de outro (TJPI, TJES)."""
    sigla = _sigla(scraper)
    if sigla is None:
        return False
    antigos = CAMPOS_RENOMEADOS.get((sigla.upper(), "cjsg"), {})
    return any(nome in antigos for nome in filtros)


def _conjuntos_de_datas(scraper) -> tuple[dict[str, str], ...]:
    """Os conjuntos de datas do ``cjsg`` de ``scraper``: sem as duas juntas quando o portal tem um intervalo só.

    Lê a regra no schema: o que herda :class:`~juscraper.schemas.UmaDataSoMixin`
    (TJRR, TRF3) recusa as duas datas juntas, e o teste não as pede, nem o nome
    antigo de um filtro (:func:`_so_o_nome_antigo`). O objeto que não é um
    raspador do registro (o falso dos testes do helper) recebe todos.
    """
    sigla = _sigla(scraper)
    if sigla is None:
        return _DATE_FILTER_SETS
    schema = resolve(*INPUT_SCHEMAS[(sigla, "cjsg")])
    conjuntos = _DATE_FILTER_SETS[1:] if issubclass(schema, UmaDataSoMixin) else _DATE_FILTER_SETS
    return tuple(filtros for filtros in conjuntos if not _so_o_nome_antigo(scraper, filtros))


def _consultar_janela(scraper, *paginas: int | range) -> tuple[dict[str, str], list[pd.DataFrame]]:
    """Tenta as duas datas, só julgamento, só publicação e só juntada, até a primeira página trazer linhas.

    Se todas as buscas aceitas vierem vazias, devolve a última. O tribunal que
    recusa um conjunto pelo nome (``TypeError``) passa ao seguinte; o que tem
    um intervalo de datas só não recebe as duas juntas (:func:`_conjuntos_de_datas`),
    e o ``ValidationError`` de qualquer conjunto é regressão. Se recusar todos,
    propaga o último erro para o xfail do release.
    """
    resultado = None
    for filtros in _conjuntos_de_datas(scraper):
        try:
            tabelas = [_call_cjsg_with_fallback(scraper, {**filtros, "paginas": p}) for p in paginas]
        except TypeError as exc:
            erro = exc
            continue
        resultado = filtros, tabelas
        if tabelas[0] is not None and len(tabelas[0]) > 0:
            break
    if resultado is None:
        raise erro
    return resultado


def run_filtro_data_unica(scraper) -> None:
    filtros, (df,) = _consultar_janela(scraper, 1)
    assert isinstance(df, pd.DataFrame), "cjsg deve retornar DataFrame"
    assert len(df) > 0, f"Nenhum resultado para {filtros}"
    _assert_date_matches(
        df, publicacao_primeiro=filtros is _PUBLICACAO_DATES, em_utc=_sigla(scraper) in _FILTRO_NO_DIA_EM_UTC
    )


def run_paginacao_data_unica(scraper) -> tuple[pd.DataFrame, pd.DataFrame]:
    _, (primeira, duas) = _consultar_janela(scraper, 1, range(1, 3))
    return primeira, duas


#: Tribunais cuja busca sem termo filtra outra data que não a ``data_julgamento`` da tabela (TJPB: a do documento,
#: em ``data_documento``, conferida em ``tests/tjpb``): a janela é conferida com termo.
_SEM_TERMO_FILTRA_OUTRA_DATA = frozenset({"tjpb"})


def _call_cjsg_with_fallback(scraper, kwargs: dict) -> pd.DataFrame:
    """Tenta "direito" se pesquisa vazia for recusada ou não trouxer resultados."""
    df: pd.DataFrame | None
    if _sigla(scraper) in _SEM_TERMO_FILTRA_OUTRA_DATA:
        df = scraper.cjsg("direito", **kwargs)
        return df
    try:
        df = scraper.cjsg("", **kwargs)
    except ValueError:
        df = None
    if df is None or len(df) == 0:
        df = scraper.cjsg("direito", **kwargs)
    return df


# Teste do fim da janela: a busca cobre só o último dia de cada janela, e o dia
# seguinte é útil (ver test_release_date_filter.py). Cada entrada traz o trecho que
# identifica a coluna de data no DataFrame, os filtros e o dia esperado.
_FILTROS_FIM_DA_JANELA = (
    (
        "julgamento",
        {"data_julgamento_inicio": DATA_ALVO_FIM_BR, "data_julgamento_fim": DATA_ALVO_FIM_BR},
        _ALVO_END,
    ),
    (
        "dt_juntada",
        {"data_juntada_inicio": DATA_ALVO_FIM_BR, "data_juntada_fim": DATA_ALVO_FIM_BR},
        _ALVO_END,
    ),
    (
        "publica",
        {"data_publicacao_inicio": DATA_PUB_FIM_BR, "data_publicacao_fim": DATA_PUB_FIM_BR},
        _PUB_END,
    ),
)


def run_fim_da_janela(scraper, paginas: range = range(1, 4)) -> dict[str, int]:
    """Confere que a busca de um dia só não traz linha do dia seguinte.

    O teste de janela larga olha só a primeira página, e numa janela de
    semanas o dia vazado é uma fração pequena dos resultados: num backend que
    ordena por relevância ele pode não aparecer. Aqui a janela é o último dia
    de cada uma das duas, sozinho, e o dia seguinte é útil. Quando o raspador
    inclui o dia seguinte, as linhas dele viram parte grande do resultado, e
    três páginas bastam para que apareçam.

    Os filtros rodam cada um por conta própria, e cada um confere só a
    coluna do seu tipo: o de julgamento, a coluna com "julgamento" no nome; o
    de publicação, a coluna com "publica"; o de juntada, ``dt_juntada``. Filtro que o schema recusa com
    ``TypeError`` fica de fora; se todos forem recusados, o ``TypeError``
    sobe, como em :func:`run_filtro_data_unica`. Linha sem data legível não
    conta, porque o teste de janela larga já a acusa. Nos tribunais de
    :data:`_FILTRO_NO_DIA_EM_UTC`, o dia é o que a API filtra
    (:func:`_dias_como_a_api_filtra`).

    Retorna, para cada coluna conferida, quantas linhas vieram. Dicionário
    vazio quer dizer que nenhum filtro trouxe linha com a coluna do seu tipo.
    """
    conferidas: dict[str, int] = {}
    vazamentos: list[str] = []
    aceitou = False
    em_utc = _sigla(scraper) in _FILTRO_NO_DIA_EM_UTC
    ultimo_type_error: TypeError | None = None
    for trecho, filtros, dia in _FILTROS_FIM_DA_JANELA:
        if _so_o_nome_antigo(scraper, filtros):
            continue
        try:
            df = _call_cjsg_with_fallback(scraper, {**filtros, "paginas": paginas})
        except TypeError as exc:  # schema recusa este filtro
            ultimo_type_error = exc
            continue
        aceitou = True
        coluna = next((str(c) for c in df.columns if trecho in str(c).lower()), None)
        if coluna is None or len(df) == 0:
            continue
        datas = _dias_como_a_api_filtra(df, coluna, em_utc=em_utc)
        fora = sorted({str(d) for d in datas if d is not None and d != dia})
        if fora:
            n_fora = sum(d is not None and d != dia for d in datas)
            vazamentos.append(
                f"{coluna!r} pedida só em {dia.strftime('%d/%m/%Y')}: "
                f"{n_fora} de {len(df)} linhas com outra data ({', '.join(fora[:5])})"
            )
        conferidas[coluna] = len(df)

    if not aceitou and ultimo_type_error is not None:
        raise ultimo_type_error
    assert not vazamentos, "Busca de um dia só trouxe outras datas: " + "; ".join(vazamentos)
    return conferidas


class ProcessoDoNavegadorFalso:
    """O ``Popen`` do navegador aberto por ``core.navegador.abrir_navegador``, sem processo de verdade."""

    returncode = 0

    def __init__(self) -> None:
        self.encerrado = False

    def poll(self) -> int | None:
        return 0 if self.encerrado else None

    def terminate(self) -> None:
        self.encerrado = True

    def wait(self, **_kwargs: object) -> int:
        return 0
