"""Offline contract tests for JusbrScraper.auth.

``auth(token)`` apenas decodifica o JWT (sem verificar assinatura) e seta o
header ``Authorization: Bearer <token>`` na sessao quando o token e valido.
Nao dispara nenhuma request HTTP, entao os testes aqui nao usam ``responses``.

``verify_exp=True`` foi tornado explicito no ``client.py`` (followup 1 da
#141): com ``verify_signature=False`` o PyJWT desativa ``verify_exp`` por
padrao e o ramo ``except jwt.ExpiredSignatureError`` virava dead code. Agora
tokens expirados levantam ``ValueError("Token JWT expirado.")`` como
documentado.
"""

import jwt
import pandas as pd
import pytest

import juscraper as jus
from juscraper.aggregators._pdpj_sso.renovacao import AuthPdpj
from tests._helpers import assert_unknown_kwarg_raises

# PyJWT emite ``InsecureKeyLengthWarning`` para chaves HMAC < 32 bytes em SHA256;
# o ``filterwarnings = ["error"]`` do pytest converte isso em falha. Chave de 32+
# bytes evita ruido sem afetar o contrato (auth nao verifica assinatura).
_HMAC_KEY = "0123456789abcdef0123456789abcdef-test"


def _token(claims: dict) -> str:
    """Build a structurally valid JWT with the given claims (HS256)."""
    encoded: str = jwt.encode(claims, _HMAC_KEY, algorithm="HS256")
    return encoded


def test_auth_token_valido_seta_header():
    scraper = jus.scraper("jusbr")
    token = _token({"sub": "tester", "exp": 9999999999})

    assert scraper.auth(token) is True
    assert scraper.session.headers["authorization"] == f"Bearer {token}"
    assert scraper.token == token


def test_auth_token_expirado_levanta_value_error():
    """Token com ``exp`` no passado levanta ``ValueError("Token JWT expirado.")``.

    Garantido pelo ``"verify_exp": True`` explicito nas options do
    ``jwt.decode`` em ``client.py:auth`` (followup 1 da #141).
    """
    scraper = jus.scraper("jusbr")
    expired = _token({"sub": "tester", "exp": 0})

    with pytest.raises(ValueError, match="expirado"):
        scraper.auth(expired)
    assert "authorization" not in scraper.session.headers
    assert scraper.token is None


def test_auth_token_sem_exp_passa_silencioso():
    """Token sem claim ``exp`` e aceito sem erro.

    O PyJWT so valida quando o claim existe. Header e setado e ``auth`` retorna ``True``.
    """
    scraper = jus.scraper("jusbr")
    no_exp = _token({"sub": "tester"})

    assert scraper.auth(no_exp) is True
    assert scraper.token == no_exp
    assert scraper.session.headers["authorization"] == f"Bearer {no_exp}"


def test_auth_token_malformado_levanta_value_error():
    """String que nao e JWT estrutural levanta ``ValueError``.

    Ela cai em ``InvalidTokenError`` no ``jwt.decode``, e o ``except`` re-levanta como ``ValueError``.
    """
    scraper = jus.scraper("jusbr")

    with pytest.raises(ValueError, match=r"inv[áa]lido"):
        scraper.auth("not-a-jwt")
    assert "authorization" not in scraper.session.headers
    assert scraper.token is None


def test_auth_kwarg_desconhecido_levanta_type_error():
    """Kwarg desconhecido vira ``TypeError`` canonico via ``InputAuthJusBR`` wirado.

    A validacao do schema precede o ``jwt.decode``, entao o ``TypeError`` sai
    mesmo com um token estruturalmente valido.
    """
    scraper = jus.scraper("jusbr")
    assert_unknown_kwarg_raises(
        scraper.auth, "kwarg_inventado", _token({"sub": "tester", "exp": 9999999999})
    )


@pytest.mark.parametrize(
    ("metodo", "argumentos", "errado", "certo"),
    [
        pytest.param("auth", (_token({"sub": "t"}),), "tokem", "token", id="auth"),
        pytest.param("cpopg", ("0000000-00.0000.0.00.0000",), "id_cjn", "id_cnj", id="cpopg"),
        pytest.param(
            "download_documents", (pd.DataFrame(),), "max_docs_per_proces", "max_docs_per_process",
            id="download_documents",
        ),
    ],
)
def test_kwarg_com_erro_de_digitacao_cita_o_metodo_e_sugere_o_nome(metodo, argumentos, errado, certo):
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("jusbr"), metodo), errado, *argumentos, rotulo=f"JusbrScraper.{metodo}()", sugestao=certo
    )


def test_auth_com_token_explicito_nao_le_o_cache_ao_renovar():
    """O token passado à mão não é trocado pelo do cache do ``auth_govbr``."""
    scraper = jus.scraper("jusbr")
    scraper.auth(_token({"sub": "tester", "exp": 9999999999}))

    auth = scraper.session.auth
    assert isinstance(auth, AuthPdpj)
    assert auth.ler_cache is None


def test_construtor_repassa_download_path(tmp_path):
    assert jus.scraper("jusbr", download_path=str(tmp_path)).download_path == str(tmp_path)


# ---------------------------------------------------------------------------
# Construtor com token= e auth() que falha
# ---------------------------------------------------------------------------


def test_construtor_valida_token_pelo_auth():
    token = _token({"sub": "tester", "exp": 9999999999})
    scraper = jus.scraper("jusbr", token=token)
    assert scraper.token == token
    assert scraper.session.headers["authorization"] == f"Bearer {token}"


@pytest.mark.parametrize(
    ("token", "mensagem"),
    [(_token({"sub": "tester", "exp": 0}), "expirado"), ("not-a-jwt", r"inv[áa]lido"), ("", r"inv[áa]lido")],
    ids=["vencido", "malformado", "vazio"],
)
def test_construtor_com_token_recusado_levanta_value_error(token, mensagem):
    with pytest.raises(ValueError, match=mensagem):
        jus.scraper("jusbr", token=token)


@pytest.mark.parametrize(
    "recusado", [_token({"sub": "tester", "exp": 0}), "not-a-jwt"], ids=["vencido", "malformado"],
)
def test_auth_recusado_preserva_token_e_header_anteriores(recusado):
    valido = _token({"sub": "tester", "exp": 9999999999})
    scraper = jus.scraper("jusbr", token=valido)
    auth_anterior = scraper.session.auth

    with pytest.raises(ValueError, match="Token JWT"):
        scraper.auth(recusado)

    assert scraper.token == valido
    assert scraper.session.headers["authorization"] == f"Bearer {valido}"
    # Quem põe o Authorization enviado é o AuthPdpj em session.auth.
    assert scraper.session.auth is auth_anterior


def test_auth_firefox_removido_aponta_para_auth_govbr():
    """``auth_firefox()`` saiu na 0.7.0, com o extra ``firefox``; ``auth_govbr()`` é o substituto."""
    scraper = jus.scraper("jusbr")

    with pytest.raises(AttributeError, match="auth_firefox"):
        scraper.auth_firefox()  # type: ignore[attr-defined]
    assert callable(scraper.auth_govbr)
